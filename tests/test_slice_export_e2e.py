"""T-5011 (SPEC-slice-ledger §2.7): xuất sổ lát thành lịch sử bền qua worktree và phiên. Chạy lệnh thật bằng tiến trình con
(`xt.py loop init/record`, `xt_flow.py --export-slices`) trong hai git worktree của một repo tạm, rồi đọc lại ở một checkout
mới (phiên mới, không có `.autopilot/`): chi phí không đếm trùng dù xuất lặp và trùng `cost_id`, mỗi dòng mang commit
nguồn của worktree đã xuất, kết cục từng lượt `cost` (xanh, đỏ, từ chối, bản thiếu) còn nguyên sau khi xuất."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_xt_cli import TmpRepoCase

ROOT = Path(__file__).resolve().parent.parent
XT = str(ROOT / "scripts" / "xt.py")
FLOW = str(ROOT / "scripts" / "xt_flow.py")
PLAN = "# PLAN\n\n- [ ] `T-001` việc một — Gate: `true`\n- [ ] `T-002` việc hai — Gate: `true`\n"


class SliceExportE2ETest(TmpRepoCase):
    def setUp(self) -> None:
        super().setUp()
        self.init_repo()
        self.commit_files({"docs/autopilot/PLAN.md": PLAN, ".gitignore": ".autopilot/\n"}, 1)
        self.wt_a, self.wt_b = self.tmp / "wt-a", self.tmp / "wt-b"
        self.git("worktree", "add", "-q", "-b", "a", str(self.wt_a))
        self.git("worktree", "add", "-q", "-b", "b", str(self.wt_b))
        (self.wt_b / "note.md").write_text("b\n", encoding="utf-8")
        self.git("-C", str(self.wt_b), "add", "note.md")
        self.git("-C", str(self.wt_b), "commit", "-q", "-m", "b")
        self.history = self.tmp / "slice-history.jsonl"

    def run_tool(self, tree: Path, *argv: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        extra = {"CLAUDE_PROJECT_DIR": str(tree), "CLAUDE_CODE_SESSION_ID": f"session-{tree.name}", **(env or {})}
        return subprocess.run(
            [sys.executable, *argv], cwd=tree, capture_output=True, text=True, env={**os.environ, **extra}, timeout=120
        )

    def loop(self, tree: Path, *argv: str, env: dict[str, str] | None = None) -> int:
        return self.run_tool(tree, XT, "loop", *argv, env=env).returncode

    def export(self, tree: Path, out: Path) -> Any:
        r = self.run_tool(tree, FLOW, "--project", str(tree), "--export-slices", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout)
        assert isinstance(doc, dict)
        return doc

    def head(self, tree: Path) -> str:
        return self.git("-C", str(tree), "rev-parse", "HEAD")

    def seed(self) -> None:
        """A: T-001 đỏ (`a1`), xanh (`a2`), bị từ chối trước Gate (`a3`, chỉ một phần chi phí). B: T-002 xanh (`b1`) và
        khai lại `a1` (cùng lượt, ghi từ worktree khác) — phải tính một lần."""
        for tree in (self.wt_a, self.wt_b):
            self.assertEqual(self.loop(tree, "init"), 0)
        self.assertNotEqual(
            self.loop(self.wt_a, "record", "--task", "T-001", "--cost", "id=a1,usd=0.25", "--", "false"), 0
        )
        self.assertEqual(self.loop(self.wt_a, "record", "--task", "T-001", "--cost", "id=a2,usd=0.5", "--", "true"), 0)
        partial = ("--cost", "id=a3,usd=0.1,partial=1")
        no_timeout = {"XT_RECORD_TIMEOUT": "0"}  # từ chối trước khi chạy Gate
        self.assertEqual(self.loop(self.wt_a, "record", "--task", "T-001", *partial, "--", "true", env=no_timeout), 2)
        self.assertEqual(self.loop(self.wt_b, "record", "--task", "T-002", "--cost", "id=b1,usd=1", "--", "true"), 0)
        self.assertEqual(self.loop(self.wt_b, "record", "--task", "T-002", "--cost", "id=a1,usd=0.25", "--", "true"), 0)

    def assert_once(self, costs: dict[str, float]) -> None:
        """a1 0,25 + a2 0,5 + a3 0,1 + b1 1 = 1,85: `a1` khai ở hai worktree tính một lần (lát của bản ghi sớm nhất)."""
        self.assertEqual(sorted(costs), ["PLAN/T-001", "PLAN/T-002"])
        self.assertAlmostEqual(sum(costs.values()), 1.85)
        self.assertIn(costs["PLAN/T-002"], (1.0, 1.25))

    def report(self, tree: Path, *history: Path) -> Any:
        argv = [FLOW, "--project", str(tree), "--json"]
        for path in history:
            argv += ["--slice-history", str(path)]
        r = self.run_tool(tree, *argv)
        self.assertEqual(r.returncode, 0, r.stderr)
        doc = json.loads(r.stdout)
        assert isinstance(doc, dict)
        return doc

    def test_export_from_two_worktrees_read_in_new_session(self) -> None:
        self.seed()
        first_a, first_b = self.export(self.wt_a, self.history), self.export(self.wt_b, self.history)
        again = self.export(self.wt_a, self.history)  # xuất lại: không thêm dòng
        self.assertGreater(first_a["written"], 0)
        self.assertGreater(first_b["written"], 0)
        self.assertEqual((again["written"], again["skipped"]), (0, first_a["written"]))
        self.assertEqual((first_a["commit"], first_b["commit"]), (self.head(self.wt_a), self.head(self.wt_b)))
        self.assertEqual(self.history.stat().st_mode & 0o777, 0o600)

        records = [json.loads(x) for x in self.history.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(records), first_a["written"] + first_b["written"])
        by_source = {
            r["event"]["data"]["head"]: r["origin"]["commit"] for r in records if r["event"]["kind"] == "task_green"
        }
        self.assertEqual(
            by_source, {self.head(self.wt_a): self.head(self.wt_a), self.head(self.wt_b): self.head(self.wt_b)}
        )
        outcomes = {
            (r["event"]["ref"], r["event"]["data"]["outcome"], r["event"]["data"]["exit_code"], r["origin"]["commit"])
            for r in records
            if r["event"]["kind"] == "cost"
        }
        head_a, head_b = self.head(self.wt_a), self.head(self.wt_b)
        expected = {
            ("a1", "red", 1, head_a),
            ("a2", "green", 0, head_a),
            ("a3", "refused", 2, head_a),
            ("b1", "green", 0, head_b),
            ("a1", "green", 0, head_b),
        }
        self.assertEqual(outcomes, expected)

        self.git("worktree", "add", "-q", "--detach", str(self.tmp / "wt-new"))  # phiên mới: checkout chưa có sổ lát
        fresh = self.tmp / "wt-new"
        self.assertFalse((fresh / ".autopilot").exists())
        doc = self.report(fresh, self.history)
        metrics, cov = doc["metrics"], doc["coverage"]["slices"]
        self.assert_once(metrics["cost_usd_per_slice"])
        self.assertEqual(cov["null_or_partial"]["cost_usd_per_slice"], "partial")
        self.assertEqual(cov["history"]["commits"], sorted([head_a, head_b]))
        turns = cov["cost_turns"]
        self.assertEqual(turns, {"total": 4, "by_outcome": {"red": 1, "green": 2, "refused": 1}, "partial": 1})

        # Worktree A đọc sổ của nó cùng lịch sử đã chứa chính sổ đó: không đếm trùng.
        local = self.report(self.wt_a, self.history)
        self.assertEqual(local["metrics"]["cost_usd_per_slice"], metrics["cost_usd_per_slice"])
        self.assertEqual(local["coverage"]["slices"]["history"]["duplicates"], first_a["written"])

    def test_concurrent_exports_from_two_worktrees_keep_every_line(self) -> None:
        """Hai worktree xuất cùng lúc vào một tệp: mọi dòng là JSON hợp lệ, không mất, không xen dòng."""
        self.seed()
        env = {**os.environ}
        procs = [
            subprocess.Popen(
                [sys.executable, FLOW, "--project", str(tree), "--export-slices", str(self.history)],
                cwd=tree,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={**env, "CLAUDE_PROJECT_DIR": str(tree)},
            )
            for tree in (self.wt_a, self.wt_b)
        ]
        written = 0
        for proc in procs:
            out, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
            written += json.loads(out)["written"]
        lines = self.history.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), written)
        self.assertTrue(all(json.loads(x)["schema"] == 1 for x in lines))
        doc = self.report(self.tmp / "repo", self.history)
        self.assertEqual(doc["coverage"]["slices"]["invalid_lines"], 0)
        self.assert_once(doc["metrics"]["cost_usd_per_slice"])
        # Lát nhận `a1` (khai ở cả hai worktree) không phụ thuộc thứ tự ghi vào lịch sử: đảo thứ tự dòng, kết quả như cũ.
        self.history.write_text("".join(f"{x}\n" for x in reversed(lines)), encoding="utf-8")
        again = self.report(self.tmp / "repo", self.history)
        self.assertEqual(again["metrics"]["cost_usd_per_slice"], doc["metrics"]["cost_usd_per_slice"])

    def test_export_refuses_without_commit_and_report_refuses_missing_history(self) -> None:
        bare = self.tmp / "no-git"
        bare.mkdir()
        r = self.run_tool(bare, FLOW, "--project", str(bare), "--export-slices", str(self.history))
        self.assertEqual(r.returncode, 2)
        self.assertIn("nguồn gốc commit", r.stderr)
        self.assertFalse(self.history.exists())
        r = self.run_tool(self.wt_a, FLOW, "--project", str(self.wt_a), "--json", "--slice-history", str(self.history))
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
