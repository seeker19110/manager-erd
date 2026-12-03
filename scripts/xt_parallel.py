"""Phạm vi file do máy kiểm và song song mặc định (F-131, SPEC-factory-parallel §2.1, ADR-0075, ADR-0124, T-3851).

`loop record` so tập file đổi thật với `files:`: worktree ĐÃ ĐĂNG KÝ (state của cây chính có mục theo `git-dir` với
`assigned`, `base` — D-696/P-5) so từ điểm rẽ nhánh với hợp `files:` của `assigned` + mảnh `changelog.d/`, ra ngoài thì
bằng chứng đỏ; cây chính và worktree không đăng ký (kể cả worktree do công cụ agent tạo — Q-2) so với HEAD và chỉ ghi
`scope_outside`. `loop status`: task kế nằm trong nhóm ≥ 2 task sẵn sàng có `files:` đôi một không giao (cùng phép so
của `plan waves`) → `topology: parallel` kèm `wave`; `parallel: off` trong xt.yaml trả hành vi trước ADR-0075.
`core` là module `xt` (PLAN, git, state), truyền vào để không import vòng.
"""

from __future__ import annotations

import fnmatch
import posixpath
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Optional

Doc = dict[str, Any]
STATE_KEY = "worktrees"  # state cây chính: {git-dir tuyệt đối: {"assigned": [ID…], "base": SHA, "epoch": N}}
OFF_VALUES = ("off", "false", "no")  # `parallel: off` — khoá lùi (SPEC §2.1); vắng hay giá trị khác = bật
LONE_TOPOLOGIES = ("self", "audit")  # ghi rõ trong PLAN → đứng riêng; `review` vào đợt được (vẫn cần reviewer)
FRAGMENT_DIR = "changelog.d"  # mảnh changelog của nhánh/task (F-132) luôn thuộc phạm vi


def enabled(core: ModuleType, base: Path) -> bool:
    """Song song mặc định bật; `parallel: off|false|no` tắt. xt.yaml không đọc được → tắt (hành vi trước ADR-0075)."""
    try:
        value = str(core._xt_keys(base).get("parallel", ""))
    except (OSError, ValueError):
        return False
    return value.strip().lower() not in OFF_VALUES


def _explicit_topology(core: ModuleType, t: Doc) -> Optional[str]:
    """`(topo: …)` ghi trong dòng task (không đọc trong lệnh Gate); thiếu → None (khác `self` ghi rõ)."""
    head = str(t.get("rest") or "")
    gate = core.GATE_RE.search(head)
    found = core.TOPO_RE.search(head[: gate.start()] if gate else head)
    return str(found[1]) if found else None


def wave(core: ModuleType, t: Doc, base: Path, st: Doc) -> list[str]:
    """ID của đợt chứa `t`: task sẵn sàng có `files:`, không ghi `topo: self|audit`, xếp first-fit theo thứ tự PLAN như
    `plan waves` (≤ WAVE_MAX_DEFAULT); nhóm của `t` có ≥ 2 task → danh sách đó, không thì []."""
    if not enabled(core, base):
        return []
    ready = core.plan_ready(core._plan_tasks(base, st), core._deferred(st))
    ready = [r for r in ready if r["files"] and _explicit_topology(core, r) not in LONE_TOPOLOGIES]
    group: list[Doc] = next(
        (g for g in core._pack_level(ready, core.WAVE_MAX_DEFAULT) if any(x["id"] == t["id"] for x in g)), []
    )
    return [str(x["id"]) for x in group] if len(group) > 1 else []


def in_scope(path: str, scope: str) -> bool:
    """`path` (đường từ gốc repo) nằm trong một mục `files:`: trùng, dưới thư mục, glob từng đoạn, `**` = mọi thứ bên
    dưới, `.` = cả repo. So chuỗi đường dẫn git thấy — không theo symlink."""
    segs = posixpath.normpath(scope.strip() or ".").split("/")
    if segs == ["."]:
        return True
    parts = path.split("/")
    for i, seg in enumerate(segs):
        if seg == "**":
            return True
        if i >= len(parts) or not fnmatch.fnmatchcase(parts[i], seg):
            return False
    return True


def _tree(core: ModuleType, base: Path) -> Optional[tuple[Path, Path, Path, str]]:
    """(git-dir, git-common-dir, gốc cây, nhánh) của `base`; không phải repo, HEAD chưa có commit hay máy không chạy
    được git → None (không biết worktree nào thì không có mục đăng ký nào để áp)."""
    args = ("rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", "--show-toplevel", "--abbrev-ref")
    try:
        r = core._git(base, *args, "HEAD", env=core._perf_env())
    except OSError:
        return None
    parts = r.stdout.splitlines()
    if r.returncode or len(parts) != 4:
        return None
    gitdir, common, top = (Path(p).resolve() for p in parts[:3])
    return gitdir, common, top, parts[3]


def _registration(core: ModuleType, base: Path, tree: tuple[Path, Path, Path, str]) -> Optional[tuple[str, Doc, Doc]]:
    """(khoá git-dir, mục đăng ký, state cây chính) khi worktree này đã đăng ký; cây chính, không liệt kê được worktree
    hay mục hỏng (thiếu `assigned` dạng list, `base` dạng chuỗi) → None = cây tuần tự."""
    gitdir, common, top, _branch = tree
    entries = core._worktree_entries(base, core._perf_env()) if gitdir != common else None
    if not entries:
        return None
    main_st = core.read_state(entries[0][0].resolve() / base.resolve().relative_to(top)) or {}
    table = main_st.get(STATE_KEY)
    entry = table.get(str(gitdir)) if isinstance(table, dict) else None
    if (
        not isinstance(entry, dict)
        or not isinstance(entry.get("assigned"), list)
        or not isinstance(entry.get("base"), str)
    ):
        return None
    return str(gitdir), entry, main_st


def _changed(core: ModuleType, base: Path, ref: str) -> Optional[list[str]]:
    """File đổi so với `ref` (đã commit, staged, chưa staged; `--no-renames`: đổi tên tính cả đường cũ và mới) cộng file
    chưa track không bị ignore, đường từ gốc repo; git lỗi → None."""
    env = core._perf_env()
    diff = core._git(base, "diff", "--name-only", "-z", "--no-renames", ref, "--", env=env)
    new = core._git(base, "ls-files", "--others", "--exclude-standard", "--full-name", "-z", "--", ":/", env=env)
    if diff.returncode or new.returncode:
        return None
    return sorted({n for n in (diff.stdout + "\0" + new.stdout).split("\0") if n})


def _outside(
    base: Path, tree: tuple[Path, Path, Path, str], files: list[str], scope: list[str], ids: list[str], st: Doc
) -> list[str]:
    """File đổi không thuộc `scope` (từ gốc dự án), mảnh `changelog.d/<ID|nhánh>.md` của `ids`/nhánh hay file PLAN của
    vòng (`st["plan"]`: máy tick sau Gate xanh; luật PLAN trong worktree song song là của F-132/T-3852)."""
    prefix = base.resolve().relative_to(tree[2]).as_posix()
    extra = [*(f"{FRAGMENT_DIR}/{n}.md" for n in [*ids, tree[3]]), *([str(st["plan"])] if st.get("plan") else [])]
    rooted = [posixpath.join(prefix, s.strip() or ".") for s in [*scope, *extra]]
    return [f for f in files if not any(in_scope(f, s) for s in rooted)]


def _sequential(core: ModuleType, base: Path, tree: tuple[Path, Path, Path, str], st: Doc, task: str) -> Optional[Doc]:
    """Cây tuần tự (S-419): task có `files:` → `scope_outside` so với HEAD, chỉ cảnh báo; không so được → None."""
    t = next((x for x in core._plan_tasks(base, st) if x["id"] == task), None)
    files = _changed(core, base, "HEAD") if t and t["files"] else None
    if t is None or files is None:
        return None
    outside = _outside(base, tree, files, t["files"], [task], st)
    if outside:
        print(f"⚠ {task} ghi ngoài `files:` (cây tuần tự — chỉ cảnh báo, S-419): {', '.join(outside)}", file=sys.stderr)
    return {"fields": {"scope_outside": outside}, "red": ""}


def _registered(
    core: ModuleType, base: Path, tree: tuple[Path, Path, Path, str], task: str, reg: tuple[str, Doc, Doc]
) -> Doc:
    """Worktree song song (S-401/S-402): diff từ `base` của mục đăng ký so với hợp `files:` của `assigned`; ra ngoài,
    task ngoài `assigned`, task được giao thiếu `files:` hay không đọc được diff → `red` (lý do vào bằng chứng)."""
    key, entry, main_st = reg
    assigned = [str(a) for a in entry["assigned"]]
    tasks = {t["id"]: t for t in core._plan_tasks(base, main_st)}
    problems = [f"{a} không khai `files:` trong PLAN" for a in assigned if not tasks.get(a, {}).get("files")]
    problems += [] if task in assigned else [f"{task} không thuộc tập task được giao ({', '.join(assigned)})"]
    files = _changed(core, base, entry["base"])
    if files is None:
        why = f"không đọc được diff từ điểm rẽ nhánh {entry['base']}"
        return {"fields": {"worktree": key}, "red": f"✗ phạm vi worktree song song (F-131): {why}"}
    scope = [f for a in assigned for f in tasks.get(a, {}).get("files", [])]
    outside = _outside(base, tree, files, scope, assigned, main_st)
    problems += [f"ngoài phạm vi: {', '.join(outside)}"] if outside else []
    red = "✗ phạm vi worktree song song (F-131): " + "; ".join(problems) if problems else ""
    return {"fields": {"scope_outside": outside, "worktree": key}, "red": red}


def record_scope(core: ModuleType, base: Path, st: Doc, task: str) -> Optional[Doc]:
    """`{"fields": {...thêm vào bằng chứng}, "red": lý do đỏ hoặc ""}` cho `loop record`; không so được → None."""
    tree = _tree(core, base)
    if tree is None:
        return None
    reg = _registration(core, base, tree)
    return _registered(core, base, tree, task, reg) if reg else _sequential(core, base, tree, st, task)
