"""Bảng cấp phát lý thuyết: các việc nặng vào lần lượt và dùng hết phần được cấp."""

from __future__ import annotations

import math


def run(n: int, floor: int, cap: int | None, pool: bool) -> tuple[list[int], int]:
    used, grants = 0, []
    limit = math.floor(0.7 * n) if pool else n
    while True:
        g = math.floor(0.7 * (n - used))
        g = min(g, limit - used, cap or g)
        if g < min(floor, n):
            return grants, n - used
        grants.append(g)
        used += g


POLICIES = (
    ("A nguyên văn", 1, False, False),
    ("B tối thiểu 2", 2, False, False),
    ("C trần n/3 + tối thiểu 2", 2, True, False),
    ("D sàn máy 30 %", 2, False, True),
)
for n in (4, 6, 8, 14, 20, 32):
    for name, floor, capped, pool in POLICIES:
        grants, left = run(n, floor, max(2, math.ceil(n / 3)) if capped else None, pool)
        print(f"n={n:2} {name:26} cấp={grants} còn={left} ({100 * left // n} %)")
