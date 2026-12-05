"""ADR-0120 (D-671): `loop wait` cho Stop hook để phiên dừng khi chờ việc nền, không tính vòng."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import xt
import xt_loop_wait as lw
from test_xt_cli import TmpRepoCase, run_main

PLAN = "- [ ] `T-001` việc một — Gate: `true`\n- [ ] `T-002` việc hai — Gate: `true`\n"
SESSION = "11111111-aaaa-bbbb-cccc-000000000001"
OTHER = "22222222-aaaa-bbbb-cccc-000000000002"
T0 = dt.datetime(2026, 11, 30, 12, 0, 0, tzinfo=dt.timezone.utc)
LIVE, DEAD = 424242, 434343  # pid giả: `alive` được vá theo tập này


def fake_alive(pid: int) -> bool:
    return pid == LIVE


class LoopWaitCase(TmpRepoCase):
    def setUp(self) -> None:
        super().setUp()
        (self.tmp / "docs" / "autopilot").mkdir(parents=True)
        (self.tmp / "docs" / "autopilot" / "PLAN.md").write_text(PLAN, encoding="utf-8")
        env = {"CLAUDE_PROJECT_DIR": str(self.tmp), "CLAUDE_CODE_SESSION_ID": SESSION}
        self.enterContext(unittest.mock.patch.dict(os.environ, env))
        self.clock = [T0]
        self.enterContext(unittest.mock.patch.object(lw, "_now", lambda: self.clock[0]))
        self.enterContext(unittest.mock.patch.object(lw, "alive", fake_alive))
        self.assertEqual(run_main("loop", "init")[0], 0)

    def state(self) -> dict:
        return xt.read_state(self.tmp) or {}

    def wait(self, *extra: str) -> tuple[int, str, str]:
        return run_main("loop", "wait", *extra)

    def stop(self, payload: str = "{}") -> tuple[str, int]:
        rc, out, _ = run_main("loop", "hook-stop", stdin=payload)
        return out, rc

    def log(self) -> list[str]:
        p = self.tmp / ".autopilot" / xt.STOP_LOG_FILE
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    def later(self, seconds: int) -> None:
        self.clock[0] = T0 + dt.timedelta(seconds=seconds)


class LoopWaitCommandTest(LoopWaitCase):
    def test_default_ttl_and_status(self) -> None:
        rc, out, _ = self.wait("--reason", "  CI #12 ")
        self.assertEqual(rc, 0)
        self.assertIn("2026-11-30T12:15:00+00:00", out)
        w = self.state()["wait"]
        self.assertEqual(w, {"reason": "CI #12", "since": T0.isoformat(), "until": "2026-11-30T12:15:00+00:00"})
        rc, out, _ = run_main("loop", "status")
        self.assertIn("chờ việc nền tới 2026-11-30T12:15:00+00:00: CI #12", out)
        rc, out, _ = run_main("loop", "status", "--json")
        self.assertEqual(json.loads(out)["wait"], w)

    def test_ttl_clamped_without_pid(self) -> None:
        rc, out, _ = self.wait("--reason", "CI", "--ttl", "5000")
        self.assertEqual(rc, 0)
        self.assertIn("kẹp về 900", out)
        self.assertEqual(self.state()["wait"]["until"], "2026-11-30T12:15:00+00:00")

    def test_ttl_clamped_to_hard_cap_with_pid(self) -> None:
        self.assertEqual(self.wait("--reason", "merge-watch", "--pid", str(LIVE), "--ttl", "9999")[0], 0)
        w = self.state()["wait"]
        self.assertEqual((w["pid"], w["until"]), (LIVE, "2026-11-30T13:00:00+00:00"))
        self.assertEqual(self.wait("--reason", "ngắn", "--ttl", "60")[0], 0)
        self.assertEqual(self.state()["wait"]["until"], "2026-11-30T12:01:00+00:00")

    def test_rejections(self) -> None:
        cases = {
            ("--pid", str(DEAD)): "không phải tiến trình đang sống",
            ("--ttl", "0"): "--ttl phải > 0",
        }
        for extra, msg in cases.items():
            with self.subTest(extra):
                rc, _, err = self.wait("--reason", "x", *extra)
                self.assertEqual(rc, 2)
                self.assertIn(msg, err)
        rc, _, err = self.wait("--reason", "   ")
        self.assertEqual((rc, "thiếu --reason" in err), (2, True))
        rc, _, err = self.wait()
        self.assertEqual((rc, "thiếu --reason" in err), (2, True))
        self.assertNotIn("wait", self.state())

    def test_rejected_when_loop_not_running(self) -> None:
        run_main("loop", "stop", "--reason", "xong")
        rc, _, err = self.wait("--reason", "CI")
        self.assertEqual(rc, 2)
        self.assertIn("không chạy", err)

    def test_rejected_when_waits_used_up(self) -> None:
        xt.write_state({**self.state(), "waits_granted": 2, "max_waits": 2}, self.tmp)
        rc, _, err = self.wait("--reason", "CI")
        self.assertEqual(rc, 2)
        self.assertIn("2/2", err)

    def test_clear(self) -> None:
        self.wait("--reason", "CI")
        rc, out, _ = self.wait("--clear")
        self.assertEqual((rc, "đã xoá" in out), (0, True))
        self.assertNotIn("wait", self.state())
        rev = self.state()["rev"]
        self.assertEqual(self.wait("--clear")[0], 0)  # không có khoá: không ghi
        self.assertEqual(self.state()["rev"], rev)

    def test_write_error_and_race(self) -> None:
        with unittest.mock.patch.object(xt, "update_loop_state", side_effect=xt.StateRevConflict("lệch")):
            rc, _, err = self.wait("--reason", "CI")
        self.assertEqual(rc, 2)
        self.assertIn("không ghi được state", err)
        with unittest.mock.patch.object(xt, "update_loop_state", return_value=None):  # vòng dừng giữa chừng
            rc, _, err = self.wait("--reason", "CI")
        self.assertEqual(rc, 2)
        self.assertIn("vòng vừa dừng", err)

    def test_stopped_between_check_and_write_does_not_write(self) -> None:
        real = xt.read_state

        def stale(
            base: Path | None = None,
        ) -> dict | None:  # lệnh đọc thấy vòng chạy, `loop stop` chen vào trước khi ghi
            st = real(base)
            xt.write_state({**(st or {}), "active": False}, self.tmp)
            return st

        err = io.StringIO()
        with unittest.mock.patch.object(xt, "read_state", side_effect=stale), contextlib.redirect_stderr(err):
            rc = lw.command(xt, argparse.Namespace(clear=False, reason="CI", ttl=60, pid=None), self.tmp)
        self.assertEqual(rc, 2)
        self.assertIn("vòng vừa dừng", err.getvalue())
        self.assertNotIn("wait", self.state())


class LoopWaitStopHookTest(LoopWaitCase):
    def test_valid_wait_lets_stop_without_iteration(self) -> None:
        self.wait("--reason", "CI #12")
        for n in (1, 2):
            self.assertEqual(self.stop(json.dumps({"session_id": SESSION})), ("", 0))
            st = self.state()
            self.assertEqual((st["iterations"], st["waits_granted"], st["active"]), (0, n, True))
        self.assertEqual(len(self.log()), 2)
        self.assertIn("cho dừng chờ (2)", self.log()[1])

    def test_expired_wait_blocks_and_is_removed(self) -> None:
        self.wait("--reason", "CI")
        self.later(900)
        out, rc = self.stop()
        self.assertEqual((rc, json.loads(out)["decision"]), (0, "block"))
        st = self.state()
        self.assertEqual((st["iterations"], "wait" in st), (1, False))
        self.assertIn("hết hạn", self.log()[0])

    def test_dead_pid_blocks(self) -> None:
        self.wait("--reason", "subagent", "--pid", str(LIVE), "--ttl", "3000")
        self.assertEqual(self.stop(), ("", 0))
        with unittest.mock.patch.object(lw, "alive", lambda pid: False):
            out, _ = self.stop()
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertIn("đã kết thúc", self.log()[-1])
        self.assertNotIn("wait", self.state())

    def test_max_waits_cap(self) -> None:
        xt.write_state({**self.state(), "max_waits": 2}, self.tmp)
        self.wait("--reason", "CI")
        self.assertEqual(self.stop(), ("", 0))
        self.assertEqual(self.stop(), ("", 0))
        out, _ = self.stop()
        self.assertEqual(json.loads(out)["decision"], "block")
        st = self.state()
        self.assertEqual((st["waits_granted"], st["iterations"], "wait" in st), (2, 1, False))
        self.assertIn("2/2", self.log()[-1])

    def test_stop_hook_active_turn_is_granted(self) -> None:
        """D-677: lượt do chính Stop hook kích vẫn được cho dừng khi khoá chờ hợp lệ."""
        self.wait("--reason", "CI")
        self.assertEqual(self.stop(json.dumps({"stop_hook_active": True, "session_id": SESSION})), ("", 0))
        st = self.state()
        self.assertEqual((st["iterations"], st["waits_granted"], "wait" in st), (0, 1, True))

    def test_stop_hook_active_turn_with_expired_wait_blocks(self) -> None:
        self.wait("--reason", "CI")
        self.later(901)
        out, _ = self.stop(json.dumps({"stop_hook_active": True}))
        self.assertEqual(json.loads(out)["decision"], "block")
        st = self.state()
        self.assertEqual((st["iterations"], st.get("waits_granted"), "wait" in st), (1, None, False))

    def test_other_session_untouched(self) -> None:
        self.wait("--reason", "CI")
        self.assertEqual(self.stop(json.dumps({"session_id": OTHER})), ("", 0))
        st = self.state()
        self.assertEqual((st["iterations"], st.get("waits_granted")), (0, None))
        self.assertIn("phiên", self.log()[0])

    def test_garbage_stdin_fails_open_without_consuming_wait(self) -> None:
        self.wait("--reason", "CI")
        for payload in ("rác {", "[1]"):
            with self.subTest(payload):
                self.assertEqual(self.stop(payload), ("", 0))
        st = self.state()
        self.assertEqual((st["iterations"], st.get("waits_granted")), (0, None))

    def test_no_wait_blocks_as_before(self) -> None:
        out, _ = self.stop()
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertIn("loop wait --reason", json.loads(out)["reason"])
        self.assertEqual(self.log(), [])

    def test_broken_wait_record(self) -> None:
        for bad in ("chuỗi", {"until": "không-phải-giờ"}, {"until": "2026-11-30T13:00:00"}, {"until": None}):
            with self.subTest(bad):
                xt.write_state({**self.state(), "wait": bad}, self.tmp)
                out, _ = self.stop()
                self.assertEqual(json.loads(out)["decision"], "block")
                self.assertNotIn("wait", self.state())

    def test_non_int_pid_in_state(self) -> None:
        xt.write_state({**self.state(), "wait": {"until": "2026-11-30T12:10:00+00:00", "pid": "1"}}, self.tmp)
        out, _ = self.stop()
        self.assertEqual(json.loads(out)["decision"], "block")

    def test_lock_error_falls_back_to_normal_path(self) -> None:
        self.wait("--reason", "CI")
        with unittest.mock.patch.object(xt, "update_state", side_effect=xt.StateRevConflict("lệch")):
            self.assertFalse(lw.grant(xt, self.tmp))
        with unittest.mock.patch.object(xt, "update_state", side_effect=lambda base, fn: fn({}) or {}):
            self.assertFalse(lw.grant(xt, self.tmp))  # vòng/khoá mất giữa đọc và khoá: không quyết gì
        self.assertTrue(lw.grant(xt, self.tmp))

    def test_log_write_error_is_ignored(self) -> None:
        self.wait("--reason", "CI")
        with unittest.mock.patch.object(xt, "_append_line", side_effect=OSError("đầy")):
            self.assertTrue(lw.grant(xt, self.tmp))
        self.assertEqual(self.state()["waits_granted"], 1)

    def test_inactive_loop_not_granted(self) -> None:
        self.wait("--reason", "CI")
        xt.write_state({**self.state(), "active": False}, self.tmp)
        self.assertFalse(lw.grant(xt, self.tmp))

    def test_concurrent_stops_respect_cap(self) -> None:
        xt.write_state({**self.state(), "max_waits": 1}, self.tmp)
        self.wait("--reason", "CI")
        results: list[bool] = []
        barrier = threading.Barrier(4)

        def worker() -> None:
            barrier.wait()
            results.append(lw.grant(xt, self.tmp))

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [False, False, False, True])
        self.assertEqual(self.state()["waits_granted"], 1)


class LoopWaitProgressTest(LoopWaitCase):
    def test_progress_commands_clear_wait(self) -> None:
        stub = {c: (lambda args, base: 0) for c in lw.PROGRESS_CMDS}
        for cmd in lw.PROGRESS_CMDS:
            with self.subTest(cmd), unittest.mock.patch.dict(xt.LOOP_HANDLERS, stub):
                self.wait("--reason", "CI")
                self.assertEqual(xt.cmd_loop(argparse.Namespace(loop_cmd=cmd)), 0)
                self.assertNotIn("wait", self.state())

    def test_real_block_command_clears_wait(self) -> None:
        self.wait("--reason", "CI")
        self.assertEqual(run_main("loop", "block", "--reason", "kẹt")[0], 0)
        self.assertNotIn("wait", self.state())

    def test_wait_and_clear_use_hook_root_from_other_worktree(self) -> None:
        other = self.tmp / "side-worktree"
        other.mkdir()
        stub = {c: (lambda args, base: 0) for c in lw.PROGRESS_CMDS}
        with unittest.mock.patch.object(xt, "loop_root", lambda base: other):
            self.assertEqual(self.wait("--reason", "CI")[0], 0)  # cwd ở worktree khác: vẫn ghi ở gốc Stop hook đọc
            self.assertIn("wait", self.state())
            with unittest.mock.patch.dict(xt.LOOP_HANDLERS, stub):
                self.assertEqual(xt.cmd_loop(argparse.Namespace(loop_cmd="verify")), 0)
            self.assertNotIn("wait", self.state())

    def test_other_commands_keep_wait(self) -> None:
        self.wait("--reason", "CI")
        run_main("loop", "status")
        run_main("loop", "next")
        self.assertIn("wait", self.state())

    def test_clear_error_only_warns(self) -> None:
        self.wait("--reason", "CI")
        err = io.StringIO()
        with (
            unittest.mock.patch.object(xt, "update_loop_state", side_effect=OSError("khoá")),
            unittest.mock.patch.dict(xt.LOOP_HANDLERS, {"stop": lambda args, base: 7}),
            contextlib.redirect_stderr(err),
        ):
            run = lw.handler(xt, "stop")
            assert run is not None
            self.assertEqual(run(argparse.Namespace(), self.tmp), 7)  # lệnh tiến triển vẫn chạy
        self.assertIn("không xoá được khoá chờ", err.getvalue())
        self.assertIn("wait", self.state())

    def test_unknown_command_still_rejected(self) -> None:
        self.assertIsNone(lw.handler(xt, "khong-co"))
        self.assertEqual(xt.cmd_loop(argparse.Namespace(loop_cmd="khong-co")), 2)

    def test_minimal_install_without_module(self) -> None:
        with unittest.mock.patch.object(xt, "SCRIPT_DIR", self.tmp):
            self.assertIsNone(xt.addon("loop_wait"))
            with self.assertRaises(SystemExit), unittest.mock.patch("sys.stderr"):
                xt.build_parser().parse_args(["loop", "wait", "--reason", "x"])
            self.assertEqual(xt.cmd_loop(argparse.Namespace(loop_cmd="khong-co")), 2)
            out, _ = self.stop()
        self.assertEqual(json.loads(out)["decision"], "block")
        self.assertEqual(self.state()["iterations"], 1)


@unittest.skipIf(shutil.which("bash") is None, "cần bash")
class StopGuardSubprocessTest(unittest.TestCase):
    """Đường thật: `stop-guard.sh` → bản cài có `xt_loop_wait.py` → lượt chờ được cho dừng, không tính vòng."""

    def test_stop_guard_honours_wait(self) -> None:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (tmp / "scripts").mkdir()
        for module in (
            "xt.py",
            "xt_merge_queue.py",
            "xt_merge_intent.py",
            "xt_merge_actor.py",
            "xt_automode.py",
            "xt_review_ceiling.py",
            "xt_slice.py",
        ):
            shutil.copy(ROOT / "scripts" / module, tmp / "scripts" / module)
        shutil.copy(ROOT / "scripts" / "xt_loop_wait.py", tmp / "scripts" / "xt_loop_wait.py")
        (tmp / "docs" / "autopilot").mkdir(parents=True)
        (tmp / "docs" / "autopilot" / "PLAN.md").write_text(PLAN, encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        env["CLAUDE_PROJECT_DIR"] = str(tmp)
        xt_py = [sys.executable, str(tmp / "scripts" / "xt.py"), "loop"]
        subprocess.run([*xt_py, "init"], check=True, env=env, capture_output=True)
        done = subprocess.run(
            [*xt_py, "wait", "--reason", "CI", "--pid", str(os.getpid())], env=env, capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        hook = ROOT / ".claude" / "hooks" / "stop-guard.sh"
        r = subprocess.run(["bash", str(hook)], input="{}", capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        st = xt.read_state(tmp) or {}
        self.assertEqual((st["iterations"], st["waits_granted"]), (0, 1))
        subprocess.run([*xt_py, "wait", "--clear"], check=True, env=env, capture_output=True)
        r = subprocess.run(["bash", str(hook)], input="{}", capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(json.loads(r.stdout)["decision"], "block")


class AliveTest(unittest.TestCase):
    def test_alive(self) -> None:
        self.assertTrue(lw.alive(os.getpid()))
        self.assertFalse(lw.alive(0))
        self.assertFalse(lw.alive(-1))
        with unittest.mock.patch.object(os, "kill", side_effect=PermissionError):
            self.assertTrue(lw.alive(LIVE))
        with unittest.mock.patch.object(os, "kill", side_effect=ProcessLookupError):
            self.assertFalse(lw.alive(DEAD))
        with unittest.mock.patch.object(os, "kill", side_effect=OverflowError):
            self.assertFalse(lw.alive(10**12))
        with unittest.mock.patch.object(lw, "POSIX", False):
            self.assertFalse(lw.alive(os.getpid()))

    def test_now_is_utc_without_microseconds(self) -> None:
        now = lw._now()
        self.assertEqual((now.tzinfo, now.microsecond), (dt.timezone.utc, 0))


if __name__ == "__main__":
    unittest.main()
