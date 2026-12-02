"""T-5224: đo cache từ `message.usage` của transcript Claude Code. Chỉ đọc; chỉ xuất số đếm, không nội dung hội thoại,
không mã phiên, không tên model.

Dùng: python3 sample.py <thư mục transcript> <tệp ra> [số phiên]
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

TTL_S = {"5m": 300, "1h": 3600}
DROP = 0.5  # lượt tỉ lệ trúng dưới ngưỡng này, sau một lượt trên ngưỡng, tính là "tụt"
MIN_TOKENS = 20000


def rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def num(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def when(row: dict[str, Any]) -> float | None:
    try:
        return datetime.fromisoformat(str(row.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def tool_chars(content: object) -> tuple[int, int]:
    """(ký tự của khối tool_result, ký tự của mọi khối) trong một dòng."""
    if isinstance(content, str):
        return 0, len(content)
    tool = total = 0
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        size = len(json.dumps(block.get("content", block.get("text", "")), ensure_ascii=False))
        total += size
        tool += size if block.get("type") == "tool_result" else 0
    return tool, total


class Tally:
    def __init__(self) -> None:
        self.seen: set[str] = set()
        self.tokens = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0}
        self.write_ttl = {"5m": 0, "1h": 0}
        self.models: set[str] = set()
        self.versions: set[str] = set()
        self.efforts: set[str] = set()
        self.duplicates = self.compactions = self.messages = 0
        self.tool_chars = self.all_chars = 0
        self.drops: list[dict[str, Any]] = []

    def read(self, path: Path) -> None:
        last: dict[str, Any] = {"ratio": None, "at": None, "model": None, "effort": None, "compacted": False}
        for row in rows(path):
            if row.get("version"):
                self.versions.add(str(row["version"]))
            if row.get("subtype") == "compact_boundary":
                self.compactions += 1
                last["compacted"] = True
            msg = row.get("message")
            if not isinstance(msg, dict):
                continue
            tool, total = tool_chars(msg.get("content"))
            self.tool_chars += tool
            self.all_chars += total
            usage, ident = msg.get("usage"), msg.get("id")
            if not isinstance(usage, dict) or not isinstance(ident, str):
                continue
            if ident in self.seen:
                self.duplicates += 1
                continue
            self.seen.add(ident)
            self.add(row, msg, usage, last)

    def add(self, row: dict[str, Any], msg: dict[str, Any], usage: dict[str, Any], last: dict[str, Any]) -> None:
        read = num(usage.get("cache_read_input_tokens"))
        write = num(usage.get("cache_creation_input_tokens"))
        fresh = num(usage.get("input_tokens"))
        total = read + write + fresh
        model, effort = msg.get("model"), row.get("effort")
        if total == 0:
            return
        self.messages += 1
        self.tokens["input"] += fresh
        self.tokens["cache_read"] += read
        self.tokens["cache_write"] += write
        self.tokens["output"] += num(usage.get("output_tokens"))
        split = usage.get("cache_creation")
        split = split if isinstance(split, dict) else {}
        for ttl in TTL_S:
            self.write_ttl[ttl] += num(split.get(f"ephemeral_{ttl}_input_tokens"))
        if isinstance(model, str):
            self.models.add(model)
        if isinstance(effort, str):
            self.efforts.add(effort)
        ratio, at = read / total, when(row)
        if last["ratio"] is not None and last["ratio"] >= DROP > ratio and total >= MIN_TOKENS:
            gap = at - last["at"] if at is not None and last["at"] is not None else None
            ttl = TTL_S["1h" if self.write_ttl["1h"] >= self.write_ttl["5m"] else "5m"]
            cause = (
                "nén"
                if last["compacted"]
                else "đổi model"
                if model != last["model"]
                else "đổi effort"
                if effort != last["effort"]
                else "nghỉ quá TTL"
                if gap is not None and gap > ttl
                else "không rõ"
            )
            self.drops.append({"cause_guess": cause, "uncached_tokens": write + fresh})
        last.update(ratio=ratio, at=at, model=model, effort=effort, compacted=False)

    def report(self) -> dict[str, Any]:
        total = self.tokens["input"] + self.tokens["cache_read"] + self.tokens["cache_write"]
        causes: dict[str, dict[str, int]] = {}
        for drop in self.drops:
            item = causes.setdefault(drop["cause_guess"], {"count": 0, "uncached_tokens": 0})
            item["count"] += 1
            item["uncached_tokens"] += drop["uncached_tokens"]
        return {
            "host": "claude-code",
            "versions": sorted(self.versions),
            "model_count": len(self.models),
            "effort_values_seen": len(self.efforts),
            "messages": self.messages,
            "duplicate_rows_dropped": self.duplicates,
            "compactions": self.compactions,
            "tokens": self.tokens,
            "cache_write_by_ttl": self.write_ttl,
            "hit_ratio": round(self.tokens["cache_read"] / total, 4) if total else "unknown",
            "hit_drops_by_guessed_cause": causes,
            "tool_result_char_share_estimate": round(self.tool_chars / self.all_chars, 4)
            if self.all_chars
            else "unknown",
        }


def session(path: Path) -> dict[str, Any]:
    main = Tally()
    main.read(path)
    subs = sorted((path.with_suffix("") / "subagents").glob("*.jsonl"))
    sub = Tally()
    for item in subs:
        sub.read(item)
    return {"main": main.report(), "subagent_files": len(subs), "subagents": sub.report() if subs else None}


def main(argv: list[str]) -> int:
    source, out = Path(argv[0]), Path(argv[1])
    wanted = int(argv[2]) if len(argv) > 2 else 5
    picked: list[dict[str, Any]] = []
    for path in sorted(source.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            result = session(path)
        except OSError as exc:
            result = {"main": "unknown", "reason": type(exc).__name__}
        if isinstance(result["main"], dict) and result["main"]["messages"] < 50:
            continue
        picked.append({"session": len(picked) + 1, **result})
        if len(picked) >= wanted:
            break
    doc = {"schema": 1, "sessions": picked, "drop_threshold": DROP, "min_tokens": MIN_TOKENS}
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
