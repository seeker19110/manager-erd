"""Kiểm manifest và tổng hợp baseline A (T-5218). Chỉ stdlib; chạy `python3 -I baseline.py <manifest.json>`.

Hợp đồng ở research/2026-12-04-baseline-a-protocol.md. Số không quan sát được ghi `"unknown"`, không bao giờ 0. Tổng hợp
là hàm thuần của manifest: cùng manifest cho cùng kết quả, byte theo byte."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

Doc = dict[str, Any]
SCHEMA = 1
UNKNOWN = "unknown"
KINDS = (
    "docs",
    "cli_fix",
    "guard_bug",
    "multi_module",
    "ci_red",
    "locate_in_large_file",
    "resume_dirty_after_compact",
    "review_base_changed",
)
LAYERS = ("in", "out", "cr", "cw5", "cw1h", "rs")
OUTCOMES = ("green", "red", "cancelled")
MISS_THRESHOLD = 2  # ≥ 2/8 task thiếu ngữ cảnh (PLAN-optimize-2026-11-29 T-5218)
LOCATING_THRESHOLD = 0.30  # hoặc ≥ 30 % token dùng cho định vị
MULTIPLIER = 1.5  # ước token × 1,5 trước khi chạy (LOOP-ORCH-020)
SHA40, SHA64 = re.compile(r"[0-9a-f]{40}"), re.compile(r"[0-9a-f]{64}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+(Z|[+-][0-9]{2}:[0-9]{2})")


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _known_or_count(value: object) -> bool:
    return value == UNKNOWN or _count(value)


def _check_header(m: Doc) -> list[str]:
    errs = []
    if m.get("schema") != SCHEMA:
        errs.append(f"schema phải là {SCHEMA}")
    if not isinstance(m.get("repo_sha"), str) or not SHA40.fullmatch(m["repo_sha"]):
        errs.append("repo_sha phải là SHA 40 ký tự thường")
    for key, fields in (("host", ("name", "version")), ("config", ("model", "effort", "permission_mode", "tools"))):
        block = m.get(key)
        if not isinstance(block, dict) or not all(isinstance(block.get(f), str) and block[f] for f in fields):
            errs.append(f"{key} cần các trường chuỗi: {', '.join(fields)}")
    if not (isinstance(m.get("tokenizer"), str) and m["tokenizer"]):
        errs.append("tokenizer phải là chuỗi (ghi `unknown` nếu không biết)")
    if not (isinstance(m.get("formula"), str) and m["formula"]):
        errs.append("formula (công thức tổng hợp) phải là chuỗi")
    errs += _check_estimate(m.get("estimate"))
    return errs


def _check_estimate(est: object) -> list[str]:
    if not (isinstance(est, dict) and _count(est.get("base_tokens")) and _count(est.get("budget_tokens"))):
        return ["estimate cần base_tokens và budget_tokens (số nguyên ≥ 0)"]
    if est.get("multiplier") != MULTIPLIER:
        return [f"estimate.multiplier phải là {MULTIPLIER}"]
    if est["budget_tokens"] < est["base_tokens"] * MULTIPLIER:
        return ["estimate.budget_tokens nhỏ hơn base_tokens × 1,5"]
    return []


def _check_run(tid: str, task: Doc) -> list[str]:
    run = task.get("run")
    if run is None:
        return []
    if not isinstance(run, dict):
        return [f"{tid}: run phải là object hoặc null"]
    errs = []
    review = task.get("acceptance_review")
    started = run.get("started")
    if not (isinstance(review, dict) and review.get("verdict") == "confirmed"):
        errs.append(f"{tid}: chạy khi nghiệm thu chưa được rà độc lập xác nhận")
    elif not (isinstance(started, str) and DATE.fullmatch(started) and review.get("at", "") <= started):
        errs.append(f"{tid}: run.started phải sau thời điểm rà nghiệm thu")
    if isinstance(started, str) and str(task.get("frozen_at", "")) > started:
        errs.append(f"{tid}: nghiệm thu đóng băng sau khi đã chạy")
    if run.get("outcome") not in OUTCOMES:
        errs.append(f"{tid}: run.outcome phải thuộc {', '.join(OUTCOMES)}")
    usage = run.get("tokens")
    if not (isinstance(usage, dict) and set(usage) == set(LAYERS) and all(_known_or_count(v) for v in usage.values())):
        errs.append(f"{tid}: run.tokens cần đủ {', '.join(LAYERS)} (số nguyên ≥ 0 hoặc `unknown`)")
    for key in ("locating_tokens", "context_misses"):
        if not _known_or_count(run.get(key)):
            errs.append(f"{tid}: run.{key} phải là số nguyên ≥ 0 hoặc `unknown`")
    return errs


def _check_task(task: object) -> list[str]:
    if not isinstance(task, dict):
        return ["mỗi task phải là object"]
    tid = str(task.get("id"))
    errs = []
    if not re.fullmatch(r"B[0-9]{2}", tid):
        errs.append(f"{tid}: id phải dạng B01")
    if task.get("kind") not in KINDS:
        errs.append(f"{tid}: kind phải thuộc {', '.join(KINDS)}")
    if not (isinstance(task.get("acceptance_sha256"), str) and SHA64.fullmatch(task["acceptance_sha256"])):
        errs.append(f"{tid}: acceptance_sha256 phải là SHA-256 hex 64 ký tự")
    if not (isinstance(task.get("frozen_at"), str) and DATE.fullmatch(task["frozen_at"])):
        errs.append(f"{tid}: frozen_at phải là ISO 8601")
    return errs + _check_run(tid, task)


def validate(manifest: object) -> list[str]:
    """Danh sách lỗi (rỗng = hợp lệ)."""
    if not isinstance(manifest, dict):
        return ["manifest phải là object"]
    errs = _check_header(manifest)
    tasks = manifest.get("tasks")
    if not isinstance(tasks, list):
        return errs + ["tasks phải là danh sách"]
    for task in tasks:
        errs += _check_task(task)
    kinds = sorted(str(t.get("kind")) for t in tasks if isinstance(t, dict))
    if kinds != sorted(KINDS):
        errs.append("tasks phải đúng tám loại, mỗi loại một task")
    return errs


def _total(usage: Doc) -> int | str:
    values = list(usage.values())
    return UNKNOWN if UNKNOWN in values else sum(values)


def _share(runs: list[Doc]) -> tuple[float | None, int]:
    """(tỉ lệ token định vị trên các task biết cả hai số, số task thiếu một trong hai)."""
    pairs = [(r["locating_tokens"], _total(r["tokens"])) for r in runs]
    full = [(a, b) for a, b in pairs if isinstance(a, int) and isinstance(b, int)]
    den = sum(b for _, b in full)
    return (round(sum(a for a, _ in full) / den, 6) if den else None), len(pairs) - len(full)


def summarize(manifest: Doc) -> Doc:
    """Kết luận mở hay không mở biến thể B. Chỉ `not_open` khi cả tám task đã chạy và mọi số cần đều biết; thiếu thì
    `unknown` (hoặc `open` nếu số đã biết đã vượt ngưỡng — số chưa biết chỉ có thể làm nó lớn hơn)."""
    runs = [t["run"] for t in manifest["tasks"] if t.get("run")]
    misses = [r["context_misses"] for r in runs]
    known_misses = sum(m for m in misses if m != UNKNOWN)
    share, locating_unknown = _share(runs)
    opened = known_misses >= MISS_THRESHOLD or (share is not None and share >= LOCATING_THRESHOLD)
    complete = len(runs) == len(KINDS) and UNKNOWN not in misses and locating_unknown == 0 and share is not None
    return {
        "tasks_run": len(runs),
        "tasks_total": len(manifest["tasks"]),
        "context_misses_known": known_misses,
        "context_misses_unknown": sum(1 for m in misses if m == UNKNOWN),
        "locating_share": UNKNOWN if share is None else share,
        "locating_unknown": locating_unknown,
        "variant_b": "open" if opened else "not_open" if complete else UNKNOWN,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("dùng: baseline.py <manifest.json>", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"✗ không đọc được manifest: {type(exc).__name__}", file=sys.stderr)
        return 2
    errs = validate(manifest)
    if errs:
        print("\n".join(f"✗ {e}" for e in errs), file=sys.stderr)
        return 1
    print(json.dumps(summarize(manifest), ensure_ascii=False, sort_keys=True, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
