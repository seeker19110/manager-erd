"""LOOP-STOP-031 (a), D-655: guard chặn `gh pr create` không `--draft` và MCP `create_pull_request` thiếu `draft: true`."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / ".claude" / "hooks"
FIFO = "merge_queue: fifo\n"


class GuardPrDraftTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(HOOKS))
        import guard

        cls.g = guard

    def repo(self, xt: str = FIFO) -> str:
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        Path(d, "xt.yaml").write_text(f'lint: ""\n{xt}', encoding="utf-8")
        return d

    def draft_denied(self, cmd: str, d: str) -> bool:
        with (
            mock.patch.dict(os.environ, {"XT_GUARD_POLICY": ""}),
            mock.patch.object(self.g, "merge_check", return_value={}),
        ):
            out = self.g.apply_policy(self.g.bash_decision(cmd, d, d))
        return out["decision"] == "deny" and "LOOP-STOP-031" in str(out.get("reason", ""))

    def test_not_draft_denied(self):
        d = self.repo(FIFO + "pr_title_check: off\n")  # tắt luật tiêu đề để thấy riêng luật nháp ở tiêu đề lạ `--draft`
        for cmd in (
            "gh pr create --title 'fix: a' --body x",
            "gh pr create",
            "gh pr new -t 'fix: a'",
            "gh pr create --draft=false --title 'fix: a'",
            "gh pr create --draft=0 --title 'fix: a'",
            "gh pr create -b '--draft' -t 'fix: a'",  # `--draft` là giá trị của `-b`
            "gh pr create --title --draft",  # `--draft` là giá trị của `--title`
            "gh pr create -ft --draft",  # `-t` gộp: token kế là giá trị
            "gh pr create -td 'fix: a'",  # `-t` nuốt `d` làm tiêu đề: không nháp
            "gh pr create -R o/r --title 'fix: a'",
            "gh pr create $FLAGS --title 'fix: a'",
            "gh pr create -t 'fix: a' -- --draft",  # sau `--` không còn là cờ
            "gh pr -R o/r create --title 'fix: a'",
            "gh pr create --draft --draft=false -t 'fix: a'",  # cờ đặt nhiều lần: lần cuối thắng (pflag)
            "gh pr create -d --draft=false -t 'fix: a'",
            "gh pr create --draft -d=false -t 'fix: a'",  # cờ ngắn nhận giá trị qua `=`
            "gh pr create --draft -fd=false -t 'fix: a'",
            "gh pr create -d -d=0 -t 'fix: a'",
            "gh pr create -d -t 'fix: a' -d=f",
            "gh pr create -et --draft -b x",  # `-e` gộp với `-t`: `--draft` là giá trị
            "gh pr create --draft -dd=false -t 'fix: a'",  # chữ trước `=` quyết định giá trị (pflag từng chữ)
            "gh pr create --draft -dfd=false -t 'fix: a'",
            "gh pr create --draft -wdd=0 -t 'fix: a'",
            "gh pr create --draft -ed=false -t 'fix: a'",
            "gh pr create --draft -ded=f -t 'fix: a'",
            "gh pr create --draft -x -t 'fix: a'",  # chữ cờ lạ: danh sách đóng
        ):
            with self.subTest(cmd):
                self.assertTrue(self.draft_denied(cmd, d))

    def test_draft_passes(self):
        d = self.repo()
        for cmd in (
            "gh pr create --draft --title 'fix: a' --body x",
            "gh pr create --title 'fix: a' --body x --draft",
            "gh pr create -d -t 'fix: a'",
            "gh pr create -t 'fix: a' -d",
            "gh pr create --draft=true --title 'fix: a'",
            "gh pr create -fd",
            "gh pr new --draft -t 'fix: a'",
            "gh pr -R o/r create --draft --title 'fix: a'",
            "gh pr create -R o/r --draft -t 'fix: a'",
            "gh pr create --draft=false --draft -t 'fix: a'",  # lần cuối là nháp
            "gh pr create -dt 'fix: a'",  # cụm gộp: `d` bool rồi `t` ăn token kế
            "gh pr create -dd -t 'fix: a'",
            "gh pr create -ed -t 'fix: a'",
            "gh pr create -d=true -t 'fix: a'",
            "gh pr create -fd=1 -t 'fix: a'",
            "gh pr create -d=false -d -t 'fix: a'",
            "gh pr create -dtfix -R o/r",  # `-t` nuốt phần còn lại `fix`; nháp đứng trước
        ):
            with self.subTest(cmd):
                self.assertFalse(self.draft_denied(cmd, d))

    def test_short_cluster_matches_pflag_model(self):
        """Bộ sinh biến thể (LOOP-HARNESS /complete c): mọi cụm `-[defw]{1,3}` có/không `=giá trị` sau `--draft`/trước nó."""
        import itertools

        d = self.repo(FIFO + "pr_title_check: off\n")
        for n in (1, 2, 3):
            for letters in itertools.product("dfw", repeat=n):  # `e` bị luật --editor chặn trước
                for tail in ("", "=true", "=false", "=0"):
                    cluster = "-" + "".join(letters) + tail
                    # mô hình pflag: chữ `d` đặt true; `=` sau chữ cuối đặt giá trị cho chữ đó
                    val = False
                    for i, c in enumerate(letters):
                        if c == "d":
                            val = tail != "=false" and tail != "=0" if i == n - 1 else True
                    for pre in ("", "--draft "):
                        want = val if pre == "" else (val if "d" in letters else True)
                        cmd = f"gh pr create {pre}{cluster} -t 'fix: a'"
                        with self.subTest(cmd):
                            self.assertEqual(self.draft_denied(cmd, d), not want)

    def test_other_pr_commands_untouched(self):
        d = self.repo()
        for cmd in ("gh pr list", "gh pr view 3", "gh pr ready 3", "gh pr checks 3"):
            with self.subTest(cmd):
                self.assertFalse(self.draft_denied(cmd, d))

    def test_rule_needs_explicit_fifo(self):
        """Không khai `merge_queue: fifo` (hoặc `off`) → không áp luật (repo cũ/khác không bị chặn oan)."""
        for xt in ("", "merge_queue: off\n", "merge_queue: fifo2\n"):
            with self.subTest(xt):
                self.assertFalse(self.draft_denied("gh pr create --title 'fix: a'", self.repo(xt)))
        self.assertTrue(
            self.draft_denied("gh pr create --title 'fix: a'", self.repo('merge_queue: "fifo"  # hàng đợi\n'))
        )

    def test_mcp_create_pull_request(self):
        d = self.repo()
        make = "mcp__github__create_pull_request"
        base = {"title": "fix: a", "head": "x", "base": "main"}
        for extra in ({}, {"draft": False}, {"draft": "true"}, {"draft": 1}):
            with self.subTest(extra):
                dec, why = self.g.mcp_decision(make, {**base, **extra}, d)
                self.assertEqual(dec, "deny")
                self.assertIn("LOOP-STOP-031", why)
        self.assertNotIn("LOOP-STOP-031", self.g.mcp_decision(make, {**base, "draft": True}, d)[1])
        self.assertNotIn("LOOP-STOP-031", self.g.mcp_decision("mcp__github__update_pull_request", base, d)[1])
        self.assertNotIn("LOOP-STOP-031", self.g.mcp_decision(make, base, self.repo(""))[1])


if __name__ == "__main__":
    unittest.main()
