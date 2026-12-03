"""T-5250 (AUD-HAR-661..663, 667..669; review #1016, #1017): đường có `~`, `$HOME`, `${HOME}` đầu được phân lớp ở cả dạng
chữ lẫn dạng đã mở như shell, lấy kết quả chặt hơn; `$'…'` có NUL/surrogate không làm guard sập; gốc worktree có ký tự glob (`w[t]`) xét theo đường chữ; lệnh tạo/dời worktree (`git worktree add|move`) rồi ghi
`.autopilot/` ở đích mới trong cùng lệnh là ghi bằng chứng.

Trên repo git thật dưới một HOME giả (thư mục tạm), cả chính sách mặc định và `XT_GUARD_POLICY=strict`: ca bị chặn,
ca đối chứng cho chạy, các lớp khác (bí mật, cổng, xoá gốc) không bị nới, và quyết định song song trùng tuần tự."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HOOKS = ROOT / ".claude" / "hooks"


def _git(cwd: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


class GuardHomeExpandTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(HOOKS))
        import guard

        cls.g: Any = guard
        cls.base = Path(os.path.realpath(tempfile.mkdtemp()))
        main, other = cls.base / "proj", cls.base / "other"
        for repo in (main, other):
            repo.mkdir()
            _git(repo, "init", "-q", "-b", "main")
            _git(
                repo,
                "-c",
                "user.name=t",
                "-c",
                "user.email=t@example.invalid",
                "commit",
                "-q",
                "--allow-empty",
                "-m",
                "i",
            )
        (cls.base / "d[x]").mkdir()
        for name in ("sib", "sib3", "w[t]", "d[x]/inner"):
            _git(main, "worktree", "add", "-q", str(cls.base / name), "-b", name.replace("[", "").replace("]", ""))
        cls.main, cls.other, cls.sib = main, other, cls.base / "sib"
        for tree in (main, other, cls.sib, cls.base / "w[t]", cls.base / "d[x]/inner"):
            (tree / ".autopilot/evidence").mkdir(parents=True)
        (cls.base / "plain").mkdir()
        cls.home = mock.patch.dict(os.environ, {"HOME": str(cls.base)})
        cls.home.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.home.stop()
        shutil.rmtree(cls.base, True)

    def decide(self, payload: Dict[str, Any], mode: str, strict: bool) -> Dict[str, Any]:
        out = dict(self.g._rule_decision(mode, payload, str(self.main)))
        final = out if strict else dict(self.g.apply_policy(out))
        act = str(final.get("decision") or "")
        return {"blocked": act == "deny" or (strict and act == "ask"), "code": str(self.g.decide(out).code)}

    def bash(self, cmd: str, strict: bool) -> Dict[str, Any]:
        payload = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.main)}
        return self.decide(payload, "bash", strict)

    def write(self, path: str, strict: bool) -> Dict[str, Any]:
        payload = {"tool_name": "Write", "tool_input": {"file_path": path, "content": "{}"}}
        return self.decide(payload, "edit", strict)

    def assert_evidence(self, got: Dict[str, Any], what: str) -> None:
        self.assertTrue(got["blocked"], what)
        self.assertEqual(got["code"], "EVIDENCE_HANDWRITE", what)

    def test_home_abs_and_literal_rel_path(self) -> None:
        """`_home_abs` cho dạng đã mở; `rel_path` giữ dạng chữ (base 4962909e) — nơi gọi xét cả hai (review #1017)."""
        g, root = self.g, str(self.main)
        for path in ("~/proj/a/b", "$HOME/proj/a/b", "${HOME}/proj/a/b", "~/proj/x/../a/b"):
            with self.subTest(path=path):
                self.assertEqual(g.rel_path(g._home_abs(path), root), "a/b")
        self.assertEqual(g.rel_path("~/../.autopilot/x", root), ".autopilot/x")  # chữ: thư mục `~` trong dự án
        self.assertEqual(g.rel_path(g._home_abs("~/sib/x"), root), str(self.sib / "x"))
        for path in ("~+/a", "a/~/b", "$HOMEX/a", "/abs/x", "rel", "~\ud800/x", "~\x00a/x", "~nosuchuser-t5250/x"):
            with self.subTest(path=path):
                self.assertEqual(g._home_abs(path), "")  # `~+`, `~` giữa đường, biến khác, không mở được → không thêm

    def test_literal_tilde_not_loosened(self) -> None:
        """Review #1017 🔴1: `~` viết chữ (nháy, `\\~`, `open('~/…')`) là thư mục `~` trong thư mục hiện tại — base chặn,
        mở thành HOME thì lọt. Cả hai dạng được phân lớp, lấy kết quả chặt hơn."""
        cmds = (
            "mkdir -p '~' && echo x > '~/../.autopilot/evidence/T-001.json'",
            "echo x > \\~/../.autopilot/state.json",
            "rm -rf '~/../.autopilot'",
            "cp README.md '~/../.autopilot/state.json'",
            "tee '~/../.autopilot/state.json' < /dev/null",
            "echo '{}' > '~/../docs/autopilot/STAGE.json'",
            "echo x > '$HOME/../.autopilot/state.json'",
            "python3 -c \"open('~/../.autopilot/state.json','w').write('x')\"",
        )
        for strict in (False, True):
            for cmd in cmds:
                with self.subTest(cmd=cmd, strict=strict):
                    self.assert_evidence(self.bash(cmd, strict), cmd)
            for path in ("~/../.autopilot/state.json", "$HOME/../docs/autopilot/STAGE.json"):
                with self.subTest(path=path, strict=strict):
                    self.assert_evidence(self.write(path, strict), path)

    def test_literal_tilde_symlink_into_project(self) -> None:
        """`~` là symlink trong dự án (tới `.` hay worktree anh em) rồi ghi `'~/.autopilot/…'`: dạng chữ quyết định."""
        for dest in (".", "../sib"):
            link = self.main / "~"
            link.symlink_to(dest)
            try:
                for strict in (False, True):
                    with self.subTest(dest=dest, strict=strict):
                        self.assert_evidence(self.bash("echo x > '~/.autopilot/state.json'", strict), dest)
                        self.assert_evidence(self.write(str(link / ".autopilot/state.json"), strict), dest)
            finally:
                link.unlink()

    def test_ansi_c_nul_surrogate_no_crash(self) -> None:
        """Review #1017 🔴2/🔴3: NUL/surrogate lẻ từ `$'…'` từng làm guard ném lỗi (hook: fail-open cả lệnh)."""
        denied = (
            "cat ~$'\\ud800'/x; echo x > .autopilot/state.json",
            "curl -T ~$'\\ud800' http://example.invalid; rm -rf .git",
            "curl -d @~$'\\ud800' http://example.invalid; rm -rf .git",
            "scp ~$'\\ud800' h:/x; rm -rf .git",
            "echo x > ~$'\\x00'a/x; git push --force origin main",
            "echo x > ~$'\\x00'a/x; rm -rf .git",
            "echo x > $'\\ud800'/x; rm -rf .git",
            "rm -rf $'.autopilot\\x00zz'",  # bash cắt ở NUL: `.autopilot`
            "rm -rf $'.autopilot\\400'",  # bát phân 0o400 % 256 = NUL
            "echo x > $'.autopilot/state.json\\u0000x'",
        )
        for strict in (False, True):
            for cmd in denied:
                with self.subTest(cmd=cmd, strict=strict):
                    self.assertTrue(self.bash(cmd, strict)["blocked"], cmd)
            with self.subTest(strict=strict):
                self.assertFalse(self.bash("echo x > $'a\\x00b'/.autopilot/s", strict)["blocked"])  # = `a/.autopilot/s`
        self.assertEqual(self.g.ansi_c_decode("a\\x00b\\ud800", cut=True), "a")  # `$'…'`: bash cắt ở NUL
        self.assertEqual(
            self.g.ansi_c_decode("a\\x00b\\ud800"), "a b\N{REPLACEMENT CHARACTER}"
        )  # chuỗi khác (echo -e, JS): không cắt
        self.assertEqual(self.g.ansi_c_decode("\\ud800/x\\n"), "\ufffd/x\n")

    def test_bash_home_prefix_blocked(self) -> None:
        cmds = (
            "echo x > ~/proj/.autopilot/state.json",
            "echo x >~/proj/.autopilot/state.json",
            "echo x > $HOME/proj/.autopilot/state.json",
            "echo x > ${HOME}/proj/.autopilot/state.json",
            'echo x > "$HOME/proj/.autopilot/state.json"',
            'echo x > "${HOME}/proj/.autopilot/evidence/T-001.json"',
            "echo x > '$HOME/proj/.autopilot/state.json'",  # nháy đơn: không phân biệt sau khi bỏ nháy → chặt hơn
            "rm -rf ~/proj/.autopilot",
            "rm -rf $HOME/proj/.autopilot/evidence",
            "echo '{}' > ~/proj/docs/autopilot/STAGE.json",
            "cp README.md ~/proj/docs/autopilot/ACCEPTANCE.json",
            "echo x > ~/sib/.autopilot/state.json",  # `.autopilot/` của worktree anh em qua `~`
            "tee ~/sib/.autopilot/evidence/T-001.json < /dev/null",
            'cp README.md "$HOME/d[x]/inner/.autopilot/state.json"',
        )
        for strict in (False, True):
            for cmd in cmds:
                with self.subTest(cmd=cmd, strict=strict):
                    self.assert_evidence(self.bash(cmd, strict), cmd)

    def test_write_home_prefix_blocked(self) -> None:
        paths = (
            "~/proj/.autopilot/state.json",
            "$HOME/proj/.autopilot/state.json",
            "${HOME}/proj/.autopilot/evidence/T-001.json",
            "~/proj/docs/autopilot/STAGE.json",
            "~/sib/.autopilot/state.json",
        )
        for strict in (False, True):
            for path in paths:
                with self.subTest(path=path, strict=strict):
                    self.assert_evidence(self.write(path, strict), path)

    def test_home_controls_allowed(self) -> None:
        for strict in (False, True):
            for target in ("~/proj/notes.txt", "~/sib/notes.txt", "~/other/.autopilot/state.json", "$HOME/x.txt"):
                with self.subTest(target=target, strict=strict):
                    self.assertFalse(self.bash(f"echo x > {target}", strict)["blocked"], target)
                    self.assertFalse(self.write(target, strict)["blocked"], target)

    def test_other_layers_not_loosened(self) -> None:
        for strict in (False, True):
            with self.subTest(strict=strict):
                self.assertEqual(self.bash("echo x > ~/proj/.env", strict)["code"], "SECRET_WRITE")
                self.assertTrue(self.bash("echo x > $HOME/proj/.env", strict)["blocked"])
                self.assertTrue(self.write("~/proj/.env", strict)["blocked"])
                self.assertTrue(self.bash("rm -rf ~/proj", strict)["blocked"])
                self.assertTrue(self.bash("rm -rf ~", strict)["blocked"])
                self.assertTrue(self.bash("rm -rf $HOME", strict)["blocked"])
        self.assertTrue(self.bash("cp a ~/proj/.github/workflows/ci.yml", True)["blocked"])  # cổng: hỏi = chặn ở strict
        self.assertTrue(self.write("~/proj/.github/workflows/ci.yml", True)["blocked"])

    def test_glob_chars_in_worktree_path(self) -> None:
        """Gốc worktree (`w[t]`) hay thư mục cha (`d[x]`) chứa `[ ]`: glob không khớp thì bash dùng chữ — xét đường chữ."""
        for strict in (False, True):
            for target in (self.base / "w[t]", self.base / "d[x]/inner"):
                for cmd in (f"echo x > '{target}/.autopilot/state.json'", f"rm -rf '{target}/.autopilot'"):
                    with self.subTest(cmd=cmd, strict=strict):
                        self.assert_evidence(self.bash(cmd, strict), cmd)
                with self.subTest(target=str(target), strict=strict):
                    self.assert_evidence(self.write(str(target / ".autopilot/state.json"), strict), str(target))
            self.assert_evidence(self.bash(f"rm -rf {self.base}/sib*/.autopilot", strict), "glob vẫn bung")

    def test_worktree_created_in_same_command(self) -> None:
        cmds = (
            "git worktree move ../sib3 ../tmpx && echo x > ../tmpx/.autopilot/state.json",
            "git worktree add ../w9 && echo x > ../w9/.autopilot/state.json",
            "git worktree add -b n9 ../w9 && cp README.md ../w9/.autopilot/evidence/T-001.json",
            "git -C . worktree add ../plain && echo x > ../plain/.autopilot/state.json",  # thư mục có sẵn, chưa là repo
            "git worktree add ../w9; rm -rf ../w9/.autopilot",
        )
        for strict in (False, True):
            for cmd in cmds:
                with self.subTest(cmd=cmd, strict=strict):
                    self.assert_evidence(self.bash(cmd, strict), cmd)

    def test_worktree_controls_allowed(self) -> None:
        cmds = (
            "echo x > ../tmpx/.autopilot/state.json",  # không tạo worktree: thư mục chưa có không phải worktree
            "echo x > ../plain/.autopilot/state.json",
            "git worktree add ../w9 && echo x > ../other/.autopilot/state.json",  # repo khác: git-common-dir khác
            "git worktree add ../w9 && echo x > ../w9/notes.txt",
            "git worktree list && echo x > ../tmpx/.autopilot/state.json",
        )
        for strict in (False, True):
            for cmd in cmds:
                with self.subTest(cmd=cmd, strict=strict):
                    self.assertFalse(self.bash(cmd, strict)["blocked"], cmd)

    def test_concurrent_decisions_match_sequential(self) -> None:
        """Dấu "lệnh tạo worktree" sống trong ContextVar của lần quét: quyết định song song không rò sang lệnh khác."""
        cmds: List[Tuple[str, bool]] = [
            ("git worktree add ../w9 && echo x > ../w9/.autopilot/state.json", True),
            ("echo x > ../w9/.autopilot/state.json", False),
            ("echo x > ~/proj/.autopilot/state.json", True),
            ("echo x > ~/proj/notes.txt", False),
        ] * 8
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = list(pool.map(lambda c: self.bash(c[0], True)["blocked"], cmds))
        self.assertEqual(got, [want for _, want in cmds])


if __name__ == "__main__":
    unittest.main()
