"""Thí nghiệm: việc nặng hạ ưu tiên có nhường CPU cho việc tương tác không; user thường có tự hạ được không."""

from __future__ import annotations

import os
import subprocess
import sys
import time

BURN = "while True: pass"
N = len(os.sched_getaffinity(0))


def lower(mode: str) -> None:
    if mode == "nice19":
        os.nice(19)
    elif mode == "batch":
        os.sched_setscheduler(0, os.SCHED_BATCH, os.sched_param(0))
        os.nice(19)
    elif mode == "idle":
        os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))


def burners(k: int, mode: str) -> list[subprocess.Popen[bytes]]:
    return [subprocess.Popen([sys.executable, "-I", "-c", BURN], preexec_fn=lambda: lower(mode)) for _ in range(k)]


def foreground(wall: float = 3.0) -> float:
    t0, c0 = time.monotonic(), time.process_time()
    while time.monotonic() - t0 < wall:
        pass
    return (time.process_time() - c0) / (time.monotonic() - t0)


def wake_latency(rounds: int = 200) -> float:
    worst = 0.0
    for _ in range(rounds):
        t0 = time.monotonic()
        time.sleep(0.005)
        worst = max(worst, time.monotonic() - t0 - 0.005)
    return worst * 1000


print(f"n={N} uid={os.getuid()}")
for mode in ("none", "nice0", "nice19", "batch", "idle"):
    ps = [] if mode == "none" else burners(2 * N, mode)
    time.sleep(1.0)
    try:
        share = foreground()
        lat = wake_latency()
    finally:
        for p in ps:
            p.kill()
        for p in ps:
            p.wait()
    print(
        f"nền={mode:7} ({0 if mode == 'none' else 2 * N} tiến trình đốt CPU): việc tương tác nhận {share:.2f} nhân; trễ thức dậy tệ nhất {lat:.1f} ms"
    )

print("== user thường (uid 65534) tự hạ ưu tiên ==")
code = (
    "import os\n"
    "os.setgid(65534); os.setuid(65534)\n"
    "for name, fn in (('nice 10', lambda: os.nice(10)),\n"
    "                 ('SCHED_BATCH', lambda: os.sched_setscheduler(0, os.SCHED_BATCH, os.sched_param(0))),\n"
    "                 ('SCHED_IDLE', lambda: os.sched_setscheduler(0, os.SCHED_IDLE, os.sched_param(0))),\n"
    "                 ('nice -5 (tăng lại)', lambda: os.nice(-15))):\n"
    "    try:\n"
    "        fn(); print(name, 'OK')\n"
    "    except OSError as e:\n"
    "        print(name, 'LỖI', e.strerror)\n"
)
print(subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True).stdout)
