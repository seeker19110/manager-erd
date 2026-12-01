"""Đo baseline CPU/RAM trên grant thật (T-5241, RM2-00; SPEC-resource-budget §2.6). Chỉ stdlib.

Chạy một lệnh `--repeat` lần và ghi manifest JSON: schema, SHA, host, toolchain, công thức, grant applied (số lõi
`sched_getaffinity` và hạn mức cgroup), mỗi mẫu có wall, CPU-time con (user+sys), đỉnh RSS và độ lệch PSI. Số không
quan sát được ghi `unknown`, không bao giờ `0`/`null`. Công cụ chỉ đo, không đổi chính sách cấp phát."""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import shlex
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

import xt

SCHEMA: Final = 1
UNKNOWN: Final = "unknown"
FORMULAS: Final = {
    "cpu_seconds": "children_user + children_system (os.times, mỗi mẫu)",
    "cpu_utilization": "cpu_seconds / (wall_seconds * applied_cpus)",
    "psi_delta_us": "total sau - total trước, dòng `some` của /proc/pressure/{cpu,memory,io}",
    "peak_rss_mib": "ru_maxrss(RUSAGE_CHILDREN)/1024; RSS lớn nhất của MỘT tiến trình con, luỹ kế qua các mẫu; không cộng các tiến trình song song",
}
PEAK_SCOPE: Final = "single_process"
PSI_RE: Final = re.compile(r"^some .*\btotal=(\d+)", re.M)
SAMPLE_KEYS: Final = ("exit_code", "wall_seconds", "cpu_seconds", "cpu_utilization", "peak_rss_mib", "psi_delta_us")
Reader = Callable[[str], str]


def read_text(path: str) -> str:
    """Đọc tệp văn bản; lỗi hệ thống ném `OSError` cho người gọi quyết."""
    return Path(path).read_text(encoding="utf-8")


def psi_total(kind: str, read: Reader = read_text) -> int | str:
    """Tổng `some` (micro giây) của một loại áp lực; không đọc được → `unknown`."""
    try:
        match = PSI_RE.search(read(f"/proc/pressure/{kind}"))
    except OSError:
        return UNKNOWN
    return int(match.group(1)) if match else UNKNOWN


def psi_snapshot(read: Reader = read_text) -> dict[str, int | str]:
    return {kind: psi_total(kind, read) for kind in ("cpu", "memory", "io")}


def psi_delta(before: Mapping[str, int | str], after: Mapping[str, int | str]) -> dict[str, int | str]:
    out: dict[str, int | str] = {}
    for kind, start in before.items():
        end = after[kind]
        out[kind] = end - start if isinstance(start, int) and isinstance(end, int) else UNKNOWN
    return out


def cgroup_quota(path: str, read: Reader) -> float | None:
    """Hạn mức `quota/period` của một cgroup; `max`, không có tệp hoặc sai định dạng → `None`."""
    try:
        quota, period = read(f"/sys/fs/cgroup{path}/cpu.max").split()
        return int(quota) / int(period)
    except (OSError, ValueError):
        return None


def cgroup_cpus(read: Reader = read_text) -> float | str:
    """Hạn mức cgroup v2 tính bằng số CPU: nhỏ nhất của `quota/period` trên đường từ cgroup của tiến trình
    (`/proc/self/cgroup`) lên gốc; không có hạn mức hữu hạn nào hoặc không đọc được → `unknown`."""
    try:
        line = next(ln for ln in read("/proc/self/cgroup").splitlines() if ln.startswith("0::"))
        path = line[3:].strip().rstrip("/")
    except (OSError, StopIteration):
        path = ""
    quotas: list[float] = []
    while True:
        quota = cgroup_quota(path, read)
        if quota is not None:
            quotas.append(quota)
        if not path:
            break
        path = path.rpartition("/")[0]
    return min(quotas) if quotas else UNKNOWN


def applied_grant(read: Reader = read_text) -> dict[str, Any]:
    """Grant thật của tiến trình: lõi cho phép chạy và hạn mức cgroup (nếu có)."""
    return {"cpus_affinity": len(os.sched_getaffinity(0)), "cgroup_cpus": cgroup_cpus(read)}


def effective_cpus(grant: Mapping[str, Any]) -> float:
    cap = grant["cgroup_cpus"]
    return float(min(grant["cpus_affinity"], cap)) if isinstance(cap, float) else float(grant["cpus_affinity"])


def mem_total_mib(read: Reader = read_text) -> int | str:
    try:
        match = re.search(r"^MemTotal:\s+(\d+) kB", read("/proc/meminfo"), re.M)
    except OSError:
        return UNKNOWN
    return int(match.group(1)) // 1024 if match else UNKNOWN


def git_sha(run: Callable[..., Any] = subprocess.run) -> str:
    """SHA `HEAD` của repo ở thư mục làm việc hiện tại (mã đang đo, không phải repo của công cụ); ngoài repo → `unknown`."""
    try:
        done = run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return UNKNOWN
    return str(done.stdout).strip() or UNKNOWN


def host_info(read: Reader = read_text) -> dict[str, Any]:
    try:
        boot = read("/proc/sys/kernel/random/boot_id").strip()
    except OSError:
        boot = UNKNOWN
    return {"kernel": os.uname().release, "boot_id": boot, "mem_total_mib": mem_total_mib(read)}


TRAY_ENV: Final = ("XT_CPU_SHARE", "XT_CPU_RESERVE", "XT_CPU_SLOTS", "XT_JOBS", "CI")
POWER_NAMES: Final = ("AC", "AC0", "AC1", "ACAD", "ADP1")


def power_online(read: Reader = read_text) -> bool | str:
    """Có cắm nguồn ngoài không (`/sys/class/power_supply/<AC>/online`); không đọc được → `unknown`."""
    for name in POWER_NAMES:
        try:
            return read(f"/sys/class/power_supply/{name}/online").strip() == "1"
        except OSError:
            continue
    return UNKNOWN


def conditions(env: Mapping[str, str], read: Reader = read_text) -> dict[str, Any]:
    """Điều kiện đo ảnh hưởng số: biến khay CPU (`unset` nếu không đặt) và nguồn điện; xung nhịp không có ở WSL2."""
    return {"tray_env": {k: env.get(k, "unset") for k in TRAY_ENV}, "power_online": power_online(read)}


def redacted_command(argv: Sequence[str]) -> list[str]:
    """argv đã che bí mật. Che trên chuỗi đã nối để cờ và giá trị đứng ở hai phần tử (`--password x`) cũng khớp mẫu;
    chuỗi che không tách lại được thì ghi nguyên chuỗi che làm một phần tử."""
    joined = xt.redact(shlex.join(argv))
    try:
        return shlex.split(joined)
    except ValueError:
        return [joined]


def run_sample(argv: Sequence[str], applied: float, read: Reader = read_text) -> dict[str, Any]:
    """Chạy `argv` một lần, trả một mẫu đủ `SAMPLE_KEYS`; đầu ra của lệnh bị bỏ (chỉ đo)."""
    before_psi, before_t, start = psi_snapshot(read), os.times(), time.monotonic()
    code = subprocess.run(list(argv), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode
    wall, after_t = time.monotonic() - start, os.times()
    cpu = (after_t.children_user - before_t.children_user) + (after_t.children_system - before_t.children_system)
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    return {
        "exit_code": code,
        "wall_seconds": round(wall, 3),
        "cpu_seconds": round(cpu, 3),
        "cpu_utilization": round(cpu / (wall * applied), 3) if wall > 0 and applied > 0 else UNKNOWN,
        "peak_rss_mib": round(rss, 1),
        "psi_delta_us": psi_delta(before_psi, psi_snapshot(read)),
    }


def build_manifest(label: str, argv: Sequence[str], repeat: int, read: Reader = read_text) -> dict[str, Any]:
    grant = applied_grant(read)
    applied = effective_cpus(grant)
    samples = [run_sample(argv, applied, read) for _ in range(repeat)]
    return {
        "schema": SCHEMA,
        "label": label,
        "sha": git_sha(),
        "host": host_info(read),
        "toolchain": {"python": sys.version.split()[0]},
        "applied_grant": grant,
        "conditions": conditions(os.environ, read),
        "command": redacted_command(argv),
        "formulas": dict(FORMULAS),
        "peak_scope": PEAK_SCOPE,
        "samples": samples,
    }


def validate_manifest(manifest: Mapping[str, Any]) -> list[str]:
    """Lỗi của manifest (rỗng = hợp lệ): thiếu khoá, `null`, hoặc mẫu thiếu trường là không hợp lệ."""
    errors = [
        f"thiếu khoá {k}"
        for k in ("schema", "sha", "host", "toolchain", "applied_grant", "formulas", "peak_scope", "samples")
        if k not in manifest
    ]
    if manifest.get("schema") != SCHEMA:
        errors.append(f"schema lạ: {manifest.get('schema')!r}")
    samples = manifest.get("samples")
    if not isinstance(samples, list) or not samples:
        errors.append("samples rỗng")
        return errors
    for i, sample in enumerate(samples):
        errors += [f"mẫu {i} thiếu {k}" for k in SAMPLE_KEYS if sample.get(k) is None]
        if sample.get("exit_code") not in (0, None):
            errors.append(f"mẫu {i} lệnh thoát {sample['exit_code']}: baseline của lệnh hỏng không hợp lệ")
    return errors


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Đo baseline CPU/RAM của một lệnh (T-5241).")
    ap.add_argument("--label", required=True)
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("command", nargs=argparse.REMAINDER, help="sau `--`")
    args = ap.parse_args(argv)
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not cmd or args.repeat < 1:
        ap.error("cần lệnh sau `--` và --repeat ≥ 1")
    manifest = build_manifest(args.label, cmd, args.repeat)
    errors = validate_manifest(manifest)
    for err in errors:
        print(f"LỖI: {err}", file=sys.stderr)
    if errors:
        return 1  # không ghi tệp: manifest không hợp lệ không được thành baseline
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
