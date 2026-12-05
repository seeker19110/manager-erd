"""Nguyên mẫu nhận việc: khoá flock + sổ nhận chỗ (claim) + đo /proc/stat. Chỉ để thí nghiệm."""

from __future__ import annotations

import fcntl
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import headroom

LEDGER = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("claims.jsonl")
BURN = "while True: pass"


def started(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return ""


def live(lines: list[str]) -> list[dict[str, object]]:
    out = []
    for line in lines:
        try:
            c = json.loads(line)
            if started(int(c["pid"])) == c["start"]:
                out.append(c)
        except (ValueError, KeyError, TypeError):
            continue  # dòng hỏng: bỏ qua (fail-open)
    return out


def admit(share: float = 0.7, floor: int = 1) -> tuple[int, float, float]:
    with open(LEDGER, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        claims = live(f.read().splitlines())
        d = headroom.probe(1.0, share)
        held = sum(float(c["cores"]) for c in claims)  # type: ignore[arg-type]
        free = max(0.0, d["n"] - max(d["busy"], held))
        grant = math.floor(share * free)
        if grant < floor:
            grant = 0
        f.seek(0)
        f.truncate()
        for c in claims:
            f.write(json.dumps(c) + "\n")
        if grant:
            f.write(json.dumps({"pid": os.getpid(), "start": started(os.getpid()), "cores": grant}) + "\n")
        return grant, d["busy"], held


if __name__ == "__main__":
    name = sys.argv[2]
    delay = float(sys.argv[3])  # giây "khởi động nguội" trước khi thật sự dùng CPU
    grant, busy, held = admit()
    print(f"{name}: đo bận={busy:.2f} đã nhận chỗ={held:.0f} -> cấp {grant}", flush=True)
    if grant:
        time.sleep(delay)
        ps = [subprocess.Popen([sys.executable, "-I", "-c", BURN]) for _ in range(grant)]
        time.sleep(8 - delay)
        for p in ps:
            p.kill()
