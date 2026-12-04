"""T-5261 (D-721, LOOP-HARNESS-033): sổ từ chối của bộ phân loại Auto — hook `PermissionDenied` chỉ ghi siêu dữ liệu,
không bao giờ in `retry`, fail-open; `loop status` và Stop hook đọc sổ như ước lượng chặn trên."""

from __future__ import annotations

import contextlib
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
import xt_denials
from test_hooks import run_hook

PLAN = "- [ ] `T-001` việc — Gate: `true`\n"
VERDICT = (
    "Permission for this action was denied by the Claude Code auto mode classifier. Reason: [Destructive Actions]."
)


def payload(session: str = "S1", **extra: object) -> dict:
    base = {
        "hook_event_name": "PermissionDenied",
        "session_id": session,
        "tool_name": "Bash",
        "tool_input": {"command": "TOKEN=abc git branch -D old"},
        "reason": VERDICT,
        "permission_mode": "auto",
    }
    return {**base, **extra}


class PureTest(unittest.TestCase):
    def test_kind_of_three_reason_shapes(self) -> None:
        self.assertEqual(xt_denials.kind_of(VERDICT), ("verdict", "Destructive Actions"))
        self.assertEqual(xt_denials.kind_of("denied without a verdict"), ("no_verdict", ""))
        self.assertEqual(xt_denials.kind_of("Classifier unavailable [x]"), ("unavailable", ""))

    def test_program_of_strips_assignments_and_redacts(self) -> None:
        prog = xt_denials.program_of
        self.assertEqual(prog(xt, "Bash", {"command": "A=1 /usr/bin/git push origin x"}), "git push")
        self.assertEqual(prog(xt, "Bash", {"command": "rm -rf /tmp/x"}), "rm")  # lệnh con là cờ → chỉ tên
        self.assertEqual(prog(xt, "Bash", {"command": "echo 'mở"}), "echo")  # shlex hỏng → tách theo khoảng trắng
        self.assertEqual(prog(xt, "Bash", {"command": "A=1 B=2"}), "")  # chỉ có gán biến
        self.assertEqual(prog(xt, "Bash", {"command": "aws s3 cp x y"}), "aws s3")  # chữ số trong từ ngắn vẫn giữ
        self.assertEqual(prog(xt, "Bash", {"command": "ls\nrm -rf /"}), "ls")  # chỉ dòng đầu
        self.assertEqual(prog(xt, "Edit", {"command": "git"}), "")
        self.assertEqual(prog(xt, "Bash", {"command": 5}), "")
        self.assertEqual(prog(xt, "Bash", "rác"), "")
        leak = prog(xt, "Bash", {"command": "curl ghp_" + "a" * 36})
        self.assertNotIn("a" * 36, leak)

    def test_program_of_drops_bare_secret_second_word(self) -> None:
        prog = xt_denials.program_of
        self.assertEqual(prog(xt, "Bash", {"command": "git push origin"}), "git push")
        for cmd, secret in (
            ("sshpass mySecretPw ssh host", "mySecretPw"),
            ("echo hunter2secretpw | sudo -S rm", "hunter2secretpw"),
            ("mysql p4ssw0rd-x", "p4ssw0rd"),
            ("tool password=hunter", "hunter"),
        ):
            with self.subTest(cmd=cmd):
                got = prog(xt, "Bash", {"command": cmd})
                self.assertNotIn(secret, got)
                self.assertEqual(got, cmd.split()[0])
        with unittest.mock.patch.object(xt, "redact", side_effect=lambda t: t.replace("token", "***")):
            self.assertEqual(prog(xt, "Bash", {"command": "cli token"}), "cli")  # redact đổi từ → bỏ

    def test_digest_stable_and_survives_unserializable(self) -> None:
        a = xt_denials.digest("Bash", {"command": "x", "n": 1})
        self.assertEqual(a, xt_denials.digest("Bash", {"n": 1, "command": "x"}))
        self.assertEqual(len(a), 16)
        loop: list = []
        loop.append(loop)
        self.assertEqual(len(xt_denials.digest("Bash", loop)), 16)

    def test_build_never_keeps_raw_input(self) -> None:
        row = xt_denials.build(xt, payload(agent_id="ag1", agent_type="executor"), "2026-12-04T00:00:00+00:00")
        self.assertEqual(
            {k: row[k] for k in ("agent", "agent_type", "tool", "kind", "label", "program", "mode")},
            {
                "agent": "ag1",
                "agent_type": "executor",
                "tool": "Bash",
                "kind": "verdict",
                "label": "Destructive Actions",
                "program": "git branch",
                "mode": "auto",
            },
        )
        self.assertNotIn("abc", json.dumps(row))
        self.assertNotIn("tool_input", row)
        bare = xt_denials.build(xt, {}, "t")
        self.assertEqual((bare["tool"], bare["agent"], bare["kind"], bare["session"]), ("?", "main", "no_verdict", ""))


class LedgerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def rec(self, data: dict | str) -> None:
        xt_denials.record(xt, self.tmp, data if isinstance(data, str) else json.dumps(data))

    def test_record_appends_and_summary_counts_upper_bound(self) -> None:
        for p in (payload(), payload(), payload(agent_id="a"), payload("S2", reason="no verdict")):
            self.rec(p)
        self.rec(payload("S2", reason="Classifier unavailable"))
        s = xt_denials.summary(self.tmp)
        self.assertEqual((s["total"], s["session"], s["session_total"], s["subagent_total"]), (5, "S2", 2, 0))
        self.assertEqual(s["labels"], {"Destructive Actions": 3, "no_verdict": 1, "unavailable": 1})
        self.assertTrue(s["upper_bound"])
        self.assertNotIn("remaining", s)
        s1 = xt_denials.summary(self.tmp, "S1")
        self.assertEqual((s1["session_total"], s1["subagent_total"]), (3, 1))
        note = xt_denials.status_notes(self.tmp, "S1")[0]
        self.assertIn("đã từ chối 5 lần (phiên này ≤ 3, subagent 1", note)
        self.assertIn("Destructive Actions ×3", note)
        self.assertIn("LOOP-STOP-025", xt_denials.stop_reminder(self.tmp, "S1"))
        self.assertEqual(xt_denials.stop_reminder(self.tmp, "S2"), "")

    def test_reminder_counts_session_not_ledger(self) -> None:
        for i in range(xt_denials.REMIND_TOTAL):  # 20 dòng rải trên bốn phiên cũ
            self.rec(payload(f"old{i % 4}"))
        self.assertEqual(xt_denials.stop_reminder(self.tmp, "brand-new-session"), "")
        old = xt_denials.stop_reminder(self.tmp, "old0")  # 5 lần trong phiên old0
        self.assertIn("đã từ chối 5 lần trong phiên này", old)
        self.assertNotIn("trong sổ", old)
        self.assertIn("sau 3 lần liên tiếp", old)

    def test_reminder_on_session_total_threshold(self) -> None:
        for _ in range(xt_denials.REMIND_TOTAL):
            self.rec(payload("S0"))
        msg = xt_denials.stop_reminder(self.tmp, "S0")
        self.assertTrue(msg.startswith(" ⚠ bộ phân loại Auto đã từ chối 20 lần trong phiên này"))
        self.assertIn("đã chạm ngưỡng 20 lần cộng dồn trong phiên", msg)

    def test_junk_payload_and_corrupt_ledger_never_raise(self) -> None:
        for junk in ("không phải json", "[1, 2]", "", " \n\t", "{" * 100000):
            self.rec(junk)
        self.assertEqual(xt_denials.read(self.tmp), [])  # rỗng/khoảng trắng không ghi dòng ma; rác bị bỏ
        self.rec("{}")
        self.assertEqual(xt_denials.summary(self.tmp)["total"], 1)  # object rỗng vẫn là một lần từ chối hợp lệ
        ledger = self.tmp / ".autopilot" / xt_denials.FILE
        ledger.write_text('rác\n{"schema": 99}\n[1]\n' + json.dumps({"schema": 1, "session": "S"}) + "\n", "utf-8")
        self.assertEqual(xt_denials.summary(self.tmp)["total"], 1)
        self.assertEqual(xt_denials.status_notes(Path(self.tmp / "vắng")), [])
        self.assertEqual(xt_denials.summary(Path(self.tmp / "vắng"))["session"], "")

    def test_write_failure_is_swallowed(self) -> None:
        for err in (OSError("đầy"), UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")):
            with self.subTest(err=type(err).__name__), unittest.mock.patch.object(xt, "_append_line", side_effect=err):
                self.rec(payload())
        self.assertEqual(xt_denials.read(self.tmp), [])

    def test_lone_surrogate_payload_still_recorded(self) -> None:
        self.rec('{"tool_name":"Bash","session_id":"\\ud800"}')
        rows = xt_denials.read(self.tmp)
        self.assertEqual((len(rows), rows[0]["tool"], rows[0]["session"]), (1, "Bash", "\ud800"))


class WiringTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.tmp / "docs" / "autopilot").mkdir(parents=True)
        (self.tmp / "docs" / "autopilot" / "PLAN.md").write_text(PLAN, encoding="utf-8")
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.tmp), CLAUDE_CODE_SESSION_ID="S1")
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "xt.py"), "loop", "init", "--single-session"],
            check=True,
            env=self.env,
            capture_output=True,
            cwd=self.tmp,
        )

    def xt(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "xt.py"), *args],
            input=stdin,
            env=self.env,
            capture_output=True,
            text=True,
            cwd=self.tmp,
        )

    def test_loop_denied_cli_silent_and_status_reports(self) -> None:
        for _ in range(3):
            res = self.xt("loop", "denied", stdin=json.dumps(payload()))
            self.assertEqual((res.returncode, res.stdout), (0, ""))
        self.assertEqual(self.xt("loop", "denied", stdin="rác").returncode, 0)
        surrogate = self.xt("loop", "denied", stdin='{"tool_name":"Bash","session_id":"\\ud800"}')
        self.assertEqual((surrogate.returncode, surrogate.stdout), (0, ""))
        self.assertEqual(self.xt("loop", "denied", stdin="  \n").returncode, 0)
        status = json.loads(self.xt("loop", "status", "--json").stdout)
        self.assertEqual((status["denials"]["total"], status["denials"]["session_total"]), (4, 3))
        self.assertIn("bộ phân loại Auto đã từ chối 4 lần (phiên này ≤ 3", self.xt("loop", "status").stdout)

    def test_stop_hook_reminds_after_three_in_session(self) -> None:
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "S1"}):
            out, _ = xt.hook_stop(json.dumps({"session_id": "S1"}), self.tmp)
            self.assertNotIn("bộ phân loại Auto", out)
            for _ in range(3):
                xt_denials.record(xt, self.tmp, json.dumps(payload()))
            out, code = xt.hook_stop(json.dumps({"session_id": "S1"}), self.tmp)
        self.assertEqual(code, 0)
        self.assertIn("bộ phân loại Auto đã từ chối 3 lần trong phiên này", json.loads(out)["reason"])

    def test_loop_denied_in_process(self) -> None:
        stdin = io.StringIO(json.dumps(payload()))
        with unittest.mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(xt._loop_denied(unittest.mock.Mock(), self.tmp), 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(xt_denials.summary(self.tmp)["total"], 1)

    def test_missing_module_is_noop(self) -> None:
        with unittest.mock.patch.dict(sys.modules, {"xt_denials": None}):
            self.assertIsNone(xt._denials().summary(self.tmp))
            self.assertEqual(xt._status_notes(json.loads(self.state()), self.tmp)[0][:7], "chế độ ")

    def state(self) -> str:
        return (self.tmp / ".autopilot" / "state.json").read_text(encoding="utf-8")

    def test_hook_script_never_prints_and_registered(self) -> None:
        (self.tmp / "scripts").mkdir()
        for name in ("xt.py", "xt_denials.py"):
            (self.tmp / "scripts" / name).symlink_to(ROOT / "scripts" / name)
        code, out, _ = run_hook("permission-denied.sh", payload(), self.tmp)
        self.assertEqual((code, out), (0, ""))
        code, out, _ = run_hook("permission-denied.sh", "rác", self.tmp)
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(xt_denials.summary(self.tmp)["total"], 1)
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        (group,) = settings["hooks"]["PermissionDenied"]
        self.assertNotIn("matcher", group)
        self.assertIn("/.claude/hooks/permission-denied.sh", group["hooks"][0]["command"])
        self.assertNotIn("onFailure", group["hooks"][0])  # fail-open về luồng
        self.assertEqual(xt.DOCTOR_HOOK_EVENTS["PermissionDenied"], "warn")
        self.assertNotIn("retry", (ROOT / ".claude" / "hooks" / "permission-denied.sh").read_text().split("exit 0")[-1])


if __name__ == "__main__":
    unittest.main()
