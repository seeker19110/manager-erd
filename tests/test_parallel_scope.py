"""T-3851 (F-131, SPEC-factory-parallel §2.1): phạm vi file của task so trên diff thật và song song mặc định.

`loop record` trong worktree ĐÃ ĐĂNG KÝ (state cây chính có mục theo `git-dir`, D-696/P-5) so tập file đổi từ điểm rẽ
nhánh với hợp `files:` của `assigned` + mảnh changelog: ra ngoài → bằng chứng đỏ (S-401/S-402). Cây chính và worktree
không đăng ký chỉ ghi `scope_outside` (S-419). `loop status --json`: ≥ 2 task sẵn sàng có `files:` đôi một không giao →
`topology: parallel` + `wave` (S-404/S-405); `parallel: off` → topology theo PLAN (S-406).
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt

PAR = xt.addon("parallel")
PLAN_REL = "docs/autopilot/PLAN.md"
PLAN = """\
### Lát
- [ ] `T-001` a (files: src/a/) — Gate: `true`
- [ ] `T-002` b (sau: T-001; files: src/b/) — Gate: `true`
- [ ] `T-003` c (files: src/c/) — Gate: `true`
- [ ] `T-004` không phạm vi — Gate: `true`
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def git(cwd: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, check=True)
    return r.stdout.strip()


class Repo(unittest.TestCase):
    """Repo git tạm: cây chính `main/` có PLAN, state vòng, `.autopilot/` bị bỏ qua; worktree thêm bằng `worktree()`."""

    plan = PLAN

    def setUp(self) -> None:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()
        env = unittest.mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("XT_RECORD_TIMEOUT", None)
        self.main = self.tmp / "main"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        write(self.main / ".gitignore", ".autopilot/\n")
        write(self.main / PLAN_REL, self.plan)
        for d in ("a", "b", "c"):
            write(self.main / "src" / d / "x", d + "\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-q", "-m", "init")
        self.base_sha = git(self.main, "rev-parse", "HEAD")
        xt.write_state({"active": True, "plan": PLAN_REL, "started": "2026-12-01T00:00:00+00:00"}, self.main)
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.main)

    def worktree(self, name: str, assigned: list[str] | None = None, base: str | None = None) -> Path:
        """Worktree nhánh `name`; `assigned` khác None → đăng ký trong state cây chính (như `loop worktree add`)."""
        path = self.tmp / name
        git(self.main, "worktree", "add", "-q", "-b", name, str(path))
        xt.write_state({"active": True, "plan": PLAN_REL, "started": "2026-12-01T00:00:00+00:00"}, path)
        if assigned is not None:
            gitdir = git(path, "rev-parse", "--absolute-git-dir")
            st = xt.read_state(self.main) or {}
            entry = {"assigned": assigned, "base": base or self.base_sha, "epoch": 1}
            st.setdefault(PAR.STATE_KEY, {})[str(Path(gitdir).resolve())] = entry
            xt.write_state(st, self.main)
        return path

    def record(self, root: Path, task: str = "T-001", cmd: str = "true") -> tuple[int, str, dict]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = xt.loop_record(task, [cmd], root)
        ev = json.loads((root / ".autopilot" / "evidence" / f"{task}.json").read_text(encoding="utf-8"))
        return code, out.getvalue() + err.getvalue(), ev


class RegisteredWorktreeTest(Repo):
    def test_s401_outside_scope_is_red(self) -> None:
        """S-401: diff có file ngoài `files:` của task được giao → bằng chứng exit ≠ 0, lý do liệt kê file, không tick."""
        wt = self.worktree("lat-a", ["T-001"])
        write(wt / "src" / "a" / "y", "ok\n")
        write(wt / "src" / "b" / "x.ts", "lọt\n")
        code, out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertNotEqual(ev["exit_code"], 0)
        self.assertEqual(ev["scope_outside"], ["src/b/x.ts"])
        self.assertIn("ngoài phạm vi: src/b/x.ts", out)
        self.assertIn("ngoài phạm vi: src/b/x.ts", ev["output_tail"])
        self.assertIn("- [ ] `T-001`", (wt / PLAN_REL).read_text(encoding="utf-8"))

    def test_s401_committed_change_since_base_counts(self) -> None:
        """Phép so tính từ điểm rẽ nhánh: file ngoài phạm vi đã commit trong worktree vẫn bị bắt."""
        wt = self.worktree("lat-a", ["T-001"])
        write(wt / "src" / "c" / "x", "đổi\n")
        git(wt, "commit", "-qam", "lọt")
        code, _out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertEqual(ev["scope_outside"], ["src/c/x"])

    def test_s401_rename_counts_old_and_new_path(self) -> None:
        """Ca biên quyền: đổi tên ra ngoài phạm vi tính cả đường cũ và mới (đường cũ trong phạm vi, đường mới thì không)."""
        wt = self.worktree("lat-a", ["T-001"])
        git(wt, "mv", "src/a/x", "src/b/moved")
        code, _out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertEqual(ev["scope_outside"], ["src/b/moved"])
        git(wt, "commit", "-qm", "mv")
        wt2 = self.worktree("lat-b", ["T-003"])
        git(wt2, "mv", "src/a/x", "src/c/moved")  # đường cũ ngoài phạm vi của T-003
        _code, _out, ev = self.record(wt2, "T-003")
        self.assertEqual(ev["scope_outside"], ["src/a/x"])

    def test_s401_symlink_not_followed(self) -> None:
        """Symlink trong phạm vi trỏ ra ngoài: so theo đường dẫn git thấy, không theo liên kết."""
        wt = self.worktree("lat-a", ["T-001"])
        (wt / "src" / "a" / "link").symlink_to("../b")
        write(wt / "src" / "a" / "link" / "qua", "ghi xuyên\n")  # ghi thật vào src/b/qua
        _code, _out, ev = self.record(wt)
        self.assertEqual(ev["scope_outside"], ["src/b/qua"])

    def test_s402_inside_scope_with_changelog_fragment_is_green(self) -> None:
        """S-402: diff chỉ dưới `src/a/` và mảnh `changelog.d/` của task hoặc của nhánh → xanh, `scope_outside` rỗng."""
        wt = self.worktree("lat-a", ["T-001"])
        write(wt / "src" / "a" / "y", "ok\n")
        write(wt / "changelog.d" / "T-001.md", "### Added\n- a\n")
        write(wt / "changelog.d" / "lat-a.md", "### Added\n- a\n")
        code, _out, ev = self.record(wt)
        self.assertEqual(code, 0)
        self.assertEqual(ev["scope_outside"], [])
        self.assertTrue(ev["worktree"].endswith("lat-a"))
        write(wt / "changelog.d" / "T-002.md", "### Added\n- mảnh của task khác\n")
        code, _out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertEqual(ev["scope_outside"], ["changelog.d/T-002.md"])

    def test_union_of_assigned_files(self) -> None:
        """Phạm vi là hợp `files:` của mọi task được giao (S-403 phần phạm vi): T-001 ghi được file của T-003."""
        wt = self.worktree("lat-a", ["T-001", "T-003"])
        write(wt / "src" / "c" / "y", "ok\n")
        code, _out, ev = self.record(wt)
        self.assertEqual((code, ev["scope_outside"]), (0, []))

    def test_task_not_assigned_is_red(self) -> None:
        """Worktree không tự mở rộng phạm vi: ghi bằng chứng cho task ngoài `assigned` → đỏ dù diff trong phạm vi."""
        wt = self.worktree("lat-a", ["T-001"])
        code, out, ev = self.record(wt, "T-003")
        self.assertNotEqual(code, 0)
        self.assertIn("T-003 không thuộc tập task được giao", out)
        self.assertEqual(ev["scope_outside"], [])

    def test_assigned_task_without_files_is_red(self) -> None:
        """Task thiếu `files:` (PLAN sửa sau khi giao, hoặc ID không có trong PLAN) không vào đơn vị song song → đỏ."""
        for assigned in (["T-001", "T-004"], ["T-001", "T-999"]):
            with self.subTest(assigned=assigned):
                wt = self.worktree("lat-" + assigned[1].lower(), assigned)
                code, out, _ev = self.record(wt)
                self.assertNotEqual(code, 0)
                self.assertIn(f"{assigned[1]} không khai `files:`", out)

    def test_unreadable_diff_is_red(self) -> None:
        """Điểm rẽ nhánh không đọc được → không biết diff thật → đỏ (fail-closed), không lặng lẽ cho xanh."""
        wt = self.worktree("lat-a", ["T-001"], base="0" * 40)
        code, out, ev = self.record(wt)
        self.assertNotEqual(code, 0)
        self.assertIn("không đọc được diff", out)
        self.assertNotIn("scope_outside", ev)

    def test_gate_red_stays_red(self) -> None:
        """Gate đỏ trong phạm vi: exit của Gate giữ nguyên (không bị thay bằng 1)."""
        wt = self.worktree("lat-a", ["T-001"])
        write(wt / "src" / "b" / "y", "lọt\n")
        code, _out, ev = self.record(wt, cmd="exit 3")
        self.assertEqual((code, ev["exit_code"]), (3, 3))

    def test_bad_registration_entries_are_ignored(self) -> None:
        """Mục đăng ký hỏng (không phải object, thiếu `assigned`/`base`) → coi như không đăng ký: chỉ cảnh báo."""
        wt = self.worktree("lat-a")
        gitdir = str(Path(git(wt, "rev-parse", "--absolute-git-dir")).resolve())
        write(wt / "src" / "b" / "y", "lọt\n")
        for entry in ("x", {"assigned": "T-001", "base": self.base_sha}, {"assigned": ["T-001"]}):
            with self.subTest(entry=entry):
                st = xt.read_state(self.main) or {}
                st[PAR.STATE_KEY] = {gitdir: entry}
                xt.write_state(st, self.main)
                code, _out, ev = self.record(wt)
                self.assertEqual((code, ev["scope_outside"]), (0, ["src/b/y"]))
        st = xt.read_state(self.main) or {}
        st[PAR.STATE_KEY] = ["không phải object"]
        xt.write_state(st, self.main)
        self.assertEqual(self.record(wt)[0], 0)

    def test_two_worktrees_record_concurrently(self) -> None:
        """Ca đồng thời: hai worktree đăng ký chạy `loop record` cùng lúc (tiến trình riêng) — mỗi bên đúng phạm vi mình."""
        wa, wb = self.worktree("lat-a", ["T-001"]), self.worktree("lat-c", ["T-003"])
        write(wa / "src" / "a" / "y", "ok\n")
        write(wb / "src" / "a" / "y", "lọt\n")
        xt_py = str(ROOT / "scripts" / "xt.py")
        procs = [
            subprocess.Popen(
                [sys.executable, xt_py, "loop", "record", "--task", task, "--", "sleep 0.3"],
                cwd=root,
                env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.main)},
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            for root, task in ((wa, "T-001"), (wb, "T-003"))
        ]
        codes = [p.wait(timeout=60) for p in procs]
        for p in procs:
            assert p.stdout is not None
            p.stdout.close()
        self.assertEqual(codes[0], 0)
        self.assertNotEqual(codes[1], 0)
        ev = json.loads((wb / ".autopilot" / "evidence" / "T-003.json").read_text(encoding="utf-8"))
        self.assertEqual(ev["scope_outside"], ["src/a/y"])


class SequentialTreeTest(Repo):
    def test_s419_main_tree_only_warns(self) -> None:
        """S-419: cây chính, task có `files:`, diff ra ngoài → exit theo Gate; bằng chứng có `scope_outside`."""
        write(self.main / "src" / "b" / "y", "ngoài\n")
        write(self.main / "src" / "a" / "y", "trong\n")
        code, out, ev = self.record(self.main)
        self.assertEqual((code, ev["exit_code"]), (0, 0))
        self.assertEqual(ev["scope_outside"], ["src/b/y"])
        self.assertIn("⚠", out)
        code, _out, ev = self.record(self.main, cmd="exit 4")
        self.assertEqual((code, ev["scope_outside"]), (4, ["src/b/y"]))

    def test_s419_unregistered_worktree_only_warns(self) -> None:
        """S-419, Q-2: worktree không đăng ký (vd do công cụ agent tạo) là cây tuần tự — cảnh báo, không đỏ."""
        wt = self.worktree("agent-x")
        write(wt / "src" / "b" / "y", "ngoài\n")
        code, _out, ev = self.record(wt)
        self.assertEqual((code, ev["scope_outside"]), (0, ["src/b/y"]))
        self.assertNotIn("worktree", ev)

    def test_task_without_files_or_clean_tree(self) -> None:
        """Task không khai `files:` → không so phạm vi, không có khoá; cây sạch → `scope_outside` rỗng."""
        write(self.main / "src" / "b" / "y", "ngoài\n")
        _code, _out, ev = self.record(self.main, "T-004")
        self.assertNotIn("scope_outside", ev)
        (self.main / "src" / "b" / "y").unlink()
        _code, _out, ev = self.record(self.main)
        self.assertEqual(ev["scope_outside"], [])

    def test_not_a_git_repo_skips(self) -> None:
        """Không phải repo git (hay git lỗi) ở cây tuần tự → không so, không chặn."""
        plain = self.tmp / "plain"
        write(plain / PLAN_REL, PLAN)
        xt.write_state({"active": True, "plan": PLAN_REL, "started": "2026-12-01T00:00:00+00:00"}, plain)
        code, _out, ev = self.record(plain)
        self.assertEqual(code, 0)
        self.assertNotIn("scope_outside", ev)

    def test_git_missing_skips(self) -> None:
        """Máy không chạy được git (OSError) → không so phạm vi, `loop record` vẫn ghi theo Gate."""
        write(self.main / "src" / "b" / "y", "ngoài\n")
        with unittest.mock.patch.object(xt, "_git", side_effect=FileNotFoundError("git")):
            self.assertIsNone(PAR.record_scope(xt, self.main, xt.read_state(self.main) or {}, "T-001"))

    def test_unborn_head_skips(self) -> None:
        """Repo chưa có commit: không có điểm so → bỏ qua ở cây tuần tự."""
        fresh = self.tmp / "fresh"
        fresh.mkdir()
        git(fresh, "init", "-q")
        write(fresh / PLAN_REL, PLAN)
        xt.write_state({"active": True, "plan": PLAN_REL, "started": "2026-12-01T00:00:00+00:00"}, fresh)
        _code, _out, ev = self.record(fresh)
        self.assertNotIn("scope_outside", ev)

    def test_monorepo_subdir_scope_is_relative_to_project(self) -> None:
        """Dự án ở thư mục con của repo: `files:` tính từ gốc dự án; file ngoài thư mục dự án cũng là ngoài phạm vi."""
        sub = self.main / "apps" / "web"
        write(sub / PLAN_REL, PLAN)
        write(sub / "src" / "a" / "x", "a\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "web")
        xt.write_state({"active": True, "plan": PLAN_REL, "started": "2026-12-01T00:00:00+00:00"}, sub)
        write(sub / "src" / "a" / "y", "trong\n")
        write(self.main / "src" / "a" / "z", "ngoài dự án\n")
        _code, _out, ev = self.record(sub)
        self.assertEqual(ev["scope_outside"], ["src/a/z"])


class InScopeTest(unittest.TestCase):
    def test_in_scope_literal_dir_glob(self) -> None:
        """Khớp phạm vi: file trùng, nằm dưới thư mục, glob một đoạn, `**`, `.` = cả repo; không khớp tiền tố tên."""
        cases = [
            ("src/a/x", "src/a/", True),
            ("src/a/x", "src/a/x", True),
            ("src/ab/x", "src/a", False),
            ("src", "src/a", False),
            ("src/x.py", "src/*.py", True),
            ("src/a/x.py", "src/*.py", False),
            ("src/a/b/c", "src/**", True),
            ("lib/x", ".", True),
            ("lib/x", "./lib//", True),
        ]
        for path, scope, want in cases:
            with self.subTest(path=path, scope=scope):
                self.assertEqual(PAR.in_scope(path, scope), want)


class WaveStatusTest(Repo):
    plan = """\
    ### Lát
    - [ ] `T-001` A (files: a/) — Gate: `true`
    - [ ] `T-002` B (files: b/) — Gate: `true`
    - [ ] `T-003` C không phạm vi — Gate: `true`
    """

    def status(self) -> dict:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(xt.main(["loop", "status", "--json"]), 0)
        return json.loads(out.getvalue())

    def set_plan(self, text: str) -> None:
        write(self.main / PLAN_REL, text)

    def test_s404_parallel_by_default(self) -> None:
        """S-404: ba task sẵn sàng (A a/, B b/, C không files) → `topology` parallel, `wave` [A, B]; C không trong đợt."""
        v = self.status()
        self.assertEqual((v["verdict"], v["task"], v["topology"]), ("continue", "T-001", "parallel"))
        self.assertEqual(v["wave"], ["T-001", "T-002"])
        self.assertEqual(v["executor"], "executor")
        self.assertIn("T-001, T-002", v["reason"])

    def test_s405_nested_dirs_not_same_wave(self) -> None:
        """S-405: A `src/`, B `src/api/` (thư mục chứa nhau) → không cùng đợt → topology theo PLAN."""
        self.set_plan(
            "- [ ] `T-001` A (files: src/) — Gate: `true`\n- [ ] `T-002` B (files: src/api/) — Gate: `true`\n"
        )
        v = self.status()
        self.assertEqual(v["topology"], "self")
        self.assertNotIn("wave", v)

    def test_s406_parallel_off_restores_plan_topology(self) -> None:
        """S-406: `parallel: off` (và dạng false/no) → topology theo PLAN (thiếu = `self`); giá trị khác hay vắng = bật."""
        for value, want in (("off", "self"), ("false", "self"), ("no", "self"), ("on", "parallel"), ("", "parallel")):
            with self.subTest(value=value):
                write(self.main / "xt.yaml", f"parallel: {value}\n" if value else "lint: true\n")
                v = self.status()
                self.assertEqual(v["topology"], want)
                self.assertEqual("wave" in v, want == "parallel")

    def test_unreadable_xt_yaml_is_off(self) -> None:
        """xt.yaml không đọc được (byte lạ) → không bật song song (cách hiểu chặt: hành vi trước ADR-0075)."""
        (self.main / "xt.yaml").write_bytes(b"\xff\xfe parallel: on\n")
        self.assertEqual(self.status()["topology"], "self")

    def test_self_and_audit_stand_alone_review_joins(self) -> None:
        """`(topo: self)`/`(topo: audit)` đứng riêng; `(topo: review)` vào đợt, lý do nhắc reviewer trước PR."""
        self.set_plan(
            "- [ ] `T-001` A (topo: self; files: a/) — Gate: `true`\n"
            "- [ ] `T-002` B (topo: review; files: b/) — Gate: `true`\n"
            "- [ ] `T-003` C (topo: audit; files: c/) — Gate: `true`\n"
            "- [ ] `T-004` D (files: d/) — Gate: `true`\n"
        )
        v = self.status()
        self.assertEqual((v["task"], v["topology"], v["executor"]), ("T-001", "self", None))
        self.assertNotIn("wave", v)
        st = xt.read_state(self.main) or {}
        tasks = {t["id"]: t for t in xt.parse_plan(self.main / PLAN_REL)}
        choice = xt.executor_choice(tasks["T-002"], self.main, st)
        self.assertEqual((choice["topology"], choice["wave"]), ("parallel", ["T-002", "T-004"]))
        self.assertEqual(xt.executor_choice(tasks["T-003"], self.main, st)["topology"], "audit")
        xt.write_state({**st, "deferred": {"T-001": {"reason": "chờ người"}}}, self.main)
        v = self.status()
        self.assertEqual((v["task"], v["topology"], v["wave"]), ("T-002", "parallel", ["T-002", "T-004"]))
        self.assertIn("reviewer", v["reason"])

    def test_wave_capped_and_skips_blocked(self) -> None:
        """Đợt tối đa 4 task (WAVE_MAX_DEFAULT); task chờ `sau:` mở hay đã defer không vào đợt."""
        lines = [f"- [ ] `T-00{i}` t{i} (files: d{i}/) — Gate: `true`\n" for i in range(1, 7)]
        lines[1] = "- [ ] `T-002` t2 (sau: T-001; files: d2/) — Gate: `true`\n"
        self.set_plan("".join(lines))
        st = xt.read_state(self.main) or {}
        xt.write_state({**st, "deferred": {"T-003": {"reason": "chờ người"}}}, self.main)
        self.assertEqual(self.status()["wave"], ["T-001", "T-004", "T-005", "T-006"])

    def test_single_ready_task_stays_self(self) -> None:
        """Chỉ một task sẵn sàng có `files:` → không có đợt."""
        self.set_plan(
            "- [ ] `T-001` A (files: a/) — Gate: `true`\n- [ ] `T-002` B (sau: T-001; files: b/) — Gate: `true`\n"
        )
        self.assertEqual(self.status()["topology"], "self")

    def test_record_executor_matches_wave_choice(self) -> None:
        """`loop record --executor executor` cho task trong đợt không bị cảnh báo lệch lựa chọn harness."""
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            xt.loop_record("T-001", ["true"], self.main, executor="executor")
        self.assertNotIn("⚠ --executor", err.getvalue())


if __name__ == "__main__":
    unittest.main()
