"""D-723, T-5266: `xt_automode` — cảnh báo `autoMode`/`defaultMode: auto` ở settings dự án (gọi trực tiếp để coverage đo đúng
module; `tests/test_doctor.py` chạy bản cài trong thư mục tạm)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import xt
import xt_automode


class ProblemsTest(unittest.TestCase):
    def test_names_each_misplaced_key(self):
        self.assertEqual(xt_automode.problems({}), [])
        self.assertEqual(xt_automode.problems({"autoMode": {}}), ["autoMode"])
        self.assertEqual(
            xt_automode.problems({"autoMode": {}, "permissions": {"defaultMode": "auto"}}),
            ["autoMode", "permissions.defaultMode: auto"],
        )

    def test_other_shapes_stay_silent(self):
        for perms in ({"defaultMode": "plan"}, "auto", None, [1]):
            with self.subTest(perms=perms):
                self.assertEqual(xt_automode.problems({"permissions": perms}), [])


class DoctorTest(unittest.TestCase):
    def run_doctor(self, files: dict[str, str]) -> list[xt.Finding]:
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for rel, text in files.items():
            path = base / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return xt_automode.doctor(xt, base)

    def test_no_settings_no_findings(self):
        self.assertEqual(self.run_doctor({}), [])

    def test_broken_json_is_ignored(self):
        self.assertEqual(self.run_doctor({".claude/settings.json": "{không phải json"}), [])

    def test_warns_once_per_file_with_guide(self):
        both = json.dumps({"autoMode": {}, "permissions": {"defaultMode": "auto"}})
        found = self.run_doctor({".claude/settings.json": both, ".claude/settings.local.json": both})
        self.assertEqual([f.level for f in found], ["warn", "warn"])
        self.assertEqual({f.code for f in found}, {"auto-mode"})
        self.assertIn(".claude/settings.json có autoMode, permissions.defaultMode: auto", found[0].msg)
        self.assertIn(".claude/settings.local.json có", found[1].msg)
        self.assertIn(f".xtemplates/framework/{xt_automode.GUIDE}", found[0].msg)

    def test_guide_link_follows_where_the_framework_lives(self):
        """AUD-HAR-735: dự án đích → `.xtemplates/framework/…` (hoặc `XT_FRAMEWORK_LINK`); repo khung → `framework/…`."""
        doc = {".claude/settings.json": json.dumps({"autoMode": {}})}
        with unittest.mock.patch.dict(os.environ, {"XT_FRAMEWORK_LINK": "vendor/xt/framework"}):
            self.assertIn(f" vendor/xt/framework/{xt_automode.GUIDE}", self.run_doctor(doc)[0].msg)
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("XT_FRAMEWORK_LINK", None)
            self.assertIn(f" .xtemplates/framework/{xt_automode.GUIDE}", self.run_doctor(doc)[0].msg)
            repo = {**doc, f"framework/{xt_automode.GUIDE}": "# hướng dẫn"}
            self.assertIn(f" framework/{xt_automode.GUIDE}", self.run_doctor(repo)[0].msg)


if __name__ == "__main__":
    unittest.main()
