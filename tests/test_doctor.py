"""Test cho `xt.py doctor` — audit khung đã cài trước /autopilot (và cảnh báo của `loop init`).

Dự án đích giả = cài thật bằng install.py vào thư mục tạm, rồi làm hỏng từng phần.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # tests/cpu_budget.py
import cpu_budget
import install
import xt

FILLED_YAML = "lint: ruff check .\ntypecheck: pyright\ntest: pytest -q\nbuild: ''\n"


_REAL_VALIDATE = xt.validate
_VALIDATE_MEMO: dict[tuple, list[str]] = {}


def _memo_validate(root: Path) -> list[str]:
    """`xt.validate` nhớ theo chữ ký cây: mỗi test cài một bản sao khung giống hệt (install giữ mtime) nên validate thật
    chạy một lần thay vì ~30 lần. Trong khung: đường dẫn, kích thước, mtime của file. Ngoài khung (`.xtemplates/`, đích
    liên kết `../../research/`): validate chỉ cần file có hay không → chỉ đường dẫn (install ghi mới VERSION/README mỗi
    lần). Test sửa khung đổi chữ ký → validate thật chạy lại; validate tự nó được test ở test_xt."""
    tree = root.parent
    sig = []
    for p in tree.rglob("*"):
        rel = p.relative_to(tree).as_posix()
        if p.is_file() and p.is_relative_to(root):
            st = p.stat()
            sig.append((rel, st.st_size, st.st_mtime_ns))
        else:
            sig.append((rel,))
    key = (root.name, *sorted(sig))
    if key not in _VALIDATE_MEMO:
        _VALIDATE_MEMO[key] = _REAL_VALIDATE(root)
    return list(_VALIDATE_MEMO[key])


class DoctorCase(unittest.TestCase):
    """Dự án đích vừa cài khung (git init), xt.py chạy như bản `.xtemplates/scripts/xt.py` của dự án đó."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.base = self.tmp / "app"
        self.base.mkdir()
        with redirect_stderr(io.StringIO()):
            self.assertEqual(install.install(self.base, False, False, "test"), 0)
        subprocess.run(["git", "init", "-q", str(self.base)], check=True)
        self.fw = self.base / ".xtemplates" / "framework"
        self.enterContext(
            unittest.mock.patch.dict(
                os.environ,
                {
                    "CLAUDE_PROJECT_DIR": str(self.base),
                    "GIT_CEILING_DIRECTORIES": str(self.tmp),
                    # cấu hình Claude cấp người dùng của máy chạy test không lọt vào kiểm memory
                    "CLAUDE_CONFIG_DIR": str(self.tmp / "claude-cfg"),
                },
            )
        )
        # effort của phiên chạy test không lọt vào nhóm orchestration (ADR-0110, T-5071; AUD-TEST-171)
        os.environ.pop("CLAUDE_CODE_EFFORT_LEVEL", None)
        self.enterContext(unittest.mock.patch.object(xt, "SCRIPT_DIR", self.base / ".xtemplates" / "scripts"))
        # Nhóm `sandbox` tuỳ máy chạy test (container cloud thì im, runner CI thì cảnh báo) — test khác không đếm nó;
        # `test_sandbox_group` tự đặt lại (T-3641).
        self.real_in_container = xt._in_container
        self.enterContext(unittest.mock.patch.object(xt, "_in_container", return_value=True))
        self.enterContext(unittest.mock.patch.object(xt, "validate", _memo_validate))

    def run_doctor(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = xt.main(["--framework", str(self.fw), "doctor", *args])
        return rc, out.getvalue(), err.getvalue()

    def doctor_json(self, *args: str) -> tuple[int, dict]:
        rc, out, _ = self.run_doctor("--json", *args)
        return rc, json.loads(out)

    def findings(self, deep: bool = True) -> list[xt.Finding]:
        return xt.doctor_findings(self.base, self.fw, deep=deep)

    def codes(self, level: str = "error", deep: bool = True) -> list[str]:
        return [f.code for f in self.findings(deep) if f.level == level]

    def write(self, rel: str, text: str) -> Path:
        p = self.base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


class DoctorHealthyTest(DoctorCase):
    def test_fresh_install_is_ready_with_warnings(self):
        rc, doc = self.doctor_json()
        self.assertEqual(rc, 0)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["base"], str(self.base))
        self.assertEqual(doc["version"], "test")
        self.assertEqual(doc["fixed"], [])
        levels = {f["level"] for f in doc["findings"]}
        self.assertEqual(levels, {"warn"})
        msgs = " ".join(f["msg"] for f in doc["findings"])
        self.assertIn("cổng commit đang là no-op", msgs)  # mẫu xt.yaml để trống cả 4 khoá

    def test_text_output_ready(self):
        rc, out, _ = self.run_doctor()
        self.assertEqual(rc, 0)
        self.assertIn(f"Audit khung — {self.base} (khung test)", out)
        self.assertIn("✓ Sẵn sàng cho autopilot: 0 lỗi", out)

    def test_filled_xt_yaml_and_partial_blank(self):
        self.write("xt.yaml", FILLED_YAML)
        msgs = [f.msg for f in self.findings() if f.code == "xt-yaml"]
        self.assertEqual(len(msgs), 1)
        self.assertIn("để trống build", msgs[0])
        self.assertNotIn("no-op", msgs[0])
        self.write("xt.yaml", "lint: ruff check .\ntest: pytest\n")
        msgs = [f.msg for f in self.findings() if f.code == "xt-yaml"]
        self.assertEqual(msgs, ["xt.yaml thiếu khoá typecheck, build — khai đủ, chuỗi rỗng nếu không áp dụng"])

    def test_xt_yaml_indented_key_warns(self):  # AUD-CODE-037: xt.yaml phẳng — khoá thụt lề bị bỏ im lặng
        self.write("xt.yaml", FILLED_YAML + "  test: pytest -x\n\ttypecheck: mypy .\n# lint: x\n")
        warns = [f.msg for f in self.findings() if f.code == "xt-yaml" and f.level == "warn" and "thụt lề" in f.msg]
        self.assertEqual(len(warns), 1, warns)
        self.assertIn("test, typecheck", warns[0])
        self.write("xt.yaml", FILLED_YAML)
        self.assertFalse([f for f in self.findings() if "thụt lề" in f.msg])

    def test_merge_review_rejects_invalid_values_in_doctor(self):
        for value in ("optionl", "", '""', "null", "0", "OPTIONAL", "không"):
            with self.subTest(value=value):
                self.write("xt.yaml", FILLED_YAML + f"merge_review: {value}\n")
                findings = [f for f in self.findings(deep=False) if f.code == "xt-yaml" and f.level == "error"]
                self.assertTrue(
                    any("merge_review" in f.msg and "optional" in f.msg and "required" in f.msg for f in findings),
                    findings,
                )
        for line in ("", "merge_review: optional\n", "merge_review: required\n"):
            with self.subTest(line=line):
                self.write("xt.yaml", FILLED_YAML + line)
                self.assertFalse(
                    [f for f in self.findings(deep=False) if f.level == "error" and "merge_review" in f.msg]
                )

    def test_xt_yaml_duplicate_key_is_error(self):  # AUD-XFEAT-002
        self.write("xt.yaml", FILLED_YAML + "lint: true\n")
        errs = [f.msg for f in self.findings() if f.code == "xt-yaml" and f.level == "error"]
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("khoá trùng: lint", errs[0])

    def test_gate_tools_missing_warns(self):  # AUD-HAR-034
        self.write(
            "xt.yaml",
            "lint: xt-no-such-tool-1 . && for f in a; do bash -n $f || exit 1; done\n"
            "typecheck: python3 -m xt_no_such_mod_2 src\ntest: d=1 && git --version\nbuild: ''\n",
        )
        msgs = [f.msg for f in self.findings() if f.code == "gate-tools"]
        self.assertEqual(len(msgs), 1)
        self.assertIn("xt-no-such-tool-1 (lint)", msgs[0])
        self.assertIn("xt_no_such_mod_2 (typecheck)", msgs[0])
        for word in ("bash", "git", "for", "exit", "d="):
            self.assertNotIn(f" {word} (", msgs[0])
        self.write(  # review #84: công cụ theo đường dẫn, `|`/`do` trong nháy không phải lệnh
            "xt.yaml",
            "lint: node_modules/.bin/eslint src && scripts/dev-task.sh lint\n"
            'typecheck: grep -rE "TODO|FIXME" src && exit 1 || true\n'
            "test: git -C . log -1 && python3 -m json.tool -h 'do something'\nbuild: ''\n",
        )
        self.assertEqual([f.msg for f in self.findings() if f.code == "gate-tools"], [])
        # không bậc hai với token dài có `=` cuối (AUD-TEST-008: so tỉ lệ cỡ n/4n, không ngưỡng giây cứng)
        self.assertEqual(xt._doctor_gate_tools({"lint": "git && " + "b" * 50000 + "="}), [])
        cpu_budget.assert_not_quadratic(
            self, lambda n: xt._doctor_gate_tools({"lint": "git && " + "b" * n + "="}), 12500
        )
        self.write("xt.yaml", "lint: git status && python3 -m json.tool x\ntypecheck: ''\ntest: ''\nbuild: ''\n")
        self.assertEqual([f for f in self.findings() if f.code == "gate-tools"], [])

    def test_repo_khung_itself_is_clean(self):
        with unittest.mock.patch.object(xt, "SCRIPT_DIR", ROOT / "scripts"):
            errors = [f.msg for f in xt.doctor_findings(ROOT, ROOT / "framework", deep=False) if f.level == "error"]
        self.assertEqual(errors, [])


class DoctorAppTest(DoctorCase):
    """Install.py chép module tùy chọn cạnh xt.py; parser và doctor phản ánh đúng năng lực đã cài."""

    def test_installed_cli_advertises_ops_but_loads_them_only_for_dispatch(self):
        scripts = self.base / ".xtemplates" / "scripts"
        cli = [sys.executable, "-I", str(scripts / "xt.py")]
        commands = ["admin-plan", "rollout-drill", "ops-check"]
        help_text = subprocess.check_output([*cli, "--help"], cwd=self.base, text=True)
        for command in commands:
            self.assertIn(command, help_text)
        probe = """
import sys
sys.path.insert(0, sys.argv[1])
import xt
p = xt.build_parser()
assert p.parse_args(["admin-plan", "--json"]).cmd == "admin-plan"
assert p.parse_args(["rollout-drill", "--env", "prod"]).cmd == "rollout-drill"
assert p.parse_args(["ops-check", "--env", "prod", "--field", "x", "--max-p95-ms", "9", "--max-error-pct", "1"]).cmd == "ops-check"
assert xt.main(["stats"]) == 0
assert "xt_release_ops" not in sys.modules and "xt_ops_setup" not in sys.modules
"""
        subprocess.run(
            [sys.executable, "-I", "-B", "-c", probe, str(scripts)], cwd=self.base, capture_output=True, check=True
        )
        self.assertFalse(list(scripts.rglob("__pycache__")))
        result = subprocess.run(
            [
                *cli,
                "ops-check",
                "--env",
                "prod",
                "--field",
                "missing.json",
                "--max-p95-ms",
                "9",
                "--max-error-pct",
                "1",
            ],
            cwd=self.base,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)

    def test_cli_incomplete_install_omits_ops_and_isolated_dispatch_finds_sibling_modules(self):
        scripts = self.base / ".xtemplates" / "scripts"
        with unittest.mock.patch.object(xt, "SCRIPT_DIR", scripts):
            for name in ("xt_ops_setup.py", "xt_release_ops.py", "xt_flow.py"):
                helper = scripts / name
                backup = helper.with_suffix(".bak")
                helper.rename(backup)
                try:
                    with self.subTest(name=name):
                        self.assertNotIn("rollout-drill", xt.build_parser().format_help())
                finally:
                    backup.rename(helper)
        args = xt.build_parser().parse_args(["admin-plan", "--json"])
        with unittest.mock.patch("xt_ops_setup.command", return_value=7) as command:
            with unittest.mock.patch.object(sys, "path", [p for p in sys.path if p != str(xt.SCRIPT_DIR)]):
                self.assertEqual(args.fn(args), 7)
            command.assert_called_once_with(xt, args)

    def test_install_copies_app_and_doctor_warns_when_missing(self):
        scripts = self.base / ".xtemplates" / "scripts"
        self.assertTrue((scripts / "xt_app" / "server.py").is_file())
        self.assertTrue((scripts / "app" / "index.html").is_file())
        self.assertFalse(list(scripts.rglob("__pycache__")))
        self.assertNotIn("app", self.codes("warn", deep=False))
        shutil.rmtree(scripts / "app")
        warn = [f for f in self.findings(deep=False) if f.code == "app"]
        self.assertEqual([f.level for f in warn], ["warn"])
        self.assertIn("thiếu app cạnh xt.py", warn[0].msg)
        self.assertNotIn("app", self.codes("error", deep=False))

    def test_install_copies_xt_checks_and_doctor_warns_when_missing(self):
        scripts = self.base / ".xtemplates" / "scripts"
        self.assertTrue((scripts / "xt_checks" / "__init__.py").is_file())  # rà #776 🟢: cài phải chép gói
        self.assertTrue((scripts / "xt_checks" / "kind_nfc.py").is_file())
        self.assertFalse(list(scripts.rglob("__pycache__")))
        self.assertNotIn("xt-checks", self.codes("warn", deep=False))
        shutil.rmtree(scripts / "xt_checks")
        warn = [f for f in self.findings(deep=False) if f.code == "xt-checks"]
        self.assertEqual([f.level for f in warn], ["warn"])
        self.assertIn("thiếu xt_checks cạnh xt.py", warn[0].msg)


class DoctorAutoModeTest(DoctorCase):
    """D-723, T-5266: `autoMode`/`defaultMode: auto` ở settings dự án vô hiệu → cảnh báo, không bao giờ lỗi."""

    def auto_msgs(self) -> list[str]:
        return [f.msg for f in self.findings(deep=False) if f.code == "auto-mode"]

    def settings(self, rel: str, doc: object) -> None:
        self.write(rel, json.dumps(doc))

    def test_clean_install_has_no_auto_mode_warning(self):
        self.assertEqual(self.auto_msgs(), [])

    def test_auto_mode_block_in_project_settings_warns(self):
        current = json.loads((self.base / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.settings(".claude/settings.json", {**current, "autoMode": {}})
        msgs = self.auto_msgs()
        self.assertEqual(len(msgs), 1)
        self.assertIn(".claude/settings.json có autoMode", msgs[0])
        guide = ".xtemplates/framework/templates/RUNBOOK-AUTO-MODE.md"  # AUD-HAR-735: đường thật ở dự án đích
        self.assertIn(f" {guide}", msgs[0])
        self.assertTrue((self.base / guide).is_file())
        self.assertEqual([f.level for f in self.findings(deep=False) if f.code == "auto-mode"], ["warn"])
        self.assertNotIn("auto-mode", self.codes("error", deep=False))

    def test_default_mode_auto_in_local_settings_warns(self):
        self.settings(".claude/settings.local.json", {"permissions": {"defaultMode": "auto"}})
        msgs = self.auto_msgs()
        self.assertEqual(len(msgs), 1)
        self.assertIn(".claude/settings.local.json có permissions.defaultMode: auto", msgs[0])

    def test_both_keys_in_both_files_give_two_warnings(self):
        both = {"autoMode": {"environment": ["x"]}, "permissions": {"defaultMode": "auto"}}
        self.settings(".claude/settings.local.json", both)
        self.settings(".claude/settings.json", both)
        msgs = self.auto_msgs()
        self.assertEqual(len(msgs), 2)
        self.assertTrue(all("autoMode, permissions.defaultMode: auto" in m for m in msgs))

    def test_other_default_mode_shapes_stay_silent(self):
        for doc in ({"permissions": {"defaultMode": "plan"}}, {"permissions": "auto"}, {"permissions": None}, [1]):
            with self.subTest(doc=doc):
                self.settings(".claude/settings.local.json", doc)
                self.assertEqual(self.auto_msgs(), [])

    def test_broken_json_is_ignored(self):
        self.write(".claude/settings.local.json", "{không phải json")
        self.assertEqual(self.auto_msgs(), [])

    def test_missing_doctor_modules_are_skipped(self):
        """AUD-HAR-736: thiếu `xt_automode.py`/`xt_merge_actor.py` cạnh xt.py → bỏ qua nhóm đó như `_denials()`, không
        văng `ModuleNotFoundError` ở `doctor`/`loop init` (cả bản cài chạy riêng với `python -I`)."""
        self.settings(".claude/settings.json", {"autoMode": {}})
        scripts = self.base / ".xtemplates" / "scripts"
        for name in ("xt_automode", "xt_merge_actor"):
            (scripts / f"{name}.py").unlink()
        self.assertEqual(self.auto_msgs(), [])
        code = "import sys, xt; from pathlib import Path; b = Path(sys.argv[1]); xt.doctor_findings(b, b, deep=False)"
        run = subprocess.run(
            [sys.executable, "-c", code, str(self.base)], capture_output=True, text=True, cwd=scripts, env=os.environ
        )
        self.assertEqual(run.returncode, 0, run.stderr)


class DoctorFixTest(DoctorCase):
    def test_fix_repairs_safe_parts_and_keeps_hook_errors(self):
        (self.base / ".gitignore").unlink()
        (self.base / "CLAUDE.md").unlink()
        (self.base / ".claude" / "hooks" / "_lib.sh").unlink()
        self.write(".claude/hooks/guard.py", "def (:\n")
        self.write(".autopilot/state.json", "[1]\n")
        rc, out, _ = self.run_doctor()
        self.assertEqual(rc, 1)
        self.assertIn("(sửa được: `xt.py doctor --fix`)", out)
        self.assertIn("✗ Chưa sẵn sàng cho autopilot: 5 lỗi", out)
        rc, out, _ = self.run_doctor("--fix")
        self.assertEqual(rc, 1)
        self.assertNotIn("sửa được", out)
        self.assertIn("🔧 đã sửa: tạo CLAUDE.md từ mẫu khung", out)
        self.assertIn("🔧 đã sửa: thêm `.autopilot/` vào .gitignore", out)
        # cảnh báo thứ 4: `merge_actor: steward` mà bản cài không có workflow pr-steward (ADR-0130)
        self.assertIn("✗ Chưa sẵn sàng cho autopilot: 2 lỗi · 4 cảnh báo · 3 đã sửa", out)
        self.assertIn("[merge] merge_actor: steward nhưng không có workflow", out)
        self.assertIn("_lib.sh nhưng file không có", out)
        self.assertIn("guard.py lỗi cú pháp", out)
        self.assertIn(".autopilot/\n", (self.base / ".gitignore").read_text(encoding="utf-8"))
        self.assertIn("@AGENTS.md", (self.base / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertFalse((self.base / ".autopilot" / "state.json").exists())
        self.assertEqual(len(list((self.base / ".autopilot").glob("state.json.hong-*"))), 1)

    def test_claude_md_without_import_gets_line_appended(self):
        self.write("CLAUDE.md", "# CLAUDE.md\n```\n@AGENTS.md\n```")
        self.assertIn("docs", self.codes())
        rc, doc = self.doctor_json("--fix")
        self.assertEqual(rc, 0)
        self.assertEqual(doc["fixed"], ["thêm dòng `@AGENTS.md` vào cuối CLAUDE.md"])
        self.assertTrue((self.base / "CLAUDE.md").read_text(encoding="utf-8").endswith("```\n@AGENTS.md\n"))

    def test_missing_template_is_not_fixable(self):
        (self.base / "AGENTS.md").unlink()
        (self.base / "PROGRESS.md").unlink()
        (self.fw / "templates" / "AGENTS.md").unlink()
        rc, doc = self.doctor_json("--fix")
        self.assertEqual(rc, 1)
        rows = {f["msg"].split(" — ")[0]: f for f in doc["findings"] if f["code"] == "docs"}
        self.assertEqual(rows["thiếu AGENTS.md"]["fixable"], False)
        self.assertEqual(doc["fixed"], ["tạo PROGRESS.md từ mẫu khung"])
        self.assertIn("## Bàn giao phiên", (self.base / "PROGRESS.md").read_text(encoding="utf-8"))

    def test_xt_yaml_from_template_or_legacy(self):
        (self.base / "xt.yaml").unlink()
        self.assertIn("xt-yaml", self.codes())
        self.assertEqual(self.doctor_json("--fix")[1]["fixed"], ["tạo xt.yaml từ mẫu khung"])
        self.assertIn("lint:", (self.base / "xt.yaml").read_text(encoding="utf-8"))
        (self.base / "xt.yaml").rename(self.base / "xs.yaml")
        self.assertEqual(self.doctor_json("--fix")[1]["fixed"], ["đổi tên xs.yaml → xt.yaml (ADR-0007)"])
        self.assertFalse((self.base / "xs.yaml").exists())

    def test_failed_fix_becomes_error(self):
        boom = unittest.mock.Mock(side_effect=PermissionError("chỉ đọc"))
        fixed, failed = xt.doctor_fix([xt.Finding("x", "warn", "m", boom), xt.Finding("y", "warn", "n")])
        self.assertEqual(fixed, [])
        self.assertEqual([(f.code, f.level) for f in failed], [("x", "error")])
        self.assertIn("sửa thất bại (m): chỉ đọc", failed[0].msg)

    def test_template_body_matches_install(self):
        for src in sorted((ROOT / "framework" / "templates").glob("*")):
            if src.name in install.ROOT_TEMPLATES:
                text = src.read_text(encoding="utf-8")
                self.assertEqual(xt.template_body(text), install.template_body(text), src.name)


class DoctorHooksTest(DoctorCase):
    def test_settings_missing_or_broken(self):
        settings = self.base / ".claude" / "settings.json"
        settings.write_text("{bad", encoding="utf-8")
        self.assertIn("settings.json hỏng", " ".join(f.msg for f in self.findings()))
        settings.unlink()
        msgs = [f.msg for f in self.findings() if f.code == "hooks"]
        self.assertEqual(len(msgs), 1)
        self.assertIn("không có .claude/settings.json", msgs[0])

    def test_missing_events_and_odd_structure(self):
        settings = self.base / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        hooks = data["hooks"]
        del hooks["Stop"], hooks["PostToolUse"]
        hooks["Notification"] = "lạ"
        hooks["SubagentStop"] = ["lạ", {"hooks": None}, {"hooks": ["lạ", {"type": "command"}]}]
        settings.write_text(json.dumps(data), encoding="utf-8")
        found = [(f.level, f.msg.split(";")[0]) for f in self.findings() if f.code == "hooks"]
        self.assertEqual(
            found, [("error", "settings.json thiếu hook Stop"), ("warn", "settings.json thiếu hook PostToolUse")]
        )

    def test_sandbox_group(self):
        """LOOP-HARNESS-022 (T-3641, ADR-0064 lát E): không thấy sandbox → cảnh báo `sandbox`; vòng một phiên đang chạy mà
        không có sandbox → lỗi; sandbox khai ở công cụ (Claude `sandbox.enabled`, Codex `sandbox_mode`, Gemini
        `tools.sandbox`) hay đang chạy trong container/sandbox Cursor (`CURSOR_SANDBOX`) → không phát hiện; OpenCode (không
        có sandbox chính chủ) → cảnh báo riêng; Codex `danger-full-access` không tính."""
        none = unittest.mock.patch.object(xt, "_in_container", return_value=False)
        with none:
            self.assertIn("sandbox", self.codes("warn", deep=False))
            self.assertNotIn("sandbox", self.codes("error", deep=False))
            xt.write_state({"active": True, "single_session": True}, self.base)
            self.assertIn("sandbox", self.codes("error", deep=False))
            settings = self.base / ".claude" / "settings.json"
            data = json.loads(settings.read_text(encoding="utf-8"))
            sandbox = {"enabled": True, "failIfUnavailable": True}
            settings.write_text(json.dumps({**data, "sandbox": sandbox}), encoding="utf-8")
            self.assertNotIn("sandbox", self.codes("error", deep=False) + self.codes("warn", deep=False))
            settings.write_text(json.dumps(data), encoding="utf-8")
            for rel, text in (
                (".codex/config.toml", 'sandbox_mode = "workspace-write"\n'),
                (".gemini/settings.json", '{"tools": {"sandbox": "docker"}}'),
            ):
                with self.subTest(rel):
                    p = self.write(rel, text)
                    try:
                        self.assertNotIn("sandbox", self.codes("error", deep=False))
                    finally:
                        p.unlink(missing_ok=True)
            p = self.write(".codex/config.toml", 'sandbox_mode = "danger-full-access"\n')
            try:
                self.assertIn("sandbox", self.codes("error", deep=False))
            finally:
                p.unlink(missing_ok=True)
            self.write("opencode.json", "{}")
            msgs = [f.msg for f in self.findings(deep=False) if f.code == "sandbox"]
            self.assertTrue(any("OpenCode" in m for m in msgs), msgs)
        with unittest.mock.patch.object(xt, "_in_container", return_value=True):
            self.assertNotIn("sandbox", self.codes("error", deep=False))
        env = {
            k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_CONTAINER_ID", "IS_SANDBOX", "CURSOR_SANDBOX")
        }
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            with unittest.mock.patch.object(xt.os.path, "exists", return_value=False):
                self.assertFalse(self.real_in_container())
            with unittest.mock.patch.object(xt.os.path, "exists", side_effect=lambda p: p == "/.dockerenv"):
                self.assertTrue(self.real_in_container())
            with unittest.mock.patch.object(xt.os.path, "exists", side_effect=lambda p: p == "/run/.containerenv"):
                self.assertTrue(self.real_in_container())
            with unittest.mock.patch.object(xt.os.path, "exists", return_value=False):
                with unittest.mock.patch.dict(os.environ, {"IS_SANDBOX": "1"}):
                    self.assertTrue(self.real_in_container())
                with unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_CONTAINER_ID": "c-1"}):
                    self.assertTrue(self.real_in_container())
                with unittest.mock.patch.dict(os.environ, {"IS_SANDBOX": "0"}):
                    self.assertFalse(self.real_in_container())
                for value in ("native", "seatbelt"):  # Cursor đặt cho lệnh chạy trong sandbox của nó
                    with unittest.mock.patch.dict(os.environ, {"CURSOR_SANDBOX": value}):
                        self.assertTrue(self.real_in_container())

    def test_sandbox_sources_read_config_strictly(self):
        """AUD-CODE-042: Codex `sandbox_mode` chỉ tính ở gốc file (trong `[profiles.x]` không kích hoạt thì không), nhận
        nháy đơn TOML; Gemini `tools.sandbox` chuỗi `"false"`/`"0"`/rỗng là tắt. AUD-CODE-041: `.codex/config.toml` không đọc
        được (EACCES) → bỏ qua, doctor không sập."""
        codex = {
            '[profiles.x]\nsandbox_mode = "workspace-write"\n': [],
            "sandbox_mode = 'workspace-write'\n": [".codex/config.toml sandbox_mode=workspace-write"],
            'sandbox_mode = "read-only"\n[profiles.x]\nsandbox_mode = "danger-full-access"\n': [
                ".codex/config.toml sandbox_mode=read-only"
            ],
            "sandbox_mode = \"workspace-write'\n": [],  # nháy lệch: không phải chuỗi TOML
        }
        for text, want in codex.items():
            with self.subTest(text=text):
                p = self.write(".codex/config.toml", text)
                try:
                    self.assertEqual(xt._sandbox_sources(self.base), want)
                finally:
                    p.unlink(missing_ok=True)
        on = [".gemini/settings.json tools.sandbox"]
        gemini: list[tuple[object, list[str]]] = [("false", []), ("0", []), (" ", []), ("FALSE", []), ("docker", on)]
        for value, want in [*gemini, (True, on), (False, []), (1, []), ({"a": 1}, [])]:
            with self.subTest(value=value):
                p = self.write(".gemini/settings.json", json.dumps({"tools": {"sandbox": value}}))
                try:
                    self.assertEqual(xt._sandbox_sources(self.base), want)
                finally:
                    p.unlink(missing_ok=True)
        self.write(".codex/config.toml", 'sandbox_mode = "workspace-write"\n')
        real = Path.read_text

        def denied(path: Path, *a: Any, **k: Any) -> str:
            if path.name == "config.toml":
                raise PermissionError(13, "denied")
            return real(path, *a, **k)

        with unittest.mock.patch.object(Path, "read_text", denied):
            self.assertEqual(xt._sandbox_sources(self.base), [])
            self.assertIsInstance(self.codes("warn", deep=False), list)  # doctor chạy hết, không sập

    def test_sandbox_cursor_file_is_config_not_proof(self):
        """AUD-HAR-202 (phần Cursor, review #PR-orange-harness): `.cursor/sandbox.json` chỉ cấu hình phạm vi của sandbox
        Cursor (mạng, đường dẫn — cursor.com/docs/reference/sandbox, đọc 2026-11-02), không có khoá bật; sandbox bật theo
        Run Mode trong Settings, ngoài repo. File có mặt (kể cả `{}`) mà tiến trình không chạy trong sandbox → vẫn báo,
        kèm gợi ý; lệnh chạy trong sandbox Cursor có `CURSOR_SANDBOX` → `_in_container` thấy, không báo."""
        xt.write_state({"active": True, "single_session": True}, self.base)
        self.write(".cursor/sandbox.json", "{}")
        with unittest.mock.patch.object(xt, "_in_container", return_value=False):
            found = [(f.level, f.msg) for f in self.findings(deep=False) if f.code == "sandbox"]
            self.assertEqual([lv for lv, _ in found], ["error"])
            self.assertIn(".cursor/sandbox.json có trong repo nhưng tiến trình không chạy trong sandbox", found[0][1])
            self.assertNotIn("devcontainer.json có", found[0][1])
            self.write(".devcontainer/devcontainer.json", "{}")
            msg = [f.msg for f in self.findings(deep=False) if f.code == "sandbox"][0]
            self.assertIn("devcontainer.json có", msg)
            self.assertIn(".cursor/sandbox.json có", msg)
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_CONTAINER_ID", "IS_SANDBOX")}
        with (
            unittest.mock.patch.dict(os.environ, env, clear=True),
            unittest.mock.patch.object(xt, "CONTAINER_MARKS", ()),
            unittest.mock.patch.object(xt, "_in_container", self.real_in_container),
        ):
            self.assertIn("sandbox", self.codes("error", deep=False))  # máy chủ trần: không dấu nào
            with unittest.mock.patch.dict(os.environ, {"CURSOR_SANDBOX": "native"}):
                self.assertNotIn("sandbox", self.codes("error", deep=False) + self.codes("warn", deep=False))

    def test_sandbox_devcontainer_and_settings_precedence(self):
        """AUD-HAR-202: `.devcontainer/devcontainer.json` có trong repo không chứng minh tiến trình chạy trong container
        (container thật do `_in_container` thấy) → vẫn báo, kèm gợi ý mở trong devcontainer. AUD-HAR-203: `sandbox` của
        `.claude/settings.local.json` đè `settings.json` (local > project) trước khi xét; `enabled` mà không
        `failIfUnavailable: true` → cảnh báo riêng (thiếu bubblewrap/socat thì chạy trần)."""
        settings = self.base / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        local = self.base / ".claude" / "settings.local.json"

        def sandbox(project: object, here: object = None) -> list[tuple[str, str]]:
            settings.write_text(json.dumps({**data, "sandbox": project}), encoding="utf-8")
            if here is None:
                local.unlink(missing_ok=True)
            else:
                local.write_text(json.dumps({"sandbox": here}), encoding="utf-8")
            return [(f.level, f.msg) for f in self.findings(deep=False) if f.code == "sandbox"]

        safe = {"enabled": True, "failIfUnavailable": True}
        with unittest.mock.patch.object(xt, "_in_container", return_value=False):
            xt.write_state({"active": True, "single_session": True}, self.base)
            dev = self.write(".devcontainer/devcontainer.json", "{}")
            found = sandbox(None)
            self.assertEqual([lv for lv, _ in found], ["error"])
            self.assertIn("devcontainer.json có trong repo nhưng tiến trình không chạy trong container", found[0][1])
            dev.unlink()
            self.assertNotIn("devcontainer.json có", sandbox(None)[0][1])
            self.assertEqual([lv for lv, _ in sandbox(safe, {"enabled": False})], ["error"])  # local tắt đè project
            self.assertEqual(sandbox({"enabled": False}, safe), [])  # local bật đè project tắt
            self.assertEqual(sandbox(safe, "không phải object"), [])  # local hỏng: bỏ, giữ project
            self.assertEqual(sandbox(safe, {"network": {}}), [])  # local không nói `enabled`: project giữ
            found = sandbox({"enabled": True})
            self.assertEqual([lv for lv, _ in found], ["warn"])
            self.assertIn("failIfUnavailable", found[0][1])
            self.assertEqual(sandbox({"enabled": True}, {"failIfUnavailable": True}), [])
        with unittest.mock.patch.object(xt, "_in_container", return_value=True):
            self.assertEqual(sandbox({"enabled": True}), [])  # trong container: sandbox công cụ là lớp thêm

    def test_pretool_matchers_cover_notebook_and_mcp_writes(self):
        """AUD-HAR-036/198 (T-3650): bản cài phủ `NotebookEdit` ở hook sửa file và các tool MCP ghi (tạo nhánh/repo, fork,
        issue); matcher cũ (thiếu) → cảnh báo `hooks`, nêu tên thiếu."""
        self.assertNotIn("matcher", " ".join(f.msg for f in self.findings() if f.code == "hooks"))
        settings = self.base / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        for entry in data["hooks"]["PreToolUse"]:
            entry["matcher"] = entry["matcher"].replace("|NotebookEdit", "").replace("create_branch|", "")
        settings.write_text(json.dumps(data), encoding="utf-8")
        found = [(f.level, f.msg) for f in self.findings() if f.code == "hooks" and "matcher" in f.msg]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0], "warn")
        self.assertIn("NotebookEdit", found[0][1])
        self.assertIn("create_branch", found[0][1])
        data["hooks"]["PreToolUse"] = "lạ"  # cấu trúc lạ: không phải danh sách → coi như không matcher nào
        settings.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(any("matcher" in f.msg for f in self.findings() if f.code == "hooks"))

    def test_pretool_matcher_invalid_regex_counts_as_none(self):
        """Matcher không phải regex hợp lệ: doctor coi như không phủ (chiều bảo thủ — cách Claude Code xử lý chưa xác minh)
        và không sập."""
        found = xt._doctor_matchers({"PreToolUse": [{"matcher": "Bash|(NotebookEdit"}]})
        self.assertEqual([f.level for f in found], ["warn"])
        self.assertIn("NotebookEdit", found[0].msg)
        self.assertEqual(len(xt._doctor_matchers({"PreToolUse": [{"matcher": ["Bash"]}, "lạ"]})), 1)  # không phải chuỗi

    def test_pretool_catch_all_matcher_covers_every_tool(self):
        """AUD-CODE-039: Claude Code coi matcher `*`, `""` hay vắng là mọi tool — một mục guard bắt-tất-cả không bị cảnh
        báo "không phủ"."""
        for entry in ({"matcher": "*", "hooks": []}, {"matcher": "", "hooks": []}, {"hooks": []}):
            with self.subTest(entry=entry):
                self.assertEqual(xt._doctor_matchers({"PreToolUse": [{"matcher": "Bash"}, entry]}), [])
        self.assertEqual(len(xt._doctor_matchers({"PreToolUse": [{"matcher": "Bash"}]})), 1)

    def test_shell_syntax_and_other_suffixes(self):
        self.write(".claude/hooks/stop-guard.sh", "if then\n")
        self.write(".claude/hooks/sub/note.txt", "x")
        settings = self.base / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        data["hooks"]["Notification"] = [
            {"hooks": [{"type": "command", "command": 'cat "$CLAUDE_PROJECT_DIR/.claude/hooks/sub/note.txt"'}]}
        ]
        settings.write_text(json.dumps(data), encoding="utf-8")
        msgs = [f.msg for f in self.findings() if f.code == "hooks"]
        self.assertEqual(len(msgs), 1)
        self.assertIn("stop-guard.sh lỗi cú pháp", msgs[0])
        self.assertEqual(self.codes(deep=False), [])  # loop init: không kiểm cú pháp
        empty_err = subprocess.CompletedProcess([], 2, "", "")
        with unittest.mock.patch.object(xt.subprocess, "run", return_value=empty_err):
            self.assertEqual(xt._syntax_error(self.base / ".claude" / "hooks" / "x.sh"), "bash -n exit 2")
        with unittest.mock.patch.object(xt.shutil, "which", return_value=None):
            self.assertIsNone(xt._syntax_error(self.base / ".claude" / "hooks" / "stop-guard.sh"))

    def test_hook_climbing_to_repo_root_is_not_a_missing_sibling(self):
        """`$(dirname "$0")/../..` (hook riêng của dự án lên gốc repo — dhcb) không phải file nạp cạnh hook tên `..`."""
        self.write(
            ".claude/hooks/rieng.sh", 'ROOT="$(cd "$(dirname "$0")/../.." && pwd)"\nsource "$(dirname "$0")/_lib.sh"\n'
        )
        settings = self.base / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        data["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": "bash .claude/hooks/rieng.sh"}]})
        settings.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.codes(), [])
        (self.base / ".claude" / "hooks" / "_lib.sh").unlink()
        self.assertIn("_lib.sh nhưng file không có", " ".join(f.msg for f in self.findings() if f.code == "hooks"))

    def test_project_command_replaces_framework_skill(self):
        """Skill khung bị lệnh riêng cùng tên thay (install.py không cài) — không báo thiếu."""
        shutil.rmtree(self.base / ".claude" / "skills" / "gate")
        self.write(".claude/commands/gate.md", "# /gate của dự án\n")
        self.assertEqual([f.msg for f in self.findings() if f.code == "harness"], [])

    def test_python_hook_with_null_byte(self):
        p = self.base / ".claude" / "hooks" / "guard.py"
        p.write_bytes(b"x = 1\x00\n")
        self.assertIsNotNone(xt._syntax_error(p))

    def test_skills_agents_and_pending_new(self):
        shutil.rmtree(self.base / ".claude" / "skills" / "gate")
        shutil.rmtree(self.base / ".claude" / "skills" / "complete")  # ADR-0046: skill pha harden là bắt buộc
        shutil.rmtree(self.base / ".claude" / "skills" / "optimize")  # ADR-0048: skill tối ưu là bắt buộc
        (self.base / ".claude" / "agents" / "reviewer.md").unlink()
        (self.base / ".claude" / "agents" / "reviewer-alt.md").unlink()  # AUD-HAR-107
        self.write(".claude/hooks/stop-guard.sh.xtemplates-new", "x")
        self.write("AGENTS.md.xtemplates-new", "x")
        self.write(".github/workflows/merge-gate.yml.xtemplates-new", "x")
        found = [(f.level, f.msg) for f in self.findings() if f.code == "harness"]
        self.assertEqual(len(found), 3)
        self.assertIn(
            "thiếu skills/complete/SKILL.md, skills/optimize/SKILL.md, skills/gate/SKILL.md, agents/reviewer.md,"
            " agents/reviewer-alt.md",
            found[0][1],
        )
        # AUD-HAR-050: hook/settings chưa gộp = hàng rào của khung có thể không chạy → lỗi, không chỉ cảnh báo.
        self.assertEqual(found[1][0], "error")
        self.assertIn(".claude/hooks/stop-guard.sh.xtemplates-new", found[1][1])
        self.assertEqual(found[2], ("warn", found[2][1]))
        self.assertIn("AGENTS.md.xtemplates-new", found[2][1])
        self.assertIn(".github/workflows/merge-gate.yml.xtemplates-new", found[2][1])
        self.assertNotIn("stop-guard", found[2][1])


class DoctorStateAndEnvTest(DoctorCase):
    def test_state_blocked_and_missing_plan(self):
        # Lối ra lấy từ đúng helper của `loop init`/`attach`/`unblock` (D-208, review #296).
        def msgs() -> list:
            return [f.msg for f in self.findings() if f.code == "state"]

        plan = "docs/autopilot/PLAN.md"
        xt.write_state({"active": True, "plan": plan, "blocked": True, "blocked_reason": "cần khoá"}, self.base)
        self.assertEqual(
            msgs(),
            [
                "autopilot đang BLOCKED: cần khoá — PLAN mất/rỗng → người xem lý do chặn rồi `loop stop` rồi `loop init --plan <mới>`"
            ],
        )
        xt.write_state({"active": True, "plan": plan}, self.base)  # không cờ, PLAN mất → một dòng, có `loop stop`
        self.assertEqual(
            msgs(),
            [f"vòng lặp đang bật (PLAN `{plan}`) nhưng PLAN mất/rỗng → `loop stop` rồi `loop init --plan <mới>`"],
        )
        self.write(plan, "")  # PLAN rỗng cũng vậy
        self.assertIn("mất/rỗng", msgs()[0])
        xt.write_state({"active": True, "plan": plan, "blocked": True}, self.base)
        self.assertEqual(msgs()[0].split(" — ")[0], "autopilot đang BLOCKED: ?")
        # hết vòng/hạn + PLAN mất: không cờ vẫn cảnh báo, không `loop stop` (init chạy thẳng); có cờ → người xem trước
        xt.write_state({"active": True, "plan": plan, "iterations": 50, "max_iterations": 50}, self.base)
        self.assertEqual(msgs(), [f"vòng lặp đang bật (PLAN `{plan}`) nhưng PLAN mất/rỗng → `loop init --plan <mới>`"])
        xt.write_state(
            {"active": True, "plan": plan, "blocked": True, "iterations": 50, "max_iterations": 50}, self.base
        )
        self.assertIn("người xem lý do chặn rồi `loop init --plan <mới>`", msgs()[0])
        # hết vòng/hạn, PLAN còn → `unblock` từ chối, nên trỏ đợt kế
        self.write(plan, "- [x] `T-001` a — Gate: `true`\n")
        xt.write_state(
            {"active": True, "plan": plan, "blocked": True, "iterations": 50, "max_iterations": 50}, self.base
        )
        self.assertIn(xt.EXIT_BUDGET, msgs()[0])
        xt.write_state({"active": True, "plan": plan, "blocked": True}, self.base)  # PLAN còn → `unblock`
        self.assertIn(xt.EXIT_UNBLOCK, msgs()[0])
        xt.write_state(
            {"active": True, "plan": plan, "blocked": True, "iterations": "3"}, self.base
        )  # sai kiểu: vẫn báo
        self.assertIn(xt.EXIT_UNBLOCK, msgs()[0])
        # vòng đã kết thúc: như `_loop_exit` — đợt `done` bị gắn cờ sau đó không trỏ `unblock`; PLAN mất → không `loop stop`
        fv = {"verdict": "done", "reason": "xong"}
        xt.write_state({"active": False, "plan": plan, "blocked": True, "final_verdict": fv}, self.base)
        self.assertIn("đợt đã xong → `loop init --plan <đợt kế>`", msgs()[0])
        xt.write_state({"active": False, "plan": "MAT.md", "blocked": True}, self.base)
        self.assertIn("người xem lý do chặn rồi `loop init --plan <mới>`", msgs()[0])
        xt.write_state({"active": False}, self.base)
        self.assertNotIn("state", [f.code for f in self.findings()])

    def test_legacy_and_not_git(self):
        (self.base / ".xstored").mkdir()
        self.write("xs.yaml", "lint: x\n")
        shutil.rmtree(self.base / ".git")
        codes = [(f.code, f.level) for f in self.findings()]
        self.assertEqual(codes.count(("legacy", "warn")), 2)
        self.assertIn(("git", "warn"), codes)

    def test_github_text_wrapped_note_and_size_cap(self):
        """AUD-DOC-316: ghi chú nguồn bị ngắt dòng tách URL không bị báo, URL lẻ hay chữ khác sau ghi chú vẫn bị báo;
        AUD-TEST-143: chỉ đọc 1 MiB đầu của README (chữ nhắc khung nằm sau mốc đó không được thấy)."""
        import xt_distribution

        head = "Áp dụng từ phiên bản v3.34.0 của dự án X-Templates"
        tail = "(https://github.com/o/X-Templates)."
        self.assertEqual(xt_distribution.stray_mentions(f"# app\n\n{head}\n{tail}\n"), [])
        self.assertEqual(xt_distribution.stray_mentions(f"# app\n\n{tail}\n"), [3])
        self.assertEqual(xt_distribution.stray_mentions(f"{head}\nthêm chữ x-templates\n"), [2])
        # AUD-XFEAT-053: chỉ miễn khi dòng ghi chú chưa có URL (bị ngắt dòng); ghi chú đủ URL rồi thì dòng URL sau nó là chữ lạ.
        full = f"{head} {tail}"
        self.assertEqual(xt_distribution.stray_mentions(f"{full}\n"), [])
        self.assertEqual(xt_distribution.stray_mentions(f"{full}\n{tail}\n"), [2])
        self.assertEqual(xt_distribution.stray_mentions(f"{full}\nhttps://github.com/evil/X-Templates-fork\n"), [2])
        readme = self.write("README.md", "# app\n" + "a" * (1 << 20) + "\nBản sao khung x-templates.\n")
        self.assertEqual(xt._doctor_github_text(self.base), [])  # chữ nhắc khung nằm sau mốc 1 MiB
        readme.write_text("# app\nBản sao khung x-templates.\n" + "a" * (1 << 20) + "\n", encoding="utf-8")
        self.assertTrue(xt._doctor_github_text(self.base))  # nằm trong 1 MiB đầu thì báo

    def test_github_text_mentions_outside_adopted_note(self):
        """WF-DOC-021: README gốc/`.github/**` của dự án đích nhắc X-Templates ngoài ghi chú nguồn → MỘT cảnh báo
        `github-text` kèm tệp:dòng (không đỏ); không README, README sạch, ghi chú hợp lệ, symlink, repo khung → im."""

        def group() -> list[xt.Finding]:
            return xt._doctor_github_text(self.base)

        import xt_distribution

        self.assertEqual(
            xt_distribution.adopted_note("3.40.1 (abc1234)", "o/fork"),
            "Áp dụng từ phiên bản v3.40.1 của dự án X-Templates (https://github.com/o/fork).",
        )
        self.assertEqual(
            xt_distribution.adopted_note("  V1.0  "),
            f"Áp dụng từ phiên bản v1.0 của dự án X-Templates (https://github.com/{xt_distribution.CANONICAL}).",
        )
        self.assertEqual(group(), [])  # không README, không .github
        note = "Áp dụng từ phiên bản v3.34.0 của dự án X-Templates (https://github.com/o/X-Templates)."
        readme = self.write("README.md", f"# app\n\nQuản lý khách sạn.\n\n---\n\n{note}\n")
        self.assertEqual(group(), [])
        readme.write_text(unicodedata.normalize("NFD", f"# app\n\n{note}\n"), encoding="utf-8")
        self.assertEqual(group(), [])  # chuẩn hoá NFC trước khi khớp ADOPTED
        readme.write_text("# app\n\náp dụng TỪ phiên bản 3.1.0 của dự án x-templates\n", encoding="utf-8")
        self.assertEqual(group(), [])  # không phân biệt hoa/thường, `v` tuỳ chọn
        readme.write_text("# app\n\nBản sao khung x-templates.\n", encoding="utf-8")
        self.write(".github/workflows/up.yml", "name: Upgrade X-Templates\n")
        (self.base / ".github/workflows/link.yml").symlink_to(readme)
        (self.base / ".github/sub").mkdir()
        (finding,) = group()
        self.assertEqual((finding.code, finding.level), ("github-text", "warn"))
        self.assertIn("README.md:3, .github/workflows/up.yml:1", finding.msg)
        self.assertNotIn("link.yml", finding.msg)
        self.assertIn(("github-text", "warn"), [(f.code, f.level) for f in self.findings()])
        with unittest.mock.patch.object(Path, "open", side_effect=OSError("locked")):
            self.assertEqual(group(), [])
        readme.write_text("X-Templates\n" * 7, encoding="utf-8")
        self.assertIn("README.md:5 (+3)", group()[0].msg)
        readme.unlink()
        (self.base / "README.md").symlink_to(self.base / ".github/workflows/up.yml")
        self.assertEqual([f.msg for f in group()], [finding.msg.replace("README.md:3, ", "")])
        (self.base / "README.md").unlink()
        readme.mkdir()  # không đọc được (thư mục) → bỏ qua, không sập
        shutil.rmtree(self.base / ".github")
        (self.base / ".github").symlink_to(self.tmp, target_is_directory=True)
        self.assertEqual(group(), [])
        (self.base / ".xtemplates" / "VERSION").unlink()  # repo khung: không áp
        readme.rmdir()
        self.write("README.md", "X-Templates — khung\n")
        self.assertEqual(group(), [])

    def test_runtime_tools_and_python(self):
        with (
            unittest.mock.patch.object(sys, "version_info", (3, 15, 2)),
            unittest.mock.patch.object(xt.shutil, "which", return_value=None),
        ):
            self.assertEqual([f.code for f in xt._doctor_runtime()], ["runtime", "runtime"])
            self.assertEqual(xt._doctor_git(self.base), [])
        with (
            unittest.mock.patch.object(sys, "version_info", (3, 12, 10)),
            unittest.mock.patch.object(xt.shutil, "which", return_value="/usr/bin/tool"),
        ):
            (finding,) = xt._doctor_runtime()
            self.assertIn("CPython 3.13 trở lên", finding.msg)

    def test_unsupported_python_reports_runtime_without_fixing(self):
        for implementation, version in (("cpython", (3, 12, 10)), ("cpython", (3, 11, 4)), ("pypy", (3, 15, 2))):
            with (
                self.subTest(implementation=implementation, version=version),
                unittest.mock.patch.object(sys, "version_info", version),
                unittest.mock.patch.object(sys, "version", ".".join(map(str, version))),
                unittest.mock.patch.object(sys.implementation, "name", implementation),
                unittest.mock.patch.object(xt, "doctor_fix", return_value=([], [])) as fix,
            ):
                rc, out, err = self.run_doctor("--json", "--fix", "--offline")
                self.assertEqual(rc, 1, err)
                self.assertEqual(err, "")
                report = json.loads(out)
                self.assertFalse(report["ok"])
                self.assertEqual(report["fixed"], [])
                self.assertEqual(len(report["findings"]), 1)
                (finding,) = report["findings"]
                self.assertEqual((finding["code"], finding["level"], finding["fixable"]), ("runtime", "error", False))
                self.assertIn("CPython 3.13 trở lên", finding["msg"])
                self.assertIn(".".join(map(str, version)), finding["msg"])
                fix.assert_not_called()

    def test_cli_requires_cpython_313_floor(self):
        for implementation, version, expected in (
            ("cpython", (3, 12, 10), 2),
            ("cpython", (3, 11, 4), 2),
            ("pypy", (3, 15, 2), 2),
            ("cpython", (3, 13, 0), 0),
            ("cpython", (3, 14, 2), 0),
            ("cpython", (3, 15, 4), 0),
            ("cpython", (3, 16, 0), 0),
        ):
            with (
                self.subTest(implementation=implementation, version=version),
                unittest.mock.patch.object(sys, "version_info", version),
                unittest.mock.patch.object(sys.implementation, "name", implementation),
                redirect_stdout(io.StringIO()) as out,
                redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(xt.main(["--framework", str(self.fw), "list", "profiles"]), expected)
                if expected:
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("CPython 3.13 trở lên", err.getvalue())
                else:
                    self.assertIn("api-service", out.getvalue())

    def test_guard_check_blocks_on_unsupported_runtime(self):
        with (
            unittest.mock.patch.object(sys, "version_info", (3, 12, 10)),
            redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(xt.main(["guard-check", "--", "echo OK"]), 126)
        self.assertIn("CPython 3.13 trở lên", err.getvalue())

    def test_cli_help_remains_available_on_unsupported_python(self):
        with (
            unittest.mock.patch.object(sys, "version_info", (3, 12, 10)),
            redirect_stdout(io.StringIO()) as out,
            self.assertRaises(SystemExit) as exit_status,
        ):
            xt.main(["--help"])
        self.assertEqual(exit_status.exception.code, 0)
        self.assertIn("CPython 3.13 trở lên", out.getvalue())

    def test_scripts_and_version(self):
        (self.base / ".xtemplates" / "scripts" / "dev-task.sh").unlink()
        (self.base / ".xtemplates" / "VERSION").unlink()
        found = [(f.code, f.level) for f in self.findings()]
        self.assertIn(("scripts", "error"), found)
        self.assertIn(("scripts", "warn"), found)

    def test_framework_missing_or_invalid(self):
        self.write(".xtemplates/framework/hong.md", "không frontmatter\n")
        msg = next(f.msg for f in self.findings() if f.code == "framework")
        self.assertIn("khung lệch quy ước (1 lỗi, vd: hong.md: thiếu frontmatter", msg)
        self.assertEqual(xt._doctor_framework(self.tmp / "khong-co")[0].code, "framework")

    def test_progress_variants(self):
        with unittest.mock.patch.object(xt, "progress_check", side_effect=OSError("git hỏng")):
            self.assertEqual(
                xt._doctor_progress(self.base)[0].msg, "PROGRESS.md: git hỏng — xem `xt.py progress-check`"
            )
        with unittest.mock.patch.object(xt, "progress_check", return_value=["a", "b", "c"]):
            self.assertIn("a (+2 lỗi khác)", xt._doctor_progress(self.base)[0].msg)
        with unittest.mock.patch.object(xt, "progress_check", return_value=[]):
            self.assertEqual(xt._doctor_progress(self.base), [])
        (self.base / "PROGRESS.md").unlink()
        self.assertEqual(xt._doctor_progress(self.base), [])


BP_M_WEB = "---\ntitle: Blueprint\nkind: blueprint\nprofile: web-app\nscale: M\n---\n"


class DoctorGateFloorTest(DoctorCase):
    """Sàn Gate theo quy mô (LOOP-HARNESS-023): ở M/L xt.yaml phải khai lệnh thật cho format_check, coverage, kiểm kiểu
    theo stack, e2e theo hồ sơ — máy không đoán tên công cụ (review #107)."""

    FULL = (
        "lint: ruff check .\ntypecheck: mypy .\ntest: pytest -q\nbuild: ''\n"
        "format_check: ruff format --check .\ncoverage: pytest --cov --cov-fail-under=80\n"
    )

    def floor(self) -> list[str]:
        return [f.msg for f in self.findings(deep=False) if f.code == "gate-floor"]

    def test_no_blueprint_or_scale_s_has_no_floor(self):
        self.write("xt.yaml", FILLED_YAML)
        self.assertEqual(self.floor(), [])  # không có BLUEPRINT.md → không biết quy mô
        self.write("BLUEPRINT.md", "# không có frontmatter\n")
        self.assertEqual((xt.blueprint_scale(self.base), self.floor()), (("", ""), []))
        self.write("BLUEPRINT.md", BP_M_WEB.replace("scale: M", "scale: S"))
        self.assertEqual((xt.blueprint_scale(self.base), self.floor()), (("S", "web-app"), []))
        self.write("BLUEPRINT.md", BP_M_WEB.replace("scale: M", "scale: X"))
        self.assertEqual(xt.blueprint_scale(self.base), ("", "web-app"))
        self.write("BLUEPRINT.md", BP_M_WEB)
        (self.base / "xt.yaml").unlink()
        # Quy mô M mà thiếu cả xt.yaml: mọi khoá sàn đều thiếu, không lặng lẽ tắt sàn (review #107).
        self.assertEqual(
            [m.split("`")[1] for m in xt.gate_floor_issues(self.base)], ["format_check", "coverage", "e2e"]
        )
        self.assertEqual(xt.gate_floor_commands(self.base), [])

    def test_scale_read_like_yaml(self):
        # `scale: m`, nháy, comment, CRLF: không được lặng lẽ bỏ sàn (review #107).
        for raw in ("scale: m", 'scale: "M"', "scale: M  # quy mô", "scale: 'l'"):
            with self.subTest(raw=raw):
                self.write("BLUEPRINT.md", BP_M_WEB.replace("scale: M", raw).replace("\n", "\r\n"))
                self.assertIn(xt.blueprint_scale(self.base)[0], ("M", "L"))

    def test_scale_m_reports_each_missing_key(self):
        self.write("BLUEPRINT.md", BP_M_WEB)
        self.write("xt.yaml", FILLED_YAML + "format_check: true\ne2e: echo bỏ qua\n")  # no-op = thiếu
        self.write("tsconfig.json", "{}")
        self.write("go.mod", "module x\n")
        msgs = self.floor()
        self.assertEqual([m.split("`")[1] for m in msgs], ["format_check", "coverage", "build", "e2e"], msgs)
        self.assertTrue(msgs[0].startswith("quy mô M: xt.yaml thiếu hoặc no-op `format_check` — kiểm format"))
        self.assertIn("kiểm kiểu/biên dịch vì repo có tsconfig.json, go.mod", msgs[2])
        self.assertIn("hồ sơ web-app", msgs[3])
        self.assertTrue(all(m.endswith("— sàn Gate M/L (LOOP-HARNESS-023)") for m in msgs))
        self.write("xt.yaml", self.FULL.replace("typecheck: mypy .", "typecheck: 'true'"))
        (self.base / "go.mod").unlink()
        self.assertEqual([m.split("`")[1] for m in self.floor()], ["typecheck", "e2e"])

    def test_floor_met_lists_commands(self):
        # Stack bất kỳ qua sàn khi khai lệnh — không còn danh sách tên công cụ (deno, dotnet, gradle…).
        self.write(
            "docs/BP.md", BP_M_WEB.replace("profile: web-app", "profile: cli-tool").replace("scale: M", "scale: L")
        )
        xt.write_state({"active": True, "blueprint": "docs/BP.md"}, self.base)
        self.assertEqual(xt.blueprint_scale(self.base), ("L", "cli-tool"))
        self.write("pyproject.toml", "[project]\nname='x'\n")
        self.write("xt.yaml", self.FULL.replace("ruff format --check .", "deno fmt --check"))
        self.assertEqual(self.floor(), [])
        self.assertEqual(
            xt.gate_floor_commands(self.base),
            [
                ("format_check", "deno fmt --check"),
                ("coverage", "pytest --cov --cov-fail-under=80"),
                ("typecheck", "mypy ."),
            ],
        )


class DoctorVersionTest(DoctorCase):
    """D-040: dự án đích biết khung đã cài lỗi thời — so `.xtemplates/VERSION` với tag `vX.Y.Z` mới nhất (fail-open)."""

    def gh(self, rc: int = 0, out: str = "[]", exc: BaseException | None = None):
        def run(cmd, **kw):
            self.assertEqual(cmd[:2], ["gh", "api"])
            if exc:
                raise exc
            return subprocess.CompletedProcess(cmd, rc, out, "")

        return unittest.mock.patch("xt.subprocess.run", side_effect=run)

    def test_latest_tag_pagination_stops_at_cap(self):
        """API trả trang đầy mãi (lặp trang) → dừng ở trần GH_MAX_PAGES, không vòng vô hạn."""
        full = json.dumps([{"name": "v1.0.0"}] * 100)
        with self.gh(out=full) as run:
            self.assertEqual(xt.latest_framework_tag(), (1, 0, 0))
        self.assertEqual(run.call_count, xt.GH_MAX_PAGES)

    def test_latest_tag_parsing_and_fail_open(self):
        page1 = [{"name": "v2.0.0"}, {"name": "v3.0.0-rc1"}, {"name": "nope"}, "x", {"name": 3}]
        page1 += [{"name": f"t{i}"} for i in range(100 - len(page1))]  # trang đầy 100 → đọc tiếp trang 2
        pages = {"page=1": json.dumps(page1), "page=2": json.dumps([{"name": "v10.1.0"}])}

        def run(cmd, **kw):  # phân trang tự làm `page=N` (FB-001), không `--paginate`
            self.assertNotIn("--paginate", cmd)
            return subprocess.CompletedProcess(cmd, 0, pages.get(cmd[-1].rsplit("&", 1)[-1], "[]"), "")

        with unittest.mock.patch("xt.subprocess.run", side_effect=run):
            self.assertEqual(xt.latest_framework_tag(), (10, 1, 0))  # so số, không so chuỗi; pre-release bỏ
        cases = (
            {"rc": 1},
            {"out": "{hỏng"},
            {"out": "{}"},
            {"out": "[]"},
            {"exc": FileNotFoundError("gh")},
            {"exc": subprocess.TimeoutExpired("gh", 10)},
            {"exc": UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "x")},  # trang chặn của proxy, không phải UTF-8
            {"out": '{"message": "Not Found"}'},
        )
        for kw in cases:
            with self.subTest(kw=kw), self.gh(**kw):
                self.assertIsNone(xt.latest_framework_tag())
        with unittest.mock.patch.dict(os.environ, {"XT_FRAMEWORK_REPO": "fork/khung"}), self.gh() as run:
            xt.latest_framework_tag()
        want = ["gh", "api", "--hostname", "github.com", "repos/fork/khung/tags?per_page=100&page=1"]
        self.assertEqual(run.call_args[0][0], want)

    def test_doctor_warns_only_when_installed_is_older(self):
        def msgs(latest):
            with unittest.mock.patch.object(xt, "latest_framework_tag", return_value=latest):
                return [f.msg for f in self.findings() if f.code == "version"]

        self.assertEqual(msgs((3, 0, 0)), [])  # nhãn "test" không phải SemVer → bỏ qua
        self.write(".xtemplates/VERSION", "2.0.0 (55de4d1)\n")
        got = msgs((3, 0, 0))
        self.assertEqual(len(got), 1)
        self.assertTrue(
            got[0].startswith("khung đã cài 2.0.0 cũ hơn bản phát hành mới nhất v3.0.0 — chạy lại `install.py`")
        )
        self.assertEqual(
            (msgs((2, 0, 0)), msgs((1, 9, 9)), msgs(None)), ([], [], [])
        )  # bằng, mới hơn, không đọc được tag
        with unittest.mock.patch.object(xt, "latest_framework_tag") as latest:
            self.assertNotIn("version", [f.code for f in self.findings(deep=False)])  # loop init: không gọi mạng
        latest.assert_not_called()
        self.write(".xtemplates/VERSION", "3.0.0-rc1\n")  # pre-release cũ hơn bản cùng số (SemVer §11)
        # ADR-0081: pha build ghim khung — chậm trong cùng MAJOR không phải cảnh báo (chậm MAJOR vẫn báo, ca 2.0.0 ở trên);
        # harden báo đủ để `/complete` nâng ở ranh giới pha
        self.assertEqual(xt._phase_in_tree(self.base), "build")
        self.assertEqual((msgs((3, 0, 0)), msgs((3, 4, 1))), ([], []))
        xt_yaml = self.base / "xt.yaml"
        text = xt_yaml.read_text(encoding="utf-8").replace("delivery_phase: build", "delivery_phase: harden")
        xt_yaml.write_text(text, encoding="utf-8")
        self.assertEqual(len(msgs((3, 4, 1))), 1)
        xt_yaml.write_text(text.replace("delivery_phase: harden", "delivery_phase: lạ"), encoding="utf-8")
        self.assertEqual(len(msgs((3, 4, 1))), 1)  # giá trị lạ → không coi là build, vẫn báo
        xt_yaml.write_text(text.replace("delivery_phase: harden\n", ""), encoding="utf-8")
        self.assertEqual(len(msgs((3, 4, 1))), 1)  # vắng khoá → vẫn báo
        xt_yaml.write_text(text, encoding="utf-8")
        got = msgs((3, 0, 0))
        self.assertEqual(len(got), 1)
        self.assertIn("khung đã cài 3.0.0-rc1 cũ hơn", got[0])
        self.assertEqual(msgs((2, 9, 9)), [])
        (self.base / ".xtemplates" / "VERSION").unlink()
        self.assertEqual(xt._doctor_version(self.base), [])  # repo khung / chưa cài


class LoopInitDoctorTest(DoctorCase):
    def loop_init(self) -> str:
        self.write("docs/autopilot/PLAN.md", "- [ ] `T-001` việc — Gate: `true`\n")
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            self.assertEqual(xt.main(["--framework", str(self.fw), "loop", "init", "--force"]), 0)
        return err.getvalue()

    def test_clean_project_has_no_warning(self):
        # Bản cài mới để xt.yaml trống → cổng sẽ đỏ trong vòng (ADR-0011); khai lệnh thật thì im.
        self.assertIn("Cổng sẽ ĐỎ trong vòng (ADR-0011)", self.loop_init())
        self.write("xt.yaml", "lint: ruff check .\ntypecheck: mypy .\ntest: pytest -q\nbuild: ''\n")
        self.assertEqual(self.loop_init(), "")
        self.write("BLUEPRINT.md", BP_M_WEB)  # quy mô M: sàn Gate chưa đạt được nhắc ngay ở loop init
        err = self.loop_init()
        self.assertIn(
            "⚠ Sàn Gate chưa đạt (LOOP-HARNESS-023, `loop verify` đỏ tới khi sửa): quy mô M: xt.yaml thiếu hoặc no-op `format_check`",
            err,
        )

    def test_errors_are_warned_but_not_blocking(self):
        shutil.rmtree(self.base / ".claude")
        (self.base / "CLAUDE.md").unlink()
        err = self.loop_init()
        self.assertTrue(err.startswith("⚠ Audit khung còn 2 lỗi — chạy `xt.py doctor --fix`: "))
        (self.base / "AGENTS.md").unlink()
        (self.base / "xt.yaml").unlink()
        err = self.loop_init()
        self.assertTrue(err.startswith("⚠ Audit khung còn 4 lỗi"))
        self.assertTrue(err.rstrip().endswith("(+1)"))
        self.assertTrue(xt.read_state(self.base)["active"])


class DoctorMemoryTest(DoctorCase):
    """LOOP-HARNESS-021: tối đa một công cụ memory ngoài; `.engram/` không nằm trong git."""

    def setUp(self):
        super().setUp()
        self.cfg = self.tmp / "claude-cfg"

    def json_at(self, path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def plugins(self, rel: str, plugins: dict) -> None:
        """Gộp `enabledPlugins` vào settings của dự án (giữ hook của bản cài)."""
        p = self.base / rel
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        data["enabledPlugins"] = plugins
        self.json_at(p, data)

    def memory(self) -> list[xt.Finding]:
        return [f for f in self.findings(deep=False) if f.code == "memory"]

    def test_fresh_install_has_no_memory_finding(self):
        self.assertEqual(self.memory(), [])

    def test_one_tool_in_several_places_is_fine(self):
        self.json_at(self.cfg / "settings.json", {"enabledPlugins": {"engram@engram": True}})
        self.json_at(self.cfg / ".claude.json", {"mcpServers": {"engram": {"command": "engram"}}})
        self.json_at(self.base / ".mcp.json", {"mcpServers": {"plugin_engram_engram": {}}})
        self.assertEqual(self.memory(), [])

    def test_two_tools_warn_with_names_and_where(self):
        self.plugins(".claude/settings.json", {"claude-mem@thedotmack": True})
        self.json_at(self.base / ".mcp.json", {"mcpServers": {"engram": {"command": "engram", "env": {"K": "bí-mật"}}}})
        [f] = self.memory()
        self.assertEqual(f.level, "warn")
        self.assertIsNone(f.fix)
        for part in (
            "2 công cụ",
            "claude-mem (plugin claude-mem@thedotmack)",
            "engram (MCP engram)",
            "LOOP-HARNESS-021",
        ):
            self.assertIn(part, f.msg)
        self.assertNotIn("bí-mật", f.msg)  # chỉ in tên, không in giá trị cấu hình
        rc, doc = self.doctor_json()
        [row] = [r for r in doc["findings"] if r["code"] == "memory"]
        self.assertEqual((row["level"], row["fixable"]), ("warn", False))

    def test_local_settings_override_and_local_scope_mcp(self):
        self.plugins(".claude/settings.json", {"agentmemory@rohitg00": True, "x@y": False})
        self.plugins(".claude/settings.local.json", {"agentmemory@rohitg00": False})
        self.json_at(self.cfg / ".claude.json", {"projects": {str(self.base): {"mcpServers": {"engram": {}}}}})
        self.assertEqual(self.memory(), [])  # agentmemory bị tắt ở cấp cục bộ → chỉ còn engram
        self.json_at(self.cfg / "settings.json", {"enabledPlugins": {"mem0@mem0ai": True}})
        [f] = self.memory()
        self.assertIn("mem0 (plugin mem0@mem0ai)", f.msg)
        self.assertIn("engram (MCP engram)", f.msg)

    def test_malformed_configs_fail_open(self):
        self.plugins(".claude/settings.json", ["engram@engram"])
        self.json_at(self.cfg / ".claude.json", {"mcpServers": ["claude-mem"], "projects": {str(self.base): "hỏng"}})
        self.write(".mcp.json", "{không phải json")
        self.assertEqual(self.memory(), [])
        self.json_at(self.cfg / ".claude.json", {"projects": ["hỏng"]})
        self.assertEqual(self.memory(), [])

    def test_matching_is_by_token(self):
        self.plugins(".claude/settings.json", {"claude-memory@x": True, "engrams@y": True, "MEM0-pro@z": True})
        self.json_at(self.base / ".mcp.json", {"mcpServers": {"basic-memory": {}}})
        [f] = self.memory()  # chỉ mem0 (không phân biệt hoa thường) và basic-memory khớp
        self.assertIn("basic-memory (MCP basic-memory)", f.msg)
        self.assertIn("mem0 (plugin MEM0-pro@z)", f.msg)
        self.assertNotIn("claude-memory", f.msg)
        self.assertNotIn("engrams", f.msg)

    def test_home_default_without_config_dir(self):
        home = self.tmp / "home"
        self.json_at(home / ".claude" / "settings.json", {"enabledPlugins": {"engram@engram": True}})
        self.json_at(home / ".claude.json", {"mcpServers": {"claude-mem": {}}})
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        with (
            unittest.mock.patch.dict(os.environ, env, clear=True),
            unittest.mock.patch("pathlib.Path.home", return_value=home),
        ):
            [f] = self.memory()
        self.assertIn("claude-mem (MCP claude-mem)", f.msg)
        self.assertIn("engram (plugin engram@engram)", f.msg)

    def test_unknown_home_skips_user_level_without_crashing(self):
        self.plugins(".claude/settings.json", {"engram@engram": True, "claude-mem@thedotmack": True})
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        with (
            unittest.mock.patch.dict(os.environ, env, clear=True),
            unittest.mock.patch("pathlib.Path.home", side_effect=RuntimeError("Could not determine home directory")),
        ):
            [f] = self.memory()  # cấp dự án vẫn được kiểm
        self.assertIn("2 công cụ", f.msg)

    def test_engram_dir_tracked_in_git_warns(self):
        self.write(".engram/chunk-001.jsonl.gz", "x")
        self.assertEqual(self.memory(), [])  # chưa vào git
        subprocess.run(["git", "-C", str(self.base), "add", ".engram"], check=True)
        [f] = self.memory()
        self.assertIn("`.engram/`", f.msg)
        self.assertIn("gitleaks", f.msg)


class DoctorOrchestrationTest(DoctorCase):
    """LOOP-ORCH-021 (Agent Teams tắt trừ khi có ADR) và LOOP-ORCH-022 (agent ngoài bộ khung không ghim model)."""

    ENV = "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS"

    def setUp(self):
        super().setUp()
        # biến của shell máy chạy test không lọt vào kết quả; test cần giá trị khác tự patch đè
        self.enterContext(unittest.mock.patch.dict(os.environ, {self.ENV: "0"}))

    def orch(self) -> list[xt.Finding]:
        return [f for f in self.findings(deep=False) if f.code == "orchestration"]

    def settings_env(self, rel: str, env: object) -> None:
        p = self.base / rel
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        data["env"] = env
        self.write(rel, json.dumps(data))

    def test_fresh_install_is_clean(self):
        with unittest.mock.patch.dict(os.environ, {self.ENV: "0"}):
            self.assertEqual(self.orch(), [])

    def test_agent_teams_from_session_env_and_settings_warn(self):
        self.settings_env(".claude/settings.local.json", {self.ENV: "1", "K": "bí-mật"})
        self.settings_env(".claude/settings.json", {self.ENV: 1})
        with unittest.mock.patch.dict(os.environ, {self.ENV: " 1 "}):
            [f] = self.orch()
        self.assertEqual((f.level, f.fix), ("warn", None))
        for part in ("môi trường phiên", ".claude/settings.json", ".claude/settings.local.json", "LOOP-ORCH-021"):
            self.assertIn(part, f.msg)
        self.assertNotIn("bí-mật", f.msg)

    def test_agent_teams_with_adr_or_disabled_is_fine(self):
        self.settings_env(".claude/settings.json", {self.ENV: "1"})
        self.write("docs/adr/0001-teams.md", f"# ADR-0001\nBật `{self.ENV}` cho review song song.\n")
        self.assertEqual(self.orch(), [])
        self.settings_env(".claude/settings.json", {self.ENV: "0"})
        self.write("docs/adr/0001-teams.md", "# ADR-0001\nkhông nhắc\n")
        self.assertEqual(self.orch(), [])

    def test_harness_settings_mcp_all_model_and_gitignore_warn(self):
        """LOOP-HARNESS-032 (stored XT-H-021): settings dự án bật mọi MCP server hoặc ghim `model` ngoài họ của khung →
        cảnh báo (không in giá trị); `settings.local.json` có mà `.gitignore` không chặn → cảnh báo; JSON hỏng → bỏ qua."""
        self.write(".claude/settings.json", json.dumps({"enableAllProjectMcpServers": True, "model": "gpt-6.2-sol"}))
        msgs = [f.msg for f in self.orch()]
        self.assertEqual(len(msgs), 2, msgs)
        self.assertTrue(any("`enableAllProjectMcpServers: true`" in m and "LOOP-HARNESS-032" in m for m in msgs))
        self.assertTrue(any("`model` ngoài họ của khung" in m and "LOOP-ORCH-019" in m for m in msgs))
        self.assertFalse(any("gpt-6.2-sol" in m for m in msgs))
        self.write(
            ".claude/settings.json", json.dumps({"enableAllProjectMcpServers": False, "model": "claude-opus-5-5"})
        )
        self.assertEqual(self.orch(), [])
        gi = self.base / ".gitignore"
        gi.write_text("node_modules/\n", encoding="utf-8")
        self.write(".claude/settings.local.json", json.dumps({"model": "sonnet[1m]"}))
        [f] = self.orch()
        self.assertIn(".claude/settings.local.json có mà `.gitignore` không chặn", f.msg)
        gi.write_text(".autopilot/\n.claude/settings.local.json\n", encoding="utf-8")
        self.assertEqual(self.orch(), [])
        self.write(".claude/settings.local.json", "{hỏng")
        self.assertEqual(self.orch(), [])  # fail-open
        self.write(".claude/settings.local.json", json.dumps({"enableAllProjectMcpServers": "true", "model": " "}))
        self.assertEqual(self.orch(), [])  # chỉ `true` boolean và `model` có chữ mới tính
        # review #381: alias Claude Code `best`/`default`/`opusplan` không bị cảnh báo oan
        for model in ("best", "Default", "opusplan"):
            with self.subTest(model=model):
                self.write(".claude/settings.json", json.dumps({"model": model}))
                self.assertEqual(self.orch(), [])
        # dòng gitignore tương đương (glob, `/` đầu, khoảng trắng cuối) cũng chặn
        for line in ("/.claude/settings.local.json", "**/settings.local.json  ", "*.local.json"):
            with self.subTest(line=line):
                gi.write_text(line + "\n", encoding="utf-8")
                self.write(".claude/settings.local.json", "{}")
                self.assertEqual(self.orch(), [])
        # đã bị git track → cảnh báo dù .gitignore có dòng (XT-H-021: file đã commit)
        git = ["git", "-C", str(self.base), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "add", "-f", ".claude/settings.local.json"], check=True, capture_output=True)
        [f] = self.orch()
        self.assertIn("đang được git track", f.msg)
        self.assertIn("git rm --cached", f.msg)
        # AUD-HAR-178: thiếu git trên PATH → không sập, chỉ bỏ kiểm track (fail-open như `_doctor_git`)
        with unittest.mock.patch.object(xt.shutil, "which", return_value=None):
            self.assertEqual(self.orch(), [])

    def test_settings_local_gitignore_by_git_check_ignore(self):
        """AUD-HAR-179: có git thì hỏi `git check-ignore` — mọi mẫu git thật chặn (`.claude/`, `.claude/*`, `.claude/**`,
        `*.local.*`, BOM đầu file) không bị cảnh báo oan; `!` phủ định hay chỉ exclude toàn cục (máy này) → cảnh báo;
        không phải repo → None (đường lùi so dòng)."""
        git = ["git", "-C", str(self.base), "-c", "user.email=t@t", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "status", "--porcelain"], check=True, capture_output=True)  # base là repo git
        self.write(".claude/settings.local.json", "{}")
        gi = self.base / ".gitignore"
        for text in (".claude/\n", ".claude/*\n", ".claude/**\n", "*.local.*\n", "﻿.claude/settings.local.json\n"):
            with self.subTest(text=text):
                gi.write_text(text, encoding="utf-8")
                self.assertEqual(self.orch(), [])
        gi.write_text(".claude/*\n!.claude/settings.local.json\n", encoding="utf-8")
        [f] = self.orch()
        self.assertIn(".claude/settings.local.json có mà `.gitignore` không chặn", f.msg)
        gi.write_text("node_modules/\n", encoding="utf-8")
        glob_ignore = self.base.parent / "global-ignore"
        glob_ignore.write_text(".claude/\n", encoding="utf-8")
        cfg = self.base.parent / "gitconfig"
        cfg.write_text(f"[core]\n\texcludesFile = {glob_ignore}\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg)}):
            self.assertIs(xt.gitignore_blocks(self.base, xt.SETTINGS_LOCAL_REL), False)  # chỉ máy này chặn
        # exclude toàn cục mang tên `.gitignore` (vd ~/.gitignore): git in đường tuyệt đối — vẫn chỉ máy này chặn
        home = self.base.parent / "home"
        home.mkdir()
        (home / ".gitignore").write_text(".claude/settings.local.json\n", encoding="utf-8")
        cfg.write_text(f"[core]\n\texcludesFile = {home / '.gitignore'}\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(cfg)}):
            self.assertIs(xt.gitignore_blocks(self.base, xt.SETTINGS_LOCAL_REL), False)
            [f] = self.orch()
        self.assertIn("LOOP-HARNESS-032", f.msg)
        bare = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with unittest.mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(bare.parent)}):
            self.assertIsNone(xt.gitignore_blocks(bare, xt.SETTINGS_LOCAL_REL))

    def test_malformed_settings_env_fail_open(self):
        self.settings_env(".claude/settings.json", ["không phải object"])
        self.write(".claude/settings.local.json", "{hỏng")
        with unittest.mock.patch.dict(os.environ, {self.ENV: ""}):
            self.assertEqual(self.orch(), [])

    def test_third_party_agent_pinned_model_warns(self):
        self.write(".claude/agents/perf.md", "---\nname: perf\ndisallowed-tools: Bash\nmodel: opus\n---\nbody\n")
        self.write(".claude/agents/kept.md", "---\nname: kept\nmodel: 'inherit'\n---\nmodel: opus\n")
        self.write(".claude/agents/bare.md", "không có frontmatter\nmodel: opus\n")
        self.write(".claude/agents/plain.md", "---\nname: plain\n---\n")
        with unittest.mock.patch.dict(os.environ, {self.ENV: "0"}):
            [f] = self.orch()
        self.assertEqual(f.level, "warn")
        self.assertIn("perf.md (opus)", f.msg)
        self.assertIn("LOOP-ORCH-022", f.msg)
        for name in ("kept.md", "bare.md", "plain.md", "executor-deep.md", "reviewer.md"):
            self.assertNotIn(name, f.msg)  # agent của khung ghim tầng (ADR-0029) — không báo

    def test_unreadable_entries_fail_open(self):
        (self.base / ".claude" / "agents" / "weird.md").mkdir(parents=True)  # thư mục mang tên .md
        (self.base / "docs" / "adr" / "0002-dir.md").mkdir(parents=True)
        self.settings_env(".claude/settings.json", {self.ENV: "1"})
        self.write(".claude/agents/locked.md", "---\nmodel: opus\n---\n")
        real = Path.read_text

        def flaky(p: Path, *a: Any, **k: Any) -> str:
            if p.name == "locked.md":
                raise PermissionError(p)
            return real(p, *a, **k)

        with unittest.mock.patch.object(Path, "read_text", flaky):
            [f] = self.orch()  # chỉ cảnh báo Agent Teams; agent không đọc được thì bỏ qua, doctor không vỡ
        self.assertIn("LOOP-ORCH-021", f.msg)


class DoctorGuardAndClaudeVersionTest(DoctorCase):
    """LOOP-HARNESS-025 (guard chặn lệnh mẫu) và LOOP-HARNESS-026 (`claude_min_version`) — rà stored 2026-10-18."""

    def test_installed_guard_blocks_canaries(self):
        with unittest.mock.patch.object(xt, "_load_guard", wraps=xt._load_guard) as load_guard:
            self.assertEqual(xt._doctor_guard_canary(self.base), [])
        load_guard.assert_called_once_with((self.base / xt.GUARD_FILE).resolve())

    def test_permissive_guard_is_error(self):
        stub = "def bash_decision(c, r, w):\n    return {'decision': ''}\n\ndef apply_policy(o):\n    return o\n"
        (self.base / xt.GUARD_FILE).write_text(stub, encoding="utf-8")
        got = xt._doctor_guard_canary(self.base)
        self.assertEqual([(f.code, f.level) for f in got], [("hooks", "error")])
        self.assertIn("KHÔNG chặn lệnh nguy hiểm mẫu", got[0].msg)

    def test_canary_uses_project_guard_only(self):
        # xt.py của bản cài khác (guard thật) không được che guard dự án cho qua mọi lệnh (review #119).
        stub = "def bash_decision(c, r, w):\n    return {'decision': ''}\n\ndef apply_policy(o):\n    return o\n"
        (self.base / xt.GUARD_FILE).write_text(stub, encoding="utf-8")
        real = ROOT / xt.GUARD_FILE
        with unittest.mock.patch.object(xt, "guard_paths", lambda b: [b / xt.GUARD_FILE, real]):
            self.assertEqual(len(xt._doctor_guard_canary(self.base)), 1)
            self.assertTrue(xt.guard_block("git push --force origin main", self.base))  # chốt chặn vẫn dùng cả hai

    def test_no_guard_left_to_hook_checks(self):
        (self.base / xt.GUARD_FILE).write_text("def x(:\n", encoding="utf-8")  # lỗi cú pháp: phần hook báo
        self.assertEqual(xt._doctor_guard_canary(self.base), [])
        (self.base / xt.GUARD_FILE).unlink()
        self.assertEqual(xt._doctor_guard_canary(self.base), [])

    def test_env_patch_restores(self):
        with unittest.mock.patch.dict(os.environ, {"XT_GUARD_POLICY": "strict"}):
            with xt._env_patch("XT_GUARD_POLICY", ""):
                self.assertEqual(os.environ["XT_GUARD_POLICY"], "")
            self.assertEqual(os.environ["XT_GUARD_POLICY"], "strict")
        os.environ.pop("XT_TMP_KEY", None)
        with xt._env_patch("XT_TMP_KEY", "1"):
            self.assertEqual(os.environ["XT_TMP_KEY"], "1")
        self.assertNotIn("XT_TMP_KEY", os.environ)

    def test_claude_version_parse(self):
        ok = subprocess.CompletedProcess([], 0, stdout="2.1.302 (Claude Code)\n", stderr="")
        with unittest.mock.patch.object(xt.shutil, "which", return_value="/bin/claude"):
            with unittest.mock.patch.object(xt.subprocess, "run", return_value=ok):
                self.assertEqual(xt._claude_version(), (2, 1, 302))
            bad = subprocess.CompletedProcess([], 0, stdout="?", stderr="")
            with unittest.mock.patch.object(xt.subprocess, "run", return_value=bad):
                self.assertIsNone(xt._claude_version())
            with unittest.mock.patch.object(xt.subprocess, "run", side_effect=OSError):
                self.assertIsNone(xt._claude_version())
        with unittest.mock.patch.object(xt.shutil, "which", return_value=None):
            self.assertIsNone(xt._claude_version())

    def test_claude_min_version(self):
        self.assertEqual(xt._doctor_claude_version(self.base), [])  # không khai khoá → không kiểm
        self.write("xt.yaml", "test: pytest\nclaude_min_version: 2.1.200\n")
        with unittest.mock.patch.object(xt, "_claude_version", return_value=(2, 1, 150)):
            got = xt._doctor_claude_version(self.base)
        self.assertEqual([(f.code, f.level) for f in got], [("runtime", "warn")])
        self.assertIn("requiredMinimumVersion", got[0].msg)
        for have in ((2, 1, 200), None):
            with unittest.mock.patch.object(xt, "_claude_version", return_value=have):
                self.assertEqual(xt._doctor_claude_version(self.base), [])


class DoctorDriftTest(DoctorCase):
    """`doctor --drift --json` (T-1518, AUTO-06): manifest.json so với bản cài và tag mới nhất, không gọi mạng thật."""

    def drift(self, *args: str) -> tuple[int, dict]:
        with unittest.mock.patch.object(xt, "latest_framework_tag", side_effect=AssertionError("không được gọi mạng")):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = xt.main(["--framework", str(self.fw), "doctor", "--drift", "--json", *args])
        return rc, json.loads(out.getvalue())

    def subjects(self, doc: dict, state: str) -> list[str]:
        return [d["subject"] for d in doc["drift"] if d["state"] == state]

    def test_doctor_drift_clean_install(self):
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, doc["ok"], doc["drift"]), (0, True, []))
        self.assertTrue(doc["manifest"])
        self.assertEqual((doc["installed"], doc["latest"]), ("test", "0.0.1"))

    def test_doctor_drift_file_missing_and_modified(self):
        files = json.loads((self.base / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))["files"]
        gone, edited = sorted(files)[:2]
        (self.base / gone).unlink()
        (self.base / edited).write_text("# tuỳ chỉnh\n", encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subjects(doc, "missing"), [gone])
        self.assertEqual(self.subjects(doc, "modified"), [edited])

    def test_doctor_drift_root_files_modified_is_silent(self):
        """T-1732: file gốc (AGENTS/CLAUDE/PROGRESS/xt.yaml) có hash trong manifest nhưng dự án sửa là chuyện thường —
        không `modified`; vẫn báo `missing` khi mất file."""
        mf = self.base / ".xtemplates" / "manifest.json"
        doc = json.loads(mf.read_text(encoding="utf-8"))
        doc["files"]["AGENTS.md"] = "0" * 64
        doc["files"]["xt.yaml"] = "0" * 64
        mf.write_text(json.dumps(doc), encoding="utf-8")
        (self.base / "xt.yaml").write_text("lint: x\n", encoding="utf-8")
        rc, d = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, d["ok"]), (0, True))
        self.assertEqual(self.subjects(d, "modified"), [])
        (self.base / "xt.yaml").unlink()
        self.assertEqual(self.subjects(self.drift("--latest", "v0.0.1")[1], "missing"), ["xt.yaml"])

    def test_doctor_drift_manifest_sha256_and_legacy_hex(self):
        """T-1743: manifest dạng mới (`sha256:<hex>`, install.py) không làm `--drift` báo `modified` oan; manifest cũ hex
        trần vẫn đọc được; lệch thật vẫn báo ở cả hai dạng; giá trị không phải chuỗi → `modified`, không lỗi. Cùng luật
        với `install.manifest_hash`."""
        mf = self.base / ".xtemplates" / "manifest.json"
        doc = json.loads(mf.read_text(encoding="utf-8"))
        self.assertEqual([v for v in doc["files"].values() if not v.startswith("sha256:")], [])
        rc, d = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, d["drift"]), (0, []))
        legacy = {**doc, "files": {rel: install.manifest_hash(v) for rel, v in doc["files"].items()}}
        mf.write_text(json.dumps(legacy), encoding="utf-8")
        rc, d = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, d["drift"]), (0, []))
        rel = ".claude/hooks/stop-guard.sh"
        (self.base / rel).write_text("# tuỳ chỉnh\n", encoding="utf-8")
        for form in (doc, legacy):
            mf.write_text(json.dumps(form), encoding="utf-8")
            rc, d = self.drift("--latest", "v0.0.1")
            self.assertEqual((rc, d["ok"], self.subjects(d, "modified")), (0, True, [rel]))
        (self.base / rel).write_bytes((ROOT / rel).read_bytes())
        for value in (5, None, ["x"]):
            with self.subTest(value=value):
                mf.write_text(json.dumps({**legacy, "files": {**legacy["files"], rel: value}}), encoding="utf-8")
                self.assertEqual(self.subjects(self.drift("--latest", "v0.0.1")[1], "modified"), [rel])
        h = install.sha256(b"x")
        for value in (h, install.hash_label(h), ""):
            self.assertEqual(xt._manifest_hex(value), install.manifest_hash(value))
        self.assertIsNone(xt._manifest_hex(None))

    def test_doctor_drift_modified_only_is_ok(self):
        files = json.loads((self.base / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))["files"]
        edited = sorted(files)[0]
        (self.base / edited).write_text("# tuỳ chỉnh\n", encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, doc["ok"]), (0, True))
        self.assertEqual(self.subjects(doc, "modified"), [edited])

    def test_doctor_drift_permission_missing(self):
        sp = self.base / ".claude" / "settings.json"
        settings = json.loads(sp.read_text(encoding="utf-8"))
        dropped = settings["permissions"]["deny"].pop(0)
        sp.write_text(json.dumps(settings), encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subjects(doc, "missing"), [f"deny:{dropped}"])

    def test_review173_drift_allow_removed_is_modified(self):
        """PR #173: gỡ rule `allow` của khung là siết quyền — `modified`, không làm `ok` đỏ; thiếu `allow: Bash` thì đỏ."""
        sp = self.base / ".claude" / "settings.json"
        settings = json.loads(sp.read_text(encoding="utf-8"))
        settings["permissions"]["allow"] = [r for r in settings["permissions"]["allow"] if r in ("Bash", "Read")]
        sp.write_text(json.dumps(settings), encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, doc["ok"], self.subjects(doc, "missing")), (0, True, []))
        self.assertIn("allow:Edit", self.subjects(doc, "modified"))
        settings["permissions"]["allow"] = ["Read"]
        sp.write_text(json.dumps(settings), encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, self.subjects(doc, "missing")), (1, ["allow:Bash"]))

    def test_review173_drift_files_bad_paths_not_read(self):
        """PR #173: manifest trỏ đường tuyệt đối / `..` / không phải file thường → báo lệch, không đọc; băm theo luồng."""
        mp = self.base / ".xtemplates" / "manifest.json"
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        outside = self.tmp / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        (self.base / "adir").mkdir()
        os.symlink(outside, self.base / "alink")
        os.mkfifo(self.base / "afifo")
        bad = {str(outside): "0", "../outside.txt": "0", "adir": "0", "alink": "0", "afifo": "0", "": "0"}
        manifest["files"] = {**manifest["files"], **bad}
        mp.write_text(json.dumps(manifest), encoding="utf-8")
        with unittest.mock.patch.object(Path, "read_bytes", side_effect=AssertionError("không đọc cả file")):
            rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(self.subjects(doc, "invalid")), sorted(bad))
        self.assertEqual(self.subjects(doc, "modified"), [])

    def test_review173b_drift_mid_symlink_escape_not_read(self):
        """Review delta PR #173: manifest trỏ qua symlink ở thành phần GIỮA (`d/out -> ngoài`, `d/out/h`) → `invalid`,
        không băm file ngoài dự án."""
        mp = self.base / ".xtemplates" / "manifest.json"
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        outside = self.tmp / "ngoai"
        outside.mkdir()
        (outside / "h").write_text("x", encoding="utf-8")
        (self.base / "d").mkdir()
        os.symlink(outside, self.base / "d" / "out")
        manifest["files"] = {**manifest["files"], "d/out/h": "0"}
        mp.write_text(json.dumps(manifest), encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subjects(doc, "invalid"), ["d/out/h"])  # trước khi sửa: băm file ngoài → `modified`
        self.assertNotIn("d/out/h", self.subjects(doc, "modified"))

    def test_doctor_drift_settings_unreadable_lists_all_rules(self):
        (self.base / ".claude" / "settings.json").write_text("{", encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertTrue(all(d["kind"] == "permission" for d in doc["drift"]))
        sp = self.base / ".claude" / "settings.json"
        sp.write_text(json.dumps({"permissions": {"allow": "x", "deny": None}}), encoding="utf-8")
        self.assertEqual(self.drift("--latest", "v0.0.1")[0], 1)

    def test_doctor_drift_docs_missing(self):
        (self.base / "CLAUDE.md").unlink()
        shutil.rmtree(self.base / ".xtemplates" / "framework")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(rc, 1)
        self.assertEqual(self.subjects(doc, "missing"), ["CLAUDE.md", ".xtemplates/framework"])

    def test_doctor_drift_manifest_missing_or_malformed(self):
        mp = self.base / ".xtemplates" / "manifest.json"
        mp.write_text("[]", encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual(
            (rc, doc["manifest"], self.subjects(doc, "missing")), (1, False, [".xtemplates/manifest.json"])
        )
        mp.write_text(json.dumps({"files": [], "rules": "x"}), encoding="utf-8")
        rc, doc = self.drift("--latest", "v0.0.1")
        self.assertEqual((rc, doc["manifest"], doc["drift"]), (0, True, []))

    def test_doctor_drift_version_outdated_and_failopen(self):
        (self.base / ".xtemplates" / "VERSION").write_text("3.9.0\n", encoding="utf-8")
        rc, doc = self.drift("--latest", "v3.10.0")
        self.assertEqual((rc, doc["installed"], doc["latest"]), (1, "3.9.0", "3.10.0"))
        self.assertEqual(self.subjects(doc, "outdated"), ["3.9.0"])
        for latest in ("v3.9.0", "v3.8.0"):  # bằng hoặc mới hơn tag → không lệch
            self.assertEqual(self.drift("--latest", latest)[0], 0)
        # T-1718: nhãn cài mặc định của install.py có SHA — `fullmatch` từng làm drift không bao giờ báo bản cũ.
        (self.base / ".xtemplates" / "VERSION").write_text("3.10.0 (da64110)\n", encoding="utf-8")
        rc, doc = self.drift("--latest", "v3.11.0")
        self.assertEqual(
            (rc, doc["installed"], self.subjects(doc, "outdated")), (1, "3.10.0 (da64110)", ["3.10.0 (da64110)"])
        )
        self.assertEqual(self.drift("--latest", "v3.10.0")[0], 0)
        (self.base / ".xtemplates" / "VERSION").write_text("3.9.0-rc1\n", encoding="utf-8")
        self.assertEqual(self.drift("--latest", "v3.9.0")[0], 1)  # rc < bản chính
        for bad in ("không-phải-tag", "", "v3.9", "3.9.0x"):  # tag sai dạng → lỗi dùng lệnh, không lặng lẽ bỏ qua
            with self.subTest(bad=bad):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = xt.main(["--framework", str(self.fw), "doctor", "--drift", "--json", "--latest", bad])
                self.assertEqual((rc, out.getvalue()), (2, ""))
                self.assertIn("không phải tag vX.Y.Z", err.getvalue())
        self.assertEqual(xt._drift_version(self.base, "không-phải-tag")[1:], (None, []))  # hàm: tag lạ → không kết luận
        (self.base / ".xtemplates" / "VERSION").write_text("nhãn-lạ", encoding="utf-8")
        self.assertEqual(self.drift("--latest", "v9.9.9")[0], 0)
        (self.base / ".xtemplates" / "VERSION").unlink()
        rc, doc = self.drift("--latest", "v9.9.9")
        self.assertEqual((rc, doc["installed"]), (0, None))

    def test_doctor_drift_latest_from_gh_when_not_given(self):
        (self.base / ".xtemplates" / "VERSION").write_text("3.9.0", encoding="utf-8")
        out = io.StringIO()
        with (
            unittest.mock.patch.object(xt, "latest_framework_tag", return_value=(4, 0, 0)),
            redirect_stdout(out),
        ):
            rc = xt.main(["--framework", str(self.fw), "doctor", "--drift", "--json"])
        self.assertEqual((rc, json.loads(out.getvalue())["latest"]), (1, "4.0.0"))
        with unittest.mock.patch.object(xt, "latest_framework_tag", return_value=None):
            rc, _, _ = self.run_doctor("--drift")
        self.assertEqual(rc, 0)  # không biết tag → fail-open

    def test_doctor_drift_text_output(self):
        files = json.loads((self.base / ".xtemplates" / "manifest.json").read_text(encoding="utf-8"))["files"]
        (self.base / sorted(files)[0]).write_text("x", encoding="utf-8")
        with unittest.mock.patch.object(xt, "latest_framework_tag", return_value=None):
            rc, out, _ = self.run_doctor("--drift")
        self.assertEqual(rc, 0)
        self.assertIn("[file/modified]", out)
        self.assertIn("✓ không lệch đáng kể", out)
        (self.base / "AGENTS.md").unlink()
        with unittest.mock.patch.object(xt, "latest_framework_tag", return_value=None):
            rc, out, _ = self.run_doctor("--drift")
        self.assertEqual(rc, 1)
        self.assertIn("[doc/missing]", out)
        self.assertIn("✗ có lệch", out)

    def test_doctor_drift_hook_events_task_completed_subagent_stop(self):
        self.assertEqual(xt.DOCTOR_HOOK_EVENTS["TaskCompleted"], "warn")
        self.assertEqual(xt.DOCTOR_HOOK_EVENTS["SubagentStop"], "warn")
        sp = self.base / ".claude" / "settings.json"
        settings = json.loads(sp.read_text(encoding="utf-8"))
        self.assertEqual(xt.DOCTOR_HOOK_EVENTS["PostToolUseFailure"], "warn")  # T-1822
        del (
            settings["hooks"]["TaskCompleted"],
            settings["hooks"]["SubagentStop"],
            settings["hooks"]["PostToolUseFailure"],
        )
        sp.write_text(json.dumps(settings), encoding="utf-8")
        msgs = [f.msg for f in self.findings(deep=False) if f.code == "hooks" and f.level == "warn"]
        self.assertEqual(len(msgs), 3)
        for ev in ("TaskCompleted", "SubagentStop", "PostToolUseFailure"):
            self.assertTrue(any(ev in m for m in msgs), ev)


class DoctorHookSiblingTest(unittest.TestCase):
    """File nạp cạnh hook (`$(dirname "$0")/<đường dẫn>`) — ca port từ `tests/xt-doctor.test.ts` của xboss (#664)."""

    PRINT, BROKEN_PY, BROKEN_SH = 'print("hook")\n', "def guard(:\n", "#!/usr/bin/env bash\nif then\n"
    SIBLINGS = {
        "entry.sh": '#!/usr/bin/env bash\n. "$(dirname "$0")/_lib.sh"\npython3 "$(dirname "$0")/guard.py"\n',
        "_lib.sh": '#!/usr/bin/env bash\nprintf "%s" "hook"\n',
        "guard.py": PRINT,
    }

    def run_doctor(self, files: dict[str, str], dirs: tuple[str, ...] = (), *, deep: bool = True) -> list[xt.Finding]:
        with tempfile.TemporaryDirectory() as tmp:
            hooks = Path(tmp) / ".claude" / "hooks"
            hooks.mkdir(parents=True)
            for d in dirs:
                (hooks / d).mkdir(parents=True)
            for name, body in files.items():
                (hooks / name).parent.mkdir(parents=True, exist_ok=True)
                (hooks / name).write_text(body, encoding="utf-8")
            settings = {"PreToolUse": [{"hooks": [{"type": "command", "command": "bash .claude/hooks/entry.sh"}]}]}
            return xt._doctor_hook_files(Path(tmp), settings, deep=deep)

    def assert_error(self, found: list[xt.Finding], name: str, text: str) -> None:
        self.assertEqual(len(found), 1, found)
        self.assertEqual((found[0].code, found[0].level), ("hooks", "error"))
        self.assertIn(f".claude/hooks/{name}", found[0].msg)
        self.assertIn(text, found[0].msg)

    def hook(self, path: str) -> str:
        return f'#!/usr/bin/env bash\npython3 "$(dirname "$0")/{path}"\n'

    def test_root_made_of_dots_is_not_a_sibling(self):
        for line in (
            '"$(dirname "$0")/."',
            '"${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}"',
            '"$(dirname "$0")//.//..///.."',
        ):
            with self.subTest(line=line):
                self.assertEqual(self.run_doctor({"entry.sh": f"#!/usr/bin/env bash\nROOT={line}\n"}), [])

    def test_lib_and_guard_present_missing_or_broken(self):
        self.assertEqual(self.run_doctor(self.SIBLINGS), [])
        for name, broken in (("_lib.sh", self.BROKEN_SH), ("guard.py", self.BROKEN_PY)):
            with self.subTest(name=name):
                files = {k: v for k, v in self.SIBLINGS.items() if k != name}
                self.assert_error(self.run_doctor(files), name, "file không có")
                self.assert_error(self.run_doctor({**self.SIBLINGS, name: broken}), name, "lỗi cú pháp")

    def test_empty_required_hook_is_reported_without_running_it(self):
        for deep in (False, True):
            for name in ("entry.sh", "_lib.sh", "guard.py"):
                with self.subTest(name=name, deep=deep):
                    self.assert_error(self.run_doctor({**self.SIBLINGS, name: ""}, deep=deep), name, "file rỗng")

    def test_shorter_hook_prefix_reports_the_proposed_template(self):
        for deep in (False, True):
            with self.subTest(deep=deep):
                found = self.run_doctor(
                    {
                        **self.SIBLINGS,
                        "guard.py": "# fixture\n",
                        "guard.py.xtemplates-new": "# fixture\n" + self.PRINT,
                    },
                    deep=deep,
                )
                self.assertEqual([(item.code, item.level) for item in found], [("hooks", "warn")])
                self.assertIn("guard.py.xtemplates-new", found[0].msg)
        kept = self.run_doctor(
            {
                **self.SIBLINGS,
                "guard.py": "# own\n",
                "guard.py.xtemplates-new": "# fixture\n" + self.PRINT,
            }
        )
        self.assertEqual(kept, [])

    def test_hidden_and_path_siblings(self):
        cases = [
            (".guard.py", ".guard.py"),
            ("./guard.py", "guard.py"),
            (".//guard.py", "guard.py"),
            ("/guard.py", "guard.py"),
            ("nested/guard.py", "nested/guard.py"),
            ("nested//guard.py", "nested/guard.py"),
            ("../guard.py", "../guard.py"),
        ]
        for path, file in cases:
            with self.subTest(path=path):
                self.assertEqual(self.run_doctor({"entry.sh": self.hook(path), file: self.PRINT}), [])
                self.assert_error(self.run_doctor({"entry.sh": self.hook(path)}), path, "file không có")
                found = self.run_doctor({"entry.sh": self.hook(path), file: self.BROKEN_PY})
                self.assert_error(found, path, "lỗi cú pháp")

    def test_trailing_slash_is_not_the_file(self):
        for path in ("guard.py/", "guard.py/."):
            with self.subTest(path=path):
                found = self.run_doctor({"entry.sh": self.hook(path), "guard.py": self.PRINT})
                self.assert_error(found, path, "file không có")

    def test_parent_hops_need_real_intermediate_dirs(self):
        found = self.run_doctor({"entry.sh": self.hook("missing/../guard.py"), "guard.py": self.PRINT})
        self.assert_error(found, "missing/../guard.py", "file không có")
        ok = {"entry.sh": self.hook("nested/../guard.py"), "guard.py": self.PRINT}
        self.assertEqual(self.run_doctor(ok, ("nested",)), [])
        broken = {"entry.sh": self.hook("nested/../guard.py"), "guard.py": self.BROKEN_PY}
        self.assert_error(self.run_doctor(broken, ("nested",)), "nested/../guard.py", "lỗi cú pháp")
        self.assert_error(self.run_doctor({"entry.sh": self.hook("missing/..")}), "missing/..", "file không có")

    def test_direct_settings_hook_missing_or_broken(self):
        self.assert_error(self.run_doctor({}), "entry.sh", "file không có")
        self.assert_error(self.run_doctor({"entry.sh": self.BROKEN_SH}), "entry.sh", "lỗi cú pháp")


if __name__ == "__main__":
    unittest.main()
