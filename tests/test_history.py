"""Kiểm sổ lịch sử chạy gate/test/CI (T-5251, D-710)."""

from __future__ import annotations

import argparse
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import xt_history as h

T0 = 1_780_000_000.0  # 2026-05-28


def ns(**kw: Any) -> argparse.Namespace:
    base: dict[str, Any] = {
        "task": "gate",
        "exit_code": 0,
        "start": T0 - 5,
        "cpu_times": "0m2.5s 0m0.5s",
        "phase": "gate",
    }
    return argparse.Namespace(**{**base, **kw})


def run_cli(argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch.dict("os.environ", env or {}):
        rc = h.main(argv)
    return rc, out.getvalue(), err.getvalue()


def fake_gh(stdout: str, code: int = 0) -> Any:
    return lambda *a, **k: SimpleNamespace(returncode=code, stdout=stdout)


class SmallTests(unittest.TestCase):
    def test_clean_redacts_and_flattens(self) -> None:
        out = h.clean("a\nb token=abc123secretvalue")
        self.assertNotIn("\n", out)
        self.assertNotIn("abc123secretvalue", out)
        self.assertEqual(len(h.clean("x" * 500)), h.MAX_TEXT)

    def test_machine_class_separates_cpu_counts(self) -> None:
        self.assertEqual(h.machine_class(6), "cpu6")
        self.assertEqual(h.machine_class(20), "cpu20")
        self.assertEqual(h.machine_class(0), "cpuunknown")
        self.assertRegex(h.machine_class(), h.CLASS_RE)

    def test_parse_times(self) -> None:
        self.assertEqual(h.parse_times("1m2.5s 0m0,25s"), 62.75)
        self.assertEqual(h.parse_times(""), "unknown")
        self.assertEqual(h.parse_times("junk"), "unknown")

    def test_seal_keeps_explicit_id_and_is_stable(self) -> None:
        self.assertEqual(h.seal({"id": "x", "a": 1})["id"], "x")
        self.assertEqual(h.seal({"a": 1}), h.seal({"a": 1}))
        self.assertNotEqual(h.seal({"a": 1})["id"], h.seal({"a": 2})["id"])

    def test_git_branch(self) -> None:
        self.assertEqual(h.git_branch(lambda *a, **k: SimpleNamespace(stdout="feat/x\n")), "feat/x")
        self.assertEqual(h.git_branch(lambda *a, **k: SimpleNamespace(stdout="\n")), "unknown")

        def boom(*a: Any, **k: Any) -> Any:
            raise OSError("no git")

        self.assertEqual(h.git_branch(boom), "unknown")

    def test_ledger_path(self) -> None:
        self.assertEqual(h.ledger_path({}), h.LEDGER)
        self.assertEqual(h.ledger_path({"XT_HISTORY_FILE": "/x/y"}), Path("/x/y"))


class RecordTests(unittest.TestCase):
    def test_make_record_has_no_host_path_or_argv(self) -> None:
        rec = h.make_record(ns(), T0, "abc", "feat/x")
        self.assertEqual(rec["wall_seconds"], 5.0)
        self.assertEqual(rec["cpu_seconds"], 3.0)
        self.assertEqual(rec["task"], "gate")
        self.assertEqual(rec["ts"], h.stamp(T0))
        self.assertIn("cpus_affinity", rec["grant"])
        self.assertRegex(rec["machine_class"], h.CLASS_RE)
        blob = json.dumps(rec)
        for bad in ("argv", "hostname", "/home"):
            self.assertNotIn(bad, blob)

    def test_make_record_unknowns(self) -> None:
        rec = h.make_record(ns(start=None, phase="", cpu_times=""), T0, "abc", "b")
        self.assertEqual((rec["wall_seconds"], rec["cpu_seconds"], rec["phase"]), ("unknown",) * 3)

    def test_record_appends_and_fail_open(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d) / "sub" / "runs.jsonl"
            env = {"XT_HISTORY_FILE": str(ledger)}
            self.assertEqual(h.cmd_record(ns(), env, T0), 0)
            self.assertEqual(h.cmd_record(ns(exit_code=1), env, T0 + 1), 0)
            self.assertEqual(len(h.read_lines(ledger)), 2)
            self.assertEqual(oct(ledger.stat().st_mode & 0o777), "0o600")

    def test_record_skips_unknown_task_and_off(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d) / "r.jsonl"
            env = {"XT_HISTORY_FILE": str(ledger)}
            h.cmd_record(ns(task="lint"), env, T0)
            h.cmd_record(ns(), {**env, "XT_HISTORY": "off"}, T0)
            self.assertFalse(ledger.exists())

    def test_record_write_error_is_swallowed(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / "file"
            blocker.write_text("x")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = h.cmd_record(ns(), {"XT_HISTORY_FILE": str(blocker / "runs.jsonl")}, T0)
            self.assertEqual(rc, 0)
            self.assertIn("không ghi được", err.getvalue())


class ShardTests(unittest.TestCase):
    def write_ledger(self, d: Path) -> dict[str, str]:
        ledger = d / "runs.jsonl"
        for i, cls in enumerate(("cpu6", "cpu20")):
            rec = h.make_record(ns(), T0 + i, "abc", "b")
            rec["machine_class"] = cls
            rec["id"] = f"r{i}"
            h.append_line(ledger, rec)
        with ledger.open("a") as fh:
            fh.write("not json\n[1]\n" + json.dumps({"ts": "x", "machine_class": "BAD/../"}) + "\n")
            fh.write(json.dumps({"ts": "oops", "machine_class": "cpu6", "id": "z"}) + "\n")
        return {"XT_HISTORY_FILE": str(ledger)}

    def test_export_splits_by_class_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            env = self.write_ledger(Path(d))
            out = Path(d) / "shards"
            rc, text, _ = run_cli(["export", "--out", str(out)], env)
            self.assertEqual(rc, 0)
            self.assertIn("2 shard đổi", text)
            names = sorted(p.name for p in out.glob("*.jsonl"))
            self.assertEqual(names, ["cpu20-2026-05.jsonl", "cpu6-2026-05.jsonl"])
            self.assertEqual(len(h.read_lines(out / "cpu6-2026-05.jsonl")), 1)
            snapshot = (out / "cpu6-2026-05.jsonl").read_text()
            _, text2, _ = run_cli(["export", "--out", str(out)], env)
            self.assertIn("0 shard đổi", text2)
            self.assertEqual((out / "cpu6-2026-05.jsonl").read_text(), snapshot)

    def test_export_missing_ledger_and_io_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            env = {"XT_HISTORY_FILE": str(Path(d) / "none.jsonl")}
            rc, text, _ = run_cli(["export", "--out", str(Path(d) / "o")], env)
            self.assertEqual((rc, "0 bản ghi" in text), (0, True))
            env = self.write_ledger(Path(d))
            blocker = Path(d) / "f"
            blocker.write_text("x")
            rc, _, err = run_cli(["export", "--out", str(blocker / "o")], env)
            self.assertEqual(rc, 1)
            self.assertIn("xuất lỗi", err)

    def test_write_atomic_cleans_tmp_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "a.jsonl"
            with mock.patch("os.replace", side_effect=OSError("x")), self.assertRaises(OSError):
                h.write_atomic(path, [{"a": 1}])
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_merge_dedups_and_sorts(self) -> None:
        a = {"ts": "2026-05-02T00:00:00Z", "id": "a"}
        b = {"ts": "2026-05-01T00:00:00Z", "id": "b"}
        self.assertEqual([r["id"] for r in h.merge([a], [b, a])], ["b", "a"])


class CiTests(unittest.TestCase):
    RUN = {
        "databaseId": 42,
        "headSha": "abc",
        "headBranch": "main",
        "workflowName": "CI",
        "conclusion": "failure",
        "createdAt": "2026-05-28T01:00:00Z",
        "startedAt": "2026-05-28T01:00:10Z",
        "updatedAt": "2026-05-28T01:05:10Z",
        "event": "push",
        "attempt": 2,
    }

    def test_ci_record(self) -> None:
        rec = h.ci_record(self.RUN)
        assert rec is not None
        self.assertEqual((rec["id"], rec["wall_seconds"], rec["machine_class"]), ("ci-42-2", 300.0, "ci"))
        sparse = h.ci_record({"databaseId": 1, "createdAt": "2026-05-28T01:00:00Z"})
        assert sparse is not None
        self.assertEqual((sparse["wall_seconds"], sparse["task"], sparse["conclusion"]), ("unknown",) * 3)
        self.assertIsNone(h.ci_record("x"))
        self.assertIsNone(h.ci_record({"databaseId": "1"}))
        self.assertIsNone(h.ci_record({"databaseId": 1, "createdAt": "bad"}))

    def test_import_idempotent_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "s"
            payload = json.dumps([self.RUN, {"databaseId": "bad"}])
            self.assertEqual(h.cmd_ci_import(argparse.Namespace(out=str(out), limit=5), fake_gh(payload)), 0)
            first = (out / "ci-2026-05.jsonl").read_text()
            buf = io.StringIO()
            with redirect_stdout(buf):
                h.cmd_ci_import(argparse.Namespace(out=str(out), limit=5), fake_gh(payload))
            self.assertIn("0 shard đổi", buf.getvalue())
            self.assertEqual((out / "ci-2026-05.jsonl").read_text(), first)
            env = {"XT_HISTORY_FILE": str(Path(d) / "none")}
            _, table, _ = run_cli(["summary", "--out", str(out)], env)
            self.assertIn("CI", table)
            self.assertIn("300.0", table)

    def test_incomplete_run_is_skipped_in_both_orders(self) -> None:
        running = {**self.RUN, "status": "in_progress", "conclusion": ""}
        done = {**self.RUN, "status": "completed"}
        self.assertIsNone(h.ci_record(running))
        self.assertIsNotNone(h.ci_record(done))
        for first, second in ((running, done), (done, running)):
            with tempfile.TemporaryDirectory() as d:
                out = Path(d) / "s"
                for run in (first, second):
                    h.cmd_ci_import(argparse.Namespace(out=str(out), limit=5), fake_gh(json.dumps([run])))
                recs = h.read_lines(out / "ci-2026-05.jsonl")
                self.assertEqual([r["conclusion"] for r in recs], ["failure"])

    def test_import_errors(self) -> None:
        for runner in (fake_gh("", 1), fake_gh("not json"), fake_gh('{"a":1}')):
            err = io.StringIO()
            with redirect_stderr(err):
                rc = h.cmd_ci_import(argparse.Namespace(out="x", limit=1), runner)
            self.assertEqual(rc, 1)
            self.assertIn("ci-import lỗi", err.getvalue())

        def missing(*a: Any, **k: Any) -> Any:
            raise FileNotFoundError("gh")

        with redirect_stderr(io.StringIO()):
            self.assertEqual(h.cmd_ci_import(argparse.Namespace(out="x", limit=1), missing), 1)

        def slow(*a: Any, **k: Any) -> Any:
            raise subprocess.TimeoutExpired("gh", 1)

        with redirect_stderr(io.StringIO()):
            self.assertEqual(h.cmd_ci_import(argparse.Namespace(out="x", limit=1), slow), 1)

    def test_fetch_runs_builds_command(self) -> None:
        seen: list[Any] = []

        def runner(cmd: Any, **k: Any) -> Any:
            seen.append(cmd)
            return SimpleNamespace(returncode=0, stdout="[]")

        self.assertEqual(h.fetch_runs(7, runner), [])
        self.assertEqual(seen[0][:3], ["gh", "run", "list"])
        self.assertIn("7", seen[0])


class SummaryTests(unittest.TestCase):
    def test_empty(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            _, text, _ = run_cli(["summary", "--out", d], {"XT_HISTORY_FILE": str(Path(d) / "n")})
            self.assertIn("chưa có bản ghi", text)

    def test_classes_do_not_mix(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d) / "r.jsonl"
            for i, (cls, wall, code) in enumerate((("cpu6", 100.0, 0), ("cpu6", 200.0, 1), ("cpu20", 10.0, 0))):
                rec = h.make_record(ns(exit_code=code), T0 + i, "abc", "b")
                rec.update(machine_class=cls, wall_seconds=wall, cpu_seconds="unknown", id=f"i{i}")
                h.append_line(ledger, rec)
            _, text, _ = run_cli(["summary", "--out", str(Path(d) / "s")], {"XT_HISTORY_FILE": str(ledger)})
            lines = {ln.split()[1]: ln.split() for ln in text.splitlines()[1:]}
            self.assertEqual(lines["cpu6"][2:5], ["2", "1", "150.0"])
            self.assertEqual(lines["cpu20"][2:5], ["1", "0", "10.0"])

    def test_red_conclusions_count(self) -> None:
        recs = [
            {"task": "CI", "machine_class": "ci", "conclusion": c}
            for c in ("success", "failure", "cancelled", "timed_out", "startup_failure", "skipped")
        ]
        self.assertEqual(h.summary_rows(recs)[0][3], "4")

    def test_number_rejects_bool_and_str(self) -> None:
        self.assertIsNone(h.number(True))
        self.assertIsNone(h.number("1"))
        self.assertEqual(h.number(3), 3.0)


class DevTaskHookTests(unittest.TestCase):
    """Chạy thật móc ghi sổ trong bản chép của dev-task.sh (tác vụ `test` khai báo trong xt.yaml)."""

    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(ROOT / "scripts", self.tmp / "scripts", ignore=shutil.ignore_patterns("__pycache__"))

    def run_task(self, cmd: str, **env: str) -> tuple[int, list[dict[str, Any]]]:
        (self.tmp / "xt.yaml").write_text(f"test: {cmd}\n", encoding="utf-8")
        base = {k: v for k, v in os.environ.items() if k not in ("CI", "XT_HISTORY", "XT_HISTORY_FILE")}
        base.update(CLAUDE_PROJECT_DIR=str(self.tmp), XT_CPU_SHARE="off")
        sub = self.tmp / "sub"
        sub.mkdir(exist_ok=True)
        done = subprocess.run(
            ["bash", str(self.tmp / "scripts" / "dev-task.sh"), "test"],
            capture_output=True,
            text=True,
            cwd=sub,
            env={**base, **env},
            timeout=120,
        )
        return done.returncode, h.read_lines(self.tmp / ".xt-history" / "runs.jsonl")

    def test_records_exit_code_cpu_and_root_ledger(self) -> None:
        burn = "python3 -c 'sum(range(30000000)); raise SystemExit(7)'"
        rc, recs = self.run_task(f'sh -c "{burn}"')
        self.assertEqual(rc, 7)
        self.assertEqual(len(recs), 1)  # ghi ở gốc dự án dù chạy từ thư mục con
        self.assertEqual((recs[0]["task"], recs[0]["exit_code"]), ("test", 7))
        self.assertGreater(recs[0]["cpu_seconds"], 0)

    def test_green_exit_code_is_kept(self) -> None:
        rc, recs = self.run_task("sh -c 'exit 0'")
        self.assertEqual((rc, len(recs)), (0, 1))

    def test_off_and_ci_do_not_record(self) -> None:
        self.assertEqual(self.run_task("sh -c 'exit 0'", XT_HISTORY="off"), (0, []))
        self.assertEqual(self.run_task("sh -c 'exit 0'", CI="1"), (0, []))


class MainTests(unittest.TestCase):
    def test_main_dispatch_record_and_ci(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            env = {"XT_HISTORY_FILE": str(Path(d) / "r.jsonl")}
            rc, _, _ = run_cli(["record", "--task", "test", "--exit-code", "0", "--start", "1"], env)
            self.assertEqual(rc, 0)
            self.assertEqual(len(h.read_lines(Path(d) / "r.jsonl")), 1)
            with mock.patch.object(h, "fetch_runs", return_value=[]):  # không gọi gh thật
                rc, text, _ = run_cli(["ci-import", "--out", str(Path(d) / "s")], env)
            self.assertEqual((rc, "0 lần chạy" in text), (0, True))

    def test_script_entry(self) -> None:
        scripts = str(ROOT / "scripts")
        for path in ([p for p in sys.path if p != scripts], [scripts, *sys.path]):  # chưa có và đã có thư mục script
            with tempfile.TemporaryDirectory() as d:
                ledger = Path(d) / "r.jsonl"
                argv = ["xt_history.py", "record", "--task", "gate", "--exit-code", "3"]
                with (
                    mock.patch.object(sys, "argv", argv),
                    mock.patch.object(sys, "path", path),
                    mock.patch.dict("os.environ", {"XT_HISTORY_FILE": str(ledger)}),
                    self.assertRaises(SystemExit) as ctx,
                ):
                    runpy.run_path(str(ROOT / "scripts" / "xt_history.py"), run_name="__main__")
                self.assertEqual(ctx.exception.code, 0)
                self.assertEqual(h.read_lines(ledger)[0]["exit_code"], 3)


if __name__ == "__main__":
    unittest.main()
