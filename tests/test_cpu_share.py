"""T-5082 (D-629 khay, D-630 cổng tải, ADR-0112): `scripts/xt_cpu_share.py` và chỗ nối ở `dev-task.sh`/`xt.yaml`.

Bảng giá trị với số nhân giả (1, 2, 4, 14, 64), PSI/loadavg giả (thiếu, hỏng, vượt 100 %), 0 nhân hiệu dụng; đồng thời
thật (hai tiến trình đăng ký cùng lúc thấy nhau, việc vượt khay chờ rồi chạy, khoá của PID đã chết hết hạn, thư mục cache
không ghi được); `run` trả đúng mã thoát và tín hiệu của lệnh con. Khay của test luôn ở thư mục tạm (`XDG_CACHE_HOME`),
không đụng khay thật của máy."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt_cpu_share as cs
import xt_resource_policy as rp

SCRIPT = ROOT / "scripts" / "xt_cpu_share.py"
REGISTRY = ROOT / "scripts" / "xt_resource_registry.py"
HAS_AFFINITY = hasattr(os, "sched_getaffinity")
REC = (
    "import json, os, sys\nfrom pathlib import Path\n"
    "aff = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else None\n"
    "data = {'jobs': os.environ.get('XT_JOBS'), 'id': os.environ.get('XT_CPU_SHARE_ID'), 'aff': aff, 'nice': os.nice(0)}\n"
    "(Path(os.environ['OUT']) / (sys.argv[1] + '.json')).write_text(json.dumps(data))\n"
    "sys.exit(int(os.environ.get('REC_RC', '0')))\n"
)


FAKE_SHIM = (  # thay `xt_cpu_share.py` cạnh dev-task.sh trong thư mục tạm: số CPU giả (`FAKE_CPUS`), không quota
    "import os\nimport xt_cpu_share as cs\nn = int(os.environ['FAKE_CPUS'])\n"
    "cs.cpu_ids = lambda: list(range(n))\ncs.quota = lambda *_a: None\nsys.exit(cs.main())\n"
)
# lint: báo sẵn sàng (mọi điểm dừng trước lint đã chạy — phiên B chỉ tới sau dấu này, không thì điểm dừng của build/
# typecheck có thể ack cập nhật trước khi lint chờ: lỗi CI #985), rồi chờ lease có cập nhật chờ ack; test: chờ phiên kia
# đã chạy; rồi ghi XT_JOBS.
WAIT_PENDING = (
    "import json, os, sys, time\nfrom pathlib import Path\n"
    "tray, out, me = Path(os.environ['TRAY']), Path(os.environ['OUT']), os.environ['XT_CPU_SHARE_ID']\n"
    "def other():\n"
    "    return (out / 'b.json').exists() or any(f.name != f'job-{me}.json' for f in tray.glob('job-*.json'))\n"
    "if sys.argv[1] == 'lint':\n"
    "    (out / 'ready').write_text('1')\n"
    "for _ in range(2400):\n"
    "    if sys.argv[1] == 'lint' and json.loads((tray / f'job-{me}.json').read_text()).get('pending'):\n"
    "        break\n"
    "    if sys.argv[1] != 'lint' and other():\n"
    "        break\n"
    "    time.sleep(0.05)\n"
    "(out / (sys.argv[1] + '.json')).write_text(json.dumps({'jobs': os.environ.get('XT_JOBS'), 'other': other()}))\n"
)


def clean_env(**extra: str) -> dict[str, str]:
    """Môi trường của tiến trình con: bỏ dấu khay/XT_JOBS của cổng đang chạy test (test chạy bên trong một việc nặng) và
    `CI` (ở CI khay mặc định tắt — test khay phải chạy như máy dev; ca CI có test riêng)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("XT_CPU", "XT_JOBS", "XT_RESOURCE_")) and k != "CI"}
    env.update(extra)
    return env


class FormulaTest(unittest.TestCase):
    def test_shape_table_by_core_count(self):
        # n → (reserve, slots, usable, phần khi 1, 2, 3 việc)
        table = {
            1: (0, 1, 1, (1, 1, 1)),
            2: (1, 1, 1, (1, 1, 1)),
            4: (1, 1, 3, (2, 2, 2)),
            14: (2, 3, 12, (8, 6, 4)),
            64: (8, 16, 56, (38, 28, 18)),
        }
        for n, (reserve, slots, usable, shares) in table.items():
            with self.subTest(n=n):
                sh = cs.shape({}, ids=range(n))
                self.assertEqual((sh.n, sh.reserve, sh.slots, sh.usable), (n, reserve, slots, usable))
                self.assertEqual(tuple(cs.share(sh.usable, a) for a in (1, 2, 3)), shares)
        self.assertEqual(cs.share(56, 16), 3)
        self.assertEqual(cs.share(56, 100), 2)  # sàn min(2, usable)
        self.assertEqual(cs.share(1, 0), 1)

    def test_overrides_and_garbage(self):
        def dims(env: dict[str, str], n: int = 14) -> tuple[int, int, int]:
            sh = cs.shape(env, ids=range(n))
            return sh.reserve, sh.slots, sh.usable

        self.assertEqual(dims({"XT_CPU_RESERVE": "0", "XT_CPU_SLOTS": "5"}), (0, 5, 14))
        self.assertEqual(dims({"XT_CPU_RESERVE": " 3 ", "XT_CPU_SLOTS": "1"}), (3, 1, 11))
        for bad in ("-1", "abc", "1.5", "", "٣", "9999999"):
            with self.subTest(bad=bad):
                self.assertEqual(dims({"XT_CPU_RESERVE": bad, "XT_CPU_SLOTS": bad}), (2, 3, 12))
        self.assertEqual(dims({"XT_CPU_SLOTS": "0"}), (2, 3, 12))
        # 0 nhân hiệu dụng: dành hết nhân → vẫn còn 1 nhân dùng được
        self.assertEqual(dims({"XT_CPU_RESERVE": "14"}), (13, 3, 1))
        self.assertEqual(dims({"XT_CPU_RESERVE": "5"}, n=1), (0, 1, 1))
        self.assertEqual(cs.shape({}, ids=[]).n, 1)

    def test_quota_cuts_core_count(self):
        sh = cs.shape({}, ids=range(14), cores=4)
        self.assertEqual((sh.n, sh.reserve, sh.usable, len(sh.cpus)), (4, 1, 3, 14))
        self.assertEqual(cs.shape({}, ids=range(2), cores=8).n, 2)

    def test_fractional_quota_never_rounds_up_worker_budget(self):
        for cores, usable in ((Fraction(1, 2), 1), (Fraction(3, 2), 1), (Fraction(19, 2), 7)):
            with self.subTest(quota=cores):
                self.assertEqual(cs.shape({}, ids=range(14), cores=cores).usable, usable)

    def test_thresholds(self):
        self.assertEqual(cs.thresholds({}), (0.85, 0.85 - 0.15))
        self.assertEqual(cs.thresholds({"XT_CPU_HIGH": "90"}), (0.9, 0.9 - 0.15))
        self.assertEqual(cs.thresholds({"XT_CPU_HIGH": "10"}), (0.1, 0.0))
        self.assertEqual(cs.thresholds({"XT_CPU_HIGH": "80", "XT_CPU_LOW": "95.5"}), (0.8, 0.8))  # thấp ≤ cao
        self.assertEqual(cs.thresholds({"XT_CPU_HIGH": "x", "XT_CPU_LOW": "50"}), (0.85, 0.5))
        self.assertEqual(cs.thresholds({"XT_CPU_LOW": "-5"}), (0.85, 0.85 - 0.15))

    def test_off_by_switch_and_by_default_on_ci(self):
        rows = [
            ({}, False),
            ({"XT_CPU_SHARE": "OFF "}, True),
            ({"CI": "true"}, True),  # GitHub Actions: runner dành riêng → mặc định tắt
            ({"CI": "1"}, True),
            ({"CI": "true", "XT_CPU_SHARE": " On"}, False),  # bật lại ở CI
            ({"CI": "true", "XT_CPU_SHARE": "x"}, True),
            ({"CI": ""}, False),
            ({"CI": "False"}, False),
            ({"CI": "0"}, False),
        ]
        for env, want in rows:
            with self.subTest(env=env):
                self.assertEqual(cs.off(env), want)

    def test_gate_measured_only_when_it_decides(self):
        self.assertTrue(cs.gated(1, 3, False, False))
        for args in ((0, 3, False, False), (3, 3, False, False), (1, 3, True, False), (1, 3, False, True)):
            with self.subTest(args=args):
                self.assertFalse(cs.gated(*args))

    def test_pick_avoids_reserved_and_busy_cores(self):
        self.assertEqual(cs.pick(range(14), 2, [], 8), tuple(range(2, 10)))
        self.assertEqual(cs.pick(range(14), 2, [list(range(2, 10))], 6), (10, 11, 12, 13))
        self.assertEqual(cs.pick(range(14), 2, [[2, 3, 99]], 2), (4, 5))
        self.assertEqual(cs.pick([5], 0, [], 1), (5,))


class PressureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.psi = self.tmp / "cpu"

    def test_psi_parse(self):
        cases = {
            "some avg10=42.50 avg60=1.00 avg300=0.00 total=1\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=0\n": 0.425,
            "some avg10=100.00 avg60=0 avg300=0 total=0": 1.0,
            "some avg10=0.00 avg60=0 avg300=0 total=0\n": 0.0,
            "some avg10=100.01 avg60=0\n": None,  # vượt 100 % là hỏng
            "some avg10=abc avg60=0\n": None,
            "full avg10=50.00\n": None,
            "": None,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.psi.write_text(text, encoding="ascii")
                self.assertEqual(cs.psi(self.psi), want)
        self.psi.write_bytes("some avg10=1 ü".encode())
        self.assertIsNone(cs.psi(self.psi))
        self.assertIsNone(cs.psi(self.tmp / "missing"))

    def test_loadavg(self):
        with mock.patch.object(cs.os, "getloadavg", return_value=(7.0, 1.0, 1.0)):
            self.assertEqual(cs.loadavg(14), 0.5)
        with mock.patch.object(cs.os, "getloadavg", side_effect=OSError("no")):
            self.assertIsNone(cs.loadavg(14))
        with mock.patch.object(cs, "os", SimpleNamespace()):
            self.assertIsNone(cs.loadavg(4))

    def stat_pair(self, first: str, second: str) -> tuple[Path, "list[float]"]:
        """/proc/stat giả: đọc lần 1 thấy `first`, `sleep` giả ghi `second` cho lần đọc 2."""
        path, slept = self.tmp / "stat", []
        path.write_text(first, encoding="ascii")

        def sleep(s: float) -> None:
            slept.append(s)
            path.write_text(second, encoding="ascii")

        self.sleep = sleep
        return path, slept

    def test_cpu_busy_from_proc_stat(self):
        line = "cpu  {} 0 {} {} {} 0 0 0 0 0\ncpu0 1 2 3 4\n"
        cases = [  # (user, system, idle, iowait) lần 1 → lần 2: bận = Δ(user+system) / Δtổng; iowait tính là rảnh
            ((100, 0, 100, 0), (160, 20, 120, 0), 0.8),
            ((100, 0, 100, 0), (100, 0, 150, 50), 0.0),
            ((100, 0, 100, 0), (200, 0, 100, 0), 1.0),
            ((100, 0, 100, 0), (100, 0, 100, 0), None),  # không có nhịp nào trôi qua
        ]
        for a, b, want in cases:
            with self.subTest(a=a, b=b):
                path, slept = self.stat_pair(line.format(*a), line.format(*b))
                got = cs.cpu_busy(path, self.sleep)
                self.assertEqual(None if got is None else round(got, 6), want)
                self.assertEqual(slept, [cs.SAMPLE])
        for bad in ("", "intr 1 2 3 4 5 6\n", "cpu 1 2 x 4 5\n", "cpu 1 2 3\n", "cpu 1 2 3 -4 5\n"):
            with self.subTest(bad=bad):
                path, slept = self.stat_pair(bad, bad)
                self.assertIsNone(cs.cpu_busy(path, self.sleep))
                self.assertEqual(slept, [])  # hỏng ngay lần đọc đầu: không chờ
        path, _ = self.stat_pair(line.format(1, 1, 1, 1), "broken")
        self.assertIsNone(cs.cpu_busy(path, self.sleep))  # lần đọc 2 hỏng
        self.assertIsNone(cs.cpu_busy(self.tmp / "missing", self.sleep))
        (self.tmp / "bin").write_bytes(b"cpu \xff\n")
        self.assertIsNone(cs.cpu_busy(self.tmp / "bin", self.sleep))

    def test_pressure_is_max_of_available_signals(self):
        """MAX(CPU bận, loadavg/n, PSI/100); mỗi tín hiệu thiếu/hỏng thì bỏ; thiếu cả ba → None (bỏ qua cổng)."""
        line = "cpu  {} 0 0 {} 0 0 0 0 0 0\n"
        stat_ok = (line.format(0, 0), line.format(90, 10))  # bận 0,9
        psi_ok = "some avg10=40.00 avg60=0\n"
        for busy in (True, False):
            for load in (0.6, None, 1.3):
                for p in (psi_ok, None, "some avg10=x\n"):
                    with self.subTest(busy=busy, load=load, psi=p):
                        path, _ = self.stat_pair(*stat_ok) if busy else self.stat_pair("broken", "broken")
                        if p is None:
                            self.psi.unlink(missing_ok=True)
                        else:
                            self.psi.write_text(p, encoding="ascii")
                        found = [
                            v for v in (0.9 if busy else None, load, 0.4 if p == psi_ok else None) if v is not None
                        ]
                        with mock.patch.object(cs, "loadavg", return_value=load):
                            got = cs.pressure(14, self.psi, path, self.sleep)
                        self.assertEqual(got, max(found) if found else None)

    def test_gate_hysteresis_and_decide(self):
        high, low = 0.85, 0.70
        self.assertFalse(cs.gate_closed(0.85, False, high, low))
        self.assertTrue(cs.gate_closed(0.86, False, high, low))
        self.assertTrue(cs.gate_closed(0.75, True, high, low))  # giữa hai ngưỡng: giữ đóng
        self.assertFalse(cs.gate_closed(0.69, True, high, low))
        self.assertTrue(cs.gate_closed(None, True, high, low))
        self.assertFalse(cs.gate_closed(None, False, high, low))

        def see(active=1, head=False, head_waiting=False, pressure: float | None = 0.1, closed=False) -> cs.Seen:
            return cs.Seen(active, 3, head, head_waiting, pressure, closed)

        rows = [
            (see(), (True, False)),
            (see(pressure=0.9), (False, True)),
            (see(pressure=0.9, active=0), (True, True)),  # khay trống: luôn nhận
            (see(pressure=0.9, head=True), (True, True)),  # PR đầu hàng: luôn nhận
            (see(pressure=None, closed=True), (True, True)),  # không đo được: bỏ qua cổng
            (see(pressure=0.75, closed=True), (False, True)),
            (see(pressure=0.5, closed=True), (True, False)),
            (see(active=3), (False, False)),  # khay đầy
            (see(active=3, head=True, pressure=0.99), (True, True)),  # PR đầu hàng bỏ qua cả khay đầy (slots + 1 việc)
            (cs.Seen(4, 3, True, False, 0.99, False), (False, True)),
            (see(head_waiting=True), (False, False)),  # nhường việc đầu hàng đang chờ
            (see(head_waiting=True, head=True), (True, False)),
        ]
        for seen, want in rows:
            with self.subTest(seen=seen):
                ok, closed, why = cs.decide(seen, high, low)
                self.assertEqual((ok, closed), want)
                self.assertEqual(why == "", ok)
        self.assertIn("áp lực CPU 90%", cs.decide(see(pressure=0.9), high, low)[2])
        self.assertIn("khay đầy (3/3", cs.decide(see(active=3), high, low)[2])


class ProcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def stat(self, pid: int, state: str, ppid: int, start: int, comm: str = "py thon) (x") -> None:
        d = self.tmp / str(pid)
        d.mkdir(exist_ok=True)
        rest = " ".join(["0"] * 17)
        (d / "stat").write_text(f"{pid} ({comm}) {state} {ppid} {rest} {start} 0 0\n", encoding="utf-8")

    def test_cpu_ids_and_quota(self):
        with mock.patch.object(cs.os, "sched_getaffinity", return_value={3, 1}, create=True):
            self.assertEqual(cs.cpu_ids(), [1, 3])
        with mock.patch.object(cs.os, "sched_getaffinity", return_value=set(), create=True):
            with mock.patch.object(cs.os, "cpu_count", return_value=None):
                self.assertEqual(cs.cpu_ids(), [0])
        with mock.patch.object(cs, "os", SimpleNamespace(cpu_count=lambda: 3)):
            self.assertEqual(cs.cpu_ids(), [0, 1, 2])
        proc, cg = self.tmp / "proc", self.tmp / "cg"
        (proc / "self").mkdir(parents=True)
        (cg / "a" / "b").mkdir(parents=True)
        self.assertIsNone(cs.quota(proc, cg))  # không có /proc/self/cgroup
        (proc / "self" / "cgroup").write_text("1:cpu:/x\n", encoding="utf-8")
        self.assertIsNone(cs.quota(proc, cg))  # không phải cgroup v2
        (proc / "self" / "cgroup").write_text("0::/a/b\n", encoding="utf-8")
        self.assertIsNone(cs.quota(proc, cg))  # không có cpu.max
        for raw, want in (
            ("200000 100000", 2),
            ("150000 100000", Fraction(3, 2)),
            ("50000 100000", Fraction(1, 2)),
            ("max 100000", None),
            ("0 100000", None),
            ("100 0", None),
            ("", None),
        ):
            with self.subTest(raw=raw):
                (cg / "a" / "b" / "cpu.max").write_text(raw + "\n", encoding="utf-8")
                self.assertEqual(cs.quota(proc, cg), want)

    def test_quota_and_available_ram_include_ancestor_limits(self):
        proc, cg = self.tmp / "proc", self.tmp / "cg"
        (proc / "self").mkdir(parents=True)
        leaf = cg / "a" / "b"
        leaf.mkdir(parents=True)
        membership = proc / "self" / "cgroup"
        membership.write_text("0::/a/b\n")
        (leaf.parent / "cpu.max").write_text("150000 100000\n")
        (leaf / "cpu.max").write_text("max 100000\n")
        self.assertEqual(cs.quota(proc, cg), Fraction(3, 2))
        (proc / "meminfo").write_text("MemAvailable:       3000 kB\n")
        (leaf.parent / "memory.max").write_text("4096000\n")
        (leaf.parent / "memory.current").write_text("2048000\n")
        (leaf / "memory.max").write_text("max\n")
        self.assertEqual(cs.memory_kib(proc, cg), 2000)
        (proc / "meminfo").write_text("MemTotal:           7000 kB\n")
        (leaf.parent / "memory.current").write_text("4096001\n")
        self.assertEqual(cs.memory_kib(proc, cg), 0)
        (leaf.parent / "memory.current").write_text("-1\n")
        self.assertIsNone(cs.memory_kib(proc, cg))
        membership.write_text("0::/a/../b\n")
        self.assertEqual(cs.cgroup_paths(proc, cg), ())
        self.assertIsNone(cs.memory_kib(self.tmp, cg))

    def test_stat_alive_ancestors(self):
        self.stat(100, "S", 50, 777)
        self.stat(50, "S", 20, 1)
        self.stat(20, "S", 1, 1)
        self.assertEqual(cs.started(100, self.tmp), "777")
        self.assertIsNone(cs.started(4242, self.tmp))
        self.assertEqual(cs.ancestors(100, self.tmp), {50, 20})
        self.stat(60, "S", 61, 1)
        self.stat(61, "S", 60, 1)  # vòng lặp (hỏng) — trần độ sâu chặn
        self.assertEqual(cs.ancestors(60, self.tmp), {60, 61})
        (self.tmp / "70").mkdir()
        (self.tmp / "70" / "stat").write_text("70 (x) S abc\n", encoding="utf-8")
        self.assertEqual(cs.ancestors(70, self.tmp), set())
        with mock.patch.object(cs.os, "kill") as kill:
            self.assertTrue(cs.alive(100, "777", self.tmp))
            self.assertFalse(cs.alive(100, "778", self.tmp))  # PID bị tái dùng
            self.assertTrue(cs.alive(100, None, self.tmp))
            self.assertTrue(cs.alive(4242, "1", self.tmp))  # không có /proc: tin os.kill
            self.stat(101, "Z", 1, 5)
            self.assertFalse(cs.alive(101, "5", self.tmp))  # zombie
            kill.side_effect = ProcessLookupError
            self.assertFalse(cs.alive(100, "777", self.tmp))
            kill.side_effect = PermissionError
            self.assertTrue(cs.alive(100, "777", self.tmp))
        self.assertEqual(cs.ancestors(os.getpid()) & {os.getppid()}, {os.getppid()} if os.getppid() > 1 else set())

    def test_read_entry(self):
        f = self.tmp / "job-1.json"
        for text, want in (
            ("{", None),
            ("[]", None),
            ('{"pid": "1"}', None),
            ('{"pid": 0}', None),
            ('{"pid": true}', None),
            ('{"pid": 5, "cpus": "x"}', {"pid": 5, "cpus": []}),
            ('{"pid": 5, "cpus": [1, "a", 2.0, 3]}', {"pid": 5, "cpus": [1, 3]}),
        ):
            with self.subTest(text=text):
                f.write_text(text, encoding="utf-8")
                self.assertEqual(cs.read_entry(f), want)
        self.assertIsNone(cs.read_entry(self.tmp / "missing.json"))


class TrayTest(unittest.TestCase):
    """Khay trong thư mục tạm; /proc giả để đăng ký của "tiến trình khác" (PID của chính test) không bị coi là tổ tiên."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp / "tray"
        self.proc = self.tmp / "proc"
        self.proc.mkdir()
        self.psi = self.tmp / "psi"
        self.sh = cs.shape({}, ids=range(14))
        self.limits = (0.85, 0.70)
        self.err = io.StringIO()
        self.enterContext(redirect_stderr(self.err))

    def other(self, pid: int, prefix: str = cs.JOB, **data: object) -> Path:
        self.d.mkdir(exist_ok=True)
        f = self.d / f"{prefix}{pid}.json"
        f.write_text(json.dumps({"pid": pid, **data}), encoding="utf-8")
        return f

    def measure(self, n: int) -> float | None:
        self.measured.append(n)
        return cs.psi(self.psi)

    def attempt(self, head: bool = False) -> cs.Job | str:
        self.measured: list[int] = getattr(self, "measured", [])
        return cs.attempt(self.d, self.sh, head, self.limits, self.proc, self.measure)

    def test_tray_dir(self):
        self.assertEqual(cs.tray_dir({"XDG_CACHE_HOME": "/c"}), Path("/c/xt-cpu"))
        with mock.patch.dict(os.environ, {"HOME": "/h"}):
            self.assertEqual(cs.tray_dir({"XDG_CACHE_HOME": "rel"}), Path("/h/.cache/xt-cpu"))
            self.assertEqual(cs.tray_dir({}), Path("/h/.cache/xt-cpu"))

    def test_first_job_alone_then_share_shrinks(self):
        self.psi.write_text("some avg10=99.00 avg60=0\n", encoding="ascii")
        got = self.attempt()
        self.assertEqual(got, cs.Job(tuple(range(2, 10)), 8))  # khay trống: nhận dù áp lực cao
        me = json.loads((self.d / f"{cs.JOB}{os.getpid()}.json").read_text(encoding="utf-8"))
        self.assertEqual((me["cpus"], me["jobs"], me["head"]), (list(range(2, 10)), 8, False))
        self.assertEqual(self.measured, [])  # khay trống: không đo (đo CPU bận tốn 0,5 s)
        self.assertFalse((self.d / cs.CLOSED).exists())
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8)  # việc khác đang chạy
        self.assertEqual(self.attempt(), "áp lực CPU 99% (nhận lại khi dưới 70%)")
        self.assertEqual(self.measured, [14])
        self.assertTrue((self.d / cs.CLOSED).exists())
        self.assertTrue((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())
        # PR đầu hàng bỏ qua cổng tải nhưng chỉ nhận phần còn trống.
        self.assertEqual(self.attempt(head=True), cs.Job((10, 11, 12, 13), 4))
        self.assertEqual(self.measured, [14])
        self.assertTrue((self.d / cs.CLOSED).exists())  # không đo → giữ trạng thái cổng
        self.assertFalse((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())

    def test_share_with_another_job_and_pressure_reopens(self):
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8)
        self.psi.write_text("some avg10=10.00 avg60=0\n", encoding="ascii")
        got = self.attempt()
        assert isinstance(got, cs.Job)
        self.assertEqual(got.jobs, 4)
        self.assertEqual(got.cpus, (10, 11, 12, 13))
        self.assertFalse((self.d / cs.CLOSED).exists())
        self.assertFalse((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())

    def test_full_tray_and_head_waiter(self):
        for pid in (os.getppid(), 1):
            self.other(pid, jobs=2, cpus=[])
        self.sh = cs.shape({"XT_CPU_SLOTS": "2"}, ids=range(14))
        self.assertEqual(self.attempt(), "khay đầy (2/2 việc)")
        got = self.attempt(head=True)  # PR đầu hàng vượt khay đầy: việc thứ slots + 1, vẫn đăng ký và chia phần
        self.assertEqual(got, cs.Job(got.cpus, cs.share(self.sh.usable, 3)) if isinstance(got, cs.Job) else None)
        head_job = json.loads((self.d / f"{cs.JOB}{os.getpid()}.json").read_text(encoding="utf-8"))
        self.assertEqual((head_job["head"], head_job["jobs"]), (True, 4))
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        self.sh = cs.shape({"XT_CPU_SLOTS": "5"}, ids=range(14))
        self.other(1, prefix=cs.WAIT, head=True)
        self.assertEqual(self.attempt(), "nhường việc của PR đầu hàng đang chờ")
        self.assertIsInstance(self.attempt(head=True), cs.Job)

    def test_dead_lease_expires_and_broken_lease_blocks_admission(self):
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
        stale = self.other(int(dead.stdout), cpus=[2, 3])
        broken = self.other(7)
        broken.write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "lease CPU hỏng"):
            self.attempt()
        self.assertTrue(broken.exists())
        broken.unlink()
        self.assertEqual(self.attempt(), cs.Job(tuple(range(2, 10)), 8))
        self.assertFalse(stale.exists())

    def test_oversized_pid_lease_is_dead_not_a_traceback(self):
        huge = self.other(99999999999999, jobs=1)
        self.assertFalse(cs.alive(99999999999999, None, self.proc))
        self.assertEqual(self.attempt(), cs.Job(tuple(range(2, 10)), 8))
        self.assertFalse(huge.exists())

    def test_nested_job_is_not_registered(self):
        self.other(os.getppid(), jobs=6)  # tiến trình còn sống, đóng vai việc cha đã đăng ký
        with mock.patch.object(cs, "ancestors", return_value={os.getppid(), 9}):
            self.assertEqual(self.attempt(), cs.Job((), 6, nested=True))
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())

    def test_nested_ignores_recovery_lease_of_reused_pid(self):
        # AUD-HAR-638: PID cha bị tái dùng; lease RECOVERY của chủ cũ không được trao envelope cho con của chủ mới.
        old, new = "a" * 16, "b" * 16
        ppid = os.getppid()
        with cs.locked(self.d):
            cs.opened(self.d, self.proc)  # tạo header sổ trước khi đặt lease
        self.other(ppid, jobs=5, nonce=new, state=cs.reg.RUNNING)
        (self.d / f"{cs.JOB}{ppid}-{old}.json").write_text(
            json.dumps({"pid": ppid, "jobs": 3, "nonce": old, "state": cs.reg.RECOVERY}), encoding="utf-8"
        )
        with mock.patch.object(cs, "ancestors", return_value={ppid}):
            self.assertEqual(self.attempt(), cs.Job((), 5, nested=True, owner=ppid, tag=new))

    def test_raw_requests_and_priority_cannot_exceed_leases(self):
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8, usable=12)
        self.other(1, cpus=list(range(10, 14)), jobs=4, usable=12)
        self.assertEqual(self.attempt(head=True), "hết ngân sách CPU")
        (self.d / f"{cs.JOB}1.json").unlink()
        got = cs.attempt(self.d, self.sh, True, self.limits, self.proc, self.measure, 999)
        self.assertEqual(got, cs.Job((10, 11, 12, 13), 4))

    def test_worker_caps_allow_three_jobs_without_reserving_idle_slots(self):
        sh = cs.shape({}, ids=range(14))
        self.assertEqual(cs.worker_budget(sh, [], None), tuple(range(2, 10)))
        leases = []
        for start in (2, 6, 10):
            cpus = cs.worker_budget(sh, leases, 4)
            self.assertEqual(cpus, tuple(range(start, start + 4)))
            leases.append({"jobs": len(cpus), "cpus": cpus})
        self.assertEqual(cs.worker_budget(sh, leases, 4), ())

    def test_ram_budget_is_checked_inside_admission(self):
        args = (self.d, self.sh, True, self.limits, self.proc, self.measure)
        self.other(os.getppid(), cpus=[2, 3], jobs=2, memory_mib=600)
        with mock.patch.object(cs, "memory_kib", return_value=1000 * 1024):
            self.assertEqual(cs.attempt(*args, memory=(200, 100)), cs.Job((4,), 1))
            own = self.d / f"{cs.JOB}{os.getpid()}.json"
            own.unlink()
            self.other(1, cpus=[4], jobs=1, memory_mib=200)
            self.assertEqual(cs.attempt(*args, memory=(200, 100)), "thiếu RAM khả dụng")
        with mock.patch.object(cs, "memory_kib", return_value=None):
            with self.assertRaisesRegex(ValueError, "không đo được RAM"):
                cs.attempt(*args, memory=(200, 100))
        self.assertEqual(cs.memory_workers(1200 * 1024, 100, 200, [{"jobs": 2}]), 3)

    def test_wait_timeout_clears_queue_entry(self):
        self.other(os.getppid(), jobs=12)
        with mock.patch.object(cs.time, "monotonic", side_effect=[1, 1, 1, 2]):
            with self.assertRaisesRegex(ValueError, "hết thời gian chờ"):
                cs.admit({"XT_RESOURCE_WAIT_TIMEOUT": "1"}, self.sh, True, self.d, self.proc, sleep=lambda _: None)
        self.assertFalse((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())

    def test_admission_expires_while_tray_is_locked(self):
        now = [1.0]

        def expire(_):
            now[0] = 2.0

        with (
            cs.locked(self.d),
            mock.patch.object(cs.time, "monotonic", side_effect=lambda: now[0]),
            mock.patch.object(cs.time, "sleep", side_effect=expire) as pause,
            self.assertRaisesRegex(ValueError, "hết thời gian chờ"),
        ):
            cs.admit({"XT_RESOURCE_WAIT_TIMEOUT": "1"}, self.sh, False, self.d)
        pause.assert_called_once_with(cs.LOCK_POLL)
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())

    def test_expired_cpu_measurement_prevents_lease(self):
        self.other(os.getppid(), cpus=[2], jobs=1)
        now = [1.0]

        def measure(_):
            now[0] = 2.0
            return 0.0

        with mock.patch.object(cs.time, "monotonic", side_effect=lambda: now[0]):
            with self.assertRaisesRegex(ValueError, "hết thời gian chờ"):
                cs.admit({"XT_RESOURCE_WAIT_TIMEOUT": "1"}, self.sh, False, self.d, self.proc, measure)
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())
        self.assertFalse((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())

    def test_admission_can_grant_lease_before_deadline(self):
        # hạn rộng: cấp được ngay, nên hạn không bao giờ là thứ thử ở đây (hạn 1 giây thật hết trên runner chậm — AUD-HAR-645)
        result = cs.admit({"XT_RESOURCE_WAIT_TIMEOUT": "600"}, self.sh, False, self.d, self.proc)
        self.assertGreater(result.jobs, 0)
        self.assertTrue((self.d / f"{cs.JOB}{os.getpid()}.json").exists())

    def test_mark_phase_writes_only_when_tool_asks_and_never_raises(self):
        mark = self.tmp / "phase"
        cs.mark_phase({"XT_PHASE_FILE": str(mark)}, "start")
        self.assertEqual(mark.read_text(encoding="utf-8"), "start")
        cs.mark_phase({}, "start")  # công cụ đo không đòi: không ghi gì
        cs.mark_phase({"XT_PHASE_FILE": str(self.tmp)}, "start")  # đích là thư mục: lỗi ghi bị bỏ qua

    def test_admit_marks_tray_wait_while_queued(self):
        mark = self.tmp / "phase"
        final = cs.Job((2,), 1)
        with mock.patch.object(cs, "attempt", side_effect=["khay đầy (1/1 việc)", final]):
            self.assertEqual(
                cs.admit({"XT_PHASE_FILE": str(mark)}, self.sh, False, self.d, sleep=lambda _: None), final
            )
        self.assertEqual(mark.read_text(encoding="utf-8"), "tray_wait")

    def test_invalid_lease_fields_and_symlinked_registry_fail_closed(self):
        for data in ({"jobs": 0}, {"jobs": 1, "usable": False}, {"jobs": 1, "memory_mib": -1}):
            with self.subTest(data=data):
                self.other(os.getppid(), **data)
                with self.assertRaises(ValueError):
                    self.attempt()
        link = self.tmp / "link"
        link.symlink_to(self.d, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "quyền thư mục"), cs.locked(link):
            self.fail("không được khoá registry qua symlink")

    def test_admit_backs_off_without_deadline(self):
        answers = iter(["khay đầy (1/1 việc)", "khay đầy (1/1 việc)", "áp lực CPU 90%", "x", "x", "x", "x", "x"])
        steps: list[float] = []
        slept: list[float] = []  # tổng giờ ngủ (đồng hồ giả) tại mỗi lần xin
        final = cs.Job((2,), 1)
        seq = iter([*answers, final])

        def ask(*_a: object) -> cs.Job | str:
            slept.append(sum(steps))
            return next(seq)

        with mock.patch.object(cs, "attempt", side_effect=ask):
            self.assertEqual(cs.admit({}, self.sh, False, self.d, sleep=steps.append), final)
        gaps = [b - a for a, b in zip(slept, slept[1:])]
        self.assertEqual(gaps, [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0])
        self.assertEqual(set(steps), {cs.WAKE_POLL})  # ngủ từng bước để dậy được khi có lease trả
        self.assertEqual(self.err.getvalue().count("chờ khay"), 3)  # chỉ log khi lý do đổi


class SampleOutsideLockTest(unittest.TestCase):
    """T-5238: mẫu CPU lấy ngoài `flock`, kiểm độ mới/trạng thái trong giao dịch, waiter dậy khi lease trả."""

    setUp = TrayTest.setUp
    other = TrayTest.other

    def lock_free(self) -> bool:
        """Khoá khay đang rảnh? (`flock` theo mô tả tệp mở: fd mới trong cùng tiến trình vẫn xung đột với khoá đang giữ.)"""
        fcntl = __import__("fcntl")
        fd = os.open(self.d / cs.LOCK, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        finally:
            os.close(fd)
        return True

    def test_sample_is_taken_outside_the_lock(self):
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8)
        free: list[bool] = []

        def measure(_n: int) -> float:
            free.append(self.lock_free())
            return 0.1

        got = cs.attempt(self.d, self.sh, False, self.limits, self.proc, measure)
        self.assertEqual(got, cs.Job((10, 11, 12, 13), 4))
        self.assertEqual(free, [True])  # đo đúng một lần, lúc khay không bị khoá

    def test_two_requesters_never_double_grant(self):
        """A đo ngoài khoá; trong lúc đó B (PID khác) nhận lease. A thấy trạng thái đổi → lấy mẫu lại, tính trên lease mới."""
        self.other(os.getppid(), cpus=[2, 3, 4, 5], jobs=4)
        other = 1  # PID 1 luôn sống; /proc giả nên không là tổ tiên
        calls: list[int] = []

        def b_measure(_n: int) -> float:
            return 0.0

        def a_measure(_n: int) -> float:
            calls.append(len(calls))
            if len(calls) == 1:
                with mock.patch.object(cs.os, "getpid", return_value=other):
                    b = cs.attempt(self.d, self.sh, False, self.limits, self.proc, b_measure)
                self.assertEqual(b, cs.Job((6, 7, 8, 9, 10, 11), 6))
            return 0.0

        a = cs.attempt(self.d, self.sh, False, self.limits, self.proc, a_measure)
        self.assertEqual(len(calls), 2)  # mẫu đầu lệch trạng thái → lấy lại, không cấp theo số cũ
        self.assertEqual(a, cs.Job((12, 13), 2))
        leases = cs.load(self.d, cs.JOB, self.proc)
        cpus = [c for e in leases for c in e["cpus"]]
        self.assertEqual(len(cpus), len(set(cpus)))
        self.assertLessEqual(sum(e["jobs"] for e in leases), self.sh.usable)

    def test_stale_samples_fall_back_to_measuring_inside_the_lock(self):
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8)
        clock = iter(range(0, 1000, int(cs.FRESH) + 1))  # đồng hồ giả: mỗi lần đọc trôi quá FRESH, mẫu luôn cũ
        free: list[bool] = []

        def measure(_n: int) -> float:
            free.append(self.lock_free())
            return 0.1

        with mock.patch.object(cs.time, "monotonic", side_effect=lambda: float(next(clock))):
            got = cs.attempt(self.d, self.sh, False, self.limits, self.proc, measure)
        self.assertEqual(got, cs.Job((10, 11, 12, 13), 4))
        self.assertEqual(free, [True] * cs.SAMPLE_TRIES + [False])  # đường lùi: lần cuối đo trong khoá như cũ

    def test_measure_error_falls_back_to_old_behaviour(self):
        self.other(os.getppid(), cpus=list(range(2, 10)), jobs=8)
        answers = iter([RuntimeError("hỏng"), 0.99])
        free: list[bool] = []

        def measure(_n: int) -> float:
            free.append(self.lock_free())
            got = next(answers)
            if isinstance(got, Exception):
                raise got
            return got

        self.assertEqual(
            cs.attempt(self.d, self.sh, False, self.limits, self.proc, measure),
            "áp lực CPU 99% (nhận lại khi dưới 70%)",
        )
        self.assertEqual(free, [True, False])
        self.assertIn("đo CPU ngoài khoá lỗi (RuntimeError: hỏng)", self.err.getvalue())
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())

        def broken(_n: int) -> float:
            raise RuntimeError("luôn hỏng")

        with self.assertRaisesRegex(RuntimeError, "luôn hỏng"):  # như trước T-5238: lỗi đo trong khoá lan ra
            cs.attempt(self.d, self.sh, False, self.limits, self.proc, broken)
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())

    def test_waiter_wakes_when_a_lease_is_released(self):
        self.d.mkdir()
        steps: list[float] = []
        seq = iter(["khay đầy (1/1 việc)", "khay đầy (1/1 việc)", cs.Job((2,), 1)])

        def pause(s: float) -> None:
            steps.append(s)
            if len(steps) == 5:  # đang ngủ ở khoảng lùi thứ hai (2 s): việc khác trả lease
                with mock.patch.object(cs.os, "getpid", return_value=1):
                    cs.release(self.d)

        with mock.patch.object(cs, "attempt", side_effect=lambda *_a: next(seq)):
            self.assertEqual(cs.admit({}, self.sh, False, self.d, sleep=pause), cs.Job((2,), 1))
        self.assertEqual(sum(steps), 1.0 + cs.WAKE_POLL)  # dậy sau một bước, không ngủ hết 2 s

    def test_release_during_attempt_is_not_lost(self):
        self.d.mkdir()
        steps: list[float] = []
        seq = iter(["khay đầy (1/1 việc)", cs.Job((2,), 1)])

        def ask(*_a: object) -> cs.Job | str:
            with mock.patch.object(cs.os, "getpid", return_value=1):
                cs.release(self.d)  # trả lease sau khi waiter đã đọc khay, trước khi nó ngủ
            return next(seq)

        with mock.patch.object(cs, "attempt", side_effect=ask):
            cs.admit({}, self.sh, False, self.d, sleep=steps.append)
        self.assertEqual(steps, [])

    def test_release_marks_and_tolerates_errors(self):
        self.other(os.getpid(), jobs=1)
        before = cs.released(self.d)
        cs.release(self.d)
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())
        self.assertNotEqual(cs.released(self.d), before)
        self.assertEqual(list(self.d.glob(".*.tmp")), [])
        cs.release(self.tmp / "missing")  # thư mục không tồn tại: thoát sớm
        self.assertEqual(cs.released(self.tmp / "missing"), "")
        (self.d / cs.RELEASED).unlink()
        (self.d / cs.RELEASED).mkdir()  # thư mục có thật nhưng không ghi đè được dấu trả: bỏ qua, không lỗi
        cs.release(self.d)
        self.assertTrue((self.d / cs.RELEASED).is_dir())

    def test_cancelled_waiter_is_cleaned_and_does_not_block_next(self):
        self.other(os.getppid(), cpus=list(range(2, 14)), jobs=12)
        wait = self.d / f"{cs.WAIT}{os.getpid()}.json"

        def interrupt(_s: float) -> None:
            self.assertTrue(wait.exists())  # đang chờ với cờ PR đầu hàng
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            cs.admit({}, self.sh, True, self.d, self.proc, sleep=interrupt)
        self.assertFalse(wait.exists())
        (self.d / f"{cs.JOB}{os.getppid()}.json").unlink()
        with mock.patch.object(cs.os, "getpid", return_value=1):
            got = cs.attempt(self.d, self.sh, False, self.limits, self.proc, lambda _n: 0.0)
        self.assertIsInstance(got, cs.Job)  # không phải "nhường việc của PR đầu hàng đang chờ"


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.err = io.StringIO()
        self.enterContext(redirect_stderr(self.err))
        self.env = {"XDG_CACHE_HOME": str(self.tmp)}
        self.nice = self.enterContext(mock.patch.object(cs.os, "nice", return_value=0))
        self.aff = self.enterContext(mock.patch.object(cs.os, "sched_setaffinity", create=True))

    def test_off_nested_and_broken_tray(self):
        spawn = self.enterContext(mock.patch.object(cs, "spawn", return_value=9))
        envs = ({"XT_CPU_SHARE": "OFF "}, {"CI": "true"})
        for env in envs:
            with self.subTest(env=env):
                self.assertEqual(cs.run(["true", "a"], env, False), 9)
        self.assertEqual(spawn.call_args_list, [mock.call(["true", "a"], env, relay=True) for env in envs])
        # T-5239: XT_CPU_SHARE_ID đặt tay không trỏ lease của tổ tiên → không bỏ qua khay, xin như việc mới.
        forged = {**self.env, "XT_CPU_SHARE_ID": "9", cs.reg.LEASE_ENV: "9:0123456789abcdef"}
        self.assertEqual(cs.run(["true", "a"], forged, False), 9)
        child = spawn.call_args.args[1]
        self.assertEqual(child["XT_CPU_SHARE_ID"], str(os.getpid()))
        self.assertTrue(child[cs.reg.LEASE_ENV].startswith(f"{os.getpid()}:"))
        self.assertIn("không trỏ lease sống của tổ tiên", self.err.getvalue())
        self.nice.reset_mock()
        self.aff.reset_mock()
        spawn.reset_mock()
        self.assertEqual(cs.run(["true"], {"XDG_CACHE_HOME": str(SCRIPT)}, False), 2)
        self.assertIn("khay CPU không dùng được (NotADirectoryError", self.err.getvalue())
        self.assertIn("XT_CPU_SHARE=off", self.err.getvalue())
        with mock.patch.object(cs, "admit", return_value=cs.Job((), 3, nested=True)):
            self.assertEqual(cs.run(["true"], self.env, False), 9)
        self.assertEqual(spawn.call_args.args[1]["XT_JOBS"], "3")
        self.nice.assert_not_called()
        self.aff.assert_not_called()

    def test_plain_keeps_exit_codes(self):
        self.assertEqual(cs.plain([sys.executable, "-c", "raise SystemExit(5)"], dict(os.environ)), 5)
        self.assertEqual(cs.plain(["khong-co-lenh-nay-xt"], {}), 127)
        with mock.patch.object(cs, "exit_code", return_value=143) as code:
            cs.plain(
                [sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGTERM)"], dict(os.environ)
            )
        code.assert_called_once_with(-signal.SIGTERM)

    def test_signal_before_child_starts_is_forwarded(self):
        child = mock.Mock(wait=mock.Mock(return_value=-signal.SIGINT))

        def popen(*_a: object, **_k: object) -> mock.Mock:
            os.kill(os.getpid(), signal.SIGINT)  # tới giữa lúc cài bộ chuyển và lúc lệnh con khởi động
            return child

        with mock.patch.object(cs.subprocess, "Popen", side_effect=popen):
            self.assertEqual(cs.spawn(["x"], {}), -signal.SIGINT)
        child.send_signal.assert_called_once_with(signal.SIGINT)

    def test_run_registers_limits_and_returns_child_code(self):
        sh = cs.shape({}, ids=range(14))
        with mock.patch.object(cs, "shape", return_value=sh):
            rc = cs.run(
                [sys.executable, "-c", "import os,sys; sys.exit(int(os.environ['XT_JOBS']) + 30)"], self.env, False
            )
        self.assertEqual(rc, 38)
        self.nice.assert_called_once_with(cs.NICE)
        self.aff.assert_called_once_with(0, tuple(range(2, 10)))
        self.assertEqual(list((self.tmp / "xt-cpu").glob("job-*")), [])  # xoá đăng ký khi xong
        self.nice.reset_mock()
        with mock.patch.object(cs, "shape", return_value=cs.shape({}, ids=range(1))):
            self.assertEqual(cs.run([sys.executable, "-c", "pass"], self.env, True), 0)
        self.nice.assert_called_once_with(0)  # đầu hàng: không hạ ưu tiên
        self.assertEqual(self.aff.call_args, mock.call(0, (0,)))

    def test_limit_failures_are_ignored(self):
        self.nice.side_effect = PermissionError
        self.aff.side_effect = OSError
        cs.limit(cs.Job((1, 2), 2), False)
        self.aff.assert_called_once_with(0, (1, 2))
        with mock.patch.object(cs, "os", SimpleNamespace(nice=lambda _n: 0)):
            cs.limit(cs.Job((1, 2), 2), True)  # hệ không có affinity
        cs.limit(cs.Job((), 2), True)
        self.assertEqual(self.aff.call_count, 1)

    def test_child_env_exports_granted_jobs(self):
        job = cs.Job((1,), 3)
        self.assertEqual(cs.child_env({}, job)["XT_JOBS"], "3")
        self.assertEqual(cs.child_env({"XT_JOBS": ""}, job)["XT_JOBS"], "3")
        self.assertEqual(cs.child_env({"XT_JOBS": "abc"}, job)["XT_JOBS"], "3")
        self.assertEqual(cs.child_env({"XT_JOBS": "5"}, job)["XT_CPU_SHARE_ID"], str(os.getpid()))

    def test_spawn_forwards_signals_and_restores_handlers(self):
        before = signal.getsignal(signal.SIGTERM)
        code = "import os, signal, time; os.kill(os.getppid(), signal.SIGTERM); time.sleep(60)"
        self.assertEqual(cs.spawn([sys.executable, "-c", code], dict(os.environ)), -signal.SIGTERM)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)
        self.assertEqual(cs.spawn(["khong-co-lenh-nay-xt"], {}), 127)
        with mock.patch.object(cs.subprocess, "Popen", side_effect=PermissionError("denied")):
            self.assertEqual(cs.spawn(["x"], {}), 126)

    def test_wait_group_leader_reaps_adopted_members_while_leader_runs(self):
        child = mock.Mock(pid=123, wait=mock.Mock(return_value=7))
        with (
            mock.patch.object(cs.os, "waitid", side_effect=(SimpleNamespace(si_pid=124), SimpleNamespace(si_pid=123))),
            mock.patch.object(cs.os, "waitpid") as waitpid,
        ):
            self.assertEqual(cs.wait_group_leader(child), 7)
        waitpid.assert_called_once_with(124, 0)
        child.wait.assert_called_once_with()

    def test_drain_group_reaps_adopted_group_members(self):
        with (
            mock.patch.object(cs.os, "waitpid", side_effect=((0, 0), (124, 0), ChildProcessError)) as waitpid,
            mock.patch.object(cs.time, "sleep") as sleep,
        ):
            cs.drain_group(123)
        self.assertEqual(waitpid.call_args_list, [mock.call(-123, os.WNOHANG)] * 3)
        sleep.assert_called_once_with(cs.GROUP_POLL)

    def test_subreaper_falls_back_if_unavailable(self):
        with cs.child_subreaper(False) as enabled:
            self.assertFalse(enabled)
        for prctl in (None, mock.Mock(return_value=1), mock.Mock(side_effect=(0, 1))):
            with mock.patch.object(cs.ctypes, "CDLL", return_value=SimpleNamespace(prctl=prctl)):
                with cs.child_subreaper(True) as enabled:
                    self.assertFalse(enabled)

    def test_exit_code(self):
        kill = mock.Mock()
        self.assertEqual(cs.exit_code(3, kill), 3)
        with mock.patch.object(cs.signal, "signal") as sig:
            self.assertEqual(cs.exit_code(-15, kill), 143)
            sig.assert_called_once_with(15, signal.SIG_DFL)
            sig.side_effect = OSError
            self.assertEqual(cs.exit_code(-9, kill), 137)
        self.assertEqual(kill.call_args_list, [mock.call(os.getpid(), 15), mock.call(os.getpid(), 9)])


class JobsAndCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {"XDG_CACHE_HOME": str(self.tmp)}
        self.sh = cs.shape({}, ids=range(14))
        self.enterContext(mock.patch.object(cs, "shape", return_value=self.sh))

    def test_jobs(self):
        self.assertEqual(cs.jobs({**self.env, "XT_CPU_SHARE": "off"}, "fb"), "fb")
        self.assertEqual(cs.jobs({**self.env, "XT_JOBS": "5"}, "fb"), "5")
        self.assertEqual(cs.jobs({**self.env, "XT_JOBS": "999"}, "fb"), "8")
        self.assertEqual(cs.jobs({**self.env, "XT_CPU_SHARE_ID": "1"}, "fb"), "8")  # không phải lease của tổ tiên
        self.assertEqual(cs.jobs({"XDG_CACHE_HOME": str(SCRIPT)}, "fb"), "1")
        self.assertEqual(cs.jobs({**self.env, "XT_JOBS": "abc"}, "fb"), "8")  # rác: bỏ qua
        tray = self.tmp / "xt-cpu"
        (tray / f"{cs.JOB}{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "jobs": 8}), encoding="utf-8")
        self.assertEqual(cs.jobs(self.env, "fb"), "4")
        with mock.patch.object(cs, "ancestors", return_value={os.getpid()}):
            self.assertEqual(cs.jobs(self.env, "fb"), "8")  # phục hồi ngân sách từ lease cha

    def test_jobs_counts_session_share_like_grant(self):
        tray = self.tmp / "xt-cpu"
        tray.mkdir()
        (tray / f"{cs.JOB}1.json").write_text(
            json.dumps({"pid": 1, "jobs": 4, "session": "S1", "cpus": [2, 3, 4, 5]}), encoding="utf-8"
        )
        other = cs.jobs(self.env, "fb")
        mine = cs.jobs({**self.env, "XT_RESOURCE_SESSION": "S1"}, "fb")
        self.assertEqual(
            (other, mine), ("6", "4")
        )  # phiên đã giữ 4 trên phần 8 của mình: còn 4 (như run), không phải 6

    def test_info_reports_available_measurements(self):
        with (
            mock.patch.object(cs, "quota", return_value=Fraction(3, 2)),
            mock.patch.object(cs, "memory_kib", return_value=2048),
        ):
            rc, out, _ = self.main("info", env=self.env)
            self.assertEqual(rc, 0)
            info = json.loads(out)
            self.assertEqual((info["cpu_quota"], info["memory_available_mib"]), ("3/2", 2))
        with mock.patch.object(cs, "quota", return_value=None), mock.patch.object(cs, "memory_kib", return_value=None):
            info = cs.resource_info(self.env)
            self.assertIsNone(info["cpu_quota"])
            self.assertIsNone(info["memory_available_mib"])

    def test_probe(self):
        self.assertTrue(cs.probe({}))
        self.assertFalse(cs.probe({"XT_CPU_SHARE": "off"}))
        with mock.patch.object(cs.importlib, "import_module", side_effect=ImportError):
            self.assertFalse(cs.probe({}))

    def main(self, *argv: str, env: dict[str, str] | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"CI": "", **(env or {})}), redirect_stdout(out), redirect_stderr(err):
            rc = cs.main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def test_main(self):
        self.assertEqual(self.main("probe", env={"XT_CPU_SHARE": ""})[:2], (0, cs.MARK + "\n"))
        self.assertEqual(self.main("probe", env={"XT_CPU_SHARE": "off"})[:2], (0, ""))
        self.assertEqual(self.main("jobs", "--fallback", "auto", env={"XT_CPU_SHARE": "off"})[:2], (0, "auto\n"))
        rc, out, _ = self.main("jobs", env={"XT_CPU_SHARE": "off"})
        self.assertEqual((rc, out), (0, f"{len(cs.cpu_ids())}\n"))
        for bad in (
            ("jobs", "--fallback"),
            ("jobs", "x", "y"),
            ("probe", "x"),
            ("run", "true"),
            ("run", "--"),
            ("run", "--fast", "--", "true"),
            ("nope",),
            (),
        ):
            with self.subTest(argv=bad):
                rc, _, err = self.main(*bad)
                self.assertEqual(rc, 2)
                self.assertIn("dùng: xt_cpu_share.py", err)
        with mock.patch.object(cs, "run", return_value=4) as run:
            self.assertEqual(self.main("run", "--head", "--", "a", "--", "b")[0], 4)
            self.assertEqual(self.main("run", "--", "a", env={"XT_CPU_HEAD": "1"})[0], 4)
            self.assertEqual(self.main("run", "--", "a", env={"XT_CPU_HEAD": "0"})[0], 4)
        self.assertEqual(
            [(c.args[0], c.args[2]) for c in run.call_args_list],
            [(["a", "--", "b"], True), (["a"], True), (["a"], False)],
        )
        with mock.patch.object(sys, "argv", ["xt_cpu_share.py", "nope"]), redirect_stderr(io.StringIO()):
            self.assertEqual(cs.main(), 2)


def cli(*args: str, env: dict[str, str], timeout: float = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env, timeout=timeout
    )


WAIT_FOR = (
    "import json, os, sys, time\nfrom pathlib import Path\n"
    "tray = Path(sys.argv[1]); want = int(sys.argv[2]); go = Path(sys.argv[3])\n"
    "end = time.monotonic() + 60\n"
    "while len(list(tray.glob('job-*.json'))) < want and time.monotonic() < end:\n    time.sleep(0.05)\n"
    "seen = len(list(tray.glob('job-*.json')))\n"
    "if want == 2:\n    go.touch()\n"
    "while not go.exists() and time.monotonic() < end:\n    time.sleep(0.05)\n"
    "aff = sorted(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else []\n"
    "print(json.dumps({'jobs': os.environ.get('XT_JOBS'), 'seen': seen, 'aff': aff}))\n"
)


class ConcurrencyTest(unittest.TestCase):
    """Tiến trình thật, khay thật trong thư mục tạm (flock, đăng ký, xoá khi xong)."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tray = self.tmp / "xt-cpu"
        self.waiter = self.tmp / "wait_for.py"
        self.waiter.write_text(WAIT_FOR, encoding="utf-8")
        # cổng tải luôn mở (máy chạy test đang tải cao) — khay đếm là thứ được kiểm ở đây
        self.env = clean_env(XDG_CACHE_HOME=str(self.tmp), XT_CPU_HIGH="9999")

    def popen(self, want: int, **extra: str) -> subprocess.Popen[str]:
        cmd = [sys.executable, str(SCRIPT), "run", "--", sys.executable, str(self.waiter), str(self.tray), str(want)]
        return subprocess.Popen(
            [*cmd, str(self.tmp / "go")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**self.env, **extra},
        )

    def test_two_jobs_register_concurrently_and_see_each_other(self):
        settings = {"XT_CPU_SLOTS": "4", "XT_CPU_RESERVE": "0"}
        sh = cs.shape(settings, cores=cs.quota())
        first = self.popen(1, **settings, XT_JOBS="1")
        if sh.usable == 1:
            (self.tmp / "go").touch()
        second = self.popen(min(2, sh.usable), **settings, XT_JOBS="1")
        outs = [p.communicate(timeout=120) for p in (first, second)]
        self.assertEqual([p.returncode for p in (first, second)], [0, 0], outs)
        a, b = (json.loads(out) for out, _ in outs)
        self.assertEqual((a["jobs"], b["jobs"]), ("1", "1"), outs)
        self.assertEqual(max(a["seen"], b["seen"]), min(2, sh.usable))
        if HAS_AFFINITY and sh.usable >= 2:
            self.assertFalse(set(a["aff"]) & set(b["aff"]))
        self.assertEqual(list(self.tray.glob("job-*.json")), [])


class DevTaskIntegrationTest(unittest.TestCase):
    """Chỗ nối dev-task.sh/xt.yaml (đỏ trước khi nối, xanh sau): gate/gate-fast chạy trong khay; `test_jobs()` lấy phần của
    khay khi XT_JOBS không đặt; `test_fast` của xt.yaml lấy -P từ `xt_cpu_share.py jobs`; XT_CPU_SHARE=off như cũ."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.tmp / "scripts").mkdir()
        shutil.copy(ROOT / "scripts" / "dev-task.sh", self.tmp / "scripts" / "dev-task.sh")
        shutil.copy(SCRIPT, self.tmp / "scripts" / "xt_cpu_share.py")
        shutil.copy(REGISTRY, self.tmp / "scripts" / "xt_resource_registry.py")
        shutil.copy(ROOT / "scripts" / "xt_resource_policy.py", self.tmp / "scripts")  # `fair` cần (install.py có cài)
        (self.tmp / "rec.py").write_text(REC, encoding="utf-8")
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.cache = self.tmp / "cache"
        self.env = clean_env(CLAUDE_PROJECT_DIR=str(self.tmp), OUT=str(self.out), XDG_CACHE_HOME=str(self.cache))
        self.env.pop("XT_CHANGED_FILES", None)
        self.sh = cs.shape({}, cores=cs.quota())

    def dt(self, *args: str, **extra: str) -> subprocess.CompletedProcess[str]:
        cmd = [shutil.which("bash") or "bash", str(self.tmp / "scripts" / "dev-task.sh"), *args]
        return subprocess.run(cmd, capture_output=True, text=True, cwd=self.tmp, env={**self.env, **extra}, timeout=300)

    def rec(self, name: str) -> dict[str, object]:
        data: dict[str, object] = json.loads((self.out / f"{name}.json").read_text(encoding="utf-8"))
        return data

    def yaml(self) -> None:
        (self.tmp / "xt.yaml").write_text(
            'format_check: ""\nlint: python3 rec.py lint\ntypecheck: ""\nbuild: ""\n'
            "test: python3 rec.py test\ntest_fast: python3 rec.py test\n",
            encoding="utf-8",
        )

    def test_gate_and_gate_fast_run_inside_the_tray(self):
        self.yaml()
        base_nice = os.nice(0)
        for task in ("gate", "gate-fast", "test"):
            with self.subTest(task=task):
                r = self.dt(task)
                self.assertEqual(r.returncode, 0, r.stderr)
                got = self.rec("test")
                self.assertTrue(got["id"], r.stderr)  # đỏ trước khi nối: không có dấu khay
                self.assertEqual(got["jobs"], str(cs.share(self.sh.usable, 1)), r.stderr)
                self.assertEqual(got["nice"], min(19, base_nice + cs.NICE))
                if HAS_AFFINITY and self.sh.reserve > 0:
                    self.assertEqual(got["aff"], cs.share(self.sh.usable, 1))
                self.assertIn("[xt-cpu] việc nặng:", r.stderr)
                self.assertEqual(list((self.cache / "xt-cpu").glob("job-*.json")), [])

    def test_each_task_declares_its_phase_when_the_tool_asks(self):
        (self.tmp / "phase.py").write_text(
            "import os, sys\nfrom pathlib import Path\n"
            "Path(os.environ['OUT'], 'phase-' + sys.argv[1]).write_text(Path(os.environ['XT_PHASE_FILE']).read_text())\n",
            encoding="utf-8",
        )
        (self.tmp / "xt.yaml").write_text(
            'format_check: ""\nlint: python3 phase.py lint\ntypecheck: ""\nbuild: ""\ntest: python3 phase.py test\n',
            encoding="utf-8",
        )
        mark = self.tmp / "phase-file"
        r = self.dt("gate", XT_PHASE_FILE=str(mark))
        self.assertEqual(r.returncode, 0, r.stderr)
        for task in ("lint", "test"):
            self.assertEqual((self.out / f"phase-{task}").read_text(encoding="utf-8"), task)
        self.yaml()
        r = self.dt("gate", XT_PHASE_FILE=str(self.tmp))  # đích không ghi được: cổng vẫn chạy
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_off_nested_and_exit_codes_unchanged(self):
        self.yaml()
        r = self.dt("gate-fast", XT_CPU_SHARE="off")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.rec("test")["id"], self.rec("test")["jobs"]), (None, None))
        self.assertNotIn("[xt-cpu]", r.stderr)
        r = self.dt("gate-fast", CI="true")  # CI không đặt XT_CPU_SHARE: hành vi cũ, không vào khay
        self.assertEqual((r.returncode, self.rec("test")["id"], self.rec("test")["jobs"]), (0, None, None), r.stderr)
        self.assertNotIn("[xt-cpu]", r.stderr)
        r = self.dt("gate", CI="true", XT_CPU_SHARE="on")
        self.assertEqual((r.returncode, self.rec("test")["jobs"]), (0, str(cs.share(self.sh.usable, 1))), r.stderr)
        r = self.dt("gate", XT_CPU_SHARE_ID="outer", XT_JOBS="3")  # đã ở trong khay: không bọc lần hai
        self.assertEqual((r.returncode, self.rec("test")["id"], self.rec("test")["jobs"]), (0, "outer", "3"))
        for share in ("off", ""):
            with self.subTest(share=share):
                r = self.dt("gate-fast", XT_CPU_SHARE=share, REC_RC="3")
                self.assertEqual(r.returncode, 1, r.stderr)  # đỏ vẫn đỏ, cùng mã như không có khay
                self.assertIn("GATE-FAST ĐỎ ở 'lint'", r.stderr)
        r = self.dt("gate", XT_JOBS="5")
        self.assertEqual((r.returncode, self.rec("test")["jobs"]), (0, str(min(5, cs.share(self.sh.usable, 1)))))

    def test_gate_par_shares_budget_and_preserves_failure_code(self):
        (self.tmp / "xt.yaml").write_text(
            "lint: python3 rec.py lint\ntypecheck: python3 rec.py types\n"
            "build: python3 rec.py build\ntest: python3 rec.py test\n"
        )
        for budget in (1, 2, 3, 4, 6, 9):
            with self.subTest(budget=budget):
                r = self.dt("gate-par", XT_CPU_SHARE_ID="outer", XT_JOBS=str(budget))
                self.assertEqual(r.returncode, 0, r.stderr)
                expected = (budget, budget, budget) if budget < 3 else (1, 1, budget - 2)
                got = tuple(int(self.rec(task)["jobs"]) for task in ("lint", "types", "test"))
                self.assertEqual(got, expected)
                # SPEC §3 (T-5243): tổng sublease chạy cùng lúc không vượt lease cha (dưới 3: các nhóm chạy lần lượt).
                self.assertLessEqual(sum(got) if budget >= 3 else max(got), budget)
        r = self.dt("gate-par", XT_CPU_SHARE_ID="outer", XT_JOBS="1", REC_RC="3")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("GATE-PAR ĐỎ", r.stderr)

    def manifest(self, path: Path) -> list[dict[str, object]]:
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]

    def test_setup_and_bootstrap_take_a_lease_before_installing(self):
        # SPEC §3 (T-5243): `setup` với cache lạnh đăng ký lease trước khi `pip install` chạy; bootstrap cũng vậy — chỉ khi
        # bật adapter (`fair` hoặc manifest); mặc định baseline giữ đường chạy cũ (opt-in tới T-5244).
        (self.tmp / "xt.yaml").write_text("setup: python3 rec.py setup\n", encoding="utf-8")
        on = {"XT_RESOURCE_MANIFEST": str(self.tmp / "m.jsonl")}
        r = self.dt("setup", **on)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rec("setup")["id"], r.stderr)
        self.assertIn("[xt-cpu] việc nặng:", r.stderr)
        for extra in ({}, {"XT_CPU_POLICY": "baseline"}, {"XT_CPU_POLICY": "unfair"}):
            with self.subTest(extra=extra):
                r = self.dt("setup", **extra)
                self.assertEqual((r.returncode, self.rec("setup")["id"]), (0, None), r.stderr)
                self.assertNotIn("[xt-cpu]", r.stderr)
        r = self.dt("setup", XT_CPU_POLICY=" Fair ")
        managed = self.sh.n >= rp.MANAGED_MIN_CPU  # D-683: dưới 6 CPU `fair` không điều phối
        self.assertEqual((r.returncode, bool(self.rec("setup")["id"])), (0, managed), r.stderr)
        fake = self.tmp / "fakepy"
        fake.write_text(
            '#!/bin/sh\ncase "$*" in *pip*) printf \'{"id": "%s"}\' "${XT_CPU_SHARE_ID:-}" > "$OUT/pip.json" ;; esac\n',
            encoding="utf-8",
        )
        fake.chmod(0o755)
        (self.tmp / ".venv" / "bin").mkdir(parents=True)
        shutil.copy(fake, self.tmp / ".venv" / "bin" / "python3")
        (self.tmp / "requirements-dev.txt").write_text("", encoding="utf-8")
        r = self.dt("bootstrap", XT_PYTHON=str(fake), **on)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.rec("pip")["id"], r.stderr)
        r = self.dt("bootstrap", XT_PYTHON=str(fake))  # mặc định: như cũ
        self.assertEqual((r.returncode, self.rec("pip")["id"]), (0, ""), r.stderr)
        r = self.dt("bootstrap", XT_PYTHON=str(fake), XT_CPU_SHARE="off", **on)  # đường lùi: như cũ
        self.assertEqual((r.returncode, self.rec("pip")["id"]), (0, ""), r.stderr)

    def test_manifest_proves_launcher_lease_descendants_release(self):
        (self.tmp / "xt.yaml").write_text(
            'format_check: ""\nlint: python3 rec.py lint\ntypecheck: ""\nbuild: python3 -c pass\n'
            'test: XT_JOBS="$XT_JOBS" python3 rec.py test\n',
            encoding="utf-8",
        )
        path = self.tmp / "manifest.jsonl"
        r = self.dt("gate", XT_RESOURCE_MANIFEST=str(path))
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = self.manifest(path)
        lease, release = rows[0], rows[-1]
        self.assertEqual(
            (lease["event"], lease["launcher"], lease["capability"]), ("lease", "dev-task.sh:gate", "phase")
        )
        self.assertEqual((lease["policy"], lease["nested"]), ("baseline", False))
        self.assertEqual((release["event"], release["state"], release["pid"]), ("release", "RELEASED", lease["pid"]))
        steps = [(x["phase"], x["capability"], x["pid"]) for x in rows[1:-1]]
        pid = lease["pid"]
        expected = [("build", "unknown", pid), ("typecheck", "unknown", pid), ("lint", "unknown", pid)]
        self.assertEqual(steps, [*expected, ("test", "xt_jobs", pid)])  # hậu duệ (lệnh của lease) báo từng pha
        self.assertTrue(all(x["jobs"] == lease["jobs"] for x in rows[1:-1]))  # baseline: không đổi XT_JOBS
        self.assertNotIn("capability chưa biết", r.stderr)  # launcher đã khai hồ sơ
        path.unlink()
        r = self.dt("gate-par", XT_RESOURCE_MANIFEST=str(path))  # nhóm song song giữ sublease: không điểm dừng
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([x["event"] for x in self.manifest(path)], ["lease", "release"])

    def test_fair_gate_acks_reclaim_at_phase_boundary(self):
        # Hai tiến trình thật: A (`dev-task.sh gate`) mượn cả 8; B tới → A ack ở điểm dừng trước `test`, B chạy với 4 khi
        # A vẫn đang chạy (applied của B chỉ tăng sau ack giảm của A — SPEC §2.5 mục 8).
        shim = self.tmp / "scripts" / "xt_cpu_share.py"
        shim.write_text(f"import sys\nsys.path.insert(0, {str(ROOT / 'scripts')!r})\n{FAKE_SHIM}", encoding="utf-8")
        (self.tmp / "pending.py").write_text(WAIT_PENDING, encoding="utf-8")
        (self.tmp / "xt.yaml").write_text(
            'format_check: ""\nlint: python3 pending.py lint\ntypecheck: ""\nbuild: ""\ntest: python3 pending.py test\n',
            encoding="utf-8",
        )
        tray = self.cache / "xt-cpu"
        env = {**self.env, **FAIR, "FAKE_CPUS": "8", "XT_CPU_RESERVE": "0", "XT_CPU_SLOTS": "4", "XT_CPU_HIGH": "9999"}
        path = self.tmp / "manifest.jsonl"
        bash = shutil.which("bash") or "bash"
        a = subprocess.Popen(
            [bash, str(self.tmp / "scripts" / "dev-task.sh"), "gate"],
            cwd=self.tmp,
            env={**env, "XT_RESOURCE_SESSION": "A", "XT_RESOURCE_MANIFEST": str(path), "TRAY": str(tray)},
            stderr=subprocess.PIPE,
            text=True,
        )
        # B tới sau khi A đã vào lint (mọi điểm dừng trước lint đã chạy): tới sớm hơn thì điểm dừng của build/typecheck
        # ack cập nhật trước khi lint chờ nó — lint chờ mãi (lỗi CI #985 trên runner tải cao).
        LiveCliTest.poll_until(lambda: (self.out / "ready").exists() or a.poll() is not None)
        b = subprocess.run(
            [sys.executable, str(shim), "run", "--", sys.executable, str(self.tmp / "rec.py"), "b"],
            capture_output=True,
            text=True,
            env={**env, "XT_RESOURCE_SESSION": "B"},
            timeout=120,
        )
        _, err = a.communicate(timeout=120)
        self.assertEqual((a.returncode, b.returncode), (0, 0), err + b.stderr)
        self.assertEqual(self.rec("b")["jobs"], "4")
        self.assertEqual((self.rec("lint")["jobs"], self.rec("test")["jobs"]), ("8", "4"))
        self.assertTrue(self.rec("test")["other"], err)  # B đã chạy trong khi A còn giữ lease
        jobs = [(x["phase"], x["jobs"]) for x in self.manifest(path) if x["event"] == "checkpoint"]
        self.assertEqual(jobs, [("build", 8), ("typecheck", 8), ("lint", 8), ("test", 4)])
        self.assertIn("điểm dừng: PID", err)
        self.assertEqual(list(tray.glob("job-*.json")), [])

    def test_test_shard_inherits_budget_and_runs_all_ids(self):
        expected = {f"unit-{i}" for i in range(100)}
        (self.tmp / "list_tests.py").write_text("for i in range(100): print(f'unit-{i}')\n", encoding="utf-8")
        (self.tmp / "xt.yaml").write_text('test_list: python3 list_tests.py\ntest_unit: python3 rec.py "$1"\n')
        r = self.dt("test-shard", "1", "1", XT_JOBS="1", XT_MIN_TESTS="100")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({p.stem for p in self.out.glob("*.json")}, expected)
        for test_id in expected:
            self.assertEqual(self.rec(test_id)["jobs"], "1")

    def test_missing_module_or_python_runs_as_before(self):
        self.yaml()
        (self.tmp / "scripts" / "xt_cpu_share.py").unlink()
        r = self.dt("gate")
        self.assertEqual((r.returncode, self.rec("test")["id"]), (0, None), r.stderr)
        shutil.copy(SCRIPT, self.tmp / "scripts" / "xt_cpu_share.py")
        r = self.dt("gate", XT_FRAMEWORK_PYTHON="/khong/co/python")  # probe hỏng → không bọc; fw_ready xử lý như cũ
        self.assertNotIn("[xt-cpu]", r.stderr)

    def fake_pytest(self) -> None:
        self.bin = self.tmp / ".bin"
        self.bin.mkdir()
        (self.bin / "pytest").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (self.bin / "pytest").chmod(0o755)
        py = self.tmp / ".py"
        for mod in ("xdist", "_pytest"):
            (py / mod).mkdir(parents=True)
            (py / mod / "__init__.py").write_text("", encoding="utf-8")
        (py / "pluggy.py").write_text("", encoding="utf-8")
        (py / "pytest.py").write_text("import sys\nprint('ARGS: ' + ' '.join(sys.argv[1:]))\n", encoding="utf-8")
        (self.tmp / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
        self.env.update(PATH=f"{self.bin}:{self.env.get('PATH', '')}", PYTHONPATH=str(py))

    def ran(self, r: subprocess.CompletedProcess[str]) -> str:
        m = re.search(r"^\[dev-task\] run \[test\]: (.*)$", r.stderr, re.M)
        self.assertIsNotNone(m, r.stderr)
        return m.group(1) if m else ""

    def test_test_jobs_honors_grant_and_preserves_off_mode(self):
        self.fake_pytest()
        want = cs.share(self.sh.usable, 1)
        for extra, jobs in (
            ({}, want),
            ({"XT_JOBS": "3"}, min(3, want)),
            ({"XT_JOBS": "abc"}, want),
            ({"XT_CPU_SHARE": "off"}, "auto"),
            ({"CI": "true"}, "auto"),  # CI: như trước khi có khay
            ({"CI": "true", "XT_CPU_SHARE": "on"}, want),
        ):
            with self.subTest(extra=extra):
                r = self.dt("test", **extra)
                self.assertEqual(r.returncode, 0, r.stderr)
                expected = "pytest -q" if jobs == 1 else f"python3 -P -m pytest -q -n {jobs}"
                self.assertEqual(self.ran(r), expected)
        (self.tmp / "scripts" / "xt_cpu_share.py").unlink()
        self.assertEqual(self.ran(self.dt("test")), "python3 -P -m pytest -q -n auto")  # vắng mô-đun → như cũ


class XtYamlTestFastTest(unittest.TestCase):
    """`test_fast` của xt.yaml: -P = XT_JOBS người đặt · phần của khay · ceil(nproc/2) khi XT_CPU_SHARE=off; qua guard."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        line = next(
            x for x in (ROOT / "xt.yaml").read_text(encoding="utf-8").splitlines() if x.startswith("test_fast:")
        )
        self.cmd = line.split(":", 1)[1].strip()
        (self.tmp / "scripts").mkdir()
        shutil.copy(SCRIPT, self.tmp / "scripts" / "xt_cpu_share.py")
        shutil.copy(REGISTRY, self.tmp / "scripts" / "xt_resource_registry.py")
        (self.tmp / "scripts" / "xt.py").write_text("print('tests.test_a.A')\n", encoding="utf-8")
        self.bin = self.tmp / ".bin"
        self.bin.mkdir()
        (self.bin / "xargs").write_text('#!/bin/sh\ncat >/dev/null\necho "$@" > "$OUT"\n', encoding="utf-8")
        (self.bin / "xargs").chmod(0o755)
        self.env = clean_env(
            PATH=f"{self.bin}:{os.environ.get('PATH', '')}", OUT=str(self.tmp / "args"), XDG_CACHE_HOME=str(self.tmp)
        )

    def procs(self, **extra: str) -> int:
        r = subprocess.run(
            ["bash", "-o", "pipefail", "-c", self.cmd],
            capture_output=True,
            text=True,
            cwd=self.tmp,
            env={**self.env, **extra},
            timeout=120,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        m = re.search(r"-P (\d+)", (self.tmp / "args").read_text(encoding="utf-8"))
        self.assertIsNotNone(m)
        return int(m.group(1)) if m else 0

    def test_parallelism_follows_tray(self):
        nproc = int(subprocess.run(["nproc"], capture_output=True, text=True, check=True).stdout)
        sh = cs.shape({}, cores=cs.quota())
        self.assertEqual(self.procs(XT_JOBS="5"), min(5, cs.share(sh.usable, 1)))
        self.assertEqual(self.procs(), cs.share(sh.usable, 1))
        self.assertEqual(self.procs(XT_CPU_SHARE="off"), math.ceil(nproc / 2))
        self.assertEqual(self.procs(CI="true"), math.ceil(nproc / 2))  # CI: khay mặc định tắt → như cũ
        self.assertEqual(self.procs(CI="true", XT_CPU_SHARE="on"), cs.share(sh.usable, 1))

    def test_command_passes_guard(self):
        for policy in ("", "strict"):
            with self.subTest(policy=policy):
                env = clean_env(CLAUDE_PROJECT_DIR=str(ROOT), XT_GUARD_POLICY=policy)
                cmd = [sys.executable, str(ROOT / "scripts" / "xt.py"), "guard-check", "--", self.cmd]
                r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=ROOT, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)


class LiveCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = clean_env(XDG_CACHE_HOME=str(self.tmp))

    def test_run_propagates_exit_code_and_signal(self):
        r = cli("run", "--", sys.executable, "-c", "import sys; sys.exit(7)", env=self.env)
        self.assertEqual(r.returncode, 7, r.stderr)
        r = cli(
            "run", "--", sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGTERM)", env=self.env
        )
        self.assertEqual(r.returncode, -signal.SIGTERM, r.stderr)
        r = cli("run", "--", "khong-co-lenh-nay-xt", env=self.env)
        self.assertEqual(r.returncode, 127, r.stderr)

    def test_unknown_command_publishes_capability_and_manifest(self):
        # SPEC §3 (T-5243): lệnh tùy ý không hồ sơ → lớp H, capability chưa biết được công bố, argv không bị chèn cờ,
        # mã thoát giữ nguyên; manifest ghi lease rồi trả.
        path = self.tmp / "m.jsonl"
        show = "import sys; print(sys.argv[1:]); sys.exit(3)"
        r = cli("run", "--", sys.executable, "-c", show, "a", env={**self.env, cs.MANIFEST: str(path)})
        self.assertEqual((r.returncode, r.stdout), (3, "['a']\n"), r.stderr)
        self.assertIn("capability chưa biết (lớp H)", r.stderr)
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["event"] for x in rows], ["lease", "release"])
        self.assertEqual(
            (rows[0]["launcher"], rows[0]["capability"], rows[1]["state"]), ("unknown", "unknown", "RELEASED")
        )

    def test_run_can_reap_child_when_sigchld_was_ignored(self):
        r = subprocess.run(
            [
                "bash",
                "-c",
                'trap "" CHLD; exec "$@"',
                "bash",
                sys.executable,
                str(SCRIPT),
                "run",
                "--",
                sys.executable,
                "-c",
                "raise SystemExit(7)",
            ],
            env=self.env,
            capture_output=True,
            text=True,
            start_new_session=True,
        )
        self.assertEqual(r.returncode, 7, r.stderr)

    def test_sigterm_to_run_is_forwarded_and_tray_cleaned(self):
        """SIGTERM gửi tới `run` tới được lệnh con (lệnh con bắt, ghi dấu, thoát 42); `run` trả 42; khay được dọn."""
        ready, mark = self.tmp / "ready", self.tmp / "mark"
        child = (
            "import signal, sys, time\nfrom pathlib import Path\n"
            f"def bye(*_):\n    Path({str(mark)!r}).write_text('term')\n    sys.exit(42)\n"
            f"signal.signal(signal.SIGTERM, bye)\nPath({str(ready)!r}).touch()\ntime.sleep(60)\n"
        )
        for extra in ({}, {"XT_CPU_SHARE": "off"}):
            with self.subTest(extra=extra):
                ready.unlink(missing_ok=True)
                mark.unlink(missing_ok=True)
                p = subprocess.Popen(
                    [sys.executable, str(SCRIPT), "run", "--", sys.executable, "-c", child],
                    env={**self.env, **extra},
                    stderr=subprocess.PIPE,
                    text=True,
                )
                LiveCliTest.poll_until(lambda: ready.exists() or p.poll() is not None)
                self.assertTrue(ready.exists())
                p.send_signal(signal.SIGTERM)
                _, err = p.communicate(timeout=120)
                self.assertEqual(p.returncode, 42, err)
                self.assertEqual(mark.read_text(), "term")
                self.assertEqual(list((self.tmp / "xt-cpu").glob("job-*.json")), [])

    def test_cancel_keeps_lease_until_grandchild_finishes(self):
        ready, stopping, release = (self.tmp / n for n in ("ready", "stopping", "release"))
        worker = (
            "import os, signal, sys, time\nfrom pathlib import Path\n"
            "ready, stopping, release = map(Path, sys.argv[1:])\n"
            "def finish(*_):\n    if os.fork(): sys.exit(0)\n    stopping.touch()\n"
            "    while not release.exists(): time.sleep(0.01)\n    sys.exit(0)\n"
            "signal.signal(signal.SIGTERM, finish)\n"
            "ready.write_text(f'{os.getppid()} {os.getpid()}')\n"
            "while not release.exists(): time.sleep(0.01)\n"
        )
        with subprocess.Popen(
            [
                sys.executable,
                str(SCRIPT),
                "run",
                "--",
                "bash",
                "-c",
                '"$@" & wait',
                "bash",
                sys.executable,
                "-c",
                worker,
                str(ready),
                str(stopping),
                str(release),
            ],
            env=self.env,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as supervisor:
            lease = self.tmp / "xt-cpu" / f"job-{supervisor.pid}.json"
            try:
                self.poll_until(lambda: (ready.exists() and ready.stat().st_size > 0) or supervisor.poll() is not None)
                leader, worker_pid = map(int, ready.read_text().split())
                self.assertTrue(lease.exists())
                supervisor.send_signal(signal.SIGTERM)
                self.poll_until(lambda: stopping.exists() or supervisor.poll() is not None)
                self.assertTrue(stopping.exists(), "tiến trình cháu phải nhận SIGTERM")
                self.poll_until(lambda: not cs.proc_stat(leader) and not cs.proc_stat(worker_pid))
                self.assertFalse(cs.proc_stat(leader), "shell đã thoát và được thu hồi")
                self.assertFalse(cs.proc_stat(worker_pid), "worker đã giao việc dọn cho hậu duệ")
                self.assertIsNone(supervisor.poll())
                self.assertTrue(lease.exists(), "cháu còn dọn dẹp thì chưa nhả lease")
            finally:
                release.touch()
                _, err = supervisor.communicate(timeout=120)
            self.assertEqual(supervisor.returncode, -signal.SIGTERM, err)
            self.assertFalse(lease.exists())

    def test_unwritable_cache_stops_managed_run(self):
        blocker = self.tmp / "file"
        blocker.write_text("", encoding="utf-8")
        env = {**self.env, "XDG_CACHE_HOME": str(blocker)}
        r = cli(
            "run",
            "--",
            sys.executable,
            "-c",
            "raise SystemExit(9)",
            env=env,
        )
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("khay CPU không dùng được", r.stderr)
        self.assertIn("XT_CPU_SHARE=off", r.stderr)
        self.assertEqual(cli("jobs", "--fallback", "auto", env=env).stdout, "1\n")

    def test_dead_pid_lock_expires(self):
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
        tray = self.tmp / "xt-cpu"
        tray.mkdir()
        stale = tray / f"job-{int(dead.stdout)}.json"
        stale.write_text(json.dumps({"pid": int(dead.stdout), "cpus": [2, 3]}), encoding="utf-8")
        sh = cs.shape({}, cores=cs.quota())
        r = cli("jobs", env=self.env)
        self.assertEqual(r.stdout, f"{cs.share(sh.usable, 1)}\n", r.stderr)
        self.assertFalse(stale.exists())

    @staticmethod
    def poll_until(done: Callable[[], bool]) -> None:
        for _ in range(1200):  # chống treo (~60 s), không phải trần tốc độ: điều kiện được kiểm ngay sau
            if done():
                return
            time.sleep(0.05)

    def test_waiting_job_runs_after_slot_frees(self):
        env = {**self.env, "XT_CPU_SLOTS": "1", "XT_CPU_HIGH": "9999"}
        go = self.tmp / "go"
        hold = f"import time\nfrom pathlib import Path\nwhile not Path({str(go)!r}).exists(): time.sleep(0.05)\n"
        first = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--", sys.executable, "-c", hold],
            env=env,
            stderr=subprocess.PIPE,
            text=True,
        )
        tray = self.tmp / "xt-cpu"
        self.poll_until(lambda: (tray / f"job-{first.pid}.json").exists() or first.poll() is not None)
        self.assertTrue((tray / f"job-{first.pid}.json").exists(), "việc 1 phải giữ chỗ duy nhất của khay")
        second = subprocess.Popen(
            [sys.executable, str(SCRIPT), "run", "--", sys.executable, "-c", "pass"],
            env=env,
            stderr=subprocess.PIPE,
            text=True,
        )
        waiting = tray / f"wait-{second.pid}.json"
        self.poll_until(lambda: waiting.exists() or second.poll() is not None)
        self.assertTrue(waiting.exists(), "việc 2 phải chờ khay khi việc 1 giữ chỗ duy nhất")
        self.assertIsNone(second.poll())
        go.touch()
        _, err1 = first.communicate(timeout=120)
        _, err2 = second.communicate(timeout=120)
        self.assertEqual((first.returncode, second.returncode), (0, 0), err1 + err2)
        self.assertIn("chờ khay: khay đầy (1/1 việc)", err2)
        self.assertEqual(list(tray.glob("*.json")), [tray / cs.reg.HEADER])  # header sổ ở lại; lease đã trả


FAIR = {"XT_CPU_POLICY": "fair"}


class FairPolicyTest(unittest.TestCase):
    """T-5242 (ADR-0121): `XT_CPU_POLICY=fair` — chia công bằng có mượn, thu hồi qua update/ack, ưu tiên có chặn, D-683."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.d = self.tmp / "tray"
        self.proc = self.tmp / "proc"
        self.proc.mkdir()
        self.sh = self.fair_shape("0")
        self.err = io.StringIO()
        self.enterContext(redirect_stderr(self.err))
        with cs.locked(self.d):
            cs.opened(self.d, self.proc)  # header sổ có trước lease giao thức 2

    @staticmethod
    def fair_shape(reserve: str, n: int = 20, slots: str = "5") -> cs.Shape:
        return cs.replace(cs.shape({"XT_CPU_RESERVE": reserve, "XT_CPU_SLOTS": slots}, ids=range(n)), fair=True)

    def lease(self, pid: int, session: str, jobs: int, cpus: list[int], tag: str = "a" * 16, **kw: object) -> Path:
        f = self.d / f"{cs.JOB}{pid}.json"
        data = {"pid": pid, "jobs": jobs, "cpus": cpus, "session": session, "nonce": tag, "protocol": 2, "epoch": 1}
        data.update(state=cs.reg.RUNNING, target=jobs, applied=jobs, borrowed=0, pending=None, want=jobs)
        f.write_text(json.dumps({**data, **kw}), encoding="utf-8")
        return f

    def read(self, f: Path) -> dict[str, object]:
        data: dict[str, object] = json.loads(f.read_text(encoding="utf-8"))
        return data

    def attempt(self, session: str, head: bool = False, requested: int | None = None) -> cs.Job | str:
        tags = {"session": session}
        return cs.attempt(self.d, self.sh, head, (0.85, 0.70), self.proc, lambda _n: None, requested, tags=tags)

    def own(self) -> dict[str, object]:
        return self.read(self.d / f"{cs.JOB}{os.getpid()}.json")

    def test_policy_switch_is_explicit(self):
        for raw, fair in (("", False), (" Baseline ", False), (" FAIR ", True)):
            with self.subTest(raw=raw):
                self.assertEqual(cs.fair_policy({cs.POLICY: raw}), fair)
        self.assertFalse(cs.fair_policy({}))
        with self.assertRaisesRegex(ValueError, "XT_CPU_POLICY không hợp lệ"):
            cs.fair_policy({cs.POLICY: "serialized"})

    def test_machines_below_six_cpus_are_not_coordinated(self):
        # D-683: `fair` dưới 6 CPU hiệu dụng → khay tắt; `baseline` vẫn điều phối mọi cỡ máy.
        rows = [
            (FAIR, None, True),
            (FAIR, Fraction(6), True),
            (FAIR, Fraction(11, 2), False),  # quota 5,5 → 5 CPU
            ({}, Fraction(4), True),
            ({cs.POLICY: "x"}, Fraction(4), True),  # cấu hình hỏng: `run` báo lỗi, không âm thầm chạy ngoài khay
        ]
        for env, limit, managed in rows:
            with self.subTest(env=env, quota=limit), mock.patch.object(cs, "cpu_ids", return_value=list(range(20))):
                with mock.patch.object(cs, "quota", return_value=limit):
                    self.assertEqual(cs.probe(env), managed)
        with (
            mock.patch.object(cs, "cpu_ids", return_value=list(range(4))),
            mock.patch.object(cs, "plain", return_value=0) as plain,
            mock.patch.object(cs, "admit") as admit,
        ):
            self.assertEqual(cs.run(["true"], {**FAIR, "XDG_CACHE_HOME": str(self.tmp)}, False), 0)
            self.assertEqual(cs.jobs({**FAIR}, "7"), "7")
        plain.assert_called_once()
        admit.assert_not_called()

    def test_invalid_policy_stops_run_and_jobs_falls_back(self):
        env = {cs.POLICY: "greedy", "XDG_CACHE_HOME": str(self.tmp)}
        with mock.patch.object(cs, "admit") as admit:
            self.assertEqual(cs.run(["true"], env, False), 2)
        admit.assert_not_called()
        self.assertIn("XT_CPU_POLICY không hợp lệ", self.err.getvalue())
        self.assertEqual(cs.jobs(env, "9"), "1")

    def test_jobs_estimate_alone_is_whole_usable_in_fair_and_two_thirds_in_baseline(self):
        env = {"XDG_CACHE_HOME": str(self.tmp / "c")}
        with (
            mock.patch.object(cs, "cpu_ids", return_value=list(range(20))),
            mock.patch.object(cs, "quota", return_value=None),
        ):
            self.assertEqual(cs.jobs({**env, **FAIR}, "1"), "17")  # usable = 20 − ceil(20/8)
            self.assertEqual(cs.jobs(env, "1"), str(cs.share(17, 1)))  # baseline giữ ceil(2u/3) = 12

    def test_lone_job_borrows_everything_then_returns_on_second_session(self):
        # SPEC §3 (T-5242): A một mình dùng 20; B READY → target 10/10; applied của B chỉ tăng sau ack giảm của A.
        got = self.attempt("A")
        self.assertEqual(got, cs.Job(tuple(range(20)), 20))
        mine = self.own()
        # Một mình: phần trên nửa usable là phần sẽ trả khi phiên thứ hai tới — công bố là mượn trước khi dùng.
        self.assertEqual((mine["want"], mine["borrowed"], mine["target"]), (20, 10, 20))
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
        held = self.read(a)
        self.assertEqual((held["target"], held["jobs"], held["borrowed"]), (10, 20, 0))  # phần trả giữ tới ack
        pending = held["pending"]
        assert isinstance(pending, dict)
        self.assertEqual(pending["target"], 10)
        self.assertIn("thu hồi phần mượn", self.err.getvalue())
        epoch = self.read(self.d / cs.reg.HEADER)["epoch"]
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")  # thử lại: không đề xuất lại, không đổi epoch
        self.assertEqual(self.read(self.d / cs.reg.HEADER)["epoch"], epoch)
        cs.ack(self.d, os.getppid(), "a" * 16, pending["epoch"], 10, self.proc)
        self.assertEqual(self.attempt("B"), cs.Job(tuple(range(10, 20)), 10))
        self.assertEqual(self.own()["borrowed"], 0)

    def test_eighteen_pool_splits_nine_nine(self):
        self.sh = self.fair_shape("2")
        self.assertEqual(self.sh.usable, 18)
        a = self.lease(os.getppid(), "A", 18, list(range(2, 20)))
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
        self.assertEqual(self.read(a)["target"], 9)

    def test_small_demand_leaves_rest_as_borrowed(self):
        self.lease(os.getppid(), "A", 2, [0, 1])
        self.assertEqual(self.attempt("B"), cs.Job(tuple(range(2, 20)), 18))
        self.assertEqual(self.own()["borrowed"], 8)  # vượt phần ngang quyền 10 → mượn

    def test_partial_grant_and_same_session_share_one_unit(self):
        a = self.lease(os.getppid(), "A", 14, list(range(14)))
        got = self.attempt("B")
        self.assertEqual(got, cs.Job(tuple(range(14, 20)), 6))  # nhận phần trống ngay, A hạ dần về 10
        self.assertEqual(self.read(a)["target"], 10)
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        self.lease(1, "A", 4, [14, 15, 16, 17], tag="b" * 16)  # chuỗi thứ hai của A: chung phần của phiên
        self.assertEqual(self.attempt("A", requested=4), cs.Job((18, 19), 2))

    def test_head_priority_is_bounded_by_fair_share(self):
        self.lease(os.getppid(), "H", 10, list(range(10)))
        self.d.joinpath(f"{cs.WAIT}1.json").write_text(json.dumps({"pid": 1, "head": True, "session": "H"}))
        self.assertIsInstance(self.attempt("B"), cs.Job)  # phiên đầu hàng đã đủ phần: không chặn phiên thường
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        self.d.joinpath(f"{cs.WAIT}1.json").write_text(json.dumps({"pid": 1, "head": True, "session": "Z"}))
        self.assertEqual(self.attempt("B"), "nhường việc của PR đầu hàng đang chờ")
        baseline = cs.replace(self.sh, fair=False)
        self.d.joinpath(f"{cs.WAIT}1.json").write_text(json.dumps({"pid": 1, "head": True, "session": "H"}))
        got = cs.attempt(self.d, baseline, False, (0.85, 0.70), self.proc, lambda _n: None, tags={"session": "B"})
        self.assertEqual(got, "nhường việc của PR đầu hàng đang chờ")  # baseline giữ nguyên

    def test_full_tray_does_not_reclaim(self):
        self.sh = self.fair_shape("0", slots="1")
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        self.assertEqual(self.attempt("B"), "khay đầy (1/1 việc)")
        self.assertEqual((self.read(a)["target"], self.read(a)["pending"]), (20, None))

    def test_closed_load_gate_still_reclaims_but_grants_nothing(self):
        # ADR-0121 mục 4, SPEC §2.5 mục 7: cổng tải đóng (áp lực 1.0) không biến phần mượn thành quyền giữ.
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        got = cs.attempt(self.d, self.sh, False, (0.85, 0.70), self.proc, lambda _n: 1.0, tags={"session": "B"})
        self.assertEqual(got, "áp lực CPU 100% (nhận lại khi dưới 70%)")
        held = self.read(a)
        pending = held["pending"]
        assert isinstance(pending, dict)
        self.assertEqual((held["target"], held["jobs"], pending["target"]), (10, 20, 10))  # chỉ hạ target, chờ ack
        self.assertFalse((self.d / f"{cs.JOB}{os.getpid()}.json").exists())  # không cấp thêm
        self.assertTrue((self.d / f"{cs.WAIT}{os.getpid()}.json").exists())

    def test_contending_excludes_yield_and_full_tray_only(self):
        rows = [  # (active, slots, head, head_waiting) → được hạ target phiên khác?
            ((1, 4, False, False), True),
            ((4, 4, False, False), False),
            ((4, 4, True, False), True),  # PR đầu hàng có suất thêm
            ((1, 4, False, True), False),  # nhường PR đầu hàng
            ((1, 4, True, True), True),
        ]
        for (active, slots, head, waiting), want in rows:
            with self.subTest(active=active, head=head, waiting=waiting):
                self.assertEqual(cs.contending(cs.Seen(active, slots, head, waiting, 1.0, True)), want)

    def test_only_single_live_protocol_two_leases_are_lowered(self):
        cases = {
            "giao thức 1": {"nonce": None},
            "RECOVERY": {"state": cs.reg.RECOVERY},
            "target hỏng": {"target": "x"},
            "applied hỏng": {"applied": "x"},
        }
        for label, extra in cases.items():
            with self.subTest(label):
                a = self.lease(os.getppid(), "A", 20, list(range(20)), **extra)
                if extra.get("nonce", "") is None:
                    data = self.read(a)
                    del data["nonce"]
                    a.write_text(json.dumps(data), encoding="utf-8")
                epoch = self.read(self.d / cs.reg.HEADER)["epoch"]
                self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
                self.assertEqual(self.read(a).get("pending"), None)
                self.assertEqual(self.read(self.d / cs.reg.HEADER)["epoch"], epoch)  # không ghi gì thì không đổi epoch
        a = self.lease(os.getppid(), "A", 12, list(range(12)))
        self.lease(1, "A", 8, list(range(12, 20)), tag="b" * 16)
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
        self.assertEqual(self.read(a)["target"], 12)  # phiên nhiều lease: không hạ (chưa biết chia trong phiên)

    def test_lease_without_want_counts_what_it_holds(self):
        a = self.lease(os.getppid(), "A", 4, [0, 1, 2, 3])
        data = self.read(a)
        del data["want"]
        a.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.attempt("B"), cs.Job(tuple(range(4, 20)), 16))

    def test_checkpoint_acks_reclaim_then_regrows_when_other_session_leaves(self):
        # T-5243, nợ ADR-0121: workload ack phần trả ở điểm dừng; phiên kia bỏ đi thì target nâng lại.
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
        mark = cs.released(self.d)
        got = cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)
        self.assertEqual((got["jobs"], got["applied"], got["target"], got["pending"]), (10, 10, 10, None))
        self.assertNotEqual(cs.released(self.d), mark)  # waiter dậy ngay
        self.assertEqual(self.attempt("B"), cs.Job(tuple(range(10, 20)), 10))
        epoch = self.read(self.d / cs.reg.HEADER)["epoch"]
        same = cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)
        self.assertEqual(
            (same["jobs"], self.read(self.d / cs.reg.HEADER)["epoch"]), (10, epoch)
        )  # B còn giữ: giữ nguyên
        (self.d / f"{cs.JOB}{os.getpid()}.json").unlink()
        back = cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)
        self.assertEqual((back["jobs"], back["target"], back["applied"], back["pending"]), (20, 20, 20, None))
        self.assertEqual((back["cpus"], back["borrowed"]), (list(range(20)), 10))
        self.assertEqual(self.read(a)["jobs"], 20)

    def test_checkpoint_grows_only_into_free_room_and_cpus(self):
        self.lease(os.getppid(), "A", 10, list(range(10)), want=20)
        self.lease(1, "B", 6, list(range(10, 16)), tag="b" * 16)
        got = cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)
        self.assertEqual((got["jobs"], got["cpus"], got["borrowed"]), (14, [*range(10), 16, 17, 18, 19], 4))
        with self.assertRaisesRegex(cs.reg.Refused, "không có lease sống"):
            cs.checkpoint(self.d, self.sh, os.getppid(), "c" * 16, self.proc)  # dấu khác
        with self.assertRaisesRegex(cs.reg.Refused, "không có lease sống"):
            cs.checkpoint(self.d, self.sh, 424242, "a" * 16, self.proc)

    def test_pin_and_leader_checks(self):
        cpus = [0, 1]
        with mock.patch.object(cs.os, "sched_setaffinity", create=True) as setaff:
            self.assertTrue(cs.pin(7, cpus))
            setaff.assert_called_once_with(7, cpus)
            self.assertFalse(cs.pin(7, []))
            setaff.side_effect = OSError
            self.assertFalse(cs.pin(7, cpus))
        with mock.patch.object(cs.os, "sched_setaffinity", None, create=True):
            self.assertFalse(cs.pin(7, cpus))
        # cây giả: tiến trình này → 500 (lệnh của lease, cha trực tiếp) → 400 (chủ lease) → 1
        for pid, parent in ((500, 400), (400, 1), (999, 400)):
            (self.proc / str(pid)).mkdir()
            (self.proc / str(pid) / "stat").write_text(f"{pid} (x) S {parent} 0 0", encoding="utf-8")
        with mock.patch.object(cs.os, "getppid", return_value=500):
            self.assertTrue(cs.leader({"pid": 400}, 500, self.proc))
            self.assertFalse(cs.leader({"pid": 300}, 500, self.proc))  # không phải con trực tiếp của chủ lease
            self.assertFalse(cs.leader({"pid": 400}, 999, self.proc))  # con của chủ nhưng không phải cha trực tiếp

    def test_checkpoint_growth_respects_ram_budget(self):
        # Review #985 🔴: nâng target không vượt trần RAM admission (MiB/worker ghi trên lease, ADR-0113, SPEC §2.3).
        a = self.lease(os.getppid(), "A", 5, list(range(5)), want=20, memory_per_worker_mib=2048, memory_mib=10240)
        rows = [(10 * 1024 * 1024, 5), (None, 5), (16 * 1024 * 1024, 8)]  # MemAvailable 10 GiB, không đo được, 16 GiB
        for kib, jobs in rows:
            with self.subTest(kib=kib), mock.patch.object(cs, "memory_kib", return_value=kib):
                got = cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc, reserve=0)
                self.assertEqual(got["jobs"], jobs)
                self.assertLessEqual(got["memory_mib"], (kib or 10 * 1024 * 1024) // 1024)
        self.assertEqual(self.read(a)["memory_mib"], 16384)
        b = self.lease(1, "B", 2, [18, 19], tag="b" * 16, want=2)  # lease không bật ước lượng RAM: không giới hạn
        self.assertEqual(cs.ram_room([self.read(b)], self.read(b), 0, self.proc), None)

    def test_checkpoint_does_not_grow_back_while_someone_waits(self):
        # Review #985 🟠: phần vừa thu hồi cho người chờ không bị lấy lại (A 20 → 10 → 20 dao động).
        self.lease(os.getppid(), "A", 20, list(range(20)))
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")  # B chờ, A bị hạ target 10
        self.assertEqual(cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)["jobs"], 10)
        self.assertEqual(cs.checkpoint(self.d, self.sh, os.getppid(), "a" * 16, self.proc)["jobs"], 10)
        self.assertEqual(self.attempt("B"), cs.Job(tuple(range(10, 20)), 10))

    def test_manifest_and_profile(self):
        path = self.tmp / "manifest.jsonl"
        cs.note({}, "lease", pid=1)
        cs.note({cs.MANIFEST: str(self.tmp)}, "lease", pid=1)  # không ghi được: bỏ qua
        cs.note({cs.MANIFEST: str(path)}, "lease", pid=1, launcher="dev-task.sh:gate")
        cs.note({cs.MANIFEST: str(path)}, "release", pid=1, state=cs.reg.RELEASED)
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["event"], r["pid"]) for r in rows], [("lease", 1), ("release", 1)])
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.chmod(0o644)  # tệp có sẵn quyền rộng (umask cũ) → siết về 0600 trước khi ghi
        cs.note({cs.MANIFEST: str(path)}, "checkpoint", pid=1)
        self.assertEqual((path.stat().st_mode & 0o777, len(path.read_text(encoding="utf-8").splitlines())), (0o600, 3))
        with mock.patch.object(cs.os, "getuid", return_value=os.getuid() + 1):  # tệp không thuộc user → không ghi
            cs.note({cs.MANIFEST: str(path)}, "checkpoint", pid=1)
        fifo = self.tmp / "fifo"
        os.mkfifo(fifo)
        cs.note({cs.MANIFEST: str(fifo)}, "checkpoint", pid=1)  # FIFO không người đọc: ENXIO, không treo
        reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        try:
            cs.note({cs.MANIFEST: str(fifo)}, "checkpoint", pid=1)  # có người đọc: không phải tệp thường → không ghi
            self.assertEqual(os.read(reader, 1), b"")  # bên ghi đã đóng mà không ghi gì
        finally:
            os.close(reader)
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 3)
        env = cs.child_env({cs.LAUNCHER: "x", cs.CAPABILITY: "phase", "KEEP": "1"}, cs.Job((0,), 1, tag="a" * 16))
        self.assertEqual((cs.LAUNCHER in env, cs.CAPABILITY in env, env["KEEP"]), (False, False, "1"))
        good = {cs.LAUNCHER: " dev-task.sh:gate ", cs.CAPABILITY: "phase"}
        self.assertEqual(cs.profile(good), {"launcher": "dev-task.sh:gate", "capability": "phase"})
        bad = {cs.LAUNCHER: "a b", cs.CAPABILITY: "turbo"}
        self.assertEqual(cs.profile(bad), {"launcher": "unknown", "capability": "unknown"})

    def adapt_env(self, **extra: str) -> dict[str, str]:
        path = str(self.tmp / "m.jsonl")
        return {**FAIR, "XT_CPU_RESERVE": "0", "XT_CPU_SLOTS": "5", "XT_JOBS": "20", cs.MANIFEST: path, **extra}

    def adapt(
        self, env: dict[str, str], entry: dict[str, object] | None, is_leader: bool = True, affinity: int = 20
    ) -> str:
        with (
            mock.patch.object(cs, "cpu_ids", return_value=list(range(affinity))),
            mock.patch.object(cs, "quota", return_value=None),
            mock.patch.object(cs, "tray_dir", return_value=self.d),
            mock.patch.object(cs, "owned", return_value=entry),
            mock.patch.object(cs, "leader", return_value=is_leader),
            mock.patch.object(cs, "pin", return_value=True) as pinned,
        ):
            got = cs.adapt(env, "test", "xt_jobs", 4242)
        self.pinned = pinned.call_args_list
        return got

    def test_adapt_applies_only_in_fair_for_the_leases_own_command(self):
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        self.assertEqual(self.attempt("B"), "hết ngân sách CPU")
        entry = self.read(a)
        self.assertEqual(self.adapt(self.adapt_env(XT_CPU_SHARE="off"), entry), "20")  # khay tắt
        self.assertEqual(self.adapt(self.adapt_env(), None), "20")  # không xác minh được lease
        self.assertEqual(self.adapt(self.adapt_env(), {**entry, "nonce": None}), "20")  # giao thức 1
        self.assertEqual(self.adapt(self.adapt_env(), entry, is_leader=False), "20")  # hậu duệ lồng
        self.assertEqual(self.adapt(self.adapt_env(XT_CPU_POLICY="baseline"), entry), "20")  # baseline: giữ
        pending = self.read(a)["pending"]
        assert isinstance(pending, dict)
        self.assertEqual(pending["target"], 10)
        self.assertEqual(self.adapt(self.adapt_env(), entry), "10")
        self.assertEqual(self.pinned, [mock.call(4242, list(range(10)))])
        rows = [json.loads(x) for x in (self.tmp / "m.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [(r["phase"], r["jobs"], r["pinned"]) for r in rows], [("test", 20, False), ("test", 10, True)]
        )
        self.assertEqual(self.adapt(self.adapt_env(), {**entry, "nonce": "f" * 16}), "20")  # sổ từ chối
        self.assertIn("điểm dừng không áp được", self.err.getvalue())

    def test_adapt_uses_domain_cpus_of_the_lease_not_pinned_affinity(self):
        # Review #985 (lỗi CI): lệnh của lease bị ghim vào 5 CPU của nó; `adapt` vẫn ack/ghi checkpoint và nâng lại
        # được vì tập CPU của miền lấy từ lease (`domain_cpus`), không từ affinity (trước: probe coi là máy < 6 CPU).
        a = self.lease(os.getppid(), "A", 10, list(range(10)), want=20, domain_cpus=list(range(20)))
        self.lease(1, "B", 10, list(range(10, 20)), tag="b" * 16)
        self.assertEqual(self.attempt("C"), "hết ngân sách CPU")  # C tới: A hạ về phần công bằng
        (self.d / f"{cs.WAIT}{os.getpid()}.json").unlink()
        entry = self.read(a)
        self.assertEqual(self.adapt(self.adapt_env(XT_JOBS="10"), entry, affinity=5), str(self.read(a)["target"]))
        rows = [json.loads(x) for x in (self.tmp / "m.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(rows), 1)  # điểm dừng có ghi, dù affinity chỉ còn 5 CPU
        (self.d / f"{cs.JOB}1.json").unlink()  # B bỏ đi: nâng lại tới 20 trên CPU của miền
        self.assertEqual(self.adapt(self.adapt_env(), self.read(a), affinity=5), "20")
        for bad in (None, [], ["x"], [-1], "0-19"):
            with self.subTest(bad=bad):
                self.assertIsNone(cs.domain_cpus({"domain_cpus": bad}))

    def test_new_lease_records_domain_cpus(self):
        self.lease(os.getppid(), "A", 20, list(range(20)))
        got = cs.attempt(self.d, self.sh, False, (0.85, 0.70), self.proc, lambda _n: None, 1, tags={"session": "Z"})
        self.assertIsInstance(got, str)  # khay đầy: không ghi lease
        (self.d / f"{cs.JOB}{os.getppid()}.json").unlink()
        cs.attempt(self.d, self.sh, False, (0.85, 0.70), self.proc, lambda _n: None, 1, tags={"session": "Z"})
        self.assertEqual(self.own()["domain_cpus"], list(range(20)))  # lease mới ghi CPU của miền

    def test_checkpoint_cli_and_paths(self):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch.object(cs, "adapt", return_value="6") as adapt:
            self.assertEqual(cs.main(["checkpoint", "12", "test", "turbo"]), 0)
            self.assertEqual(cs.main(["checkpoint", "12", "lint", "phase"]), 0)
            for bad in (["12", "test"], ["x", "test", "phase"], ["12", "a b", "phase"]):
                self.assertEqual(cs.main(["checkpoint", *bad]), 2)
        self.assertEqual([c.args[1:] for c in adapt.call_args_list], [("test", "unknown", 12), ("lint", "phase", 12)])
        self.assertEqual(out.getvalue(), "6\n6\n")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cs.main(["paths"]), 0)
        rows = json.loads(out.getvalue())
        self.assertEqual({r["status"] for r in rows}, {cs.reg.MANAGED, cs.reg.BOUNDARY})
        self.assertTrue(all(r["note"] for r in rows))
        # Danh mục khớp mã: đúng các task dev-task.sh bọc khay (setup/bootstrap gồm cả), build không áp hồ sơ biên dịch.
        text = (ROOT / "scripts" / "dev-task.sh").read_text(encoding="utf-8")
        wrapped = re.search(r'^case "\$TASK" in ([a-z0-9|-]+)\) cpu_share_wrap', text, re.M)
        assert wrapped is not None
        self.assertEqual(wrapped[1].split("|"), cs.reg.WRAPPED_TASKS.split())
        opt_in = re.search(r'^case "\$TASK" in ([a-z|]+)\) if adapter_on; then cpu_share_wrap', text, re.M)
        assert opt_in is not None
        self.assertEqual(opt_in[1].split("|"), cs.reg.OPT_IN_TASKS.split())
        build = next(r for r in rows if r["path"].startswith("build"))
        self.assertEqual((build["adapter"], build["status"]), ("none", cs.reg.MANAGED))

    def test_baseline_ignores_fair_fields_and_never_reclaims(self):
        # SPEC §3 (T-5242): không đặt cờ opt-in thì hành vi bằng baseline.
        baseline = cs.replace(self.sh, fair=False)
        a = self.lease(os.getppid(), "A", 20, list(range(20)))
        got = cs.attempt(self.d, baseline, False, (0.85, 0.70), self.proc, lambda _n: None, tags={"session": "B"})
        self.assertEqual(got, "hết ngân sách CPU")
        self.assertEqual((self.read(a)["target"], self.read(a)["pending"]), (20, None))
        (self.d / f"{cs.WAIT}{os.getpid()}.json").unlink()
        a.unlink()
        self.assertEqual(cs.attempt(self.d, baseline, False, (0.85, 0.70), self.proc, lambda _n: None).jobs, 14)
        self.assertNotIn("want", self.own())


RECLAIMED = (
    "import json, os, sys, time\nfrom pathlib import Path\n"
    "f = Path(sys.argv[1]) / ('job-' + os.environ['XT_CPU_SHARE_ID'] + '.json')\n"
    "for _ in range(1200):\n    e = json.loads(f.read_text())\n    if e.get('pending'):\n        break\n"
    "    time.sleep(0.05)\n"
    "print(json.dumps({'jobs': os.environ.get('XT_JOBS'), 'target': e['target'], 'pending': e['pending']}))\n"
)
FAKE_PROBE = (  # argv: thư mục scripts, số CPU giả, áp lực giả (âm: đo thật), rồi đối số của xt_cpu_share
    "import sys\nsys.path.insert(0, sys.argv[1])\nimport xt_cpu_share as cs\n"
    "n, load = int(sys.argv[2]), float(sys.argv[3])\n"
    "cs.cpu_ids = lambda: list(range(n))\ncs.quota = lambda *_a: None\n"
    "if load >= 0:\n    cs.cpu_busy = cs.loadavg = cs.psi = lambda *_a: load\n"
    "sys.exit(cs.main(sys.argv[4:]))\n"
)


class FairConcurrencyTest(unittest.TestCase):
    """Tiến trình thật: phiên A một mình mượn cả `usable`; phiên B tới → A thấy cập nhật chờ ack về phần công bằng, B
    chạy khi A trả. Máy dưới 6 CPU (D-683): `fair` chạy như khay tắt."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tray = self.tmp / "xt-cpu"
        self.script = self.tmp / "reclaimed.py"
        self.script.write_text(RECLAIMED, encoding="utf-8")
        settings = {**FAIR, "XT_CPU_SLOTS": "4", "XT_CPU_RESERVE": "0", "XT_CPU_HIGH": "9999"}
        self.env = clean_env(XDG_CACHE_HOME=str(self.tmp), **settings)
        self.sh = cs.shape(settings, cores=cs.quota())

    SHOW = (sys.executable, "-c", "import os; print(os.environ.get('XT_JOBS'), os.environ.get('XT_CPU_SHARE_ID'))")

    def test_second_session_reclaims_borrowed_share(self):
        if self.sh.n < rp.MANAGED_MIN_CPU:
            r = cli("run", "--", *self.SHOW, env={**self.env, "XT_JOBS": "3"})
            self.assertEqual((r.returncode, r.stdout), (0, "3 None\n"), r.stderr)  # không lease, không ghi đè XT_JOBS
            return
        self.contend([str(SCRIPT)], self.env, self.sh.usable)

    def fake(self, n: int, load: float) -> list[str]:
        """Launcher giả lập probe (`n` CPU, áp lực `load`; âm = đo thật): CI máy nhỏ vẫn phủ đường có điều phối."""
        return [str(self.tmp / "fake.py"), str(ROOT / "scripts"), str(n), str(load)]

    def test_fake_probe_covers_coordinated_path_on_any_machine(self):
        (self.tmp / "fake.py").write_text(FAKE_PROBE, encoding="utf-8")
        with self.subTest("cổng mở"):
            self.contend(self.fake(8, -1), self.env, 8)
        with self.subTest("cổng tải đóng vẫn thu hồi"):
            loaded = {k: v for k, v in self.env.items() if k != "XT_CPU_HIGH"}
            self.contend(self.fake(8, 1.0), loaded, 8)
        with self.subTest("dưới 6 CPU không điều phối"):
            r = subprocess.run(
                [sys.executable, *self.fake(4, -1), "run", "--", *self.SHOW],
                capture_output=True,
                text=True,
                env={**self.env, "XT_JOBS": "3"},
                timeout=120,
            )
            self.assertEqual((r.returncode, r.stdout), (0, "3 None\n"), r.stderr)

    def contend(self, launcher: list[str], env: dict[str, str], u: int) -> None:
        """A một mình mượn cả `u`; B tới → A thấy cập nhật chờ ack về phần công bằng; B chạy một mình khi A trả."""
        a = subprocess.Popen(
            [sys.executable, *launcher, "run", "--", sys.executable, str(self.script), str(self.tray)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**env, "XT_RESOURCE_SESSION": "A"},
        )
        LiveCliTest.poll_until(lambda: (self.tray / f"job-{a.pid}.json").exists() or a.poll() is not None)
        b = subprocess.run(
            [sys.executable, *launcher, "run", "--", *self.SHOW],
            capture_output=True,
            text=True,
            env={**env, "XT_RESOURCE_SESSION": "B"},
            timeout=120,
        )
        out, err = a.communicate(timeout=120)
        self.assertEqual((a.returncode, b.returncode), (0, 0), err + b.stderr)
        seen = json.loads(out)
        self.assertEqual(seen["jobs"], str(u))  # một mình: mượn cả usable
        self.assertEqual(seen["target"], rp.fair_split([u, u], u)[0])
        self.assertEqual(seen["pending"]["target"], seen["target"])
        self.assertTrue(b.stdout.startswith(f"{u} "), b.stdout)  # A đã trả: B một mình nhận cả usable
        self.assertIn("thu hồi phần mượn", b.stderr)
        self.assertEqual(list(self.tray.glob("job-*.json")), [])


GROUPED = (  # lệnh có cháu: ghi nhóm tiến trình và PID cháu, rồi chờ (người gọi hết giờ dừng cả nhóm)
    "import os, subprocess, sys, time\nfrom pathlib import Path\n"
    "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "Path(sys.argv[1]).write_text(f'{os.getpgid(0)} {kid.pid}')\ntime.sleep(60)\n"
)


class XtPathsTest(unittest.TestCase):
    """T-5245 (D-689): đường chạy của xt.py qua khay khi bật adapter — `run --same-group`, `xt_held`, `xt_threads`; báo
    lỗi rõ khi thiếu `xt_resource_policy.py`."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tray = self.tmp / "xt-cpu"
        self.manifest = self.tmp / "m.jsonl"
        self.env = clean_env(XDG_CACHE_HOME=str(self.tmp), XT_CPU_HIGH="9999")
        self.on = {**self.env, cs.MANIFEST: str(self.manifest)}
        self.err = io.StringIO()
        self.enterContext(redirect_stderr(self.err))

    def environ(self, env: dict[str, str]) -> None:
        self.enterContext(mock.patch.dict(os.environ, env, clear=True))

    def rows(self) -> list[dict[str, object]]:
        return [json.loads(x) for x in self.manifest.read_text(encoding="utf-8").splitlines()]

    def test_adapter_switch_matches_dev_task(self):
        for env, on in (({}, False), ({cs.POLICY: " Fair "}, True), ({cs.POLICY: "baseline"}, False), (FAIR, True)):
            with self.subTest(env=env):
                self.assertEqual(cs.adapter_on(env), on)
        self.assertTrue(cs.adapter_on({cs.MANIFEST: "/x"}))
        self.assertFalse(cs.adapter_on({cs.MANIFEST: ""}))

    def test_xt_argv_wraps_only_when_wanted(self):
        cmd = ["bash", "-c", "true"]
        self.environ(self.env)
        self.assertEqual(cs.xt_argv(cmd, "xt.gate"), cmd)  # mặc định baseline (D-688): như cũ
        self.environ(self.on)
        got = cs.xt_argv(cmd, "xt.gate")
        self.assertEqual(got[0], shutil.which("env"))
        self.assertEqual(got[1:3], [f"{cs.LAUNCHER}=xt.gate", f"{cs.CAPABILITY}=unknown"])
        self.assertEqual(got[-7:], [str(SCRIPT), "run", "--same-group", "--", *cmd])
        with mock.patch.object(cs, "probe", side_effect=cs.PolicyMissing("x")):
            self.assertEqual(cs.xt_argv(cmd, "xt.gate")[-6:-3], ["run", "--same-group", "--"])  # `run` báo lỗi rõ
        cases = (
            mock.patch.object(cs, "probe", return_value=False),
            mock.patch.object(cs.shutil, "which", return_value=None),
            mock.patch.object(cs, "__file__", str(self.tmp / "absent.py")),  # bản `.pyz`: module không phải tệp
        )
        for patch in cases:
            with self.subTest(patch=patch), patch:
                self.assertEqual(cs.xt_argv(cmd, "xt.gate"), cmd)
        os.environ["XT_CPU_SHARE_ID"] = "1"
        with mock.patch.object(cs, "owned", return_value={"pid": 1}):
            self.assertEqual(cs.xt_argv(cmd, "xt.gate"), cmd)  # đã ở trong lease của tổ tiên
        self.assertNotEqual(cs.xt_argv(cmd, "xt.gate"), cmd)  # dấu giả: xin khay như việc mới

    def test_same_group_keeps_caller_group_and_timeout_stops_tree(self):
        ready = self.tmp / "ready"
        self.environ(self.on)
        argv = cs.xt_argv([sys.executable, "-c", GROUPED, str(ready)], "xt.gate")
        with subprocess.Popen(argv, env=self.on, stderr=subprocess.PIPE, text=True, start_new_session=True) as p:
            LiveCliTest.poll_until(lambda: (ready.exists() and ready.stat().st_size > 0) or p.poll() is not None)
            group, kid = map(int, ready.read_text().split())
            self.assertEqual(group, p.pid)  # lệnh ở nhóm của người gọi, không tách nhóm riêng
            self.assertTrue((self.tray / f"job-{p.pid}.json").exists())
            os.killpg(p.pid, signal.SIGTERM)  # như `_stop_group` của xt.py khi hết giờ: một lần cho cả nhóm
            _, err = p.communicate(timeout=120)
        self.assertEqual(p.returncode, -signal.SIGTERM, err)
        # Đã thoát: biến mất, hoặc zombie chờ subreaper bên ngoài (khay của cổng đang chạy test) thu hồi.
        LiveCliTest.poll_until(lambda: cs.proc_stat(kid)[:1] in ([], ["Z"]))
        self.assertIn(cs.proc_stat(kid)[:1], ([], ["Z"]), "cháu cùng nhóm phải dừng theo")
        self.assertEqual(list(self.tray.glob("job-*.json")), [])  # khay chờ lệnh thoát rồi trả lease
        rows = self.rows()
        self.assertEqual([r["event"] for r in rows], ["lease", "release"])
        self.assertEqual((rows[0]["launcher"], rows[0]["capability"]), ("xt.gate", "unknown"))

    def test_same_group_cli_and_exit_codes(self):
        r = cli("run", "--same-group", "--", sys.executable, "-c", "raise SystemExit(7)", env=self.env)
        self.assertEqual(r.returncode, 7, r.stderr)
        r = cli("run", "--same-group", "--", "khong-co-lenh-nay-xt", env={**self.env, "XT_CPU_SHARE": "off"})
        self.assertEqual(r.returncode, 127, r.stderr)
        with mock.patch.object(cs, "run", return_value=0) as run:
            self.assertEqual(cs.main(["run", "--same-group", "--head", "--", "a"]), 0)
            self.assertEqual(cs.main(["run", "--", "a"]), 0)
        self.assertEqual([c.args[2:] for c in run.call_args_list], [(True, True), (False, False)])

    def test_spawn_without_relay_waits_for_group_signal(self):
        child = mock.Mock(pid=5)

        def wait() -> int:
            os.kill(os.getpid(), signal.SIGTERM)  # tới khi lệnh đã chạy: nó nhận qua nhóm, khay không gửi lại
            return -signal.SIGTERM

        child.wait.side_effect = wait
        with mock.patch.object(cs.subprocess, "Popen", return_value=child):
            self.assertEqual(cs.spawn(["x"], {}, relay=False), -signal.SIGTERM)
        child.send_signal.assert_not_called()
        early = mock.Mock(wait=mock.Mock(return_value=-signal.SIGINT))

        def popen(*_a: object, **_k: object) -> mock.Mock:
            os.kill(os.getpid(), signal.SIGINT)  # tới trước khi lệnh khởi động: không ai khác nhận, khay chuyển
            return early

        with mock.patch.object(cs.subprocess, "Popen", side_effect=popen):
            self.assertEqual(cs.spawn(["x"], {}, relay=False), -signal.SIGINT)
        early.send_signal.assert_called_once_with(signal.SIGINT)

    def test_concurrent_same_group_runs_see_each_other(self):
        waiter = self.tmp / "wait_for.py"
        waiter.write_text(WAIT_FOR, encoding="utf-8")
        env = {**self.env, "XT_CPU_SLOTS": "2", "XT_CPU_RESERVE": "0", "XT_JOBS": "1"}
        sh = cs.shape(env, cores=cs.quota())
        want = min(2, sh.usable)
        if want == 1:
            (self.tmp / "go").touch()
        procs = [
            subprocess.Popen(
                [sys.executable, str(SCRIPT), "run", "--same-group", "--", sys.executable, str(waiter)]
                + [str(self.tray), str(w), str(self.tmp / "go")],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
                start_new_session=True,
            )
            for w in (1, want)
        ]
        outs = [p.communicate(timeout=120) for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0], outs)
        self.assertEqual(max(json.loads(o)["seen"] for o, _ in outs), want)
        self.assertEqual(list(self.tray.glob("job-*.json")), [])

    def test_run_gate_shell_through_tray(self):
        import xt

        self.environ(self.on)
        code, out = xt.run_gate_shell('echo "jobs=$XT_JOBS id=${XT_CPU_SHARE_ID:+set}"', self.tmp, 120)
        self.assertEqual(code, 0, out)
        self.assertIn("id=set", out)
        self.assertIn("[xt-cpu]", out)  # khay ghi vào output của Gate (stderr gộp)
        self.assertEqual(self.rows()[0]["launcher"], "xt.gate")
        code, out = xt.run_gate_shell("sleep 60 & sleep 60; wait", self.tmp, 1)
        self.assertEqual(code, 124, out)
        self.assertIn("đã dừng cả nhóm tiến trình", out)
        self.assertEqual(list(self.tray.glob("job-*.json")), [])
        self.environ(self.env)
        self.assertEqual(xt.run_gate_shell("echo ${XT_CPU_SHARE_ID:-none}", self.tmp, 120), (0, "none\n"))

    def test_light_subcommands(self):
        ns = SimpleNamespace
        for args, is_light in (
            (ns(list=True, run_one=None), True),
            (ns(list=False, run_one=3), True),
            (ns(list=False, run_one=None), False),
            (ns(perf_cmd="compare"), True),
            (ns(perf_cmd="guard"), True),
            (ns(perf_cmd="sample"), False),
            (ns(perf_cmd="trial", trial_cmd="status"), True),
            (ns(perf_cmd="trial", trial_cmd="finish"), False),
            (ns(unit="u"), False),
        ):
            with self.subTest(args=args):
                self.assertEqual(cs.light(args), is_light)

    def held(self, fn: Callable[[object], int], args: object = None, cap: str = "xt_jobs") -> int:
        return cs.xt_held(fn, args or SimpleNamespace(), "xt.mutate", cap)

    def test_xt_held_leases_for_this_process_and_restores_env(self):
        limit = self.enterContext(mock.patch.object(cs, "limit"))
        # Phần lease cấp phụ thuộc cỡ máy (runner 4 CPU cấp 2, máy 20 CPU cấp 20): cố định pool để `XT_JOBS=3` là trần.
        self.enterContext(mock.patch.object(cs, "cpu_ids", return_value=list(range(20))))
        self.environ({**self.on, "XT_JOBS": "3"})
        seen: dict[str, object] = {}

        def body(_args: object) -> int:
            seen.update({k: os.environ.get(k) for k in cs.LEASE_KEYS})
            seen["lease"] = (self.tray / f"job-{os.getpid()}.json").exists()
            seen["threads"] = cs.xt_threads(None)
            return 7

        self.assertEqual(self.held(body), 7)
        self.assertEqual(seen["XT_JOBS"], "3")  # XT_JOBS của người dùng là trần yêu cầu
        self.assertEqual(seen["XT_CPU_SHARE_ID"], str(os.getpid()))
        self.assertTrue(str(seen[cs.reg.LEASE_ENV]).startswith(f"{os.getpid()}:"))
        self.assertEqual((seen["lease"], seen["threads"]), (True, 3))
        self.assertEqual(os.environ.get("XT_JOBS"), "3")  # môi trường trả lại như trước
        self.assertNotIn("XT_CPU_SHARE_ID", os.environ)
        self.assertNotIn(cs.reg.LEASE_ENV, os.environ)
        self.assertEqual(list(self.tray.glob("job-*.json")), [])
        limit.assert_called_once()
        rows = self.rows()
        self.assertEqual([r["event"] for r in rows], ["lease", "release"])
        self.assertEqual(
            (rows[0]["launcher"], rows[0]["capability"], rows[1]["state"]), ("xt.mutate", "xt_jobs", "RELEASED")
        )

    def test_xt_held_child_process_sees_lease_as_ancestor(self):
        self.enterContext(mock.patch.object(cs, "limit"))
        self.environ(self.on)
        probe = "import os; print(os.environ.get('XT_JOBS'))"

        def body(_args: object) -> int:
            r = cli("run", "--", sys.executable, "-c", probe, env=dict(os.environ))
            self.assertIn(f"job-{os.getpid()}.json", [f.name for f in self.tray.glob("job-*.json")])
            return int(r.stdout.strip() == os.environ["XT_JOBS"]) + 10 * len(list(self.tray.glob("job-*.json")))

        self.assertEqual(self.held(body), 11)  # lệnh con lồng: không xin lease thứ hai, nhận đúng XT_JOBS

    def test_xt_held_skips_and_failures(self):
        calls: list[object] = []

        def body(args: object) -> int:
            calls.append(args)
            return 5

        self.environ(self.env)
        self.assertEqual(self.held(body), 5)  # không bật adapter: chạy như cũ
        self.environ(self.on)
        self.assertEqual(self.held(body, SimpleNamespace(list=True)), 5)  # lệnh nhẹ
        self.assertFalse(self.tray.exists())
        os.environ["XDG_CACHE_HOME"] = str(SCRIPT)  # khay hỏng: dừng trước khi chạy, mã 2 như `run`
        self.assertEqual(self.held(body), 2)
        self.assertIn("khay CPU không dùng được", self.err.getvalue())
        self.environ(self.on)
        with mock.patch.object(cs, "probe", side_effect=cs.PolicyMissing("thiếu xt_resource_policy.py")):
            self.assertEqual(self.held(body), 2)
        self.assertIn("PolicyMissing: thiếu xt_resource_policy.py", self.err.getvalue())
        self.assertEqual(len(calls), 2)

    def test_xt_held_nested_and_forged_id(self):
        limit = self.enterContext(mock.patch.object(cs, "limit"))
        self.environ({**self.on, "XT_CPU_SHARE_ID": "1", cs.reg.LEASE_ENV: "1:" + "0" * 16, "XT_JOBS": "2"})
        nested = cs.Job((), 2, nested=True, owner=99, tag="a" * 16)
        with mock.patch.object(cs, "admit", return_value=nested) as admit:
            self.assertEqual(self.held(lambda _a: int(os.environ["XT_CPU_SHARE_ID"])), 99)
        self.assertNotIn("XT_CPU_SHARE_ID", admit.call_args.args[0])  # dấu giả bị bỏ trước khi xin khay
        self.assertIn("không trỏ lease sống của tổ tiên", self.err.getvalue())
        limit.assert_not_called()
        self.assertEqual(os.environ["XT_CPU_SHARE_ID"], "1")
        self.assertEqual([r["event"] for r in self.rows()], ["lease"])  # lease của cha: không trả thay

    def test_fit_sets_worker_count_for_xt_jobs(self):
        self.assertEqual(cs.fit(SimpleNamespace(jobs=8), "unknown").jobs, 8)  # capability khác: giữ nguyên
        self.assertFalse(hasattr(cs.fit(SimpleNamespace(), "xt_jobs"), "jobs"))
        self.enterContext(mock.patch.object(cs, "limit"))
        self.environ({**self.on, "XT_JOBS": "2"})
        self.assertEqual(self.held(lambda a: a.jobs, SimpleNamespace(jobs=9)), 2)  # trong lease: grant chặn --jobs
        self.assertEqual(self.rows()[0]["launcher"], "xt.mutate")
        got = cs.xt_held(lambda a: 0, SimpleNamespace(perf_cmd="sample"), "xt.perf")
        self.assertEqual((got, self.rows()[2]["launcher"]), (0, "xt.perf.sample"))

    def test_baseline_mutate_guard_keeps_cpu_count_and_never_touches_tray(self):
        # D-688 (review #990): không fair/manifest → `xt_held` gọi thẳng lệnh, không `fit`, không khay; `--jobs` mặc định
        # rơi về `args.jobs or os.cpu_count()` của xt.py như trước T-5245.
        self.enterContext(mock.patch.object(cs, "locked", side_effect=AssertionError("không được lấy khoá khay")))
        for extra in ({}, {"XT_JOBS": "3"}, {cs.POLICY: "baseline"}):
            with self.subTest(extra=extra):
                self.environ({**self.env, **extra})
                args = SimpleNamespace(jobs=None, list=False, run_one=None)
                self.assertIsNone(self.held(lambda a: a.jobs, args))
                self.assertEqual(self.held(lambda a: a.jobs, SimpleNamespace(jobs=9, list=False, run_one=None)), 9)
        self.assertFalse(self.tray.exists())
        import xt

        mutate = xt.build_parser().parse_args(["mutate-guard"])
        self.assertIsNone(mutate.jobs)  # pool của xt.py: max(1, args.jobs or os.cpu_count() or 2)

    def test_xt_py_without_tray_module_runs_as_before(self):
        import xt

        self.assertIs(xt._sibling_imports("khong_co_module_nay", xt.NO_TRAY), xt.NO_TRAY)
        self.assertIsNone(xt._sibling_imports())
        self.assertEqual(xt.NO_TRAY.xt_argv(["a"], "xt.gate"), ["a"])
        self.assertEqual(xt.NO_TRAY.xt_held(lambda a: a.v, SimpleNamespace(v=4), "xt.mutate", "xt_jobs"), 4)
        self.assertIs(xt._sibling_imports("xt_cpu_share", xt.NO_TRAY), cs)

    def test_xt_threads_follows_grant(self):
        self.environ({**self.env, "XT_JOBS": "4"})
        for asked, want in ((None, 4), (8, 4), (2, 2), (0, 1)):
            with self.subTest(asked=asked):
                self.assertEqual(cs.xt_threads(asked), want)
        self.environ({**self.env, "XT_CPU_SHARE": "off"})
        self.assertEqual((cs.xt_threads(3), cs.xt_threads(0)), (3, 1))
        self.assertEqual(cs.xt_threads(None), len(cs.cpu_ids()))  # khay tắt: số CPU được phép chạy
        self.environ(self.env)
        with mock.patch.object(cs, "jobs", return_value="6") as jobs:
            self.assertEqual(cs.xt_threads(None), 6)  # phần khay ước lượng, không phải os.cpu_count()
        jobs.assert_called_once()

    def test_missing_policy_module_is_reported(self):
        fair = {**self.env, **FAIR}
        self.enterContext(mock.patch.dict(sys.modules, {"xt_resource_policy": None}))
        with self.assertRaisesRegex(cs.PolicyMissing, "xt_resource_policy.py"):
            cs.probe(fair)
        spawn = self.enterContext(mock.patch.object(cs, "spawn", return_value=0))
        self.assertEqual(cs.run(["true"], fair, False), 2)
        spawn.assert_not_called()
        self.assertEqual(cs.jobs(fair, "fb"), "fb")
        self.assertFalse(cs.resource_info(fair)["managed"])
        out = io.StringIO()
        with mock.patch.dict(os.environ, fair, clear=True), redirect_stdout(out):
            self.assertEqual(cs.main(["probe"]), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("XT_CPU_POLICY=baseline", self.err.getvalue())

    def test_install_without_policy_module_cli(self):
        lib = self.tmp / "lib"
        lib.mkdir()
        for name in ("xt_cpu_share.py", "xt_resource_registry.py"):
            shutil.copy(ROOT / "scripts" / name, lib / name)
        env = {**self.env, **FAIR}
        r = subprocess.run(
            [sys.executable, "-I", str(lib / "xt_cpu_share.py"), "probe"], capture_output=True, text=True, env=env
        )
        self.assertEqual((r.returncode, r.stdout), (2, ""), r.stderr)
        self.assertIn("cần xt_resource_policy.py", r.stderr)
        r = subprocess.run(
            [sys.executable, "-I", str(lib / "xt_cpu_share.py"), "probe"],
            capture_output=True,
            text=True,
            env={**env, cs.POLICY: "baseline"},
        )
        self.assertEqual(r.returncode, 0, r.stderr)  # baseline không cần module chính sách


if __name__ == "__main__":
    unittest.main()
