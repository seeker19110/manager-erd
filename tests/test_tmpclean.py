"""D-729: `xt.py tmp-clean` dọn thư mục tạm theo tiền tố của chính dự án — chỉ trên thư mục test riêng, không đụng /tmp."""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import shutil
import sys
import tempfile
import time
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt_tmpclean as tc

OLD = time.time() - 3 * 3600


def age(path: Path, when: float = OLD) -> None:
    os.utime(path, (when, when), follow_symlinks=False)


class CleanTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="tmpclean-test-"))
        self.addCleanup(shutil.rmtree, self.base, True)

    def make_dir(self, name: str, old: bool = True) -> Path:
        d = self.base / name
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.bin").write_bytes(b"x" * 2048)
        if old:
            for p in (d / "sub" / "f.bin", d / "sub", d):
                age(p)
        return d

    def make_file(self, name: str, old: bool = True) -> Path:
        f = self.base / name
        f.write_text("abc")
        if old:
            age(f)
        return f

    def test_removes_only_own_prefix_and_old(self) -> None:
        mine, mine_file = self.make_dir("xt-a"), self.make_file("xt-b.log")
        others = [self.make_dir("xw-a"), self.make_dir("x-a"), self.make_dir("other"), self.make_file("xtnot")]
        fresh = self.make_dir("xt-new", old=False)
        report = tc.clean(self.base, "xt-", 60, dry_run=False)
        self.assertEqual(report.removed, ["xt-a", "xt-b.log"])
        self.assertFalse(mine.exists() or mine_file.exists())
        self.assertTrue(all(p.exists() for p in others) and fresh.exists())
        self.assertEqual(report.skipped, [("xt-new", "mới hơn ngưỡng")])
        self.assertGreaterEqual(report.freed, 2048 + 3)
        self.assertEqual(report.errors, [])

    def test_recent_write_deep_inside_old_dir_keeps_it(self) -> None:
        """Tiến trình đang ghi sâu bên trong: gốc cũ nhưng tệp con mới → không xoá (mtime mới nhất của cả cây)."""
        d = self.make_dir("xt-live")
        (d / "sub" / "f.bin").write_bytes(b"new")
        os.utime(d / "sub", (OLD, OLD))
        os.utime(d, (OLD, OLD))
        self.assertEqual(tc.clean(self.base, "xt-", 60, False).skipped, [("xt-live", "mới hơn ngưỡng")])
        self.assertTrue(d.exists())

    def test_zero_age_allows_everything(self) -> None:
        self.make_dir("xt-new", old=False)
        self.assertEqual(tc.clean(self.base, "xt-", 0, False, now=lambda: time.time() + 5).removed, ["xt-new"])

    def test_symlink_is_unlinked_not_followed(self) -> None:
        outside = Path(tempfile.mkdtemp(prefix="tmpclean-target-"))
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / "keep").write_text("k")
        link, fresh = self.base / "xt-link", self.base / "xt-link-new"
        link.symlink_to(outside, target_is_directory=True)
        fresh.symlink_to(outside / "keep")
        age(link)
        report = tc.clean(self.base, "xt-", 60, False)
        self.assertEqual(report.removed, ["xt-link"])
        self.assertEqual(report.skipped, [("xt-link-new", "mới hơn ngưỡng")])
        self.assertFalse(os.path.lexists(link))
        self.assertTrue((outside / "keep").is_file())

    def test_other_owner_is_skipped(self) -> None:
        d = self.make_dir("xt-a")
        with unittest.mock.patch.object(tc.os, "getuid", return_value=os.getuid() + 1):
            report = tc.clean(self.base, "xt-", 60, False)
        self.assertEqual((report.removed, report.skipped), ([], [("xt-a", "khác chủ")]))
        self.assertTrue(d.exists())

    def test_realpath_leaving_base_is_skipped(self) -> None:
        d = self.make_dir("xt-a")
        with unittest.mock.patch.object(tc.os.path, "realpath", side_effect=lambda p: f"/elsewhere/{Path(p).name}"):
            report = tc.clean(self.base, "xt-", 60, False)
        self.assertEqual(report.skipped, [("xt-a", "realpath rời thư mục tạm")])
        self.assertTrue(d.exists())

    def test_dry_run_deletes_nothing(self) -> None:
        d, f = self.make_dir("xt-a"), self.make_file("xt-f")
        report = tc.clean(self.base, "xt-", 60, dry_run=True)
        self.assertEqual(report.removed, ["xt-a", "xt-f"])
        self.assertTrue(d.exists() and f.exists())
        self.assertIn("sẽ xoá 2 mục", tc.render(report, self.base, "xt-", True))

    def test_one_failure_does_not_stop(self) -> None:
        bad, good = self.make_dir("xt-a"), self.make_file("xt-b")
        with unittest.mock.patch.object(tc.shutil, "rmtree", side_effect=PermissionError("busy")):
            report = tc.clean(self.base, "xt-", 60, False)
        self.assertEqual(report.removed, ["xt-b"])
        self.assertEqual(report.errors, [("xt-a", "PermissionError: busy")])
        self.assertTrue(bad.exists())
        self.assertFalse(good.exists())
        self.assertIn("lỗi xt-a: PermissionError: busy", tc.render(report, self.base, "xt-", False))

    def test_vanished_child_during_walk_is_ignored(self) -> None:
        self.make_dir("xt-a")
        real = os.lstat

        def flaky(p: object, *a: object, **k: object) -> os.stat_result:
            if str(p).endswith("f.bin"):
                raise FileNotFoundError(p)
            return real(p)  # type: ignore[arg-type]

        with unittest.mock.patch.object(tc.os, "lstat", side_effect=flaky):
            self.assertEqual(tc.clean(self.base, "xt-", 60, True).removed, ["xt-a"])

    def test_dir_swapped_for_symlink_is_refused_by_rmtree(self) -> None:
        """Đua: mục là thư mục lúc kiểm, bị thay bằng symlink trước khi xoá → rmtree từ chối, đích còn nguyên."""
        outside = Path(tempfile.mkdtemp(prefix="tmpclean-target-"))
        self.addCleanup(shutil.rmtree, outside, True)
        (outside / "keep").write_text("k")
        d = self.make_dir("xt-a")
        st = os.lstat(d)
        shutil.rmtree(d)
        d.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(OSError):
            tc._remove(d, st)
        self.assertTrue((outside / "keep").is_file())

    def test_prefix_error(self) -> None:
        for good in ("xt-", "xw-", "a1-"):
            self.assertEqual(tc.prefix_error(good), "")
        for bad in ("", "x", "-", "xt", "Xt-", "1x-", "xt-a-", "../", "xt-\n", "*-"):
            self.assertIn("không hợp lệ", tc.prefix_error(bad), bad)
        for generic in ("x-", "a-", "tmp-", "test-", "claude-", "python-"):
            self.assertIn("quá chung", tc.prefix_error(generic), generic)

    def test_config_error_for_doctor(self) -> None:
        for ok in ({}, {"tmp_prefix": ""}, {"tmp_prefix": "xw-"}):
            self.assertEqual(tc.config_error(ok), "", ok)
        self.assertIn("quá chung", tc.config_error({"tmp_prefix": "tmp-"}))
        self.assertIn("không hợp lệ", tc.config_error({"tmp_prefix": "xw"}))

    def test_human(self) -> None:
        self.assertEqual(tc._human(10), "10 B")
        self.assertEqual(tc._human(2048), "2.0 KiB")
        self.assertEqual(tc._human(3 * 1024**3), "3.0 GiB")
        self.assertEqual(tc._human(2048 * 1024**3), "2048.0 GiB")


class CommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="tmpclean-cmd-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.proj = self.base / "proj"
        self.proj.mkdir()
        self.tmp = self.base / "tmp"
        self.tmp.mkdir()
        for name in ("xt-a", "xw-a", "ab-a"):
            (self.tmp / name).mkdir()
            age(self.tmp / name)

    def core(self, yaml: str = "") -> types.ModuleType:
        m = types.ModuleType("fake_xt")
        m.project_dir = lambda: self.proj  # type: ignore[attr-defined]
        m._xt_keys = lambda base: {"tmp_prefix": yaml} if yaml else {}  # type: ignore[attr-defined]
        return m

    def run_cli(self, core: types.ModuleType, *argv: str) -> tuple[int, str, str]:
        parser = argparse.ArgumentParser()
        tc.add_parsers(parser.add_subparsers(dest="cmd"), core)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            args = parser.parse_args(["tmp-clean", *argv])
            with unittest.mock.patch.object(tc.tempfile, "gettempdir", return_value=str(self.tmp)):
                rc = args.fn(args)
        return rc, out.getvalue(), err.getvalue()

    def test_default_prefix_cleans_own_only(self) -> None:
        rc, out, _ = self.run_cli(self.core())
        self.assertEqual(rc, 0)
        self.assertIn("đã xoá 1 mục", out)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["ab-a", "xw-a"])

    def test_explicit_own_prefix_and_dry_run(self) -> None:
        rc, out, _ = self.run_cli(self.core(), "--prefix", "xt-", "--dry-run", "--min-age-minutes", "0")
        self.assertEqual((rc, "sẽ xoá 1 mục" in out), (0, True))
        self.assertTrue((self.tmp / "xt-a").exists())

    def test_foreign_or_bad_prefix_refused(self) -> None:
        for argv, needle in ((("--prefix", "xw-"), "không phải của dự án"), (("--prefix", "x"), "không hợp lệ")):
            rc, out, err = self.run_cli(self.core(), *argv)
            self.assertEqual((rc, out), (2, ""))
            self.assertIn(needle, err)
        self.assertEqual(len(list(self.tmp.iterdir())), 3)

    def test_configured_prefix(self) -> None:
        rc, _, _ = self.run_cli(self.core("ab-"))
        self.assertEqual(rc, 0)
        self.assertFalse((self.tmp / "ab-a").exists())
        for bad, needle in (("bad", "không hợp lệ"), ("tmp-", "quá chung")):
            rc, _, err = self.run_cli(self.core(bad))
            self.assertEqual(rc, 2)
            self.assertIn(needle, err)
        rc, _, err = self.run_cli(self.core("ab-"), "--prefix", "xt-")  # có khai thì `xt-` cũng là tiền tố lạ
        self.assertEqual(rc, 2)
        self.assertIn("không phải của dự án", err)
        self.assertTrue((self.tmp / "xt-a").exists())

    def test_negative_age_is_usage_error(self) -> None:
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
            self.run_cli(self.core(), "--min-age-minutes", "-1")
        self.assertEqual(cm.exception.code, 2)

    def test_real_core_explicit_base(self) -> None:
        """Với module xt thật: đọc `tmp_prefix` từ xt.yaml của dự án, `base` chỉ tới thư mục test."""
        import xt

        (self.proj / "xt.yaml").write_text("tmp_prefix: ab-\n", encoding="utf-8")
        ns = argparse.Namespace(prefix=None, min_age_minutes=60, dry_run=False)
        with (
            unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.proj)}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(tc.command(xt, ns, self.tmp), 0)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["xt-a", "xw-a"])

    def test_doctor_warns_bad_tmp_prefix(self) -> None:
        import xt

        head = "lint: x\ntypecheck: x\ntest: x\nbuild: x\n"
        for value, warned in (("tmp-", True), ("'x'", True), ("xw-", False), ('""', False)):
            (self.proj / "xt.yaml").write_text(head + f"tmp_prefix: {value}\n", encoding="utf-8")
            found = [f for f in xt._doctor_xt_yaml(self.proj, self.proj) if "tmp_prefix" in f.msg]
            self.assertEqual([(f.code, f.level) for f in found], [("xt-yaml", "warn")] if warned else [], value)

    def test_template_declares_empty_default(self) -> None:
        """Mẫu xt.yaml của dự án đích khai `tmp_prefix` rỗng → mặc định `xt-`, doctor không cảnh báo."""
        import xt

        keys = xt._yaml_keys((ROOT / "framework" / "templates" / "xt.yaml").read_text(encoding="utf-8"))
        self.assertEqual((keys.get("tmp_prefix"), tc.config_error(keys)), ("", ""))
        self.assertIn("tmp-clean", (ROOT / "framework" / "templates" / "AGENTS.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
