"""Chính sách cấp CPU/RAM dạng hàm thuần (T-5240, RM2-02; SPEC-resource-budget §2.2–§2.3). Chỉ stdlib, không I/O.

`allocate(budget, demands)` nhận **toàn bộ** nhu cầu đang chạy/sẵn sàng (mỗi phiên một nhu cầu: chuỗi cùng phiên chia
phần của phiên, không thành suất mới) và trả vector cấp phát theo đúng thứ tự vào, mỗi phần tử kèm mã lý do. Đường chạy
chỉ dùng phần CPU (`fair_split`) cho chế độ opt-in `XT_CPU_POLICY=fair` của `xt_cpu_share.py` trên máy từ
`MANAGED_MIN_CPU` CPU (ADR-0121, D-683); mặc định vẫn là ADR-0113. `serialized_full` (C ≤ 4) và `transition_drain` chỉ
là thiết kế tham khảo, chưa nối vào đường chạy (D-683: máy dưới 6 CPU không điều phối).

Mọi ngưỡng là **đề xuất chưa đo**, lấy từ SPEC: ranh giới chế độ C ≤ 4 (§2.3); hồ sơ `high` cần ≥ 5 mẫu, tuổi ≤ 14 ngày,
sai số ≤ 20 % (§2.6). Ngưỡng aging chưa chốt nên là trường bắt buộc của `Budget`, không có mặc định.

Thuật toán: (1) phân loại — RAM `unknown` không có cận bảo thủ → `needs_profile` (không coi vô hạn); gói tối thiểu
(`cpu_min` + RAM của số worker tối thiểu) vượt tổng dung lượng → `infeasible`. (2) nhận theo thứ tự: đang chạy, rồi việc
đã chờ quá ngưỡng aging, rồi chờ lâu hơn; việc quá ngưỡng không vừa thì dừng mọi backfill mới và các việc đã nhận không
nở thêm RAM (bảo vệ job RAM lớn). C ≤ 4 (`serialized_full`): đúng một chuỗi nặng, được tới đủ C kể cả phân số; còn hơn một
chuỗi đang chạy thì `transition_drain`, không nhận mới. (3) chia CPU max-min có trọng số theo nhu cầu (`water_fill`,
số hữu tỉ chính xác); nếu RAM không đủ cho các mức đó thì nâng từng worker cho phiên có dominant share
(`max(cpu/B_CPU, RAM/B_RAM)/weight`) thấp nhất, mỗi bước vừa cả CPU lẫn RAM. Phần vượt phần công bằng (B_CPU × weight /
tổng weight các phiên khả thi và phiên rảnh) là phần mượn."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Final, Literal

Unknown = Literal["unknown"]
UNKNOWN: Final[Unknown] = "unknown"
SERIALIZED_MAX_CPU: Final = Fraction(4)  # SPEC §2.3, chưa đo
MANAGED_MIN_CPU: Final = 6  # D-683: máy dưới 6 CPU hiệu dụng không điều phối
HIGH_MIN_SAMPLES: Final = 5  # SPEC §2.6, chưa đo
HIGH_MAX_AGE_DAYS: Final = Fraction(14)
HIGH_MAX_ERROR: Final = Fraction(1, 5)
RAM_ENV: Final = "XT_RESOURCE_RAM_PER_WORKER"
POSITIVE_INT_RE: Final = re.compile(r"[1-9][0-9]*")
MAX_NUMBER_BITS: Final = 128  # số nguyên trong hồ sơ: dài hơn là hỏng
NUMBER_RE: Final = re.compile(r"[+-]?(?:\d{1,40}(?:\.\d{0,40})?|\.\d{1,40})(?:[eE][+-]?\d{1,3})?(?:/\d{1,40})?")
MAX_ENV_DIGITS: Final = 18  # dài hơn là hỏng; chặn trước giới hạn 4300 chữ số khi Python đổi chuỗi sang int

SERIALIZED, FAIR, DRAIN = "serialized_full", "fair_shared", "transition_drain"
R_FAIR = "fair_share"
R_CAPPED = "demand_capped"
R_BORROWED = "borrowed"
R_RAM_LIMITED = "ram_limited"
R_QUEUED = "queued_serialized"
R_NEEDS_PROFILE = "needs_profile"
R_RAM_WAIT = "ram_insufficient"
R_CPU_WAIT = "cpu_insufficient"
R_INFEASIBLE = "infeasible"
R_PROTECTED = "protected_wait"
R_BACKFILL = "backfill_blocked"
R_LOW_CONFIDENCE = "low_confidence"
R_USEFUL_UNKNOWN = "useful_unknown"
R_DRAIN_REQUIRED = "drain_required"


class PolicyError(ValueError):
    """Cấu hình hoặc hồ sơ không hợp lệ: báo lỗi, không âm thầm thành "không kiểm"."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise PolicyError(message)


def _known_at_least(value: Fraction | int | str, low: int, name: str, *, strict: bool = False) -> None:
    """Thông báo chỉ dựng khi sai và không in giá trị (số khổng lồ đổi sang chuỗi có thể ném `ValueError`)."""
    if isinstance(value, str):
        return
    if not (value > low if strict else value >= low):
        raise PolicyError(f"`{name}` ngoài miền hợp lệ (cần {'>' if strict else '≥'} {low})")


@dataclass(frozen=True)
class Budget:
    """`cpu_capacity` = C (giữ phân số); `cpu_budget` = B_CPU ≤ C; `ram_pool_mib` = RAM cấp được cho mọi nhu cầu trong
    lượt (headroom mới nhất − reserve + phần các nhu cầu này đang giữ); `ram_total_mib` = B_RAM, mẫu số công bằng ổn
    định trong epoch; `ram_bound_per_worker_mib` = cận bảo thủ từ cấu hình (None = không có cận)."""

    cpu_capacity: Fraction
    cpu_budget: Fraction
    ram_pool_mib: int
    ram_total_mib: int
    aging_seconds: Fraction
    ram_bound_per_worker_mib: int | None = None

    def __post_init__(self) -> None:
        _require(0 < self.cpu_budget <= self.cpu_capacity, "cần 0 < cpu_budget ≤ cpu_capacity")
        _require(0 <= self.ram_pool_mib <= self.ram_total_mib, "cần 0 ≤ ram_pool_mib ≤ ram_total_mib")
        _require(self.ram_total_mib > 0 and self.aging_seconds >= 0, "cần ram_total_mib > 0 và aging_seconds ≥ 0")
        bound = self.ram_bound_per_worker_mib
        _require(bound is None or bound > 0, "ram_bound_per_worker_mib phải dương hoặc None")


@dataclass(frozen=True)
class Demand:
    """Nhu cầu của một phiên cho pha sắp chạy. Trường RAM/CPU mang số hoặc `"unknown"` (không dùng 0 thay unknown)."""

    session_id: str
    cpu_min: Fraction | Unknown
    cpu_useful: Fraction | Unknown
    mem_fixed_mib: int | Unknown
    mem_per_worker_mib: int | Unknown
    mem_service_mib: int | Unknown
    cpu_max: Fraction | Unknown = UNKNOWN
    cpu_per_worker: Fraction = Fraction(1)
    weight: int = 1
    workers_held: int = 0
    waited_seconds: Fraction = Fraction(0)
    samples: int = 0
    age_days: Fraction | Unknown = UNKNOWN
    error_ratio: Fraction | Unknown = UNKNOWN

    def __post_init__(self) -> None:
        _require(bool(self.session_id.strip()), "session_id rỗng")
        for name in ("cpu_min", "cpu_useful", "cpu_max", "cpu_per_worker", "mem_per_worker_mib", "weight"):
            _known_at_least(getattr(self, name), 0, name, strict=True)
        for name in ("mem_fixed_mib", "mem_service_mib", "workers_held", "waited_seconds", "samples", "age_days"):
            _known_at_least(getattr(self, name), 0, name)
        _known_at_least(self.error_ratio, 0, "error_ratio")
        low, high, top = self.cpu_min, self.cpu_useful, self.cpu_max
        _require(isinstance(low, str) or isinstance(high, str) or low <= high, "cần cpu_min ≤ cpu_useful")
        _require(isinstance(low, str) or isinstance(top, str) or low <= top, "cần cpu_min ≤ cpu_max")


@dataclass(frozen=True)
class Grant:
    session_id: str
    cpu: Fraction
    workers: int
    mem_mib: int
    borrowed_cpu: Fraction
    dominant_share: Fraction
    confidence: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class Allocation:
    """`cpu_unused`/`ram_unused_mib` = chưa cấp và chưa giữ (không gồm phần chuỗi đang chạy vẫn giữ)."""

    mode: str
    cpu_total: Fraction
    cpu_unused: Fraction
    ram_unused_mib: int
    grants: tuple[Grant, ...]


def confidence(samples: int, age_days: Fraction | Unknown, error_ratio: Fraction | Unknown) -> str:
    """`high` chỉ khi đủ mẫu, mới và sai số nhỏ (SPEC §2.6); thiếu mẫu là `low` — 1–2 mẫu không bao giờ thành dự báo
    chắc chắn; đủ mẫu nhưng cũ/sai số lớn/không rõ là `medium`."""
    if samples < HIGH_MIN_SAMPLES:
        return "low"
    fresh = not isinstance(age_days, str) and age_days <= HIGH_MAX_AGE_DAYS
    accurate = not isinstance(error_ratio, str) and error_ratio <= HIGH_MAX_ERROR
    return "high" if fresh and accurate else "medium"


def ram_bound_from_env(env: Mapping[str, str], *, managed: bool) -> int | None:
    """Cận RAM/worker từ `XT_RESOURCE_RAM_PER_WORKER`. Unset → None (RAM vẫn kiểm theo hồ sơ; hồ sơ `unknown` thì chờ).
    Giá trị hỏng: chế độ quản lý → `PolicyError`, không âm thầm tắt kiểm RAM; ngoài chế độ quản lý → None như baseline."""
    raw = env.get(RAM_ENV, "").strip()
    if not raw:
        return None
    if POSITIVE_INT_RE.fullmatch(raw) and len(raw) <= MAX_ENV_DIGITS:
        return int(raw)
    if managed:
        raise PolicyError(f"{RAM_ENV} không hợp lệ ({raw[:32]!r}): cần số nguyên MiB dương; không tắt kiểm RAM")
    return None


def _number(raw: Mapping[str, object], key: str, default: object = None) -> Fraction | Unknown:
    _require(key in raw or default is not None, f"thiếu `{key}`: vắng khoá không thay cho `unknown`")
    value = raw.get(key, default)
    if value == UNKNOWN:
        return UNKNOWN
    if isinstance(value, int) and not isinstance(value, bool):
        _require(value.bit_length() <= MAX_NUMBER_BITS, f"`{key}` quá lớn")  # chặn trước `str()` (giới hạn 4300 chữ số)
        return Fraction(value)
    if not isinstance(value, (float, str)):
        raise PolicyError(f"`{key}` phải là số hoặc unknown")
    text = str(value).strip()
    if not NUMBER_RE.fullmatch(text):  # độ dài và số mũ bị giới hạn trước `Fraction` (`1e10000000` treo hàng giây)
        raise PolicyError(f"`{key}` không phải số hữu hạn trong giới hạn")
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):  # `1e3/2` khớp mẫu nhưng Fraction không nhận
        raise PolicyError(f"`{key}` không phải số hữu hạn") from None


def _known(value: Fraction | Unknown, key: str) -> Fraction:
    _require(not isinstance(value, str), f"`{key}` không nhận unknown")
    return Fraction(value)


def _whole(value: Fraction | Unknown, key: str) -> int | Unknown:
    if isinstance(value, str):
        return value
    _require(value.denominator == 1, f"`{key}` phải là số nguyên")
    return int(value)


def _count(raw: Mapping[str, object], key: str, default: int) -> int:
    value = _known(_number(raw, key, default), key)
    _require(value.denominator == 1, f"`{key}` phải là số nguyên")
    return int(value)


def parse_demand(raw: Mapping[str, object]) -> Demand:
    """Hồ sơ dạng JSON → `Demand`. Thiếu khoá bắt buộc, `null`, bool, NaN/vô cực, số âm/0 sai chỗ → `PolicyError`."""
    session = raw.get("session_id")
    if not isinstance(session, str):
        raise PolicyError("thiếu `session_id` dạng chuỗi")
    return Demand(
        session_id=session,
        cpu_min=_number(raw, "cpu_min"),
        cpu_useful=_number(raw, "cpu_useful"),
        cpu_max=_number(raw, "cpu_max"),
        mem_fixed_mib=_whole(_number(raw, "mem_fixed_mib"), "mem_fixed_mib"),
        mem_per_worker_mib=_whole(_number(raw, "mem_per_worker_mib"), "mem_per_worker_mib"),
        mem_service_mib=_whole(_number(raw, "mem_service_mib"), "mem_service_mib"),
        cpu_per_worker=_known(_number(raw, "cpu_per_worker", 1), "cpu_per_worker"),
        weight=_count(raw, "weight", 1),
        workers_held=_count(raw, "workers_held", 0),
        waited_seconds=_known(_number(raw, "waited_seconds", 0), "waited_seconds"),
        samples=_count(raw, "samples", 0),
        age_days=_number(raw, "age_days", UNKNOWN),
        error_ratio=_number(raw, "error_ratio", UNKNOWN),
    )


def fair_split(wants: Sequence[int], total: int) -> list[int]:
    """Phần nguyên của mỗi đơn vị trong `fair_shared` (ADR-0121): max-min ngang quyền theo nhu cầu (`water_fill`, mỗi
    đơn vị không quá `total`), làm tròn xuống rồi chia phần dư từng worker cho đơn vị có phần lẻ lớn nhất (hoà → thứ tự
    vào). Tổng ≤ `total`; không đơn vị nào vượt nhu cầu: 20 → 10/10, 18 → 9/9, nhu cầu 2 và 18 trên 20 → 2/18."""
    exact = water_fill([(Fraction(0), Fraction(min(w, total)), 1) for w in wants], Fraction(total))
    out = [math.floor(x) for x in exact]
    spare = total - sum(out) if sum(exact) == total else 0
    for i in sorted(range(len(out)), key=lambda i: (out[i] - exact[i], i))[:spare]:
        out[i] += 1
    return out


def water_fill(bounds: Sequence[tuple[Fraction, Fraction, int]], total: Fraction) -> list[Fraction]:
    """Max-min có trọng số theo nhu cầu: x_i = clamp(λ·w_i, lo_i, hi_i), λ chọn để Σx = total; đủ cho mọi hi_i thì trả hi.
    Giả định Σlo ≤ total. Tính chính xác trên số hữu tỉ (giữ 0,5/3,5)."""
    if sum(hi for _, hi, _ in bounds) <= total:
        return [hi for _, hi, _ in bounds]

    def at(lam: Fraction) -> list[Fraction]:
        return [min(hi, max(lo, lam * w)) for lo, hi, w in bounds]

    points = sorted({v / w for lo, hi, w in bounds for v in (lo, hi)})
    upper = next(p for p in points if sum(at(p)) >= total)
    lower = max((p for p in points if p < upper), default=upper)
    base = sum(at(lower), Fraction(0))
    if base == total:
        return at(lower)
    slope = sum(w for lo, hi, w in bounds if lo <= lower * w and hi >= upper * w)
    return at(lower + (total - base) / slope)


@dataclass
class _Item:
    index: int
    demand: Demand
    level: str
    lo: Fraction
    hi: Fraction
    ram: tuple[int, int, int]
    cap: int = 0
    cpu: Fraction = Fraction(0)
    workers: int = 0
    reasons: list[str] = field(default_factory=list)

    def workers_for(self, cpu: Fraction) -> int:
        return max(1, math.ceil(cpu / self.demand.cpu_per_worker))

    def mem(self, workers: int) -> int:
        fixed, per, service = self.ram
        return fixed + workers * per + service

    def cpu_at(self, workers: int) -> Fraction:
        return self.lo if workers == self.workers_for(self.lo) else min(self.hi, workers * self.demand.cpu_per_worker)


def _ram_model(demand: Demand, bound: int | None, level: str) -> tuple[int, int, int] | None:
    fixed, per, service = demand.mem_fixed_mib, demand.mem_per_worker_mib, demand.mem_service_mib
    if isinstance(fixed, str) or isinstance(service, str):
        return None
    if isinstance(per, str):
        return None if bound is None else (fixed, bound, service)
    return fixed, (per if bound is None or level == "high" else max(per, bound)), service


def _useful(demand: Demand, total: Fraction, reasons: list[str]) -> Fraction:
    cap = demand.cpu_max
    useful = demand.cpu_useful
    if isinstance(useful, str):
        reasons.append(R_USEFUL_UNKNOWN)
        held = demand.workers_held * demand.cpu_per_worker
        return cap if not isinstance(cap, str) else (held or total)
    return useful if isinstance(cap, str) else min(useful, cap)  # không tạo worker vô ích: biết trần thì không vượt


def _cpu_range(demand: Demand, total: Fraction, reasons: list[str], squeeze: bool) -> tuple[Fraction, Fraction]:
    """`squeeze` (serialized_full): `cpu_min` > C thì nén xuống C — CPU nén được, chỉ thiếu RAM mới không khả thi."""
    useful = _useful(demand, total, reasons)
    if isinstance(demand.cpu_min, str):
        high = min(useful, total)
        return min(demand.cpu_per_worker, high), high
    return min(demand.cpu_min, total) if squeeze else demand.cpu_min, min(max(useful, demand.cpu_min), total)


def _classify(demand: Demand, index: int, budget: Budget, total: Fraction, mode: str) -> _Item | Grant:
    level = confidence(demand.samples, demand.age_days, demand.error_ratio)
    reasons = [] if level == "high" else [R_LOW_CONFIDENCE]
    ram = _ram_model(demand, budget.ram_bound_per_worker_mib, level)
    lo, hi = _cpu_range(demand, total, reasons, mode == SERIALIZED)
    item = _Item(index, demand, level, lo, hi, ram or (0, 0, 0), reasons=reasons)
    item.cap = item.workers_for(hi)
    if ram is None:
        reasons.append(R_NEEDS_PROFILE)
    elif lo > total or item.mem(item.workers_for(lo)) > budget.ram_total_mib:
        reasons.append(R_INFEASIBLE)
    else:
        return item
    return _empty(demand, level, reasons)


def _empty(demand: Demand, level: str, reasons: list[str]) -> Grant:
    zero = Fraction(0)
    return Grant(demand.session_id, zero, 0, 0, zero, zero, level, tuple(reasons))


@dataclass
class _Room:
    """CPU/RAM còn cấp được. Chuỗi đang chạy (`workers_held > 0`) không được nhận vẫn giữ worker thật: phần nó giữ bị
    trừ khỏi chỗ trống và chặn nhận mới ở `serialized_full` (SPEC §2.5 bất biến 1 và 7)."""

    cpu: Fraction
    ram: int
    held_cpu: Fraction = Fraction(0)
    held_ram: int = 0
    held_out: bool = False

    def hold(self, demand: Demand, bound: int | None) -> None:
        per = max(demand.mem_per_worker_mib if isinstance(demand.mem_per_worker_mib, int) else 0, bound or 0)
        fixed, service = demand.mem_fixed_mib, demand.mem_service_mib
        ram = (fixed if isinstance(fixed, int) else 0) + demand.workers_held * per
        ram = min(self.ram, ram + (service if isinstance(service, int) else 0))
        cpu = min(self.cpu, demand.workers_held * demand.cpu_per_worker)
        self.cpu, self.ram = self.cpu - cpu, self.ram - ram
        self.held_cpu, self.held_ram, self.held_out = self.held_cpu + cpu, self.held_ram + ram, True


def _gate(item: _Item, admitted: list[_Item], room: _Room, blocked: bool, mode: str) -> str | None:
    if item.demand.workers_held > 0:
        return None
    if blocked:
        return R_BACKFILL
    if mode == DRAIN or (mode == SERIALIZED and room.held_out):
        return DRAIN
    return R_QUEUED if mode == SERIALIZED and admitted else None


def _admit(items: list[_Item], budget: Budget, mode: str, room: _Room) -> tuple[list[_Item], bool]:
    def aged(item: _Item) -> bool:
        return item.demand.workers_held == 0 and item.demand.waited_seconds >= budget.aging_seconds

    order = sorted(items, key=lambda i: (i.demand.workers_held == 0, not aged(i), -i.demand.waited_seconds, i.index))
    admitted: list[_Item] = []
    blocked = False
    for item in order:
        reason = _gate(item, admitted, room, blocked, mode)
        need = item.mem(item.workers_for(item.lo))
        if reason is None and item.lo <= room.cpu and need <= room.ram:
            admitted.append(item)
            room.cpu, room.ram = room.cpu - item.lo, room.ram - need
            continue
        if reason is None and item.demand.workers_held:
            reason = R_DRAIN_REQUIRED
            room.hold(item.demand, budget.ram_bound_per_worker_mib)
        elif reason is None:
            reason = R_CPU_WAIT if item.lo > room.cpu else R_RAM_WAIT
        item.reasons.append(reason)
        if aged(item) and reason in (R_CPU_WAIT, R_RAM_WAIT):
            blocked = True
            item.reasons.append(R_PROTECTED)
    return admitted, blocked


def _share(item: _Item, total: Fraction, ram_total: int) -> Fraction:
    return max(item.cpu / total, Fraction(item.mem(item.workers), ram_total)) / item.demand.weight


def _progressive(admitted: list[_Item], cpu: tuple[Fraction, Fraction], pool: int, ram_total: int) -> None:
    """Nâng từng worker cho phiên có dominant share thấp nhất mà bước kế vừa cả CPU lẫn RAM (DRF rời rạc, heuristic)."""
    total, usable = cpu
    for item in admitted:
        item.workers, item.cpu = item.workers_for(item.lo), item.lo

    def fits(item: _Item) -> bool:
        cpu = sum((i.cpu for i in admitted), Fraction(0)) - item.cpu + item.cpu_at(item.workers + 1)
        mem = sum(i.mem(i.workers) for i in admitted) + item.ram[1]
        return item.workers < item.cap and cpu <= usable and mem <= pool

    while True:
        candidates = [i for i in admitted if fits(i)]
        if not candidates:
            return
        pick = min(candidates, key=lambda i: (_share(i, total, ram_total), i.index))
        pick.workers += 1
        pick.cpu = pick.cpu_at(pick.workers)


def _fill(admitted: list[_Item], total: Fraction, budget: Budget, room: _Room) -> None:
    pool, usable = budget.ram_pool_mib - room.held_ram, total - room.held_cpu
    bounds = [(i.lo, min(i.hi, i.cap * i.demand.cpu_per_worker), i.demand.weight) for i in admitted]
    targets = water_fill(bounds, usable)
    for item, target in zip(admitted, targets, strict=True):
        item.cpu, item.workers = target, item.workers_for(target)
    if sum(i.mem(i.workers) for i in admitted) <= pool:
        return
    _progressive(admitted, (total, usable), pool, budget.ram_total_mib)
    for item, target in zip(admitted, targets, strict=True):
        if item.cpu < target:
            item.reasons.append(R_RAM_LIMITED)


def _grant(item: _Item, mode: str, fair: Fraction, total: Fraction, ram_total: int) -> Grant:
    reasons = [*item.reasons, mode if mode != FAIR else R_FAIR]
    if item.cpu == item.hi and item.hi < total:
        reasons.append(R_CAPPED)
    borrowed = max(Fraction(0), item.cpu - fair) if mode == FAIR else Fraction(0)
    if borrowed:
        reasons.append(R_BORROWED)
    share = _share(item, total, ram_total)
    mem = item.mem(item.workers)
    return Grant(item.demand.session_id, item.cpu, item.workers, mem, borrowed, share, item.level, tuple(reasons))


def allocate(budget: Budget, demands: Sequence[Demand], *, idle_weight: int = 0) -> Allocation:
    """Vector cấp phát cho mọi nhu cầu (cùng thứ tự). `idle_weight` = tổng weight các phiên có record nhưng không READY:
    chúng không giữ CPU, chỉ làm mốc phần công bằng để đánh dấu phần mượn."""
    _require(idle_weight >= 0, "idle_weight phải ≥ 0")
    _require(len({d.session_id for d in demands}) == len(demands), "trùng session_id: chuỗi cùng phiên dùng chung phần")
    running = sum(1 for d in demands if d.workers_held > 0)
    serial = budget.cpu_capacity <= SERIALIZED_MAX_CPU
    mode = FAIR if not serial else (SERIALIZED if running <= 1 else DRAIN)
    total = budget.cpu_budget if mode == FAIR else budget.cpu_capacity
    classified = [_classify(d, n, budget, total, mode) for n, d in enumerate(demands)]
    items = [c for c in classified if isinstance(c, _Item)]
    room = _Room(total, budget.ram_pool_mib)
    for demand, entry in zip(demands, classified, strict=True):
        if isinstance(entry, Grant) and demand.workers_held > 0:
            room.hold(demand, budget.ram_bound_per_worker_mib)
    admitted, blocked = _admit(items, budget, mode, room)
    if blocked:
        for item in admitted:
            item.cap = min(item.cap, max(item.workers_for(item.lo), item.demand.workers_held))
    _fill(admitted, total, budget, room)
    weights = sum(i.demand.weight for i in items) + idle_weight
    out: list[Grant] = []
    for entry in classified:
        if isinstance(entry, Grant):
            out.append(entry)
        elif any(entry is i for i in admitted):
            out.append(_grant(entry, mode, total * entry.demand.weight / weights, total, budget.ram_total_mib))
        else:
            out.append(_empty(entry.demand, entry.level, entry.reasons))
    used_cpu = sum((g.cpu for g in out), Fraction(0))
    used_ram = sum(g.mem_mib for g in out)
    # Chỗ trống = chưa cấp **và** chưa giữ: phần chuỗi đang chạy vẫn giữ (`room.held_*`) không được cấp lại (AUD-HAR-630).
    unused_cpu = total - used_cpu - room.held_cpu
    return Allocation(mode, total, unused_cpu, budget.ram_pool_mib - used_ram - room.held_ram, tuple(out))
