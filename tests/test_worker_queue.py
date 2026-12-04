"""T-3853 lát 1 (SPEC-factory-parallel §2.3): nhận việc bằng ref, lát kế tiếp, trạng thái quá hạn, trần đọc từ nhánh chính,
chi phí cộng dồn theo trailer."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import xt
import xt_worker as w
from git_fixture import isolated_git_environment

REAL_COMMITTED_KEYS = w.committed_keys

NOW = dt.datetime(2026, 12, 4, 12, 0, tzinfo=dt.timezone.utc)
PLAN = """# PLAN

### Lát A
- [x] `T-0010` Đầu lát A — Gate: `true`
- [ ] `T-0011` Sau trong lát A — Gate: `true`

### Lát B
- [ ] `T-0020` Đầu lát B — Gate: `true`

### Lát C
- [ ] `T-0030` Đầu lát C (sau: T-0020) — Gate: `true`

### Lát D
- [x] `T-0040` Xong hết — Gate: `true`
"""


def ref(first: str, epoch: int, sha: str = "a" * 40, plan: str = "PLAN") -> dict:
    return {"ref": w.ref_name(plan, first, epoch), "object": {"sha": sha}}


class FakeRemote:
    def __init__(self, refs: list[dict] | None = None, result: str = w.CREATED, ahead=(0, None)) -> None:
        self._refs, self.result, self._ahead, self.created = refs or [], result, ahead, []

    def refs(self, plan: str) -> list[dict]:
        return self._refs

    def create_ref(self, name: str, sha: str) -> str:
        self.created.append((name, sha))
        return self.result

    def ahead(self, base_sha: str, sha: str) -> tuple[int, str | None]:
        return self._ahead


class RefTest(unittest.TestCase):
    def test_ref_name_round_trips_and_has_no_time(self) -> None:
        name = w.ref_name("PLAN-x", "T-0010", 3)
        self.assertEqual(name, "refs/heads/xt/PLAN-x/T-0010/r3")
        self.assertEqual(w.parse_ref(name), ("PLAN-x", "T-0010", 3))

    def test_parse_ref_rejects_foreign_refs(self) -> None:
        for bad in (
            None,
            5,
            "refs/heads/main",
            "refs/heads/xt/p/T-1/r0",
            "refs/heads/xt/p/T-1/rx",
            "refs/heads/xt/p/t-1/r1",
        ):
            self.assertIsNone(w.parse_ref(bad))

    def test_claims_keep_highest_epoch_and_skip_junk(self) -> None:
        got = w.claims([ref("T-0010", 1, "1" * 40), ref("T-0010", 2, "2" * 40), ref("T-0010", 1), {"ref": "x"}, "rác"])
        self.assertEqual(got["T-0010"]["epoch"], 2)
        self.assertEqual(got["T-0010"]["sha"], "2" * 40)
        self.assertIsNone(w.claims([{"ref": w.ref_name("p", "T-1", 1), "object": 5}])["T-1"]["sha"])

    def test_claim_outcomes_are_passed_through(self) -> None:
        for result in (w.CREATED, w.EXISTS, w.FAILED):
            remote = FakeRemote(result=result)
            self.assertEqual(w.claim(remote, "PLAN", "T-0020", "b" * 40), result)
            self.assertEqual(remote.created, [("refs/heads/xt/PLAN/T-0020/r1", "b" * 40)])
        self.assertEqual(FakeRemote().create_ref("n", "s"), w.CREATED)


class SliceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plan = self.tmp / "PLAN.md"
        self.plan.write_text(PLAN, encoding="utf-8")

    def test_slices_have_open_tasks_and_external_dependencies(self) -> None:
        got = {s["first"]: s for s in w.slices(xt, self.plan)}
        self.assertEqual(got["T-0010"]["open"], ["T-0011"])
        self.assertEqual(got["T-0030"]["after"], ["T-0020"])
        self.assertEqual(got["T-0040"]["open"], [])
        self.assertEqual(got["T-0010"]["id"], "PLAN/T-0010")

    def test_dependency_inside_the_slice_is_not_external(self) -> None:
        self.plan.write_text(
            "### X\n- [ ] `T-0001` a — Gate: `true`\n- [ ] `T-0002` b (sau: T-0001) — Gate: `true`\n", encoding="utf-8"
        )
        self.assertEqual(w.slices(xt, self.plan)[0]["after"], [])

    def test_next_slice_skips_claimed_done_and_waiting(self) -> None:
        plan = w.slices(xt, self.plan)
        chosen, why = w.next_slice(plan, {})
        self.assertEqual((chosen["first"], why), ("T-0010", ""))
        chosen, _ = w.next_slice(plan, w.claims([ref("T-0010", 1)]))
        self.assertEqual(chosen["first"], "T-0020")  # lát A đã có chủ; lát C chờ B
        self.assertEqual(
            w.next_slice(plan, w.claims([ref("T-0010", 1), ref("T-0020", 1)])), (None, "waiting_dependencies")
        )

    def test_next_slice_reasons(self) -> None:
        plan = w.slices(xt, self.plan)
        self.assertEqual(w.next_slice(plan, {}, max_parallel=0), (None, "max_parallel"))
        held = w.claims([ref("T-0010", 1)])
        self.assertEqual(w.next_slice(plan, held, max_parallel=1), (None, "max_parallel"))
        self.assertIsNotNone(w.next_slice(plan, held, max_parallel=2)[0])
        done = [s for s in plan if s["first"] == "T-0040"]
        self.assertEqual(w.next_slice(done, {}), (None, "no_open_slice"))
        finished = w.claims([ref("T-0040", 1)])
        self.assertEqual(
            w.next_slice(done, finished, max_parallel=1), (None, "no_open_slice")
        )  # lát xong không tính song song


class LimitsTest(unittest.TestCase):
    def test_required_keys_missing_are_errors(self) -> None:
        got, errors = w.limits({})
        self.assertEqual(got, {})
        self.assertEqual(len(errors), 2)
        self.assertEqual(len(w.limits(None)[1]), 2)

    def test_valid_numbers_and_optional_keys(self) -> None:
        got, errors = w.limits({"worker_budget_usd": "12.5", "worker_max_turns": "30", "worker_max_parallel": "2"})
        self.assertEqual(
            (got, errors), ({"worker_budget_usd": 12.5, "worker_max_turns": 30, "worker_max_parallel": 2}, [])
        )

    def test_invalid_values_are_errors_even_for_optional_keys(self) -> None:
        for key, bad in (
            ("worker_budget_usd", "-1"),
            ("worker_budget_usd", "nan"),
            ("worker_budget_usd", "inf"),
            ("worker_max_turns", "1.5"),
            ("worker_max_turns", "x"),
            ("worker_max_reassign", "-2"),
        ):
            base = {"worker_budget_usd": "1", "worker_max_turns": "1"}
            with self.subTest(key=key, bad=bad):
                self.assertEqual(len(w.limits({**base, key: bad})[1]), 1)

    def test_whole_float_for_integer_key_is_accepted(self) -> None:
        self.assertEqual(w.limits({"worker_budget_usd": "1", "worker_max_turns": "3.0"})[0]["worker_max_turns"], 3)


class StatusTest(unittest.TestCase):
    def test_age_and_stale_are_reported_not_acted_on(self) -> None:
        held = w.claims([ref("T-0010", 2, "c" * 40)])
        late = FakeRemote(ahead=(3, "2026-12-02T12:00:00Z"))
        rows = w.status(late, held, "m" * 40, 24, NOW, {"T-0010"})
        self.assertEqual(
            (rows[0]["epoch"], rows[0]["commits"], rows[0]["age_hours"], rows[0]["stale"]), (2, 3, 48.0, True)
        )
        fresh = w.status(FakeRemote(ahead=(1, "2026-12-04T11:00:00+00:00")), held, "m" * 40, 24, NOW, {"T-0010"})
        self.assertEqual((fresh[0]["age_hours"], fresh[0]["stale"], fresh[0]["age_note"]), (1.0, False, "ok"))

    def test_no_worker_commit_means_unknown_age(self) -> None:
        held = w.claims([ref("T-0010", 1)])
        row = w.status(FakeRemote(ahead=(0, "2026-12-01T00:00:00Z")), held, "m" * 40, 24, NOW, {"T-0010"})[0]
        self.assertEqual((row["age_hours"], row["stale"], row["age_note"]), (None, False, "chưa rõ tuổi"))
        bad = w.status(FakeRemote(ahead=(1, "không phải giờ")), held, "m" * 40, 24, NOW, {"T-0010"})[0]
        self.assertIsNone(bad["age_hours"])
        no_sha = w.status(
            FakeRemote(), {"T-0010": {"epoch": 1, "ref": "r", "sha": None}}, "m" * 40, 24, NOW, {"T-0010"}
        )
        self.assertEqual(no_sha[0]["commits"], 0)

    def test_finished_slices_are_not_listed(self) -> None:
        held = w.claims([ref("T-0010", 1), ref("T-0040", 1)])
        self.assertEqual([r["slice"] for r in w.status(FakeRemote(), held, "m" * 40, 24, NOW, {"T-0010"})], ["T-0010"])


class CostTest(unittest.TestCase):
    def test_parse_cost_takes_newest_valid(self) -> None:
        self.assertEqual(w.parse_cost(["", "1.5\n", "9\n"]), 1.5)
        self.assertIsNone(w.parse_cost(["bad\n", "1.5\n"]))  # trailer mới nhất hỏng: không lùi về giá trị cũ
        self.assertIsNone(w.parse_cost(["-1\n", "2\n"]))
        self.assertIsNone(w.parse_cost(["2\nextra\n", "1\n"]))  # nhiều giá trị trong một commit
        self.assertIsNone(w.parse_cost(["", "x"]))
        self.assertIsNone(w.parse_cost(["", "  \n"]))
        self.assertIsNone(w.parse_cost([]))

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()

    def repo(self) -> Path:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(isolated_git_environment())
        for cmd in (("init", "-q", "-b", "main"), ("config", "user.name", "t"), ("config", "user.email", "t@t")):
            self.git(tmp, *cmd)
        (tmp / "f").write_text("0", encoding="utf-8")
        self.git(tmp, "add", ".")
        self.git(tmp, "commit", "-q", "-m", "base")
        return tmp

    def commit(self, repo: Path, msg: str, name: str = "f") -> None:
        (repo / name).write_text(msg, encoding="utf-8")
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-q", "-m", msg)

    def test_last_trailer_on_first_parent_wins_and_lineage_of_main_is_ignored(self) -> None:
        repo = self.repo()
        self.commit(repo, "main-only\n\nXt-Cost-Usd: 99")  # lịch sử nhánh chính không bao giờ được đọc
        self.git(repo, "checkout", "-q", "-b", "w")
        self.commit(repo, "one\n\nXt-Cost-Usd: 1.25", "a")
        self.commit(repo, "two\n\nXt-Cost-Usd: 2.5", "b")
        self.commit(repo, "three, không trailer", "c")
        self.assertEqual(w.spent(xt, repo, "w", "main", 2), 2.5)

    def test_no_trailer_is_none_except_first_turn(self) -> None:
        repo = self.repo()
        self.git(repo, "checkout", "-q", "-b", "w")
        self.commit(repo, "không trailer", "a")
        self.assertIsNone(w.spent(xt, repo, "w", "main", 2))
        self.assertEqual(w.spent(xt, repo, "w", "main", 1), 0.0)

    def test_unreadable_refs_are_none(self) -> None:
        repo = self.repo()
        self.assertIsNone(w.spent(xt, repo, "không-có", "main", 1))
        with unittest.mock.patch.object(
            xt,
            "_git",
            side_effect=[subprocess.CompletedProcess([], 0, "abc\n", ""), subprocess.CompletedProcess([], 1, "", "")],
        ):
            self.assertIsNone(w.spent(xt, repo, "w", "main", 1))


class CommandsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.tmp / "PLAN.md").write_text(PLAN, encoding="utf-8")
        self.enterContext(unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.tmp)}))
        self.enterContext(unittest.mock.patch.object(xt, "progress_base_ref", return_value=None))
        self.keys: dict | None = {}
        self.enterContext(unittest.mock.patch.object(w, "committed_keys", side_effect=lambda *_: self.keys))

    def run_cmd(self, fn, remote: FakeRemote, **kw) -> tuple[int, str, str]:
        args = argparse.Namespace(plan="PLAN.md", json=kw.pop("json", False))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = fn(xt, args, remote, **kw)
        return code, out.getvalue(), err.getvalue()

    def test_next_prints_and_exits_by_result(self) -> None:
        code, out, _ = self.run_cmd(w.cmd_next, FakeRemote())
        self.assertEqual((code, "T-0010" in out), (0, True))
        code, out, _ = self.run_cmd(w.cmd_next, FakeRemote(), json=True)
        self.assertEqual(json.loads(out)["slice"], "PLAN/T-0010")
        busy = FakeRemote([ref("T-0010", 1), ref("T-0020", 1)])
        code, out, _ = self.run_cmd(w.cmd_next, busy)
        self.assertEqual((code, "waiting_dependencies" in out), (1, True))
        code, out, _ = self.run_cmd(w.cmd_next, busy, json=True)
        self.assertEqual((code, json.loads(out)["slice"]), (1, None))

    def test_next_reads_max_parallel_from_main_only(self) -> None:
        keys = {"worker_max_parallel": "1", "worker_budget_usd": "1", "worker_max_turns": "1"}
        with unittest.mock.patch.object(w, "committed_keys", return_value=keys):
            code, out, _ = self.run_cmd(w.cmd_next, FakeRemote([ref("T-0010", 1)]))
        self.assertEqual((code, "max_parallel" in out), (1, True))

    def test_next_refuses_when_the_parallel_ceiling_cannot_be_read(self) -> None:
        for keys in (None, {"worker_max_parallel": "abc"}, {"worker_max_parallel": "-1"}):
            self.keys = keys
            code, out, err = self.run_cmd(w.cmd_next, FakeRemote())
            self.assertEqual((code, out, "worker_max_parallel" in err), (2, "", True))
        self.keys = {"worker_budget_usd": "1"}  # thiếu khoá bắt buộc khác là việc của loop run, không chặn next
        self.assertEqual(self.run_cmd(w.cmd_next, FakeRemote())[0], 0)

    def test_status_and_next_survive_gh_failures_and_bad_json(self) -> None:
        class BadAhead(FakeRemote):
            def ahead(self, base_sha: str, sha: str) -> tuple[int, str | None]:
                raise xt.PrInputError("compare 404")

        class BadJson(FakeRemote):
            def refs(self, plan: str) -> list[dict]:
                raise ValueError("không phải JSON")

        with unittest.mock.patch.object(w, "_main_sha", return_value=("origin/main", "m" * 40)):
            self.assertEqual(self.run_cmd(w.cmd_status, BadAhead([ref("T-0010", 1)]), now=NOW)[0], 2)
            self.assertEqual(self.run_cmd(w.cmd_status, BadJson(), now=NOW)[0], 2)
        self.assertEqual(self.run_cmd(w.cmd_next, BadJson())[0], 2)

    def test_naive_commit_date_is_read_as_utc(self) -> None:
        self.assertEqual(w._age_hours("2026-12-04T00:00:00", NOW), 12.0)

    def test_missing_plan_and_gh_errors_exit_2(self) -> None:
        args = argparse.Namespace(plan="không-có.md", json=False)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(w.cmd_next(xt, args), 2)
            self.assertEqual(w.cmd_status(xt, args), 2)
        self.assertIn("không thấy PLAN", err.getvalue())

        class Broken(FakeRemote):
            def refs(self, plan: str) -> list[dict]:
                raise xt.PrInputError("gh hỏng")

        self.assertEqual(self.run_cmd(w.cmd_next, Broken())[0], 2)
        with unittest.mock.patch.object(w, "_main_sha", return_value=("origin/main", "m" * 40)):
            self.assertEqual(self.run_cmd(w.cmd_status, Broken(), now=NOW)[0], 2)

    def test_status_needs_main_and_prints_rows(self) -> None:
        code, _, err = self.run_cmd(w.cmd_status, FakeRemote(), now=NOW)
        self.assertEqual(code, 2)
        self.assertIn("nhánh chính", err)
        remote = FakeRemote([ref("T-0010", 1)], ahead=(2, "2026-12-01T00:00:00Z"))
        with unittest.mock.patch.object(w, "_main_sha", return_value=("origin/main", "m" * 40)):
            code, out, _ = self.run_cmd(w.cmd_status, remote, now=NOW)
            self.assertEqual((code, "QUÁ HẠN" in out), (0, True))
            code, out, _ = self.run_cmd(w.cmd_status, remote, now=NOW, json=True)
            self.assertTrue(json.loads(out)[0]["stale"])
            (self.tmp / "xt.yaml").write_text("worker_stale_hours: 999\n", encoding="utf-8")
            self.assertNotIn("QUÁ HẠN", self.run_cmd(w.cmd_status, remote, now=NOW)[1])

    def test_main_sha_and_committed_keys_read_the_remote_branch(self) -> None:
        with unittest.mock.patch.object(xt, "progress_base_ref", return_value="origin/main"):
            shown = subprocess.CompletedProcess([], 0, "worker_budget_usd: 5\n", "")
            with unittest.mock.patch.object(xt, "_git", return_value=shown):
                self.assertEqual(REAL_COMMITTED_KEYS(xt, self.tmp)["worker_budget_usd"], "5")
            failed = subprocess.CompletedProcess([], 128, "", "x")
            with unittest.mock.patch.object(xt, "_git", return_value=failed):
                self.assertIsNone(REAL_COMMITTED_KEYS(xt, self.tmp))
                self.assertIsNone(w._main_sha(xt, self.tmp))
        self.assertIsNone(REAL_COMMITTED_KEYS(xt, self.tmp))

    def test_default_plan_comes_from_loop_state(self) -> None:
        args = argparse.Namespace(plan=None, json=False)
        with unittest.mock.patch.object(xt, "read_state", return_value={"plan": "PLAN.md"}):
            self.assertEqual(w._context(xt, args)[2], "PLAN")
        with unittest.mock.patch.object(xt, "read_state", return_value=None), contextlib.redirect_stderr(io.StringIO()):
            self.assertIsNone(w._context(xt, args))  # PLAN mặc định không có trong repo tạm


class GhRemoteTest(unittest.TestCase):
    def run_gh(self, code: int, stderr: str = "") -> str:
        done = subprocess.CompletedProcess([], code, "", stderr)
        with unittest.mock.patch.object(subprocess, "run", return_value=done):
            return w.GhRemote(xt).create_ref("refs/heads/xt/p/T-1/r1", "a" * 40)

    def test_create_ref_maps_http_outcomes(self) -> None:
        self.assertEqual(self.run_gh(0), w.CREATED)
        self.assertEqual(self.run_gh(1, "gh: Reference already exists (HTTP 422)"), w.EXISTS)
        self.assertEqual(self.run_gh(1, "HTTP 422 something else"), w.FAILED)
        self.assertEqual(self.run_gh(1, "HTTP 500"), w.FAILED)

    def test_create_ref_network_errors_are_failed(self) -> None:
        for exc in (OSError("không có gh"), subprocess.TimeoutExpired("gh", 1)):
            with unittest.mock.patch.object(subprocess, "run", side_effect=exc):
                self.assertEqual(w.GhRemote(xt).create_ref("n", "s"), w.FAILED)

    def test_refs_flatten_pages_and_ahead_reads_compare(self) -> None:
        pages = [[{"ref": "a"}, "rác"], {"x": 1}, [{"ref": "b"}]]
        with unittest.mock.patch.object(xt, "_gh_api", return_value=pages):
            self.assertEqual(w.GhRemote(xt).refs("PLAN"), [{"ref": "a"}, {"ref": "b"}])
        compare = {
            "ahead_by": 2,
            "commits": [{"commit": {"committer": {"date": "d1"}}}, {"commit": {"committer": {"date": "d2"}}}],
        }
        with unittest.mock.patch.object(xt, "_gh_one", return_value=compare):
            self.assertEqual(w.GhRemote(xt).ahead("m", "s"), (2, "d2"))
        with unittest.mock.patch.object(xt, "_gh_one", return_value={}):
            self.assertEqual(w.GhRemote(xt).ahead("m", "s"), (0, None))
        weird = {"ahead_by": "2", "commits": [{"commit": {"committer": {"date": 5}}}]}
        with unittest.mock.patch.object(xt, "_gh_one", return_value=weird):
            self.assertEqual(w.GhRemote(xt).ahead("m", "s"), (0, None))


class ParserTest(unittest.TestCase):
    def test_worker_subcommands_are_registered(self) -> None:
        parser = xt.build_parser()
        for sub in ("next", "status"):
            args = parser.parse_args(["worker", sub, "--json", "--plan", "P.md"])
            self.assertEqual((args.worker_cmd, args.json, args.plan), (sub, True, "P.md"))

    def test_limit_keys_are_human_only_in_xt_py(self) -> None:
        for key in w.LIMIT_KEYS:
            self.assertIn(key, xt.HARD_GATED_KEYS)


if __name__ == "__main__":
    unittest.main()
