"""Sổ của khay CPU: định danh, phiên bản, epoch, vòng đời và giao thức update/ack (T-5239; SPEC-resource-budget §2.1,
§2.5; nghiên cứu CPU/RAM §7). Chỉ stdlib; không giữ khoá — người gọi (`xt_cpu_share.py`) giữ `flock` của khay.

Hợp đồng phiên bản: `registry.json` mang `schema` (bố cục sổ) và `min_protocol` (giao thức thấp nhất được ghi). Lease
giao thức 2 là tập cha của lease giao thức 1 (`pid`, `start`, `jobs`, `cpus`, `usable`, `memory_mib`), nên client cũ vẫn
thấy và tôn trọng lease mới (cầu tương thích). Chặn client cũ: `fence` nâng `min_protocol` và đặt `job-fence.json` (khớp
glob lease của client giao thức 1, không có `pid` → client đó dừng admission vì "lease CPU hỏng"); đường lùi: `unfence`.
Sổ hỏng, `schema` lạ, domain khác → từ chối có lý do, không bao giờ đọc thành sổ trống. Symlink hay chủ sai chỉ được kiểm
ở `registry.json` (`read_owned`); lease `job-*.json` hiện đọc không kiểm symlink/chủ (nợ AUD-HAR-634)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeIs

SCHEMA = 1
PROTOCOL = 2  # 1 = lease T-5082/T-5238 (không định danh, không epoch); 2 = lease có nonce/boot/epoch/target-applied
CAPS = ("identity", "epoch", "update-ack", "recovery", "fence")
HEADER = "registry.json"
FENCE = "job-fence.json"
UNKNOWN = "unknown"
RECOVER = "khôi phục: dừng mọi lệnh chạy qua khay rồi xoá thư mục khay (xem `xt_cpu_share.py registry status`)"
LEASE_ENV = "XT_CPU_SHARE_LEASE"
LABELS = {"session": "XT_RESOURCE_SESSION", "chain": "XT_RESOURCE_CHAIN", "phase": "XT_RESOURCE_PHASE"}
LABEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,63}")
NONCE_RE = re.compile(r"[0-9a-f]{16}")
BOOT_RE = re.compile(r"[0-9a-f-]{8,64}")
PID_DIR_RE = re.compile(r"[0-9]{1,10}")
MAX_JOBS = 999_999  # như JOBS_RE của khay

RUNNING = "RUNNING_PHASE"
DRAINING = "DRAINING"
RECOVERY = "RECOVERY_REQUIRED"
RELEASED = "RELEASED"
_FLOW = {
    "REGISTERED": {"QUEUED"},
    "QUEUED": {"ADMITTED"},
    "ADMITTED": {RUNNING},
    RUNNING: {"CHECKPOINT"},
    "CHECKPOINT": {RUNNING, "WAIT_EXTERNAL"},
    "WAIT_EXTERNAL": {"RESUME_QUEUED"},
    "RESUME_QUEUED": {"ADMITTED"},
    DRAINING: {RELEASED, RECOVERY},
    RECOVERY: {RELEASED},
    RELEASED: set(),
}
# Lỗi/huỷ/crash từ mọi trạng thái đang sống → DRAINING hoặc RECOVERY_REQUIRED (SPEC §2.1); "xong lệnh" ≠ "đã trả".
TRANSITIONS: dict[str, frozenset[str]] = {
    state: frozenset(nxt | ({DRAINING, RECOVERY} if state not in (DRAINING, RECOVERY, RELEASED) else set()))
    for state, nxt in _FLOW.items()
}


class Refused(ValueError):
    """Sổ hoặc cập nhật bị từ chối, kèm lý do để chẩn đoán."""


@dataclass(frozen=True)
class Identity:
    """Lần khởi động và domain (miền cùng thấy ngân sách, tiến trình và sổ) của tiến trình đang chạy."""

    boot: str
    domain: str


def boot_id(proc: Path) -> str:
    try:
        raw = (proc / "sys" / "kernel" / "random" / "boot_id").read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return UNKNOWN
    return raw if BOOT_RE.fullmatch(raw) else UNKNOWN


def namespace(proc: Path) -> str:
    """Namespace cgroup (mọi tiến trình cùng namespace thấy cùng một mã, khác nhóm cgroup vẫn chung domain)."""
    try:
        return os.readlink(proc / "self" / "ns" / "cgroup")
    except OSError:
        return UNKNOWN


def domain(boot: str, d: Path, proc: Path) -> str:
    parts = (boot, str(os.getuid()), namespace(proc), os.path.realpath(d))
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()[:32]


def identity(d: Path, proc: Path) -> Identity:
    boot = boot_id(proc)
    return Identity(boot, domain(boot, d, proc))


def labels(env: Mapping[str, str]) -> dict[str, str]:
    """Phiên/chuỗi/pha khai qua biến môi trường — tín hiệu phối hợp, không phải ranh giới bảo mật; sai mẫu → `unknown`."""
    out = {}
    for key, var in LABELS.items():
        raw = env.get(var, "").strip()
        out[key] = raw if LABEL_RE.fullmatch(raw) else UNKNOWN
    return out


def nonce() -> str:
    return os.urandom(8).hex()


def store(path: Path, data: Mapping[str, object]) -> None:
    """Ghi nguyên tử: tệp tạm riêng quyền 0600 (không theo umask, không theo symlink), `fsync`, rồi `os.replace` — đọc
    giữa chừng thấy bản cũ hoặc bản mới, không thấy bản dở."""
    tmp = path.with_name(f".{path.name}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        os.fchmod(f.fileno(), 0o600)  # tệp tạm sót từ lần ghi trước giữ quyền cũ
        f.write(json.dumps(data).encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_owned(path: Path) -> object:
    """JSON của một tệp sổ (dùng cho `registry.json`; lease `job-*.json` chưa qua hàm này): không theo symlink, phải là tệp thường của đúng người dùng; thiếu → None; hỏng → Refused.
    Đúng chủ nhưng dư bit ghi của nhóm/người khác (bản trước ghi theo umask 002) → sửa về 0600 rồi đọc."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise Refused(f"sổ khay không mở được ({path.name}: {e.strerror})") from e
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        os.close(fd)
        raise Refused(f"sổ khay sai loại hoặc chủ: {path.name}")
    with os.fdopen(fd, "rb") as f:
        if info.st_mode & 0o022:
            os.fchmod(f.fileno(), 0o600)
        raw = f.read()
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise Refused(f"sổ khay hỏng ({path.name}): không đọc như sổ trống; {RECOVER}") from e


def has_v2(entries: Iterable[Mapping[str, Any]]) -> bool:
    return any("nonce" in e for e in entries)


def raw_leases(d: Path) -> list[dict[str, Any]]:
    """Lease đọc thô (không kiểm sống, không dọn) để kiểm header trước mọi thao tác phá; tệp hỏng để `load` báo."""
    out = []
    for f in sorted(d.glob("job-*.json")):
        try:
            e = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(e, dict):
            out.append(e)
    return out


def fresh(ident: Identity) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "protocol": PROTOCOL,
        "caps": list(CAPS),
        "min_protocol": 1,
        "domain": ident.domain,
        "boot": ident.boot,
        "epoch": 0,
    }


def check(hdr: object) -> dict[str, Any]:
    """Kiểu và phiên bản của header; sai → Refused (dừng admission, không coi là trống)."""
    if not isinstance(hdr, dict) or type(hdr.get("schema")) is not int:
        raise Refused(f"sổ khay hỏng (registry.json không có schema): không đọc như sổ trống; {RECOVER}")
    if hdr["schema"] != SCHEMA:
        raise Refused(f"sổ khay schema {hdr['schema']} không được client này hiểu (schema {SCHEMA}); không ghi đè")
    for key in ("epoch", "min_protocol"):
        if type(hdr.get(key)) is not int or hdr[key] < 0:
            raise Refused(f"sổ khay hỏng (trường {key})")
    if not isinstance(hdr.get("boot"), str) or not isinstance(hdr.get("domain"), str):
        raise Refused("sổ khay hỏng (thiếu boot/domain)")
    if hdr["min_protocol"] > PROTOCOL:
        raise Refused(
            f"client giao thức {PROTOCOL} bị từ chối: domain yêu cầu ≥ {hdr['min_protocol']} từ epoch {hdr['epoch']}"
        )
    return hdr


def open_registry(d: Path, ident: Identity, leases: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Header đã kiểm (người gọi giữ khoá). Chưa có → tạo, trừ khi còn lease giao thức 2 (sổ mất header ≠ sổ trống).
    Khởi động mới (boot khác, đọc được) → nhận boot/domain mới, tăng epoch; lease của boot cũ do người gọi coi là chết."""
    raw = read_owned(d / HEADER)
    if raw is None:
        if has_v2(leases):
            raise Refused(f"sổ khay mất registry.json nhưng còn lease giao thức 2: không đọc như sổ trống; {RECOVER}")
        hdr = fresh(ident)
        store(d / HEADER, hdr)
        return hdr
    hdr = check(raw)
    if hdr["boot"] != ident.boot and ident.boot != UNKNOWN:
        hdr = {**hdr, "boot": ident.boot, "domain": ident.domain, "epoch": hdr["epoch"] + 1}
        store(d / HEADER, hdr)
    if hdr["domain"] != ident.domain:
        raise Refused("sổ khay thuộc domain khác (người dùng, namespace cgroup, thư mục hay lần khởi động khác)")
    return hdr


def next_epoch(hdr: Mapping[str, Any], leases: Iterable[Mapping[str, Any]]) -> int:
    """Epoch kế: vượt cả header lẫn mọi lease (crash giữa ghi lease và ghi header không làm epoch lùi)."""
    seen: list[int] = [e["epoch"] for e in leases if type(e.get("epoch")) is int]
    return max([int(hdr["epoch"]), *seen]) + 1


def commit_epoch(d: Path, hdr: Mapping[str, Any], epoch: int) -> dict[str, Any]:
    """Ghi header sau khi đã ghi lease của cùng epoch."""
    new = {**hdr, "epoch": epoch}
    store(d / HEADER, new)
    return new


def stale_boot(e: Mapping[str, Any], boot: str) -> bool:
    """Lease ghi ở lần khởi động khác: PID trùng không phải cùng tiến trình."""
    return isinstance(e.get("boot"), str) and UNKNOWN not in (e["boot"], boot) and e["boot"] != boot


def marker(pid: int, tag: str) -> str:
    return f"{pid}:{tag}"


def holders(pid: int, tag: str, proc: Path) -> list[int]:
    """PID còn mang dấu lease trong môi trường (kế thừa qua `setsid`, đổi TTY, leader đã thoát, supervisor bị SIGKILL).
    Giới hạn công bố: tiến trình tự xoá môi trường (`env -i`) hay không đọc được `environ` thì không thấy."""
    needle = f"{LEASE_ENV}={marker(pid, tag)}".encode()
    out = []
    for p in proc.iterdir():
        if not PID_DIR_RE.fullmatch(p.name):
            continue
        try:
            env = (p / "environ").read_bytes()
        except OSError:
            continue
        if needle in env.split(b"\0"):
            out.append(int(p.name))
    return out


def advance(e: Mapping[str, Any], state: str) -> dict[str, Any]:
    now = e.get("state", RUNNING)
    if state not in TRANSITIONS.get(now, frozenset()):
        raise Refused(f"chuyển trạng thái không hợp lệ: {now} → {state}")
    return {**e, "state": state}


def reserve(e: Mapping[str, Any], target: int, applied: int) -> dict[str, int]:
    """Phần đang giữ = max(applied, target): phần trả chỉ rời sổ sau ack, phần tăng được giữ ngay (SPEC §2.5 mục 1, 8)."""
    jobs = max(applied, target)
    per = e.get("memory_per_worker_mib", 0)
    return {"jobs": jobs, "memory_mib": per * jobs if type(per) is int else 0}


def lease(base: Mapping[str, Any], jobs: int, epoch: int, cost: int) -> dict[str, Any]:
    """Lease giao thức 2 mới: target = applied = phần cấp, không mượn, không chờ ack."""
    return {
        **base,
        "protocol": PROTOCOL,
        "epoch": epoch,
        "state": RUNNING,
        "target": jobs,
        "applied": jobs,
        "borrowed": 0,
        "pending": None,
        "jobs": jobs,
        "memory_per_worker_mib": cost,
        "memory_mib": cost * jobs,
    }


def count(value: object, low: int) -> TypeIs[int]:
    return type(value) is int and low <= value <= MAX_JOBS


def propose(e: Mapping[str, Any], epoch: int, target: int, borrowed: int) -> dict[str, Any]:
    """Authority đặt target mới ở `epoch`; workload phải ack đúng epoch đó. Epoch không mới hơn lease → từ chối."""
    if "nonce" not in e:
        raise Refused("lease giao thức 1 không nhận cập nhật")
    if not count(target, 1) or not count(borrowed, 0) or borrowed > target:
        raise Refused("target/borrowed không hợp lệ")
    if type(e.get("epoch")) is int and epoch <= e["epoch"]:
        raise Refused(f"cập nhật epoch {epoch} cũ (lease ở epoch {e['epoch']})")
    applied = e.get("applied")
    if not count(applied, 0):
        raise Refused("lease thiếu hoặc sai kiểu `applied`: không nhận cập nhật")
    pending = {"epoch": epoch, "target": target}
    return {
        **e,
        "epoch": epoch,
        "target": target,
        "borrowed": borrowed,
        "pending": pending,
        **reserve(e, target, applied),
    }


def acknowledge(e: Mapping[str, Any], tag: str, epoch: int, applied: int) -> dict[str, Any]:
    """Workload xác nhận đã áp `applied` worker cho cập nhật `epoch`. Ack cũ, lease khác hay áp vượt phần giữ → từ chối;
    áp một phần (applied > target) thì vẫn chờ, phần trả chưa rời sổ."""
    pending = e.get("pending")
    if e.get("nonce") != tag:
        raise Refused("ack cho lease khác (nonce không khớp)")
    if not isinstance(pending, dict):
        raise Refused("không có cập nhật nào chờ ack")
    if pending.get("epoch") != epoch:
        raise Refused(f"ack epoch {epoch} cũ; đang chờ epoch {pending.get('epoch')}")
    jobs, target = e.get("jobs"), e.get("target")
    if not count(jobs, 0) or not count(target, 1):
        raise Refused("lease thiếu hoặc sai kiểu `jobs`/`target`: không nhận ack")
    if not count(applied, 1) or applied > jobs:
        raise Refused(f"ack {applied} worker vượt phần đang giữ ({jobs})")
    left = pending if applied > target else None
    return {**e, "applied": applied, "pending": left, **reserve(e, target, applied)}


def view(e: Mapping[str, Any]) -> dict[str, object]:
    """Tóm tắt một lease cho `status` (không có môi trường hay argv)."""
    pending = e.get("pending")
    applied, target = e.get("applied", e.get("jobs")), e.get("target", e.get("jobs"))
    reclaim = max(0, applied - target) if isinstance(pending, dict) and type(applied) is type(target) is int else 0
    keys = ("pid", "protocol", "epoch", "state", "session", "chain", "phase", "jobs", "memory_mib", "borrowed")
    return {**{k: e.get(k) for k in keys}, "target": target, "applied": applied, "pending_reclaim": reclaim}


# Danh mục đường chạy máy đọc (SPEC-resource-budget §2.4, T-5243): (đường chạy, launcher, lớp, adapter, trạng thái, ghi
# chú). `managed` = qua khay, có test; `boundary` = ranh giới công bố, khay không quản lý (lý do ở ghi chú). Lớp: H đăng
# ký bắt buộc · C đường nhẹ khi chứng minh giới hạn nhỏ · L điều khiển hữu hạn.
MANAGED = "managed"
BOUNDARY = "boundary"
WRAPPED_TASKS = "gate gate-fast gate-par test test-shard test-combine test-weights lint typecheck build e2e"
OPT_IN_TASKS = "setup bootstrap"  # chỉ bọc khi bật adapter (`XT_CPU_POLICY=fair` hoặc `XT_RESOURCE_MANIFEST`)
PATHS: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        "dev-task.sh " + WRAPPED_TASKS,
        "cpu_share_wrap → xt_cpu_share.py run",
        "H",
        "phase",
        MANAGED,
        "gate/gate-fast: điểm dừng giữa các task (`checkpoint`); lệnh khai báo có XT_JOBS → xt_jobs, không thì unknown",
    ),
    (
        "dev-task.sh gate-par",
        "cpu_share_wrap",
        "H",
        "sublease",
        MANAGED,
        "lint 1 + typecheck 1 + build/test phần còn lại ≤ lease cha; dưới 3 worker chạy lần lượt; không co giãn giữa nhóm",
    ),
    (
        "bỏ bọc: XT_CPU_SHARE_ID có sẵn, XT_CPU_SHARE=off, CI",
        "cpu_share_wrap; off()",
        "-",
        "-",
        MANAGED,
        "XT_CPU_SHARE_ID chỉ được tin khi trỏ lease sống của tổ tiên (owned); CI tắt khay (SPEC §6 câu 6)",
    ),
    (
        "dev-task.sh setup",
        "cpu_share_wrap (opt-in)",
        "H",
        "unknown",
        MANAGED,
        "bật adapter: lease trước khi lệnh setup (pip install) chạy; mặc định baseline chạy ngoài khay như cũ",
    ),
    (
        "dev-task.sh bootstrap",
        "cpu_share_wrap (opt-in)",
        "H",
        "unknown",
        MANAGED,
        "như setup; python3 chưa đạt CPython 3.13 → probe hỏng, chạy như cũ (fail-open)",
    ),
    (
        "xt.py run_gate_shell (loop record, Gate PLAN, release/stage)",
        "xt_cpu_share.xt_argv → run --same-group (opt-in)",
        "H",
        "unknown",
        MANAGED,
        "bật adapter: lệnh chạy trong nhóm của xt.py, hết giờ killpg dừng cả lệnh lẫn hậu duệ, khay trả lease khi lệnh"
        " thoát; đã ở trong lease (Gate gọi từ dev-task.sh) hay mặc định baseline → chạy như cũ",
    ),
    (
        "xt.py mutate-guard",
        "xt_cpu_share.xt_held + xt_threads (opt-in)",
        "H",
        "xt_jobs",
        MANAGED,
        "số luồng = XT_JOBS (grant, trần --jobs); không có thì --jobs rồi phần khay ước lượng, không lấy os.cpu_count();"
        " --list/--run-one là L",
    ),
    (
        "xt.py test-weights gọi trực tiếp",
        "xt_cpu_share.xt_held (opt-in)",
        "H",
        "unknown",
        MANAGED,
        "một lease cho cả lượt đo tuần tự; từng id vẫn ở nhóm riêng, hết giờ dừng cả nhóm",
    ),
    (
        "xt.py perf field-export",
        "xt_field.export → xt_argv (opt-in)",
        "C",
        "unknown",
        MANAGED,
        "nhóm tiến trình riêng: hết giờ (120 s) dừng cả nhóm, không chỉ tiến trình con trực tiếp",
    ),
    (
        "xt.py perf sample/trial",
        "xt_cpu_share.xt_held (opt-in)",
        "H",
        "unknown",
        MANAGED,
        "lease cho chính xt.py (không thêm tiến trình bọc vào số đo); trial: lệnh đo qua allowlist D-366 chỉ nhận"
        " affinity/nice, XT_JOBS/XT_CPU_SHARE_ID qua `env.pass`; start/status/abort/log và compare/guard là L",
    ),
    ("xt.py autonomy-bench", "xt.py", "C", "none", BOUNDARY, "duyệt corpus fixture; chưa có hồ sơ"),
    (
        "build của core = xt.py stats",
        "dev-task.sh build",
        "L",
        "none",
        MANAGED,
        "thống kê metadata, không áp hồ sơ biên dịch",
    ),
    ("git commit (hook → gate-fast)", "hook → dev-task.sh", "L", "phase", MANAGED, "phần gate là gate-fast"),
    ("pack/install/upgrade core", "install.py, xt_pack.py", "C", "none", BOUNDARY, "chưa kiểm hồ sơ"),
    (
        "pack web-api-ts (Vitest), preview/Docker Compose",
        "lệnh của pack",
        "H",
        "unknown",
        BOUNDARY,
        "service ngoài cây (builder, container) — ngoài khay",
    ),
    (
        "app serve, DB, watch, daemon",
        "lệnh dự án đích",
        "C",
        "unknown",
        BOUNDARY,
        "RAM thường trú tính riêng; service ngoài cây",
    ),
    ("loop run, pr next, merge-watch", "xt.py", "L", "none", BOUNDARY, "compute ở remote; client chỉ chờ"),
    ("CI hosted", "runner GitHub", "H", "-", BOUNDARY, "khay tắt khi CI; runner tự host dùng chung chưa có hợp đồng"),
)


def paths() -> list[dict[str, str]]:
    keys = ("path", "launcher", "class", "adapter", "status", "note")
    return [dict(zip(keys, row, strict=True)) for row in PATHS]


def fence(d: Path, hdr: Mapping[str, Any], epoch: int, minimum: int) -> dict[str, Any]:
    """Chuyển epoch kèm yêu cầu giao thức tối thiểu; client thấp hơn (kể cả client giao thức 1 khởi chạy về sau) bị từ
    chối có lý do."""
    if not 1 <= minimum <= PROTOCOL:
        raise Refused(f"min_protocol phải trong 1..{PROTOCOL}")
    if minimum > 1:
        store(d / FENCE, {"fence": epoch, "min_protocol": minimum})
    else:
        (d / FENCE).unlink(missing_ok=True)
    new = {**hdr, "min_protocol": minimum, "epoch": epoch}
    store(d / HEADER, new)
    return new
