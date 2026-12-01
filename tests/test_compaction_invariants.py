"""Bất biến của vòng autopilot qua compaction (T-5226, SPEC-uacm §Bất biến; ca BUD-01, BUD-02, CACHE-03, CTX-01,
CTX-03). Chạy `loop checkpoint` và `loop status` bằng lệnh thật trong repo tạm, so state trước và sau. Không đổi mã
sản phẩm: nén không được đổi trần vòng, hạn giờ, bộ đếm lỗi lặp, việc chờ người, `blocked`, `single_session` và không
tạo vòng mới.

Ca đã có test thì không viết lại (đối chiếu, không bản sao):
- `tests.test_hook_precompact_output.PreCompactOutputTest.test_prints_task_gate_dirty_and_latest_decision` — phần in
  của hook từ checkpoint vừa ghi.
- `tests.test_hook_precompact_output.PreCompactOutputTest.test_concurrent_compactions_never_block` — hai lần nén đồng
  thời không chặn (CTX-02).
- `tests.test_hook_precompact_output.PreCompactOutputTest.test_stale_checkpoint_not_printed_when_write_fails` — ghi
  hỏng thì không in checkpoint cũ (REC-01).
Phần còn lại ở đây: giá trị bất biến trước/sau, ba lần nén liên tiếp, và trạng thái nằm trên đĩa (không phụ thuộc cache)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

INVARIANT_KEYS = (
    "iterations",
    "max_iterations",
    "deadline",
    "same_failure_count",
    "last_failure_task",
    "deferred",
    "blocked",
    "single_session",
)
PAYLOAD = json.dumps({"hook_event_name": "PreCompact", "trigger": "auto", "custom_instructions": None})
PLAN = "- [ ] `T-001` việc một — Gate: `true`\n- [ ] `T-002` việc hai — Gate: `true`\n"


class CompactionInvariantsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "scripts").mkdir()
        for module in (ROOT / "scripts").glob("xt*.py"):
            shutil.copy(module, self.tmp / "scripts" / module.name)
        (self.tmp / "docs" / "autopilot").mkdir(parents=True)
        (self.tmp / "docs" / "autopilot" / "PLAN.md").write_text(PLAN, encoding="utf-8")

    def xt(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.tmp)}
        cmd = [sys.executable, str(self.tmp / "scripts" / "xt.py"), *args]
        return subprocess.run(cmd, input=stdin, capture_output=True, text=True, env=env, timeout=120)

    def start_loop(self) -> None:
        """Vòng một phiên có hạn giờ, một việc chờ người (T-002) và hai lần đỏ cùng chữ ký của T-001."""
        self.assertEqual(self.xt("loop", "init", "--single-session", "--hours", "2").returncode, 0)
        self.assertEqual(self.xt("loop", "defer", "--task", "T-002", "--reason", "cần người duyệt").returncode, 0)
        for _ in range(2):
            self.assertEqual(self.xt("loop", "record", "--task", "T-001", "--", "false").returncode, 1)

    def state(self) -> dict[str, Any]:
        return json.loads((self.tmp / ".autopilot" / "state.json").read_text(encoding="utf-8"))

    def invariants(self) -> dict[str, Any]:
        st = self.state()
        return {k: st.get(k) for k in INVARIANT_KEYS}

    def compact(self) -> None:
        r = self.xt("loop", "checkpoint", stdin=PAYLOAD)
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def status(self) -> dict[str, Any]:
        r = self.xt("loop", "status", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        out: dict[str, Any] = json.loads(r.stdout)
        return out

    def test_budget_and_failure_counters_unchanged_by_compaction(self) -> None:
        self.start_loop()
        before = self.invariants()
        self.assertEqual(before["same_failure_count"], 2)  # có số khác 0 để so, không phải mặc định rỗng
        self.assertEqual(before["last_failure_task"], "T-001")
        self.assertEqual(list(before["deferred"]), ["T-002"])
        self.assertTrue(before["deadline"])
        self.assertTrue(before["single_session"])
        self.compact()
        self.assertEqual(self.invariants(), before)
        self.assertEqual(self.state()["checkpoint"]["same_failure_count"], 2)

    def test_blocked_survives_compaction(self) -> None:
        self.start_loop()
        self.assertEqual(self.xt("loop", "block", "--reason", "cần người quyết").returncode, 0)
        before = self.invariants()
        self.assertTrue(before["blocked"])
        self.compact()
        self.assertEqual(self.invariants(), before)
        self.assertEqual(self.status()["verdict"], "blocked")  # nén không gỡ chặn

    def test_three_consecutive_compactions_keep_task_and_last_evidence(self) -> None:
        self.start_loop()
        task = self.status()["task"]
        self.assertEqual(task, "T-001")
        before = self.invariants()
        points = []
        for _ in range(3):
            self.compact()
            points.append(self.state()["checkpoint"])
            self.assertEqual(self.status()["task"], task)
        for cp in points:
            self.assertEqual(cp["task"], task)
            self.assertEqual(cp["last_evidence"]["task"], "T-001")
            self.assertEqual(cp["last_evidence"]["cmd"], "false")
            self.assertEqual(cp["last_evidence"]["exit_code"], 1)
        self.assertEqual(self.invariants(), before)

    def test_state_lives_on_disk_not_in_any_cache(self) -> None:
        # CACHE-03: mất mọi dấu vết cache (bytecode, tệp phụ trong .autopilot) thì `loop status` vẫn đúng vị trí.
        self.start_loop()
        self.compact()
        before = self.status()
        for pyc in self.tmp.rglob("__pycache__"):
            shutil.rmtree(pyc)
        keep = {
            "state.json",
            "evidence",
            "runs.jsonl",
        }  # runs.jsonl là nhật ký bền (nguồn chuyển cấp), không phải cache
        for extra in (self.tmp / ".autopilot").iterdir():
            if extra.name not in keep:
                shutil.rmtree(extra) if extra.is_dir() else extra.unlink()
        after = self.status()
        self.assertEqual(after, before)
        self.assertEqual((after["verdict"], after["task"]), ("continue", "T-001"))

    def test_no_command_in_the_chain_opens_a_new_round(self) -> None:
        self.start_loop()
        started = self.state()["started"]
        iterations = self.state()["iterations"]
        for _ in range(3):
            self.compact()
            self.status()
        st = self.state()
        self.assertEqual((st["started"], st["iterations"]), (started, iterations))
        self.assertTrue(st["active"])
        self.assertNotIn("ended", st)

    def test_compaction_without_loop_creates_nothing(self) -> None:
        self.compact()
        self.assertFalse((self.tmp / ".autopilot").exists())


if __name__ == "__main__":
    unittest.main()
