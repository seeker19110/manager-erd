"""Nguyên mẫu đo "CPU rảnh" và phần được cấp 70 % (chỉ stdlib). Dùng cho thí nghiệm, không phải mã của khung."""

from __future__ import annotations

import math
import os
import sys
import time


def capacity() -> float:
    n = float(len(os.sched_getaffinity(0)))
    try:
        quota, period = open("/sys/fs/cgroup/cpu.max", encoding="ascii").read().split()
        if quota != "max":
            n = min(n, int(quota) / int(period))
    except (OSError, ValueError):
        pass
    return n


def stat() -> tuple[int, int]:
    f = [int(x) for x in open("/proc/stat", encoding="ascii").readline().split()[1:9]]
    return sum(f), f[3] + f[4]  # tổng, idle + iowait


def util(window: float) -> float:
    t0, i0 = stat()
    time.sleep(window)
    t1, i1 = stat()
    return 1 - (i1 - i0) / max(1, t1 - t0)


def probe(window: float = 1.0, share: float = 0.7) -> dict[str, float]:
    n = capacity()
    u = util(window)
    host = os.cpu_count() or 1
    busy = u * host  # /proc/stat là cả máy
    free = max(0.0, n - busy)
    load1 = os.getloadavg()[0]
    try:
        psi = float(open("/proc/pressure/cpu", encoding="ascii").readline().split()[1].split("=")[1])
    except (OSError, ValueError, IndexError):
        psi = -1.0
    return {
        "n": n,
        "util": round(u, 3),
        "busy": round(busy, 2),
        "free": round(free, 2),
        "grant": math.floor(share * free),
        "load1": load1,
        "free_by_load": round(max(0.0, n - load1), 2),
        "psi10": psi,
    }


if __name__ == "__main__":
    print(probe(float(sys.argv[1]) if len(sys.argv) > 1 else 1.0))
