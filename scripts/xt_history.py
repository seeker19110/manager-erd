"""Sổ lịch sử chạy gate/test/CI để làm dữ liệu tối ưu (T-5251, D-710). Chỉ stdlib.

`record` nối một dòng JSONL vào sổ cục bộ (gitignore) cho mỗi lần chạy `dev-task.sh gate|gate-fast|test|test-weights`;
`export` gộp bản ghi mới thành shard tháng `research/data/history/<lớp-máy>-YYYY-MM.jsonl` (khử trùng, idempotent);
`ci-import` nhập lịch sử chạy CI từ `gh run list --json` vào shard lớp `ci`; `summary` in bảng theo tác vụ và lớp máy.
Mọi chuỗi đi qua `xt.redact`; không ghi hostname, đường dẫn hay argv thô. Lớp máy là `cpu<số CPU phần cứng>` nên số
6 CPU và 20 CPU không lẫn nhau. `record` fail-open: lỗi ghi không bao giờ làm đỏ cổng."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

import xt
import xt_resource_baseline as baseline

SCHEMA: Final = 1
LEDGER: Final = Path(".xt-history") / "runs.jsonl"
SHARD_DIR: Final = Path("research") / "data" / "history"
CI_CLASS: Final = "ci"
TASKS: Final = frozenset({"gate", "gate-fast", "test", "test-weights"})
CLASS_RE: Final = re.compile(r"[a-z0-9]{1,16}")
MONTH_RE: Final = re.compile(r"\d{4}-\d{2}")
TIMES_RE: Final = re.compile(r"(\d+)m(\d+(?:[.,]\d+)?)s")
MAX_TEXT: Final = 200
RED_CONCLUSIONS: Final = frozenset({"failure", "cancelled", "timed_out", "startup_failure"})
GH_FIELDS: Final = (
    "databaseId,headSha,headBranch,workflowName,conclusion,status,createdAt,startedAt,updatedAt,event,attempt"
)
Runner = Callable[..., Any]


def clean(value: object) -> str:
    """Chuỗi đã che bí mật, cắt ngắn, không xuống dòng."""
    return xt.redact(" ".join(str(value).split()))[:MAX_TEXT]


def machine_class(count: int | None = None) -> str:
    """`cpu<N>` theo số CPU phần cứng (không theo grant/ghim nhân), `cpuunknown` nếu không biết."""
    n = os.cpu_count() if count is None else count
    return f"cpu{n}" if n else "cpuunknown"


def parse_times(line: str) -> float | str:
    """CPU-time con (user+sys, giây) từ dòng thứ hai của `times` của bash (`0m1.5s 0m0.3s`); sai định dạng → unknown."""
    found = TIMES_RE.findall(line)
    if len(found) != 2:
        return baseline.UNKNOWN
    return round(sum(int(m) * 60 + float(s.replace(",", ".")) for m, s in found), 3)


def stamp(now: float) -> str:
    return datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def entry_id(rec: Mapping[str, Any]) -> str:
    body = json.dumps({k: v for k, v in rec.items() if k != "id"}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def seal(rec: dict[str, Any]) -> dict[str, Any]:
    return {**rec, "id": rec.get("id") or entry_id(rec)}


def make_record(args: argparse.Namespace, now: float, sha: str, branch: str) -> dict[str, Any]:
    """Bản ghi một lần chạy local; không ghi argv, đường dẫn hay hostname."""
    wall = round(max(now - args.start, 0.0), 3) if args.start is not None else baseline.UNKNOWN
    return seal(
        {
            "schema": SCHEMA,
            "source": "local",
            "ts": stamp(now),
            "sha": clean(sha),
            "branch": clean(branch),
            "task": args.task,
            "exit_code": args.exit_code,
            "wall_seconds": wall,
            "cpu_seconds": parse_times(args.cpu_times),
            "grant": baseline.applied_grant(),
            "machine_class": machine_class(),
            "power_online": baseline.power_online(),
            "phase": clean(args.phase) or baseline.UNKNOWN,
        }
    )


def git_branch(run: Runner = subprocess.run) -> str:
    try:
        done = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return baseline.UNKNOWN
    return str(done.stdout).strip() or baseline.UNKNOWN


def ledger_path(env: Mapping[str, str]) -> Path:
    return Path(env.get("XT_HISTORY_FILE") or LEDGER)


def append_line(path: Path, rec: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


def cmd_record(args: argparse.Namespace, env: Mapping[str, str] = os.environ, now: float | None = None) -> int:
    """Fail-open: luôn trả 0, kể cả khi không ghi được."""
    if args.task not in TASKS or env.get("XT_HISTORY") == "off":
        return 0
    try:
        rec = make_record(args, time.time() if now is None else now, baseline.git_sha(), git_branch())
        append_line(ledger_path(env), rec)
    except (OSError, ValueError, TypeError) as exc:
        print(f"[xt_history] không ghi được sổ: {exc.__class__.__name__}", file=sys.stderr)
    return 0


def read_lines(path: Path) -> list[dict[str, Any]]:
    """Các dòng JSON hợp lệ (đối tượng) của một tệp; tệp vắng/hỏng, dòng sai bị bỏ."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in text.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and isinstance(item.get("ts"), str) and valid_class(item.get("machine_class")):
            out.append(item)
    return out


def valid_class(value: object) -> bool:
    return isinstance(value, str) and CLASS_RE.fullmatch(value) is not None


def shard_key(rec: Mapping[str, Any]) -> tuple[str, str] | None:
    """(lớp máy, YYYY-MM) của bản ghi; ts sai định dạng → None."""
    month = str(rec["ts"])[:7]
    return (str(rec["machine_class"]), month) if MONTH_RE.fullmatch(month) else None


def merge(existing: Iterable[dict[str, Any]], incoming: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Khử trùng theo `id` (bản có trước thắng) và sắp theo (ts, id): idempotent."""
    seen: dict[str, dict[str, Any]] = {}
    for rec in [*existing, *incoming]:
        rec = seal(rec)
        seen.setdefault(str(rec["id"]), rec)
    return sorted(seen.values(), key=lambda r: (str(r["ts"]), str(r["id"])))


def write_atomic(path: Path, recs: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in recs)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def update_shards(recs: Iterable[dict[str, Any]], shard_dir: Path) -> int:
    """Gộp `recs` vào các shard; trả số tệp thật sự đổi (không đổi thì không ghi)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for rec in recs:
        key = shard_key(rec)
        if key:
            groups.setdefault(key, []).append(rec)
    changed = 0
    for (cls, month), items in sorted(groups.items()):
        path = shard_dir / f"{cls}-{month}.jsonl"
        old = read_lines(path)
        merged = merge(old, items)
        if merged != old:
            write_atomic(path, merged)
            changed += 1
    return changed


def cmd_export(args: argparse.Namespace, env: Mapping[str, str] = os.environ) -> int:
    recs = read_lines(ledger_path(env))
    try:
        changed = update_shards(recs, Path(args.out))
    except OSError as exc:
        print(f"xuất lỗi: {exc.__class__.__name__}", file=sys.stderr)
        return 1
    print(f"export: {len(recs)} bản ghi cục bộ, {changed} shard đổi")
    return 0


def parse_instant(text: object) -> float | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def ci_record(run: object) -> dict[str, Any] | None:
    """Một lần chạy workflow của `gh run list` → bản ghi lớp `ci`; thiếu id/giờ tạo hoặc chưa `completed` → None."""
    if not isinstance(run, dict) or not isinstance(run.get("databaseId"), int):
        return None
    if run.get("status", "completed") != "completed":
        return None  # run dở có conclusion/updatedAt chưa chốt; id cố định nên bản dở sẽ chặn bản hoàn tất
    created = parse_instant(run.get("createdAt"))
    if created is None:
        return None
    start = parse_instant(run.get("startedAt"))
    end = parse_instant(run.get("updatedAt"))
    wall = round(max(end - start, 0.0), 3) if start is not None and end is not None else baseline.UNKNOWN
    return seal(
        {
            "schema": SCHEMA,
            "source": "ci",
            "id": f"ci-{run['databaseId']}-{clean(run.get('attempt', 1))}",
            "ts": stamp(created),
            "sha": clean(run.get("headSha", "")),
            "branch": clean(run.get("headBranch", "")),
            "task": clean(run.get("workflowName", "")) or baseline.UNKNOWN,
            "event": clean(run.get("event", "")),
            "conclusion": clean(run.get("conclusion", "")) or baseline.UNKNOWN,
            "wall_seconds": wall,
            "machine_class": CI_CLASS,
        }
    )


def fetch_runs(limit: int, run: Runner = subprocess.run) -> list[Any]:
    """`gh run list --json`; gh vắng, lỗi hay JSON lạ → ném `OSError`/`ValueError` cho người gọi."""
    cmd = ["gh", "run", "list", "--limit", str(limit), "--json", GH_FIELDS]
    done = run(cmd, capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise OSError("gh run list lỗi")
    data = json.loads(done.stdout)
    if not isinstance(data, list):
        raise ValueError("gh trả dữ liệu lạ")
    return data


def cmd_ci_import(args: argparse.Namespace, run: Runner = subprocess.run) -> int:
    try:
        runs = fetch_runs(args.limit, run)
        recs = [rec for item in runs if (rec := ci_record(item))]
        changed = update_shards(recs, Path(args.out))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"ci-import lỗi: {exc.__class__.__name__}", file=sys.stderr)
        return 1
    print(f"ci-import: {len(recs)} lần chạy, {changed} shard đổi")
    return 0


def load_all(shard_dir: Path, ledger: Path) -> list[dict[str, Any]]:
    recs = read_lines(ledger)
    for path in sorted(shard_dir.glob("*.jsonl")):
        recs += read_lines(path)
    return merge([], recs)


def number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def med(values: list[float]) -> str:
    return f"{statistics.median(values):.1f}" if values else baseline.UNKNOWN


def summary_rows(recs: Iterable[Mapping[str, Any]]) -> list[list[str]]:
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for rec in recs:
        groups.setdefault((str(rec["task"]), str(rec["machine_class"])), []).append(rec)
    rows: list[list[str]] = []
    for (task, cls), items in sorted(groups.items()):
        walls = [w for r in items if (w := number(r.get("wall_seconds"))) is not None]
        cpus = [c for r in items if (c := number(r.get("cpu_seconds"))) is not None]
        bad = sum(1 for r in items if r.get("exit_code", 0) not in (0, None) or r.get("conclusion") in RED_CONCLUSIONS)
        rows.append([task, cls, str(len(items)), str(bad), med(walls), med(cpus)])
    return rows


def format_table(rows: Sequence[Sequence[str]]) -> str:
    head = ["task", "lớp máy", "số lần", "đỏ", "wall trung vị (s)", "cpu trung vị (s)"]
    table = [head, *rows]
    widths = [max(len(r[i]) for r in table) for i in range(len(head))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r, widths, strict=True)).rstrip() for r in table)


def cmd_summary(args: argparse.Namespace, env: Mapping[str, str] = os.environ) -> int:
    recs = [r for r in load_all(Path(args.out), ledger_path(env)) if "task" in r]
    if not recs:
        print("summary: chưa có bản ghi")
        return 0
    print(format_table(summary_rows(recs)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="xt_history", description=__doc__.splitlines()[0] if __doc__ else "")
    sub = p.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="nối một bản ghi vào sổ cục bộ (fail-open)")
    rec.add_argument("--task", required=True)
    rec.add_argument("--exit-code", type=int, required=True)
    rec.add_argument("--start", type=float, default=None, help="epoch giây lúc bắt đầu")
    rec.add_argument("--cpu-times", default="", help="dòng thứ hai của `times` của bash")
    rec.add_argument("--phase", default="")
    for name, text in (
        ("export", "gộp sổ cục bộ vào shard tháng"),
        ("ci-import", "nhập lịch sử CI từ gh"),
        ("summary", "bảng theo tác vụ và lớp máy"),
    ):
        sp = sub.add_parser(name, help=text)
        sp.add_argument("--out", default=str(SHARD_DIR), help="thư mục shard")
        if name == "ci-import":
            sp.add_argument("--limit", type=int, default=200)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "record":
        return cmd_record(args)
    if args.cmd == "export":
        return cmd_export(args)
    if args.cmd == "ci-import":
        return cmd_ci_import(args)
    return cmd_summary(args)


if __name__ == "__main__":
    sys.exit(main())
