"""Test scripts/install.py và scripts/check-links.py."""

from __future__ import annotations

import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import unittest.mock as mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import install
import xt


def stored(data: bytes) -> str:
    """Hash của `data` đúng dạng install.py ghi vào manifest: `sha256:<hex>` (T-1743)."""
    return install.hash_label(install.sha256(data))


class InstallTest(unittest.TestCase):
    def setUp(self):
        # `resolve()`: install so đường đã resolve (`dst == scan` ở mock) — TMPDIR dưới symlink không làm lệch (AUD-SEC-655)
        self.target = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def run_install(self, *extra) -> int:
        return install.main([str(self.target), "--label", "test", *extra])

    def test_managed_optional_helpers_follow_the_selected_framework_version(self):
        root = self.target / ".xtemplates"
        root.mkdir()
        install.install_framework(root, "with-factory")
        helpers = (
            "xt_acceptance.py",
            "xt_flow.py",
            "xt_ops_setup.py",
            "xt_release_ops.py",
            "xt_deploy.py",
            "xt_distribution.py",
            "xt_scale.py",
            "xt_field.py",
            "xt_toolcfg.py",
        )
        self.assertTrue(all((root / "scripts" / name).is_file() for name in helpers))
        project_file = self.target / "product.py"
        project_file.write_text("product = True\n")
        with tempfile.TemporaryDirectory() as temp:
            minimal = Path(temp)
            (minimal / "framework").mkdir()
            (minimal / "scripts").mkdir()
            for name in ("xt.py", "dev-task.sh", "check-links.py"):
                shutil.copy2(ROOT / "scripts" / name, minimal / "scripts" / name)
            with mock.patch.object(install, "SRC", minimal):
                install.install_framework(root, "minimal")
                install.install_framework(root, "minimal")
        self.assertFalse(any((root / "scripts" / name).exists() for name in helpers))
        self.assertEqual(project_file.read_text(), "product = True\n")

    def test_cli_version_survives_a_failed_package_copy(self):
        root = self.target / ".xtemplates"
        scripts = root / "scripts"
        package = scripts / "xt_checks"
        package.mkdir(parents=True)
        previous = {
            root / "VERSION": b"3.36.0\n",
            scripts / "xt.py": b"# old CLI\n",
            scripts / "xt_flow.py": b"# old helper\n",
            package / "__init__.py": b"# old checks\n",
        }
        for path, data in previous.items():
            path.write_bytes(data)

        copytree = shutil.copytree

        def copy_with_full_disk(src, dst, *args, **kwargs):
            if src == ROOT / "scripts" / "xt_checks":
                raise OSError(errno.ENOSPC, "disk full")
            return copytree(src, dst, *args, **kwargs)

        with (
            mock.patch.object(shutil, "copytree", side_effect=copy_with_full_disk),
            self.assertRaises(OSError) as caught,
        ):
            install.install_framework(root, "3.37.0")
        self.assertEqual(caught.exception.errno, errno.ENOSPC)
        for path, data in previous.items():
            self.assertTrue(path.read_bytes() == data, str(path.relative_to(root)))

    def test_cli_package_survives_a_failed_rename(self):
        rename = Path.rename
        for failure in ("backup", "publish", "rollback"):
            with self.subTest(failure=failure):
                root = self.target / failure / ".xtemplates"
                scripts = root / "scripts"
                package = scripts / "xt_checks"
                package.mkdir(parents=True)
                (package / "__init__.py").write_text("# old checks\n", encoding="utf-8")

                def fail_rename(path, target):
                    publishing = path.name == target.name == "xt_checks"
                    backup = path == package and target.name == "prior"
                    restoring = path.name == "prior" and target == package
                    if (
                        (backup and failure == "backup")
                        or (publishing and failure != "backup")
                        or (restoring and failure == "rollback")
                    ):
                        raise PermissionError(errno.EACCES, "permission denied")
                    return rename(path, target)

                with mock.patch.object(Path, "rename", fail_rename), self.assertRaises(PermissionError) as caught:
                    install.install_framework(root, "3.37.0")
                self.assertEqual(caught.exception.errno, errno.EACCES)
                backups = list(scripts.glob(".xt_checks-previous-*/prior"))
                if failure == "rollback":
                    self.assertEqual(len(backups), 1)
                    self.assertFalse(package.exists())
                else:
                    self.assertEqual(backups, [])
                old = backups[0] if backups else package
                self.assertEqual((old / "__init__.py").read_text(encoding="utf-8"), "# old checks\n")

    def test_xtemplates_readme_is_the_single_adopted_note(self):
        """WF-DOC-021: `.xtemplates/README.md` = tiêu đề + ghi chú nguồn (phiên bản từ nhãn, repo từ `source.repo`) + một
        câu quản lý; cài lại/nâng khung ghi đè theo nhãn mới; nhãn không SemVer → VERSION của bản khung đang cài."""
        import xt_distribution

        root = self.target / ".xtemplates"
        root.mkdir()
        readme = root / "README.md"
        cases = (
            ("3.40.1 (abc1234)", "o/fork", "v3.40.1", "o/fork"),
            ("v4.0.0", None, "v4.0.0", xt_distribution.CANONICAL),
            ("test", "không hợp lệ", "v" + install.source_version(), xt_distribution.CANONICAL),
        )
        for label, repo, version, slug in cases:
            with self.subTest(label=label), redirect_stderr(io.StringIO()):
                install.install_framework(root, label, repo)
                self.assertEqual(
                    readme.read_text(encoding="utf-8"),
                    f"# .xtemplates/\n\nÁp dụng từ phiên bản {version} của dự án X-Templates (https://github.com/{slug}).\n\n"
                    "Công cụ quy trình của dự án, do `install.py` và `xt.py upgrade` quản lý — không sửa tay.\n",
                )
        self.assertEqual(xt_distribution.stray_mentions(readme.read_text(encoding="utf-8")), [])

    def test_installed_github_files_never_describe_the_framework(self):
        """WF-DOC-021: mọi tệp `--with-github` (và gói `web-api-ts`) không nhắc X-Templates — doctor `github-text` im."""
        import xt_distribution

        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_install("--with-github"), 0)
        texts = [p for p in (self.target / ".github").rglob("*") if p.is_file()]
        self.assertGreaterEqual(len(texts), len(install.GITHUB_FILES))
        for path in texts:
            with self.subTest(path=path.name):
                self.assertEqual(xt_distribution.stray_mentions(path.read_text(encoding="utf-8")), [])
        packs = ROOT / "framework" / "templates" / "packs" / "web-api-ts"
        for path in [*(packs / "starter").rglob("*"), *(packs / "managed").rglob("*")]:
            if path.is_file() and path.suffix in (".yml", ".yaml", ".ts", ".json", ".md", ".mjs"):
                self.assertEqual(xt_distribution.stray_mentions(path.read_text(encoding="utf-8")), [], path)

    def test_isolated_install_and_installed_cli_resolve_only_local_helpers(self):
        with tempfile.TemporaryDirectory() as target:
            base = Path(target)

            def isolated(script, *args):
                return subprocess.run(
                    [sys.executable, "-I", str(script), *args],
                    cwd=base,
                    env={**os.environ, "CLAUDE_PROJECT_DIR": str(base)},
                    capture_output=True,
                    text=True,
                )

            setup = isolated(ROOT / "scripts/install.py", target, "--no-harness", "--with-github")
            self.assertEqual(setup.returncode, 0, setup.stderr)
            self.assertTrue((base / ".github/workflows/xt-field.yml").is_file())
            self.assertTrue((base / ".github/workflows/xt-upgrade.yml").is_file())
            scripts = base / ".xtemplates/scripts"
            flow = isolated(scripts / "xt_flow.py", "--json")
            self.assertEqual(flow.returncode, 0, flow.stderr)
            self.assertIn("next", json.loads(flow.stdout))
            (base / "xt.yaml").write_text(
                "deploy_envs: staging\n"
                + "".join(f"{k}_staging: ./fixture.sh {k}\n" for k in ("deploy", "rollback", "digest", "smoke"))
            )
            subprocess.run(["git", "init", "-q"], cwd=base, check=True)
            deploy = isolated(scripts / "xt.py", "deploy", "run", "--env", "staging")
            self.assertEqual(deploy.returncode, 2, deploy.stderr)
            self.assertNotIn("Traceback", deploy.stderr)
            self.assertFalse(list(scripts.rglob("__pycache__")))

    def test_interrupted_install_from_other_source_never_keeps_verified_receipt(self):
        import xt_distribution

        manifest = self.target / ".xtemplates" / "manifest.json"
        manifest.parent.mkdir()
        verified = {"repo": "o/framework", "tag": "v1.0.0", "commit": "a" * 40, "verified": True}
        source = lambda: json.loads(manifest.read_text(encoding="utf-8"))["source"]
        for new, kept in (({"untagged": "unknown"}, {"verified": False}), (verified, verified)):
            manifest.write_text(json.dumps({"source": verified, "packs": {}}), encoding="utf-8")
            with (
                self.subTest(new=new),
                mock.patch.object(xt_distribution, "install_source", return_value=new),
                mock.patch.object(install, "install_framework", side_effect=OSError("interrupted")),
                redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(self.run_install(), 1)  # T-5043: main báo lỗi ghi và cách khôi phục, không traceback
            self.assertIn("(không rõ tệp): interrupted", err.getvalue())
            self.assertIn("chạy lại đúng lệnh install.py", err.getvalue())
            self.assertEqual(source(), kept)
        with mock.patch.object(xt_distribution, "install_source", return_value={"untagged": "unknown"}):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(self.run_install(), 0)
        self.assertEqual(source(), {"untagged": "unknown"})

    def test_install_requires_cpython_313_floor_before_writing(self):
        for implementation, version in (("cpython", (3, 12, 9)), ("cpython", (3, 11, 4)), ("pypy", (3, 15, 2))):
            with (
                self.subTest(implementation=implementation, version=version),
                mock.patch.object(sys, "version_info", version),
                mock.patch.object(sys, "version", ".".join(map(str, version))),
                mock.patch.object(sys.implementation, "name", implementation),
                redirect_stdout(io.StringIO()) as out,
                redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(self.run_install(), 2)
                self.assertEqual(list(self.target.iterdir()), [])
                self.assertEqual(out.getvalue(), "")
                self.assertIn("CPython 3.13 trở lên", err.getvalue())
                self.assertIn(".".join(map(str, version)), err.getvalue())

    def test_install_accepts_supported_cpython_versions(self):
        for version in ((3, 13, 0), (3, 14, 2), (3, 15, 4), (3, 16, 0)):
            with self.subTest(version=version), mock.patch.object(sys, "version_info", version):
                self.assertEqual(self.run_install(), 0)
                self.assertTrue((self.target / ".xtemplates" / "VERSION").is_file())

    def test_install_help_remains_available_on_unsupported_python(self):
        with (
            mock.patch.object(sys, "version_info", (3, 12, 9)),
            redirect_stdout(io.StringIO()) as out,
            self.assertRaises(SystemExit) as exit_status,
        ):
            install.main(["--help"])
        self.assertEqual(exit_status.exception.code, 0)
        self.assertIn("CPython 3.13 trở lên", out.getvalue())

    def test_fresh_install_layout(self):
        self.assertEqual(self.run_install(), 0)
        self.assertTrue((self.target / ".xtemplates" / "framework" / "00-method" / "conventions.md").exists())
        self.assertTrue((self.target / ".xtemplates" / "scripts" / "xt.py").exists())
        self.assertTrue(
            (self.target / ".xtemplates" / "scripts" / "xt_adapter.py").is_file()
        )  # adapter host khác (ADR-0064)
        self.assertEqual((self.target / ".xtemplates" / "VERSION").read_text(encoding="utf-8").strip(), "test")
        self.assertTrue((self.target / ".claude" / "settings.json").exists())
        self.assertTrue((self.target / ".claude" / "hooks" / "stop-guard.sh").exists())
        self.assertTrue((self.target / ".claude" / "skills" / "autopilot" / "SKILL.md").exists())
        self.assertTrue((self.target / ".claude" / "skills" / "complete" / "SKILL.md").exists())  # ADR-0046
        self.assertTrue((self.target / ".claude" / "skills" / "optimize" / "SKILL.md").exists())  # ADR-0048
        self.assertIn(".autopilot/", (self.target / ".gitignore").read_text(encoding="utf-8"))
        for name in ("AGENTS.md", "CLAUDE.md", "PROGRESS.md", "xt.yaml"):
            self.assertTrue((self.target / name).exists(), name)
            self.assertFalse(
                (self.target / name).read_text(encoding="utf-8").startswith("---"), f"{name} còn frontmatter"
            )

    def test_installed_progress_is_body_of_template(self):
        # Mẫu PROGRESS bọc 4 mục trong ```markdown — dự án đích phải nhận đúng 4 mục, không phải trang hướng dẫn.
        self.run_install()
        text = (self.target / "PROGRESS.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# PROGRESS.md"), text[:80])
        self.assertEqual(tuple(n for n, _ in xt.progress_sections(text)), xt.PROGRESS_SECTIONS)

    def test_progress_gets_head_sha_in_git_repo(self):  # AUD-HAR-053
        subprocess.run(["git", "init", "-q", str(self.target)], check=True)
        (self.target / "a.txt").write_text("a\n", encoding="utf-8")
        git = ["git", "-C", str(self.target), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "add", "a.txt"], check=True)
        subprocess.run([*git, "commit", "-qm", "init"], check=True)
        head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        self.run_install()
        text = (self.target / "PROGRESS.md").read_text(encoding="utf-8")
        self.assertIn(f"`{head}`", text)
        self.assertNotIn("<SHA đầy đủ>", text)
        # nhánh PR / dự án lồng trong repo cha: không ghi HEAD (review #97)
        sub = self.target / "apps" / "web"
        sub.mkdir(parents=True)
        self.assertEqual(install.progress_with_head("`<SHA đầy đủ>`", sub), "`<SHA đầy đủ>`")
        subprocess.run([*git, "checkout", "-qb", "feat"], check=True)
        self.assertEqual(install.progress_with_head("`<SHA đầy đủ>`", self.target), "`<SHA đầy đủ>`")

    def test_progress_keeps_placeholder_without_commits(self):
        self.run_install()
        self.assertIn("<SHA đầy đủ>", (self.target / "PROGRESS.md").read_text(encoding="utf-8"))
        for exc in (OSError("không có git"), subprocess.TimeoutExpired("git", 10)):
            with mock.patch.object(install.subprocess, "run", side_effect=exc):
                self.assertEqual(install.progress_with_head("`<SHA đầy đủ>`", self.target), "`<SHA đầy đủ>`")

    def test_dev_task_root_in_target_project(self):
        # AUD-HAR-001: thiếu CLAUDE_PROJECT_DIR, .xtemplates/scripts/dev-task.sh từng lấy gốc = .xtemplates/ → "xanh giả".
        self.run_install()
        (self.target / "xt.yaml").write_text('build: ""\ntypecheck: ""\nlint: ""\ntest: "false"\n', encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        script = self.target / ".xtemplates" / "scripts" / "dev-task.sh"
        r = subprocess.run(["bash", str(script), "gate"], capture_output=True, text=True, env=env, cwd="/")
        self.assertNotEqual(r.returncode, 0, r.stderr)
        self.assertIn("GATE ĐỎ ở 'test'", r.stderr)
        (self.target / "xt.yaml").write_text('test: "true"\n', encoding="utf-8")
        r = subprocess.run(["bash", str(script), "gate"], capture_output=True, text=True, env=env, cwd="/")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("GATE XANH (1 lệnh)", r.stderr)

    def test_dev_task_noop_is_not_reported_green(self):
        self.run_install()
        (self.target / "xt.yaml").write_text('build: ""\ntypecheck: ""\nlint: ""\ntest: ""\n', encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        r = subprocess.run(
            ["bash", str(self.target / ".xtemplates/scripts/dev-task.sh"), "gate"],
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("KHÔNG CHẠY LỆNH NÀO", r.stderr)
        self.assertNotIn("GATE XANH", r.stderr)

    def test_check_links_fence_angle_and_outside_root(self):
        # AUD-DOC-019: ~~~ fence, link <có dấu cách>, link ra ngoài gốc repo.
        repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        outside = repo.parent / (repo.name + "-ngoai.md")
        outside.write_text("x", encoding="utf-8")
        self.addCleanup(outside.unlink)
        (repo / "có dấu cách.md").write_text("x", encoding="utf-8")
        (repo / "a.md").write_text(
            "~~~\n[x](khong-co.md)\n~~~\n[ok](<có dấu cách.md>)\n[hỏng](<không có.md>)\n[ngoài](../"
            + outside.name
            + ")\n",
            encoding="utf-8",
        )
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check-links.py"), str(repo)], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertNotIn("khong-co.md", r.stdout)
        self.assertIn("không có.md", r.stdout)
        self.assertIn("ra ngoài repo", r.stdout)
        self.assertEqual(r.stdout.count("✗"), 2)

    def test_research_only_files_linked_from_framework(self):
        """AUD-XFEAT-046 (T-3660): `.xtemplates/research/` chỉ chứa file mà module của khung trỏ tới — nhật ký nghiên cứu
        khác của repo khung không vào dự án đích; liên kết của khung vẫn đúng (check-links trên `.xtemplates`)."""
        self.assertEqual(self.run_install(), 0)
        got = sorted(p.name for p in (self.target / ".xtemplates" / "research").rglob("*") if p.is_file())
        want = sorted(p.name for p in install.linked_research(install.SRC))
        self.assertEqual(got, want)
        self.assertIn("2026-10-13-stored-catalog-extraction.md", got)
        # AUD-XFEAT-047: file chỉ được trích trong backtick (`research/…`) cũng phải có mặt
        for name in ("2026-10-24-single-agent-loop.md", "2026-11-02-multi-provider-harness.md"):
            self.assertIn(name, got)
        self.assertLess(len(got), len([p for p in (install.SRC / "research").rglob("*") if p.is_file()]))
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check-links.py"), str(self.target / ".xtemplates")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])

    def test_linked_research_follows_backtick_paths(self):
        """AUD-XFEAT-047: trích dẫn trong backtick — `research/x.md` (từ gốc repo khung) và `../../research/x.md` (từ file)
        — cũng được chép (bỏ `#…`), kể cả gián tiếp; đường không trỏ file trong research/ (skill, thư mục, file vắng) bị bỏ."""
        src = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (src / "framework" / "m").mkdir(parents=True)
        (src / "research" / "sub").mkdir(parents=True)
        for name in ("a.md", "b.md", "c.md", "d.md", "e.md", "f g.md", "h.md", "khong-tro.md"):
            (src / "research" / name).write_text("x\n", encoding="utf-8")
        (src / "research" / "b.md").write_text("Xem `research/d.md`.\n", encoding="utf-8")
        (src / "framework" / "m" / "x.md").write_text(
            "Nguồn `research/a.md`, `../../research/b.md`, [c](../../research/c.md), `research/e.md#muc`,"
            " `.claude/skills/research/SKILL.md`, `research/sub`, `research/vang.md`, `../research/khong-tro.md`.\n"
            # AUD-CODE-044: đích `<…>` có khoảng trắng/`#` như `LINK_RE` của check-links
            "[f](<../../research/f g.md>) [h](<../../research/h.md#muc>) [r](<#chi-muc>)\n",
            encoding="utf-8",
        )
        got = [p.as_posix() for p in install.linked_research(src)]
        self.assertEqual(got, ["a.md", "b.md", "c.md", "d.md", "e.md", "f g.md", "h.md"])

    def test_installed_check_links_uses_project_root(self):
        self.run_install()
        (self.target / "doc.md").write_text("[hỏng](khong-co.md)\n", encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(self.target / ".xtemplates/scripts/check-links.py")], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("doc.md:1", r.stdout)

    def test_installed_xt_validates_and_composes(self):
        self.run_install()
        xt = self.target / ".xtemplates" / "scripts" / "xt.py"
        r = subprocess.run([sys.executable, str(xt), "validate"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        r = subprocess.run(
            [
                sys.executable,
                str(xt),
                "compose",
                "--profile",
                "web-app",
                "--scale",
                "M",
                "--out",
                str(self.target / "BLUEPRINT.md"),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("kind: blueprint", (self.target / "BLUEPRINT.md").read_text(encoding="utf-8"))

    def test_does_not_overwrite_user_files(self):
        self.run_install()
        agents = self.target / "AGENTS.md"
        agents.write_text("của tôi\n", encoding="utf-8")
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        hook.write_text("# hook tôi đã sửa\n", encoding="utf-8")
        self.run_install()
        self.assertEqual(agents.read_text(encoding="utf-8"), "của tôi\n")
        self.assertEqual(hook.read_text(encoding="utf-8"), "# hook tôi đã sửa\n")
        # T-1732: mẫu không đổi từ lần cài trước → `kept-own`, không có gì mới để gộp nên không ghi `.xtemplates-new`
        # (trường hợp mẫu đổi: InstallUpgradeTest)
        self.assertFalse(hook.with_name("stop-guard.sh.xtemplates-new").exists())
        self.assertFalse(agents.with_name("AGENTS.md.xtemplates-new").exists())
        self.run_install("--force-harness")
        self.assertNotEqual(hook.read_text(encoding="utf-8"), "# hook tôi đã sửa\n")
        self.assertEqual(agents.read_text(encoding="utf-8"), "của tôi\n")  # --force-harness không đụng file gốc

    def test_install_merges_hooks_into_existing_settings(self):
        # AUD-HAR-003: settings.json có sẵn từng chỉ sinh .xtemplates-new → hook copy mà không chạy.
        settings = self.target / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        perms = {"allow": ["Bash(make *)"], "ask": ["Bash(git merge *)", "Bash(make deploy*)"], "deny": ["Bash(rm *)"]}
        settings.write_text(json.dumps({"permissions": perms}), encoding="utf-8")
        # REC-09: chỉ gỡ ask khi manifest.json chứng minh khung đã đặt — ở đây khung từng đặt `git merge`.
        (self.target / ".xtemplates").mkdir()
        (self.target / ".xtemplates" / "manifest.json").write_text(
            json.dumps({"rules": {"ask": ["Bash(git merge *)"]}}), encoding="utf-8"
        )
        self.run_install()
        d = json.loads(settings.read_text(encoding="utf-8"))
        # ADR-0018: thêm `Bash` + deny của khung, gỡ ask do khung đặt; quyền riêng của dự án giữ.
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
        # ADR-0129: dự án chưa có luật `WebFetch` thì không nhận luật domain (không nới quyền tải web cho họ).
        self.assertEqual(d["permissions"]["allow"], ["Bash(make *)", "Bash"])
        self.assertEqual(d["permissions"]["ask"], ["Bash(make deploy*)"])
        self.assertEqual(d["permissions"]["deny"], ["Bash(rm *)", *ours["deny"]])
        self.assertIn("PreToolUse", d["hooks"])
        before = settings.read_text(encoding="utf-8")
        self.run_install()  # chạy lại: không nhân đôi hook
        self.assertEqual(settings.read_text(encoding="utf-8"), before)

    def test_install_keeps_project_bare_webfetch_and_adds_domains(self):
        # ADR-0129: `WebFetch` tên trần là quyền của dự án — giữ; khung chỉ thêm `WebFetch(domain:…)` còn thiếu, một lần.
        settings = self.target / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True)
        mine = ["WebFetch", "WebFetch(domain:github.com)"]
        settings.write_text(json.dumps({"permissions": {"allow": mine}}), encoding="utf-8")
        self.run_install()
        allow = json.loads(settings.read_text(encoding="utf-8"))["permissions"]["allow"]
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["allow"]
        self.assertEqual(allow[:2], mine)
        self.assertEqual(allow.count("WebFetch"), 1)
        self.assertEqual(allow.count("WebFetch(domain:github.com)"), 1)
        self.assertLessEqual({r for r in ours if r.startswith("WebFetch(")}, set(allow))

    def test_install_updates_pristine_harness(self):
        # AUD-HAR-004: hook đã cài mà người dùng chưa sửa phải được cập nhật khi khung có bản mới.
        self.run_install()
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        manifest = json.loads((self.target / ".xtemplates" / "harness.sha256.json").read_text(encoding="utf-8"))
        self.assertIn(".claude/hooks/stop-guard.sh", manifest)
        old = "# bản khung cũ\n"
        hook.write_text(old, encoding="utf-8")
        manifest[".claude/hooks/stop-guard.sh"] = install.sha256(old.encode())  # giả lập: lần cài trước là bản cũ
        (self.target / ".xtemplates" / "harness.sha256.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.run_install()
        self.assertEqual(
            hook.read_text(encoding="utf-8"), (ROOT / ".claude/hooks/stop-guard.sh").read_text(encoding="utf-8")
        )
        self.assertFalse(hook.with_name("stop-guard.sh.xtemplates-new").exists())

    def test_install_symlink_not_followed(self):
        # AUD-HAR-010: symlink treo ở đích không được đi theo ra ngoài dự án.
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.target / "CLAUDE.md").symlink_to(outside / "pwn.md")
        self.run_install()
        self.assertFalse((outside / "pwn.md").exists())
        self.assertTrue((self.target / "CLAUDE.md").is_symlink())

    def test_with_github_ruleset_template_minimal_and_parallel(self):
        """D-116/D-117/D-122: ruleset mẫu chỉ đòi 2 check mà workflow mẫu cung cấp (không treo PR ngày đầu;
        `protection-guard` là job con của `quality`; `merge-gate` đã bỏ), không đòi "up to date" (PR merge song song); repo
        khung giữ ruleset riêng. Vẫn giữ cấm xoá, cấm force-push, PR bắt buộc."""
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(self.run_install("--with-github"), 0)
        self.assertNotIn("required check chưa có job", err.getvalue())
        self.assertEqual(install.ruleset_required_checks(), ["quality", "gitleaks"])
        self.assertLessEqual(set(install.ruleset_required_checks()), install.provided_checks())
        rs = json.loads((self.target / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"))
        status = next(r for r in rs["rules"] if r["type"] == "required_status_checks")["parameters"]
        self.assertIs(status["strict_required_status_checks_policy"], False)
        self.assertEqual(rs["bypass_actors"], [])
        self.assertEqual([r["type"] for r in rs["rules"]][:3], ["deletion", "non_fast_forward", "pull_request"])
        own = json.loads((ROOT / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"))
        self.assertNotEqual(own, rs)

    def test_with_github_warns_checks_without_job(self):
        """AUD-CI-003: ruleset mẫu đòi check không có job → cảnh báo nêu đúng tên đó."""
        ruleset = json.dumps(
            {
                "rules": [
                    {
                        "type": "required_status_checks",
                        "parameters": {"required_status_checks": [{"context": "merge-gate"}, {"context": "dep-audit"}]},
                    }
                ]
            }
        )
        src = make_fake_src(Path(self.enterContext(tempfile.TemporaryDirectory())), ruleset=ruleset)
        target = self.target / "dich"
        target.mkdir()
        err = io.StringIO()
        with mock.patch.object(install, "SRC", src), redirect_stderr(err):
            self.assertEqual(install.main([str(target), "--label", "t", "--with-github"]), 0)
        line = err.getvalue().split("required check chưa có job:")[1].split("\n")[0]
        self.assertEqual(line.split("—")[0].strip(), "merge-gate, dep-audit")  # khung giả: workflow không có job

    def test_with_github_copies_guardrails_without_overwrite(self):
        self.assertEqual(self.run_install(), 0)
        self.assertFalse((self.target / ".github").exists())
        self.assertEqual(self.run_install("--with-github"), 0)
        rs = self.target / ".github" / "rulesets" / "main.json"
        self.assertTrue(rs.exists())
        # Mẫu PR và Dependabot là bản cho dự án đích (khối ```markdown của mẫu, chỉ hệ github-actions), không phải bản của
        # repo khung (mục "module/hồ sơ/ngành", hệ pip cho requirements-dev.txt mà dự án đích không có).
        pr = (self.target / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        self.assertTrue(pr.startswith("<!-- Tiêu đề PR"), pr[:80])
        self.assertNotIn("```", pr)
        self.assertNotIn("xt.py validate", pr)
        dep = (self.target / ".github" / "dependabot.yml").read_text(encoding="utf-8")
        self.assertIn("package-ecosystem: github-actions", dep)
        self.assertNotIn("package-ecosystem: pip", dep)
        # D-122/ADR-0036: stub `merge-gate.yml` vẫn phát (đúng bản của khung) để giữ context cũ tới khi ruleset sống của
        # dự án đích gỡ — bản cũ gọi `xt.py merge-gate` đã gỡ thì làm đỏ mọi PR
        self.assertEqual(
            (self.target / ".github" / "workflows" / "merge-gate.yml").read_bytes(),
            (ROOT / ".github" / "workflows" / "merge-gate.yml").read_bytes(),
        )
        # ADR-0027: PR đủ tiêu chuẩn tự vào nhánh chính khi không còn phiên agent
        self.assertTrue((self.target / ".github" / "workflows" / "pr-steward.yml").exists())
        # CI song song + `quality` tổng hợp và quét bí mật là mẫu không phụ thuộc stack (bản cho dự án đích)
        for wf in ("ci.yml", "secret-scan.yml", "pr-title.yml"):
            self.assertEqual(
                (self.target / ".github" / "workflows" / wf).read_bytes(),
                (ROOT / "framework" / "templates" / wf).read_bytes(),
            )
        rs.write_text("{}\n", encoding="utf-8")
        self.run_install("--with-github")
        self.assertEqual(rs.read_text(encoding="utf-8"), "{}\n")
        # T-1732: mẫu không đổi từ lần cài trước → `kept-own`, không `.xtemplates-new`; mẫu đổi (hash lần trước khác) → có
        self.assertFalse(rs.with_name("main.json.xtemplates-new").exists())
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        legacy = json.loads(mf.read_text(encoding="utf-8"))
        legacy[".github/rulesets/main.json"] = install.sha256(b"ruleset khung cu\n")
        mf.write_text(json.dumps(legacy), encoding="utf-8")
        self.run_install("--with-github")
        self.assertEqual(rs.read_text(encoding="utf-8"), "{}\n")
        self.assertTrue(rs.with_name("main.json.xtemplates-new").exists())

    def manifests(self) -> tuple[dict, dict]:
        xt_dir = self.target / ".xtemplates"
        legacy = json.loads((xt_dir / "harness.sha256.json").read_text(encoding="utf-8"))
        return legacy, json.loads((xt_dir / "manifest.json").read_text(encoding="utf-8"))["files"]

    def test_with_github_keeps_project_ci_and_records_hashes(self):
        own = self.target / ".github" / "workflows" / "ci.yml"
        own.parent.mkdir(parents=True)
        own.write_text("name: CI riêng của dự án\n", encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_install("--with-github"), 0)
        self.assertEqual(own.read_text(encoding="utf-8"), "name: CI riêng của dự án\n")  # không đè
        tmpl = ROOT / "framework" / "templates" / "ci.yml"
        self.assertEqual(own.with_name("ci.yml.xtemplates-new").read_bytes(), tmpl.read_bytes())
        for files in self.manifests():
            # D-114: file của dự án ra `.xtemplates-new` → ghi hash MẪU (không phải hash file dự án, nên không bao giờ
            # bị coi là "chưa sửa" mà đè)
            self.assertEqual(files[".github/workflows/ci.yml"], stored(tmpl.read_bytes()))
            for gh in (".github/workflows/secret-scan.yml", ".github/pull_request_template.md"):
                # hash = nội dung ĐÃ ghi (mẫu .md đã bỏ frontmatter) → `doctor --drift` so được với file thật
                self.assertEqual(files[gh], stored((self.target / gh).read_bytes()), gh)
        # Cài lại khi mẫu không đổi sau `updated-new` → `kept-own`: không ghi lại `.xtemplates-new`, không đè file dự án
        own.with_name("ci.yml.xtemplates-new").unlink()
        err = io.StringIO()
        with redirect_stderr(err):
            self.run_install("--with-github")
        self.assertIn(".github/workflows/ci.yml: kept-own", err.getvalue())
        self.assertFalse(own.with_name("ci.yml.xtemplates-new").exists())
        self.assertEqual(own.read_text(encoding="utf-8"), "name: CI riêng của dự án\n")
        # File khung chưa sửa (đúng hash lần cài trước) → cập nhật tại chỗ khi khung có bản mới
        scan = self.target / ".github" / "workflows" / "secret-scan.yml"
        scan.write_text("# bản khung cũ\n", encoding="utf-8")
        legacy, _ = self.manifests()
        legacy[".github/workflows/secret-scan.yml"] = install.sha256(scan.read_bytes())  # hex trần như manifest cũ
        (self.target / ".xtemplates" / "harness.sha256.json").write_text(json.dumps(legacy), encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.run_install("--with-github")
        self.assertEqual(scan.read_bytes(), (ROOT / "framework" / "templates" / "secret-scan.yml").read_bytes())
        self.assertFalse(scan.with_name("secret-scan.yml.xtemplates-new").exists())
        # Cài lại không --with-github: hash `.github/` vẫn giữ trong manifest
        with redirect_stderr(io.StringIO()):
            self.run_install()
        for files in self.manifests():
            self.assertIn(".github/workflows/secret-scan.yml", files)

    def test_with_github_no_harness_creates_manifest(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_install("--no-harness", "--with-github"), 0)
        self.assertFalse((self.target / ".claude").exists())
        legacy, files = self.manifests()
        self.assertEqual(legacy, files)
        # ngoài `.github/` chỉ có hash file gốc (T-1732), không file harness nào
        self.assertEqual({k for k in files if not k.startswith(".github/")}, set(install.ROOT_TEMPLATES))
        self.assertIn(".github/workflows/ci.yml", files)
        m = json.loads((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["rules"], {"allow": [], "ask": [], "deny": []})

    def test_with_github_hash_only_when_target_is_framework_copy(self):
        """Hash khung vào manifest chỉ khi file đích đúng bằng bản khung: file có sẵn trùng bản khung (`kept`) → ghi;
        `kept` mà nội dung đích khác bản khung (file người dùng) → không ghi."""
        scan = self.target / ".github" / "workflows" / "secret-scan.yml"
        scan.parent.mkdir(parents=True)
        tmpl = (ROOT / "framework" / "templates" / "secret-scan.yml").read_bytes()
        scan.write_bytes(tmpl)  # dự án đã có đúng bản khung
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.run_install("--no-harness", "--with-github"), 0)
        _, files = self.manifests()
        self.assertEqual(files[".github/workflows/secret-scan.yml"], stored(tmpl))
        shutil.rmtree(self.target / ".xtemplates")
        scan.write_text("# CI quét bí mật của dự án\n", encoding="utf-8")
        real = install.copy_if_absent

        def kept_for_scan(src, dst, *a, **k):  # copy_if_absent trả `kept` cho file người dùng (khác bản khung)
            return "kept" if dst == scan else real(src, dst, *a, **k)

        with redirect_stderr(io.StringIO()), mock.patch.object(install, "copy_if_absent", side_effect=kept_for_scan):
            self.assertEqual(self.run_install("--no-harness", "--with-github"), 0)
        _, files = self.manifests()
        self.assertNotIn(".github/workflows/secret-scan.yml", files)
        self.assertIn(".github/workflows/ci.yml", files)
        self.assertEqual(scan.read_text(encoding="utf-8"), "# CI quét bí mật của dự án\n")

    def test_workflow_job_names(self):
        text = (
            "name: x\njobs:\n  a:\n    name: quality\n    runs-on: u\n\n  b-c:\n    runs-on: u\n  d:\n    name: 'g'\n"
        )
        self.assertEqual(install.workflow_job_names(text), {"quality", "b-c", "g"})
        self.assertEqual(install.workflow_job_names("name: merge-gate\n"), set())

    def test_refuses_self_and_missing(self):
        self.assertEqual(install.main([str(ROOT), "--label", "x"]), 2)
        self.assertEqual(install.main([str(self.target / "khong-co"), "--label", "x"]), 2)


class InstallAuditFixTest(unittest.TestCase):
    """Audit 2026-10-21: AUD-CI-012 (`--with-github` vào thư mục con của repo git ghi workflow GitHub không chạy) và
    AUD-CFG-003 (installer ghi xuyên symlink trong `.xtemplates/` và `.gitignore` ra file ngoài dự án)."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def quiet(self, *argv: str) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = install.main(list(argv))
        return rc, err.getvalue()

    def test_with_github_subdir_of_git_repo_refused(self):
        mono = self.tmp / "mono"
        web = mono / "apps" / "web"
        web.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(mono)], check=True)
        for extra in ((), ("--plan",)):
            with self.subTest(extra=extra):
                rc, err = self.quiet(str(web), "--label", "t", "--with-github", *extra)
                self.assertEqual(rc, 2)
                self.assertIn("không phải gốc repo git", err)
                self.assertIn(str(mono / ".github"), err)
        self.assertFalse((web / ".github").exists())
        self.assertFalse((web / ".xtemplates").exists())  # từ chối trước khi ghi gì
        self.assertEqual(self.quiet(str(web), "--label", "t")[0], 0)  # không kèm --with-github: cài được
        self.assertEqual(self.quiet(str(mono), "--label", "t", "--with-github")[0], 0)  # ở gốc repo: như cũ
        self.assertTrue((mono / ".github" / "workflows" / "ci.yml").is_file())

    def test_with_github_outside_git_or_git_error_not_blocked(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        env = mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp)})
        with env:
            self.assertIsNone(install.github_root_error(plain))
        with mock.patch.object(install.subprocess, "run", side_effect=OSError("git")):
            self.assertIsNone(install.github_root_error(plain))

    def test_symlink_in_xtemplates_not_followed(self):
        target = self.tmp / "proj"
        target.mkdir()
        self.assertEqual(self.quiet(str(target), "--label", "t")[0], 0)
        xt_dir = target / ".xtemplates"
        victims = {}
        for rel in ("VERSION", "README.md", "scripts/xt.py", "scripts/dev-task.sh"):
            victim = self.outside / rel.replace("/", "_")
            victim.write_text("ORIG", encoding="utf-8")
            (xt_dir / rel).unlink()
            (xt_dir / rel).symlink_to(victim)
            victims[rel] = victim
        rc, err = self.quiet(str(target), "--label", "t2")
        self.assertEqual(rc, 0)
        self.assertIn("là symlink — gỡ liên kết", err)
        for rel, victim in victims.items():
            with self.subTest(rel=rel):
                self.assertEqual(victim.read_text(encoding="utf-8"), "ORIG")  # file ngoài dự án không bị ghi
                self.assertFalse((xt_dir / rel).is_symlink())
        self.assertEqual((xt_dir / "VERSION").read_text(encoding="utf-8"), "t2\n")

    def test_symlink_dirs_and_gitignore_not_followed(self):
        target = self.tmp / "proj"
        target.mkdir()
        self.assertEqual(self.quiet(str(target), "--label", "t")[0], 0)
        xt_dir = target / ".xtemplates"
        shutil.rmtree(xt_dir / "scripts")
        (self.outside / "scripts").mkdir()
        (xt_dir / "scripts").symlink_to(self.outside / "scripts")
        shutil.rmtree(xt_dir / "framework")
        (self.outside / "fw").mkdir()
        (self.outside / "fw" / "keep.md").write_text("ORIG", encoding="utf-8")
        (xt_dir / "framework").symlink_to(self.outside / "fw")
        (target / ".gitignore").unlink()
        (self.outside / "gi").write_text("ORIG\n", encoding="utf-8")
        (target / ".gitignore").symlink_to(self.outside / "gi")
        rc, err = self.quiet(str(target), "--label", "t2")
        self.assertEqual(rc, 0, err)
        self.assertEqual(list((self.outside / "scripts").iterdir()), [])
        self.assertEqual((self.outside / "fw" / "keep.md").read_text(encoding="utf-8"), "ORIG")
        self.assertTrue((xt_dir / "framework" / "00-method").is_dir() and not (xt_dir / "framework").is_symlink())
        self.assertEqual((self.outside / "gi").read_text(encoding="utf-8"), "ORIG\n")
        self.assertIn("bỏ qua symlink", err)
        shutil.rmtree(xt_dir)
        (self.outside / "xt").mkdir()
        xt_dir.symlink_to(self.outside / "xt")
        rc, err = self.quiet(str(target), "--label", "t3")
        self.assertEqual(rc, 2)
        self.assertIn(".xtemplates là symlink", err)
        self.assertEqual(list((self.outside / "xt").iterdir()), [])


class ParentSymlinkTest(unittest.TestCase):
    """AUD-SEC-619: thư mục cha trên đường ghi harness/.github/adapter là symlink → không ghi ra ngoài dự án."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        self.target = self.tmp / "proj"
        self.target.mkdir()

    def run_install(self, *argv: str) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = install.main([str(self.target), "--label", "t", *argv])
        return rc, err.getvalue()

    def assertOutsideEmpty(self):
        self.assertEqual(list(self.outside.rglob("*")), [])

    def test_symlinked_parent_dirs_not_followed(self):
        cases = (
            (".claude", ()),
            (".claude/hooks", ()),
            (".github", ("--with-github",)),
            (".gemini", ("--harness", "gemini")),
            (".codex", ("--harness", "codex")),
        )
        for n, (rel, extra) in enumerate(cases):
            with self.subTest(rel=rel):
                # mỗi ca một cặp thư mục riêng (AUD-TEST-102): ca đỏ không để lại liên kết/file làm nhiễu ca sau
                case = self.tmp / f"case{n}"
                self.outside, self.target = case / "outside", case / "proj"
                self.outside.mkdir(parents=True)
                self.target.mkdir()
                link = self.target / rel
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(self.outside)
                for flags in (("--plan", *extra), extra):
                    rc, err = self.run_install(*flags)
                    self.assertEqual(rc, 0, err)
                    self.assertOutsideEmpty()
                self.assertTrue(link.is_symlink())

    def test_existing_outside_settings_untouched_and_plan_matches(self):
        """Review #508 🟠-1: `settings.json` có sẵn ở thư mục ngoài (merge quyền/hook), `--force-harness`, `.gemini` ngoài có
        sẵn `settings.json` — byte không đổi, `--plan` báo `skipped-symlink` như cài thật, phần còn lại vẫn được cài."""
        (self.outside / "settings.json").write_text("{}\n", encoding="utf-8")
        (self.target / ".claude").symlink_to(self.outside)
        for extra in ((), ("--force-harness",)):
            with self.subTest(extra=extra):
                rc, err = self.run_install(*extra)
                self.assertEqual(rc, 0, err)
                self.assertEqual((self.outside / "settings.json").read_text(encoding="utf-8"), "{}\n")
                self.assertEqual([p.name for p in self.outside.iterdir()], ["settings.json"])
                self.assertIn("bỏ qua symlink", err)
        self.assertTrue((self.target / "AGENTS.md").is_file())  # phần không qua symlink vẫn cài
        out = io.StringIO()
        with redirect_stderr(io.StringIO()), redirect_stdout(out):
            self.assertEqual(install.main([str(self.target), "--label", "t", "--plan"]), 0)
        self.assertIn("skipped-symlink", out.getvalue())
        (self.target / ".claude").unlink()
        (self.target / ".gemini").symlink_to(self.outside)
        gem = '{"keep": 1}\n'
        (self.outside / "settings.json").write_text(gem, encoding="utf-8")
        for flags in (("--plan",), ()):
            rc, err = self.run_install("--harness", "gemini", *flags)
            self.assertEqual(rc, 0, err)
            self.assertEqual((self.outside / "settings.json").read_text(encoding="utf-8"), gem)

    def test_project_root_under_symlink_still_installs(self):
        """Review #508 🟠-2: gốc dự án nằm dưới symlink (macOS `/var → /private/var`) — `install` resolve gốc nên không
        coi tổ tiên của gốc là symlink thư mục cha."""
        link = self.tmp / "link"
        link.symlink_to(self.target)
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            rc = install.main([str(link), "--label", "t"])
        self.assertEqual(rc, 0, err.getvalue())
        self.assertTrue((self.target / ".claude" / "hooks" / "guard.py").is_file())
        self.assertNotIn("bỏ qua symlink", err.getvalue())

    def test_parent_symlink_helper(self):
        (self.target / "a").symlink_to(self.outside)
        self.assertTrue(install.parent_symlink(self.target / "a" / "b" / "c.txt"))
        self.assertFalse(install.parent_symlink(self.target / "x" / "c.txt"))
        gemini = self.target / ".gemini"
        gemini.symlink_to(self.outside)
        self.assertEqual(
            install.merge_gemini_settings(gemini / "settings.json", install.adapter_src("gemini")), "skipped-symlink"
        )


class LegacyMigrationTest(unittest.TestCase):
    """ADR-0007: dự án cài bản ≤ 2.x (`.xstored/`, `xs.yaml`) chạy lại install là sang tên mới."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name).resolve()

    def install_quiet(self) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err):
            code = install.main([str(self.target), "--label", "t"])
        return code, err.getvalue()

    def make_legacy_install(self) -> Path:
        """Cài bản hiện tại rồi đổi về bố cục 2.x; hook stop-guard giả lập bản cũ chưa sửa (hash khớp manifest)."""
        self.install_quiet()
        legacy = self.target / ".xstored"
        (self.target / ".xtemplates").rename(legacy)
        (self.target / "xt.yaml").rename(self.target / "xs.yaml")
        (self.target / "xs.yaml").write_text('test: "true"\n', encoding="utf-8")
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        old = 'XS="$(xs_py)" || exit 0  # .xstored/scripts/xs.py\n'
        hook.write_text(old, encoding="utf-8")
        manifest = json.loads((legacy / "harness.sha256.json").read_text(encoding="utf-8"))
        manifest[".claude/hooks/stop-guard.sh"] = install.sha256(old.encode())
        (legacy / "harness.sha256.json").write_text(json.dumps(manifest), encoding="utf-8")
        (self.target / "AGENTS.md").write_text("Chạy `python3 .xstored/scripts/xs.py list`.\n", encoding="utf-8")
        return hook

    def test_upgrade_moves_dir_yaml_and_updates_pristine_hook(self):
        hook = self.make_legacy_install()
        code, err = self.install_quiet()
        self.assertEqual(code, 0, err)
        self.assertFalse((self.target / ".xstored").exists())
        self.assertTrue((self.target / ".xtemplates" / "scripts" / "xt.py").is_file())
        self.assertFalse((self.target / "xs.yaml").exists())
        # dòng của dự án giữ nguyên; khoá mới của mẫu nối dạng chú thích (T-1732) nên khoá có hiệu lực không đổi
        yaml = (self.target / "xt.yaml").read_text(encoding="utf-8")
        self.assertTrue(yaml.startswith('test: "true"\n\n# Khoá mới của khung (bản t)'), yaml[:80])
        self.assertEqual(xt._yaml_keys(yaml), {"test": "true"})
        self.assertEqual(hook.read_text(encoding="utf-8"), (ROOT / ".claude/hooks/stop-guard.sh").read_text("utf-8"))
        self.assertIn(".xstored/ → .xtemplates/", err)
        self.assertIn("xs.yaml → xt.yaml", err)
        self.assertIn("còn nhắc tên cũ", err)
        self.assertIn("AGENTS.md", err)
        self.assertNotIn("stop-guard.sh", err.split("còn nhắc tên cũ")[1])

    def test_new_manifest_wins_and_legacy_dir_without_manifest_is_removed(self):
        self.install_quiet()
        manifest = (self.target / ".xtemplates" / "harness.sha256.json").read_text(encoding="utf-8")
        (self.target / ".xstored").mkdir()
        (self.target / ".xstored" / "harness.sha256.json").write_text("{}", encoding="utf-8")
        self.install_quiet()
        self.assertEqual((self.target / ".xtemplates" / "harness.sha256.json").read_text(encoding="utf-8"), manifest)
        (self.target / ".xstored").mkdir()
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertFalse((self.target / ".xstored").exists())
        self.assertNotIn("còn nhắc tên cũ", err)

    def test_both_yaml_files_are_kept_with_warning(self):
        self.install_quiet()
        (self.target / "xs.yaml").write_text("test: cu\n", encoding="utf-8")
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertEqual((self.target / "xs.yaml").read_text(encoding="utf-8"), "test: cu\n")
        self.assertIn("có cả xs.yaml và xt.yaml", err)

    def test_legacy_symlink_is_not_followed(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
        (outside / "giu.txt").write_text("x", encoding="utf-8")
        (self.target / ".xstored").symlink_to(outside)
        code, _ = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertTrue((self.target / ".xstored").is_symlink())
        self.assertTrue((outside / "giu.txt").exists())

    def test_legacy_manifest_not_copied_through_dangling_symlink(self):
        """AUD-SEC-616: `.xtemplates/harness.sha256.json` là liên kết treo → manifest cũ không được chép xuyên liên kết
        (tạo file ngoài dự án); liên kết bị gỡ, manifest ghi tại chỗ."""
        self.make_legacy_install()
        outside_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside_dir, ignore_errors=True)
        outside = outside_dir / "tao-ngoai.json"
        (self.target / ".xtemplates").mkdir()
        (self.target / ".xtemplates" / "harness.sha256.json").symlink_to(outside)
        code, err = self.install_quiet()
        self.assertEqual(code, 0, err)
        self.assertFalse(outside.exists())
        self.assertTrue((self.target / ".xtemplates" / "harness.sha256.json").is_file())
        self.assertFalse((self.target / ".xtemplates" / "harness.sha256.json").is_symlink())
        self.assertIn("gỡ liên kết", err)

    def test_legacy_refs_scans_workflows_and_skips_binary(self):
        wf = self.target / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yml").write_text("run: XS_DEBUG=1 bash scripts/dev-task.sh gate\n", encoding="utf-8")
        (self.target / ".claude" / "bin").mkdir(parents=True)
        (self.target / ".claude" / "bin" / "blob").write_bytes(b"\xff\xfe.xstored")
        (self.target / "README.md").write_text("Dùng .xtemplates/scripts/xt.py và xt.yaml.\n", encoding="utf-8")
        self.assertEqual(install.legacy_refs(self.target), [".github/workflows/ci.yml"])


def make_fake_src(base: Path, ruleset: str | None = None) -> Path:
    """Khung giả tối thiểu: không research/, không VERSION, templates/ chỉ có mẫu GitHub (khi có ruleset) — để chạm nhánh 'thiếu'."""
    src = base / "khung"
    (src / "framework").mkdir(parents=True)
    (src / "framework" / "x.md").write_text("x\n", encoding="utf-8")
    (src / "scripts").mkdir()
    for f in ("xt.py", "dev-task.sh", "check-links.py"):
        (src / "scripts" / f).write_text("# giả\n", encoding="utf-8")
    (src / ".claude").mkdir()
    (src / ".claude" / "settings.json").write_text('{"hooks": {}}\n', encoding="utf-8")
    for d in install.HARNESS_DIRS:
        (src / ".claude" / d).mkdir()
    if ruleset is not None:
        for path in (
            ".github/rulesets/tags.json",
            ".github/rulesets/tags-create.json",
            ".github/workflows/release-tag.yml",
            "framework/templates/xt-upgrade.yml",
            "framework/templates/xt-field.yml",
        ):
            (src / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / path, src / path)
        (src / "framework" / "templates").mkdir(parents=True, exist_ok=True)
        (src / "framework" / "templates" / "ruleset-main.json").write_text(ruleset, encoding="utf-8")
        (src / "framework" / "templates" / "PULL-REQUEST.md").write_text("pr\n", encoding="utf-8")
        (src / "framework" / "templates" / "dependabot.yml").write_text("version: 2\n", encoding="utf-8")
        for wf in ("ci.yml", "secret-scan.yml", "pr-title.yml"):
            (src / "framework" / "templates" / wf).write_text("name: x\n", encoding="utf-8")
        (src / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
        (src / ".github" / "workflows" / "merge-gate.yml").write_text("name: merge-gate\n", encoding="utf-8")
        (src / ".github" / "workflows" / "pr-steward.yml").write_text("name: pr-steward\n", encoding="utf-8")
    return src


class InstallEdgeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        # git không được dò ngược lên thư mục cha (TMPDIR nằm trong một repo → framework_label nhặt nhầm SHA)
        ceiling = mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp.parent)})
        ceiling.start()
        self.addCleanup(ceiling.stop)
        self.target = self.tmp / "dich"
        self.target.mkdir()

    def install_quiet(self, *extra) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err):
            code = install.main([str(self.target), "--label", "t", *extra])
        return code, err.getvalue()

    def test_gitignore_check_ignore_and_non_utf8(self):
        """AUD-HAR-180: `.gitignore` không phải UTF-8 không làm install sập (đọc `errors="replace"`, nối bằng append nên
        byte cũ giữ nguyên). AUD-HAR-179: đích là repo git → hỏi `git check-ignore` — mẫu git thật đã chặn (`.claude/`,
        `.autopilot/*`, `*.local.*`, BOM đầu file) không nối dòng thừa; `!` phủ định → nối dòng còn thiếu."""
        gi = self.target / ".gitignore"
        gi.write_bytes(b"caf\xe9\n")
        with redirect_stderr(io.StringIO()):
            install.ensure_gitignore(self.target)  # chưa phải repo: đường lùi so dòng
        self.assertTrue(gi.read_bytes().startswith(b"caf\xe9\n"))
        self.assertTrue(gi.read_bytes().endswith(b"\n.autopilot/\n.claude/settings.local.json\n"))
        subprocess.run(["git", "init", "-q", str(self.target)], check=True)
        for same in (".claude/\n.autopilot/*\n", "﻿.autopilot/\n*.local.*\n", ".claude/**\n.autopilot\n"):
            with self.subTest(same=same):
                gi.write_text(same, encoding="utf-8")
                with redirect_stderr(io.StringIO()):
                    install.ensure_gitignore(self.target)
                self.assertEqual(gi.read_text(encoding="utf-8"), same)
        gi.write_text(".autopilot/\n.claude/*\n!.claude/settings.local.json\n", encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            install.ensure_gitignore(self.target)
        self.assertTrue(gi.read_text(encoding="utf-8").endswith("cá nhân\n.claude/settings.local.json\n"))
        # exclude toàn cục mang tên `.gitignore` (vd ~/.gitignore, git in đường tuyệt đối) không phải luật của repo
        home = self.tmp / "home"
        home.mkdir()
        (home / ".gitignore").write_text(".claude/settings.local.json\n.autopilot/\n", encoding="utf-8")
        cfg = self.tmp / "gitconfig"
        cfg.write_text(f"[core]\n\texcludesFile = {home / '.gitignore'}\n", encoding="utf-8")
        gi.write_text("node_modules/\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg)}), redirect_stderr(io.StringIO()):
            install.ensure_gitignore(self.target)
        self.assertTrue(gi.read_text(encoding="utf-8").endswith("\n.autopilot/\n.claude/settings.local.json\n"))
        self.assertIsNone(install.gitignore_blocks(self.tmp / "khong-co", "x"))  # git lỗi (không phải repo)
        with mock.patch.object(install.subprocess, "run", side_effect=OSError("không có git")):
            self.assertIsNone(install.gitignore_blocks(self.target, "x"))

    def test_warns_when_project_gitignore_hides_framework_files(self):
        """AUD-HAR-300: mẫu tên trần của dự án (`PLAN.md`) che `.xtemplates/framework/templates/PLAN.md` → clone sạch thiếu
        file mẫu; install báo (không sửa `.gitignore` của dự án — `!.xtemplates/**` sẽ kéo cả file dự án cố ý bỏ qua)."""
        subprocess.run(["git", "init", "-q", str(self.target)], check=True)
        gi = self.target / ".gitignore"
        gi.write_text("PLAN.md\n!.xtemplates/framework/templates/BLUEPRINT.md\n*.pyc\n", encoding="utf-8")
        code, out = self.install_quiet()
        self.assertEqual(code, 0, out)
        self.assertIn("⚠ .gitignore của dự án che", out)
        self.assertIn(".xtemplates/framework/templates/PLAN.md (mẫu `PLAN.md`)", out)
        self.assertNotIn("BLUEPRINT.md (mẫu", out)  # `!` phủ định không tính
        self.assertEqual(gi.read_text(encoding="utf-8").splitlines()[0], "PLAN.md")  # không sửa luật của dự án
        gi.write_text("*.md\n", encoding="utf-8")
        out = io.StringIO()
        with redirect_stderr(out):
            install.warn_ignored_framework(self.target)
        self.assertRegex(out.getvalue(), r"và \d+ file khác")  # chỉ liệt kê 5 file đầu
        # Review #452: file khung đã track thì clone sạch vẫn có — không báo (git không bỏ qua file đã track).
        gi.write_text("PLAN.md\n", encoding="utf-8")
        subprocess.run(
            ["git", "-C", str(self.target), "add", "-f", ".xtemplates/framework/templates/PLAN.md"], check=True
        )
        out = io.StringIO()
        with redirect_stderr(out):
            install.warn_ignored_framework(self.target)
        self.assertNotIn("templates/PLAN.md (mẫu", out.getvalue())
        gi.write_text("node_modules/\n", encoding="utf-8")
        code, out = self.install_quiet()
        self.assertNotIn("⚠ .gitignore của dự án che", out)
        self.assertIsNone(install.gitignore_hits(self.tmp / "khong-co", ["x"]))
        self.assertEqual(install.gitignore_hits(self.target, []), [])

    def test_gemini_settings_symlink_and_odd_before_tool(self):
        """AUD-HAR-207: `.gemini/settings.json` là symlink → không ghi xuyên ra ngoài dự án (`skipped-symlink`, như
        AUD-HAR-010); `hooks.BeforeTool` không phải danh sách → giữ nguyên file (`kept`), không thay bằng bản khung im lặng."""
        src = install.adapter_src("gemini")
        outside = self.tmp / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        gem = self.target / ".gemini" / "settings.json"
        gem.parent.mkdir()
        gem.symlink_to(outside)
        self.assertEqual(install.merge_gemini_settings(gem, src), "skipped-symlink")
        self.assertEqual(install.adapter_action(self.target, "gemini"), "skipped-symlink")
        code, err = self.install_quiet("--harness", "gemini")
        self.assertEqual(code, 0, err)
        self.assertEqual(outside.read_text(encoding="utf-8"), "{}")  # file ngoài dự án không bị ghi
        self.assertIn("skipped-symlink", err)
        gem.unlink()
        odd = {"hooks": {"BeforeTool": {"a": 1}}}
        gem.write_text(json.dumps(odd), encoding="utf-8")
        self.assertIsNone(install.gemini_merged(gem, src))
        self.assertEqual(install.merge_gemini_settings(gem, src), "kept")
        self.assertEqual(json.loads(gem.read_text(encoding="utf-8")), odd)
        gem.write_text(json.dumps({"hooks": {"BeforeTool": None}}), encoding="utf-8")  # null = chưa có mục nào
        self.assertEqual(install.merge_gemini_settings(gem, src), "merged")
        self.assertIn(install.GEMINI_HOOK_NAME, gem.read_text(encoding="utf-8"))

    def test_strip_frontmatter_unclosed_keeps_text(self):
        self.assertEqual(install.strip_frontmatter("---\ntitle: x\nkhông đóng\n"), "---\ntitle: x\nkhông đóng\n")
        self.assertEqual(install.strip_frontmatter("---\na: 1\n---\n\nthân\n"), "thân\n")
        self.assertEqual(install.strip_frontmatter(""), "")

    def test_write_atomic_writes_and_cleans_temp_on_failure(self):
        f = self.tmp / "out.json"
        install.write_atomic(f, "nội dung Đ\n")
        self.assertEqual(f.read_text(encoding="utf-8"), "nội dung Đ\n")
        with mock.patch.object(install.os, "replace", side_effect=OSError("đĩa đầy")):
            with self.assertRaises(OSError):
                install.write_atomic(f, "mới\n")
        self.assertEqual(f.read_text(encoding="utf-8"), "nội dung Đ\n")  # bản cũ còn nguyên
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.endswith(".tmp")], [])  # không rác

    def test_merge_hooks_symlink_destination_is_skipped(self):
        outside = self.tmp / "ngoai.json"
        outside.write_text("{}", encoding="utf-8")
        dst = self.tmp / "settings.json"
        dst.symlink_to(outside)
        src = self.tmp / "src.json"
        src.write_text('{"hooks": {"Stop": [{"hooks": [{"command": "x"}]}]}}', encoding="utf-8")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(install.merge_hooks(src, dst), "skipped-symlink")
        self.assertIn("bỏ qua symlink", err.getvalue())
        self.assertEqual(outside.read_text(encoding="utf-8"), "{}")

    def test_merge_hooks_updates_framework_matcher_only(self):
        """D-057: hook của khung đã đăng ký với matcher cũ → cập nhật; mục có lệnh riêng của dự án → giữ nguyên."""
        cmd, own = "bash pre-mcp-guard.sh", "bash rieng.sh"
        src = self.tmp / "src.json"
        new = {"matcher": "mcp__.*(merge|create_pull_request).*", "hooks": [{"command": cmd}]}
        src.write_text(json.dumps({"hooks": {"PreToolUse": [new]}}), encoding="utf-8")
        dst = self.tmp / "settings.json"
        old = {"hooks": {"PreToolUse": [{"matcher": "mcp__.*merge.*", "hooks": [{"command": cmd}]}]}}
        dst.write_text(json.dumps(old), encoding="utf-8")
        dst.chmod(0o644)
        self.assertEqual(install.merge_hooks(src, dst), "merged-hooks")
        self.assertEqual(
            json.loads(dst.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["matcher"], new["matcher"]
        )
        self.assertEqual(dst.stat().st_mode & 0o777, 0o644)  # AUD-TEST-142: merge không hạ settings.json về 0600
        self.assertEqual(install.merge_hooks(src, dst), "kept")
        mixed = {"matcher": "mcp__.*merge.*", "hooks": [{"command": cmd}, {"command": own}]}
        dst.write_text(json.dumps({"hooks": {"PreToolUse": [mixed]}}), encoding="utf-8")
        self.assertEqual(install.merge_hooks(src, dst), "kept")
        self.assertEqual(
            json.loads(dst.read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["matcher"], "mcp__.*merge.*"
        )

    def test_merge_hooks_upgrades_legacy_relative_commands_without_duplicates(self):
        """Khung 2.x đăng ký hook dạng tương đối: nâng bản đổi sang dạng `${CLAUDE_PROJECT_DIR}`, không đăng ký lần hai
        (dhcb 2.0.0 → 3.15.1: 7 hook chạy đôi); dự án đã bị cài đôi thì gỡ bản lặp; hook riêng giữ nguyên."""
        cmd = 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/pre-bash-guard.sh"'
        legacy, own = "bash .claude/hooks/pre-bash-guard.sh", "bash .claude/hooks/rieng.sh"
        src = self.tmp / "src.json"
        src.write_text(
            json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": cmd}]}]}}), encoding="utf-8"
        )
        dst = self.tmp / "settings.json"

        def commands() -> list[list[str]]:
            pre = json.loads(dst.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
            return [[h["command"] for h in e["hooks"]] for e in pre]

        own_entry = {"matcher": "Bash", "hooks": [{"command": own}]}
        old = {"matcher": "Bash", "hooks": [{"command": legacy, "timeout": 600}]}
        dst.write_text(json.dumps({"hooks": {"PreToolUse": [own_entry, old]}}), encoding="utf-8")
        report: dict[str, object] = {}
        self.assertEqual(install.merge_hooks(src, dst, report=report), "merged-hooks")
        self.assertEqual(commands(), [[own], [cmd]])
        self.assertEqual(report["hooks_added"], [])
        self.assertEqual(install.merge_hooks(src, dst), "kept")
        doubled = {"matcher": "Bash", "hooks": [{"command": cmd}]}
        dst.write_text(json.dumps({"hooks": {"PreToolUse": [own_entry, old, doubled]}}), encoding="utf-8")
        self.assertEqual(install.merge_hooks(src, dst), "merged-hooks")
        self.assertEqual(commands(), [[own], [cmd]])

    def test_merge_hooks_invalid_or_missing_json_is_reported(self):
        src = self.tmp / "src.json"
        src.write_text('{"hooks": {}}', encoding="utf-8")
        dst = self.tmp / "settings.json"
        dst.write_text("{không phải json", encoding="utf-8")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(install.merge_hooks(src, dst), "invalid-json")
        self.assertIn("HOOK CHƯA ĐĂNG KÝ", err.getvalue())
        self.assertEqual(dst.read_text(encoding="utf-8"), "{không phải json")  # không đè
        with redirect_stderr(io.StringIO()):
            self.assertEqual(install.merge_hooks(src, self.tmp / "khong-co.json"), "invalid-json")
        # AUD-HAR-310: JSON hợp lệ nhưng gốc không phải object — trước ném AttributeError ở `_merge_hook_events`
        for body in ("[]", "null", '"x"'):
            dst.write_text(body, encoding="utf-8")
            with self.subTest(body=body), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(install.merge_hooks(src, dst), "invalid-json")
                self.assertIn("không phải object JSON", err.getvalue())
                self.assertEqual(dst.read_text(encoding="utf-8"), body)

    def test_install_with_invalid_existing_settings_keeps_it(self):
        settings = self.target / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text("{hỏng", encoding="utf-8")
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertEqual(settings.read_text(encoding="utf-8"), "{hỏng")
        self.assertIn("invalid-json 1", err)

    def test_framework_label_variants(self):
        self.assertEqual(install.framework_label("v9"), "v9")
        src = self.tmp / "khung"
        src.mkdir()
        with mock.patch.object(install, "SRC", src):
            self.assertEqual(install.framework_label(None), "unknown")  # thiếu VERSION, không phải git repo
            (src / "VERSION").write_text("1.2.3\n", encoding="utf-8")
            ok = subprocess.CompletedProcess([], 0, stdout="abc1234\n", stderr="")
            with mock.patch.object(install.subprocess, "run", return_value=ok) as run:
                self.assertEqual(install.framework_label(None), "1.2.3 (abc1234)")
            self.assertIn(str(src), run.call_args.args[0])
            for result in (
                subprocess.CompletedProcess([], 128, stdout="", stderr="not a repo"),
                subprocess.CompletedProcess([], 0, stdout="  \n", stderr=""),
            ):
                with mock.patch.object(install.subprocess, "run", return_value=result):
                    self.assertEqual(install.framework_label(None), "1.2.3")
            for exc in (OSError("không có git"), subprocess.TimeoutExpired("git", 10)):
                with mock.patch.object(install.subprocess, "run", side_effect=exc):
                    self.assertEqual(install.framework_label(None), "1.2.3")

    def test_no_harness_skips_claude_dir_and_harness_hashes(self):
        code, _ = self.install_quiet("--no-harness")
        self.assertEqual(code, 0)
        self.assertFalse((self.target / ".claude").exists())
        # manifest vẫn ghi để file gốc nâng được không gộp tay (T-1732) — chỉ hash file gốc, không có file harness
        legacy = json.loads((self.target / ".xtemplates" / "harness.sha256.json").read_text(encoding="utf-8"))
        self.assertEqual(set(legacy), set(install.ROOT_TEMPLATES))
        self.assertTrue((self.target / ".xtemplates" / "framework").is_dir())
        self.assertTrue((self.target / "AGENTS.md").exists())

    def test_own_root_file_message_is_not_edited_old_copy(self):  # AUD-HAR-052
        (self.target / "AGENTS.md").write_text("# luật riêng\n", encoding="utf-8")
        hook = self.target / ".claude" / "hooks" / "guard.py"
        hook.parent.mkdir(parents=True)
        hook.write_text("# của tôi\n", encoding="utf-8")
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertNotIn("bạn đã sửa bản cũ", err)
        self.assertIn("AGENTS.md: giữ file của dự án", err)
        self.assertIn("hàng rào", err)

    def test_preexisting_modified_hook_gets_new_file_once_and_template_hash(self):
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        hook.parent.mkdir(parents=True)
        hook.write_text("# của tôi\n", encoding="utf-8")
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertEqual(hook.read_text(encoding="utf-8"), "# của tôi\n")
        new = hook.with_name("stop-guard.sh.xtemplates-new")
        self.assertTrue(new.exists())
        self.assertIn(".xtemplates-new", err)
        manifest = json.loads((self.target / ".xtemplates" / "harness.sha256.json").read_text(encoding="utf-8"))
        # D-114: `updated-new` ghi hash MẪU mới (không phải hash file của dự án) → lần sau mẫu không đổi thì im lặng
        self.assertEqual(
            manifest[".claude/hooks/stop-guard.sh"], stored((ROOT / ".claude/hooks/stop-guard.sh").read_bytes())
        )
        self.assertIn(".claude/hooks/session-start.sh", manifest)
        new.unlink()  # dự án đã xem/gộp bản mới
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertFalse(new.exists())  # `kept-own`: không ghi lại `.xtemplates-new`
        self.assertRegex(err, r"✓ \.claude/: .*kept-own 1")
        self.assertNotIn("có file .xtemplates-new", err)
        self.assertEqual(hook.read_text(encoding="utf-8"), "# của tôi\n")

    def test_harness_symlink_is_skipped_and_hash_kept(self):
        """AUD-HAR-010 cho file harness: đích là symlink → `skipped-symlink`, không ghi qua liên kết; chưa có hash thì
        không ghi, đã có hash thì giữ nguyên (symlink không thuộc `HASHED`) — hex trần của manifest cũ ghi lại dạng
        `sha256:<hex>`."""
        outside = self.tmp / "ngoai.sh"
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        hook.parent.mkdir(parents=True)
        hook.symlink_to(outside)
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertFalse(outside.exists())
        self.assertRegex(err, r"✓ \.claude/: .*skipped-symlink 1")
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        self.assertNotIn(".claude/hooks/stop-guard.sh", manifest)
        manifest[".claude/hooks/stop-guard.sh"] = install.sha256(b"ban cu\n")
        mf.write_text(json.dumps(manifest), encoding="utf-8")
        self.install_quiet()
        self.assertEqual(json.loads(mf.read_text(encoding="utf-8"))[".claude/hooks/stop-guard.sh"], stored(b"ban cu\n"))
        self.assertFalse(outside.exists())

    def test_missing_root_template_is_skipped(self):
        with mock.patch.dict(install.ROOT_TEMPLATES, {"KHONG-CO.md": "KHONG-CO.md"}):
            code, _ = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertFalse((self.target / "KHONG-CO.md").exists())
        self.assertTrue((self.target / "AGENTS.md").exists())

    def test_gitignore_is_appended_not_replaced(self):
        gi = self.target / ".gitignore"
        gi.write_text("node_modules/\n", encoding="utf-8")
        code, err = self.install_quiet()
        self.assertEqual(code, 0)
        self.assertEqual(
            gi.read_text(encoding="utf-8"),
            "node_modules/\n\n# Công cụ quy trình: trạng thái autopilot cục bộ, settings cá nhân\n.autopilot/\n"
            ".claude/settings.local.json\n",
        )
        self.assertIn("thêm .autopilot/, .claude/settings.local.json", err)
        self.install_quiet()  # chạy lại: đã có dòng → không nhân đôi
        self.assertEqual(gi.read_text(encoding="utf-8").count(".autopilot/"), 1)
        self.assertEqual(gi.read_text(encoding="utf-8").count("settings.local.json"), 1)
        # LOOP-HARNESS-032: dự án đã có `.autopilot/` (bản cũ) → chỉ thêm dòng còn thiếu
        gi.write_text("node_modules/\n.autopilot/\n", encoding="utf-8")
        _, err = self.install_quiet()
        self.assertIn("thêm .claude/settings.local.json", err)
        self.assertEqual(gi.read_text(encoding="utf-8").count(".autopilot/"), 1)
        # review #381: dòng tương đương (có `/` đầu, glob, khoảng trắng cuối) → không nối dòng trùng nghĩa
        for same in ("/.autopilot\n**/.claude/settings.local.json  \n", ".autopilot \n*.local.json\n"):
            with self.subTest(same=same):
                gi.write_text(same, encoding="utf-8")
                self.install_quiet()
                self.assertEqual(gi.read_text(encoding="utf-8"), same)
        self.assertEqual(set(install.GITIGNORE_EQUIV[".claude/settings.local.json"]), set(xt.SETTINGS_LOCAL_IGNORES))
        self.assertEqual(set(install.GITIGNORE_EQUIV[".autopilot/"]), set(xt.AUTOPILOT_IGNORES))

    def test_minimal_framework_without_research_templates_or_version(self):
        with mock.patch.object(install, "SRC", make_fake_src(self.tmp)):
            code, err = self.install_quiet()
        self.assertEqual(code, 0, err)
        xt_dir = self.target / ".xtemplates"
        self.assertFalse((xt_dir / "research").exists())
        self.assertFalse((xt_dir / "scripts" / "xt_adapter.py").exists())  # khung tối giản không có adapter
        self.assertTrue((xt_dir / "framework" / "x.md").exists())
        self.assertEqual((xt_dir / "VERSION").read_text(encoding="utf-8"), "t\n")
        self.assertFalse((self.target / "AGENTS.md").exists())  # không có mẫu → không tạo
        self.assertTrue((self.target / ".claude" / "settings.json").exists())

    def test_with_github_unreadable_or_checkless_ruleset_has_no_warning(self):
        cases = {
            "không phải json": "{không phải json",
            "thiếu khoá rules": "{}",
            "rules không có check": '{"rules": [{"type": "deletion"}]}',
        }
        for name, content in cases.items():
            with self.subTest(name):
                target = self.tmp / ("dich-" + str(len(name)))
                target.mkdir()
                src = make_fake_src(self.tmp / ("src-" + str(len(name))), ruleset=content)
                err = io.StringIO()
                with mock.patch.object(install, "SRC", src), redirect_stderr(err):
                    self.assertEqual(install.main([str(target), "--label", "t", "--with-github"]), 0)
                self.assertNotIn("required check", err.getvalue())
                self.assertEqual((target / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"), content)
                self.assertTrue((target / ".github" / "dependabot.yml").exists())

    def test_run_as_script(self):
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "install.py"), str(self.target), "--label", "cli", "--no-harness"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.target / ".xtemplates" / "VERSION").read_text(encoding="utf-8"), "cli\n")
        self.assertIn("[install] Xong.", r.stderr)


class InstallPresetTest(unittest.TestCase):
    """Preset merge/review chỉ khởi tạo xt.yaml mới; plan, hash và các lần nâng bản giữ đúng lựa chọn."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.target = self.tmp / "dich"
        self.target.mkdir()

    def install(self, *extra: str, harness: bool = False) -> str:
        err = io.StringIO()
        flags = [] if harness else ["--no-harness"]
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target), "--label", "t", *flags, *extra]), 0)
        return err.getvalue()

    def plan(self, *extra: str) -> dict:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([str(self.target), "--plan", "--no-harness", *extra]), 0)
        return json.loads(out.getvalue())

    def policy(self) -> dict:
        return json.loads((self.target / install.MANIFEST_V2).read_text(encoding="utf-8"))["policy"]

    def yaml(self) -> str:
        return (self.target / "xt.yaml").read_text(encoding="utf-8")

    def assert_preset(self, name: str) -> None:
        text = self.yaml()
        for key, value in install.INSTALL_PRESETS[name].items():
            self.assertRegex(text, rf"(?m)^{key}: {value}$")

    def test_fresh_plan_matches_policy_and_installed_hash(self):
        for preset in (None, "safe", "autonomous"):
            with self.subTest(preset=preset):
                self.target = self.tmp / str(preset)
                self.target.mkdir()
                flags = [] if preset is None else ["--preset", preset]
                plan = self.plan(*flags)
                self.assertEqual(list(self.target.iterdir()), [])
                self.assertEqual(plan["preset"]["template"], preset or "autonomous")
                self.assertEqual(plan["preset"]["applied"], preset is not None)
                self.install(*flags)
                self.assert_preset(preset or "autonomous")
                self.assertEqual(plan["manifest"]["policy"], self.policy())
                self.assertEqual(self.policy().get("install_preset"), preset)
                self.assertEqual(install.load_manifest(self.target)["xt.yaml"], install.sha256(self.yaml().encode()))

    def test_reinstall_keeps_safe_even_with_other_explicit_preset(self):
        self.install("--preset", "safe")
        before = self.yaml()
        for flags in ((), ("--preset", "autonomous"), ("--preset", "safe")):
            with self.subTest(flags=flags):
                plan = self.plan(*flags)
                self.assertEqual(plan["preset"]["template"], "safe")
                self.assertFalse(plan["preset"]["applied"])
                self.assertEqual(next(f["action"] for f in plan["files"] if f["path"] == "xt.yaml"), "kept")
                self.install(*flags, "--with-github", harness=True)
                self.assertEqual(self.yaml(), before)
                self.assertEqual(self.policy(), plan["manifest"]["policy"])
                self.assertEqual(self.policy()["install_preset"], "safe")
                self.assertFalse((self.target / "xt.yaml.xtemplates-new").exists())

    def test_existing_project_is_not_changed_or_marked_as_safe(self):
        own = install.template_body((ROOT / "framework/templates/xt.yaml").read_text(encoding="utf-8"))
        own = own.replace("merge_autonomy: L3", "merge_autonomy: L2") + "\n# lựa chọn riêng\n"
        (self.target / "xt.yaml").write_text(own, encoding="utf-8")
        plan = self.plan("--preset", "safe")
        self.assertTrue(plan["preset"]["existing_yaml"])
        self.assertFalse(plan["preset"]["applied"])
        self.assertNotIn("install_preset", plan["manifest"]["policy"])
        self.assertIn("giữ chính sách", self.install("--preset", "safe"))
        self.assertEqual(self.yaml(), own)
        self.assertNotIn("install_preset", self.policy())
        self.install()
        self.assertEqual(self.yaml(), own)

    def test_own_changes_survive_reinstall_and_template_updates_keep_safe(self):
        self.install("--preset", "safe")
        original = self.yaml()
        (self.target / "xt.yaml").write_text(
            original.replace("merge_autonomy: L1", "merge_autonomy: L2"), encoding="utf-8"
        )
        own = self.yaml()
        self.install("--preset", "autonomous")
        self.assertEqual(self.yaml(), own)
        self.assertEqual(self.policy()["install_preset"], "safe")
        (self.target / "xt.yaml").write_text(original, encoding="utf-8")
        source_bytes = install.source_bytes

        def newer(src: Path, transform=None) -> bytes:
            data = source_bytes(src, transform)
            return data + b"\n# template revision\n" if src.name == "xt.yaml" else data

        with mock.patch.object(install, "source_bytes", newer):
            plan = self.plan()
            self.assertEqual(next(f["action"] for f in plan["files"] if f["path"] == "xt.yaml"), "updated")
            self.install()
        self.assertIn("# template revision", self.yaml())
        self.assert_preset("safe")
        self.assertEqual(install.load_manifest(self.target)["xt.yaml"], install.sha256(self.yaml().encode()))

    def test_legacy_yaml_preserves_project_choice(self):
        own = install.template_body((ROOT / "framework/templates/xt.yaml").read_text(encoding="utf-8"))
        own = own.replace("merge_autonomy: L3", "merge_autonomy: L2")
        (self.target / "xs.yaml").write_text(own, encoding="utf-8")
        self.assertFalse(self.plan("--preset", "safe")["preset"]["applied"])
        self.install("--preset", "safe")
        self.assertEqual(self.yaml(), own)
        self.assertFalse((self.target / "xs.yaml").exists())
        self.assertNotIn("install_preset", self.policy())

    def test_symlinks_never_persist_an_unapplied_preset(self):
        outside = self.tmp / "outside.yaml"
        outside.write_text("private: keep\n", encoding="utf-8")
        for rel in ("xt.yaml", "xt.yaml.xtemplates-new"):
            with self.subTest(rel=rel):
                self.target = self.tmp / rel
                self.target.mkdir()
                (self.target / rel).symlink_to(outside)
                plan = self.plan("--preset", "safe")
                self.assertFalse(plan["preset"]["applied"])
                self.assertNotIn("install_preset", plan["manifest"]["policy"])
                self.install("--preset", "safe")
                self.assertNotIn("install_preset", self.policy())
                self.assertEqual(outside.read_text(encoding="utf-8"), "private: keep\n")

    def test_invalid_persisted_preset_is_ignored(self):
        path = self.target / install.MANIFEST_V2
        path.parent.mkdir()
        for data in (
            b"invalid",
            b"[]",
            b'{"policy": null}',
            b'{"policy": {"install_preset": []}}',
            b'{"policy": {"install_preset": "other"}}',
        ):
            with self.subTest(data=data):
                path.write_bytes(data)
                self.assertIsNone(install.installed_preset(self.target))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            install.main([str(self.target), "--preset", "unknown"])
        self.assertEqual(err.exception.code, 2)

    def test_lost_preset_provenance_never_reverts_existing_policy(self):
        corruptions = {
            "missing": None,
            "invalid-json": b"not-json",
            "invalid-utf8": b"\xff",
            "no-policy": b'{"schema": 1}',
            "no-preset": b'{"policy": {"ask_removal": "manifest-only"}}',
            "unknown-preset": b'{"policy": {"install_preset": "unknown"}}',
            "null-policy": b'{"policy": null}',
            "null-preset": b'{"policy": {"install_preset": null}}',
        }
        for name, content in corruptions.items():
            for requested in (None, "safe", "autonomous"):
                with self.subTest(corruption=name, requested=requested):
                    self.target = self.tmp / f"{name}-{requested}"
                    self.target.mkdir()
                    self.install("--preset", "safe")
                    before = self.yaml()
                    manifest = self.target / install.MANIFEST_V2
                    if content is None:
                        manifest.unlink()
                    else:
                        manifest.write_bytes(content)
                    flags = [] if requested is None else ["--preset", requested]
                    plan = self.plan(*flags)
                    entry = next(f for f in plan["files"] if f["path"] == "xt.yaml")
                    self.assertEqual(entry["action"], "updated-new")
                    self.assertFalse(plan["preset"]["applied"])
                    self.assertNotIn("install_preset", plan["manifest"]["policy"])
                    self.install(*flags)
                    self.assertEqual(self.yaml(), before)
                    self.assertNotIn("install_preset", self.policy())
                    self.install()
                    self.assertEqual(self.yaml(), before)


class InstallPlanTest(unittest.TestCase):
    """`--plan` + manifest.json (REC-09): kế hoạch không ghi gì; chỉ gỡ `ask` mà manifest chứng minh do khung đặt."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name).resolve() / "dich"
        self.target.mkdir()
        self.settings = self.target / ".claude" / "settings.json"

    def install(self, *extra) -> int:
        with redirect_stderr(io.StringIO()):
            return install.main([str(self.target), "--label", "t", *extra])

    def plan(self, *extra) -> dict:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = install.main([str(self.target), "--plan", *extra])
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def snapshot(self) -> dict[str, bytes]:
        return {p.relative_to(self.target).as_posix(): p.read_bytes() for p in self.target.rglob("*") if p.is_file()}

    def write_settings(self, perms: dict, **extra) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(json.dumps({"permissions": perms, **extra}), encoding="utf-8")

    def manifest(self) -> dict:
        return json.loads((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))

    def test_install_plan_fresh_writes_nothing(self):
        before = self.snapshot()
        plan = self.plan("--with-github")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.target / ".xtemplates").exists())
        self.assertEqual(plan["schema"], 1)
        self.assertEqual(plan["settings"], {"action": "copied"})
        actions = {f["path"]: f["action"] for f in plan["files"]}
        self.assertEqual(actions[".claude/hooks/stop-guard.sh"], "copied")
        self.assertEqual(actions["AGENTS.md"], "copied")
        self.assertEqual(actions[".github/rulesets/main.json"], "copied")
        self.assertEqual(actions[".github/workflows/ci.yml"], "copied")
        self.assertEqual(actions[".github/workflows/secret-scan.yml"], "copied")
        self.assertFalse(plan["legacy_migration"])
        self.assertFalse(plan["manifest"]["present"])

    def test_install_plan_matches_real_install_actions(self):
        self.install()
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        hook.write_text("# của tôi\n", encoding="utf-8")
        (self.target / "AGENTS.md").unlink()
        (self.target / "CLAUDE.md").write_text("# luật riêng\n", encoding="utf-8")
        before = self.snapshot()
        plan = self.plan()
        self.assertEqual(self.snapshot(), before)
        actions = {f["path"]: f["action"] for f in plan["files"]}
        # T-1732: mẫu không đổi từ lần cài trước → file dự án đã sửa (hook lẫn file gốc) là `kept-own`
        self.assertEqual(actions[".claude/hooks/stop-guard.sh"], "kept-own")
        self.assertEqual(actions["CLAUDE.md"], "kept-own")
        self.assertEqual(actions["AGENTS.md"], "copied")
        self.assertEqual(actions["PROGRESS.md"], "kept")
        self.assertEqual(plan["settings"]["action"], "kept")
        self.assertTrue(plan["manifest"]["present"])
        forced = self.plan("--force-harness")
        self.assertEqual({f["path"]: f["action"] for f in forced["files"]}[".claude/hooks/stop-guard.sh"], "copied")
        self.assertEqual(forced["settings"], {"action": "copied"})
        self.install()
        self.assertEqual(sorted(p.name for p in self.target.rglob("*.xtemplates-new")), [])
        self.assertEqual((self.target / "CLAUDE.md").read_text(encoding="utf-8"), "# luật riêng\n")
        # mẫu đổi so với lần cài trước (hash lần trước khác) → kế hoạch `updated-new`, bản thật ghi `.xtemplates-new`
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        m = json.loads(mf.read_text(encoding="utf-8"))
        m[".claude/hooks/stop-guard.sh"] = m["CLAUDE.md"] = install.sha256(b"ban khung cu\n")
        mf.write_text(json.dumps(m), encoding="utf-8")
        actions = {f["path"]: f["action"] for f in self.plan()["files"]}
        self.assertEqual((actions[".claude/hooks/stop-guard.sh"], actions["CLAUDE.md"]), ("updated-new",) * 2)
        self.install()
        self.assertTrue(hook.with_name("stop-guard.sh.xtemplates-new").exists())
        self.assertTrue((self.target / "CLAUDE.md.xtemplates-new").exists())

    def test_install_plan_github_matches_real_install(self):
        own = self.target / ".github" / "workflows" / "ci.yml"
        own.parent.mkdir(parents=True)
        own.write_text("name: CI riêng\n", encoding="utf-8")
        actions = {f["path"]: f["action"] for f in self.plan("--with-github")["files"]}
        self.assertEqual(actions[".github/workflows/ci.yml"], "updated-new")  # file dự án: giữ, mẫu ra .xtemplates-new
        self.assertEqual(actions[".github/workflows/secret-scan.yml"], "copied")
        self.install("--with-github")
        actions = {f["path"]: f["action"] for f in self.plan("--with-github")["files"]}
        self.assertEqual(actions[".github/workflows/secret-scan.yml"], "kept")
        self.assertTrue(own.with_name("ci.yml.xtemplates-new").exists())
        self.assertFalse([f for f in self.plan()["files"] if f["path"].startswith(".github/")])  # chỉ khi --with-github

    def test_install_plan_reports_permission_and_hook_diff(self):
        self.write_settings({"allow": ["Bash(make *)"], "ask": ["Bash(git merge *)"], "deny": []})
        (self.target / ".xtemplates").mkdir()
        (self.target / ".xtemplates" / "manifest.json").write_text(
            json.dumps({"rules": {"ask": ["Bash(git merge *)"]}}), encoding="utf-8"
        )
        before = self.snapshot()
        plan = self.plan()
        self.assertEqual(self.snapshot(), before)
        st = plan["settings"]
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(st["action"], "merged-hooks")
        self.assertEqual(st["permissions"]["allow_add"], ["Bash"])
        self.assertEqual(st["permissions"]["deny_add"], ours["permissions"]["deny"])
        self.assertEqual(st["permissions"]["ask_remove"], ["Bash(git merge *)"])
        self.assertEqual(st["permissions"]["ask_unproven"], [])
        self.assertIn("PreToolUse", {h["event"] for h in st["hooks_added"]})
        self.assertEqual(st["hooks_matcher_updated"], [])

    def test_skill_shadowed_by_project_command_is_not_installed(self):
        """Lệnh riêng của dự án thắng skill khung cùng tên (dhcb `/gate`, `/review`, `/adr` — chủ repo 2026-10-22)."""
        commands = self.target / ".claude" / "commands"
        commands.mkdir(parents=True)
        (commands / "gate.md").write_text("# /gate của dự án\n", encoding="utf-8")
        self.assertEqual(self.plan()["skills_shadowed"], ["gate"])
        self.assertNotIn(".claude/skills/gate/SKILL.md", {f["path"] for f in self.plan()["files"]})
        self.assertEqual(self.plan("--no-harness")["skills_shadowed"], [])
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 0)
        self.assertIn("không cài skill khung trùng lệnh riêng của dự án (.claude/commands/): gate", err.getvalue())
        skills = self.target / ".claude" / "skills"
        self.assertFalse((skills / "gate").exists())
        self.assertTrue((skills / "review" / "SKILL.md").is_file())
        manifest = json.loads((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn(".claude/skills/gate/SKILL.md", manifest["files"])

    def test_unregistered_framework_hook_is_not_installed(self):
        """Hook khung chưa đăng ký trong settings.json không chép (file hook mồ côi ở dự án đích); `post-tool-failure.sh`
        đăng ký từ T-1822 (chủ repo duyệt 2026-10-26) nên chép — ca chưa đăng ký giả bằng cách bỏ nó khỏi tập đăng ký."""
        registered = install.registered_hooks()
        self.assertIn("post-tool-failure.sh", registered)
        self.assertIn(".claude/hooks/post-tool-failure.sh", {f["path"] for f in self.plan()["files"]})
        with unittest.mock.patch.object(
            install, "registered_hooks", return_value=registered - {"post-tool-failure.sh"}
        ):
            self.assertNotIn(".claude/hooks/post-tool-failure.sh", {f["path"] for f in self.plan()["files"]})
            self.assertEqual(self.install(), 0)
        hooks = self.target / ".claude" / "hooks"
        self.assertFalse((hooks / "post-tool-failure.sh").exists())
        self.assertTrue((hooks / "_lib.sh").is_file())  # file nạp cạnh hook đã đăng ký vẫn chép
        self.assertTrue((hooks / "guard.py").is_file())

    def test_own_permissions_keeps_project_permissions_and_relative_hooks(self):
        """`harness_permissions: own` (dhcb — chủ repo 2026-10-22): không thêm allow/deny của khung; dự án dùng lệnh hook
        khung dạng tương đối `bash .claude/hooks/x.sh` → mọi lệnh khung ghi dạng đó (ADR-0073)."""
        (self.target / "xt.yaml").write_text("lint: x\nharness_permissions: own  # dhcb\n", encoding="utf-8")
        perms = {"allow": ["Bash(git add:*)"], "ask": ["Read(.env)"], "deny": []}
        relative = {"hooks": [{"type": "command", "command": "bash .claude/hooks/stop-guard.sh"}]}
        # Hook RIÊNG của dự án dạng tuyệt đối không tính là "dự án dùng dạng tuyệt đối cho hook khung" (review #452).
        mine = {"hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/rieng.sh"'}]}
        self.write_settings(perms, hooks={"Stop": [relative, mine]})
        plan = self.plan()["settings"]
        self.assertEqual(plan["permissions"], dict.fromkeys(install.NO_PERMISSION_CHANGES, []))
        self.assertEqual(self.install(), 0)
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"], perms)
        commands = [h["command"] for es in data["hooks"].values() for e in es for h in e["hooks"]]
        self.assertTrue(commands)
        mine_cmd = 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/rieng.sh"'
        self.assertEqual(
            [c for c in commands if c != mine_cmd and not re.fullmatch(r"bash \.claude/hooks/[a-z0-9-]+\.sh", c)], []
        )
        self.assertEqual(commands.count("bash .claude/hooks/stop-guard.sh"), 1)
        self.assertEqual(self.plan()["settings"]["action"], "kept")

    def test_own_permissions_keeps_absolute_hook_form(self):
        """AUD-HAR-301 (xboss, ADR-0073): dự án `own` đang dùng lệnh hook khung dạng `${CLAUDE_PROJECT_DIR}` (chạy được khi
        phiên không mở ở gốc repo) → giữ dạng tuyệt đối, không đổi sang tương đối; quyền vẫn không đụng."""
        (self.target / "xt.yaml").write_text("harness_permissions: own\n", encoding="utf-8")
        perms = {"allow": ["Bash(git add:*)"], "ask": [], "deny": []}
        canonical = {
            "hooks": [{"type": "command", "command": 'bash "${CLAUDE_PROJECT_DIR}/.claude/hooks/stop-guard.sh"'}]
        }
        self.write_settings(perms, hooks={"Stop": [canonical]})
        synced = self.plan()["settings"]["hooks_matcher_updated"]
        self.assertFalse([s for s in synced if "command_to" in s])  # không lệnh nào bị đổi dạng
        self.assertEqual(self.install(), 0)
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"], perms)
        commands = [h["command"] for es in data["hooks"].values() for e in es for h in e["hooks"]]
        self.assertTrue(commands)
        self.assertEqual([c for c in commands if "${CLAUDE_PROJECT_DIR}/.claude/hooks/" not in c], [])
        self.assertEqual(self.plan()["settings"]["action"], "kept")
        # AUD-HAR-306: log nói đúng dạng đã giữ (trước luôn in "dạng tương đối" — thấy ở xboss #710)
        self.write_settings(perms, hooks={"Stop": [canonical]})
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 0)
        self.assertIn("đã gộp hooks của khung (giữ dạng ${CLAUDE_PROJECT_DIR} của dự án)", err.getvalue())
        self.write_settings(perms)
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 0)
        self.assertIn("đã gộp hooks của khung (dạng tương đối)", err.getvalue())
        for text in ("harness_permissions: build\n", "harness_permissions: own"):
            (self.target / "xt.yaml").write_text(text, encoding="utf-8")
            self.assertEqual(install.own_permissions(self.target), text.endswith("own"))
        (self.target / "xt.yaml").write_bytes(b"\xff")
        self.assertFalse(install.own_permissions(self.target))

    def test_own_permissions_fresh_or_forced_copy_has_no_framework_permissions(self):
        """Cài mới / `--force-harness` với `harness_permissions: own` (review #224): settings.json chép từ khung không mang
        `permissions` của khung, lệnh hook dạng tương đối; manifest không ghi rule khung."""
        (self.target / "xt.yaml").write_text("harness_permissions: own\n", encoding="utf-8")
        self.assertEqual(self.plan()["settings"]["action"], "copied")
        for extra in ((), ("--force-harness",)):
            with self.subTest(extra=extra):
                self.assertEqual(self.install(*extra), 0)
                data = json.loads(self.settings.read_text(encoding="utf-8"))
                self.assertNotIn("permissions", data)
                commands = [h["command"] for es in data["hooks"].values() for e in es for h in e["hooks"]]
                self.assertTrue(commands)
                self.assertFalse([c for c in commands if "CLAUDE_PROJECT_DIR" in c])
                manifest = json.loads((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["rules"], {"allow": [], "ask": [], "deny": []})

    def test_install_plan_reports_matcher_update(self):
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        old = json.loads(json.dumps(ours))
        for entries in old["hooks"].values():
            for e in entries:
                if "matcher" in e:
                    e["matcher"] = "Cu"
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps(old), encoding="utf-8")
        st = self.plan()["settings"]
        self.assertTrue(st["hooks_matcher_updated"])
        self.assertEqual(st["hooks_matcher_updated"][0]["matcher_from"], "Cu")

    def test_install_raises_hook_timeout_never_lowers(self):
        """Review #454 (D-382): khung nâng `timeout` hook guard 600 → 1200 s — gộp hooks phải nâng `timeout` của hook khung
        đã có ở dự án khi nhỏ hơn bản khung; giá trị dự án lớn hơn thì giữ (không hạ)."""
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        guard = [h for e in ours["hooks"]["PreToolUse"] for h in e["hooks"] if "pre-bash-guard" in h["command"]][0]
        old = json.loads(json.dumps(ours))
        handlers = [h for es in old["hooks"].values() for e in es for h in e["hooks"]]
        for h in handlers:
            if "pre-bash-guard" in h["command"]:
                h["timeout"] = 600
            elif "timeout" in h:
                h["timeout"] = 99999  # dự án tự nâng: giữ
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(json.dumps(old), encoding="utf-8")
        synced = self.plan()["settings"]["hooks_matcher_updated"]
        self.assertIn(
            {
                "event": "PreToolUse",
                "commands": [guard["command"]],
                "command": guard["command"],
                "timeout_from": 600,
                "timeout_to": guard["timeout"],
            },
            synced,
        )
        self.assertEqual(self.install(), 0)
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        got = [h for es in data["hooks"].values() for e in es for h in e["hooks"]]
        # guard dùng lại ở nhiều sự kiện (PreToolUse Bash, PreSkillShellCommand — T-5081): mọi mục đều được nâng
        guard_entries = [h for h in handlers if "pre-bash-guard" in h["command"]]
        self.assertEqual(
            [h["timeout"] for h in got if "pre-bash-guard" in h["command"]],
            [guard["timeout"]] * len(guard_entries),
        )
        self.assertTrue(
            all(h["timeout"] == 99999 for h in got if "timeout" in h and "pre-bash-guard" not in h["command"])
        )

    def test_sync_timeout_ignores_bool_accepts_float(self):
        # Review #454 🟢: `true < 1200` đúng trong Python — bool không phải số giây; float là số giây hợp lệ.
        entry = {"hooks": [{"command": "g", "timeout": 1200}]}
        theirs = [{"hooks": [{"command": "g", "timeout": True}]}]
        self.assertEqual(install._sync_timeout(theirs, entry), [])
        theirs = [{"hooks": [{"command": "g", "timeout": 600.5}]}]
        self.assertEqual(install._sync_timeout(theirs, entry)[0]["timeout_to"], 1200)
        self.assertEqual(install._sync_timeout(theirs, {"hooks": [{"command": "g", "timeout": False}]}), [])

    def test_merge_hooks_keeps_crlf(self):
        # AUD-HAR-311 (review #456): merge_hooks đọc settings.json bằng bytes — `read_text` đổi CRLF → LF trước khi tới
        # `settings_text` nên file CRLF bị ghi lại toàn LF.
        src = self.target / "src.json"
        src.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "k"}]}]}}), "utf-8")
        dst = self.target / "settings.json"
        dst.write_bytes(b'{\r\n  "hooks": {\r\n    "Stop": []\r\n  }\r\n}\r\n')
        self.assertEqual(install.merge_hooks(src, dst), "merged-hooks")
        raw = dst.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
        self.assertTrue(raw.endswith(b"}\r\n"))
        self.assertEqual(json.loads(raw)["hooks"]["Stop"][0]["hooks"][0]["command"], "k")

    def test_merge_keeps_project_json_formatting(self):
        """AUD-HAR-305 (dhcb #1481): settings.json định dạng theo Prettier (object một dòng) — gộp chỉ đổi dòng của giá trị
        đổi, không viết lại cả file theo `indent=2`."""
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        guard = next(h for e in ours["hooks"]["PreToolUse"] for h in e["hooks"] if "pre-bash-guard" in h["command"])
        lines = []
        for event, entries in ours["hooks"].items():
            items = []
            for e in entries:
                hs = ", ".join(
                    "{ "
                    + ", ".join(
                        f"{json.dumps(k)}: {json.dumps(600 if h is guard and k == 'timeout' else v)}"
                        for k, v in h.items()
                    )
                    + " }"
                    for h in e["hooks"]
                )
                head = f'"matcher": {json.dumps(e["matcher"])}, ' if "matcher" in e else ""
                items.append(f'      {{ {head}"hooks": [{hs}] }}')
            lines.append(f"    {json.dumps(event)}: [\n" + ",\n".join(items) + "\n    ]")
        perms = json.dumps(ours.get("permissions", {}), indent=2).replace("\n", "\n  ")
        attribution = json.dumps(ours["attribution"])  # dự án đã có khoá này nên gộp không thêm dòng nào
        text = f'{{\n  "permissions": {perms},\n  "attribution": {attribution},\n  "hooks": {{\n' + ",\n".join(lines)
        text += "\n  }\n}\n"
        self.assertEqual(json.loads(text)["hooks"]["PreToolUse"][0]["hooks"][0].get("timeout", 600), 600)
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text(text, encoding="utf-8")
        self.assertEqual(self.install(), 0)
        after = self.settings.read_text(encoding="utf-8")
        changed = [(a, b) for a, b in zip(text.splitlines(), after.splitlines()) if a != b]
        self.assertEqual(len(text.splitlines()), len(after.splitlines()))
        self.assertEqual(len(changed), 1, changed)
        self.assertIn(f'"timeout": {guard["timeout"]}', changed[0][1])
        self.assertTrue(changed[0][1].lstrip().startswith("{ "))

    def test_attribution_added_only_when_project_has_none(self):
        """ADR-0132: `attribution` của khung (không ghi công AI) chỉ thêm khi dự án chưa đặt `attribution` hay
        `includeCoAuthoredBy`; khoá của dự án giữ nguyên."""
        ours = {"attribution": {"commit": "", "pr": "", "sessionUrl": False}}
        theirs: dict = {}
        self.assertEqual(install._merge_attribution(ours, theirs), ["attribution"])
        self.assertEqual(theirs["attribution"], ours["attribution"])
        for own_key in ({"attribution": {"commit": "x"}}, {"includeCoAuthoredBy": True}):
            mine = dict(own_key)
            self.assertEqual(install._merge_attribution(ours, mine), [], own_key)
            self.assertEqual(mine, own_key)
        self.assertEqual(install._merge_attribution({}, {}), [])  # khung không có khoá → không thêm
        rep = install.settings_changes(ours, {}, {})
        self.assertEqual(rep["attribution_added"], ["attribution"])
        self.assertGreaterEqual(rep["changes"], 1)

    def test_settings_text_crlf_and_fallback(self):
        # AUD-HAR-309: nút dựng lại theo kiểu xuống dòng của file; json_preserving lỗi/ra sai → json.dumps như trước.
        src = '{\r\n  "a": 1\r\n}\r\n'
        self.assertEqual(
            install.settings_text(src, {"a": 1, "b": [2]}), '{\r\n  "a": 1,\r\n  "b": [\r\n    2\r\n  ]\r\n}\r\n'
        )
        self.assertEqual(install.settings_text('{"a": 1}\n', {"a": 2}), '{"a": 2}\n')
        canon = json.dumps({"a": 2}, indent=2) + "\n"
        for err in (IndexError("x"), ValueError("x")):
            with self.subTest(err=err), mock.patch.object(install, "json_preserving", side_effect=err):
                self.assertEqual(install.settings_text('{"a": 1}', {"a": 2}), canon)
        with mock.patch.object(install, "json_preserving", return_value='{"a": 1}'):
            self.assertEqual(install.settings_text('{"a": 1}', {"a": 2}), canon)

    def test_json_preserving_shapes(self):
        src = '{\n    "a": [1,2],\n    "b": {"x": 1},\n    "c": {\n        "y": true\n    },\n    "e": []\n}'
        self.assertEqual(install.json_preserving(src, json.loads(src)), src)
        got = install.json_preserving(src, {"a": [1, 2, 3], "b": {"x": 1.0}, "c": {"y": 1}, "e": [], "n": {"z": [4]}})
        self.assertEqual(
            got,
            '{\n    "a": [1, 2, 3],\n    "b": {"x": 1.0},\n    "c": {\n        "y": 1\n    },\n    "e": [],\n'
            '    "n": {\n        "z": [\n            4\n        ]\n    }\n}',
        )
        self.assertEqual(install.json_preserving('{"a": 1}', {"a": "é"}), '{"a": "é"}')
        self.assertEqual(install.json_preserving("[]", ["s"]), '[\n  "s"\n]')
        self.assertEqual(
            install.json_preserving(' { "k\\"q" : {"v": 1} } ', {'k"q': {"v": None}}), '{ "k\\"q": {"v": null} }'
        )

    def test_install_plan_unproven_ask_is_kept_and_reported(self):
        # Trùng chuỗi `ask` của khung cũ nhưng không có trong manifest → rule của dự án: giữ + báo (REC-09).
        self.write_settings({"ask": ["Bash(git merge *)", "Bash(make deploy*)"]})
        st = self.plan()["settings"]
        self.assertEqual(st["permissions"]["ask_remove"], [])
        self.assertEqual(st["permissions"]["ask_unproven"], ["Bash(git merge *)"])
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 0)
        self.assertEqual(
            json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["ask"],
            ["Bash(git merge *)", "Bash(make deploy*)"],
        )
        self.assertIn("manifest không chứng minh", err.getvalue())

    def test_install_plan_manifest_records_framework_rules(self):
        self.install()
        m = self.manifest()
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
        self.assertEqual(m["schema"], 1)
        self.assertEqual(m["policy"], {"ask_removal": "manifest-only"})
        self.assertEqual(m["rules"]["deny"], ours["deny"])
        self.assertEqual(m["rules"]["allow"], ours["allow"])
        self.assertIn(".claude/hooks/stop-guard.sh", m["files"])
        self.assertEqual(m["files"], json.loads((self.target / ".xtemplates/harness.sha256.json").read_text()))
        before = (self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8")
        self.install()  # idempotent
        self.assertEqual((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"), before)

    def test_review173_manifest_rules_do_not_grow(self):
        """PR #173: rule khung bị gỡ rồi cài lại (khung thêm lại) không làm `rules.deny` phình; trùng sẵn có được khử."""
        self.install()
        first = self.manifest()["rules"]
        for _ in range(2):
            data = json.loads(self.settings.read_text(encoding="utf-8"))
            data["permissions"]["deny"] = data["permissions"]["deny"][1:]
            data["permissions"]["allow"] = []
            self.settings.write_text(json.dumps(data), encoding="utf-8")
            self.install()
        self.assertEqual(self.manifest()["rules"], first)
        out = install.update_provenance(
            {"allow": ["a", "a"], "ask": ["q", "q", "r"], "deny": ["d"]},
            {"permissions": {"allow_add": ["b", "a"], "deny_add": ["d", "e"], "ask_remove": ["r"]}},
        )
        self.assertEqual(out, {"allow": ["a", "b"], "ask": ["q"], "deny": ["d", "e"]})

    def test_install_plan_manifest_keeps_user_preexisting_rule_out(self):
        # Rule deny người dùng đã có sẵn trùng của khung: không do khung thêm → không vào manifest.
        ours = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]
        mine = ours["deny"][0]
        self.write_settings({"deny": [mine]})
        self.install()
        self.assertNotIn(mine, self.manifest()["rules"]["deny"])
        self.assertIn(ours["deny"][1], self.manifest()["rules"]["deny"])

    def test_install_plan_removes_ask_only_when_framework_no_longer_sets_it(self):
        self.install()
        m = self.manifest()
        m["rules"]["ask"] = ["Bash(old *)"]
        (self.target / ".xtemplates" / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        data["permissions"]["ask"] = ["Bash(old *)", "Bash(mine *)"]
        self.settings.write_text(json.dumps(data), encoding="utf-8")
        self.install()
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["ask"], ["Bash(mine *)"])
        self.assertEqual(self.manifest()["rules"]["ask"], [])

    def test_install_removes_framework_deny_moved_to_guard(self):
        """ADR-0040: deny tĩnh khung từng đặt (manifest chứng minh) mà khung bỏ → gỡ; deny riêng của dự án giữ."""
        self.install()
        m = self.manifest()
        m["rules"]["deny"] = [*m["rules"]["deny"], "Bash(git reset --hard *)"]
        (self.target / ".xtemplates" / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
        data = json.loads(self.settings.read_text(encoding="utf-8"))
        data["permissions"]["deny"] += ["Bash(git reset --hard *)", "Bash(git clean -*)"]
        self.settings.write_text(json.dumps(data), encoding="utf-8")
        self.install()
        deny = json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["deny"]
        self.assertNotIn("Bash(git reset --hard *)", deny)
        self.assertIn("Bash(git clean -*)", deny)  # không có trong manifest → rule của dự án
        self.assertNotIn("Bash(git reset --hard *)", self.manifest()["rules"]["deny"])

    def test_install_plan_load_rules_tolerates_bad_manifest(self):
        empty = {"allow": [], "ask": [], "deny": []}
        mf = self.target / ".xtemplates" / "manifest.json"
        self.assertEqual(install.load_rules(self.target), empty)
        mf.parent.mkdir()
        for text in ("{không phải json", "[]", '{"rules": 5}', '{"rules": {"ask": 5}}'):
            mf.write_text(text, encoding="utf-8")
            self.assertEqual(install.load_rules(self.target), empty, text)
        mf.write_text('{"rules": {"ask": ["a", 3, null]}}', encoding="utf-8")
        self.assertEqual(install.load_rules(self.target)["ask"], ["a"])

    def test_install_plan_settings_edge_cases(self):
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text("{hỏng", encoding="utf-8")
        self.assertEqual(self.plan()["settings"], {"action": "invalid-json"})
        self.settings.unlink()
        self.settings.symlink_to(self.target / "khong-co.json")  # symlink treo
        self.assertEqual(self.plan()["settings"], {"action": "skipped-symlink"})
        with redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 0)
        self.assertTrue(self.settings.is_symlink())
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.manifest()["rules"], {"allow": [], "ask": [], "deny": []})

    def test_install_plan_no_harness_and_legacy(self):
        (self.target / ".xstored").mkdir()
        plan = self.plan("--no-harness")
        self.assertEqual(plan["settings"], {"action": "skipped"})
        self.assertTrue(plan["legacy_migration"])
        self.assertTrue(all(not f["path"].startswith(".claude/") for f in plan["files"]))
        self.assertTrue((self.target / ".xstored").is_dir())

    def test_install_plan_invalid_target(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target / "khong-co"), "--plan"]), 2)
        self.assertIn("không phải thư mục", err.getvalue())


class InstallUpgradeTest(unittest.TestCase):
    """T-1732: nâng bản không gộp tay — file gốc có hash trong manifest (`kept-own` khi dự án đã sửa mà mẫu không đổi,
    `.xtemplates-new` một lần khi mẫu đổi), in bước "Dự án đích" của CHANGELOG, khoá mới của `xt.yaml` dạng chú thích."""

    MARKER = '# Khoá mới của khung (bản t) — bật bằng cách bỏ "# "; vắng khoá = hành vi cũ'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        # đích không phải repo git (kể cả khi TMPDIR nằm trong repo) → PROGRESS không nhận SHA HEAD, hash ổn định
        ceiling = mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp.parent)})
        ceiling.start()
        self.addCleanup(ceiling.stop)
        self.target = self.tmp / "dich"
        self.target.mkdir()

    def install_quiet(self, *extra) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err):
            code = install.main([str(self.target), "--label", "t", *extra])
        self.assertEqual(code, 0, err.getvalue())
        return code, err.getvalue()

    def plan(self, *extra: str) -> dict[str, dict]:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([str(self.target), "--plan", *extra]), 0)
        return {f["path"]: f for f in json.loads(out.getvalue())["files"]}

    def files(self) -> dict[str, str]:
        """Map `files` — `harness.sha256.json` và `manifest.json` phải giống nhau."""
        xt_dir = self.target / ".xtemplates"
        legacy = json.loads((xt_dir / "harness.sha256.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((xt_dir / "manifest.json").read_text(encoding="utf-8"))["files"], legacy)
        return legacy

    def set_installed_hash(self, rel: str, content: bytes) -> None:
        """Giả lập: lần cài trước là bản khung `content` (mẫu đã đổi kể từ đó) — ghi hex trần như manifest cũ; dạng
        `sha256:<hex>`: `test_manifest_*`."""
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        m = json.loads(mf.read_text(encoding="utf-8"))
        m[rel] = install.sha256(content)
        mf.write_text(json.dumps(m), encoding="utf-8")

    @staticmethod
    def template(name: str) -> bytes:
        return install.source_bytes(ROOT / "framework" / "templates" / name, install.template_body)

    def test_kept_own_when_template_unchanged(self):
        """Dự án sửa AGENTS.md + một hook, cài lại với mẫu không đổi → `kept-own`: không `.xtemplates-new`, không cảnh
        báo gộp tay, file và hash giữ nguyên."""
        _, err = self.install_quiet()
        self.assertNotIn("Bước làm tay", err)  # cài mới (chưa có VERSION) → không in bước CHANGELOG
        agents = self.target / "AGENTS.md"
        hook = self.target / ".claude" / "hooks" / "stop-guard.sh"
        agents.write_text("# luật riêng của dự án — Đ\n", encoding="utf-8")
        hook.write_text("# hook đã sửa\n", encoding="utf-8")
        before = self.files()
        _, err = self.install_quiet()
        self.assertEqual(agents.read_text(encoding="utf-8"), "# luật riêng của dự án — Đ\n")
        self.assertEqual(hook.read_text(encoding="utf-8"), "# hook đã sửa\n")
        self.assertEqual(sorted(p.name for p in self.target.rglob("*.xtemplates-new")), [])
        self.assertIn("AGENTS.md: kept-own", err)
        self.assertRegex(err, r"✓ \.claude/: .*kept-own 1")
        self.assertNotIn("có file .xtemplates-new", err)
        self.assertEqual(self.files(), before)
        self.assertNotIn("Bước làm tay", err)  # nhãn "t" không đọc được X.Y.Z → bỏ qua

    def test_template_changed_and_edited_writes_new_once(self):
        """Mẫu đổi + dự án đã sửa → `.xtemplates-new` MỘT lần, hash mẫu mới vào manifest; lần cài sau mẫu không đổi →
        im lặng (`kept-own`)."""
        self.install_quiet()
        agents = self.target / "AGENTS.md"
        agents.write_text("# luật riêng\n", encoding="utf-8")
        self.set_installed_hash("AGENTS.md", b"# mau AGENTS cu\n")
        _, err = self.install_quiet()
        new = agents.with_name("AGENTS.md.xtemplates-new")
        self.assertEqual(new.read_bytes(), self.template("AGENTS.md"))
        self.assertEqual(agents.read_text(encoding="utf-8"), "# luật riêng\n")
        self.assertIn("AGENTS.md: giữ file của dự án; mẫu khung ở AGENTS.md.xtemplates-new", err)
        self.assertEqual(self.files()["AGENTS.md"], stored(self.template("AGENTS.md")))
        new.unlink()  # dự án đã gộp phần của khung
        _, err = self.install_quiet()
        self.assertFalse(new.exists())
        self.assertIn("AGENTS.md: kept-own", err)
        self.assertEqual(agents.read_text(encoding="utf-8"), "# luật riêng\n")

    def test_pristine_root_file_updated_in_place(self):
        """File gốc còn đúng hash lần cài trước (chưa sửa) + mẫu đổi → cập nhật tại chỗ, không `.xtemplates-new`."""
        self.install_quiet()
        claude = self.target / "CLAUDE.md"
        claude.write_bytes(b"# mau CLAUDE cu\n")
        self.set_installed_hash("CLAUDE.md", b"# mau CLAUDE cu\n")
        _, err = self.install_quiet()
        self.assertEqual(claude.read_bytes(), self.template("CLAUDE.md"))
        self.assertFalse(claude.with_name("CLAUDE.md.xtemplates-new").exists())
        self.assertIn("CLAUDE.md: updated", err)
        self.assertEqual(self.files()["CLAUDE.md"], stored(self.template("CLAUDE.md")))

    def test_manifest_records_root_file_hashes(self):
        """Hash file gốc = nội dung mẫu đã ghi (sau biến đổi) trong CÙNG map `files` với harness; cài lại không đổi gì
        thì manifest không đổi; file gốc là symlink → bỏ qua, giữ hash cũ."""
        self.install_quiet()
        files = self.files()
        for name in install.ROOT_TEMPLATES:
            self.assertEqual(files[name], stored((self.target / name).read_bytes()), name)
        self.assertIn(".claude/hooks/stop-guard.sh", files)
        manifest = (self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8")
        self.install_quiet()
        self.assertEqual((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"), manifest)
        outside = self.tmp / "ngoai.md"
        (self.target / "CLAUDE.md").unlink()
        (self.target / "CLAUDE.md").symlink_to(outside)
        self.set_installed_hash("CLAUDE.md", b"# mau CLAUDE cu\n")
        _, err = self.install_quiet()
        self.assertIn("CLAUDE.md: skipped-symlink", err)
        self.assertFalse(outside.exists())
        self.assertEqual(self.files()["CLAUDE.md"], stored(b"# mau CLAUDE cu\n"))

    BARE_HEX = re.compile(r'"[0-9a-f]{64}"')  # giá trị hex trần trong JSON — dạng gitleaks `generic-api-key` bắt

    def to_bare_hex(self, extra: dict[str, str] | None = None) -> None:
        """Giả lập manifest ≤ 3.11.0: mọi hash ở cả hai file về hex trần (+ `extra` đè lên)."""
        xt_dir = self.target / ".xtemplates"
        for mf in (xt_dir / "harness.sha256.json", xt_dir / "manifest.json"):
            doc = json.loads(mf.read_text(encoding="utf-8"))
            files = doc.get("files", doc)
            files.update({rel: install.manifest_hash(v) for rel, v in files.items()})
            files.update(extra or {})
            mf.write_text(json.dumps(doc), encoding="utf-8")
            self.assertIsNotNone(self.BARE_HEX.search(mf.read_text(encoding="utf-8")), mf.name)

    def test_manifest_labels_every_hash_sha256(self):
        """T-1743: gitleaks (`generic-api-key`) bắt hex trần sau khoá `…/secret-scan.yml` → mọi hash ghi `sha256:<hex>`
        ở cả hai file manifest — harness, file gốc lẫn `.github/`; giá trị là hash nội dung đã ghi."""
        self.install_quiet("--with-github")
        files = self.files()
        for rel in (".claude/hooks/stop-guard.sh", "AGENTS.md", ".github/workflows/secret-scan.yml"):
            self.assertEqual(files[rel], stored((self.target / rel).read_bytes()), rel)
        self.assertLessEqual({*install.GITHUB_FILES, *install.ROOT_TEMPLATES}, set(files))
        self.assertEqual([v for v in files.values() if not re.fullmatch(r"sha256:[0-9a-f]{64}", v)], [])

    def test_manifest_hash_forms_and_load_manifest(self):
        """`manifest_hash` bỏ tiền tố `sha256:` (hex trần giữ nguyên), `hash_label` không nhân đôi tiền tố;
        `classify_copy` nhận cả hai dạng (kể cả trộn) cho `installed_hash`/`template_hash`; `load_manifest` trả hex, bỏ
        giá trị không phải chuỗi, JSON không phải object → rỗng."""
        h = install.sha256(b"x")
        self.assertEqual([install.manifest_hash(v) for v in (h, "sha256:" + h, "")], [h, h, ""])
        self.assertEqual({install.hash_label(h), install.hash_label("sha256:" + h)}, {"sha256:" + h})
        src, dst = self.tmp / "khung.sh", self.tmp / "dich.sh"
        src.write_bytes(b"ban moi\n")
        dst.write_bytes(b"ban cu\n")
        for form in (install.sha256, stored):
            with self.subTest(form=form.__name__):
                for installed, want in (
                    (b"ban cu\n", "updated"),
                    (b"ban moi\n", "kept-own"),
                    (b"khac\n", "updated-new"),
                ):
                    self.assertEqual(install.classify_copy(src, dst, installed_hash=form(installed))[0], want)
                got = install.classify_copy(src, dst, installed_hash=stored(b"mau\n"), template_hash=form(b"mau\n"))
                self.assertEqual(got[0], "kept-own")
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        mf.parent.mkdir()
        mf.write_text(json.dumps({"a": "sha256:" + h, "b": h, "c": 5, "d": None, "e": [h]}), encoding="utf-8")
        self.assertEqual(install.load_manifest(self.target), {"a": h, "b": h})
        mf.write_text(json.dumps([h]), encoding="utf-8")
        self.assertEqual(install.load_manifest(self.target), {})

    def test_manifest_legacy_bare_hex_still_pristine(self):
        """Manifest cũ (hex trần): file còn đúng hash lần cài trước vẫn là "chưa sửa" → cập nhật tại chỗ (harness, file
        gốc, `.github/`); đã sửa mà mẫu không đổi → `kept-own`; `--plan` khớp; cài xong ghi `sha256:<hex>`, cài lại
        không đổi manifest; hash dạng mới của bản cũ cũng là "chưa sửa"."""
        self.install_quiet("--with-github")
        old = b"# ban khung cu\n"
        expect = {
            ".claude/hooks/stop-guard.sh": (ROOT / ".claude/hooks/stop-guard.sh").read_bytes(),
            "CLAUDE.md": self.template("CLAUDE.md"),
            ".github/workflows/secret-scan.yml": (ROOT / "framework/templates/secret-scan.yml").read_bytes(),
        }
        for rel in expect:
            (self.target / rel).write_bytes(old)
        agents = self.target / "AGENTS.md"
        agents.write_text("# luật riêng\n", encoding="utf-8")
        self.to_bare_hex(dict.fromkeys(expect, install.sha256(old)))
        plan = self.plan("--with-github")
        want = {**dict.fromkeys(expect, "updated"), "AGENTS.md": "kept-own"}
        self.assertEqual({rel: plan[rel]["action"] for rel in want}, want)
        _, err = self.install_quiet("--with-github")
        self.assertEqual({rel: (self.target / rel).read_bytes() for rel in expect}, expect)
        self.assertEqual(sorted(p.name for p in self.target.rglob("*.xtemplates-new")), [])
        self.assertEqual(agents.read_text(encoding="utf-8"), "# luật riêng\n")
        self.assertIn("AGENTS.md: kept-own", err)
        files = self.files()
        self.assertEqual({rel: files[rel] for rel in expect}, {rel: stored(data) for rel, data in expect.items()})
        self.assertEqual(files["AGENTS.md"], stored(self.template("AGENTS.md")))
        self.assertEqual([v for v in files.values() if not v.startswith("sha256:")], [])
        manifest = (self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8")
        self.install_quiet("--with-github")
        self.assertEqual((self.target / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"), manifest)
        hook = self.target / ".claude/hooks/stop-guard.sh"
        hook.write_bytes(old)
        mf = self.target / ".xtemplates" / "harness.sha256.json"
        mf.write_text(json.dumps({**self.files(), ".claude/hooks/stop-guard.sh": stored(old)}), encoding="utf-8")
        self.assertEqual(self.plan()[".claude/hooks/stop-guard.sh"]["action"], "updated")
        self.install_quiet()
        self.assertEqual(hook.read_bytes(), expect[".claude/hooks/stop-guard.sh"])

    def test_manifest_no_bare_hex_after_carry_over(self):
        """Regex trên file: manifest vừa ghi không còn giá trị `"<64 hex>"` trần — kể cả hash chỉ GIỮ LẠI từ manifest cũ
        mà không băm lại: `.github/` khi cài lại không `--with-github`, file `kept-own`, đích symlink."""
        self.install_quiet("--with-github")
        xt_dir = self.target / ".xtemplates"
        manifests = (xt_dir / "harness.sha256.json", xt_dir / "manifest.json")
        self.assertEqual([mf.name for mf in manifests if self.BARE_HEX.search(mf.read_text(encoding="utf-8"))], [])
        self.to_bare_hex()
        (self.target / ".claude/hooks/stop-guard.sh").write_text("# đã sửa\n", encoding="utf-8")  # kept-own
        link = self.target / ".claude/hooks/session-start.sh"
        link.unlink()
        link.symlink_to(self.tmp / "ngoai.sh")  # skipped-symlink: giữ hash cũ
        _, err = self.install_quiet()
        self.assertRegex(err, r"✓ \.claude/: .*kept-own 1 .*skipped-symlink 1")
        self.assertEqual([mf.name for mf in manifests if self.BARE_HEX.search(mf.read_text(encoding="utf-8"))], [])
        files = self.files()
        scan = ".github/workflows/secret-scan.yml"
        self.assertEqual(files[scan], stored((self.target / scan).read_bytes()))
        for rel in (".claude/hooks/stop-guard.sh", ".claude/hooks/session-start.sh"):
            self.assertEqual(files[rel], stored((ROOT / rel).read_bytes()), rel)

    def test_manifest_mixed_forms_after_interrupted_write(self):
        """Nâng từ manifest hex trần bị ngắt giữa hai lần ghi (`harness.sha256.json` đã `sha256:`, `manifest.json` còn hex
        trần) — trạng thái người đọc đồng thời có thể thấy: `--plan` và `doctor --drift` vẫn đúng (không `modified` oan),
        lần cài sau ghi cả hai file dạng `sha256:`."""
        self.install_quiet("--with-github")
        self.to_bare_hex()
        real = install.write_atomic

        def fail_v2(path: Path, text: str) -> None:
            if path.name == "manifest.json":
                raise OSError("ngắt giữa chừng")
            real(path, text)

        with mock.patch.object(install, "write_atomic", side_effect=fail_v2), redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([str(self.target), "--label", "t"]), 1)
        xt_dir = self.target / ".xtemplates"
        legacy = json.loads((xt_dir / "harness.sha256.json").read_text(encoding="utf-8"))
        v2 = json.loads((xt_dir / "manifest.json").read_text(encoding="utf-8"))["files"]
        self.assertEqual({rel: install.manifest_hash(v) for rel, v in legacy.items()}, v2)
        self.assertTrue(all(v.startswith("sha256:") for v in legacy.values()))
        self.assertFalse(any(v.startswith("sha256:") for v in v2.values()))
        self.assertEqual({f["action"] for f in self.plan("--with-github").values()}, {"kept"})
        report = xt.drift_report(self.target, "v0.0.1")
        self.assertEqual((report["ok"], report["drift"]), (True, []))
        self.install_quiet("--with-github")
        self.assertEqual([v for v in self.files().values() if not v.startswith("sha256:")], [])

    def test_progress_hash_is_template_before_head_sha(self):
        """PROGRESS.md (D-114): hash vào manifest là mẫu TRƯỚC khi thay SHA HEAD, nên HEAD đổi không làm mẫu "đổi" — cài
        lại sau commit mới: PROGRESS còn SHA cũ hay dự án đã sửa đều `kept-own`, không `.xtemplates-new`."""
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.target)], check=True)
        git = ["git", "-C", str(self.target), "-c", "user.name=t", "-c", "user.email=t@t"]

        def commit(msg: str) -> str:
            (self.target / "a.txt").write_text(msg, encoding="utf-8")
            subprocess.run([*git, "add", "a.txt"], check=True)
            subprocess.run([*git, "commit", "-qm", msg], check=True)
            return subprocess.run(
                [*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True
            ).stdout.strip()

        first = commit("1")
        self.install_quiet()
        progress = self.target / "PROGRESS.md"
        self.assertIn(f"`{first}`", progress.read_text(encoding="utf-8"))  # AUD-HAR-053 giữ nguyên
        basis = install.sha256(self.template("PROGRESS.md"))
        self.assertEqual(self.files()["PROGRESS.md"], install.hash_label(basis))
        self.assertNotEqual(install.sha256(progress.read_bytes()), basis)
        commit("2")
        _, err = self.install_quiet()
        self.assertIn("PROGRESS.md: kept-own", err)
        self.assertIn(f"`{first}`", progress.read_text(encoding="utf-8"))
        progress.write_text(progress.read_text(encoding="utf-8") + "- ghi chú của dự án\n", encoding="utf-8")
        commit("3")
        self.assertEqual(self.plan()["PROGRESS.md"]["action"], "kept-own")
        _, err = self.install_quiet()
        self.assertIn("PROGRESS.md: kept-own", err)
        self.assertFalse(progress.with_name("PROGRESS.md.xtemplates-new").exists())
        self.assertEqual(self.files()["PROGRESS.md"], install.hash_label(basis))

    def test_upgrade_from_install_without_root_hashes_infers_old_template(self):
        """Dự án cài từ bản chưa có hash file gốc (giả 3.7.1): hash lần cài trước suy từ `.xtemplates/framework/templates/`
        CŨ, trước khi khung mới thay nó (D-114) — AGENTS.md chưa sửa → `updated` tại chỗ; xt.yaml đã sửa + mẫu đổi →
        `updated-new` + nối khoá; PROGRESS đã sửa + mẫu không đổi → `kept-own`; manifest có hash thì thắng hash suy;
        `--plan` khớp; sau đó manifest ghi hash mẫu mới."""
        self.install_quiet()
        xt_dir = self.target / ".xtemplates"
        for mf in (xt_dir / "harness.sha256.json", xt_dir / "manifest.json"):
            doc = json.loads(mf.read_text(encoding="utf-8"))
            for name in ("AGENTS.md", "PROGRESS.md", "xt.yaml"):  # CLAUDE.md giữ hash: kiểm manifest thắng hash suy
                doc.get("files", doc).pop(name)
            mf.write_text(json.dumps(doc), encoding="utf-8")
        (xt_dir / "VERSION").write_text("3.7.1 (9433792)\n", encoding="utf-8")
        old = xt_dir / "framework" / "templates"
        (old / "AGENTS.md").write_text("---\ntitle: Mẫu AGENTS cũ\n---\n\n# AGENTS cũ\n", encoding="utf-8")
        agents = self.target / "AGENTS.md"
        agents.write_text("# AGENTS cũ\n", encoding="utf-8")  # đúng bản mẫu cũ đã cài (bỏ frontmatter) — chưa sửa
        (old / "xt.yaml").write_text('lint: ""\ntest: ""\n', encoding="utf-8")
        y = self.target / "xt.yaml"
        y.write_text("lint: ruff check .\ntest: pytest -q\n", encoding="utf-8")
        progress = self.target / "PROGRESS.md"  # mẫu PROGRESS cũ = mẫu hiện tại
        progress.write_text(progress.read_text(encoding="utf-8") + "- việc của dự án\n", encoding="utf-8")
        claude = self.target / "CLAUDE.md"
        claude.write_text("# luật riêng\n", encoding="utf-8")
        (old / "CLAUDE.md").write_text("# CLAUDE cũ khác\n", encoding="utf-8")  # suy từ đây sẽ ra `updated-new`
        expected = {
            "AGENTS.md": "updated",
            "CLAUDE.md": "kept-own",
            "PROGRESS.md": "kept-own",
            "xt.yaml": "updated-new",
        }
        plan = self.plan()
        self.assertEqual({name: plan[name]["action"] for name in install.ROOT_TEMPLATES}, expected)
        _, err = self.install_quiet()
        self.assertEqual(agents.read_bytes(), self.template("AGENTS.md"))
        self.assertIn("AGENTS.md: updated", err)
        self.assertIn("PROGRESS.md: kept-own", err)
        self.assertIn("CLAUDE.md: kept-own", err)
        self.assertEqual(claude.read_text(encoding="utf-8"), "# luật riêng\n")
        self.assertEqual(sorted(p.name for p in self.target.glob("*.xtemplates-new")), ["xt.yaml.xtemplates-new"])
        self.assertTrue(
            y.read_text(encoding="utf-8").startswith(f"lint: ruff check .\ntest: pytest -q\n\n{self.MARKER}")
        )
        files = self.files()
        for name in install.ROOT_TEMPLATES:
            self.assertEqual(files[name], stored(self.template(name)), name)
        self.assertIn("[install] Bước làm tay từ CHANGELOG (3.7.1 (9433792) → t):\n", err)

    def test_infer_root_hashes_skips_missing_symlink_and_unreadable(self):
        old = self.target / ".xtemplates" / "framework" / "templates"
        self.assertEqual(install.infer_root_hashes(self.target), {})  # chưa cài
        old.mkdir(parents=True)
        (old / "AGENTS.md").write_text("---\na: 1\n---\n# a\n", encoding="utf-8")
        (old / "CLAUDE.md").write_bytes(b"\xff\xfe")  # không phải UTF-8
        (self.tmp / "ngoai.yaml").write_text("lint: x\n", encoding="utf-8")
        (old / "xt.yaml").symlink_to(self.tmp / "ngoai.yaml")  # symlink (kể cả trỏ file có thật) → không đọc
        self.assertEqual(install.infer_root_hashes(self.target), {"AGENTS.md": install.sha256(b"# a\n")})

    def test_upgrade_steps_from_real_changelog(self):
        """Nâng từ 3.5.0 (nhãn kèm SHA): CHANGELOG thật của khung → mỗi mục bản > 3.5.0 có bước in `[bản]` MỘT lần, rồi
        mỗi bước là MỘT dòng `- Dự án đích …` (mệnh đề tới hết câu, D-114), trước dòng "Xong."; mục ≤ 3.5.0 không in."""
        (self.target / ".xtemplates").mkdir()
        (self.target / ".xtemplates" / "VERSION").write_text("3.5.0 (abc)\n", encoding="utf-8")
        _, err = self.install_quiet()
        head = "[install] Bước làm tay từ CHANGELOG (3.5.0 (abc) → t):\n"
        self.assertIn(head, err)
        self.assertNotIn("Xong.", err.split(head, 1)[0])
        lines = err.split(head, 1)[1].split("[install] Xong.", 1)[0].splitlines()
        sections = [ln[len("[install]   [") : -1] for ln in lines if ln.startswith("[install]   [")]
        self.assertTrue(all(re.fullmatch(r"\[install\]   (\[[^]]+\]|- Dự án đích.*)", ln) for ln in lines), lines)
        self.assertEqual(len(sections), len(set(sections)))  # mỗi mục in [bản] một lần
        released = [s for s in sections if s != "Unreleased"]
        self.assertEqual(released[-7:], ["3.10.0", "3.9.0", "3.8.0", "3.7.1", "3.7.0", "3.6.0", "3.5.1"])
        self.assertTrue(all(tuple(map(int, s.split("."))) > (3, 5, 0) for s in released))
        # trích dẫn nhiều dòng của 3.8.0 → một dòng: bỏ `>` và `**` (ngoài mã), tới dấu chấm hết câu
        self.assertIn(
            "[install]   - Dự án đích khi nâng từ 3.7.x: chạy lại `install.py` (guard, `_lib.sh`, `pre-mcp-guard.sh`, "
            "matcher hook MCP trong `settings.json`, `xt.py`, mẫu, `.claude/agents/*.md` đổi).",
            lines,
        )
        self.assertFalse([ln for ln in lines if "khi nâng từ 3.4.1" in ln])  # bước của 3.5.0 (≤ bản đã cài)
        self.assertTrue(any("Dự án đích cần chọn CPython 3.15" in ln for ln in lines), lines)
        per_section: dict[str, list[str]] = {}
        for ln in lines:
            if ln.startswith("[install]   ["):
                current = per_section.setdefault(ln, [])
            else:
                current.append(ln)
        self.assertTrue(all(len(v) == len(set(v)) for v in per_section.values()))  # trùng hệt trong mục in một lần

    def test_upgrade_steps_clauses_versions_and_unicode(self):
        """Mệnh đề = từ "Dự án đích" tới hết câu (dấu chấm + khoảng trắng/hết khối; `1.` của danh sách không phải hết câu),
        khối nhiều dòng gộp một dòng (bỏ thụt lề, `>`, `**` ngoài mã); nhắc tên trong ngoặc bỏ qua; trùng hệt trong mục
        in một lần; mục ≤ đã cài, tiêu đề `## ` khác, dòng ngoài mục bỏ; NFD vẫn khớp (ra NFC); giữ thứ tự CHANGELOG."""
        text = "\n".join(
            [
                "# Changelog",
                "Dự án đích: dòng ngoài mục — không lấy.",
                "## [Unreleased]",
                "### Added",
                "- u1 **Dự án đích:** chạy lại `install.py`",
                "  (guard đổi). Câu sau không lấy.",
                "- u2 không có bước",
                "  nối tiếp u2",
                "- u3 **Dự án đích:** chạy lại `install.py` (guard đổi).",
                '- u5 in các bước "Dự án đích" của CHANGELOG. Dự án đích: chạy lại.',
                "- u6 Dự án đích: chép `.github/**/*.yml` vào **dự án**.",
                unicodedata.normalize("NFD", "u7 Dự án đích dạng tổ hợp"),
                "",
                "## [3.6.0] - 2026-01-02",
                "> **Dự án đích khi nâng từ 3.5.x:** chạy lại `install.py`",
                "> (guard). Guard chặn thêm.",
                "",
                "> **Dự án đích khi nâng từ 3.0.x:**",
                "> 1. Chạy lại `install.py`.",
                "> 2. Ghép lại.",
                "",
                "Đoạn p1 có Dự án đích: làm X",
                "p1 tiếp. Hết.",
                "",
                "    khối thụt lề, Dự án đích: Y",
                "    dòng hai",
                "## Ghi chú",
                "- n1 Dự án đích dưới tiêu đề lạ — không lấy.",
                "## [v3.5.1] - 2026-01-01",
                "Dự án đích: bản có tiền tố v.",
                "## [3.5.0] - 2026-01-01",
                "- c1 Dự án đích: bằng bản đã cài — không lấy.",
                "## [2.0.0]",
                "- d1 Dự án đích: cũ hơn — không lấy.",
            ]
        )
        unreleased = (
            "Unreleased",
            [
                "Dự án đích: chạy lại `install.py` (guard đổi).",
                "Dự án đích: chạy lại.",
                "Dự án đích: chép `.github/**/*.yml` vào dự án.",
                unicodedata.normalize("NFC", "Dự án đích dạng tổ hợp"),
            ],
        )
        self.assertEqual(
            install.upgrade_steps(text, (3, 5, 0)),
            [
                unreleased,
                (
                    "3.6.0",
                    [
                        "Dự án đích khi nâng từ 3.5.x: chạy lại `install.py` (guard).",
                        "Dự án đích khi nâng từ 3.0.x: 1. Chạy lại `install.py`.",
                        "Dự án đích: làm X p1 tiếp.",
                        "Dự án đích: Y dòng hai",
                    ],
                ),
                ("v3.5.1", ["Dự án đích: bản có tiền tố v."]),
            ],
        )
        self.assertEqual(install.upgrade_steps(text, (9, 0, 0)), [unreleased])
        self.assertEqual(
            install.text_blocks(["- a", "- b", "> q", "  q nối", "", "  c"]),
            [["- a"], ["- b"], ["> q", "  q nối"], ["  c"]],
        )

    def test_upgrade_steps_dedupes_identical_clauses_across_sections(self):
        """D-159 (nợ #191): mệnh đề trùng hệt ở nhiều mục in một lần — giữ lần đầu theo thứ tự CHANGELOG (bản mới nhất);
        mục hết mệnh đề thì bỏ; mệnh đề khác chữ giữ nguyên; trùng trong cùng mục vẫn một lần."""
        text = "\n".join(
            [
                "## [3.9.0]",
                "- a Dự án đích: chạy lại `install.py` (guard).",
                "- b Dự án đích: ghép lại blueprint.",
                "- b2 Dự án đích: ghép lại blueprint.",  # trùng ngay trong cùng mục
                "## [3.8.0]",
                "- c Dự án đích: chạy lại `install.py` (guard).",
                "- d Dự án đích: chạy lại `install.py` (guard đổi thêm).",
                "## [3.7.0]",
                "- e Dự án đích: chạy lại `install.py` (guard).",
                "- f Dự án đích: ghép lại blueprint.",
                "## [3.6.0]",
                "- g Dự án đích: chạy lại `install.py` (guard).",
            ]
        )
        self.assertEqual(
            install.upgrade_steps(text, (3, 5, 0)),
            [
                ("3.9.0", ["Dự án đích: chạy lại `install.py` (guard).", "Dự án đích: ghép lại blueprint."]),
                ("3.8.0", ["Dự án đích: chạy lại `install.py` (guard đổi thêm)."]),
            ],
        )

    def test_upgrade_steps_real_changelog_has_no_repeated_clause(self):
        """CHANGELOG thật của khung: không mệnh đề nào xuất hiện hai lần, dù nâng từ bản rất cũ."""
        text = install.read_changelog(install.SRC)  # cả CHANGELOG-ARCHIVE.md (T-3651)
        self.assertIn("## [3.0.0]", text)
        clauses = [c for _, cs in install.upgrade_steps(text, (0, 0, 0)) for c in cs]
        self.assertEqual(len(clauses), len(set(clauses)))

    def test_upgrade_steps_read_changelog_archive(self):
        """T-3651: bản < 3.20.0 dời sang CHANGELOG-ARCHIVE.md — nâng từ bản cũ vẫn in bước "Dự án đích" của bản trong lưu
        trữ (sau CHANGELOG, đúng thứ tự); lưu trữ không đọc được → một dòng, không lỗi (fail-open)."""
        main = "## [Unreleased]\n## [3.20.0] - 2026-10-24\n- a Dự án đích: chạy lại.\n".encode()
        arch = "# lưu trữ\n> Dự án đích: phần đầu — không lấy.\n\n## [3.19.0] - 2026-10-24\n- b Dự án đích: cài lại hook.\n## [3.5.0] - 2026-10-01\n- c Dự án đích: cũ.\n"
        out = self.report("3.10.0", "3.20.0", main, arch.encode())
        self.assertEqual(
            out.splitlines()[1:],
            [
                "[install]   [3.20.0]",
                "[install]   - Dự án đích: chạy lại.",
                "[install]   [3.19.0]",
                "[install]   - Dự án đích: cài lại hook.",
            ],
        )
        out = self.report("3.10.0", "3.20.0", main, "# lưu trữ\n> Dự án đích: phần đầu — không lấy.\n".encode())
        self.assertEqual(out.splitlines()[1:], ["[install]   [3.20.0]", "[install]   - Dự án đích: chạy lại."])
        out = self.report("3.10.0", "3.20.0", main, b"\xff\xfe")
        self.assertEqual(len(out.splitlines()), 1, out)
        self.assertIn("không đọc được CHANGELOG.md của khung", out)

    def report(
        self, previous: str | None, version: str | None, changelog: bytes | None, archive: bytes | None = None
    ) -> str:
        """`report_upgrade_steps` với khung giả chỉ có VERSION/CHANGELOG/CHANGELOG-ARCHIVE (None = không có file)."""
        src = self.tmp / "khung-gia"
        shutil.rmtree(src, ignore_errors=True)
        src.mkdir()
        if version is not None:
            (src / "VERSION").write_text(version, encoding="utf-8")
        if changelog is not None:
            (src / "CHANGELOG.md").write_bytes(changelog)
        if archive is not None:
            (src / "CHANGELOG-ARCHIVE.md").write_bytes(archive)
        err = io.StringIO()
        with mock.patch.object(install, "SRC", src), redirect_stderr(err):
            install.report_upgrade_steps(previous, "mới")
        return err.getvalue()

    def test_upgrade_steps_skip_none_downgrade_and_unreadable(self):
        """Cài mới/nhãn lạ/VERSION hỏng → im lặng; nâng bản mà không có bước → "không có"; cài lại cùng bản không có
        bước → im lặng (review #191); hạ bản → một dòng; CHANGELOG thiếu hoặc không phải UTF-8 → một dòng, không lỗi
        (fail-open)."""
        log = "## [Unreleased]\n- a không có bước\n## [3.6.0]\n- b Dự án đích: chạy lại\n"
        for previous in (None, "", "nhãn-lạ", "v3"):
            self.assertEqual(self.report(previous, "3.6.0", log.encode()), "", previous)
        (self.target / ".xtemplates").mkdir()
        (self.target / ".xtemplates" / "VERSION").write_bytes(b"\xff\xfe3.5.0")
        self.assertIsNone(install.installed_label(self.target / ".xtemplates"))
        self.assertEqual(self.report("3.6.0 (abc)", "3.6.0", log.encode()), "")  # cài lại cùng bản: im lặng
        self.assertEqual(
            self.report("3.5.0 (abc)", "3.6.0", b"## [Unreleased]\n- a\n## [3.6.0]\n- b\n"),
            "[install] Bước làm tay từ CHANGELOG (3.5.0 (abc) → mới): không có\n",
        )
        out = self.report("3.5.0", None, log.encode())  # khung không có VERSION → không biết hạ bản, vẫn in
        self.assertEqual(out.splitlines()[1:], ["[install]   [3.6.0]", "[install]   - Dự án đích: chạy lại"])
        changelog = (
            "## [Unreleased]\n- a **Dự án đích:** chạy lại `install.py`.\n- b **Dự án đích:** chạy lại `install.py`.\n"
            "## [3.6.0] - 2026-01-02\n> **Dự án đích khi nâng từ 3.5.x:** chạy lại\n> `install.py` (guard). Thêm.\n"
        )
        self.assertEqual(  # dạng ra đầy đủ: tiêu đề, `[bản]` một lần mỗi mục, mỗi bước một dòng
            self.report("3.5.0 (abc)", "3.6.0", changelog.encode()),
            "[install] Bước làm tay từ CHANGELOG (3.5.0 (abc) → mới):\n"
            "[install]   [Unreleased]\n"
            "[install]   - Dự án đích: chạy lại `install.py`.\n"
            "[install]   [3.6.0]\n"
            "[install]   - Dự án đích khi nâng từ 3.5.x: chạy lại `install.py` (guard).\n",
        )
        out = self.report("v9.0.0", "3.6.0\n", log.encode())
        self.assertEqual(
            out,
            "[install] Bước làm tay từ CHANGELOG (v9.0.0 → mới): bỏ qua — bản khung 3.6.0 cũ hơn bản đã cài (hạ bản)\n",
        )
        for changelog in (None, b"## [3.6.0]\n- \xff Du an dich\n"):
            out = self.report("3.5.0", "3.6.0", changelog)
            self.assertEqual(len(out.splitlines()), 1, out)
            self.assertIn("(3.5.0 → mới): không đọc được CHANGELOG.md của khung", out)

    def test_xt_yaml_new_keys_appended_as_comments_idempotent(self):
        """xt.yaml của dự án (`kept-own`): khoá của mẫu mà dự án chưa có (`khoá:` lẫn `# khoá:`) nối cuối file dạng chú
        thích sau MỘT dòng đánh dấu; dòng cũ giữ nguyên byte; khoá có hiệu lực không đổi; `--plan` chỉ báo; cài lần hai
        không nối thêm."""
        self.install_quiet()
        y = self.target / "xt.yaml"
        own = 'lint: ruff check .\ntest: "pytest -q"\n#delivery_phase: harden\n'
        y.write_text(own, encoding="utf-8")
        template = self.template("xt.yaml").decode("utf-8")
        tmpl = {m[1]: ln for ln in template.splitlines() if (m := re.match(r"([a-z0-9_]+):", ln))}
        expected = [k for k in tmpl if k not in ("lint", "test", "delivery_phase")]
        self.assertIn("e2e_affected", expected)  # khoá có chữ số cũng là khoá của mẫu
        entry = self.plan()["xt.yaml"]
        self.assertEqual((entry["action"], entry["keys_add"]), ("kept-own", expected))
        self.assertEqual(y.read_text(encoding="utf-8"), own)  # --plan không ghi
        _, err = self.install_quiet()
        text = y.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(own), text[:120])
        self.assertEqual(text[len(own) :].splitlines(), ["", self.MARKER, *(f"# {tmpl[k]}" for k in expected)])
        self.assertIn(f"xt.yaml: nối {len(expected)} khoá mới của khung dạng chú thích ({', '.join(expected)})", err)
        self.assertEqual(set(xt._yaml_keys(text)), {"lint", "test"})  # vắng khoá = hành vi cũ
        self.assertFalse(y.with_name("xt.yaml.xtemplates-new").exists())
        _, err = self.install_quiet()
        self.assertEqual(y.read_text(encoding="utf-8"), text)
        self.assertNotIn("khoá mới của khung dạng chú thích", err)
        self.assertEqual(self.plan()["xt.yaml"]["keys_add"], [])

    def test_xt_yaml_new_keeps_project_policy(self):
        """AUD-HAR-123: xt.yaml của dự án đã sửa (đặt L1) + mẫu đổi → `.xtemplates-new` giữ dòng chính sách của dự án;
        khoá dự án không khai thành chú thích (không mời nâng quyền theo mặc định của mẫu)."""
        self.install_quiet()
        y = self.target / "xt.yaml"
        y.write_bytes(b"lint: x\r\nmerge_autonomy: L1\r\n")
        self.set_installed_hash("xt.yaml", b'lint: ""\n')
        self.install_quiet()
        new = y.with_name("xt.yaml.xtemplates-new").read_bytes()
        keys = [ln.partition(b":")[0] for ln in new.splitlines()]
        self.assertIn(b"merge_autonomy: L1", new.splitlines())  # dòng của dự án, không phải L3 của mẫu
        for key in (b"merge_hard_exceptions", b"delivery_phase"):
            self.assertNotIn(key, keys, key)  # mẫu đặt, dự án không khai → `# key: …`
            self.assertTrue(any(ln.startswith(b"# " + key + b":") for ln in new.splitlines()), key)
        self.assertEqual(keys.count(b"merge_autonomy"), 1)
        self.assertEqual(
            install.yaml_keep_policy(b"a: 1\nmerge_autonomy: L3\r\ndelivery_phase: build", b"merge_autonomy: L1\n"),
            b"a: 1\nmerge_autonomy: L1\r\n# delivery_phase: build",
        )

    def test_xt_yaml_keys_crlf_updated_new_and_unreadable(self):
        """Mẫu đổi + xt.yaml của dự án (`updated-new`): vừa `.xtemplates-new` vừa nối khoá; giữ CRLF và dòng cuối thiếu
        xuống dòng; lần sau `kept-own` không nối thêm. Không phải UTF-8 → log, không ghi; lỗi ghi → log (fail-open)."""
        self.install_quiet()
        y = self.target / "xt.yaml"
        y.write_bytes(b"lint: x\r\ntest: y")
        self.set_installed_hash("xt.yaml", b'lint: ""\n')
        _, err = self.install_quiet()
        self.assertTrue(y.with_name("xt.yaml.xtemplates-new").exists())
        data = y.read_bytes()
        self.assertTrue(data.startswith(b"lint: x\r\ntest: y\r\n\r\n" + self.MARKER.encode() + b"\r\n# "), data[:80])
        self.assertTrue(data.endswith(b"\r\n"))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        self.assertEqual(self.files()["xt.yaml"], stored(self.template("xt.yaml")))  # hash mẫu MỚI
        _, err = self.install_quiet()
        self.assertEqual(y.read_bytes(), data)
        self.assertIn("xt.yaml: kept-own", err)
        y.write_bytes(b"lint: \xff\n")
        self.assertEqual(self.plan()["xt.yaml"], {"path": "xt.yaml", "action": "kept-own", "keys_add": []})
        _, err = self.install_quiet()
        self.assertEqual(y.read_bytes(), b"lint: \xff\n")
        self.assertIn("⚠ xt.yaml: không đọc được", err)
        y.write_bytes(b"")
        real_open = Path.open

        def no_append(path, mode="r", *a, **k):
            if mode == "ab":
                raise OSError("đĩa đầy")
            return real_open(path, mode, *a, **k)

        err_io = io.StringIO()
        with mock.patch.object(Path, "open", no_append), redirect_stderr(err_io):
            install.append_yaml_keys(y, 'lint: ""\n', "t")
        self.assertEqual(y.read_bytes(), b"")
        self.assertIn("⚠ xt.yaml: không nối được khoá mới của khung (đĩa đầy)", err_io.getvalue())

    def test_yaml_block_layout(self):
        marker = self.MARKER
        self.assertEqual(install.yaml_block("", ["a: 1"], "t"), f"{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("x: 1\n", ["a: 1"], "t"), f"\n{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("x: 1", ["a: 1", "b: 2"], "t"), f"\n\n{marker}\n# a: 1\n# b: 2\n")
        self.assertEqual(install.yaml_block("x: 1\r\n", ["a: 1"], "t"), f"\r\n{marker}\r\n# a: 1\r\n")
        self.assertEqual(install.missing_yaml_keys("a: 1\n# b: 2\nc: 3\nc: 4\n", "# a: x\n  c: y\n"), [("c", "c: 3")])

    def test_yaml_block_gap_matches_prettier(self):
        # AUD-HAR-304: Prettier 3.9.10 đòi hai dòng trống trước khối chú thích cuối file khi dòng nội dung cuối có chú
        # thích cuối dòng (X-Company #98); `#` trong chuỗi trích dẫn hay dòng chú thích thuần thì một dòng.
        marker = self.MARKER
        self.assertEqual(install.yaml_block("perf: x # y\n", ["a: 1"], "t"), f"\n\n{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("b:\n  - 1 # x\n\n", ["a: 1"], "t"), f"\n{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("p: x # y\r\n", ["a: 1"], "t"), f"\r\n\r\n{marker}\r\n# a: 1\r\n")
        self.assertEqual(install.yaml_block('c: "x #y"\n', ["a: 1"], "t"), f"\n{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("c: 'x #y'\n", ["a: 1"], "t"), f"\n{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_block("a: 1\n# old: 2 # y\n", ["a: 1"], "t"), f"\n{marker}\n# a: 1\n")
        # dòng trống sẵn có nhiều hơn mức cần: không xoá (chỉ ghi nối), không thêm
        self.assertEqual(install.yaml_block("a: 1\n\n\n\n", ["a: 1"], "t"), f"{marker}\n# a: 1\n")
        self.assertEqual(install.yaml_gap("\n\n"), 1)

    def test_yaml_gap_block_scalar_is_text(self):
        # AUD-HAR-308 (review #455): `#` ở dòng cuối của block scalar là văn bản — Prettier 3.9.10 đòi MỘT dòng trống.
        for own in (
            "test: |-\n  pytest -q # nhanh\n",
            "test: >\n  a\n    b # x\n",
            "a:\n  test: |\n    pytest # x\n",
            "l:\n  - |-\n    x # y\n",
            "test: |2 # chú thích\n  pytest # x\n",
            "test: >-\n  a # x\n\n  # giữa\n  b # y\n",
            "test: &t |\n  pytest # x\n",  # AUD-HAR-313: anchor/tag trước chỉ báo
            "test: !!str >\n  pytest # x\n",
            "test: &t !!str |\n  pytest # x\n",
        ):
            with self.subTest(own=own):
                self.assertEqual(install.yaml_gap(own), 1)
        for own in (
            "a:\n  b: x # y\n",  # tổ tiên không mở block scalar
            "a: echo x | sort\nb: y # z\n",  # `|` giữa dòng không mở block scalar
            "a: # ghi chú: |\n  b: 2 # c\n",  # AUD-HAR-312: chỉ báo nằm trong chú thích của tổ tiên
            "a: # ngưỡng: >\n  b: 2 # c\n",
            "cmd: x - |\n  continuation # z\n",  # plain scalar: `-` giữa dòng không là sequence
            # thuật toán (không đo được bằng Prettier — Prettier thụt lại cả mapping): chú thích không là tổ tiên
            "# k: |\n  b: x # y\n",
        ):
            with self.subTest(own=own):
                self.assertEqual(install.yaml_gap(own), 2)

    def test_yaml_gap_keep_block_adds_no_blank_line(self):
        # AUD-HAR-313: dòng trống nối sau block scalar `+` (keep) thành nội dung của scalar — đổi giá trị cấu hình.
        for own in ("l:\n  - |+\n    x # y\n", "k: >+\n  a\n"):
            with self.subTest(own=own):
                self.assertEqual(install.yaml_gap(own), 0)
                self.assertEqual(install.yaml_block(own, ["a: 1"], "t"), f"{self.MARKER}\n# a: 1\n")


class CheckLinksTest(unittest.TestCase):
    def test_repo_links_ok(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "check-links.py")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_detects_broken(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (tmp / "a.md").write_text(
            "[x](b.md) [ok](#h) [url](https://x) `[no](c.md)`\n```\n[in-fence](d.md)\n```\n", encoding="utf-8"
        )
        r = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "check-links.py"), str(tmp)], capture_output=True, text=True
        )
        self.assertEqual(r.returncode, 1)
        self.assertIn("b.md", r.stdout)
        self.assertNotIn("d.md", r.stdout)


class InstallStageTest(unittest.TestCase):
    """ADR-0058 lát E (D-249): installer không đoán giai đoạn — chỉ `--stage-init` tạo sổ; sổ có sẵn giữ nguyên và được
    kiểm bằng xt.py vừa cài."""

    def setUp(self):
        self.target = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.ledger = self.target / install.STAGE_LEDGER
        # TMPDIR nằm trong một repo git không biến đích thành "thư mục con của repo"
        self.enterContext(mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.target.parent)}))

    def install(self, *extra: str) -> str:
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(install.main([str(self.target), "--label", "t", "--no-harness", *extra]), 0)
        return err.getvalue()

    def plan(self, *extra: str) -> dict:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(install.main([str(self.target), "--plan", "--no-harness", *extra]), 0)
        return json.loads(out.getvalue())["stage"]

    def test_no_flag_does_not_create_ledger(self):
        self.assertEqual(self.plan(), {"path": install.STAGE_LEDGER, "present": False, "init": False})
        self.assertIn("chưa dùng — dự án mới", self.install())
        self.assertFalse(self.ledger.exists())

    def test_stage_init_creates_then_keeps(self):
        self.assertTrue(self.plan("--stage-init")["init"])
        out = self.install("--stage-init")
        self.assertIn("C-001 · giai đoạn 1 · active", out)
        self.assertIn("vừa tạo — commit + push", out)
        before = self.ledger.read_bytes()
        self.assertEqual(self.plan("--stage-init"), {"path": install.STAGE_LEDGER, "present": True, "init": False})
        out = self.install("--stage-init")  # đã có sổ: không init lại
        self.assertIn("giữ nguyên", out)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_broken_ledger_and_failures_warn(self):
        self.ledger.parent.mkdir(parents=True)
        self.ledger.write_text("{}", encoding="utf-8")
        self.assertIn("⚠ sổ giai đoạn:", self.install())
        self.ledger.unlink()
        fail = subprocess.CompletedProcess([], 2, "", "sổ đã có trong lịch sử git")
        ok = subprocess.CompletedProcess([], 0, json.dumps({"stage": None}), "")
        with mock.patch.object(install, "run_stage", side_effect=[fail, ok]):
            self.assertIn("⚠ --stage-init không tạo được sổ: sổ đã có trong lịch sử git", self.install("--stage-init"))
        with mock.patch.object(install, "run_stage", side_effect=subprocess.TimeoutExpired("xt", 120)):
            self.assertIn("⚠ không kiểm được sổ giai đoạn", self.install())
        empty = subprocess.CompletedProcess([], 0, "", "")  # xt.py tối giản/cũ không có `stage` JSON
        with mock.patch.object(install, "run_stage", return_value=empty):
            self.assertIn("⚠ không kiểm được sổ giai đoạn (JSONDecodeError", self.install())
        same = subprocess.CompletedProcess([], 2, "", "sổ ở ref khác")  # init và status cùng lý do: một dòng ⚠
        with mock.patch.object(install, "run_stage", side_effect=[same, same]):
            self.assertEqual(self.install("--stage-init").count("sổ ở ref khác"), 1)
        killed = subprocess.CompletedProcess(
            [], -9, "", ""
        )  # init không chạy, status chết không stderr: vẫn một dòng ⚠
        with mock.patch.object(install, "run_stage", return_value=killed):
            self.assertIn("⚠ sổ giai đoạn: `xt.py stage status` thoát -9 không kèm lý do", self.install())
        with mock.patch.object(install, "run_stage", return_value=killed):  # init cũng chết không stderr (review #340)
            self.assertIn("`xt.py stage init` thoát -9 không kèm lý do", self.install("--stage-init"))

    def test_git_subdir_ledger_in_project(self):
        """Review #339/#340: đích là thư mục con của repo git (monorepo) — sổ ở chính thư mục dự án; `xt.py stage` và
        `release-check` chạy từ đó cùng đọc nó (trước `loop_root` trả gốc repo nên khoá MVP không tới `release-check`)."""
        subprocess.run(["git", "init", "-q", str(self.target)], check=True)
        root, self.target = self.target, self.target / "apps" / "web"
        self.target.mkdir(parents=True)
        self.ledger = self.target / install.STAGE_LEDGER
        self.assertTrue(self.plan("--stage-init")["init"])
        self.assertIn("C-001 · giai đoạn 1 · active", self.install("--stage-init"))
        self.assertTrue(self.ledger.exists())
        self.assertFalse((root / install.STAGE_LEDGER).exists())
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        xt_cmd = [sys.executable, str(self.target / ".xtemplates" / "scripts" / "xt.py")]
        r = subprocess.run(
            [*xt_cmd, "release-check", "--json"], cwd=self.target, env=env, capture_output=True, text=True
        )
        rows = {row["id"]: row for row in json.loads(r.stdout)["rows"]}
        self.assertEqual(rows["stage"]["result"], "FAIL")
        other = Path(self.enterContext(tempfile.TemporaryDirectory()))
        subprocess.run(["git", "init", "-q", str(other)], check=True)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git")}):  # môi trường hook: gốc vẫn là của đích
            self.assertEqual(install.git_subdir_of(self.target), root)

    def test_stage_ignores_session_project_dir(self):
        """Review #339: installer chạy dưới hook (CLAUDE_PROJECT_DIR = repo khác) vẫn tạo sổ ở dự án đích."""
        decoy = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(decoy)}):
            self.install("--stage-init")
        self.assertTrue(self.ledger.exists())
        self.assertEqual(list(decoy.iterdir()), [])
        hook = {"CLAUDE_PROJECT_DIR": str(decoy), "GIT_DIR": str(decoy / ".git"), "GIT_WORK_TREE": str(decoy)}
        with mock.patch.dict(os.environ, hook), mock.patch.object(install.subprocess, "run") as run:
            install.run_stage(self.target, "status")  # lịch sử sổ phải của dự án đích, không của repo GIT_DIR
        self.assertFalse(set(hook) & set(run.call_args.kwargs["env"]))


class SymlinkEscapeCase(unittest.TestCase):
    """Dự án tạm `proj/` + thư mục ngoài `out/` trong một thư mục tạm RIÊNG mỗi ca (AUD-TEST-102: dọn bằng
    `enterContext` kể cả khi đỏ); git không đi ngược lên thư mục cha, không nhặt cấu hình máy."""

    def fresh(self, link: str = "") -> tuple[Path, Path]:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        target, outside = tmp / "proj", tmp / "out"
        target.mkdir()
        outside.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_PROJECT_DIR")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", HOME=str(tmp), GIT_CEILING_DIRECTORIES=str(tmp))
        if link:  # `<link> → ../out` (đường tương đối như người dựng tay)
            (target / link).parent.mkdir(parents=True, exist_ok=True)
            (target / link).symlink_to(os.path.relpath(outside, (target / link).parent))
        return target, outside

    def git(self, target: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(target), *args], check=True, capture_output=True, env=self.env, timeout=60)

    def main(self, target: Path, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.dict(os.environ, self.env, clear=True):
            rc = install.main([str(target), "--label", "t", *argv])
        return rc, out.getvalue(), err.getvalue()

    def assertNothingOutside(self, outside: Path) -> None:
        self.assertEqual(sorted(p.relative_to(outside).as_posix() for p in outside.rglob("*")), [])


@unittest.skipIf(shutil.which("git") is None, "cần git")
class HooksPathSymlinkTest(SymlinkEscapeCase):
    """AUD-SEC-650: `core.hooksPath` trỏ vào thư mục của dự án là symlink ra ngoài (`.githooks → ../out`, `.husky →
    ../out` với `.husky/_`) → không ghi hook (cũng không `mkdir` `out/_`), `--plan` báo `skipped-symlink` như cài thật."""

    def test_hooks_path_to_regular_file_is_rejected_before_install(self):
        target, _ = self.fresh()
        self.git(target, "init", "-q")
        existing = target / "hooks-placeholder.txt"
        existing.write_text("keep me\n", encoding="utf-8")
        for hooks_path in (existing.name, f"{existing.name}/hooks"):
            self.git(target, "config", "core.hooksPath", hooks_path)
            for args in (("--plan",), ()):
                with self.subTest(args=args, hooks_path=hooks_path):
                    rc, _, err = self.main(target, *args)
                    self.assertEqual(rc, 2, err)
                    self.assertIn("core.hooksPath", err)
                    self.assertFalse((target / ".xtemplates").exists())
        self.assertEqual(existing.read_text(encoding="utf-8"), "keep me\n")
        self.assertEqual(self.main(target, "--no-git-hooks")[0], 0)

    def test_hooks_dir_through_symlink_not_written(self):
        for link, hooks_path in ((".githooks", ".githooks"), (".husky", ".husky/_")):
            with self.subTest(hooks_path=hooks_path):
                target, outside = self.fresh(link)
                self.git(target, "init", "-q")
                self.git(target, "config", "core.hooksPath", hooks_path)
                rc, out, err = self.main(target, "--plan")
                self.assertEqual(rc, 0, err)
                plan = json.loads(out)["git_hooks"]
                self.assertEqual({h["action"] for h in plan["hooks"]}, {"skipped-symlink"})
                rc, _, err = self.main(target)
                self.assertEqual(rc, 0, err)
                self.assertNothingOutside(outside)
                self.assertIn("⚠ git hook: bỏ qua symlink", err)
                self.assertTrue((target / link).is_symlink())
                doc = json.loads((target / install.MANIFEST_V2).read_text(encoding="utf-8"))
                self.assertEqual(doc["git_hooks"], [])

    def test_dotdot_after_symlink_not_written(self):
        """Review T-3747 🔴: `normpath` xoá thành phần symlink đứng trước `..` — `.githooks → ../out` với
        `core.hooksPath=.githooks/../x` ghi ba hook ra `x` ngoài dự án; `sub → out/deep` với `sub/../hk` ghi `out/hk`."""
        for link, hooks_path, landing in ((".githooks", ".githooks/../x", "x"), ("sub", "sub/../hk", "hk")):
            with self.subTest(hooks_path=hooks_path):
                target, outside = self.fresh()
                if link == "sub":
                    (outside / "deep").mkdir()
                    (target / link).symlink_to(os.path.relpath(outside / "deep", target))
                    landing_dir = outside / landing
                else:
                    (target / link).symlink_to(os.path.relpath(outside, target))
                    landing_dir = target.parent / landing
                self.git(target, "init", "-q")
                self.git(target, "config", "core.hooksPath", hooks_path)
                rc, out, err = self.main(target, "--plan")
                self.assertEqual(rc, 0, err)
                self.assertEqual({h["action"] for h in json.loads(out)["git_hooks"]["hooks"]}, {"skipped-symlink"})
                rc, _, err = self.main(target)
                self.assertEqual(rc, 0, err)
                self.assertFalse(landing_dir.exists(), sorted(p.name for p in landing_dir.parent.iterdir()))
                self.assertIn("⚠ git hook: bỏ qua symlink", err)

    def test_hooks_path_outside_project_still_installs(self):
        """Thư mục hook NGOÀI dự án (`core.hooksPath` tuyệt đối, kể cả qua symlink ngoài dự án — như git common dir của
        worktree) là cấu hình git của người dùng: giữ hành vi cũ, vẫn cài."""
        target, outside = self.fresh()
        link = outside.parent / "global-hooks"
        link.symlink_to(outside)
        self.git(target, "init", "-q")
        self.git(target, "config", "core.hooksPath", str(link))
        rc, out, err = self.main(target, "--plan")
        self.assertEqual(rc, 0, err)
        self.assertEqual({h["action"] for h in json.loads(out)["git_hooks"]["hooks"]}, {"copied"})
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(p.name for p in outside.iterdir()), sorted(install.GIT_HOOKS))
        self.assertNotIn("bỏ qua symlink", err)


@unittest.skipIf(shutil.which("git") is None, "cần git")
class HooksRealDirTest(SymlinkEscapeCase):
    """T-3910: thư mục hook xét theo nơi ghi THẬT (`resolve()`) so với dự án và git dir của repo. AUD-SEC-670: đường
    tuyệt đối qua tổ tiên symlink vào dự án rồi ra ngoài (`via → proj`, `.githooks → ../out`) → không ghi. AUD-HAR-404:
    `.git`/`.git/hooks` là symlink tới git dir thật hay thư mục trong dự án → cài như bản nền; ra ngoài cả hai → không ghi."""

    def assert_plan(self, target: Path, action: str) -> None:
        rc, out, err = self.main(target, "--plan")
        self.assertEqual(rc, 0, err)
        self.assertEqual({h["action"] for h in json.loads(out)["git_hooks"]["hooks"]}, {action})

    def test_absolute_hooks_path_via_ancestor_symlink_not_written(self):
        target, outside = self.fresh(".githooks")
        via = target.parent / "via"
        via.symlink_to(target.name)
        self.git(target, "init", "-q")
        self.git(target, "config", "core.hooksPath", str(via / ".githooks"))
        self.assert_plan(target, "skipped-symlink")
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertNothingOutside(outside)
        self.assertIn("⚠ git hook: bỏ qua symlink", err)

    def test_hooks_symlink_unresolvable_not_written(self):
        """`resolve()` lỗi (vòng symlink ở bản Python ném lỗi, quyền) → không biết nơi ghi → không ghi."""
        target, _ = self.fresh()
        hooks = target / ".githooks"
        orig = Path.resolve

        def fake(self: Path, strict: bool = False) -> Path:
            if self == hooks:
                raise RuntimeError("vòng symlink")
            return orig(self, strict)

        with mock.patch.object(Path, "resolve", fake):
            self.assertTrue(install.hooks_symlink(target, hooks))

    def test_absolute_hooks_path_via_ancestor_symlink_inside_project_installs(self):
        target, _ = self.fresh()
        via = target.parent / "via"
        via.symlink_to(target.name)
        self.git(target, "init", "-q")
        self.git(target, "config", "core.hooksPath", str(via / ".githooks"))
        self.assert_plan(target, "copied")
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertEqual(sorted(p.name for p in (target / ".githooks").iterdir()), sorted(install.GIT_HOOKS))

    def test_dot_git_symlink_to_real_git_dir_installs(self):
        target, _ = self.fresh()
        self.git(target, "init", "-q")
        real = target.parent / "realgit"
        (target / ".git").rename(real)
        (target / ".git").symlink_to(os.path.relpath(real, target))
        self.assert_plan(target, "copied")
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertNotIn("bỏ qua symlink", err)
        self.assertTrue(all((real / "hooks" / n).is_file() for n in install.GIT_HOOKS))
        doc = json.loads((target / install.MANIFEST_V2).read_text(encoding="utf-8"))
        self.assertEqual(len(doc["git_hooks"]), len(install.GIT_HOOKS))

    def test_hooks_dir_symlink_inside_project_installs(self):
        target, _ = self.fresh()
        self.git(target, "init", "-q")
        shared = target / "hooks-shared"
        (target / ".git" / "hooks").rename(shared)
        (target / ".git" / "hooks").symlink_to(os.path.relpath(shared, target / ".git"))
        self.assert_plan(target, "copied")
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertTrue(all((shared / n).is_file() for n in install.GIT_HOOKS))

    def test_hooks_dir_symlink_outside_project_and_git_dir_not_written(self):
        target, outside = self.fresh()
        self.git(target, "init", "-q")
        (target / ".git" / "hooks").rename(target.parent / "old-hooks")
        (target / ".git" / "hooks").symlink_to(os.path.relpath(outside, target / ".git"))
        self.assert_plan(target, "skipped-symlink")
        rc, _, err = self.main(target)
        self.assertEqual(rc, 0, err)
        self.assertNothingOutside(outside)


class StageInitSymlinkTest(SymlinkEscapeCase):
    """AUD-SEC-651: `--stage-init` với `docs → ../out` (sổ) hay `.autopilot → ../out` (khoá `state.lock`) — `xt.py stage
    init` từ chối rõ ràng, không ghi gì ra ngoài; installer báo ⚠ và vẫn thoát 0 (fail-open như mọi lỗi `stage init`)."""

    def test_stage_init_refuses_symlinked_parent(self):
        for link, why in (
            ("docs", "docs là symlink"),
            ("docs/autopilot", "docs/autopilot là symlink"),
            (".autopilot", ".autopilot là symlink"),
        ):
            with self.subTest(link=link):
                target, outside = self.fresh(link)
                rc, _, err = self.main(target, "--no-harness", "--stage-init")
                self.assertEqual(rc, 0, err)
                self.assertIn("⚠ --stage-init không tạo được sổ", err)
                self.assertIn(why, err)
                self.assertNothingOutside(outside)
                self.assertTrue((target / link).is_symlink())


@unittest.skipIf(shutil.which("git") is None or shutil.which("bash") is None, "cần git + bash")
class GitHooksTest(unittest.TestCase):
    """Sàn git hook (ADR-0064 lát C, T-3645): `install.py` cài `pre-commit`/`commit-msg`/`pre-push` khi dự án chưa có hook
    riêng; hook chạy được với mọi công cụ (không cần hook của Claude Code)."""

    GATES = "format_check: true\nlint: {lint}\ntypecheck: true\ntest: true\nbuild: true\ncommit_gate: fast\n"

    def setUp(self):
        self.target = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "XT_MAIN_BRANCH")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", HOME=str(self.target), CLAUDE_PROJECT_DIR=str(self.target))

    def git(self, *args: str, env: dict | None = None, inp: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.target), "-c", "user.email=t@t", "-c", "user.name=t", *args],
            capture_output=True,
            text=True,
            env=env or self.env,
            input=inp,
            timeout=300,
        )

    def install(self) -> str:
        err = io.StringIO()
        with redirect_stderr(err), mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(install.install(self.target, False, False, "t"), 0)
        return err.getvalue()

    def init_repo(self) -> Path:
        self.assertEqual(self.git("init", "-q", "-b", "work").returncode, 0)
        return self.target / ".git" / "hooks"

    def commit(self, msg: str, env: dict | None = None) -> subprocess.CompletedProcess[str]:
        (self.target / "f.txt").write_text(msg, encoding="utf-8")
        self.git("add", "-A")
        return self.git("commit", "-q", "-m", msg, env=env)

    def test_installs_hooks_and_keeps_project_hooks(self):
        hooks = self.init_repo()
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("#!/bin/sh\necho của dự án\n", encoding="utf-8")
        out = self.install()
        self.assertIn("git hook pre-push: dự án đã có hook riêng — giữ nguyên", out)
        self.assertEqual((hooks / "pre-push").read_text(encoding="utf-8"), "#!/bin/sh\necho của dự án\n")
        for name in ("pre-commit", "commit-msg"):
            self.assertIn(install.GIT_HOOK_MARK, (hooks / name).read_text(encoding="utf-8"))
            self.assertTrue(os.access(hooks / name, os.X_OK))
        (hooks / "commit-msg").write_text("#!/bin/sh\n# xtemplates-git-hook v0\n", encoding="utf-8")
        self.install()  # hook của khung (bản cũ) thì cập nhật
        self.assertIn("guard.py", (hooks / "commit-msg").read_text(encoding="utf-8"))

    def test_not_a_git_repo_is_skipped(self):
        self.assertIn("git hook: không phải repo git", self.install())
        self.assertFalse((self.target / ".git").exists())
        with mock.patch.object(install.subprocess, "run", side_effect=OSError("không có git")):
            self.assertIsNone(install.git_hooks_dir(self.target))

    def test_pre_commit_runs_gate_and_commit_msg_checks(self):
        self.init_repo()
        self.install()
        xt_yaml = self.target / "xt.yaml"
        xt_yaml.write_text(self.GATES.format(lint="false"), encoding="utf-8")
        self.assertNotEqual(self.commit("feat: thử").returncode, 0)  # lint đỏ → pre-commit chặn
        xt_yaml.write_text(self.GATES.format(lint="true") + "ai_attribution: forbid\n", encoding="utf-8")
        r = self.commit("feat: " + "x" * 120)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LOOP-HARNESS-029", r.stderr)
        r = self.commit("feat: thử\n\nClaude-Session: https://claude.ai/code/session_x")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LOOP-HARNESS-027", r.stderr)
        self.assertEqual(self.commit("feat: thử\n\n# dòng chú thích dài " + "y" * 120).returncode, 0)
        # Claude Code có hook Bash của khung đã chạy cổng → pre-commit bỏ qua (D-309)
        xt_yaml.write_text(self.GATES.format(lint="false"), encoding="utf-8")
        self.assertEqual(self.commit("fix: hai", env={**self.env, "CLAUDECODE": "1"}).returncode, 0)

    def test_pre_commit_xt_error_falls_back_to_full_gate(self):
        """AUD-HAR-206: `xt.py commit-gate` lỗi hoặc in giá trị lạ → cổng ĐẦY ĐỦ (`gate`), như `commit_gate_mode`
        (vắng/lạ = full); chỉ đúng `fast` mới chạy `gate-fast`."""
        self.init_repo()
        xt = self.target / ".xtemplates" / "scripts"
        xt.mkdir(parents=True)
        ran = self.target / "ran.txt"
        (xt / "dev-task.sh").write_text(f'#!/bin/sh\nprintf %s "$1" > "{ran}"\n', encoding="utf-8")
        (xt / "dev-task.sh").chmod(0o755)
        hook = ROOT / "framework" / "templates" / "git-hooks" / "pre-commit"
        for body, want in (
            ("raise SystemExit(1)", "gate"),
            ("print('fast')", "gate-fast"),
            ("print('full')", "gate"),
            ("print('lạ')", "gate"),
        ):
            with self.subTest(body=body):
                (xt / "xt.py").write_text(body + "\n", encoding="utf-8")
                r = subprocess.run(["bash", str(hook)], cwd=self.target, env=self.env, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(ran.read_text(encoding="utf-8"), want)

    def test_pre_push_in_shared_hooks_only_applies_to_installed_repo(self):
        self.init_repo()
        shared = self.target / "shared-hooks"
        self.assertEqual(self.git("config", "--global", "core.hooksPath", str(shared)).returncode, 0)
        self.install()
        hook = shared / "pre-push"
        other = self.target / "unmanaged"
        subprocess.run(["git", "init", "-q", str(other)], env=self.env, check=True, timeout=10)
        new_main_ref = f"refs/heads/work {'1' * 40} refs/heads/main {'0' * 40}\n"
        for root, expected in ((self.target, 1), (other, 0)):
            with self.subTest(root=root):
                result = subprocess.run(
                    ["bash", str(hook)],
                    input=new_main_ref,
                    capture_output=True,
                    text=True,
                    cwd=root,
                    env=self.env,
                    timeout=10,
                )
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_pre_push_blocks_main_force_and_delete(self):
        self.init_repo()
        self.install()
        hook = self.target / ".git" / "hooks" / "pre-push"
        self.git("commit", "-q", "--allow-empty", "-m", "a")
        a = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("commit", "-q", "--allow-empty", "-m", "b")
        b = self.git("rev-parse", "HEAD").stdout.strip()
        zero = "0" * 40

        def push(line: str, **env: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                ["bash", str(hook), "origin", "x"],
                input=line + "\n",
                capture_output=True,
                text=True,
                cwd=self.target,
                env={**self.env, **env},
            )

        self.assertEqual(push(f"refs/heads/work {b} refs/heads/feat {a}").returncode, 0)  # fast-forward
        self.assertEqual(push(f"refs/heads/work {b} refs/heads/feat {zero}").returncode, 0)  # nhánh mới
        for line, why in (
            (f"refs/heads/work {b} refs/heads/main {a}", "không đẩy thẳng main"),
            (f"refs/heads/work {b} refs/heads/master {zero}", "không đẩy thẳng master"),
            (f"refs/heads/work {a} refs/heads/feat {b}", "đẩy đè feat"),
            (f"(delete) {zero} refs/heads/feat {a}", "không xoá nhánh"),
            (f"refs/heads/work {b} refs/heads/feat {'1' * 40}", "git fetch"),
        ):
            with self.subTest(line=line):
                r = push(line)
                self.assertEqual(r.returncode, 1)
                self.assertIn(why, r.stderr)
        r = push(f"refs/heads/work {b} refs/heads/trunk {a}", XT_MAIN_BRANCH="trunk")
        self.assertIn("không đẩy thẳng trunk", r.stderr)
        self.assertEqual(push(f"refs/heads/work {b} refs/heads/main {a}", XT_MAIN_BRANCH="trunk").returncode, 0)

    def run_install(self, *args: str) -> str:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()), mock.patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(install.main([str(self.target), "--label", "t", *args]), 0)
        return out.getvalue()

    def test_plan_lists_git_hooks_and_adapters_manifest_records_them(self):
        """AUD-HAR-204: `--plan` liệt kê git hook (thư mục thật theo `core.hooksPath`, `in_tree` khi là thư mục được track
        như `.husky/`) và adapter `--harness`, không ghi gì; `--no-git-hooks` không cài; cài thật ghi đường dẫn hook và
        adapter của khung vào manifest.json (`git_hooks`, `adapters`), giữ qua lần cài sau."""

        def plan(*extra: str) -> dict:
            return json.loads(self.run_install("--plan", *extra))

        p = plan()
        self.assertEqual((p["git_hooks"], p["adapters"]), ({"action": "skipped", "reason": "không phải repo git"}, []))
        hooks = self.init_repo()
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("#!/bin/sh\n", encoding="utf-8")
        p = plan("--harness", "codex,gemini")
        self.assertEqual((p["git_hooks"]["dir"], p["git_hooks"]["in_tree"]), (".git/hooks", False))
        acts = {h["name"]: (h["path"], h["action"]) for h in p["git_hooks"]["hooks"]}
        self.assertEqual(acts["pre-commit"], (".git/hooks/pre-commit", "copied"))
        self.assertEqual(acts["pre-push"][1], "kept-own")
        want = [
            {"host": "codex", "path": ".codex/hooks.json", "action": "copied"},
            {"host": "gemini", "path": ".gemini/settings.json", "action": "copied"},
        ]
        self.assertEqual(p["adapters"], want)
        self.assertFalse((hooks / "pre-commit").exists() or (self.target / ".codex").exists())  # plan không ghi
        self.assertEqual(plan("--no-git-hooks")["git_hooks"], {"action": "skipped", "reason": "--no-git-hooks"})
        self.assertEqual(plan("--no-harness")["git_hooks"], {"action": "skipped", "reason": "--no-harness"})
        self.assertEqual(self.git("config", "core.hooksPath", ".husky").returncode, 0)
        p = plan()
        self.assertEqual((p["git_hooks"]["dir"], p["git_hooks"]["in_tree"]), (".husky", True))
        self.git("config", "--unset", "core.hooksPath")
        self.run_install("--no-git-hooks")
        self.assertFalse((hooks / "pre-commit").exists())
        self.run_install("--harness", "codex")
        manifest = self.target / install.MANIFEST_V2
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(doc["git_hooks"], [".git/hooks/commit-msg", ".git/hooks/pre-commit"])
        self.assertEqual(doc["adapters"], [".codex/hooks.json"])
        p = plan("--harness", "codex")
        self.assertEqual({h["name"]: h["action"] for h in p["git_hooks"]["hooks"]}["pre-commit"], "kept")
        self.assertEqual(p["adapters"][0]["action"], "kept")
        (hooks / "pre-commit").write_text("#!/bin/sh\n# xtemplates-git-hook v0\n", encoding="utf-8")
        self.assertEqual({h["name"]: h["action"] for h in plan()["git_hooks"]["hooks"]}["pre-commit"], "updated")
        gem = self.target / ".gemini" / "settings.json"
        gem.parent.mkdir()
        gem.write_text("{hỏng", encoding="utf-8")
        self.assertEqual(plan("--harness", "gemini")["adapters"][0]["action"], "kept")
        self.run_install("--harness", "gemini")  # không đọc được: giữ file dự án, không ghi vào manifest
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["adapters"], [".codex/hooks.json"])
        gem.write_text("{}", encoding="utf-8")
        self.assertEqual(plan("--harness", "gemini")["adapters"][0]["action"], "merged")
        self.run_install("--harness", "gemini")
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(doc["adapters"], [".codex/hooks.json", ".gemini/settings.json"])  # gộp với lần trước
        self.assertIn("files", doc)
        manifest.write_text("[]", encoding="utf-8")  # manifest hỏng: ghi lại từ đầu
        self.run_install("--harness", "codex")
        self.assertEqual(json.loads(manifest.read_text(encoding="utf-8"))["adapters"], [".codex/hooks.json"])

    def test_harness_gemini_installs_skill_mirror_only(self):
        """T-5114 (ADR-0122): `--harness gemini` sinh `.agents/skills` (cả `--plan` lẫn cài thật), không `.codex/agents`."""
        planned = json.loads(self.run_install("--plan", "--harness", "gemini"))["codex_harness"]
        self.assertTrue(planned)
        self.assertTrue(all(e["path"].startswith(".agents/skills/") for e in planned))
        self.assertFalse((self.target / ".agents").exists())
        self.run_install("--harness", "gemini")
        mirrored = sorted(p.parent.name for p in (self.target / ".agents" / "skills").glob("*/SKILL.md"))
        self.assertEqual(mirrored, sorted(e["path"].split("/")[2] for e in planned))
        self.assertFalse((self.target / ".codex").exists())
        self.assertTrue((self.target / ".gemini" / "settings.json").is_file())

    def test_hooks_dir_outside_project_not_machine_path(self):
        """AUD-HAR-204/325: `core.hooksPath` tuyệt đối ngoài dự án và ngoài git common dir → `core.hooksPath/<tên>`
        (không ghi đường máy vào kế hoạch/manifest); log vẫn in đường thật."""
        self.init_repo()
        outside = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertEqual(self.git("config", "core.hooksPath", str(outside)).returncode, 0)
        p = json.loads(self.run_install("--plan"))["git_hooks"]
        self.assertEqual((p["dir"], p["in_tree"]), ("core.hooksPath", False))
        self.assertEqual(p["hooks"][0]["path"], "core.hooksPath/pre-commit")
        (outside / "commit-msg").symlink_to(outside / "khác")  # symlink: không đi theo, giữ như hook của dự án
        p = json.loads(self.run_install("--plan"))["git_hooks"]
        self.assertEqual({h["name"]: h["action"] for h in p["hooks"]}["commit-msg"], "kept-own")
        log = self.install()
        self.assertIn(f"({outside / 'pre-commit'})", log)
        doc = json.loads((self.target / install.MANIFEST_V2).read_text(encoding="utf-8"))
        self.assertEqual(doc["git_hooks"], ["core.hooksPath/pre-commit", "core.hooksPath/pre-push"])

    def test_hooks_path_relative_in_project(self):
        """AUD-HAR-325: `core.hooksPath` tương đối trong dự án (`.husky/_`) → tương đối dự án, `in_tree`."""
        self.init_repo()
        self.assertEqual(self.git("config", "core.hooksPath", ".husky/_").returncode, 0)
        self.install()
        doc = json.loads((self.target / install.MANIFEST_V2).read_text(encoding="utf-8"))
        self.assertEqual(doc["git_hooks"], [".husky/_/commit-msg", ".husky/_/pre-commit", ".husky/_/pre-push"])
        p = json.loads(self.run_install("--plan"))["git_hooks"]
        self.assertEqual((p["dir"], p["in_tree"]), (".husky/_", True))

    def test_worktree_manifest_uses_common_dir_not_machine_path(self):
        """AUD-HAR-325: cài trên `git worktree add` — hook nằm ở thư mục hook của bản sao chính (ngoài cây) → manifest
        ghi `.git/hooks/*`, không ghi đường tuyệt đối."""
        self.init_repo()
        self.git("commit", "-q", "--allow-empty", "-m", "a")
        wt = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "wt"
        self.assertEqual(self.git("worktree", "add", "-q", str(wt), "-b", "wtb").returncode, 0)
        main_target, self.target = self.target, wt
        p = json.loads(self.run_install("--plan"))["git_hooks"]
        self.assertEqual((p["dir"], p["in_tree"]), (".git/hooks", False))
        self.assertEqual(p["hooks"][0]["path"], ".git/hooks/pre-commit")
        self.install()
        doc = json.loads((wt / install.MANIFEST_V2).read_text(encoding="utf-8"))
        self.assertEqual(doc["git_hooks"], [".git/hooks/commit-msg", ".git/hooks/pre-commit", ".git/hooks/pre-push"])
        self.assertTrue((main_target / ".git" / "hooks" / "pre-commit").exists())

    def test_git_common_dir_unavailable(self):
        """AUD-HAR-325: không phải repo git / git không chạy được → `git_common_dir` None."""
        self.assertIsNone(install.git_common_dir(self.target))
        with mock.patch.object(install.subprocess, "run", side_effect=OSError("không có git")):
            self.assertIsNone(install.git_common_dir(self.target))

    def test_write_atomic_and_template_body_match_xt(self):
        """AUD-ARCH-001: write_atomic và template_body ở install.py đồng bộ chữ ký và hành vi với xt.py."""
        import inspect
        import xt

        self.assertEqual(inspect.signature(install.write_atomic), inspect.signature(xt.write_atomic))
        nested = self.target / "sub" / "file.txt"
        install.write_atomic(nested, "dòng 1\r\ndòng 2\n")
        self.assertEqual(nested.read_bytes(), "dòng 1\r\ndòng 2\n".encode("utf-8"))
        # AUD-TEST-142: mkstemp tạo 0600 nên phải đặt 0644 trước, rồi mới thấy keep_mode có giữ quyền hay không.
        nested.chmod(0o644)
        install.write_atomic(nested, "dòng 3\n", keep_mode=True)
        self.assertEqual(nested.read_bytes(), "dòng 3\n".encode("utf-8"))
        self.assertEqual(nested.stat().st_mode & 0o777, 0o644)
        install.write_atomic(nested, "dòng 4\n")
        self.assertEqual(nested.stat().st_mode & 0o777, 0o600)  # mặc định không giữ quyền (như xt.write_atomic)
        for tmpl in sorted((install.SRC / "framework" / "templates").glob("*.md")):
            raw = tmpl.read_text(encoding="utf-8")
            self.assertEqual(install.template_body(raw), xt.template_body(raw), tmpl.name)


if __name__ == "__main__":
    unittest.main()
