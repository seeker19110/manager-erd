"""T-5239 (RM2-01): sổ của khay CPU — định danh, phiên bản, epoch, vòng đời, update/ack và giữ lease khi còn hậu duệ.

Ca biên theo SPEC-resource-budget §3 (T-5239): sổ hỏng/schema lạ dừng admission; client cũ sau chuyển epoch bị từ chối;
`XT_CPU_SHARE_ID` đặt tay không bỏ qua khay; supervisor bị SIGKILL còn hậu duệ `setsid` giữ reservation ở
RECOVERY_REQUIRED; PID trùng ở lần khởi động khác không coi là sống; ba chuỗi của một phiên dùng chung phần của phiên.
/proc giả cho phần thuần; tiến trình thật cho SIGKILL/`setsid`. Khay luôn ở thư mục tạm, không đụng khay thật."""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt_cpu_share as cs
import xt_resource_registry as reg

SCRIPT = ROOT / "scripts" / "xt_cpu_share.py"
DEAD = 4_194_305  # vượt pid_max của Linux: không thể là tiến trình đang sống
TAG = "0123456789abcdef"


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XT_CPU", "XT_JOBS", "XT_RESOURCE_")) and k != "CI"}
    env.update(extra)
    return env


def poll_until(done: Callable[[], bool], limit: float = 60.0) -> None:
    """Chờ điều kiện (chống treo); khẳng định nằm ở assert của người gọi, không ở thời gian."""
    end = time.monotonic() + limit
    while not done() and time.monotonic() < end:
        time.sleep(0.05)


class FakeProc:
    """/proc giả: boot_id, namespace cgroup, environ của từng PID."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()

    def boot(self, value: str) -> None:
        f = self.root / "sys" / "kernel" / "random" / "boot_id"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(value + "\n", encoding="ascii")

    def environ(self, pid: int, *pairs: str) -> Path:
        d = self.root / str(pid)
        d.mkdir(exist_ok=True)
        f = d / "environ"
        f.write_bytes(b"\0".join(p.encode() for p in pairs) + b"\0")
        return f


class IdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proc = FakeProc(self.tmp / "proc")

    def test_boot_id_namespace_and_domain(self):
        self.assertEqual(reg.boot_id(self.proc.root), reg.UNKNOWN)  # thiếu nguồn → unknown, không bỏ kiểm
        self.proc.boot("zz not a boot id")
        self.assertEqual(reg.boot_id(self.proc.root), reg.UNKNOWN)
        (self.proc.root / "sys" / "kernel" / "random" / "boot_id").write_bytes(b"\xff\xfe")
        self.assertEqual(reg.boot_id(self.proc.root), reg.UNKNOWN)
        self.proc.boot("6f1c2a5e-0000-4000-8000-00000000abcd")
        self.assertEqual(reg.boot_id(self.proc.root), "6f1c2a5e-0000-4000-8000-00000000abcd")
        self.assertEqual(reg.namespace(self.proc.root), reg.UNKNOWN)
        (self.proc.root / "self" / "ns").mkdir(parents=True)
        (self.proc.root / "self" / "ns" / "cgroup").symlink_to("cgroup:[4026531835]")
        self.assertEqual(reg.namespace(self.proc.root), "cgroup:[4026531835]")
        a = reg.identity(self.tmp / "a", self.proc.root)
        self.assertEqual(a, reg.identity(self.tmp / "a", self.proc.root))
        self.assertNotEqual(a.domain, reg.identity(self.tmp / "b", self.proc.root).domain)
        self.assertNotEqual(a.domain, reg.domain("other-boot", self.tmp / "a", self.proc.root))

    def test_labels_and_nonce(self):
        env = {"XT_RESOURCE_SESSION": " s-1 ", "XT_RESOURCE_CHAIN": "has space", "XT_RESOURCE_PHASE": "gate-fast/test"}
        self.assertEqual(reg.labels(env), {"session": "s-1", "chain": reg.UNKNOWN, "phase": "gate-fast/test"})
        self.assertEqual(reg.labels({"XT_RESOURCE_SESSION": "x" * 65})["session"], reg.UNKNOWN)
        self.assertEqual(set(reg.labels({}).values()), {reg.UNKNOWN})
        self.assertRegex(reg.nonce(), reg.NONCE_RE)
        self.assertNotEqual(reg.nonce(), reg.nonce())


class HeaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp / "tray"
        self.d.mkdir(mode=0o700)
        self.ident = reg.Identity("boot-aaaa", "dom")
        self.head = self.d / reg.HEADER

    def write(self, data: object) -> None:
        self.head.write_text(json.dumps(data), encoding="utf-8")

    def refused(self, needle: str, leases: list[dict[str, Any]] | None = None) -> None:
        with self.assertRaises(reg.Refused) as ctx:
            reg.open_registry(self.d, self.ident, leases or [])
        self.assertIn(needle, str(ctx.exception))

    def test_missing_header_is_created_unless_protocol_two_leases_remain(self):
        self.refused("mất registry.json", [{"pid": 5, "nonce": TAG}])
        self.assertFalse(self.head.exists())
        hdr = reg.open_registry(self.d, self.ident, [{"pid": 5, "jobs": 2}])  # lease giao thức 1: cầu tương thích
        self.assertEqual(hdr, reg.fresh(self.ident))
        self.assertEqual(json.loads(self.head.read_text()), hdr)
        self.assertEqual(reg.open_registry(self.d, self.ident, []), hdr)

    def test_corrupt_or_unknown_registry_is_never_empty(self):
        self.head.write_text('{"schema": 1, "epo', encoding="utf-8")  # ghi dở
        self.refused("xoá thư mục khay")  # thông điệp có cách khôi phục
        self.head.write_bytes(b"\xff")
        self.refused("không đọc như sổ trống")
        for data, needle in (
            ([], "không có schema"),
            ({"schema": "1"}, "không có schema"),
            ({**reg.fresh(self.ident), "schema": 2}, "schema 2 không được client này hiểu"),
            ({**reg.fresh(self.ident), "epoch": -1}, "trường epoch"),
            ({**reg.fresh(self.ident), "min_protocol": "2"}, "trường min_protocol"),
            ({**reg.fresh(self.ident), "boot": None}, "thiếu boot/domain"),
            ({**reg.fresh(self.ident), "domain": 3}, "thiếu boot/domain"),
            (
                {**reg.fresh(self.ident), "min_protocol": reg.PROTOCOL + 1},
                f"client giao thức {reg.PROTOCOL} bị từ chối",
            ),
        ):
            with self.subTest(data=data):
                self.write(data)
                self.refused(needle)

    def test_symlink_directory_and_permissions_fail_closed(self):
        target = self.tmp / "elsewhere.json"
        target.write_text(json.dumps(reg.fresh(self.ident)), encoding="utf-8")
        self.head.symlink_to(target)
        self.refused("không mở được")
        self.head.unlink()
        self.head.mkdir()
        self.refused("sai loại hoặc chủ")
        self.head.rmdir()
        self.write(reg.fresh(self.ident))
        self.head.chmod(0o600)
        with mock.patch.object(reg.os, "getuid", return_value=os.getuid() + 1):
            self.refused("sai loại hoặc chủ")

    def test_header_written_under_old_umask_is_repaired_not_refused(self):
        """Header 0664/0666 đúng chủ (bản trước ghi theo umask 002) → sửa về 0600 rồi đọc; khác chủ vẫn từ chối."""
        for mode in (0o664, 0o666):
            with self.subTest(mode=oct(mode)):
                self.write(reg.fresh(self.ident))
                self.head.chmod(mode)
                self.assertEqual(reg.open_registry(self.d, self.ident, []), reg.fresh(self.ident))
                self.assertEqual(self.head.stat().st_mode & 0o777, 0o600)

    def test_store_ignores_umask_and_stale_temp_mode(self):
        old = os.umask(0o002)
        self.addCleanup(os.umask, old)
        stale = self.d / f".{reg.HEADER}.tmp"
        stale.write_text("dở", encoding="utf-8")
        stale.chmod(0o666)  # tệp tạm sót lại từ lần ghi bị ngắt
        reg.store(self.head, {"a": 1})
        self.assertEqual((self.head.stat().st_mode & 0o777, json.loads(self.head.read_text())), (0o600, {"a": 1}))
        self.assertFalse(stale.exists())
        stale.symlink_to(self.tmp / "nowhere")
        with self.assertRaises(OSError):  # tệp tạm là symlink: không ghi qua nó
            reg.store(self.head, {"a": 2})

    def test_raw_leases_reads_without_judging(self):
        (self.d / "job-1.json").write_text(json.dumps({"pid": 1, "nonce": TAG}), encoding="utf-8")
        (self.d / "job-2.json").write_text("{", encoding="utf-8")
        (self.d / "job-3.json").write_text("[]", encoding="utf-8")
        (self.d / "job-dir.json").mkdir()
        self.assertEqual(reg.raw_leases(self.d), [{"pid": 1, "nonce": TAG}])

    def test_new_boot_is_adopted_and_other_domain_refused(self):
        self.write({**reg.fresh(self.ident), "epoch": 4})
        rebooted = reg.Identity("boot-bbbb", "dom-2")
        hdr = reg.open_registry(self.d, rebooted, [])
        self.assertEqual((hdr["boot"], hdr["domain"], hdr["epoch"]), ("boot-bbbb", "dom-2", 5))
        self.assertEqual(json.loads(self.head.read_text())["epoch"], 5)
        with self.assertRaises(reg.Refused):  # mất nguồn boot: không tự nhận domain mới
            reg.open_registry(self.d, reg.Identity(reg.UNKNOWN, "dom-x"), [])
        with self.assertRaises(reg.Refused) as ctx:
            reg.open_registry(self.d, reg.Identity("boot-bbbb", "dom-3"), [])
        self.assertIn("domain khác", str(ctx.exception))

    def test_epoch_survives_crash_between_lease_and_header(self):
        hdr = {**reg.fresh(self.ident), "epoch": 3}
        leases = [{"epoch": 7}, {"epoch": "9"}, {}]
        self.assertEqual(reg.next_epoch(hdr, leases), 8)
        self.assertEqual(reg.next_epoch(hdr, []), 4)
        self.assertEqual(reg.commit_epoch(self.d, hdr, 8)["epoch"], 8)
        self.assertEqual(json.loads(self.head.read_text())["epoch"], 8)

    def test_stale_boot(self):
        self.assertTrue(reg.stale_boot({"boot": "a"}, "b"))
        self.assertFalse(reg.stale_boot({"boot": "a"}, "a"))
        self.assertFalse(reg.stale_boot({"boot": reg.UNKNOWN}, "b"))
        self.assertFalse(reg.stale_boot({"boot": "a"}, reg.UNKNOWN))
        self.assertFalse(reg.stale_boot({}, "b"))  # lease giao thức 1: kiểm bằng thời điểm khởi động như cũ


class LifecycleTest(unittest.TestCase):
    def test_happy_path_and_failure_edges(self):
        path = ["REGISTERED", "QUEUED", "ADMITTED", reg.RUNNING, "CHECKPOINT", "WAIT_EXTERNAL", "RESUME_QUEUED"]
        e: dict[str, Any] = {"state": path[0]}
        for state in [*path[1:], "ADMITTED", reg.RUNNING, "CHECKPOINT", reg.RUNNING, reg.DRAINING, reg.RELEASED]:
            e = reg.advance(e, state)
        self.assertEqual(e["state"], reg.RELEASED)
        for state in path:
            self.assertLessEqual({reg.DRAINING, reg.RECOVERY}, reg.TRANSITIONS[state])
        self.assertEqual(reg.advance({}, reg.RECOVERY)["state"], reg.RECOVERY)  # mặc định đang chạy
        self.assertEqual(reg.advance({"state": reg.DRAINING}, reg.RECOVERY)["state"], reg.RECOVERY)
        self.assertEqual(reg.advance({"state": reg.RECOVERY}, reg.RELEASED)["state"], reg.RELEASED)
        for now, nxt in ((reg.RELEASED, reg.RUNNING), ("REGISTERED", reg.RUNNING), ("lạ", reg.DRAINING)):
            with self.subTest(now=now), self.assertRaises(reg.Refused):
                reg.advance({"state": now}, nxt)
        self.assertNotIn(reg.RUNNING, reg.TRANSITIONS[reg.RECOVERY])  # phục hồi không tự cấp lại


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        base = {"pid": 10, "start": "1", "nonce": TAG, "cpus": [2, 3, 4, 5], "usable": 12}
        self.e = reg.lease(base, 4, 3, 100)

    def test_new_lease_is_superset_of_protocol_one(self):
        self.assertEqual((self.e["target"], self.e["applied"], self.e["borrowed"], self.e["pending"]), (4, 4, 0, None))
        self.assertEqual((self.e["jobs"], self.e["memory_mib"], self.e["epoch"]), (4, 400, 3))
        for key in ("pid", "start", "jobs", "cpus", "usable", "memory_mib"):
            self.assertIn(key, self.e)

    def test_shrink_keeps_reservation_until_ack(self):
        e = reg.propose(self.e, 5, 2, 0)
        self.assertEqual((e["target"], e["applied"], e["jobs"], e["memory_mib"]), (2, 4, 4, 400))
        self.assertEqual(reg.view(e)["pending_reclaim"], 2)
        with self.assertRaises(reg.Refused) as ctx:
            reg.acknowledge(e, TAG, 4, 2)
        self.assertIn("ack epoch 4 cũ", str(ctx.exception))
        partial = reg.acknowledge(e, TAG, 5, 3)  # mới trả một phần: vẫn chờ, phần trả chưa rời sổ
        self.assertEqual((partial["applied"], partial["jobs"], partial["pending"]), (3, 3, e["pending"]))
        done = reg.acknowledge(partial, TAG, 5, 2)
        self.assertEqual((done["applied"], done["jobs"], done["memory_mib"], done["pending"]), (2, 2, 200, None))
        self.assertEqual(reg.view(done)["pending_reclaim"], 0)

    def test_grow_reserves_now_and_borrowed_is_tracked(self):
        e = reg.propose(self.e, 4, 6, 2)
        self.assertEqual((e["jobs"], e["borrowed"], e["pending"]), (6, 2, {"epoch": 4, "target": 6}))
        self.assertEqual(reg.acknowledge(e, TAG, 4, 6)["applied"], 6)

    def test_rejections(self):
        pending = reg.propose(self.e, 4, 2, 0)
        cases: list[tuple[Callable[[], object], str]] = [
            (lambda: reg.propose({"pid": 1, "jobs": 2}, 9, 1, 0), "giao thức 1"),
            (lambda: reg.propose(self.e, 9, 0, 0), "không hợp lệ"),
            (lambda: reg.propose(self.e, 9, True, 0), "không hợp lệ"),
            (lambda: reg.propose(self.e, 9, 2, 3), "không hợp lệ"),
            (lambda: reg.propose(self.e, 9, 2, -1), "không hợp lệ"),
            (lambda: reg.propose(self.e, 3, 2, 0), "epoch 3 cũ"),
            (lambda: reg.acknowledge(pending, "f" * 16, 4, 2), "nonce"),
            (lambda: reg.acknowledge(self.e, TAG, 3, 4), "không có cập nhật"),
            (lambda: reg.acknowledge(pending, TAG, 4, 5), "vượt phần đang giữ"),
            (lambda: reg.acknowledge(pending, TAG, 4, 0), "vượt phần đang giữ"),
        ]
        for call, needle in cases:
            with self.subTest(needle=needle), self.assertRaises(reg.Refused) as ctx:
                call()
            self.assertIn(needle, str(ctx.exception))
        no_epoch = {k: v for k, v in self.e.items() if k not in ("epoch", "memory_per_worker_mib")}
        e = reg.propose(no_epoch, 1, 2, 0)
        self.assertEqual((e["epoch"], e["memory_mib"]), (1, 0))

    def test_malformed_lease_counts_refused_not_crash(self):
        bare = {"nonce": TAG, "epoch": 1, "jobs": 2}
        for applied in (None, "2", True, 2.0, -1):
            odd = {**bare} if applied is None else {**bare, "applied": applied}
            with self.subTest(applied=applied), self.assertRaises(reg.Refused):
                reg.propose(odd, 2, 1, 0)
        pending = {"epoch": 4, "target": 1}
        for patch in ({"jobs": None}, {"jobs": "2"}, {"target": None}, {"target": "1"}):
            odd = {**reg.propose(self.e, 4, 2, 0), "pending": pending, **patch}
            with self.subTest(patch=patch), self.assertRaises(reg.Refused):
                reg.acknowledge(odd, TAG, 4, 2)

    def test_view_of_old_and_new_leases(self):
        old = reg.view({"pid": 3, "jobs": 2})
        self.assertEqual((old["target"], old["applied"], old["pending_reclaim"], old["state"]), (2, 2, 0, None))
        odd = reg.view({"pid": 3, "jobs": 2, "pending": {"epoch": 1}, "applied": "x", "target": 1})
        self.assertEqual(odd["pending_reclaim"], 0)


class FenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp
        self.hdr = reg.fresh(reg.Identity("b", "d"))

    def test_fence_blocks_old_clients_and_unfence_rolls_back(self):
        for bad in (0, reg.PROTOCOL + 1):
            with self.subTest(bad=bad), self.assertRaises(reg.Refused):
                reg.fence(self.d, self.hdr, 1, bad)
        hdr = reg.fence(self.d, self.hdr, 2, reg.PROTOCOL)
        self.assertEqual((hdr["min_protocol"], hdr["epoch"]), (reg.PROTOCOL, 2))
        fence = self.d / reg.FENCE
        self.assertTrue(fence.match("job-*.json"))  # nằm trong glob lease của client giao thức 1
        self.assertIsNone(cs.read_entry(fence))  # không có `pid` → client giao thức 1 báo "lease CPU hỏng", dừng
        hdr = reg.fence(self.d, hdr, 3, 1)
        self.assertEqual(hdr["min_protocol"], 1)
        self.assertFalse(fence.exists())
        self.assertEqual(json.loads((self.d / reg.HEADER).read_text())["epoch"], 3)


class HoldersTest(unittest.TestCase):
    def test_fake_proc(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        proc = FakeProc(tmp / "proc")
        proc.boot("abcdef01")
        proc.environ(11, "A=1", f"{reg.LEASE_ENV}=7:{TAG}")
        proc.environ(12, f"{reg.LEASE_ENV}=7:{TAG}x")  # dấu khác
        proc.environ(13, f"{reg.LEASE_ENV}=8:{TAG}")  # chủ khác
        (proc.root / "14").mkdir()  # không đọc được environ
        self.assertEqual(reg.holders(7, TAG, proc.root), [11])

    def test_real_descendant_carries_marker(self):
        tag = reg.nonce()
        env = {**clean_env(), reg.LEASE_ENV: reg.marker(os.getpid(), tag)}
        with subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.read()"], env=env, stdin=subprocess.PIPE
        ) as p:
            # 1 CPU: cha có thể đọc `environ` ngay sau exec, trước khi con dựng xong bộ nhớ — chờ tới khi thấy dấu
            poll_until(lambda: p.pid in reg.holders(os.getpid(), tag, Path("/proc")))
            self.assertIn(p.pid, reg.holders(os.getpid(), tag, Path("/proc")))
            p.communicate(b"", timeout=60)
        self.assertNotIn(p.pid, reg.holders(os.getpid(), tag, Path("/proc")))


class AdmissionTest(unittest.TestCase):
    """Khay qua `xt_cpu_share` với /proc giả: sổ được kiểm trong khoá trước khi cấp."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp / "tray"
        self.d.mkdir(mode=0o700)
        self.proc = FakeProc(self.tmp / "proc")
        self.sh = cs.shape({}, ids=range(14))
        self.err = io.StringIO()
        self.enterContext(redirect_stderr(self.err))
        self.other_pid = os.getppid()  # sống, không phải tổ tiên trong /proc giả
        reg.open_registry(self.d, reg.identity(self.d, self.proc.root), [])  # sổ đã có header trước lease giả

    def attempt(self, **tags: str) -> cs.Job | str:
        return cs.attempt(self.d, self.sh, False, (0.85, 0.70), self.proc.root, lambda _n: 0.0, tags=tags)

    def lease(self, pid: int, **data: object) -> Path:
        f = self.d / f"{cs.JOB}{pid}.json"
        f.write_text(json.dumps({"pid": pid, **data}), encoding="utf-8")
        return f

    def test_grant_writes_protocol_two_lease_and_epoch(self):
        got = self.attempt(session="s1", chain="c1", phase="gate/test")
        self.assertIsInstance(got, cs.Job)
        assert isinstance(got, cs.Job)
        e = json.loads((self.d / f"{cs.JOB}{os.getpid()}.json").read_text())
        self.assertEqual((e["session"], e["chain"], e["phase"], e["state"]), ("s1", "c1", "gate/test", reg.RUNNING))
        self.assertEqual((e["nonce"], e["target"], e["applied"], e["jobs"]), (got.tag, got.jobs, got.jobs, got.jobs))
        self.assertEqual(json.loads((self.d / reg.HEADER).read_text())["epoch"], e["epoch"])
        self.assertEqual(got.owner, os.getpid())
        self.assertEqual(json.loads((self.d / reg.HEADER).read_text())["epoch"], 1)

    def test_corrupt_registry_stops_admission(self):
        (self.d / reg.HEADER).write_text("{", encoding="utf-8")
        with self.assertRaises(reg.Refused):
            self.attempt()
        self.assertEqual(list(self.d.glob("job-*.json")), [])
        (self.d / reg.HEADER).unlink()
        self.lease(self.other_pid, nonce=TAG, jobs=2, cpus=[2, 3])
        with self.assertRaises(reg.Refused) as ctx:  # header mất nhưng còn lease giao thức 2
            self.attempt()
        self.assertIn("không đọc như sổ trống", str(ctx.exception))

    def test_old_client_after_epoch_change_is_refused(self):
        self.assertIsInstance(self.attempt(), cs.Job)
        cs.release(self.d, self.proc.root)
        with mock.patch.object(reg, "PROTOCOL", reg.PROTOCOL + 1):  # bản mới chuyển epoch, yêu cầu giao thức mới
            hdr = json.loads((self.d / reg.HEADER).read_text())
            reg.fence(self.d, hdr, hdr["epoch"] + 1, reg.PROTOCOL)
        with self.assertRaises(reg.Refused) as ctx:  # client hiện hành (cũ hơn) khởi chạy sau đó
            self.attempt()
        self.assertIn("bị từ chối", str(ctx.exception))
        self.assertEqual([p.name for p in self.d.glob("job-*.json")], [reg.FENCE])

    def test_fence_file_is_not_a_lease_for_current_clients(self):
        hdr = reg.open_registry(self.d, reg.identity(self.d, self.proc.root), [])
        reg.fence(self.d, hdr, 1, reg.PROTOCOL)
        self.assertIsInstance(self.attempt(), cs.Job)
        self.assertTrue((self.d / reg.FENCE).exists())

    def test_old_protocol_lease_is_still_counted(self):
        self.lease(self.other_pid, jobs=6, cpus=[2, 3, 4, 5, 6, 7])
        got = self.attempt()
        self.assertEqual(got, cs.Job((8, 9, 10, 11, 12, 13), 6))

    def test_lease_from_other_boot_is_dead(self):
        self.proc.boot("bbbb0000")
        (self.d / reg.HEADER).write_text(
            json.dumps({**reg.fresh(reg.Identity("aaaa0000", "x")), "epoch": 2}), encoding="utf-8"
        )
        f = self.lease(self.other_pid, nonce=TAG, boot="aaaa0000", jobs=8, cpus=list(range(2, 10)))
        self.proc.environ(77, f"{reg.LEASE_ENV}={self.other_pid}:{TAG}")  # dấu cũ không cứu lease của boot khác
        self.assertEqual(self.attempt(), cs.Job(tuple(range(2, 10)), 8))
        self.assertFalse(f.exists())
        self.assertEqual(json.loads((self.d / reg.HEADER).read_text())["boot"], "bbbb0000")

    def test_dead_supervisor_with_descendants_keeps_reservation(self):
        f = self.lease(DEAD, nonce=TAG, jobs=8, cpus=list(range(2, 10)), state=reg.RUNNING)
        rec = self.d / f"{cs.JOB}{DEAD}-{TAG}.json"
        held = self.proc.environ(4242, f"{reg.LEASE_ENV}={DEAD}:{TAG}")
        got = self.attempt()
        self.assertEqual(got, cs.Job((10, 11, 12, 13), 4))  # 8 vẫn bị giữ: không cấp lại
        self.assertFalse(f.exists())  # chuyển sang tên riêng theo nonce
        self.assertEqual(json.loads(rec.read_text())["state"], reg.RECOVERY)
        self.assertIn("RECOVERY_REQUIRED", self.err.getvalue())
        cs.release(self.d, self.proc.root)
        self.err.truncate(0)
        self.assertEqual(self.attempt(), cs.Job((10, 11, 12, 13), 4))  # đã ở RECOVERY: không ghi lại
        self.assertNotIn("RECOVERY_REQUIRED", self.err.getvalue())
        cs.release(self.d, self.proc.root)
        held.unlink()
        self.assertEqual(self.attempt(), cs.Job(tuple(range(2, 10)), 8))  # hết hậu duệ → lease rời sổ
        self.assertFalse(rec.exists())

    def test_recovery_lease_survives_pid_reuse(self):
        """PID của supervisor đã chết được cấp lại cho supervisor mới: lease RECOVERY còn hậu duệ không bị ghi đè."""
        me = os.getpid()
        stat = self.proc.root / str(me) / "stat"
        stat.parent.mkdir()
        stat.write_text(f"{me} (py) S 1 " + " ".join(["0"] * 17) + " 999\n", encoding="utf-8")
        for state in (reg.RUNNING, reg.RECOVERY):  # bản cũ ghi RECOVERY dưới tên theo PID; bản này đổi tên
            with self.subTest(state=state):
                f = self.lease(me, start="1", nonce=TAG, jobs=8, cpus=list(range(2, 10)), state=state)
                self.proc.environ(4242, f"{reg.LEASE_ENV}={me}:{TAG}")
                got = self.attempt()
                self.assertEqual(got, cs.Job((10, 11, 12, 13), 4))
                rec = json.loads((self.d / f"{cs.JOB}{me}-{TAG}.json").read_text())
                self.assertEqual((rec["state"], rec["jobs"], rec["start"]), (reg.RECOVERY, 8, "1"))
                new = json.loads(f.read_text())
                self.assertEqual((new["start"], new["jobs"]), ("999", 4))
                self.assertNotEqual(new["nonce"], TAG)
                # update/ack chọn lease đang chạy của PID, không chạm lease RECOVERY cùng PID (tên xếp trước).
                self.assertEqual(cs.update(self.d, me, 2, proc=self.proc.root)["nonce"], new["nonce"])
                f.unlink()
                (self.d / f"{cs.JOB}{me}-{TAG}.json").unlink()

    def test_recovery_file_already_named_is_kept_as_is(self):
        rec = self.lease(DEAD, nonce=TAG, jobs=8, cpus=list(range(2, 10)), state=reg.RUNNING)
        rec = rec.rename(self.d / f"{cs.JOB}{DEAD}-{TAG}.json")
        self.proc.environ(4242, f"{reg.LEASE_ENV}={DEAD}:{TAG}")
        self.assertEqual(self.attempt(), cs.Job((10, 11, 12, 13), 4))
        self.assertEqual(json.loads(rec.read_text())["state"], reg.RECOVERY)

    def test_other_domain_keeps_its_leases(self):
        """Sổ của domain khác: từ chối trước khi dọn; lease của domain kia còn nguyên (không thành sổ trống)."""
        ident = reg.identity(self.d, self.proc.root)
        (self.d / reg.HEADER).write_text(json.dumps(reg.fresh(reg.Identity(ident.boot, "khác"))), encoding="utf-8")
        f = self.lease(DEAD, nonce=TAG, jobs=8, cpus=list(range(2, 10)))
        with self.assertRaises(reg.Refused) as ctx:
            self.attempt()
        self.assertIn("domain khác", str(ctx.exception))
        self.assertTrue(f.exists())

    def test_dead_or_broken_waiters_are_dropped_not_counted(self):
        broken = self.d / f"{cs.WAIT}7.json"
        broken.write_text("{", encoding="utf-8")
        dead = self.lease(DEAD, head=True)
        dead = dead.rename(self.d / f"{cs.WAIT}{DEAD}.json")
        self.assertEqual(cs.load(self.d, cs.WAIT, self.proc.root), [])
        self.assertEqual((broken.exists(), dead.exists()), (False, False))

    def test_dead_owner_without_valid_nonce_is_removed(self):
        for data in ({"nonce": TAG}, {"nonce": "bad"}, {}):
            with self.subTest(data=data):
                f = self.lease(DEAD, jobs=8, cpus=list(range(2, 10)), **data)
                self.assertEqual(self.attempt(), cs.Job(tuple(range(2, 10)), 8))
                self.assertFalse(f.exists())
                cs.release(self.d, self.proc.root)

    def test_chains_of_one_session_share_the_session_part(self):
        self.lease(self.other_pid, nonce=TAG, session="S", jobs=4, cpus=[2, 3, 4, 5])
        self.assertEqual(self.attempt(session="T"), cs.Job(tuple(range(6, 12)), 6))  # phiên khác: phần của 2 phiên
        cs.release(self.d, self.proc.root)
        self.assertEqual(self.attempt(session="S"), cs.Job((6, 7, 8, 9), 4))  # cùng phiên: 8 − 4 đang giữ
        cs.release(self.d, self.proc.root)
        self.lease(1, nonce=TAG, session="S", jobs=4, cpus=[6, 7, 8, 9])
        self.assertEqual(self.attempt(session="S"), "hết ngân sách CPU")  # chuỗi thứ ba không thành suất mới
        self.assertEqual(self.attempt(), cs.Job((10, 11, 12, 13), 4))  # không khai phiên: phần còn lại của khay
        self.assertEqual(cs.units([{"session": "S"}, {"session": "S"}, {}, {"session": 3}]), 3)

    def test_update_and_ack_protocol(self):
        got = self.attempt()
        assert isinstance(got, cs.Job)
        me = os.getpid()
        e = cs.update(self.d, me, 2, proc=self.proc.root)
        self.assertEqual((e["target"], e["jobs"]), (2, got.jobs))
        with self.assertRaises(reg.Refused):
            cs.ack(self.d, me, got.tag, e["epoch"] - 1, 2, proc=self.proc.root)
        done = cs.ack(self.d, me, got.tag, e["epoch"], 2, proc=self.proc.root)
        self.assertEqual((done["applied"], done["jobs"], done["pending"]), (2, 2, None))
        self.assertGreater(done["epoch"], e["epoch"])
        self.assertEqual(json.loads((self.d / reg.HEADER).read_text())["epoch"], done["epoch"])
        self.lease(self.other_pid, nonce=TAG, jobs=8, cpus=list(range(4, 12)))
        with self.assertRaises(reg.Refused) as ctx:
            cs.update(self.d, me, 5, proc=self.proc.root)  # 8 + 5 > 12
        self.assertIn("vượt ngân sách", str(ctx.exception))
        self.assertEqual(cs.update(self.d, me, 4, proc=self.proc.root)["jobs"], 4)  # 8 + 4 ≤ 12
        with self.assertRaises(reg.Refused):
            cs.update(self.d, DEAD, 2, proc=self.proc.root)

    def test_release_keeps_lease_while_descendants_live(self):
        got = self.attempt()
        assert isinstance(got, cs.Job)
        own = self.d / f"{cs.JOB}{os.getpid()}.json"
        rec = self.d / f"{cs.JOB}{os.getpid()}-{got.tag}.json"
        held = self.proc.environ(4343, f"{reg.LEASE_ENV}={os.getpid()}:{got.tag}")
        cs.release(self.d, self.proc.root)
        self.assertFalse(own.exists())  # tên theo PID trống cho supervisor sau
        self.assertEqual(json.loads(rec.read_text())["state"], reg.RECOVERY)
        held.unlink()
        # Chủ (tiến trình này) còn sống: lease chờ lần đọc sổ sau khi chủ thoát mới rời sổ.
        self.assertEqual([e["state"] for e in cs.load(self.d, cs.JOB, self.proc.root)], [reg.RECOVERY])
        rec.unlink()
        self.lease(os.getpid(), jobs=2)  # lease giao thức 1 của chính mình: trả như cũ
        cs.release(self.d, self.proc.root)
        self.assertFalse(own.exists())

    def test_release_without_lock_keeps_lease_for_later_check(self):
        own = self.lease(os.getpid(), nonce=TAG, jobs=2)
        with mock.patch.object(cs, "locked", side_effect=OSError("khoá hỏng")):
            cs.release(self.d, self.proc.root)
        self.assertTrue(own.exists())
        self.assertIn("chưa trả được lease", self.err.getvalue())


class OwnerTest(unittest.TestCase):
    """`XT_CPU_SHARE_ID` chỉ được tin khi trỏ lease sống của tổ tiên (không phải hàng rào bảo mật)."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp / "tray"
        self.d.mkdir(mode=0o700)
        self.proc = FakeProc(self.tmp / "proc")
        self.parent = os.getppid()
        self.f = self.d / f"{cs.JOB}{self.parent}.json"
        self.f.write_text(json.dumps({"pid": self.parent, "nonce": TAG, "jobs": 3}), encoding="utf-8")
        self.env = {"XT_CPU_SHARE_ID": str(self.parent), reg.LEASE_ENV: reg.marker(self.parent, TAG)}
        self.enterContext(mock.patch.object(cs, "ancestors", return_value={self.parent}))

    def owned(self, **extra: str) -> dict[str, Any] | None:
        return cs.owned({**self.env, **extra}, self.d, self.proc.root)

    def test_verified_and_rejected(self):
        self.assertEqual((self.owned() or {}).get("jobs"), 3)
        self.assertIsNone(self.owned(XT_CPU_SHARE_ID="abc"))
        self.assertIsNone(self.owned(XT_CPU_SHARE_ID=str(os.getpid())))  # không phải tổ tiên
        self.assertIsNone(self.owned(**{reg.LEASE_ENV: reg.marker(self.parent, "f" * 16)}))  # nonce khác
        self.f.write_text(json.dumps({"pid": self.parent, "jobs": 3}), encoding="utf-8")
        self.assertIsNotNone(self.owned(**{reg.LEASE_ENV: ""}))  # lease giao thức 1: kiểm theo tổ tiên
        self.f.write_text(json.dumps({"pid": self.parent + 1, "jobs": 3}), encoding="utf-8")
        self.assertIsNone(self.owned())  # tệp trỏ PID khác
        self.f.write_text(json.dumps({"pid": self.parent, "boot": "a1d00000", "jobs": 3}), encoding="utf-8")
        self.proc.boot("b2e00000")
        self.assertIsNone(self.owned())  # lần khởi động khác
        self.f.unlink()
        self.assertIsNone(self.owned())
        with mock.patch.object(cs, "ancestors", return_value={DEAD}):
            self.f.write_text(json.dumps({"pid": DEAD, "jobs": 3}), encoding="utf-8")
            self.assertIsNone(self.owned(XT_CPU_SHARE_ID=str(DEAD)))  # chủ đã chết
            self.assertIsNone(cs.owned({"XT_CPU_SHARE_ID": str(DEAD)}, self.d, self.proc.root))

    def test_verified_owner_runs_nested_and_jobs_trusts_it(self):
        env = {**self.env, "XDG_CACHE_HOME": str(self.tmp)}
        tray = self.tmp / "xt-cpu"
        tray.mkdir(mode=0o700)
        self.f.rename(tray / self.f.name)
        with mock.patch.object(cs, "PROC", self.proc.root), mock.patch.object(cs, "plain", return_value=0) as plain:
            self.assertEqual(cs.run(["true"], env, False), 0)
            plain.assert_called_once_with(["true"], env, True)  # True: chuyển tín hiệu (không phải --same-group)
            with (  # không phụ thuộc số lõi máy hay hạn mức cgroup (container --cpus=1)
                mock.patch.object(os, "sched_getaffinity", return_value={0, 1, 2, 3}),
                mock.patch.object(cs, "quota", return_value=None),
            ):
                self.assertEqual(cs.jobs({**env, "XT_JOBS": "2"}, "fb"), "2")

    def test_nested_job_passes_owner_and_marker_to_children(self):
        job = cs.Job((), 2, nested=True, owner=self.parent, tag=TAG)
        child = cs.child_env({reg.LEASE_ENV: "stale"}, job)
        self.assertEqual((child["XT_CPU_SHARE_ID"], child[reg.LEASE_ENV]), (str(self.parent), f"{self.parent}:{TAG}"))
        self.assertNotIn(reg.LEASE_ENV, cs.child_env({reg.LEASE_ENV: "stale"}, cs.Job((), 2)))


class RegistryCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {"XDG_CACHE_HOME": str(self.tmp)}
        self.tray = self.tmp / "xt-cpu"

    def main(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cs.os, "environ", self.env), redirect_stdout(out), redirect_stderr(err):
            rc = cs.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_umask_002_keeps_tray_usable(self):
        """Umask 002 (user-private-group): sổ vẫn 0600 và đọc lại được qua nhiều lần gọi, `jobs` không rơi về 1."""
        old = os.umask(0o002)
        self.addCleanup(os.umask, old)
        for _ in range(3):
            rc, out, err = self.main("registry", "status")
            self.assertEqual(rc, 0, err)
        self.assertEqual((self.tray / reg.HEADER).stat().st_mode & 0o777, 0o600)
        with (  # không phụ thuộc số lõi máy hay hạn mức cgroup (container --cpus=1)
            mock.patch.object(os, "sched_getaffinity", return_value={0, 1, 2, 3}),
            mock.patch.object(cs, "quota", return_value=None),
        ):
            self.assertEqual(cs.jobs({**self.env, "XT_JOBS": "2"}, "fb"), "2")

    def test_status_fence_unfence_and_corrupt(self):
        rc, out, _ = self.main("registry")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["header"]["min_protocol"], 1)
        rc, out, _ = self.main("registry", "fence")
        self.assertEqual((rc, json.loads(out)["header"]["min_protocol"]), (0, reg.PROTOCOL))
        self.assertTrue((self.tray / reg.FENCE).exists())
        rc, out, _ = self.main("registry", "unfence")
        self.assertEqual((rc, json.loads(out)["header"]["min_protocol"]), (0, 1))
        self.assertFalse((self.tray / reg.FENCE).exists())
        (self.tray / f"{cs.JOB}{os.getppid()}.json").write_text(
            json.dumps({"pid": os.getppid(), "jobs": 2, "nonce": TAG, "session": "S"}), encoding="utf-8"
        )
        rc, out, _ = self.main("registry", "status")
        self.assertEqual([(x["pid"], x["session"]) for x in json.loads(out)["leases"]], [(os.getppid(), "S")])
        (self.tray / reg.HEADER).write_text("[", encoding="utf-8")
        rc, out, err = self.main("registry", "status")
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("sổ khay CPU không dùng được", err)
        self.assertEqual(cs.jobs(self.env, "fb"), "1")  # sổ hỏng: phần bảo thủ, không như khay trống
        rc, _, err = self.main("registry", "nope")
        self.assertEqual(rc, 2)
        self.assertIn("registry [status|fence|unfence]", err)


class LiveRecoveryTest(unittest.TestCase):
    """Tiến trình thật: hậu duệ `setsid` sống sau leader hoặc sau khi supervisor bị SIGKILL giữ lease tới khi hết."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = clean_env(XDG_CACHE_HOME=str(self.tmp))
        self.tray = self.tmp / "xt-cpu"
        self.go = self.tmp / "go"
        self.ready = self.tmp / "ready"
        self.hold = (
            f"import time\nfrom pathlib import Path\nwhile not Path({str(self.go)!r}).exists(): time.sleep(0.02)\n"
        )
        self.spawner = (
            "import subprocess, sys\nfrom pathlib import Path\n"
            f"p = subprocess.Popen([sys.executable, '-c', {self.hold!r}], start_new_session=True)\n"
            f"Path({str(self.ready)!r}).write_text(str(p.pid))\n"
        )
        self.addCleanup(self.go.touch)

    def leases(self) -> list[dict[str, Any]]:
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "registry", "status"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        data: list[dict[str, Any]] = json.loads(r.stdout)["leases"]
        return data

    def test_leader_exits_but_setsid_descendant_holds_the_lease(self):
        log = self.tmp / "stderr"
        with log.open("w", encoding="utf-8") as err:  # cháu còn sống giữ ống: ghi ra tệp, không chờ EOF của ống
            r = subprocess.run(
                [sys.executable, str(SCRIPT), "run", "--", sys.executable, "-c", self.spawner],
                env=self.env,
                stdout=subprocess.DEVNULL,
                stderr=err,
                timeout=120,
            )
        text = log.read_text(encoding="utf-8")
        self.assertEqual(r.returncode, 0, text)  # mã thoát của lệnh giữ nguyên
        self.assertIn("RECOVERY_REQUIRED", text)
        self.assertEqual([x["state"] for x in self.leases()], [reg.RECOVERY])
        self.go.touch()
        poll_until(lambda: not self.leases())
        self.assertEqual(self.leases(), [])

    def test_sigkill_supervisor_keeps_reservation_until_descendants_end(self):
        script = self.spawner + self.hold  # lệnh (leader) và cháu `setsid` cùng chờ tệp `go`
        supervisor = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--", sys.executable, "-c", script],
            env=self.env,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(supervisor.wait)
        poll_until(lambda: self.ready.exists() and self.ready.stat().st_size > 0)
        self.assertTrue(self.ready.exists())
        os.kill(supervisor.pid, signal.SIGKILL)
        supervisor.wait()
        got = self.leases()
        self.assertEqual([(x["pid"], x["state"]) for x in got], [(supervisor.pid, reg.RECOVERY)])
        self.go.touch()
        poll_until(lambda: not self.leases())
        self.assertEqual(self.leases(), [])


if __name__ == "__main__":
    unittest.main()
