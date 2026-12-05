"""Thí nghiệm: quy tắc "70 % phần rảnh" với đo tức thời — tự giới hạn tuần tự, và đua khi hai việc vào cùng lúc."""

from __future__ import annotations

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import headroom

BURN = "while True: pass"


def burn(k: int) -> list[subprocess.Popen[bytes]]:
    return [subprocess.Popen([sys.executable, "-I", "-c", BURN]) for _ in range(k)]


def stop(ps: list[subprocess.Popen[bytes]]) -> None:
    for p in ps:
        p.kill()
    for p in ps:
        p.wait()


def show(label: str, d: dict[str, float]) -> None:
    print(
        f"{label:34} util={d['util']:.2f} busy={d['busy']:.2f} free={d['free']:.2f} grant={d['grant']} "
        f"load1={d['load1']:.2f} free_by_load={d['free_by_load']:.2f} psi10={d['psi10']}"
    )


running: list[subprocess.Popen[bytes]] = []
try:
    print("== E1-E3: việc vào lần lượt, mỗi việc đo rồi lấy floor(0.7 * free) ==")
    for i in range(1, 5):
        d = headroom.probe(1.0)
        show(f"việc {i} đo trước khi chạy", d)
        if d["grant"] < 1:
            print(f"việc {i}: grant=0 -> chờ")
            break
        running += burn(int(d["grant"]))
        time.sleep(2.0)  # để việc vừa vào lên tải
    show("sau cùng (tải của các việc đã nhận)", headroom.probe(1.0))
    stop(running)
    running = []
    print("== E5: độ trễ sau khi tải dừng ==")
    for t in (0, 5, 15):
        if t:
            time.sleep(t if t == 5 else 10)
        show(f"t=+{t}s sau khi dừng", headroom.probe(1.0))
    print("== E4: hai việc đo cùng lúc (không khoá) ==")
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.map(lambda _: headroom.probe(1.0), range(2))
    show("việc A", a)
    show("việc B", b)
    running += burn(int(a["grant"]) + int(b["grant"]))
    time.sleep(2.0)
    show("sau khi cả hai chạy", headroom.probe(1.0))
finally:
    stop(running)
