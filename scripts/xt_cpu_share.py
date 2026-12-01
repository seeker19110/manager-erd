"""Khay CPU dùng chung theo máy cho việc nặng (T-5082; D-629 khay, D-630 cổng tải; ADR-0112). Chỉ stdlib.

`jobs [--fallback X]` in số tiến trình một việc nặng được dùng. `run [--head] -- <lệnh>` chờ khay nhận, đăng ký, đặt
`XT_JOBS` theo phần được cấp, giới hạn nhân bằng affinity (khi hệ có và việc đã nhận ngân sách), hạ ưu tiên (`nice`) việc
không phải PR đầu hàng, chạy lệnh, xoá đăng ký, trả đúng mã thoát của lệnh (lệnh chết vì tín hiệu thì chết theo cùng tín
hiệu). `probe` in dấu khi khay dùng được (dev-task.sh hỏi trước khi bọc).

Công thức, với n = số nhân hiệu dụng (affinity, cắt theo quota cgroup v2): reserve = ceil(n/8) (0 khi n = 1), slots =
max(1, n // 4), usable = n − reserve. Mỗi việc chỉ lấy phần còn trống sau khi trừ mọi lease đang chạy.
Cổng tải: áp lực = MAX(CPU bận thật từ /proc/stat qua 0,5 s, loadavg 1 phút / n, PSI `some avg10` / 100), 1,0 = bão hoà;
đóng khi vượt ngưỡng cao (85 %), mở lại khi xuống dưới ngưỡng thấp (cao − 15 điểm); luôn nhận khi khay trống. Việc của
PR đầu hàng bỏ qua cổng tải và có tối đa một suất bổ sung trong ngân sách CPU. Bị từ chối thì chờ lùi dần, không hạn thời gian,
và dậy sớm khi có lease được trả (T-5238). Mẫu CPU lấy ngoài khoá; trong khoá chỉ dùng khi còn mới và khớp trạng thái khay.

Fail-open về luồng: `XT_CPU_SHARE=off` (mặc định ở CI, `XT_CPU_SHARE=on` bật lại), nền tảng không có `fcntl` thì chạy lệnh như cũ. Khay hỏng dừng trước khi chạy lệnh;
khi lệnh đã chạy, khay giữ mã thoát của lệnh.

Giao thức sổ (T-5239, `xt_resource_registry.py`): lease mang nonce/boot/epoch/phiên/chuỗi/pha và target/applied; lease chỉ
rời sổ khi không còn hậu duệ mang dấu lease (supervisor bị SIGKILL, `setsid`, TTY, leader thoát trước) — còn thì
`RECOVERY_REQUIRED`; `XT_CPU_SHARE_ID` chỉ được tin khi trỏ lease sống của một tổ tiên.

Chính sách (ADR-0121): mặc định `baseline` = ADR-0113 ở trên. `XT_CPU_POLICY=fair` (opt-in tới khi T-5244 kết luận):
máy dưới 6 CPU hiệu dụng không điều phối (D-683, như khay tắt); từ 6 CPU, mỗi phiên (lease không khai phiên: mỗi lease)
nhận phần max-min theo nhu cầu `XT_JOBS` (`xt_resource_policy.fair_split`), chạy một mình được dùng cả `usable`; việc mới
chưa đủ phần thì hạ target lease đơn của phiên khác (cập nhật chờ ack, phần trả rời sổ khi ack hoặc lệnh kết thúc); PR
đầu hàng chỉ được nhường khi phiên của nó còn dưới phần công bằng.

Adapter (T-5243): `checkpoint PID PHA CAPABILITY` ở ranh giới pha của lệnh do khay chạy — `fair` ack phần trả, nâng lại
target khi phiên kia bỏ đi và ghim lại affinity; `XT_RESOURCE_MANIFEST` ghi launcher → hồ sơ → lease → pha → trả; `paths`
in danh mục đường chạy (SPEC-resource-budget §2.4)."""

from __future__ import annotations

import ctypes
import importlib
import json
import math
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from types import FrameType
from typing import Any

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` không tự thêm thư mục của script

import xt_resource_registry as reg

PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")
PSI = PROC / "pressure" / "cpu"
STAT = PROC / "stat"
SAMPLE = 0.5  # giây giữa hai lần đọc /proc/stat (khoảng lấy mẫu mức dùng CPU)
MARK = "xt-cpu-share-ok"
HIGH = 0.85  # D-630: ngưỡng cao mặc định, tỉ lệ so với mức bão hoà
GAP = 0.15  # ngưỡng thấp = cao − GAP (trễ, không dao động)
NICE = 5  # việc không phải PR đầu hàng chạy thấp hơn phiên tương tác và việc đầu hàng
FIRST_WAIT = 1.0
MAX_WAIT = 30.0
GROUP_POLL = 0.05
PR_SET_CHILD_SUBREAPER = 36
PR_GET_CHILD_SUBREAPER = 37
JOB = "job-"
WAIT = "wait-"
CLOSED = "gate-closed"
LOCK = "tray.lock"
JOBS_RE = re.compile(r"[1-9][0-9]{0,5}")  # như `test_jobs()` của dev-task.sh
INT_RE = re.compile(r"[0-9]{1,6}")
PID_RE = re.compile(r"[0-9]{1,10}")  # pid_max của Linux tới 4 194 304 (7 chữ số)
PCT_RE = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,3})?")
AVG10_RE = re.compile(r"^some\b.*?\bavg10=([0-9]{1,3}(?:\.[0-9]+)?)(?:\s|$)", re.M)
FORWARD = frozenset({"SIGINT", "SIGTERM", "SIGHUP"})
DEPTH = 64  # trần độ sâu khi lần ngược tiến trình cha
LOCK_POLL = 0.05
FRESH = 2.0  # giây: mẫu CPU lấy ngoài khoá cũ hơn mức này thì lấy lại (T-5238)
SAMPLE_TRIES = 3  # số lần lấy mẫu ngoài khoá trước khi đo trong khoá như cũ
WAKE_POLL = 0.25  # giây giữa hai lần waiter xem có lease vừa được trả
RELEASED = "released"
POLICY = "XT_CPU_POLICY"
MANIFEST = "XT_RESOURCE_MANIFEST"  # tệp JSON lines chứng minh đường chạy (T-5243)
LAUNCHER = "XT_RESOURCE_LAUNCHER"
CAPABILITY = "XT_RESOURCE_CAPABILITY"
# Capability của workload (SPEC §2.2 `malleable`): `phase` = co giãn ở ranh giới pha (gọi `checkpoint`); `xt_jobs` =
# dùng `XT_JOBS` lúc khởi động; `none` = không có worker co giãn. Không khai → `unknown` (lớp H, không chèn cờ).
CAPABILITIES = frozenset({"phase", "xt_jobs", "none"})


class AdmissionExpired(ValueError):
    """Hết hạn chờ trước khi khay cấp lease."""


class PolicyMissing(ValueError):
    """`XT_CPU_POLICY=fair` mà thiếu `xt_resource_policy.py` cạnh module này (bản cài thiếu tệp)."""


def remaining(deadline: float, why: str) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise AdmissionExpired(f"hết thời gian chờ tài nguyên: {why}")
    return left


def log(msg: str) -> None:
    print(f"[xt-cpu] {msg}", file=sys.stderr, flush=True)


@dataclass(frozen=True)
class Shape:
    """Hình dạng máy cho khay: số nhân hiệu dụng, phần dành, số việc tối đa, phần dùng được, mã các nhân."""

    n: int
    reserve: int
    slots: int
    usable: int
    cpus: tuple[int, ...]
    fair: bool = False  # ADR-0121: chế độ `fair_shared` (opt-in)


@dataclass(frozen=True)
class Seen:
    """Những gì khay thấy lúc một việc xin vào."""

    active: int
    slots: int
    head: bool
    head_waiting: bool
    pressure: float | None
    closed: bool


@dataclass(frozen=True)
class Stale:
    """Cổng tải cần mẫu CPU mới cho trạng thái khay `generation`."""

    generation: tuple[str, ...]


@dataclass(frozen=True)
class Sample:
    """Mẫu áp lực CPU lấy ngoài khoá, kèm trạng thái khay lúc quyết định đo và thời điểm đo xong."""

    pressure: float | None
    generation: tuple[str, ...]
    at: float


@dataclass(frozen=True)
class Job:
    cpus: tuple[int, ...]
    jobs: int
    nested: bool = False
    owner: int = field(default=0, compare=False)  # PID chủ lease (0 → tiến trình này)
    tag: str = field(default="", compare=False)  # nonce của lease (giao thức 2)


def off(env: Mapping[str, str]) -> bool:
    """Khay và cổng tắt: `XT_CPU_SHARE=off`; hoặc đang ở CI (`CI` đặt, khác `false`/`0` — runner dành riêng cho một việc)
    mà không có `XT_CPU_SHARE=on`."""
    mode = env.get("XT_CPU_SHARE", "").strip().lower()
    if mode in ("off", "on"):
        return mode == "off"
    return env.get("CI", "").strip().lower() not in ("", "false", "0")


def fair_policy(env: Mapping[str, str]) -> bool:
    """`XT_CPU_POLICY`: rỗng hoặc `baseline` → ADR-0113 (mặc định); `fair` → chia công bằng có mượn (ADR-0121); giá trị
    khác → lỗi cấu hình, không âm thầm chọn một chính sách."""
    raw = env.get(POLICY, "").strip().lower()
    if raw in ("", "baseline"):
        return False
    if raw == "fair":
        return True
    raise ValueError(f"{POLICY} không hợp lệ ({raw[:32]!r}): cần `baseline` hoặc `fair`")


def env_int(env: Mapping[str, str], key: str, low: int) -> int | None:
    raw = env.get(key, "").strip()
    return int(raw) if INT_RE.fullmatch(raw) and int(raw) >= low else None


def env_ratio(env: Mapping[str, str], key: str) -> float | None:
    raw = env.get(key, "").strip()
    return float(raw) / 100 if PCT_RE.fullmatch(raw) else None


def user_jobs(env: Mapping[str, str]) -> int | None:
    raw = env.get("XT_JOBS", "")
    return int(raw) if JOBS_RE.fullmatch(raw) else None


def cpu_ids() -> list[int]:
    """Mã các nhân tiến trình được chạy: affinity khi hệ có (WSL/container có thể đã giới hạn), không thì cpu_count."""
    get = getattr(os, "sched_getaffinity", None)
    ids = sorted(get(0)) if get is not None else []
    return ids or list(range(os.cpu_count() or 1))


def cgroup_paths(proc: Path, root: Path) -> tuple[Path, ...]:
    """Nhóm cgroup v2 hiện hành và các nhóm cha nhìn thấy từ mount."""
    try:
        lines = (proc / "self" / "cgroup").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    rel = next((Path(line[3:].lstrip("/")) for line in lines if line.startswith("0::")), None)
    if rel is None or ".." in rel.parts:
        return ()
    group = root / rel
    return (group, *(p for p in group.parents if p == root or root in p.parents))


def cpu_limit(group: Path) -> Fraction | None:
    try:
        limit, period = map(int, (group / "cpu.max").read_text(encoding="ascii").split())
    except (OSError, ValueError):
        return None
    return Fraction(limit, period) if limit > 0 and period > 0 else None


def quota(proc: Path = PROC, cgroup: Path = CGROUP) -> Fraction | None:
    limits = [value for group in cgroup_paths(proc, cgroup) if (value := cpu_limit(group)) is not None]
    return min(limits, default=None)


def memory_kib(proc: Path = PROC, cgroup: Path = CGROUP) -> int | None:
    """RAM còn khả dụng theo hệ điều hành và các hạn mức cgroup v2 đọc được."""
    headrooms = []
    try:
        available = re.search(r"^MemAvailable:[ \t]+([0-9]+) kB$", (proc / "meminfo").read_text(), re.M)
        if available:
            headrooms.append(int(available[1]))
    except OSError:
        pass
    for group in cgroup_paths(proc, cgroup):
        try:
            maximum = int((group / "memory.max").read_text(encoding="ascii"))
            current = int((group / "memory.current").read_text(encoding="ascii"))
        except (OSError, ValueError):
            continue
        if maximum >= 0 and current >= 0:
            headrooms.append(max(0, maximum - current) // 1024)
    return min(headrooms, default=None)


def shape(env: Mapping[str, str], ids: Sequence[int] | None = None, cores: Fraction | int | None = None) -> Shape:
    cpus = tuple(cpu_ids() if ids is None else ids)
    n = max(1, min(len(cpus), math.floor(cores)) if cores else len(cpus))
    reserve = env_int(env, "XT_CPU_RESERVE", 0)
    reserve = min(n - 1, (0 if n == 1 else math.ceil(n / 8)) if reserve is None else reserve)
    slots = env_int(env, "XT_CPU_SLOTS", 1) or max(1, n // 4)
    return Shape(n, reserve, slots, n - reserve, cpus)


def share(usable: int, active: int) -> int:
    """Phần nhân của một việc khi `active` việc đang chạy (kể cả việc này)."""
    return max(min(2, usable), min(math.ceil(2 * usable / 3), usable // max(1, active)))


def thresholds(env: Mapping[str, str]) -> tuple[float, float]:
    high = env_ratio(env, "XT_CPU_HIGH")
    high = HIGH if high is None else high
    low = env_ratio(env, "XT_CPU_LOW")
    return high, min(high, max(0.0, high - GAP) if low is None else low)


def psi(path: Path = PSI) -> float | None:
    """PSI `some avg10` (phần trăm thời gian có ít nhất một tác vụ chờ nhân trong 10 s) quy về [0, 1]; hỏng → None."""
    try:
        found = AVG10_RE.search(path.read_text(encoding="ascii"))
    except (OSError, UnicodeDecodeError):
        return None
    value = float(found[1]) / 100 if found else None
    return value if value is not None and value <= 1 else None


def loadavg(n: int) -> float | None:
    try:
        return os.getloadavg()[0] / n
    except (OSError, AttributeError):
        return None


def stat_sample(path: Path) -> tuple[int, int] | None:
    """(tổng, rảnh) từ dòng `cpu` tổng của /proc/stat — rảnh = idle + iowait; hỏng/thiếu → None."""
    try:
        fields = path.read_text(encoding="ascii").splitlines()[0].split()
        values = [int(v) for v in fields[1:9]]
    except (OSError, UnicodeDecodeError, IndexError, ValueError):
        return None
    if fields[0] != "cpu" or len(values) < 5 or min(values) < 0:
        return None
    return sum(values), values[3] + values[4]


def cpu_busy(path: Path = STAT, sleep: Callable[[float], None] = time.sleep) -> float | None:
    """Phần CPU bận thật giữa hai lần đọc /proc/stat cách nhau SAMPLE giây (khoảng lấy mẫu, không phải hạn của việc)."""
    first = stat_sample(path)
    if first is None:
        return None
    sleep(SAMPLE)
    second = stat_sample(path)
    if second is None:
        return None
    total, idle = second[0] - first[0], second[1] - first[1]
    return min(1.0, max(0.0, (total - idle) / total)) if total > 0 else None


def pressure(
    n: int, psi_path: Path = PSI, stat_path: Path = STAT, sleep: Callable[[float], None] = time.sleep
) -> float | None:
    """Áp lực = MAX(CPU bận thật, loadavg 1 phút / n, PSI some avg10 / 100), mỗi tín hiệu thiếu/hỏng thì bỏ; thiếu cả ba
    → None (bỏ qua cổng)."""
    found = [v for v in (cpu_busy(stat_path, sleep), loadavg(n), psi(psi_path)) if v is not None]
    return max(found) if found else None


def gate_closed(p: float | None, closed: bool, high: float, low: float) -> bool:
    """Trễ hai ngưỡng: đóng khi vượt `high`, mở khi dưới `low`; không đo được → giữ trạng thái."""
    if p is None:
        return closed
    return p > high or (closed and p >= low)


def decide(seen: Seen, high: float, low: float) -> tuple[bool, bool, str]:
    """(nhận?, trạng thái cổng sau lần đo, lý do từ chối)."""
    closed = gate_closed(seen.pressure, seen.closed, high, low)
    if seen.head_waiting and not seen.head:
        return False, closed, "nhường việc của PR đầu hàng đang chờ"
    slots = seen.slots + int(seen.head)
    if seen.active >= slots:
        return False, closed, f"khay đầy ({seen.active}/{slots} việc)"
    if seen.head or seen.active == 0 or seen.pressure is None or not closed:
        return True, closed, ""
    return False, closed, f"áp lực CPU {seen.pressure:.0%} (nhận lại khi dưới {low:.0%})"


def contending(seen: Seen) -> bool:
    """`fair`: việc xin có tính vào phần chia (được hạ target phiên khác) không — có, trừ khi nhường PR đầu hàng hay khay
    đầy. Cổng tải đóng vẫn tính: chỉ hạ target, không cấp thêm (ADR-0121 mục 4; phần mượn không thành quyền giữ)."""
    return not (seen.head_waiting and not seen.head) and seen.active < seen.slots + int(seen.head)


def pick(cpus: Sequence[int], reserve: int, taken: Sequence[Sequence[int]], k: int) -> tuple[int, ...]:
    """Chọn nhân chưa được cấp, ngoài phần dành."""
    leased = {cpu for group in taken for cpu in group}
    return tuple(cpu for cpu in cpus[reserve:] if cpu not in leased)[:k]


def units(live: Sequence[Mapping[str, Any]]) -> int:
    """Số đơn vị chia: mỗi phiên đã khai một đơn vị; lease không khai phiên mỗi lease một đơn vị (như trước T-5239)."""
    sessions = [e.get("session", reg.UNKNOWN) for e in live]
    named = {s for s in sessions if isinstance(s, str) and s != reg.UNKNOWN}
    return len(named) + sum(1 for s in sessions if not isinstance(s, str) or s == reg.UNKNOWN)


def domain_usable(sh: Shape, live: Sequence[Mapping[str, Any]]) -> int:
    low: int = min([sh.usable, *(e.get("usable", sh.usable) for e in live)])
    return low


def unit_key(e: Mapping[str, Any]) -> tuple[str, str]:
    """Đơn vị chia công bằng: phiên đã khai, không thì từng lease (như `units`)."""
    s = e.get("session", reg.UNKNOWN)
    return ("s", s) if isinstance(s, str) and s != reg.UNKNOWN else ("p", str(e["pid"]))


def want(e: Mapping[str, Any]) -> int:
    """Nhu cầu của lease (`want` = `XT_JOBS` hoặc `usable` lúc xin); lease không ghi → phần đang giữ (không nở thêm)."""
    w = e.get("want")
    return w if reg.count(w, 1) else int(e["jobs"])


Units = list[tuple[list[dict[str, Any]], int]]


def fair_targets(
    usable: int, live: Sequence[dict[str, Any]], requested: int | None, session: str
) -> tuple[int, Units, int]:
    """`fair_shared` (ADR-0121): (phần còn được nhận của phiên xin, [(lease của mỗi phiên khác, target)], phần công bằng
    ngang quyền `usable // max(2, số phiên)` — chạy một mình thì phần vượt nửa `usable` là phần sẽ trả khi phiên thứ hai
    tới, nên công bố là mượn trước khi dùng, SPEC §2.2/§2.3)."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for e in live:
        groups.setdefault(unit_key(e), []).append(e)
    mine = groups.pop(("s", session), []) if session != reg.UNKNOWN else []
    others = list(groups.values())
    wants = [sum(want(e) for e in g) for g in others]
    import xt_resource_policy as rp  # chỉ chế độ `fair` cần; `baseline` không phụ thuộc module này

    targets = rp.fair_split([*wants, sum(want(e) for e in mine) + (requested or usable)], usable)
    own = targets[-1] - sum(e["jobs"] for e in mine)
    return own, list(zip(others, targets[:-1], strict=True)), usable // max(2, len(others) + 1)


def worker_budget(
    sh: Shape, live: Sequence[dict[str, Any]], requested: int | None, session: str = reg.UNKNOWN
) -> tuple[int, ...]:
    """Phần còn trống tính theo số worker đã cấp và các CPU khả dụng của lượt này. Chuỗi thêm của cùng phiên dùng chung
    phần của phiên, không thành suất mới (SPEC-resource-budget §2.5 mục 2). `fair`: trần là phần max-min của phiên."""
    usable = domain_usable(sh, live)
    remaining = usable - sum(e["jobs"] for e in live)
    if sh.fair:
        cap = fair_targets(usable, live, requested, session)[0]
    else:
        mine = [e for e in live if session != reg.UNKNOWN and e.get("session") == session]
        cap = share(sh.usable, units(live) + (0 if mine else 1)) - sum(e["jobs"] for e in mine)
    count = max(0, min(remaining, cap, requested or cap))
    # `fair`: lease đã ack trả phần mượn chỉ còn giữ `jobs` CPU đầu danh sách của nó; phần sau cấp lại được.
    taken = [e["cpus"][: e["jobs"]] if sh.fair else e["cpus"] for e in live]
    return pick(sh.cpus, sh.reserve, taken, count)


def memory_workers(
    headroom_kib: int | None, reserve_mib: int, cost_mib: int, live: Sequence[dict[str, Any]]
) -> int | None:
    """Trừ toàn bộ giữ chỗ khi chưa đo được mức sử dụng theo từng cây tiến trình."""
    if headroom_kib is None:
        return None
    reserved = sum(int(e.get("memory_mib", 0) or e["jobs"] * cost_mib) for e in live)
    return max(0, (headroom_kib // 1024 - reserve_mib - reserved) // cost_mib)


Memory = tuple[int, int] | None  # (MiB mỗi worker, MiB dành) khi bật ước lượng RAM (ADR-0113)
RAM_RESERVE = 512  # MiB dành mặc định khi bật ước lượng RAM (ADR-0113)


def memory_budget(env: Mapping[str, str]) -> Memory:
    """`XT_RESOURCE_RAM_PER_WORKER` bật ước lượng RAM; `XT_RESOURCE_RAM_RESERVE` mặc định 512 MiB (ADR-0113)."""
    cost = env_int(env, "XT_RESOURCE_RAM_PER_WORKER", 1)
    return (cost, ram_reserve(env)) if cost else None


def ram_reserve(env: Mapping[str, str]) -> int:
    reserve = env_int(env, "XT_RESOURCE_RAM_RESERVE", 0)
    return RAM_RESERVE if reserve is None else reserve


def tray_dir(env: Mapping[str, str]) -> Path:
    base = env.get("XDG_CACHE_HOME", "")
    root = Path(base) if os.path.isabs(base) else Path(os.path.expanduser("~")) / ".cache"
    return root / "xt-cpu"


def acquire(fd: int, deadline: float | None) -> None:
    fcntl = importlib.import_module("fcntl")
    if deadline is None:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return
    while True:
        remaining(deadline, "khay CPU đang bị khoá")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            time.sleep(min(LOCK_POLL, remaining(deadline, "khay CPU đang bị khoá")))
        else:
            remaining(deadline, "khay CPU đang bị khoá")
            return


@contextmanager
def locked(d: Path, deadline: float | None = None) -> Iterator[None]:
    """Khoá độc quyền của khay (`flock`: tiến trình chết thì hệ tự nhả)."""
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = d.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError(f"quyền thư mục khay CPU không hợp lệ: {d}")
    fd = os.open(d / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        acquire(fd, deadline)
        yield
    finally:
        os.close(fd)


def proc_stat(pid: int, proc: Path = PROC) -> list[str]:
    """Các trường sau `comm` của /proc/<pid>/stat, bắt đầu ở trường 3 của proc_pid_stat(5)."""
    try:
        raw = (proc / str(pid) / "stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return raw.rpartition(")")[2].split()


def started(pid: int, proc: Path = PROC) -> str | None:
    fields = proc_stat(pid, proc)
    return fields[19] if len(fields) > 19 else None


def alive(pid: int, start: object, proc: Path = PROC) -> bool:
    """PID còn sống và đúng tiến trình đã đăng ký (cùng thời điểm khởi động khi /proc có); zombie tính là chết."""
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False  # PID vượt giới hạn int của hệ điều hành không thể là tiến trình đang sống
    except PermissionError:
        pass
    fields = proc_stat(pid, proc)
    if fields[:1] == ["Z"]:
        return False
    now = fields[19] if len(fields) > 19 else None
    return start is None or now is None or now == start


def ancestors(pid: int, proc: Path = PROC) -> set[int]:
    out: set[int] = set()
    for _ in range(DEPTH):
        fields = proc_stat(pid, proc)
        if len(fields) < 2 or not PID_RE.fullmatch(fields[1]) or int(fields[1]) <= 1:
            break
        pid = int(fields[1])
        out.add(pid)
    return out


def parent_lease(live: Sequence[dict[str, Any]], parents: set[int]) -> dict[str, Any] | None:
    """Lease của tổ tiên. Bỏ lease RECOVERY_REQUIRED: chủ của nó đã chết, PID có thể đã bị tiến trình khác tái dùng, nên
    không được trao envelope/nonce cũ cho con của chủ mới (AUD-HAR-638)."""
    return next((e for e in live if e["pid"] in parents and e.get("state") != reg.RECOVERY), None)


def read_entry(f: Path) -> dict[str, Any] | None:
    try:
        e = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(e, dict) or type(e.get("pid")) is not int or e["pid"] <= 0:
        return None
    cpus = e.get("cpus")
    e["cpus"] = [c for c in cpus if type(c) is int] if isinstance(cpus, list) else []
    return e


def quarantine(f: Path, e: dict[str, Any], held: int) -> dict[str, Any]:
    """Giữ lease ở RECOVERY_REQUIRED dưới tên riêng theo nonce (`job-<pid>-<nonce>.json`): supervisor mới nhận lại cùng
    PID ghi `job-<pid>.json` mà không đè reservation còn hậu duệ. Client giao thức 1 chỉ bị chặn sau `registry fence`;
    trước đó nó có thể thấy chủ lease đã chết và xoá lease RECOVERY này."""
    name = f"{JOB}{e['pid']}-{e['nonce']}.json"
    if e.get("state") == reg.RECOVERY and f.name == name:
        return e
    if e.get("state") != reg.RECOVERY:
        e = reg.advance(e, reg.RECOVERY)
    put(f.parent, name, e)
    if f.name != name:
        f.unlink(missing_ok=True)
    log(f"giữ lease {name}: còn {held} hậu duệ mang dấu lease (RECOVERY_REQUIRED)")
    return e


def settle(f: Path, e: dict[str, Any], proc: Path, boot: str) -> dict[str, Any] | None:
    """Lease mà chủ đã chết: còn hậu duệ mang dấu lease → giữ nguyên reservation ở RECOVERY_REQUIRED; không → xoá."""
    tag = e.get("nonce")
    if isinstance(tag, str) and reg.NONCE_RE.fullmatch(tag) and not reg.stale_boot(e, boot):
        held = reg.holders(e["pid"], tag, proc)
        if held:
            return quarantine(f, e, len(held))
    f.unlink(missing_ok=True)
    return None


def keep(f: Path, e: dict[str, Any] | None, prefix: str, proc: Path, boot: str) -> dict[str, Any] | None:
    """Bản ghi còn hiệu lực, hoặc None sau khi dọn bản ghi đã xác minh hết hạn. Lease hỏng → lỗi (không thành trống)."""
    if e is None:
        if prefix == JOB:
            raise ValueError(f"lease CPU hỏng: {f.name}")
    elif alive(e["pid"], e.get("start"), proc) and not reg.stale_boot(e, boot):
        return e
    elif prefix == JOB:
        return settle(f, e, proc, boot)
    f.unlink(missing_ok=True)
    return None


def load(d: Path, prefix: str, proc: Path = PROC, boot: str = reg.UNKNOWN) -> list[dict[str, Any]]:
    """Chỉ dọn lease đã xác minh hết hạn (chủ chết, không còn hậu duệ; hoặc lần khởi động khác). Báo lỗi nếu không đọc
    được ngân sách của lease. Bỏ qua dấu chặn client cũ (`job-fence.json`)."""
    live = []
    for f in sorted(d.glob(prefix + "*.json")):
        if f.name == reg.FENCE:
            continue
        e = keep(f, read_entry(f), prefix, proc, boot)
        if e is None:
            continue
        if prefix == JOB and (type(e.get("jobs")) is not int or e["jobs"] < 1):
            raise ValueError(f"lease CPU thiếu ngân sách: {f.name}")
        if "usable" in e and (type(e["usable"]) is not int or e["usable"] < 1):
            raise ValueError(f"lease CPU có ngân sách miền không hợp lệ: {f.name}")
        if "memory_mib" in e and (type(e["memory_mib"]) is not int or e["memory_mib"] < 0):
            raise ValueError(f"lease RAM không hợp lệ: {f.name}")
        live.append(e)
    return live


def opened(d: Path, proc: Path) -> tuple[reg.Identity, dict[str, Any], list[dict[str, Any]]]:
    """Dưới khoá: kiểm header (schema/domain/boot/giao thức) trên lease đọc thô trước, chỉ dọn lease đã hết hạn sau khi
    sổ được chấp nhận — sổ của domain khác không bị xoá lease rồi mới báo lỗi."""
    ident = reg.identity(d, proc)
    hdr = reg.open_registry(d, ident, reg.raw_leases(d))
    return ident, hdr, load(d, JOB, proc, ident.boot)


def put(d: Path, name: str, data: Mapping[str, object]) -> None:
    reg.store(d / name, data)


def gated(active: int, slots: int, head: bool, head_waiting: bool) -> bool:
    """Kết quả có phụ thuộc cổng tải không — chỉ khi đó mới đo (đo CPU bận tốn SAMPLE giây)."""
    return 0 < active < slots and not head and not head_waiting


def underserved(sh: Shape, jobs: Sequence[dict[str, Any]], waiter: Mapping[str, Any], asker: Mapping[str, Any]) -> bool:
    """Việc `asker` phải nhường PR đầu hàng `waiter` đang chờ? `baseline`: luôn. `fair` (ưu tiên có chặn, ADR-0121): chỉ
    khi phiên của PR đầu hàng đang giữ dưới phần công bằng ngang quyền giữa các phiên đang giữ, nó và người xin."""
    if not sh.fair:
        return True
    key = unit_key(waiter)
    held: int = sum(e["jobs"] for e in jobs if unit_key(e) == key)
    sessions = {unit_key(e) for e in jobs} | {key, unit_key(asker)}
    return held < domain_usable(sh, jobs) // len(sessions)


def generation(jobs: Sequence[dict[str, Any]], head_waiting: bool) -> tuple[str, ...]:
    """Dấu trạng thái khay mà mẫu CPU phụ thuộc: các lease đang chạy và có PR đầu hàng đang chờ."""
    return (str(head_waiting), *sorted(f"{e['pid']}:{e.get('start')}:{e['jobs']}" for e in jobs))


def gate_pressure(
    probe: Sample | None, gen: tuple[str, ...], n: int, inside: Callable[[int], float | None] | None
) -> float | None | Stale:
    """Áp lực cho cổng tải: đường lùi đo trong khoá; không thì dùng mẫu ngoài khoá khi còn mới và cùng trạng thái khay."""
    if inside is not None:
        return inside(n)
    if probe is None or probe.generation != gen or time.monotonic() - probe.at > FRESH:
        return Stale(gen)
    return probe.pressure


def shrinkable(group: Sequence[dict[str, Any]], target: int) -> dict[str, Any] | None:
    """Lease đơn giao thức 2 đang chạy của một phiên, target hiện tại lớn hơn `target` mới (≥ 1); khác → None."""
    e = group[0]
    current = e.get("target")
    if len(group) != 1 or "nonce" not in e or e.get("state") == reg.RECOVERY or not reg.count(current, 1):
        return None
    return e if 1 <= target < current else None


def reclaim(
    d: Path,
    sh: Shape,
    jobs: Sequence[dict[str, Any]],
    entry: Mapping[str, Any],
    requested: int | None,
    granted: int,
    hdr: Mapping[str, Any],
) -> Mapping[str, Any]:
    """`fair` (dưới khoá): việc mới nhận ít hơn phần max-min → hạ target lease đơn của phiên khác về phần của chúng.
    Phần trả vẫn giữ tới khi workload ack hoặc lệnh kết thúc (`reg.reserve`, SPEC §2.5 mục 8). Trả header sau ghi."""
    session = entry.get("session", reg.UNKNOWN)
    own, others, base = fair_targets(domain_usable(sh, jobs), jobs, requested, session)
    if granted >= own:
        return hdr
    epoch, changed = reg.next_epoch(hdr, jobs), False
    for group, target in others:
        e = shrinkable(group, target)
        if e is None:
            continue
        with suppress(reg.Refused):  # lease sai kiểu `applied`: không hạ được, phần nó giữ vẫn bị trừ
            put(d, f"{JOB}{e['pid']}.json", reg.propose(e, epoch, target, max(0, target - base)))
            changed = True
            log(f"thu hồi phần mượn: PID {e['pid']} target {e['target']} → {target} (chờ ack hoặc lệnh kết thúc)")
    return reg.commit_epoch(d, hdr, epoch) if changed else hdr


def grow(
    sh: Shape, live: Sequence[dict[str, Any]], e: dict[str, Any], ram: int | None
) -> tuple[int, tuple[int, ...], int]:
    """`fair`, ở điểm dừng của workload: (target mới, CPU của lease, phần công bằng). Nâng lại tới phần max-min của phiên
    khi phiên khác đã bỏ đi — trong phần trống của ngân sách, số CPU chưa ai giữ và trần RAM `ram` (số worker RAM còn cho
    lease này; None = không giới hạn) (nợ ADR-0121); không thì giữ nguyên."""
    others = [x for x in live if x is not e]
    usable = domain_usable(sh, live)
    own, _, base = fair_targets(usable, others, want(e), e.get("session", reg.UNKNOWN))
    held = tuple(e["cpus"][: e["jobs"]])
    free = pick(sh.cpus, sh.reserve, [*(x["cpus"][: x["jobs"]] for x in others), held], usable)
    room = usable - sum(x["jobs"] for x in live)
    target = max(e["jobs"], min(own, e["jobs"] + room, len(held) + len(free), usable if ram is None else ram))
    return target, (*held, *free)[:target], base


def ram_room(live: Sequence[dict[str, Any]], e: Mapping[str, Any], reserve: int, proc: Path) -> int | None:
    """Số worker RAM còn cho lease `e` khi nâng target, theo MiB/worker ghi trên lease lúc admission (ADR-0113: trừ toàn
    bộ giữ chỗ của lease khác và `reserve` MiB). Lease không bật ước lượng RAM → None (không giới hạn); bật mà không đo
    được RAM → 0 (không nâng: RAM không biết không phải vô hạn, SPEC §2.3)."""
    cost = e.get("memory_per_worker_mib")
    if not reg.count(cost, 1):
        return None
    cap = memory_workers(memory_kib(proc), reserve, cost, [x for x in live if x is not e])
    return 0 if cap is None else cap


def settled(
    sh: Shape, live: Sequence[dict[str, Any]], e: dict[str, Any], epoch: int, ram: int | None, waiting: bool
) -> dict[str, Any] | None:
    """Lease sau điểm dừng: ack cập nhật đang chờ (workload đã dừng worker, phần trả rời sổ), hoặc nâng target khi còn
    phần; không đổi gì → None. Điểm dừng là ranh giới pha: không worker nào đang chạy nên áp ngay là đúng. Có việc đang
    chờ khay (`waiting`) thì không nâng: phần vừa trả là của người chờ, không lấy lại (review #985)."""
    pending = e.get("pending")
    if isinstance(pending, dict):
        return reg.acknowledge(e, e["nonce"], pending.get("epoch", -1), e.get("target", 0))
    if waiting:
        return None
    target, cpus, base = grow(sh, live, e, ram)
    if target <= e["jobs"]:
        return None
    raised = reg.propose(e, epoch, target, max(0, target - base))
    return {**reg.acknowledge(raised, e["nonce"], epoch, target), "cpus": list(cpus)}


def checkpoint(d: Path, sh: Shape, pid: int, tag: str, proc: Path = PROC, reserve: int = RAM_RESERVE) -> dict[str, Any]:
    """Adapter phía workload (T-5243) dưới khoá: ack phần trả hoặc nâng lại target (trong trần RAM như admission, dành
    `reserve` MiB); ghi lease rồi epoch. Trả lease hiện hành (không đổi khi không có gì để áp)."""
    with locked(d):
        _, hdr, live = opened(d, proc)
        e = next(
            (x for x in live if x["pid"] == pid and x.get("nonce") == tag and x.get("state") != reg.RECOVERY), None
        )
        if e is None:
            raise reg.Refused(f"không có lease sống của PID {pid} với dấu này")
        epoch = reg.next_epoch(hdr, live)
        waiting = bool(load(d, WAIT, proc))  # bản ghi chờ còn sống (chủ chết thì `load` đã dọn)
        new = settled(sh, live, e, epoch, ram_room(live, e, reserve, proc), waiting)
        if new is None:
            return e
        new = {**new, "epoch": epoch}
        put(d, f"{JOB}{pid}.json", new)
        reg.commit_epoch(d, hdr, epoch)
    log(f"điểm dừng: PID {pid} áp {new['jobs']} worker (trước {e['jobs']})")
    if new["jobs"] < e["jobs"]:
        wake(d)  # phần trả vừa rời sổ: waiter dậy ngay, không chờ hết backoff
    return new


def pin(pid: int, cpus: Sequence[int]) -> bool:
    """Ghim lại affinity của tiến trình gọi điểm dừng về các CPU lease còn giữ (nợ ADR-0121); hệ không có hay lỗi → bỏ
    qua (fail-open, sổ vẫn đúng)."""
    setaff = getattr(os, "sched_setaffinity", None)
    if setaff is None or not cpus:
        return False
    try:
        setaff(pid, cpus)
    except OSError:
        return False
    return True


def note(env: Mapping[str, str], event: str, **data: object) -> None:
    """Manifest đường chạy (`XT_RESOURCE_MANIFEST`, JSON lines): launcher → hồ sơ → lease → hậu duệ → trả. Không ghi
    argv hay môi trường; không đặt hoặc ghi lỗi → bỏ qua."""
    path = env.get(MANIFEST)
    if not path:
        return
    line = json.dumps({"event": event, "at": time.time(), **data}, ensure_ascii=False) + "\n"
    with suppress(OSError):
        # O_NONBLOCK: FIFO không người đọc → ENXIO (bỏ qua), không treo `run`/`checkpoint`.
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                return  # tệp có sẵn của người khác hay không phải tệp thường: không ghi
            os.fchmod(f.fileno(), 0o600)  # tệp có sẵn với quyền rộng hơn (umask cũ)
            f.write(line)


def profile(env: Mapping[str, str]) -> dict[str, str]:
    """Launcher và capability khai qua môi trường (dev-task.sh đặt). Không khai hay sai mẫu → `unknown`: lệnh tùy ý chưa
    có hồ sơ đi lớp H, chỉ nhận `XT_JOBS` như gợi ý, khay không tự chèn cờ worker (SPEC §2.4)."""
    raw = env.get(LAUNCHER, "").strip()
    cap = env.get(CAPABILITY, "").strip()
    return {
        "launcher": raw if reg.LABEL_RE.fullmatch(raw) else reg.UNKNOWN,
        "capability": cap if cap in CAPABILITIES else reg.UNKNOWN,
    }


def leader(e: Mapping[str, Any], pid: int, proc: Path = PROC) -> bool:
    """`pid` là cha trực tiếp của tiến trình này và là con trực tiếp của chủ lease (lệnh mà `run` chạy): mỗi lease một
    bên được áp điểm dừng — hậu duệ lồng (nhóm của `gate-par`, lệnh con) không ack thay khi anh em còn chạy. dev-task.sh
    gọi `checkpoint` trong `$(...)` một lệnh đơn: bash exec thẳng python nên cha của nó là shell của lease."""
    return pid == os.getppid() and proc_stat(pid, proc)[1:2] == [str(e["pid"])]


def adapt(env: Mapping[str, str], phase: str, capability: str, pid: int) -> str:
    """`checkpoint`: số worker cho pha kế của lệnh `pid` (con trực tiếp của chủ lease). Chỉ `fair` mới ack/nâng target và
    ghim lại affinity; `baseline` (mặc định) giữ `XT_JOBS`. Lease không xác minh được (không phải hậu duệ, sai dấu, giao
    thức 1), `pid` không phải lệnh của lease hay sổ lỗi → giữ `XT_JOBS` (không bao giờ tăng).

    Tập CPU của miền lấy từ lease (`domain_cpus`, ghi lúc cấp), không từ affinity: tiến trình gọi là hậu duệ của lease đã
    bị `limit`/`pin` ghim vào CPU của lease, nên `cpu_ids()` ở đây chỉ thấy phần đó (không nâng lại được; lease dưới 6
    CPU còn làm `probe` coi là máy nhỏ của D-683 và bỏ điểm dừng — review #985)."""
    jobs_now = user_jobs(env)
    current = str(jobs_now or "")
    tray = tray_dir(env)
    e = None if off(env) else owned(env, tray)
    if e is None or not isinstance(e.get("nonce"), str) or not leader(e, pid):
        return current
    try:
        sh = replace(shape(env, ids=domain_cpus(e), cores=quota()), fair=fair_policy(env))
        new = checkpoint(tray, sh, e["pid"], e["nonce"], PROC, ram_reserve(env)) if sh.fair else None
    except (OSError, ValueError) as err:
        log(f"điểm dừng không áp được ({type(err).__name__}: {err}); giữ XT_JOBS={current}")
        return current
    jobs, pinned = (new["jobs"], pin(pid, new["cpus"][: new["jobs"]])) if new else (jobs_now, False)
    note(env, "checkpoint", phase=phase, capability=capability, pid=e["pid"], jobs=jobs, pinned=pinned)
    return str(jobs or "")


def domain_cpus(e: Mapping[str, Any]) -> list[int] | None:
    """CPU của miền lúc lease được cấp (`domain_cpus`); lease thiếu hay hỏng trường này → None (đọc affinity như cũ)."""
    ids = e.get("domain_cpus")
    if not isinstance(ids, list) or not ids or not all(type(c) is int and c >= 0 for c in ids):
        return None
    return ids


def fair_lease(sh: Shape, jobs: Sequence[dict[str, Any]], entry: Mapping[str, Any], k: int) -> dict[str, int]:
    """`fair`: phần vượt phần công bằng ngang quyền là phần mượn (công bố trên lease, trả khi nhu cầu đổi)."""
    if not sh.fair:
        return {}
    base = fair_targets(domain_usable(sh, jobs), jobs, None, entry.get("session", reg.UNKNOWN))[2]
    return {"borrowed": max(0, k - base)}


def grant(
    d: Path,
    sh: Shape,
    jobs: Sequence[dict[str, Any]],
    entry: dict[str, Any],
    why: str,
    proc: Path,
    requested: int | None,
    memory: tuple[int, int] | None,
    deadline: float | None,
    hdr: Mapping[str, Any],
    contend: bool,
) -> Job | str:
    """Sau quyết định cổng (dưới khoá): ngân sách CPU/RAM tính trên trạng thái vừa đọc; ghi lease (rồi epoch của sổ) hoặc
    bản ghi chờ. `contend` (`contending`): `fair` được hạ target phiên khác, kể cả khi cổng tải đóng (không cấp)."""
    me = os.getpid()
    cpus = () if why else worker_budget(sh, jobs, requested, entry.get("session", reg.UNKNOWN))
    if not cpus:
        why = why or "hết ngân sách CPU"
    cost, reserve = memory or (0, 0)
    if cpus and memory:
        cap = memory_workers(memory_kib(proc), reserve, cost, jobs)
        if cap is None:
            raise ValueError("không đo được RAM khả dụng")
        cpus = cpus[:cap]
        if not cpus:
            why = "thiếu RAM khả dụng"
    if sh.fair and contend:
        hdr = reclaim(d, sh, jobs, entry, requested, len(cpus), hdr)
    if not cpus:
        put(d, f"{WAIT}{me}.json", entry)
        return why
    ensure_admission_time(deadline)
    k = len(cpus)
    epoch = reg.next_epoch(hdr, jobs)
    base = {**entry, "cpus": list(cpus), "usable": sh.usable, "domain_cpus": list(sh.cpus)}
    data = reg.lease(base, k, epoch, cost)
    put(d, f"{JOB}{me}.json", {**data, **fair_lease(sh, jobs, entry, k)})
    reg.commit_epoch(d, hdr, epoch)
    (d / f"{WAIT}{me}.json").unlink(missing_ok=True)
    log(f"việc nặng: {k} tiến trình trên {len(cpus)}/{sh.n} nhân (dành {sh.reserve}; {len(jobs) + 1}/{sh.slots} việc)")
    return Job(cpus, k, owner=me, tag=str(entry.get("nonce", "")))


def commit(
    d: Path,
    sh: Shape,
    head: bool,
    limits: tuple[float, float],
    proc: Path,
    probe: Sample | None,
    inside: Callable[[int], float | None] | None,
    requested: int | None,
    memory: tuple[int, int] | None,
    deadline: float | None,
    tags: Mapping[str, str],
) -> Job | str | Stale:
    """Giao dịch dưới khoá: kiểm sổ (schema/domain/boot/giao thức), đọc khay, dùng mẫu CPU khi cổng tải quyết định, tính
    lại ngân sách. Không ngủ trong khoá, trừ đường lùi `inside`."""
    me = os.getpid()
    with locked(d, deadline):
        ident, hdr, jobs = opened(d, proc)
        parents = ancestors(me, proc)
        active = parent_lease(jobs, parents)
        if active is not None:
            ensure_admission_time(deadline)
            k = min(active["jobs"], requested or active["jobs"])
            return Job((), k, nested=True, owner=active["pid"], tag=str(active.get("nonce", "")))
        waits = [e for e in load(d, WAIT, proc) if e["pid"] != me]
        asker = {"pid": me, "session": tags.get("session", reg.UNKNOWN)}
        head_waiting = any(e.get("head") is True and underserved(sh, jobs, e, asker) for e in waits)
        p: float | None = None
        if gated(len(jobs), sh.slots, head, head_waiting):
            got = gate_pressure(probe, generation(jobs, head_waiting), sh.n, inside)
            if isinstance(got, Stale):
                return got
            p = got
        seen = Seen(len(jobs), sh.slots, head, head_waiting, p, (d / CLOSED).exists())
        ok, closed, why = decide(seen, *limits)
        if closed:
            (d / CLOSED).touch()
        else:
            (d / CLOSED).unlink(missing_ok=True)
        entry: dict[str, Any] = {"pid": me, "start": started(me, proc), "head": head, "nonce": reg.nonce()}
        entry.update({**dict.fromkeys(reg.LABELS, reg.UNKNOWN), **tags, "boot": ident.boot})
        if sh.fair:
            entry["want"] = requested or sh.usable
        return grant(d, sh, jobs, entry, "" if ok else why, proc, requested, memory, deadline, hdr, contending(seen))


def attempt(
    d: Path,
    sh: Shape,
    head: bool,
    limits: tuple[float, float],
    proc: Path,
    measure: Callable[[int], float | None],
    requested: int | None = None,
    memory: tuple[int, int] | None = None,
    deadline: float | None = None,
    tags: Mapping[str, str] | None = None,
) -> Job | str:
    """Một lần xin vào khay: Job khi nhận, lý do khi phải chờ. Mẫu CPU (SAMPLE giây) lấy ngoài khoá; mẫu lệch trạng thái
    hay cũ thì lấy lại; quá SAMPLE_TRIES lần hoặc `measure` ném lỗi thì đo trong khoá như trước T-5238 (đường lùi)."""
    probe = None
    for _ in range(SAMPLE_TRIES):
        got = commit(d, sh, head, limits, proc, probe, None, requested, memory, deadline, tags or {})
        if not isinstance(got, Stale):
            return got
        try:
            p = measure(sh.n)
        except Exception as e:
            log(f"đo CPU ngoài khoá lỗi ({type(e).__name__}: {e}); đo trong khoá")
            break
        probe = Sample(p, got.generation, time.monotonic())
    final = commit(d, sh, head, limits, proc, None, measure, requested, memory, deadline, tags or {})
    assert not isinstance(final, Stale)  # có `inside` thì giao dịch luôn quyết định
    return final


def released(d: Path) -> str:
    """Dấu lần trả lease gần nhất; thiếu → rỗng."""
    try:
        return (d / RELEASED).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def settle_own(d: Path, proc: Path) -> str:
    """Dưới khoá: lease của tiến trình này rời sổ, trừ khi còn hậu duệ mang dấu lease (leader thoát trước, `setsid`,
    TTY) — khi đó giữ reservation ở RECOVERY_REQUIRED tới khi lần đọc sổ sau xác minh hết hậu duệ. Trả trạng thái."""
    me = os.getpid()
    f = d / f"{JOB}{me}.json"
    e = read_entry(f)
    tag = e.get("nonce") if e is not None else None
    held = reg.holders(me, tag, proc) if isinstance(tag, str) and reg.NONCE_RE.fullmatch(tag) else []
    if e is not None and held:
        quarantine(f, e, len(held))
        return reg.RECOVERY
    f.unlink(missing_ok=True)
    return reg.RELEASED


def release(d: Path, proc: Path = PROC) -> str:
    """Trả lease của tiến trình này rồi đổi dấu trả (ghi nguyên tử, tệp tạm riêng) để waiter dậy; lỗi ghi dấu → bỏ qua.
    Không khoá được sổ → giữ lease để lần đọc sổ sau xác minh (không trả khi chưa chứng minh hết workload). Trả trạng
    thái lease sau lần trả (`RELEASED`, `RECOVERY_REQUIRED`, hay `unknown` khi chưa trả được)."""
    if not d.is_dir():
        return reg.UNKNOWN
    state = reg.UNKNOWN
    try:
        with locked(d):
            state = settle_own(d, proc)
    except (OSError, ValueError) as e:
        log(f"chưa trả được lease ({type(e).__name__}: {e}); lần đọc sổ sau sẽ xác minh")
    wake(d)
    return state


def wake(d: Path) -> None:
    """Đổi dấu trả lease (ghi nguyên tử, tệp tạm riêng) để waiter dậy; lỗi ghi → bỏ qua."""
    me = os.getpid()
    tmp = d / f".{RELEASED}.{me}.tmp"
    with suppress(OSError):
        tmp.write_text(f"{me}:{time.time_ns()}", encoding="utf-8")
        os.replace(tmp, d / RELEASED)


def nap(d: Path, mark: str, span: float, sleep: Callable[[float], None]) -> None:
    """Ngủ tối đa `span` giây theo bước WAKE_POLL; dậy ngay khi dấu trả lease khác `mark` (lấy trước lần xin vừa rồi,
    nên lease trả giữa lần xin và lúc ngủ không bị lỡ)."""
    left = span
    while left > 0 and released(d) == mark:
        step = min(WAKE_POLL, left)
        sleep(step)
        left -= step


def ensure_admission_time(deadline: float | None) -> None:
    if deadline is not None:
        remaining(deadline, "khay CPU chưa cấp lease")


def mark_phase(env: Mapping[str, str], name: str) -> None:
    """Khai pha cho công cụ đo (`xt_resource_baseline.py` đặt `XT_PHASE_FILE`); không đặt hoặc ghi lỗi → bỏ qua."""
    path = env.get("XT_PHASE_FILE")
    if path:
        with suppress(OSError):
            Path(path).write_text(name, encoding="utf-8")


def admit(
    env: Mapping[str, str],
    sh: Shape,
    head: bool,
    d: Path,
    proc: Path = PROC,
    measure: Callable[[int], float | None] = pressure,
    sleep: Callable[[float], None] = time.sleep,
) -> Job:
    """Thử lại lùi dần (1 s, nhân đôi, trần 30 s), dậy sớm khi có lease được trả, với hạn chờ tuỳ chọn. Thoát vì bất kỳ
    lý do gì (hết hạn, SIGINT) đều dọn bản ghi chờ."""
    limits, wait, last = thresholds(env), FIRST_WAIT, ""
    requested = user_jobs(env)
    memory = memory_budget(env)
    timeout = env_int(env, "XT_RESOURCE_WAIT_TIMEOUT", 1)
    deadline = time.monotonic() + timeout if timeout else None
    try:
        while True:
            mark = released(d)
            got = attempt(d, sh, head, limits, proc, measure, requested, memory, deadline, reg.labels(env))
            if isinstance(got, Job):
                return got
            if got != last:
                log(f"chờ khay: {got}")
                mark_phase(env, "tray_wait")
                last = got
            nap(d, mark, wait if deadline is None else min(wait, remaining(deadline, got)), sleep)
            wait = min(wait * 2, MAX_WAIT)
    finally:
        (d / f"{WAIT}{os.getpid()}.json").unlink(missing_ok=True)


def plain(cmd: Sequence[str], env: Mapping[str, str], relay: bool = True) -> int:
    """Chạy lệnh như không có khay (môi trường nguyên vẹn): cùng mã thoát và tín hiệu như chạy thẳng."""
    return exit_code(spawn(cmd, env, relay=relay))


def limit(job: Job, head: bool) -> None:
    """Hạ ưu tiên việc không đầu hàng; ghim vào các CPU được cấp khi hệ có affinity. Lỗi → bỏ qua (fail-open)."""
    try:
        os.nice(0 if head else NICE)  # nice(0) không đổi gì: việc đầu hàng giữ ưu tiên của người gọi
    except OSError:
        pass
    setaff = getattr(os, "sched_setaffinity", None)
    if setaff is not None and job.cpus:
        try:
            setaff(0, job.cpus)
        except OSError:
            pass


def child_env(env: Mapping[str, str], job: Job) -> dict[str, str]:
    """Môi trường của lệnh: chủ lease, phần cấp và dấu lease (nonce) để nhận ra hậu duệ khi chủ đã dừng. Hồ sơ launcher
    không truyền xuống: lệnh con tự chạy `run` (chưa khai hồ sơ) được công bố `unknown`, không mượn hồ sơ của cha."""
    owner = job.owner or os.getpid()
    out = dict(env, XT_CPU_SHARE_ID=str(owner), XT_JOBS=str(job.jobs))
    for key in (reg.LEASE_ENV, LAUNCHER, CAPABILITY):
        out.pop(key, None)
    if job.tag:
        out[reg.LEASE_ENV] = reg.marker(owner, job.tag)
    return out


def owned(env: Mapping[str, str], d: Path, proc: Path = PROC) -> dict[str, Any] | None:
    """Lease mà `XT_CPU_SHARE_ID` trỏ tới, chỉ khi chủ là tổ tiên của tiến trình này, còn sống, cùng lần khởi động và
    (giao thức 2) dấu lease khớp nonce. Biến môi trường là tín hiệu phối hợp, không phải hàng rào (SPEC §2.5 mục 4)."""
    raw = env.get("XT_CPU_SHARE_ID", "")
    if not PID_RE.fullmatch(raw) or int(raw) not in ancestors(os.getpid(), proc):
        return None
    e = read_entry(d / f"{JOB}{int(raw)}.json")
    if e is None or e["pid"] != int(raw) or not alive(e["pid"], e.get("start"), proc):
        return None
    tag = e.get("nonce")
    if reg.stale_boot(e, reg.boot_id(proc)) or (
        tag is not None and env.get(reg.LEASE_ENV) != reg.marker(e["pid"], tag)
    ):
        return None
    return e


def unverified(env: Mapping[str, str]) -> dict[str, str]:
    log("XT_CPU_SHARE_ID không trỏ lease sống của tổ tiên; xin khay như việc mới")
    return {k: v for k, v in env.items() if k not in ("XT_CPU_SHARE_ID", reg.LEASE_ENV)}


@contextmanager
def child_subreaper(enabled: bool) -> Iterator[bool]:
    """Linux: nhận hậu duệ mất cha để chờ bằng waitpid, không quét danh sách PID đang thay đổi."""
    if not enabled:
        yield False
        return
    prctl = getattr(ctypes.CDLL(None), "prctl", None)
    previous = ctypes.c_int()
    if prctl is None or prctl(PR_GET_CHILD_SUBREAPER, ctypes.byref(previous), 0, 0, 0):
        yield False
        return
    if prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
        yield False
        return
    try:
        yield True
    finally:
        prctl(PR_SET_CHILD_SUBREAPER, previous.value, 0, 0, 0)


def wait_group_leader(child: subprocess.Popen[bytes]) -> int:
    """Thu hồi hậu duệ đã dừng trong khi vẫn chờ mã thoát của leader."""
    while True:
        event = os.waitid(os.P_PGID, child.pid, os.WEXITED | os.WNOWAIT)
        assert event is not None  # waitid chỉ trả None nếu gọi WNOHANG.
        if event.si_pid == child.pid:
            break
        os.waitpid(event.si_pid, 0)
    return child.wait()


def drain_group(group: int) -> None:
    """Chờ hậu duệ được nhận nuôi cùng nhóm còn dọn sau khi huỷ."""
    with suppress(ChildProcessError):
        while True:
            pid, _ = os.waitpid(-group, os.WNOHANG)
            if not pid:
                # Lệnh có thể đổi nhóm trong khi đang dọn, nên không chờ chặn theo PGID.
                time.sleep(GROUP_POLL)


def finish_child(children: list[subprocess.Popen[bytes]], group: bool, forwarded: list[int]) -> int:
    child = children[0]
    rc = wait_group_leader(child) if group else child.wait()
    if not forwarded:
        children.clear()  # Sau lệnh thoát bình thường, không bắt đầu một đợt huỷ mới.
    if forwarded:
        drain_group(child.pid)
    return rc


def spawn(cmd: Sequence[str], env: Mapping[str, str], *, group: bool = False, relay: bool = True) -> int:
    """Chạy lệnh con (không shell; stdin/stdout/stderr kế thừa, không qua bộ đệm), chuyển SIGINT/SIGTERM/SIGHUP gửi tới
    tiến trình này cho nó — kể cả tín hiệu tới trước khi lệnh con kịp khởi động —, trả returncode (âm = chết vì tín
    hiệu); lệnh không có → 127, không thực thi được → 126. `relay=False` (cùng nhóm với người gọi): tín hiệu tới khi lệnh
    con đã chạy không chuyển lại (nó đã nhận qua nhóm), khay chỉ chờ; tín hiệu tới trước khi lệnh khởi động vẫn chuyển."""
    children: list[subprocess.Popen[bytes]] = []
    pending: list[int] = []
    forwarded: list[int] = []

    def send(child: subprocess.Popen[bytes], sig: int) -> None:
        if group:
            forwarded.append(sig)
            with suppress(ChildProcessError, ProcessLookupError):
                # Còn con để chờ thì nhóm chưa thể mang mã của một workload khác.
                os.waitid(os.P_PGID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                os.killpg(child.pid, sig)
        else:
            child.send_signal(sig)

    def forward(sig: int, _frame: FrameType | None) -> None:
        for child in children if relay else ():
            send(child, sig)
        if not children:
            pending.append(sig)

    old = {s: signal.signal(s, forward) for s in signal.Signals if s.name in FORWARD}
    if group:
        # SIGCHLD bị bỏ qua tường minh làm kernel tự thu hồi con trước khi chờ.
        old[signal.SIGCHLD] = signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    try:
        sys.stdout.flush()
        try:
            children.append(subprocess.Popen(list(cmd), env=dict(env), start_new_session=group))
        except OSError as e:
            log(f"không chạy được {cmd[0]!r}: {e}")
            return 127 if isinstance(e, FileNotFoundError) else 126
        for sig in pending:
            send(children[0], sig)
        return finish_child(children, group, forwarded)
    finally:
        for s, handler in old.items():
            signal.signal(s, handler)


def exit_code(rc: int, kill: Callable[[int, int], None] = os.kill) -> int:
    """Mã thoát của lệnh; lệnh chết vì tín hiệu → tự gửi cùng tín hiệu (người gọi thấy như chạy thẳng), không được → 128+n."""
    if rc >= 0:
        return rc
    try:
        signal.signal(-rc, signal.SIG_DFL)
    except (OSError, ValueError):
        pass
    kill(os.getpid(), -rc)
    return 128 - rc


def managed(env: Mapping[str, str]) -> bool | None:
    """`probe` cho `run`/`jobs`: thiếu module chính sách → báo rõ, trả None (lỗi cấu hình, không âm thầm bỏ khay)."""
    try:
        return probe(env)
    except PolicyMissing as e:
        log(str(e))
        return None


def run(cmd: Sequence[str], env: Mapping[str, str], head: bool, same_group: bool = False) -> int:
    """`same_group` (`run --same-group`, T-5245): lệnh chạy trong nhóm tiến trình của người gọi, khay không chuyển tín
    hiệu — người gọi hết giờ `killpg` một lần là tới cả lệnh lẫn hậu duệ (như `run_gate_shell` của xt.py); khay sống tới
    khi lệnh thoát rồi trả lease. Mặc định: lệnh không có TTY chạy nhóm riêng và khay chuyển SIGINT/SIGTERM/SIGHUP."""
    ok = managed(env)
    if ok is None:
        return 2
    relay = not same_group
    tray = tray_dir(env)
    if not ok or (env.get("XT_CPU_SHARE_ID") and owned(env, tray) is not None):
        return plain(cmd, env, relay)
    if env.get("XT_CPU_SHARE_ID"):
        env = unverified(env)
    prof = profile(env)
    if prof["capability"] == reg.UNKNOWN:
        log("lệnh chưa có hồ sơ: capability chưa biết (lớp H) — XT_JOBS chỉ là gợi ý, khay không chèn cờ worker")
    try:
        sh = replace(shape(env, cores=quota()), fair=fair_policy(env))
        job = admit(env, sh, head, tray)
        mark_phase(env, "start")
    except (OSError, ValueError) as e:
        log(f"khay CPU không dùng được ({type(e).__name__}: {e}); đặt XT_CPU_SHARE=off để chạy không qua khay")
        return 2
    policy = "fair" if sh.fair else "baseline"
    lease_info = {"pid": job.owner, "nonce": job.tag, "jobs": job.jobs, "cpus": list(job.cpus), "nested": job.nested}
    note(env, "lease", **prof, policy=policy, **lease_info)
    if job.nested:
        return plain(cmd, child_env(env, job), relay)
    limit(job, head)
    try:
        # Giữ controlling TTY và job control khi chạy tương tác (tty_nr là trường 7); `same_group`: nhóm của người gọi.
        group = relay and sys.platform == "linux" and proc_stat(os.getpid())[4:5] == ["0"]
        with child_subreaper(group) as grouped:
            rc = spawn(cmd, child_env(env, job), group=grouped, relay=relay)
    finally:
        note(env, "release", pid=job.owner, nonce=job.tag, state=release(tray))
    return exit_code(rc)


def jobs(env: Mapping[str, str], fallback: str) -> str:
    """Trả ngân sách đã cấp, hoặc ước lượng số worker khi chưa có lease."""
    if not managed(env):
        return fallback
    try:
        sh = replace(shape(env, cores=quota()), fair=fair_policy(env))
        user = user_jobs(env)
        tray = tray_dir(env)
        if env.get("XT_CPU_SHARE_ID") and owned(env, tray) is not None:
            return str(min(user or sh.n, sh.n))
        with locked(tray):
            live = opened(tray, PROC)[2]
        parents = ancestors(os.getpid())
        entry = parent_lease(live, parents)
        if entry is not None:
            return str(min(sh.n, entry["jobs"], user or sh.n))
        return str(max(1, len(worker_budget(sh, live, user, reg.labels(env)["session"]))))
    except (OSError, ValueError):
        return "1"


def transact(
    d: Path, pid: int, change: Callable[[dict[str, Any], int], dict[str, Any]], proc: Path = PROC
) -> dict[str, Any]:
    """Một bước của giao thức update/ack dưới khoá: kiểm sổ, áp `change(lease, epoch kế)`, ghi lease rồi epoch. Crash giữa
    hai lần ghi: lần sau lấy epoch lớn nhất của lease, không lùi."""
    with locked(d):
        _, hdr, live = opened(d, proc)
        e = next((x for x in live if x["pid"] == pid and x.get("state") != reg.RECOVERY), None)
        if e is None:
            raise reg.Refused(f"không có lease sống của PID {pid}")
        epoch = reg.next_epoch(hdr, live)
        new = {**change(e, epoch), "epoch": epoch}
        usable = min(x.get("usable", reg.MAX_JOBS) for x in live)
        if new["jobs"] > e["jobs"] and sum(x["jobs"] for x in live if x is not e) + new["jobs"] > usable:
            raise reg.Refused(f"target {new['target']} vượt ngân sách còn trống")
        put(d, f"{JOB}{pid}.json", new)
        reg.commit_epoch(d, hdr, epoch)
        return new


def update(d: Path, pid: int, target: int, borrowed: int = 0, proc: Path = PROC) -> dict[str, Any]:
    """Authority đặt target mới cho lease; phần trả vẫn giữ tới khi workload ack (pending reclaim)."""
    return transact(d, pid, lambda e, epoch: reg.propose(e, epoch, target, borrowed), proc)


def ack(d: Path, pid: int, tag: str, epoch: int, applied: int, proc: Path = PROC) -> dict[str, Any]:
    """Workload xác nhận số worker đã áp cho cập nhật ở `epoch`; ack cũ hay của lease khác bị từ chối."""
    return transact(d, pid, lambda e, _epoch: reg.acknowledge(e, tag, epoch, applied), proc)


def registry(env: Mapping[str, str], action: str) -> int:
    """`status` in header và lease, không đổi phiên bản/fence; mở sổ vẫn là thao tác dọn như mọi lần đọc (tạo header khi
    khay trống, chmod, xoá lease của chủ đã chết, giữ RECOVERY_REQUIRED, lỗi sổ → mã 2). `fence` chặn client giao thức
    cũ; `unfence` là đường lùi trước khi hạ phiên bản."""
    tray = tray_dir(env)
    try:
        with locked(tray):
            _, hdr, live = opened(tray, PROC)
            if action != "status":
                minimum = reg.PROTOCOL if action == "fence" else 1
                hdr = reg.fence(tray, hdr, reg.next_epoch(hdr, live), minimum)
    except (OSError, ValueError) as e:
        log(f"sổ khay CPU không dùng được ({type(e).__name__}: {e})")
        return 2
    print(json.dumps({"header": hdr, "leases": [reg.view(e) for e in live]}))
    return 0


def resource_info(env: Mapping[str, str]) -> dict[str, object]:
    limit = quota()
    sh = shape(env, cores=limit)
    mem = memory_kib()
    return {
        "available_cpus": len(sh.cpus),
        "cpu_quota": str(limit) if limit is not None else None,
        "worker_capacity": sh.usable,
        "cpu_reserve": sh.reserve,
        "slots": sh.slots,
        "memory_available_mib": mem // 1024 if mem is not None else None,
        "memory_per_worker_mib": env_int(env, "XT_RESOURCE_RAM_PER_WORKER", 1),
        "registry": str(tray_dir(env)),
        "managed": bool(managed(env)),
    }


def small(env: Mapping[str, str]) -> bool:
    """D-683: `fair` trên máy dưới `MANAGED_MIN_CPU` CPU hiệu dụng không điều phối (chạy như khay tắt). Cấu hình
    `XT_CPU_POLICY` hỏng → không coi là nhỏ: `run` báo lỗi (mã 2), không âm thầm chạy ngoài khay."""
    try:
        fair = fair_policy(env)
    except ValueError:
        return False
    if not fair:
        return False
    try:
        import xt_resource_policy as rp
    except ImportError as e:
        raise PolicyMissing(
            f"XT_CPU_POLICY=fair cần xt_resource_policy.py cạnh {Path(__file__).name} nhưng không nạp được ({e});"
            " cài lại khung (install.py) hoặc đặt XT_CPU_POLICY=baseline"
        ) from e
    return shape(env, cores=quota()).n < rp.MANAGED_MIN_CPU


def probe(env: Mapping[str, str]) -> bool:
    """Khay dùng được cho `env`; `fair` mà thiếu `xt_resource_policy.py` → PolicyMissing (người gọi báo lỗi rõ)."""
    if off(env):
        return False
    try:
        importlib.import_module("fcntl")
    except ImportError:
        return False
    return not small(env)


# Đường chạy của xt.py (T-5245, D-689: lời gọi nằm ở đây, xt.py chỉ gọi một dòng). Như setup/bootstrap (D-688): chỉ qua
# khay khi bật adapter (`XT_CPU_POLICY=fair` hoặc `XT_RESOURCE_MANIFEST`); mặc định chạy như cũ tới khi T-5244 kết luận.
LEASE_KEYS = ("XT_CPU_SHARE_ID", "XT_JOBS", reg.LEASE_ENV)
LIGHT_TRIAL = frozenset({"start", "status", "abort", "log"})  # `perf trial` không chạy lệnh đo (lớp L)


def adapter_on(env: Mapping[str, str]) -> bool:
    """Như `adapter_on` của dev-task.sh: `XT_CPU_POLICY=fair` (bỏ khoảng trắng, không phân biệt hoa thường) hoặc manifest."""
    return env.get(POLICY, "").strip().lower() == "fair" or bool(env.get(MANIFEST))


def wanted(env: Mapping[str, str]) -> bool:
    """Đường chạy của xt.py cần xin khay: bật adapter, khay dùng được (thiếu module chính sách → có: `run` báo lỗi rõ)
    và chưa ở trong lease của tổ tiên."""
    if not adapter_on(env):
        return False
    try:
        if not probe(env):
            return False
    except PolicyMissing:
        return True
    return not (env.get("XT_CPU_SHARE_ID") and owned(env, tray_dir(env)) is not None)


def xt_argv(cmd: list[str], launcher: str, capability: str = reg.UNKNOWN) -> list[str]:
    """argv cho một lệnh xt.py chạy kèm hạn giờ trong nhóm riêng (`run_gate_shell`, `perf field-export`): qua
    `run --same-group` (hết giờ người gọi `killpg` là dừng cả lệnh lẫn hậu duệ, khay trả lease khi lệnh thoát) khi
    `wanted`; không thì `cmd` như cũ. Bản đóng gói (`.pyz`, module không phải tệp) hay không có `env` → như cũ."""
    script, tool = Path(__file__), shutil.which("env")
    if not script.is_file() or tool is None or not wanted(os.environ):
        return cmd
    head = [tool, f"{LAUNCHER}={launcher}", f"{CAPABILITY}={capability}", sys.executable, "-I", str(script)]
    return [*head, "run", "--same-group", "--", *cmd]


def light(args: Any) -> bool:
    """Lệnh con nhẹ (lớp L) của các lệnh `xt_held`: `mutate-guard --list`/`--run-one` (mutant con đã ở trong lease của
    cha), `perf compare`/`guard`, `perf trial` không đo."""
    perf = getattr(args, "perf_cmd", "")
    return (
        bool(getattr(args, "list", False))
        or getattr(args, "run_one", None) is not None
        or perf in ("compare", "guard")
        or (perf == "trial" and getattr(args, "trial_cmd", "") in LIGHT_TRIAL)
    )


def hold(env: Mapping[str, str]) -> Job:
    """Xin lease cho chính tiến trình này (người gọi giữ suốt lệnh); lỗi khay → OSError/ValueError."""
    base = unverified(env) if env.get("XT_CPU_SHARE_ID") else env
    sh = replace(shape(base, cores=quota()), fair=fair_policy(base))
    job = admit(base, sh, env.get("XT_CPU_HEAD") == "1", tray_dir(base))
    info = {"pid": job.owner, "nonce": job.tag, "jobs": job.jobs, "cpus": list(job.cpus), "nested": job.nested}
    note(env, "lease", **profile(env), policy="fair" if sh.fair else "baseline", **info)
    return job


def xt_held(fn: Callable[[Any], int], args: Any, launcher: str, capability: str = reg.UNKNOWN) -> int:
    """Lệnh nặng một lần của xt.py (`mutate-guard`, `test-weights`, `perf sample`/`trial`): giữ lease cho chính tiến
    trình xt.py suốt lệnh (không thêm tiến trình bọc: số đo của `perf` không cộng thời gian khởi động khay), đặt
    `XT_JOBS`/`XT_CPU_SHARE_ID`/dấu lease vào `os.environ` để tiến trình con nhận như hậu duệ, ghim affinity và nice, trả
    lease khi xong. Tiến trình con vẫn ở nhóm riêng của chúng: hết giờ xt.py dừng cả nhóm như cũ. Không `wanted` hay lệnh
    con nhẹ → chạy như cũ; khay hỏng → báo, mã 2 (như `run`)."""
    env = os.environ
    if light(args) or not wanted(env):
        return fn(args)  # D-688: không bật adapter → như cũ, không đụng khay (không tạo thư mục, không lấy khoá)
    sub = getattr(args, "perf_cmd", "")  # `xt.perf` → `xt.perf.sample`/`xt.perf.trial` trong manifest
    try:
        probe(env)  # `fair` thiếu module chính sách → PolicyMissing, báo rõ thay vì ImportError giữa lúc xin khay
        job = hold({**env, LAUNCHER: f"{launcher}.{sub}" if sub else launcher, CAPABILITY: capability})
    except (OSError, ValueError) as e:
        log(f"khay CPU không dùng được ({type(e).__name__}: {e}); đặt XT_CPU_SHARE=off để chạy không qua khay")
        return 2
    saved = {k: env.get(k) for k in LEASE_KEYS}
    env.update({k: v for k, v in child_env({}, job).items() if k in LEASE_KEYS})
    if not job.nested:
        limit(job, env.get("XT_CPU_HEAD") == "1")
    try:
        return fn(fit(args, capability))
    finally:
        for k, v in saved.items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        if not job.nested:
            note(env, "release", pid=job.owner, nonce=job.tag, state=release(tray_dir(env)))


def fit(args: Any, capability: str) -> Any:
    """`xt_jobs` (`mutate-guard`): số worker của lệnh nằm ở `args.jobs` — đặt theo grant (`xt_threads`) ngay trước khi
    chạy, sau khi lease đã đặt `XT_JOBS`."""
    if capability == "xt_jobs" and hasattr(args, "jobs"):
        args.jobs = xt_threads(args.jobs)
    return args


def xt_threads(asked: int | None) -> int:
    """Số luồng của `mutate-guard` khi bật adapter (SPEC §3: theo grant; tắt adapter thì xt.py giữ `os.cpu_count()` như cũ,
    D-688): `XT_JOBS` (phần lease cấp, hoặc
    trần người dùng đặt) chặn `--jobs`; không có thì `--jobs`, rồi phần khay ước lượng (`jobs`, khay tắt → số CPU)."""
    cap = user_jobs(os.environ)
    if cap is not None:
        return max(1, min(cap if asked is None else asked, cap))
    if asked is not None:
        return max(1, asked)
    return max(1, int(jobs(os.environ, str(len(cpu_ids())))))


USAGE = (
    "dùng: xt_cpu_share.py jobs [--fallback X] | run [--head] [--same-group] -- <lệnh> [đối số…] | info | probe"
    " | registry [status|fence|unfence] | checkpoint PID PHA CAPABILITY | paths"
)


def checkpoint_cli(env: Mapping[str, str], rest: Sequence[str]) -> int:
    """`checkpoint PID PHA CAPABILITY`: in số worker cho pha kế (rỗng khi không có `XT_JOBS` hợp lệ); sai đối số → 2."""
    if len(rest) != 3 or not PID_RE.fullmatch(rest[0]) or not reg.LABEL_RE.fullmatch(rest[1]):
        print(USAGE, file=sys.stderr)
        return 2
    cap = rest[2] if rest[2] in CAPABILITIES else reg.UNKNOWN
    print(adapt(env, rest[1], cap, int(rest[0])))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    env = os.environ
    verb, rest = (args[0], args[1:]) if args else ("", [])
    if verb == "info" and not rest:
        print(json.dumps(resource_info(env)))
        return 0
    if verb == "checkpoint":
        return checkpoint_cli(env, rest)
    if verb == "paths" and not rest:
        print(json.dumps(reg.paths(), ensure_ascii=False))
        return 0
    if verb == "registry" and rest in ([], ["status"], ["fence"], ["unfence"]):
        return registry(env, rest[0] if rest else "status")
    if verb == "probe" and not rest:
        ok = managed(env)
        if ok:
            print(MARK)
        return 0 if ok is not None else 2
    if verb == "jobs" and (not rest or (len(rest) == 2 and rest[0] == "--fallback")):
        print(jobs(env, rest[1] if rest else str(len(cpu_ids()))))
        return 0
    if verb == "run" and "--" in rest:
        opts, cmd = rest[: rest.index("--")], rest[rest.index("--") + 1 :]
        if cmd and set(opts) <= {"--head", "--same-group"}:
            return run(cmd, env, "--head" in opts or env.get("XT_CPU_HEAD") == "1", "--same-group" in opts)
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
