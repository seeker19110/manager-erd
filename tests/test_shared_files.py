"""T-3852 (F-132, SPEC-factory-parallel §2.1, §2.2): file nhiều PR cùng chạm.

Worktree song song ĐÃ ĐĂNG KÝ không sửa PLAN, PROGRESS, sổ quyết định/audit, sổ do lệnh ghi (S-407) và không chạy lệnh
ghi sổ (S-412, exit 2); "xong" trong worktree là bằng chứng xanh, không phải dấu tick (S-403); tick ở nhánh chính sau
merge bằng Gate (S-420). `files:` của tập được giao đọc từ PLAN ở commit `base` — worktree không tự nới được
(AUD-HAR-685). CHANGELOG: mảnh `changelog.d/` được `changelog-check` kiểm, `changelog compile` gộp vào `[Unreleased]`
rồi xoá mảnh (S-408). Khớp phạm vi: tên có `[]` so chữ trước glob, `**` khớp 0…n đoạn, `base` phải là SHA commit
(AUD-HAR-687).
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_parallel_scope as ps

xt, PAR, PLAN_REL, write, git = ps.xt, ps.PAR, ps.PLAN_REL, ps.write, ps.git
ROOT = ps.ROOT


def run_main(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = xt.main(list(argv))
    return code, out.getvalue()


class LedgerTest(ps.Repo):
    """S-407 và AUD-HAR-685: worktree song song chạm PLAN hay sổ sách → đỏ, nêu file và §2.2."""

    def test_s407_progress_and_ledgers_are_red(self) -> None:
        """S-407: sửa PROGRESS.md, sổ quyết định, sổ audit, sổ lệnh ghi, CHANGELOG.md → đỏ, lý do nêu file và §2.2."""
        for rel in (
            "PROGRESS.md",
            "docs/autopilot/DECISIONS.md",
            "docs/ops/AUDIT-STATUS.md",
            "docs/autopilot/DECISIONS-2026-11.md",
            "docs/ops/DEPLOYS.json",
            "BLUEPRINT.md",
            "CHANGELOG.md",
        ):
            with self.subTest(rel=rel):
                wt = self.worktree("lat-" + rel.replace("/", "-").replace(".", "-").lower(), ["T-001"])
                write(wt / rel, "ghi tay\n")
                code, out, ev = self.record(wt)
                self.assertNotEqual(code, 0)
                self.assertNotEqual(ev["exit_code"], 0)
                self.assertIn(rel, out)
                self.assertIn("§2.2", ev["output_tail"])

    def test_s407_plan_tick_is_red(self) -> None:
        """S-407: tick một dòng task ở PLAN trong worktree song song → đỏ dù mọi file khác trong phạm vi."""
        wt = self.worktree("lat-a", ["T-001"])
        plan = wt / PLAN_REL
        plan.write_text(plan.read_text(encoding="utf-8").replace("- [ ] `T-001`", "- [x] `T-001`"), encoding="utf-8")
        write(wt / "src" / "a" / "y", "ok\n")
        code, out, _ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn(PLAN_REL, out)
        self.assertIn("§2.2", out)

    def test_aud_har_685_plan_edit_does_not_widen_scope(self) -> None:
        """AUD-HAR-685 (test tái hiện của reviewer): sửa dòng task thành `(files: .)` rồi ghi ngoài phạm vi → vẫn đỏ;
        `files:` đọc từ PLAN ở `base`, không từ PLAN của worktree."""
        wt = self.worktree("lat-a", ["T-001"])
        plan = wt / PLAN_REL
        plan.write_text(plan.read_text(encoding="utf-8").replace("(files: src/a/)", "(files: .)"), encoding="utf-8")
        write(wt / "src" / "b" / "x.ts", "lọt\n")
        code, out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn("src/b/x.ts", ev["scope_outside"])
        self.assertIn("ngoài phạm vi", out)
        git(wt, "commit", "-qam", "tự nới")  # commit sửa PLAN trong worktree cũng không đổi nguồn đọc
        code, _out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn("src/b/x.ts", ev["scope_outside"])

    def test_ledger_red_even_inside_declared_scope(self) -> None:
        """Task khai `files: .` ở `base`: sổ sách vẫn đỏ (sổ không thuộc phạm vi nào); file mã thì xanh."""
        self.set_base_plan("- [ ] `T-001` cả repo (files: .) — Gate: `true`\n")
        wt = self.worktree("lat-a", ["T-001"])
        write(wt / "src" / "b" / "y", "ok\n")
        self.assertEqual(self.record(wt)[0], 0)
        write(wt / "docs" / "autopilot" / "DECISIONS.md", "D-1\n")
        code, out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertEqual(ev["scope_outside"], [])
        self.assertIn("docs/autopilot/DECISIONS.md", out)

    def test_plan_missing_at_base_is_red(self) -> None:
        """PLAN không có ở commit `base` (đường PLAN của vòng đổi sau khi giao) → không biết phạm vi → đỏ."""
        wt = self.worktree("lat-a", ["T-001"])
        st = xt.read_state(self.main) or {}
        xt.write_state({**st, "plan": "docs/autopilot/PLAN-moi.md"}, self.main)
        code, out, _ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn("không đọc được PLAN-moi.md ở điểm rẽ nhánh", out)

    def test_sequential_tree_may_write_ledgers(self) -> None:
        """Cây tuần tự (cây chính, worktree không đăng ký): sổ sách là việc của chính phiên đó — không đỏ, PLAN được tick."""
        write(self.main / "PROGRESS.md", "bàn giao\n")
        write(self.main / "src" / "a" / "y", "ok\n")
        code, _out, ev = self.record(self.main)
        self.assertEqual((code, ev["scope_outside"]), (0, ["PROGRESS.md"]))
        self.assertIn("- [x] `T-001`", (self.main / PLAN_REL).read_text(encoding="utf-8"))
        wt = self.worktree("agent-x")
        write(wt / "PROGRESS.md", "bàn giao\n")
        self.assertEqual(self.record(wt)[0], 0)

    def test_two_worktrees_one_touches_ledger_concurrently(self) -> None:
        """Ca đồng thời: hai worktree đăng ký `loop record` cùng lúc; bên chạm PROGRESS.md đỏ, bên kia xanh."""
        wa, wb = self.worktree("lat-a", ["T-001"]), self.worktree("lat-c", ["T-003"])
        write(wa / "src" / "a" / "y", "ok\n")
        write(wb / "src" / "c" / "y", "ok\n")
        write(wb / "PROGRESS.md", "ghi tay\n")
        xt_py = str(ROOT / "scripts" / "xt.py")
        procs = [
            subprocess.Popen(
                [sys.executable, xt_py, "loop", "record", "--task", task, "--", "sleep 0.3"],
                cwd=root,
                env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.main)},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            for root, task in ((wa, "T-001"), (wb, "T-003"))
        ]
        codes = [p.wait(timeout=60) for p in procs]
        self.assertEqual(codes[0], 0)
        self.assertNotEqual(codes[1], 0)

    def set_base_plan(self, text: str) -> None:
        write(self.main / PLAN_REL, text)
        git(self.main, "commit", "-qam", "plan")
        self.base_sha = git(self.main, "rev-parse", "HEAD")


class BaseShaTest(ps.Repo):
    """AUD-HAR-687: `base` của mục đăng ký phải là SHA commit — không chèn được tuỳ chọn git."""

    def test_option_like_base_is_red_and_not_run(self) -> None:
        """`base` dạng tuỳ chọn git (`--output=…`) → đỏ, git không nhận nó làm tuỳ chọn (file không được tạo)."""
        target = self.tmp / "pwned"
        wt = self.worktree("lat-a", ["T-001"], base=f"--output={target}")
        code, out, _ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn("không phải SHA commit", out)
        self.assertFalse(target.exists())

    def test_diff_failure_is_red(self) -> None:
        """`base` là commit thật nhưng `git diff` lỗi (đĩa, khoá) → đỏ, không lặng lẽ cho xanh."""
        wt = self.worktree("lat-a", ["T-001"])
        real = xt._git

        def flaky(cwd: Path, *args: str, **kw: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 128, "", "lỗi") if args[0] == "diff" else real(cwd, *args, **kw)

        with unittest.mock.patch.object(xt, "_git", side_effect=flaky):
            found = PAR.record_scope(xt, wt, xt.read_state(wt) or {}, "T-001")
        assert found is not None
        self.assertIn("không đọc được diff", found["red"])

    def test_tree_sha_is_not_a_commit(self) -> None:
        """SHA đúng dạng nhưng là tree/blob, hay ref tên → đỏ."""
        for base in (git(self.main, "rev-parse", "HEAD^{tree}"), "HEAD", "main"):
            with self.subTest(base=base):
                wt = self.worktree("lat-" + base.lower()[:6].replace("^", ""), ["T-001"], base=base)
                code, out, _ev = self.record(wt)
                self.assertNotEqual(code, 0)
                self.assertIn("không phải SHA commit", out)


class DoneByEvidenceTest(ps.Repo):
    """S-403: trong worktree, task được giao có bằng chứng xanh coi như đã đóng; PLAN không bị tick."""

    plan = """\
    ### Lát
    - [ ] `T-001` a (files: src/a/) — Gate: `true`
    - [ ] `T-002` b (sau: T-001; files: src/b/) — Gate: `true`
    """

    def code(self, root: Path, task: str = "T-002", cmd: str = "true") -> int:
        """Mã thoát của `loop record` khi có thể không ghi bằng chứng (phụ thuộc `sau:` còn mở → exit 2)."""
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return xt.loop_record(task, [cmd], root)

    def status(self, root: Path) -> dict:
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(root)}):
            code, out = run_main("loop", "status", "--json")
        self.assertEqual(code, 0)
        return json.loads(out)

    def test_s403_slice_without_tick(self) -> None:
        """S-403: T-A xanh, PLAN chưa tick → T-B (sau: T-A) ghi được với diff gồm file của cả hai; status sang bước kế."""
        wt = self.worktree("lat-ab", ["T-001", "T-002"])
        write(wt / "src" / "a" / "y", "a\n")
        code, out, ev = self.record(wt)
        self.assertEqual(code, 0, out)
        self.assertNotIn("đã tick", out)
        self.assertIn("- [ ] `T-001`", (wt / PLAN_REL).read_text(encoding="utf-8"))
        self.assertEqual(self.status(wt)["task"], "T-002")
        write(wt / "src" / "b" / "y", "b\n")
        code, out, ev = self.record(wt, "T-002")
        self.assertEqual((code, ev["scope_outside"]), (0, []), out)
        self.assertNotIn(self.status(wt).get("task"), ("T-001", "T-002"))
        self.assertEqual(git(wt, "status", "--porcelain", "--", PLAN_REL), "")

    def test_red_or_foreign_evidence_does_not_close(self) -> None:
        """Bằng chứng đỏ, của cây khác (thiếu `worktree`), lệnh khác Gate hay task ngoài `assigned` → chưa đóng."""
        wt = self.worktree("lat-ab", ["T-001", "T-002"])
        self.record(wt, cmd="exit 1")
        self.assertEqual(self.code(wt), 2)
        ev_path = wt / ".autopilot" / "evidence" / "T-001.json"
        self.record(wt)
        ev = json.loads(ev_path.read_text(encoding="utf-8"))
        for broken in (
            {**ev, "worktree": "/khác"},
            {**ev, "cmd": "echo khác"},
            {k: v for k, v in ev.items() if k != "cmd"},
        ):
            with self.subTest(broken=broken.get("worktree"), cmd=broken.get("cmd")):
                ev_path.write_text(json.dumps(broken), encoding="utf-8")
                self.assertEqual(self.code(wt), 2)
        only_b = self.worktree("lat-b", ["T-002"])  # bằng chứng xanh của T-001 trong cây không được giao T-001
        key = str(Path(git(only_b, "rev-parse", "--absolute-git-dir")).resolve())
        (only_b / ".autopilot" / "evidence").mkdir(parents=True, exist_ok=True)
        (only_b / ".autopilot" / "evidence" / "T-001.json").write_text(json.dumps({**ev, "worktree": key}), "utf-8")
        self.assertEqual(self.code(only_b), 2)

    def test_task_list_unchanged_outside_registered_worktree(self) -> None:
        """Cây chính và PLAN rỗng: danh sách task giữ nguyên (không gọi git thừa)."""
        st = xt.read_state(self.main) or {}
        self.assertEqual([t["state"] for t in xt._plan_tasks(self.main, st)], [" ", " "])
        self.assertEqual(PAR.overlay(xt, self.main, []), [])
        wt = self.worktree("agent-x")
        self.assertEqual([t["state"] for t in xt._plan_tasks(wt, st)], [" ", " "])
        with unittest.mock.patch.object(xt, "_git", side_effect=FileNotFoundError("git")):
            self.assertEqual([t["state"] for t in xt._plan_tasks(wt, st)], [" ", " "])

    def test_s420_tick_after_merge_on_main(self) -> None:
        """S-420: sau merge, phiên điều phối `loop record` ở nhánh chính → tick khi Gate xanh; Gate đỏ → không tick."""
        wt = self.worktree("lat-ab", ["T-001", "T-002"])
        write(wt / "src" / "a" / "y", "a\n")
        self.assertEqual(self.record(wt)[0], 0)
        git(wt, "add", "-A")
        git(wt, "commit", "-qm", "lát")
        git(self.main, "merge", "-q", "--ff-only", "lat-ab")
        code, _out, _ev = self.record(self.main, cmd="exit 1")
        self.assertEqual(code, 1)
        self.assertIn("- [ ] `T-001`", (self.main / PLAN_REL).read_text(encoding="utf-8"))
        code, out, _ev = self.record(self.main)
        self.assertEqual(code, 0)
        self.assertIn("- [x] `T-001`", (self.main / PLAN_REL).read_text(encoding="utf-8"))


class LedgerCommandTest(ps.Repo):
    """S-412 (phần lệnh ghi sổ): trong worktree song song lệnh ghi sổ exit 2; ở cây khác không bị chặn bởi luật này."""

    COMMANDS = (
        ("stage", "submit", "--evidence", "x"),
        ("stage", "init"),
        ("acceptance", "lock", "--spec", "s.md", "--author", "a"),
        ("deploy", "run", "--env", "dev"),
        ("deploy", "rollback", "--env", "dev"),
        (
            "loop",
            "decide",
            "--question",
            "q",
            "--option",
            "a",
            "--option",
            "b",
            "--choice",
            "1",
            "--why",
            "w",
            "--revert",
            "r",
        ),
        ("changelog", "compile"),
    )

    def test_s412_ledger_commands_exit_2_in_registered_worktree(self) -> None:
        wt = self.worktree("lat-a", ["T-001"])
        before = git(wt, "status", "--porcelain")
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(wt)}):
            for argv in self.COMMANDS:
                with self.subTest(argv=argv):
                    code, out = run_main(*argv)
                    self.assertEqual(code, 2, out)
                    self.assertIn("S-412", out)
            code, out = run_main("stage", "status")  # chỉ đọc → không bị luật này chặn
            self.assertNotIn("S-412", out)
        self.assertEqual(git(wt, "status", "--porcelain"), before)

    def test_allowed_outside_registered_worktree(self) -> None:
        """Ca được phép: cùng lệnh ở cây chính và worktree không đăng ký → luật S-412 không chặn."""
        parser = xt.build_parser()
        wt = self.worktree("agent-x")
        for root in (self.main, wt):
            with unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(root)}):
                for argv in self.COMMANDS:
                    with self.subTest(root=root.name, argv=argv):
                        self.assertEqual(PAR.refused(xt, parser.parse_args(list(argv))), 0)
        self.assertEqual(PAR.refused(xt, argparse.Namespace(cmd="validate")), 0)
        plain = self.tmp / "plain"
        plain.mkdir()
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(plain)}):
            self.assertEqual(PAR.refused(xt, parser.parse_args(["changelog", "compile"])), 0)


FRAG_OK = "### Added\n- mục mới (T-A)\n\n### Fixed\n- sửa (T-A)\n"
CHANGELOG = """\
# Changelog

## [Unreleased]

### Added
- có sẵn

## [1.0.0] - 2026-01-01

### Added
- đầu tiên
"""


class FragmentTest(unittest.TestCase):
    """S-408: mảnh `changelog.d/` — `changelog-check` kiểm, `changelog compile` gộp và xoá."""

    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dir = Path(td.name).resolve()
        self.log = self.dir / "CHANGELOG.md"
        self.log.write_text(CHANGELOG, encoding="utf-8")
        (self.dir / "VERSION").write_text("1.0.0\n", encoding="utf-8")
        self.frags = self.dir / "changelog.d"

    def frag(self, name: str, text: str) -> Path:
        path = self.frags / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def check(self) -> tuple[int, str]:
        return run_main("changelog-check", str(self.log))

    def compile(self) -> tuple[int, str]:
        return run_main("changelog", "compile", str(self.log))

    def test_s408_fragment_accepted_without_changelog_edit(self) -> None:
        """S-408: PR có `changelog.d/T-A.md`, không sửa CHANGELOG.md → `changelog-check` exit 0; không có mảnh → như cũ."""
        self.assertEqual(self.check()[0], 0)
        self.frag("T-A.md", FRAG_OK)
        self.frag("feat/nhanh-b.md", "### Changed\n- đổi\n")
        self.frag(".gitkeep", "")
        self.frag("README.md", "giải thích thư mục, không phải mảnh\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("2 mảnh", out)

    def test_invalid_fragments_are_red(self) -> None:
        """Mảnh sai dạng → đỏ: nhóm lạ, tiêu đề `##`, dòng trước nhóm, nhóm trùng, nhóm rỗng, mảnh rỗng, không UTF-8."""
        cases = {
            "nhom-la.md": "### Misc\n- x\n",
            "tieu-de.md": "### Added\n- x\n## [2.0.0]\n",
            "truoc-nhom.md": "- x\n### Added\n- y\n",
            "trung.md": "### Added\n- x\n### Added extra\n- y\n",
            "rong-nhom.md": "### Added\n\n### Fixed\n- y\n",
            "rong.md": "\n",
            "khoi-ma-mo.md": "### Added\n- x\n  ```sh\n# chưa đóng\n",
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                path = self.frag(name, text)
                code, out = self.check()
                self.assertEqual(code, 1, out)
                self.assertIn(f"changelog.d/{name}", out)
                path.unlink()
        (self.frags / "hong.md").write_bytes(b"\xff\xfe")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("changelog.d/hong.md", out)

    def test_fenced_hash_lines_are_content(self) -> None:
        """Dòng `#` trong khối mã và dòng `#123` không phải tiêu đề → mảnh hợp lệ, gộp nguyên văn."""
        body = "### Added\n- ví dụ:\n  ```sh\n# chú thích\n  ```\n- #123 đã đóng\n"
        self.frag("T-A.md", body)
        self.assertEqual(self.check()[0], 0)
        self.assertEqual(self.compile()[0], 0)
        self.assertIn("# chú thích\n  ```\n- #123 đã đóng", self.log.read_text(encoding="utf-8"))

    def test_duplicate_fragment_names_are_red(self) -> None:
        """Hai mảnh trùng tên (khác hoa/thường hay dạng Unicode) → `changelog-check` đỏ; symlink làm mảnh → đỏ."""
        self.frag("T-A.md", FRAG_OK)
        self.frag("t-a.md", FRAG_OK)
        if len(list(self.frags.iterdir())) < 2:  # hệ tệp không phân biệt hoa/thường: không tạo được hai tệp
            self.skipTest("hệ tệp không phân biệt hoa/thường")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("trùng tên mảnh", out)
        (self.frags / "t-a.md").unlink()
        (self.frags / "lien-ket.md").symlink_to(self.dir / "CHANGELOG.md")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("liên kết", out)

    def test_s408_compile_merges_deletes_and_is_idempotent(self) -> None:
        """S-408: `changelog compile` đưa mảnh vào `[Unreleased]` (nhóm có sẵn nối thêm, nhóm mới tạo), xoá mảnh;
        chạy lại không đổi gì; kết quả qua `changelog-check`."""
        self.frag("T-A.md", FRAG_OK)
        self.frag("T-B.md", "### Added\n- mục B\n")
        code, out = self.compile()
        self.assertEqual(code, 0, out)
        text = self.log.read_text(encoding="utf-8")
        unreleased = text.split("## [1.0.0]")[0]
        self.assertIn("### Added\n- có sẵn\n- mục mới (T-A)\n- mục B\n\n### Fixed\n- sửa (T-A)\n\n", unreleased)
        self.assertEqual(text.count("### Added"), 2)
        self.assertEqual(list(self.frags.glob("*.md")), [])
        self.assertEqual(self.check()[0], 0)
        code, out = self.compile()
        self.assertEqual(code, 0)
        self.assertIn("không có mảnh", out)
        self.assertEqual(self.log.read_text(encoding="utf-8"), text)

    def test_compile_into_ungrouped_unreleased(self) -> None:
        """`[Unreleased]` chỉ có gạch đầu dòng (không nhóm) và là mục cuối file → nhóm mới thêm cuối mục, giữ dòng cũ."""
        self.log.write_text("# C\n\n## [Unreleased]\n\n- dòng cũ\n", encoding="utf-8")
        (self.dir / "VERSION").unlink()
        self.frag("T-A.md", "### Fixed\n\n- sửa\n\n")
        self.assertEqual(self.compile()[0], 0)
        self.assertEqual(
            self.log.read_text(encoding="utf-8"), "# C\n\n## [Unreleased]\n\n- dòng cũ\n\n### Fixed\n- sửa\n"
        )

    def test_compile_refuses_on_errors_without_change(self) -> None:
        """Mảnh hỏng hay CHANGELOG sai dạng → exit 1, không ghi CHANGELOG, không xoá mảnh."""
        good = self.frag("T-A.md", FRAG_OK)
        bad = self.frag("T-B.md", "### Misc\n- x\n")
        code, out = self.compile()
        self.assertEqual(code, 1)
        self.assertIn("changelog.d/T-B.md", out)
        self.assertEqual(self.log.read_text(encoding="utf-8"), CHANGELOG)
        self.assertTrue(good.exists() and bad.exists())
        bad.unlink()
        self.log.write_text("# C\n\n## [1.0.0] - 2026-01-01\n", encoding="utf-8")
        code, out = self.compile()
        self.assertEqual(code, 1)
        self.assertIn("Unreleased", out)
        self.assertTrue(good.exists())

    def test_checks_aggregate_sees_fragments(self) -> None:
        """`xt.py checks` chạy `changelog-check` qua `main` → cũng kiểm mảnh (mảnh hỏng làm mục changelog-check đỏ)."""
        self.frag("T-B.md", "### Misc\n- x\n")
        with unittest.mock.patch.object(xt, "CHECKS_ITEMS", ("changelog-check",)):
            cwd = os.getcwd()
            os.chdir(self.dir)
            self.addCleanup(os.chdir, cwd)
            code, out = run_main("--framework", str(ROOT / "framework"), "checks")
        self.assertEqual(code, 1)
        self.assertIn("changelog.d/T-B.md", out)


class InScopeTest(unittest.TestCase):
    def test_aud_har_687_literal_brackets_and_double_star(self) -> None:
        """AUD-HAR-687: thư mục tên có `[]` so chữ trước glob; `src/**/*.py` chỉ nhận file .py, `**` khớp 0…n đoạn."""
        cases = [
            ("src/[id]/page.tsx", "src/[id]", True),
            ("src/[id]/page.tsx", "src/[id]/", True),
            ("src/x/page.tsx", "src/[id]", False),
            ("src/i/page.tsx", "src/[id]", True),  # glob vẫn có nghĩa khi tên không trùng chữ
            ("src/x/y.txt", "src/**/*.py", False),
            ("src/y.py", "src/**/*.py", True),
            ("src/a/b/c.py", "src/**/*.py", True),
            ("src/a/b/c", "src/**", True),
            ("src", "src/**", True),
            ("lib/a.py", "src/**/*.py", False),
            ("a/b/c/d.md", "**/d.md", True),
        ]
        for path, scope, want in cases:
            with self.subTest(path=path, scope=scope):
                self.assertEqual(PAR.in_scope(path, scope), want)


if __name__ == "__main__":
    unittest.main()
