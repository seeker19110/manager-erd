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
import tempfile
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
    "peak_tree_rss_mib": "max theo lần lấy mẫu của tổng RSS (trang × cỡ trang) cả cây tiến trình con từ /proc/<pid>/stat; "
    "lấy mẫu mỗi `sampling_interval_s` giây nên có thể hụt đỉnh ngắn hơn khoảng đó; không đo được → unknown",
    "tool_cpu_seconds": "user + system của chính công cụ đo trong mẫu (quét /proc); lớn so với cpu_seconds nghĩa là --interval quá nhỏ",
    "peak_procs": "max theo lần lấy mẫu của số tiến trình trong cây (gồm gốc)",
    "phases": "dạng gần đúng: đoạn liên tiếp có cùng tập tên tiến trình con trực tiếp của lệnh đo; `-` là không có con; "
    "không tách được chờ mạng/setup (cần nhãn pha từ launcher)",
}
PEAK_SCOPE: Final = "single_process"
PEAK_TREE_SCOPE: Final = "process_tree_sampled"
INTERVAL: Final = 0.5
PAGE_BYTES: Final = os.sysconf("SC_PAGE_SIZE")
# Tên cờ/header là bí mật khi: một đoạn (cắt theo `-` và `_`) là `auth`/`pass`/`pw`/... nguyên tên (không bắt `--author`,
# `--passthrough`, `compass`), đoạn cuối kết thúc bằng `key` (`--key`, `--ssh_key`; không bắt `--sort-keys`, `--key-file`), hoặc
# chứa từ khoá của `xt.SECRET_WORDS` (một nhà). Cắt đoạn nên tuyến tính, không có regex lồng `[\w-]*`.
SECRET_PARTS: Final = frozenset(
    {"auth", "authorization", "oauth", "bearer", "cookie", "pass", "passphrase", "pw", "pwd"}
)
SECRET_WORDS_RE: Final = re.compile(xt.SECRET_WORDS, re.IGNORECASE)
FLAG_NAME_RE: Final = re.compile(r"--?([\w-]+)")
HEADER_RE: Final = re.compile(r"\s*([\w-]+)\s*:\s*")  # `Tên-Header: giá-trị`; `xt.redact` không bắt tên có gạch nối
USER_FLAGS: Final = frozenset({"-u", "--user", "--proxy-user"})  # giá trị dạng `user:mật-khẩu`
PASSWORD_P_TOOLS: Final = frozenset({"sshpass", "docker", "podman", "skopeo", "mysql", "mysqldump", "mariadb"})
PORT_RE: Final = re.compile(r"(?:[\d.]+:)?\d+(?::\d+)?")
MIN_INTERVAL: Final = 0.05  # dưới mức này mỗi lần quét /proc (~10 µs/tiến trình) lấn CPU của lệnh đo
PSI_RE: Final = re.compile(r"^some .*\btotal=(\d+)", re.M)
SAMPLE_KEYS: Final = ("exit_code", "wall_seconds", "cpu_seconds", "cpu_utilization", "peak_rss_mib", "psi_delta_us")
Reader = Callable[[str], str]
Listing = Callable[[str], Sequence[str]]
ProcRow = tuple[int, str, int]  # ppid, comm, RSS (trang)
Point = tuple[float, int, float, str]  # giây từ lúc bắt đầu, số tiến trình, tổng RSS MiB, nhãn pha


def read_text(path: str) -> str:
    """Đọc tệp văn bản; lỗi hệ thống ném `OSError` cho người gọi quyết. Byte không phải UTF-8 thành ký tự thay thế (U+FFFD):kernel cắt
    `comm` ở 15 byte, có thể giữa một ký tự nhiều byte, và không được để mất cả nhánh cây vì thế."""
    return Path(path).read_text(encoding="utf-8", errors="replace")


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
    except (OSError, ValueError, ZeroDivisionError):
        return None


def cgroup_cpus(read: Reader = read_text) -> float | str:
    """Hạn mức cgroup v2 tính bằng số CPU: nhỏ nhất của `quota/period` trên đường từ cgroup của tiến trình
    (`/proc/self/cgroup`) lên gốc; không có hạn mức hữu hạn nào hoặc không đọc được → `unknown`."""
    try:
        line = next(ln for ln in read("/proc/self/cgroup").splitlines() if ln.startswith("0::"))
        path = line[3:].strip().rstrip("/")
    except (OSError, StopIteration):
        path = ""
    if ".." in path.split("/"):  # không đọc ra ngoài cgroupfs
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
POWER_DIR: Final = "/sys/class/power_supply"


def power_online(read: Reader = read_text, ls: Listing = os.listdir) -> bool | str:
    """Có nguồn ngoài nào đang cắm không: nguồn `type` là `Mains` hoặc `USB*` (bộ sạc USB-C báo `USB`) nào `online`
    = 1; không có nguồn nào thuộc hai loại đó đọc được → `unknown`."""
    try:
        names = sorted(ls(POWER_DIR))
    except OSError:
        return UNKNOWN
    online: list[bool] = []
    for name in names:
        try:
            kind = read(f"{POWER_DIR}/{name}/type").strip()
            if kind == "Mains" or kind.startswith("USB"):
                online.append(read(f"{POWER_DIR}/{name}/online").strip() == "1")
        except OSError:
            continue
    return any(online) if online else UNKNOWN


def conditions(env: Mapping[str, str], read: Reader = read_text, ls: Listing = os.listdir) -> dict[str, Any]:
    """Điều kiện đo ảnh hưởng số: biến khay CPU (`unset` nếu không đặt) và nguồn điện; xung nhịp không có ở WSL2."""
    return {"tray_env": {k: env.get(k, "unset") for k in TRAY_ENV}, "power_online": power_online(read, ls)}


def secret_name(name: str) -> bool:
    """Tên cờ/header (không gồm `-`/`--` đầu) có phải tên của một giá trị bí mật không."""
    parts = re.split(r"[-_]", name.lower())
    return parts[-1].endswith("key") or not SECRET_PARTS.isdisjoint(parts) or SECRET_WORDS_RE.search(name) is not None


def hides_next(tool: str, flag: str, value: str) -> bool:
    """Giá trị `value` đứng sau `flag` (của lệnh `tool`) là bí mật không. `-u`/`--user`/`--proxy-user` chỉ khi có dạng
    `user:mật-khẩu` (`python3 -u x.py` không bị che); `-p` chỉ với công cụ biết dùng `-p` cho mật khẩu và trừ khi là
    cổng (`pytest -p plugin`, `mkdir -p d`, `ssh -p 22` không bị che); cờ tên bí mật thì che trừ khi kế đó là một cờ."""
    if value.startswith("-"):
        return False
    if flag.lower() in USER_FLAGS:
        return ":" in value
    if flag == "-p":
        return tool in PASSWORD_P_TOOLS and PORT_RE.fullmatch(value) is None
    named = FLAG_NAME_RE.fullmatch(flag)
    return named is not None and secret_name(named.group(1))


def header_end(text: str) -> int:
    """Vị trí hết `Tên-Header: ` nếu `text` bắt đầu bằng một header có tên bí mật, ngược lại 0."""
    head = HEADER_RE.match(text)
    return head.end() if head and secret_name(head.group(1)) else 0


def redact_item(tool: str, prev: str, arg: str) -> str:
    """Một phần tử argv đã che, biết lệnh (`tool`) và phần tử đứng trước (`prev`, rỗng nếu là phần tử đầu); xử lý cả
    `--cờ=giá-trị` và `--header=Tên-Header: giá-trị`."""
    if hides_next(tool, prev, arg):
        return "***"
    head, eq, value = arg.partition("=") if arg.startswith("-") else (arg, "", "")
    if eq and hides_next(tool, head, value):
        return f"{head}=***"
    if eq and (end := header_end(value)):
        return f"{head}={value[:end]}***"
    end = header_end(arg)
    return f"{arg[:end]}***" if end else xt.redact(arg)


def redacted_command(argv: Sequence[str]) -> list[str]:
    """argv đã che bí mật, ba bước: (1) từng phần tử (cả `Tên-Header: giá-trị`, `--cờ=giá-trị`), và che trọn phần tử
    đứng sau một cờ bí mật đứng riêng (`--token x`); (2) chuỗi đã nối để các mẫu cờ + giá trị của `xt.redact` khớp;
    (3) tách lại — không tách được thì trả danh sách đã che ở bước 1 (giữ cấu trúc argv), không gộp thành một phần tử."""
    tool = os.path.basename(argv[0]) if argv else ""
    items = [redact_item(tool, prev, arg) for prev, arg in zip(["", *argv], argv, strict=False)]
    try:
        return shlex.split(xt.redact(shlex.join(items)))
    except ValueError:
        return items


def proc_table(read: Reader = read_text, ls: Listing = os.listdir) -> dict[int, ProcRow]:
    """Bảng ppid/comm/RSS(trang) của mọi tiến trình đọc được từ `/proc/<pid>/stat`; tiến trình vừa thoát bị bỏ."""
    rows: dict[int, ProcRow] = {}
    try:
        names = ls("/proc")
    except OSError:
        return rows
    for name in names:
        if not name.isdigit():
            continue
        try:
            head, _, tail = read(f"/proc/{name}/stat").rpartition(")")  # comm có thể chứa khoảng trắng/ngoặc
            fields = tail.split()
            rows[int(name)] = (int(fields[1]), head.partition("(")[2], int(fields[21]))
        except (OSError, IndexError, ValueError):
            continue
    return rows


def tree_snapshot(rows: Mapping[int, ProcRow], root: int) -> tuple[int, float, str] | None:
    """(số tiến trình, tổng RSS MiB, nhãn pha) của cây gốc `root`; gốc không còn trong bảng → `None`."""
    if root not in rows:
        return None
    children: dict[int, list[int]] = {}
    for pid, (ppid, _, _) in rows.items():
        children.setdefault(ppid, []).append(pid)
    seen: set[int] = set()
    queue = [root]
    while queue:
        pid = queue.pop()
        if pid not in seen:  # quét /proc không nguyên tử: pid tái dùng có thể tạo vòng
            seen.add(pid)
            queue.extend(children.get(pid, ()))
    label = ",".join(sorted({rows[p][1] for p in children.get(root, ())})) or "-"
    return len(seen), sum(rows[p][2] for p in seen) * PAGE_BYTES / 1048576, label


def phase_name(read: Reader, phase_file: str | None) -> str:
    """Tên pha lệnh đo tự khai (launcher ghi vào `XT_PHASE_FILE`); không có tệp/chưa ghi/không đọc được → rỗng."""
    if phase_file is None:
        return ""
    try:
        return read(phase_file).strip()
    except OSError:
        return ""


def watch(
    proc: subprocess.Popen[bytes],
    start: float,
    interval: float,
    read: Reader,
    ls: Listing,
    phase_file: str | None = None,
) -> list[Point]:
    """Chờ `proc` xong, cứ `interval` giây chụp cây tiến trình một lần; lệnh ngắn hơn khoảng đó thì không có điểm nào.
    Nhãn pha là tên pha lệnh đo tự khai nếu có, không thì tên tiến trình con trực tiếp."""
    points: list[Point] = []
    while True:
        try:
            proc.wait(timeout=interval)
            return points
        except subprocess.TimeoutExpired:
            snap = tree_snapshot(proc_table(read, ls), proc.pid)
            if snap is not None:
                points.append((time.monotonic() - start, snap[0], snap[1], phase_name(read, phase_file) or snap[2]))


def phases_of(points: Sequence[Point]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for at, _, _, label in points:
        if out and out[-1]["label"] == label:
            out[-1]["end_s"] = round(at, 3)
        else:
            out.append({"label": label, "start_s": round(at, 3), "end_s": round(at, 3)})
    return out


def tree_metrics(points: Sequence[Point]) -> dict[str, Any]:
    """Đỉnh RAM cả cây, đỉnh số tiến trình và các pha; không có điểm nào → `unknown` (không bao giờ `0`)."""
    if not points:
        return {"peak_tree_rss_mib": UNKNOWN, "peak_procs": UNKNOWN, "phases": UNKNOWN}
    return {
        "peak_tree_rss_mib": round(max(p[2] for p in points), 1),
        "peak_procs": max(p[1] for p in points),
        "phases": phases_of(points),
    }


def run_sample(
    argv: Sequence[str],
    applied: float,
    read: Reader = read_text,
    interval: float = INTERVAL,
    ls: Listing = os.listdir,
) -> dict[str, Any]:
    """Chạy `argv` một lần, trả một mẫu đủ `SAMPLE_KEYS`; đầu ra của lệnh bị bỏ (chỉ đo)."""
    before_psi, before_t, start = psi_snapshot(read), os.times(), time.monotonic()
    with tempfile.TemporaryDirectory(prefix="xt-baseline-") as tmp:
        phase_file = str(Path(tmp) / "phase")
        env = {**os.environ, "XT_PHASE_FILE": phase_file}
        with subprocess.Popen(list(argv), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env) as proc:
            try:
                points = watch(proc, start, interval, read, ls, phase_file)
            except BaseException:  # Ctrl-C/ngoại lệ: không để lệnh đo mồ côi (`Popen.__exit__` không kill, khác `run`)
                proc.kill()
                raise
    code = proc.returncode
    wall, after_t = time.monotonic() - start, os.times()
    cpu = (after_t.children_user - before_t.children_user) + (after_t.children_system - before_t.children_system)
    own = (after_t.user - before_t.user) + (after_t.system - before_t.system)
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    return {
        "exit_code": code,
        "wall_seconds": round(wall, 3),
        "cpu_seconds": round(cpu, 3),
        "tool_cpu_seconds": round(own, 3),
        "cpu_utilization": round(cpu / (wall * applied), 3) if wall > 0 and applied > 0 else UNKNOWN,
        "peak_rss_mib": round(rss, 1),
        **tree_metrics(points),
        "psi_delta_us": psi_delta(before_psi, psi_snapshot(read)),
    }


def build_manifest(
    label: str, argv: Sequence[str], repeat: int, read: Reader = read_text, interval: float = INTERVAL
) -> dict[str, Any]:
    grant = applied_grant(read)
    applied = effective_cpus(grant)
    samples = [run_sample(argv, applied, read, interval) for _ in range(repeat)]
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
        "peak_tree_scope": PEAK_TREE_SCOPE,
        "sampling_interval_s": interval,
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
    ap.add_argument("--interval", type=float, default=INTERVAL, help="giây giữa hai lần chụp cây tiến trình")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("command", nargs=argparse.REMAINDER, help="sau `--`")
    args = ap.parse_args(argv)
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not cmd or args.repeat < 1 or not MIN_INTERVAL <= args.interval < float("inf"):
        ap.error(f"cần lệnh sau `--`, --repeat ≥ 1 và --interval từ {MIN_INTERVAL} giây (hữu hạn)")
    manifest = build_manifest(args.label, cmd, args.repeat, interval=args.interval)
    errors = validate_manifest(manifest)
    for err in errors:
        print(f"LỖI: {err}", file=sys.stderr)
    # manifest không hợp lệ không được thành baseline: ghi sang `<out>.invalid` để không mất các mẫu đã đo (có thể
    # hàng chục phút) và còn dữ liệu tìm nguyên nhân
    target = args.out.with_name(args.out.name + ".invalid") if errors else args.out
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
