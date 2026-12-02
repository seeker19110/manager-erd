"""T-5009 (SPEC-slice-ledger §2.3): sáu nguồn còn thiếu của sổ lát ghi từ lệnh thật — `loop init` (requirement),
`pr next` (pr, merged), receipt `deploy` (artefact, deployed), `incident check` (incident) — cùng ba nguồn sẵn có
(task_green, review, cost). Chạy trong repo tạm; không gọi GitHub thật (`--pr-json`, `gh` giả)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import threading
import unittest
import unittest.mock
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_deploy_run import CONFIG, FAKE_NODE
from test_merge import FakeGh, pr
from test_xt_cli import TmpRepoCase, run_main, xt

import xt_flow
import xt_slice

PLAN_REL = "docs/autopilot/PLAN-e2e.md"
PLAN = """# PLAN e2e

- [ ] `T-0001` Việc lẻ trước mọi lát — Gate: `true`

### Lát A — giỏ hàng tính tổng đúng (issue #12)
- [ ] `T-0010` Đầu lát A — Gate: `true`
- [ ] `T-0011` Sau trong lát A — Gate: `true`

### Lát B — xong rồi
- [x] `T-0020` Đầu lát B — Gate: `true`
"""
POST_MORTEM = """# POST-MORTEM — giỏ hàng sai tổng · 2026-11-29

| Trường | Giá trị |
|---|---|
| Mức | SEV2 |

## 6. Hành động
| Hành động | Loại | Chủ | Hạn | Issue | Trạng thái |
|---|---|---|---|---|---|
| vá tổng | vá | a | 2026-12-01 | #1 | mở |
"""
SLICE_A = "PLAN-e2e/T-0010"


class SliceSourcesTestBase(TmpRepoCase):
    def setUp(self):
        super().setUp()
        self.init_repo()
        files = {
            "xt.yaml": CONFIG,
            "scripts/dev-preview.mjs": "// adapter",
            ".gitignore": "dist/\n.autopilot/\n",
            PLAN_REL: PLAN,
            "docs/ops/POST-MORTEM-2026-11-29-cart.md": POST_MORTEM,
        }
        self.head = self.commit_files(files, 1)
        fake = self.tmp / "node"
        fake.write_text("#!" + sys.executable + "\n" + FAKE_NODE, encoding="utf-8")
        fake.chmod(0o700)
        env = {
            "CLAUDE_PROJECT_DIR": str(self.repo),
            "PATH": str(self.tmp) + os.pathsep + os.environ["PATH"],
            "GITHUB_ACTIONS": "false",
        }
        self.enterContext(unittest.mock.patch.dict(os.environ, env))
        dist = self.repo / "dist/app.tgz"
        dist.parent.mkdir()
        dist.write_bytes(b"A")

    def folder(self) -> Path:
        return xt.state_dir(self.repo) / xt.SLICES_SUBDIR

    def rows(self, slice_id: str = SLICE_A) -> list[dict]:
        path = self.folder() / f"{slice_id.replace('/', '__')}.jsonl"
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def kinds(self, slice_id: str = SLICE_A) -> list[str]:
        return [r["kind"] for r in self.rows(slice_id)]

    def ok(self, *argv: str, stdin: str | None = None, rc: int = 0) -> str:
        code, out, err = run_main(*argv, stdin=stdin)
        self.assertEqual(code, rc, f"{argv}\n{out}\n{err}")
        return err

    def init(self, *extra: str) -> str:
        return self.ok("loop", "init", "--plan", PLAN_REL, *extra)

    def green(self, task: str = "T-0010") -> None:
        self.ok("loop", "record", "--task", task, "--cost", f"id=c-{task},usd=0.5", "--", "true")

    def pr_next(self, **over: object) -> str:
        return self.ok("pr", "next", "--json", "--pr-json", "-", stdin=json.dumps(pr(**over)))

    def deploy(self, op: str = "run", rc: int = 0) -> str:
        return self.ok("deploy", op, "--env", "dev", "--json", rc=rc)

    def incident(self) -> str:
        return self.ok("incident", "check", "docs/ops/POST-MORTEM-2026-11-29-cart.md")


class SliceSourcesE2ETest(SliceSourcesTestBase):
    def test_real_commands_write_all_nine_kinds(self):
        self.init()
        self.green()
        self.pr_next()
        self.ok("pr", "reviewed", "--pr", "7", "--head", "b" * 40, "--blocking", "--no-publish")
        self.pr_next(state="MERGED", mergeCommit={"oid": self.head})
        self.deploy()
        self.incident()
        self.assertEqual(set(self.kinds()), set(xt.SLICE_KINDS))
        for row in self.rows():
            self.assertEqual((row["schema"], row["slice"]), (1, SLICE_A))
            self.assertIsNotNone(xt._deploy_utc(row["at"]))
            self.assertTrue(row["at"].endswith(("+00:00", "Z")))
        by = {r["kind"]: r for r in self.rows()}
        self.assertEqual((by["requirement"]["ref"], by["requirement"]["source"]), (SLICE_A, "loop init"))
        self.assertEqual(by["requirement"]["data"], {"text": "Lát A — giỏ hàng tính tổng đúng (issue #12)"})
        self.assertEqual((by["pr"]["ref"], by["pr"]["source"]), ("7", "pr next"))
        self.assertEqual(set(by["pr"]["data"]), {"verdict", "head", "mergeable"})
        self.assertEqual(by["pr"]["data"]["mergeable"], "MERGEABLE")
        self.assertEqual(by["merged"]["data"], {"merge_sha": self.head})
        self.assertEqual(by["artefact"]["data"], {"name": "dist/app.tgz"})
        self.assertEqual(by["deployed"]["ref"], "dev")
        self.assertEqual(by["deployed"]["data"]["digest"], by["artefact"]["ref"])
        self.assertTrue(by["deployed"]["data"]["receipt"].startswith(xt.DEPLOY_LEDGER + "@"))
        self.assertEqual(by["deployed"]["source"], "deploy")
        self.assertEqual(
            (by["incident"]["ref"], by["incident"]["data"], by["incident"]["source"]),
            ("docs/ops/POST-MORTEM-2026-11-29-cart.md", {"severity": "sev2", "introduced_by": None}, "incident check"),
        )
        events, invalid = xt_flow.read_slices(self.repo)
        both = len(self.rows()) + len(self.rows("PLAN-e2e/T-0001"))  # lát lẻ T-0001 chỉ có `requirement`
        self.assertEqual((len(events), invalid), (both, 0))  # bộ đọc nhận đủ, không dòng hỏng

    def test_requirement_once_per_open_slice_and_idempotent(self):
        self.init()
        self.init("--force")  # khởi tạo lại: không ghi trùng
        self.assertEqual(self.kinds(), ["requirement"])
        (lone,) = self.rows("PLAN-e2e/T-0001")  # PLAN không chia lát ở đầu: task là một lát, text = tiêu đề task
        self.assertEqual(lone["data"], {"text": "Việc lẻ trước mọi lát"})
        self.assertEqual(self.rows("PLAN-e2e/T-0020"), [])  # lát đã xong không ghi yêu cầu mới

    def test_pr_event_only_when_verdict_or_mergeable_changes(self):
        self.init()
        self.green()
        self.pr_next()
        self.pr_next()  # chạy lại cùng kết quả
        self.pr_next(mergeable="CONFLICTING")
        self.pr_next(mergeable="CONFLICTING")
        self.pr_next(state="MERGED")  # không có mergeCommit: merge_sha null, vẫn ghi mốc merge
        self.pr_next(state="MERGED")  # merge chỉ ghi một lần
        pr_rows = [r for r in self.rows() if r["kind"] == "pr"]
        self.assertEqual([r["data"]["mergeable"] for r in pr_rows], ["MERGEABLE", "CONFLICTING", "MERGEABLE"])
        merged = [r for r in self.rows() if r["kind"] == "merged"]
        self.assertEqual([r["data"] for r in merged], [{"merge_sha": None}])
        rate, why = xt_flow.conflicted_rate(xt_flow.read_slices(self.repo)[0])
        self.assertEqual((rate, why), (1.0, ""))

    def test_pr_keeps_its_slice_after_newer_evidence(self):
        self.init()
        self.green()
        self.pr_next()
        self.green("T-0001")  # bằng chứng mới nhất giờ thuộc lát khác
        self.pr_next(mergeable="CONFLICTING")
        self.assertEqual(self.kinds().count("pr"), 2)  # PR 7 vẫn ở lát đã thấy nó trước
        self.assertNotIn("pr", self.kinds("PLAN-e2e/T-0001"))

    def review(self, *extra: str, head: str = "a") -> None:  # head khác nhau: tránh dedupe của sổ review
        self.ok(
            "pr", "reviewed", "--pr", "7", "--head", head * 40, "--clean", "--reviewer-model", "claude-opus-4-1",
            "--author-model", "claude-sonnet-4-5", "--no-publish", *extra,
        )  # fmt: skip

    def test_pr_and_merge_stay_in_pr_slice_when_review_lands_in_newer_slice(self):
        """Phiên làm tiếp lát kế khi PR chờ: review vào lát hiện tại, nhưng `pr`/`merged` không đi theo review.
        Cả hai thứ tự tên lát (tên lát của PR đứng sau và đứng trước lát kế theo thứ tự tên tệp)."""
        for first, later in (("T-0001", "T-0010"), ("T-0010", "T-0001")):
            with self.subTest(pr_slice=first):
                shutil.rmtree(self.folder(), ignore_errors=True)
                self.init("--force")
                self.green(first)
                self.pr_next()
                self.green(later)  # bằng chứng mới nhất giờ thuộc lát kế
                self.review("--slice", f"PLAN-e2e/{later}", head=first[-1])
                self.pr_next(state="MERGED")
                mine, other = f"PLAN-e2e/{first}", f"PLAN-e2e/{later}"
                self.assertEqual(self.kinds(mine).count("merged"), 1)
                self.assertIn("pr", self.kinds(mine))
                self.assertEqual(self.kinds(other).count("review"), 1)
                self.assertNotIn("merged", self.kinds(other))
                self.assertNotIn("pr", self.kinds(other))

    def test_review_without_slice_goes_to_pr_slice(self):
        for first, later in (("T-0001", "T-0010"), ("T-0010", "T-0001")):
            with self.subTest(pr_slice=first):
                shutil.rmtree(self.folder(), ignore_errors=True)
                self.init("--force")
                self.green(first)
                self.pr_next()
                self.green(later)
                self.review(head=first[-1])  # không --slice: tra lát của PR, không rơi về lát hiện tại
                self.assertEqual(self.kinds(f"PLAN-e2e/{first}").count("review"), 1)
                self.assertNotIn("review", self.kinds(f"PLAN-e2e/{later}"))

    def test_pr_slice_falls_back_to_first_event_then_current_slice(self):
        core = sys.modules["xt"]
        self.init()
        self.green("T-0010")
        self.assertEqual(xt_slice.pr_slice(core, self.repo, "7"), SLICE_A)  # chưa có sự kiện: lát hiện tại
        xt.slice_append(self.repo, "PLAN-e2e/T-0001", "review", "pr reviewed", "7", {})
        xt.slice_append(self.repo, SLICE_A, "merged", "pr next", "7", {})
        self.assertEqual(xt_slice.pr_slice(core, self.repo, "7"), "PLAN-e2e/T-0001")  # không có `pr`: sự kiện đầu

    def test_outside_a_loop_nothing_is_written_and_nothing_is_said(self):
        """Ngoài vòng autopilot không có lát (như `pr reviewed`): bỏ qua im, mã thoát giữ nguyên."""
        for err in (self.pr_next(), self.deploy(), self.incident()):
            self.assertNotIn("sổ lát", err)
        self.assertFalse(self.folder().exists())

    def test_missing_module_warns_and_commands_still_run(self):
        """Số đo không chặn luồng: bản cài thiếu `xt_slice.py` → cảnh báo, `loop init`/`loop record` vẫn exit 0."""
        with unittest.mock.patch.dict(sys.modules, {"xt_slice": None}):
            self.assertIn("thiếu xt_slice.py", self.init())
            self.green()
        self.assertFalse(self.folder().exists())  # T-5011: `cost` (kèm kết cục lượt) cũng ghi qua `xt_slice` — bỏ qua

    def test_incident_check_without_module_warns_and_keeps_exit_code(self):
        """Rà #956 (🟠): `xt_field` từng import cứng `xt_slice` → thiếu module làm `incident check` exit 1."""
        self.init()
        self.green()
        with unittest.mock.patch.dict(sys.modules, {"xt_slice": None}):
            self.assertIn("thiếu xt_slice.py", self.incident())
        self.assertNotIn("incident", self.kinds())

    def test_pr_next_in_another_worktree_writes_that_worktree_ledger(self):
        """AUD-HAR-628: `pr next` ghi vào sổ của cây đang sửa (`loop_root`), như `loop init`/`loop record`."""
        wt = self.tmp / "wt"
        self.git("worktree", "add", "-q", "-b", "wt", str(wt))
        self.enterContext(contextlib.chdir(wt))
        self.init()
        self.green()
        self.pr_next()
        ledger = xt.state_dir(wt) / xt.SLICES_SUBDIR / "PLAN-e2e__T-0010.jsonl"
        rows = [json.loads(x) for x in ledger.read_text(encoding="utf-8").splitlines()]
        self.assertIn("pr", [r["kind"] for r in rows])
        self.assertFalse(self.folder().exists())  # sổ của checkout chính không bị ghi

    def test_write_error_warns_and_never_changes_exit_code(self):
        self.init()
        self.green()
        self.folder().joinpath(SLICE_A.replace("/", "__") + ".jsonl").unlink()
        self.folder().joinpath(SLICE_A.replace("/", "__") + ".jsonl").mkdir()  # ghi hỏng: không mở được tệp sổ
        err = self.pr_next()
        self.assertIn(f"không ghi được sự kiện `pr` 7 vào sổ lát {SLICE_A} (lỗi ghi)", err)

    def test_failed_deploy_records_artefact_but_not_deployed_and_rollback_records_neither(self):
        self.init()
        self.green()
        self.deploy()
        dist, state = self.repo / "dist/app.tgz", self.repo / ".git/xt-preview/dev"
        dist.write_bytes(b"B")
        self.deploy()
        self.deploy("rollback")  # quay lui chủ động: không phải artefact mới, không phải bản mới
        self.assertEqual((self.kinds().count("artefact"), self.kinds().count("deployed")), (2, 2))
        dist.write_bytes(b"C")
        (state / "fail-deploy").write_text("")
        self.deploy(rc=1)  # triển khai hỏng: có artefact, không có deployed
        self.assertEqual((self.kinds().count("artefact"), self.kinds().count("deployed")), (3, 2))
        (state / "fail-deploy").unlink()
        self.deploy()  # cùng digest C lần nữa: artefact không ghi trùng, deployed ghi mốc mới
        self.assertEqual((self.kinds().count("artefact"), self.kinds().count("deployed")), (3, 3))

    def test_deploy_goes_to_slice_whose_merge_is_deployed(self):
        self.init()
        self.green()
        self.pr_next(state="MERGED", mergeCommit={"oid": self.head})
        self.green("T-0001")  # bằng chứng mới nhất thuộc lát khác; bản triển khai là merge của lát A
        self.deploy()
        self.assertIn("deployed", self.kinds())
        self.assertNotIn("deployed", self.kinds("PLAN-e2e/T-0001"))

    def test_incident_once_per_post_mortem_and_needs_severity(self):
        self.init()
        self.green()
        self.incident()
        self.incident()  # chạy lại: một sự cố tính một lần
        self.assertEqual(self.kinds().count("incident"), 1)
        pm = self.repo / "docs/ops/POST-MORTEM-2026-11-30-x.md"
        pm.write_text(POST_MORTEM.replace("| Mức | SEV2 |", "| Mức | SEV<1/2/3> |"), encoding="utf-8")
        err = self.ok("incident", "check", "docs/ops/POST-MORTEM-2026-11-30-x.md")
        self.assertIn("thiếu mức SEV1…SEV4", err)
        self.assertEqual(self.kinds().count("incident"), 1)

    def test_incident_records_declared_introducing_pr(self):
        """T-5121: `--introduced-by` ghi PR gây lỗi (chuỗi, cùng dạng `ref` của `merged`); khai muộn chỉ cảnh báo."""
        self.init()
        self.green()
        pm = "docs/ops/POST-MORTEM-2026-11-29-cart.md"
        for bad in ("0", "-3", "#12", "abc"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit) as caught:
                run_main("incident", "check", pm, f"--introduced-by={bad}")
            self.assertEqual(caught.exception.code, 2)
        self.assertNotIn("incident", self.kinds())
        self.assertNotIn("sổ lát", self.ok("incident", "check", pm, "--introduced-by", "12"))
        (row,) = [r for r in self.rows() if r["kind"] == "incident"]
        self.assertEqual(row["data"], {"severity": "sev2", "introduced_by": "12"})
        self.assertNotIn("không ghi lại", self.ok("incident", "check", pm, "--introduced-by", "12"))  # cùng PR: im
        err = self.ok("incident", "check", pm, "--introduced-by", "13")
        self.assertIn("đã ghi sổ lát trước đó — không ghi lại PR gây lỗi #13", err)
        self.assertNotIn("không ghi lại", self.ok("incident", "check", pm))  # không khai: không có gì để cảnh báo
        self.assertEqual(self.kinds().count("incident"), 1)

    def test_late_introducing_pr_after_null_only_warns(self):
        self.init()
        self.green()
        self.incident()
        err = self.ok("incident", "check", "docs/ops/POST-MORTEM-2026-11-29-cart.md", "--introduced-by", "7")
        self.assertIn("không ghi lại PR gây lỗi #7", err)
        (row,) = [r for r in self.rows() if r["kind"] == "incident"]
        self.assertIsNone(row["data"]["introduced_by"])


class SliceModuleEdgeTest(SliceSourcesTestBase):
    def test_requirement_text_is_redacted_and_keeps_unicode(self):
        plan = self.repo / "docs/autopilot/PLAN-secret.md"
        plan.write_text("### Lát Ư — đặt token=abc123 cho máy\n- [ ] `T-0100` x — Gate: `true`\n", encoding="utf-8")
        xt_slice.on_init(xt, self.repo, "docs/autopilot/PLAN-secret.md")
        (row,) = self.rows("PLAN-secret/T-0100")
        self.assertNotIn("abc123", row["data"]["text"])
        self.assertTrue(row["data"]["text"].startswith("Lát Ư — đặt"))

    def test_unreadable_plan_and_corrupt_ledger_lines_are_ignored(self):
        err = io.StringIO()
        with redirect_stderr(err):
            xt_slice.on_init(xt, self.repo, "docs/autopilot/missing.md")
        self.assertFalse(self.folder().exists())
        self.folder().mkdir(parents=True)
        deep = "[" * 200_000  # lồng quá sâu: json ném RecursionError (rà #956)
        (self.folder() / "x__T-1.jsonl").write_text(
            f"{{hỏng\n[1]\n{deep}\n" + json.dumps({"kind": "pr"}) + "\n", "utf-8"
        )
        (self.folder() / "y__T-2.jsonl").mkdir()  # không đọc được: bỏ qua
        self.assertEqual(xt_slice.events(xt, self.repo), [])

    def test_pr_without_number_is_ignored(self):
        xt_slice.on_pr(xt, self.repo, {}, {"pr": "", "verdict": "wait"})
        self.assertFalse(self.folder().exists())

    def test_deploy_receipt_without_digest_is_ignored(self):
        xt_slice.on_deploy(xt, self.repo, {"deploy": {"exit_code": 0}, "subject": {}, "result": "deployed"})
        self.assertFalse(self.folder().exists())

    def test_rest_pr_carries_merge_commit(self):
        sha = "f" * 40
        with FakeGh(pull={"merged": True, "state": "closed", "merge_commit_sha": sha}).patch():
            self.assertEqual(xt._pr_rest("7")["mergeCommit"], {"oid": sha})
        with FakeGh(pull={"merge_commit_sha": sha}).patch():  # chưa merge: sha thử nghiệm của GitHub không phải merge
            self.assertNotIn("mergeCommit", xt._pr_rest("7"))

    def test_concurrent_slices_append_without_losing_lines(self):
        """SPEC §3: hai lát song song ghi cùng lúc — mỗi lát một tệp, không mất dòng, không dòng hỏng."""

        def write(sid: str) -> None:
            for i in range(40):
                xt_slice.append(xt, self.repo, sid, "cost", "test", f"{sid}-{i}", {"usd": 1})

        threads = [threading.Thread(target=write, args=(s,)) for s in ("P/T-1", "P/T-2", "P/T-1")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(self.rows("P/T-1")), len(self.rows("P/T-2"))), (80, 40))
        self.assertEqual(xt_flow.read_slices(self.repo)[1], 0)


if __name__ == "__main__":
    unittest.main()
