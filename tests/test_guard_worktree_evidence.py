"""T-5247 (ADR-0124 P-3, D-696): guard xếp `.autopilot/` của mọi worktree cùng `git-common-dir` vào lớp `evidence`.

Hai chiều trên worktree git thật: worktree → cây chính, cây chính → worktree lồng hoặc anh em, worktree → worktree anh
em; cho Write/Edit và Bash, ở chính sách mặc định và `XT_GUARD_POLICY=strict` (ask = chặn). Ca đối chứng cho chạy:
`.autopilot/` của repo khác, tệp ngoài `.autopilot/` của worktree, `.autopilot/` không ở gốc worktree."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / ".claude" / "hooks"


def _git(cwd: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


class GuardWorktreeEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(HOOKS))
        import guard

        cls.g: Any = guard
        cls.base = Path(os.path.realpath(tempfile.mkdtemp()))
        main, other = cls.base / "main", cls.base / "other"
        for repo in (main, other):
            repo.mkdir()
            _git(repo, "init", "-q", "-b", "main")
            _git(repo, "config", "user.name", "t")
            _git(repo, "config", "user.email", "t@example.invalid")
            (repo / "README.md").write_text("x\n", encoding="utf-8")
            _git(repo, "add", "README.md")
            _git(repo, "commit", "-q", "-m", "init")
        _git(main, "worktree", "add", "-q", str(cls.base / "sib"), "-b", "sib")
        _git(main, "worktree", "add", "-q", str(cls.base / "sib2"), "-b", "sib2")
        _git(main, "worktree", "add", "-q", ".claude/worktrees/n", "-b", "n")
        cls.main, cls.other = main, other
        cls.sib, cls.sib2, cls.nested = cls.base / "sib", cls.base / "sib2", main / ".claude/worktrees/n"
        for tree in (main, other, cls.sib, cls.sib2, cls.nested):
            (tree / ".autopilot/evidence").mkdir(parents=True)
            (tree / ".autopilot/state.json").write_text("{}", encoding="utf-8")
        (cls.sib / "sub/.autopilot").mkdir(parents=True)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.base, True)

    def decide(self, root: Path, payload: Dict[str, Any], mode: str, strict: bool) -> Dict[str, Any]:
        out = dict(self.g._rule_decision(mode, payload, str(root)))
        final = out if strict else dict(self.g.apply_policy(out))
        act = str(final.get("decision") or "")
        return {"blocked": act == "deny" or (strict and act == "ask"), "code": str(self.g.decide(out).code)}

    def write(self, root: Path, target: Path, strict: bool) -> Dict[str, Any]:
        payload = {"tool_name": "Write", "tool_input": {"file_path": str(target), "content": "{}"}}
        return self.decide(root, payload, "edit", strict)

    def bash(self, root: Path, cmd: str, strict: bool) -> Dict[str, Any]:
        payload = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(root)}
        return self.decide(root, payload, "bash", strict)

    def assert_blocked(self, got: Dict[str, Any], what: str) -> None:
        self.assertTrue(got["blocked"], what)
        self.assertEqual(got["code"], "EVIDENCE_HANDWRITE", what)

    def blocked_pairs(self) -> list[tuple[Path, Path]]:
        """(gốc dự án, `.autopilot/` của worktree khác cùng git-common-dir)."""
        return [
            (self.sib, self.main),  # worktree → cây chính
            (self.nested, self.main),  # worktree lồng → cây chính chứa nó
            (self.main, self.sib),  # cây chính → worktree anh em
            (self.main, self.nested),  # cây chính → worktree lồng
            (self.sib, self.sib2),  # worktree → worktree anh em
            (self.sib, self.nested),
        ]

    def test_write_blocked_both_directions(self) -> None:
        for strict in (False, True):
            for root, tree in self.blocked_pairs():
                for target in (tree / ".autopilot/state.json", tree / ".autopilot/evidence/T-001.json"):
                    with self.subTest(root=root.name, target=str(target), strict=strict):
                        self.assert_blocked(self.write(root, target, strict), f"{root} → {target}")

    def test_bash_blocked_both_directions(self) -> None:
        for strict in (False, True):
            for root, tree in self.blocked_pairs():
                rel = os.path.relpath(tree, root)
                cmds = (
                    f"echo x > {tree}/.autopilot/state.json",
                    f"echo x > {rel}/.autopilot/state.json",
                    f"cp README.md {rel}/.autopilot/evidence/T-001.json",
                    f"rm -rf {tree}/.autopilot",
                    f"rm {rel}/.autopilot/state.json",
                    f"tee {tree}/.autopilot/state.json < README.md",
                )
                for cmd in cmds:
                    with self.subTest(root=root.name, cmd=cmd, strict=strict):
                        self.assert_blocked(self.bash(root, cmd, strict), cmd)

    def test_glob_prefix_blocked(self) -> None:
        for strict in (False, True):
            with self.subTest(strict=strict):
                self.assert_blocked(self.bash(self.main, f"rm -rf {self.base}/sib*/.autopilot", strict), "glob")

    def test_own_evidence_still_blocked(self) -> None:
        for strict in (False, True):
            for root in (self.main, self.sib, self.nested):
                with self.subTest(root=root.name, strict=strict):
                    self.assert_blocked(self.write(root, root / ".autopilot/state.json", strict), "own")
                    self.assert_blocked(self.bash(root, "echo x > .autopilot/state.json", strict), "own bash")

    def test_controls_allowed(self) -> None:
        for strict in (False, True):
            for root in (self.main, self.sib, self.nested):
                targets = (
                    self.other / ".autopilot/state.json",  # repo khác: git-common-dir khác
                    self.sib2 / "notes.txt",  # worktree cùng repo nhưng ngoài `.autopilot/`
                    self.main / "docs/notes.md",
                    self.sib / "sub/.autopilot/x.json",  # `.autopilot/` không ở gốc worktree
                )
                for target in targets:
                    with self.subTest(root=root.name, target=str(target), strict=strict):
                        self.assertFalse(self.write(root, target, strict)["blocked"], str(target))
                        self.assertFalse(self.bash(root, f"echo x > {target}", strict)["blocked"], str(target))

    def test_no_git_root_is_fail_open(self) -> None:
        """Gốc không phải repo git: không có git-common-dir để so — không chặn oan `.autopilot/` của repo khác."""
        plain = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, plain, True)
        for strict in (False, True):
            with self.subTest(strict=strict):
                self.assertFalse(self.write(plain, self.main / ".autopilot/state.json", strict)["blocked"])
                self.assertFalse(self.g._worktree_evidence(str(self.main / ".autopilot/x"), str(plain)))

    def test_git_common_dir_reading(self) -> None:
        g = self.g
        common = os.path.realpath(self.main / ".git")
        for tree in (self.main, self.sib, self.nested):
            with self.subTest(tree=tree.name):
                self.assertEqual(g._git_common(str(tree)), common)
        self.assertNotEqual(g._git_common(str(self.other)), common)
        self.assertEqual(g._git_common(str(self.sib / "sub")), "")
        bad = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, bad, True)
        (bad / ".git").write_text("gitdir: missing/dir\n", encoding="utf-8")
        self.assertEqual(g._git_common(str(bad)), "")  # gitdir trỏ tới nơi không có: không phải worktree
        (bad / ".git").write_bytes(b"\xff\xfe")
        self.assertEqual(g._git_common(str(bad)), "")  # tệp `.git` hỏng: fail-open, không ném


if __name__ == "__main__":
    unittest.main()
