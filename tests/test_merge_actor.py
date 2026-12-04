"""T-5265 (ADR-0130, D-722): khoá `merge_actor` chọn ai merge — `steward` (mặc định) phiên chỉ chờ, `session` phiên merge
(ADR-0013), `human` người merge; hiệu lực là giá trị chặt hơn giữa cây làm việc và nhánh đích."""

from __future__ import annotations

import base64
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt
import xt_merge_actor as ma

STEWARD_YML = 'jobs:\n  s:\n    steps:\n      - run: |\n          python3 "$xt" pr steward --apply --repo "$R"\n'


def runtime(base: Path, work: dict[str, str], committed: dict[str, str]) -> types.ModuleType:
    """Runtime giả: `project_dir`, `_xt_keys`, `_committed_xt_keys`, `_pr_policy_ref`, `Finding` như xt.py."""
    fake = types.ModuleType("xt_fake")
    fake.project_dir = lambda: base
    fake._xt_keys = lambda _b: work
    fake._committed_xt_keys = lambda _b, _ref: committed
    fake._pr_policy_ref = lambda _b, branch: f"ref-{branch}"
    fake.Finding = xt.Finding
    return fake


def pick(value: str) -> dict[str, str]:
    return {ma.KEY: value} if value else {}


MERGE_OUT = {"pr": "7", "head": "a" * 40, "action": "merge", "why": "check CI", "do": "gh …", "merge_intent": {"x": 1}}
DECISION = {"pr": "7", "verdict": "merge", "reasons": ["CI xanh"], "next": "gh pr merge", "next_rest": "gh api"}


class MergeActorTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def steward(self, text: str = STEWARD_YML, name: str = "pr-steward.yml") -> None:
        wf = self.base / ".github" / "workflows"
        wf.mkdir(parents=True, exist_ok=True)
        (wf / name).write_text(text, encoding="utf-8")

    def rt(self, work: str = "", committed: str = "") -> types.ModuleType:
        return runtime(self.base, pick(work), pick(committed))

    def test_actor_values_default_and_invalid(self) -> None:
        self.assertEqual(ma.actor_of({}), "steward")
        self.assertEqual(ma.actor_of({ma.KEY: "session"}), "session")
        self.assertEqual(ma.actor_of({ma.KEY: "bot"}), "human")  # hỏng không nới
        self.assertIsNone(ma.error({}))
        self.assertIsNone(ma.error({ma.KEY: "human"}))
        self.assertIn("không hợp lệ", str(ma.error({ma.KEY: "bot"})))

    def test_effective_takes_stricter_of_tree_and_target(self) -> None:
        pr = {"baseRefName": "main"}
        self.assertEqual(ma.effective(self.rt("session", "session"), pr), "session")
        self.assertEqual(ma.effective(self.rt("session", ""), pr), "steward")  # sửa tại chỗ không nới
        self.assertEqual(ma.effective(self.rt("steward", "session"), pr), "steward")
        self.assertEqual(ma.effective(self.rt("human", "session"), pr), "human")

    def test_has_steward_reads_only_live_workflow_lines(self) -> None:
        self.assertFalse(ma.has_steward(self.base))  # không có thư mục
        self.steward("# chạy `xt.py pr steward --apply` ở đây\njobs: {}\n")
        self.assertFalse(ma.has_steward(self.base))  # chỉ chú thích
        (self.base / ".github" / "workflows" / "notes.txt").write_text(STEWARD_YML, encoding="utf-8")
        (self.base / ".github" / "workflows" / "dir.yml").mkdir()
        self.assertFalse(ma.has_steward(self.base))  # đuôi khác, thư mục trùng tên
        self.steward(STEWARD_YML, "other.yaml")
        self.assertTrue(ma.has_steward(self.base))

    def test_on_next_session_keeps_merge(self) -> None:
        self.assertEqual(ma.on_next(self.rt("session", "session"), {}, DECISION, MERGE_OUT), MERGE_OUT)

    def test_on_next_steward_waits_passively(self) -> None:
        self.steward()
        out = ma.on_next(self.rt(), {}, {**DECISION, "live_selector": "https://h/o/r/pull/7"}, MERGE_OUT)
        self.assertEqual(out["action"], "wait")
        self.assertNotIn("merge_intent", out)
        self.assertEqual(out["do"], "chạy nền xt.py merge-watch --pr https://h/o/r/pull/7")
        self.assertIn("workflow_dispatch", out["why"])
        self.assertIn("LOOP-STOP-025", out["why"])

    def test_on_next_steward_without_workflow_hands_to_human_with_two_choices(self) -> None:
        out = ma.on_next(self.rt("steward", "steward"), {}, DECISION, MERGE_OUT)
        self.assertEqual(out["action"], "defer-human")
        self.assertTrue(out["do"].startswith("báo người: "))
        self.assertIn("install.py --with-github", out["why"])
        self.assertIn("merge_actor: session", out["why"])

    def test_on_next_human_and_other_actions(self) -> None:
        self.steward()
        out = ma.on_next(self.rt("human", ""), {}, DECISION, MERGE_OUT)
        self.assertEqual((out["action"], "merge_intent" in out), ("defer-human", False))
        self.assertIn("merge_actor: human", out["why"])
        wait = {**MERGE_OUT, "action": "wait"}
        self.assertIs(ma.on_next(self.rt("human", ""), {}, DECISION, wait), wait)

    def test_on_next_derived_lane_keeps_its_own_rule_in_session(self) -> None:
        derived = {**DECISION, "lane": "derived"}
        self.assertIs(ma.on_next(self.rt(), {}, derived, MERGE_OUT), MERGE_OUT)

    def test_on_next_in_steward_job(self) -> None:
        """Job steward (CI): `steward`/`session` merge như cũ; chỉ `human` giữ PR lại, cả làn derived."""
        self.assertIs(ma.on_next(self.rt(), {}, DECISION, MERGE_OUT, True), MERGE_OUT)
        self.assertIs(ma.on_next(self.rt("session", "session"), {}, DECISION, MERGE_OUT, True), MERGE_OUT)
        held = ma.on_next(self.rt("", "human"), {}, {**DECISION, "lane": "derived"}, MERGE_OUT, True)
        self.assertEqual(held["action"], "defer-human")

    def test_on_check(self) -> None:
        wait = {**DECISION, "verdict": "wait"}
        self.assertIs(ma.on_check(self.rt(), {}, wait), wait)
        self.assertIs(ma.on_check(self.rt("session", "session"), {}, DECISION), DECISION)
        human = ma.on_check(self.rt(), {}, DECISION)  # steward mà không workflow
        self.assertEqual(human["verdict"], "human")
        self.assertNotIn("next_rest", human)
        self.assertTrue(human["next"].startswith("báo người: "))
        self.steward()
        waiting = ma.on_check(self.rt(), {}, DECISION)
        self.assertEqual((waiting["verdict"], waiting["eligible"]), ("wait", False))
        self.assertEqual(waiting["next"], "chạy nền xt.py merge-watch --pr 7")
        self.assertEqual(waiting["reasons"][0], "CI xanh")
        self.assertEqual(ma.on_check(self.rt("human"), {}, DECISION)["verdict"], "human")

    def test_doctor(self) -> None:
        self.assertEqual([f.level for f in ma.doctor(self.rt("bot"), self.base)], ["error"])
        warn = ma.doctor(self.rt(), self.base)
        self.assertEqual((warn[0].code, warn[0].level), ("merge", "warn"))
        self.assertEqual(ma.doctor(self.rt("human"), self.base), [])
        self.steward()
        self.assertEqual(ma.doctor(self.rt(), self.base), [])

    def test_doctor_findings_and_hard_gated_key(self) -> None:
        (self.base / "xt.yaml").write_text("merge_actor: bot\n", encoding="utf-8")
        msgs = [f.msg for f in xt.doctor_findings(self.base, ROOT / "framework", deep=False) if f.code == "merge"]
        self.assertTrue(any("merge_actor" in m for m in msgs))
        self.assertNotIn("merge_actor", xt.HARD_GATED_KEYS)  # chỉ nới mới cần người, không phải mọi lần chạm
        self.assertIn("nới `merge_actor`", xt.HARD_KEY_REASON)
        self.assertEqual(xt._hard_key_lines("merge_actor: session\n"), [])

    def test_only_loosening_needs_human(self) -> None:
        """PR đổi `merge_actor` cần người merge chỉ khi head lỏng hơn đáy (human > steward > session; vắng = steward,
        lạ = human) hoặc khoá lặp ở head — thêm `steward`, siết sang `human`, giữ nguyên thì không."""
        k = "merge_actor: "
        for before, after, hard in (
            ("lint: x\n", f"lint: x\n{k}steward\n", False),  # thêm bằng mặc định
            (f"{k}steward\n", f"{k}human\n", False),  # siết
            ("", f"{k}human\n", False),
            (f"{k}session\n", f"{k}steward\n", False),
            (f"{k}session\n", "lint: x\n", False),  # bỏ khoá = steward, chặt hơn session
            (f"{k}steward\n", f"{k}steward\n", False),
            (f"{k}bot\n", f"{k}human\n", False),  # lạ = human
            ("", f"{k}bot\n", False),
            (f"{k}steward\n", f"{k}session\n", True),  # nới sang session
            ("lint: x\n", f"lint: x\n{k}session\n", True),  # thiếu → session
            (f"{k}human\n", f"{k}session\n", True),
            (f"{k}human\n", f"{k}steward\n", True),
            (f"{k}human\n", "", True),  # bỏ khoá: human → steward
            (f"{k}bot\n", f"{k}steward\n", True),
            (f"{k}human\n", f"{k}human\n{k}human\n", True),  # khoá lặp ở head
        ):
            with self.subTest(before=before, after=after):
                self.assertEqual(ma.loosened(xt, before, after, before), hard)  # đầu nhánh đích = đáy
                reads = iter([(before, False), (after, False), (before, False)])
                with unittest.mock.patch.object(xt, "_contents_read", side_effect=lambda *a: next(reads)):
                    self.assertEqual(xt._hard_key_changed("o/r", "b", "h", "", "main"), hard)
        # khoá cứng khác vẫn như cũ: đổi `stage_approval` cạnh `merge_actor: steward` không đổi vẫn cần người
        reads = iter([(f"{k}steward\nstage_approval: human\n", False), (f"{k}steward\nstage_approval: agent\n", False)])
        with unittest.mock.patch.object(xt, "_contents_read", side_effect=lambda *a: next(reads)):
            self.assertTrue(xt._hard_key_changed("o/r", "b", "h"))

    def test_loosening_against_target_tip(self) -> None:
        """Review #1052: PR tách trước khi chủ siết `merge_actor: human` ở nhánh đích, chỉ DỜI dòng `steward` — đáy và
        đầu PR cùng steward nhưng merge sạch (không strict up-to-date) thì dòng sau đè khoá của chủ → so cả đầu nhánh
        đích hiện tại; không đọc được đầu nhánh đích → cần người (fail-closed)."""
        k = "merge_actor: "
        before, after = f"a: 1\n{k}steward\nb: 2\n", f"a: 1\nb: 2\n{k}steward\n"
        for tip, hard in (
            (f"a: 1\nb: 2\n{k}human\n", True),  # chủ đã siết ở nhánh đích → PR dời dòng đè khoá
            (f"a: 1\n{k}steward\nb: 2\n", False),  # nhánh đích không đổi
            (f"a: 1\n{k}session\nb: 2\n", False),  # nhánh đích lỏng hơn: PR không nới so với nó
            ("", False),  # nhánh đích bỏ khoá = steward
            (None, True),  # không đọc được đầu nhánh đích
        ):
            with self.subTest(tip=tip):
                self.assertEqual(ma.loosened(xt, before, after, tip), hard)
                reads = iter([(before, False), (after, False), (tip, False)])
                with unittest.mock.patch.object(xt, "_contents_read", side_effect=lambda *a: next(reads)) as rd:
                    self.assertEqual(xt._hard_key_changed("o/r", "b", "h", "apps/", "main"), hard)
                self.assertEqual(rd.call_args_list[2].args, ("o/r", "apps/xt.yaml", "main"))

        # không có tên nhánh đích (mặc định `tip=""`): `_contents_read` thật trả None, không gọi REST → cần người
        def gh(path: str) -> dict:
            self.assertTrue(path.endswith(("?ref=b", "?ref=h")), path)
            body = base64.b64encode((before if path.endswith("=b") else after).encode()).decode()
            return {"type": "file", "path": "xt.yaml", "encoding": "base64", "content": body}

        with unittest.mock.patch.object(xt, "_gh_one", side_effect=gh) as rest:
            self.assertTrue(xt._hard_key_changed("o/r", "b", "h"))
        self.assertEqual(rest.call_count, 2)

    def test_framework_repo_uses_steward_with_workflow(self) -> None:
        """Repo khung có `pr-steward.yml` chạy `pr steward --apply` nên đặt `steward` — `doctor` không cảnh báo."""
        keys = xt._xt_keys(ROOT)
        self.assertEqual(keys.get(ma.KEY), "steward")
        self.assertTrue(ma.has_steward(ROOT))
        template = xt._yaml_keys((ROOT / "framework" / "templates" / "xt.yaml").read_text(encoding="utf-8"))
        self.assertEqual(template.get(ma.KEY), "steward")


if __name__ == "__main__":
    unittest.main()
