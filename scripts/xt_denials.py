"""Sổ từ chối của bộ phân loại Auto (T-5261, D-721): hook `PermissionDenied` ghi mỗi lần một dòng siêu dữ liệu vào
`.autopilot/denials.jsonl` (Git bỏ qua). Chỉ quan sát: không bao giờ in `retry`, không chặn, mọi lỗi nuốt (fail-open).
Không lưu nguyên `tool_input` (lệnh bị chặn dễ chứa bí mật): chỉ tên chương trình và lệnh con đã che, cùng băm của lời
gọi. Số đếm là ước lượng chặn trên: sổ không thấy lần gọi được cho qua nên không biết chuỗi liên tiếp thật."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
from pathlib import Path
from types import ModuleType
from typing import Any

Doc = dict[str, Any]
SCHEMA = 1
FILE = "denials.jsonl"
LABEL_RE = re.compile(r"\[([^\[\]\n]{1,80})\]")  # nhãn đầu tiên trong `[...]` của lý do
UNAVAILABLE = "Classifier unavailable"
ASSIGN_RE = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*=")
REMIND_SESSION = 3  # Stop hook nhắc khi phiên hiện tại có ≥ 3 lần bị chặn (ngưỡng hộp thoại: 3 liên tiếp)
REMIND_TOTAL = 20  # hoặc tổng của sổ ≥ 20 (ngưỡng hộp thoại: 20 cộng dồn trong phiên)
SCAN_CAP = 5000  # chỉ đọc 5000 dòng cuối của sổ


def _text(value: object, cap: int = 200) -> str:
    return value[:cap] if isinstance(value, str) else ""


def kind_of(reason: str) -> tuple[str, str]:
    """(loại, nhãn): `unavailable` khi bộ phân loại không chạy; `verdict` khi lý do có nhãn `[...]`; còn lại `no_verdict`."""
    if UNAVAILABLE in reason:
        return "unavailable", ""
    hit = LABEL_RE.search(reason)
    return ("verdict", hit.group(1).strip()) if hit else ("no_verdict", "")


def program_of(core: ModuleType, tool: str, tool_input: object) -> str:
    """Tên chương trình và lệnh con của lệnh Bash (bỏ gán biến đầu lệnh), đã che bí mật; tool khác → rỗng."""
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    if tool != "Bash" or not isinstance(cmd, str):
        return ""
    try:
        words = shlex.split(cmd.split("\n", 1)[0], comments=True)
    except ValueError:
        words = cmd.split()
    words = [w for w in words if not ASSIGN_RE.match(w)][:2]
    if len(words) == 2 and words[1].startswith("-"):
        words = words[:1]
    return str(core.redact(" ".join(Path(w).name if i == 0 else w for i, w in enumerate(words))))[:80]


def digest(tool: str, tool_input: object) -> str:
    """Băm (16 ký tự hex) của tên tool và đầu vào — nhận ra lần thử lặp mà không lưu nội dung."""
    try:
        raw = json.dumps([tool, tool_input], sort_keys=True, ensure_ascii=False, default=str)
    except (ValueError, RecursionError):
        raw = repr(tool)
    return hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:16]


def build(core: ModuleType, payload: Doc, at: str) -> Doc:
    """Bản ghi một lần từ chối từ payload `PermissionDenied` (hooks: `tool_name`, `tool_input`, `reason`, `session_id`,
    `agent_id`/`agent_type` khi trong subagent, `permission_mode`)."""
    tool = _text(payload.get("tool_name"), 120) or "?"
    kind, label = kind_of(_text(payload.get("reason"), 2000))
    agent = _text(payload.get("agent_id"), 80)
    return {
        "schema": SCHEMA,
        "at": at,
        "session": _text(payload.get("session_id"), 80),
        "agent": agent or "main",
        "agent_type": _text(payload.get("agent_type"), 80),
        "mode": _text(payload.get("permission_mode"), 40),
        "tool": tool,
        "kind": kind,
        "label": str(core.redact(label)),
        "program": program_of(core, tool, payload.get("tool_input")),
        "digest": digest(tool, payload.get("tool_input")),
    }


def record(core: ModuleType, base: Path, payload_text: str) -> None:
    """Ghi một dòng; payload không phải object JSON hoặc lỗi I/O → bỏ qua (hook luôn exit 0, không in gì)."""
    try:
        payload = json.loads(payload_text or "{}")
    except (ValueError, RecursionError):
        return
    if not isinstance(payload, dict):
        return
    try:
        (base / ".autopilot").mkdir(exist_ok=True)
        line = json.dumps(build(core, payload, core.now_iso()), ensure_ascii=False, sort_keys=True)
        core._append_line(base, FILE, line)
    except OSError:
        return


def read(base: Path) -> list[Doc]:
    """Các bản ghi hợp lệ của sổ (tối đa `SCAN_CAP` dòng cuối); thiếu/hỏng → rỗng."""
    try:
        lines = (base / ".autopilot" / FILE).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    rows = []
    for line in lines[-SCAN_CAP:]:
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict) and row.get("schema") == SCHEMA:
            rows.append(row)
    return rows


def summary(base: Path, session: str = "") -> Doc:
    """Tổng của sổ, số của phiên (`session`, mặc định phiên của dòng cuối) — chặn trên của chuỗi liên tiếp — và số theo
    nhãn. Không có `remaining`: ngưỡng thật đếm cả lần cho qua mà sổ không thấy."""
    rows = read(base)
    cur = session or (str(rows[-1].get("session") or "") if rows else "")
    labels: dict[str, int] = {}
    for row in rows:
        key = str(row.get("label") or row.get("kind") or "?")
        labels[key] = labels.get(key, 0) + 1
    in_session = [r for r in rows if cur and r.get("session") == cur]
    return {
        "total": len(rows),
        "session": cur,
        "session_total": len(in_session),
        "subagent_total": sum(1 for r in in_session if r.get("agent") != "main"),
        "labels": dict(sorted(labels.items(), key=lambda kv: (-kv[1], kv[0]))),
        "last_at": rows[-1].get("at") if rows else None,
        "upper_bound": True,
    }


def status_notes(base: Path, session: str = "") -> list[str]:
    """Một dòng cho `loop status`; sổ rỗng → không dòng."""
    s = summary(base, session)
    if not s["total"]:
        return []
    top = ", ".join(f"{k} ×{v}" for k, v in list(s["labels"].items())[:3])
    return [
        f"bộ phân loại Auto đã từ chối {s['total']} lần (phiên này ≤ {s['session_total']}, subagent "
        f"{s['subagent_total']}; ước lượng chặn trên, gần nhất {s['last_at']}): {top}"
    ]


def stop_reminder(base: Path, session: str = "") -> str:
    """Lời nhắc (có dấu cách đầu, nối sau lý do của Stop hook) khi phiên này hoặc tổng sổ chạm ngưỡng; rỗng khi chưa."""
    s = summary(base, session)
    if s["session_total"] < REMIND_SESSION and s["total"] < REMIND_TOTAL:
        return ""
    return (
        f" ⚠ bộ phân loại Auto đã từ chối {s['session_total']} lần trong phiên này ({s['total']} lần trong sổ) — "
        "bị chặn là kết luận (LOOP-STOP-025): không thử biến thể, `loop defer`/`loop block`; Auto có thể treo ở hộp thoại "
        "sau 3 lần liên tiếp hoặc 20 lần cộng dồn."
    )
