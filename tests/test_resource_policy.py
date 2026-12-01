"""T-5240 (RM2-02; SPEC-resource-budget §2.2–§2.3, §3): hàm chính sách thuần `scripts/xt_resource_policy.py`.

Mọi bảng "phép tính chính sách" của SPEC §2.3 là một ca (10/10, 9/9, 2/18, mượn 20, 6/8, 4/4/4, 12/6 worker); ca biên
T-5240 ở §3 (RAM unknown, cấu hình hỏng ở chế độ quản lý, C = 3,5, 2 mẫu, aging chặn backfill, không khả thi); validation
hồ sơ dạng JSON; bất biến tổng (CPU/RAM không vượt ngân sách) trên nhu cầu ngẫu nhiên có hạt cố định; gọi đồng thời từ
nhiều luồng cho cùng kết quả (hàm thuần, không trạng thái chung). Số trong test là phép tính, không phải số đo."""

from __future__ import annotations

import random
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import xt_resource_policy as rp

F = Fraction
BIG = 1 << 30


def budget(cpu: object, b_cpu: object = None, pool: int = BIG, total: int = BIG, **kw: object) -> rp.Budget:
    c = F(str(cpu))
    return rp.Budget(c, c if b_cpu is None else F(str(b_cpu)), pool, total, F(kw.pop("aging", 600)), **kw)


def demand(sid: str, useful: object = 100, **kw: object) -> rp.Demand:
    base: dict[str, object] = {
        "cpu_min": F(1),
        "cpu_useful": useful if useful == rp.UNKNOWN else F(str(useful)),
        "mem_fixed_mib": 0,
        "mem_per_worker_mib": 1,
        "mem_service_mib": 0,
        "samples": 5,
        "age_days": F(1),
        "error_ratio": F(0),
    }
    base.update(kw)
    return rp.Demand(sid, **base)


def cpus(alloc: rp.Allocation) -> list[Fraction]:
    return [g.cpu for g in alloc.grants]


class ResourcePolicyTest(unittest.TestCase):
    # --- SPEC §2.3: bảng phép tính chính sách ---------------------------------------------------------------------
    def test_spec_cpu_table(self) -> None:
        cases = [
            ("20 → 10/10", budget(20), [demand("a", 10), demand("b", 15)], [10, 10]),
            ("18 → 9/9", budget(20, 18), [demand("a", 12), demand("b", 12)], [9, 9]),
            ("2/18", budget(20), [demand("a", 2), demand("b", 25)], [2, 18]),
            ("6/8 bão hoà", budget(20), [demand("a", 6), demand("b", 8)], [6, 8]),
            ("12 → 4/4/4", budget(12), [demand("a"), demand("b"), demand("c")], [4, 4, 4]),
            ("weight 2:1", budget(30), [demand("a", weight=2), demand("b")], [20, 10]),
            ("phân số", budget(F(37, 2)), [demand("a"), demand("b")], [F(37, 4), F(37, 4)]),
        ]
        for name, b, ds, want in cases:
            with self.subTest(name):
                alloc = rp.allocate(b, ds)
                self.assertEqual(alloc.mode, rp.FAIR)
                self.assertEqual(cpus(alloc), [F(x) for x in want])
                self.assertTrue(all(rp.R_FAIR in g.reasons for g in alloc.grants))
        six = rp.allocate(budget(20), [demand("a", 6), demand("b", 8)])
        self.assertEqual(six.cpu_unused, 6)
        self.assertIn(rp.R_CAPPED, six.grants[0].reasons)
        self.assertNotIn(rp.R_CAPPED, rp.allocate(budget(20), [demand("a", 25)]).grants[0].reasons)

    def test_borrowed_only_when_others_registered(self) -> None:
        solo = rp.allocate(budget(20), [demand("a", 20)], idle_weight=1)
        self.assertEqual((solo.grants[0].cpu, solo.grants[0].borrowed_cpu), (20, 10))
        self.assertIn(rp.R_BORROWED, solo.grants[0].reasons)
        alone = rp.allocate(budget(20), [demand("a", 20)])
        self.assertEqual(alone.grants[0].borrowed_cpu, 0)
        self.assertNotIn(rp.R_BORROWED, alone.grants[0].reasons)

    def test_drf_18_cpu_18_gib_gives_12_6_workers(self) -> None:
        gib = 1024
        a = demand("a", 18, mem_per_worker_mib=gib // 2)
        b = demand("b", 18, mem_per_worker_mib=2 * gib)
        alloc = rp.allocate(budget(18, pool=18 * gib, total=18 * gib), [a, b])
        ga, gb = alloc.grants
        self.assertEqual((ga.workers, gb.workers), (12, 6))
        self.assertEqual((ga.mem_mib, gb.mem_mib), (6 * gib, 12 * gib))
        self.assertEqual((ga.dominant_share, gb.dominant_share), (F(2, 3), F(2, 3)))
        self.assertEqual((alloc.cpu_unused, alloc.ram_unused_mib), (0, 0))
        self.assertIn(rp.R_RAM_LIMITED, gb.reasons)
        self.assertNotIn(rp.R_RAM_LIMITED, ga.reasons)

    # --- SPEC §3: ca biên T-5240 ------------------------------------------------------------------------------------
    def test_ram_unknown_without_bound_needs_profile(self) -> None:
        unknown = demand("a", mem_per_worker_mib=rp.UNKNOWN)
        g = rp.allocate(budget(20), [unknown]).grants[0]
        self.assertEqual((g.cpu, g.workers, g.mem_mib), (0, 0, 0))
        self.assertIn(rp.R_NEEDS_PROFILE, g.reasons)
        bounded = rp.allocate(budget(20, ram_bound_per_worker_mib=300), [demand("a", 2, mem_per_worker_mib=rp.UNKNOWN)])
        self.assertEqual(bounded.grants[0].mem_mib, 600)
        for field in ("mem_fixed_mib", "mem_service_mib"):
            with self.subTest(field):
                b = budget(20, ram_bound_per_worker_mib=300)
                g = rp.allocate(b, [demand("a", **{field: rp.UNKNOWN})]).grants[0]
                self.assertIn(rp.R_NEEDS_PROFILE, g.reasons)

    def test_ram_env_validation(self) -> None:
        env = rp.RAM_ENV
        self.assertIsNone(rp.ram_bound_from_env({}, managed=True))
        self.assertIsNone(rp.ram_bound_from_env({env: "  "}, managed=True))
        self.assertEqual(rp.ram_bound_from_env({env: " 2048 "}, managed=True), 2048)
        for bad in ("abc", "0", "-1", "1.5", "١٢"):
            with self.subTest(bad):
                with self.assertRaisesRegex(rp.PolicyError, "không tắt kiểm RAM"):
                    rp.ram_bound_from_env({env: bad}, managed=True)
                self.assertIsNone(rp.ram_bound_from_env({env: bad}, managed=False))

    def test_fractional_capacity_serialized_full(self) -> None:
        for c in (F(1, 2), F(3, 2), F(7, 2), F(4)):
            with self.subTest(c=c):
                alloc = rp.allocate(budget(c), [demand("a", rp.UNKNOWN, cpu_min=rp.UNKNOWN)])
                self.assertEqual(alloc.mode, rp.SERIALIZED)
                self.assertEqual(alloc.grants[0].cpu, c)
                self.assertIn(rp.SERIALIZED, alloc.grants[0].reasons)
        self.assertEqual(rp.allocate(budget(F(9, 2)), [demand("a")]).mode, rp.FAIR)

    def test_few_samples_never_high_and_use_bound(self) -> None:
        self.assertEqual(rp.confidence(2, F(0), F(0)), "low")
        self.assertEqual(rp.confidence(5, F(14), F(1, 5)), "high")
        self.assertEqual(rp.confidence(5, F(15), F(0)), "medium")
        self.assertEqual(rp.confidence(5, F(1), F(1, 4)), "medium")
        self.assertEqual(rp.confidence(9, rp.UNKNOWN, F(0)), "medium")
        self.assertEqual(rp.confidence(9, F(1), rp.UNKNOWN), "medium")
        b = budget(20, ram_bound_per_worker_mib=400)
        low = rp.allocate(b, [demand("a", 1, mem_per_worker_mib=100, samples=2)]).grants[0]
        self.assertEqual((low.confidence, low.mem_mib), ("low", 400))
        self.assertIn(rp.R_LOW_CONFIDENCE, low.reasons)
        high = rp.allocate(b, [demand("a", 1, mem_per_worker_mib=100)]).grants[0]
        self.assertEqual((high.confidence, high.mem_mib), ("high", 100))
        unbounded = rp.allocate(budget(20), [demand("a", 1, mem_per_worker_mib=100, samples=0)]).grants[0]
        self.assertEqual((unbounded.mem_mib, unbounded.confidence), (100, "low"))

    def test_aged_large_job_blocks_backfill(self) -> None:
        held = demand("x", 8, mem_per_worker_mib=1500, workers_held=2)
        big = demand("big", 2, cpu_min=F(2), mem_per_worker_mib=3000, waited_seconds=F(900))
        small = demand("small", 1, mem_per_worker_mib=500, waited_seconds=F(5))
        b = budget(20, pool=4000, total=8000)
        alloc = rp.allocate(b, [held, big, small])
        gx, gbig, gsmall = alloc.grants
        self.assertEqual(gx.workers, 2)  # không nở RAM khi job lớn đang được bảo vệ
        self.assertEqual(gbig.reasons[-2:], (rp.R_RAM_WAIT, rp.R_PROTECTED))
        self.assertIn(rp.R_BACKFILL, gsmall.reasons)
        self.assertEqual(gsmall.cpu, 0)
        young = rp.allocate(b, [held, demand("big", 2, cpu_min=F(2), mem_per_worker_mib=3000), small])
        self.assertNotIn(rp.R_PROTECTED, young.grants[1].reasons)
        self.assertGreater(young.grants[2].cpu, 0)
        self.assertGreater(young.grants[0].workers, 0)

    def test_infeasible_reported_not_queued(self) -> None:
        b = budget(20, pool=1000, total=2000)
        ram = rp.allocate(b, [demand("a", mem_fixed_mib=1500, mem_per_worker_mib=600)]).grants[0]
        cpu = rp.allocate(b, [demand("b", 30, cpu_min=F(25))]).grants[0]
        for g in (ram, cpu):
            self.assertIn(rp.R_INFEASIBLE, g.reasons)
            self.assertEqual(g.cpu, 0)

    # --- admission, chế độ và lý do ---------------------------------------------------------------------------------
    def test_serialized_single_heavy_chain(self) -> None:
        alloc = rp.allocate(budget(4), [demand("a", waited_seconds=F(1)), demand("b", waited_seconds=F(9))])
        self.assertEqual(cpus(alloc), [0, 4])
        self.assertIn(rp.R_QUEUED, alloc.grants[0].reasons)
        aged = demand("n", waited_seconds=F(10_000))
        held = rp.allocate(budget(4), [aged, demand("r", workers_held=3)])
        self.assertEqual(cpus(held), [0, 4])
        self.assertEqual(held.grants[0].reasons[-1], rp.R_QUEUED)  # đang có chủ: chờ, không chặn ai

    def test_transition_drain_when_two_running(self) -> None:
        ds = [demand("a", workers_held=2), demand("b", workers_held=2), demand("c")]
        alloc = rp.allocate(budget(4), ds)
        self.assertEqual(alloc.mode, rp.DRAIN)
        self.assertEqual(cpus(alloc), [2, 2, 0])
        self.assertIn(rp.DRAIN, alloc.grants[2].reasons)

    def test_wait_reasons(self) -> None:
        cpu = rp.allocate(budget(10), [demand("a", cpu_min=F(6)), demand("b", cpu_min=F(6))])
        self.assertIn(rp.R_CPU_WAIT, cpu.grants[1].reasons)
        drain = rp.allocate(budget(10, pool=100, total=1000), [demand("a", mem_fixed_mib=200, workers_held=1)])
        self.assertIn(rp.R_DRAIN_REQUIRED, drain.grants[0].reasons)

    def test_useful_unknown_fallbacks(self) -> None:
        b = budget(20)
        u = rp.UNKNOWN
        cases = [
            (demand("a", u, cpu_max=F(3)), 3),
            (demand("a", u, workers_held=5), 5),
            (demand("a", u), 20),
            (demand("a", F(1, 2), cpu_min=u), F(1, 2)),
        ]
        for d, want in cases:
            with self.subTest(d=d):
                g = rp.allocate(b, [d]).grants[0]
                self.assertEqual(g.cpu, want)
        self.assertIn(rp.R_USEFUL_UNKNOWN, rp.allocate(b, [demand("a", u)]).grants[0].reasons)

    def test_fractional_worker_cpu(self) -> None:
        d = demand("a", 3, cpu_min=F(1, 2), cpu_per_worker=F(1, 2), mem_per_worker_mib=100)
        g = rp.allocate(budget(20, pool=250, total=1000), [d]).grants[0]
        self.assertEqual((g.workers, g.cpu, g.mem_mib), (2, 1, 200))
        self.assertIn(rp.R_RAM_LIMITED, g.reasons)

    def test_progressive_stops_on_cpu(self) -> None:
        ds = [demand("a", 6, mem_per_worker_mib=10), demand("b", 6, mem_per_worker_mib=10)]
        alloc = rp.allocate(budget(5, pool=95, total=95), ds)
        self.assertLessEqual(sum(cpus(alloc)), 5)
        self.assertLessEqual(sum(g.mem_mib for g in alloc.grants), 95)

    def test_water_fill(self) -> None:
        self.assertEqual(rp.water_fill([], F(5)), [])
        self.assertEqual(rp.water_fill([(F(2), F(5), 1), (F(3), F(5), 1)], F(5)), [2, 3])
        self.assertEqual(rp.water_fill([(F(1), F(2), 1), (F(1), F(9), 1)], F(7)), [2, 5])

    def test_invariants_on_random_demands(self) -> None:
        rng = random.Random(5240)
        for case in range(300):
            ds = [
                demand(
                    f"s{n}",
                    rng.choice([rp.UNKNOWN, rng.randint(2, 24)]),
                    cpu_min=F(rng.choice([1, 1, 2])) if rng.random() < 0.9 else rp.UNKNOWN,
                    cpu_per_worker=F(rng.choice([1, 2, 1]), rng.choice([1, 2])),
                    mem_fixed_mib=rng.randint(0, 2000),
                    mem_per_worker_mib=rng.randint(50, 3000),
                    weight=rng.randint(1, 3),
                    workers_held=rng.choice([0, 0, 0, 2]),
                    waited_seconds=F(rng.randint(0, 1200)),
                    samples=rng.randint(0, 8),
                )
                for n in range(rng.randint(0, 6))
            ]
            cpu = F(rng.randint(1, 48), rng.choice([1, 2]))
            pool = rng.randint(0, 40_000)
            b = budget(cpu, pool=pool, total=40_000, ram_bound_per_worker_mib=rng.choice([None, 1000]))
            with self.subTest(case=case):
                alloc = rp.allocate(b, ds)
                self.assertLessEqual(sum(cpus(alloc)), alloc.cpu_total)
                self.assertGreaterEqual(alloc.ram_unused_mib, 0)
                self.assertGreaterEqual(alloc.cpu_unused, 0)
                self.assertLessEqual(
                    sum(cpus(alloc)) + alloc.cpu_unused, alloc.cpu_total
                )  # phần giữ không tính là trống
                self.assertEqual([g.session_id for g in alloc.grants], [d.session_id for d in ds])
                heavy = [g for g in alloc.grants if g.cpu > 0]
                if alloc.mode == rp.SERIALIZED:
                    self.assertLessEqual(len(heavy), 1)
                self.assertEqual(rp.allocate(b, ds), alloc)

    def test_concurrent_calls_are_independent(self) -> None:
        b = budget(18, pool=18 * 1024, total=18 * 1024)
        ds = [demand("a", 18, mem_per_worker_mib=512), demand("b", 18, mem_per_worker_mib=2048)]
        want = rp.allocate(b, ds)
        with ThreadPoolExecutor(max_workers=8) as pool:
            got = list(pool.map(lambda _: rp.allocate(b, ds), range(32)))
        self.assertTrue(all(g == want for g in got))

    # --- validation -------------------------------------------------------------------------------------------------
    # --- AUD-HAR-630: chuỗi đang chạy không được nhận vẫn giữ chỗ ---------------------------------------------------
    def test_held_but_dropped_blocks_new_in_serialized(self) -> None:  # (a)
        a = demand("a", mem_fixed_mib=200, workers_held=1)
        alloc = rp.allocate(budget(4, pool=100, total=1000), [a, demand("b")])
        self.assertEqual(alloc.mode, rp.SERIALIZED)
        self.assertEqual(cpus(alloc), [0, 0])
        self.assertIn(rp.R_DRAIN_REQUIRED, alloc.grants[0].reasons)
        self.assertIn(rp.DRAIN, alloc.grants[1].reasons)

    def test_held_but_dropped_not_regranted_in_fair(self) -> None:  # (b)
        x = demand("x", 15, cpu_min=F(15), workers_held=1)
        a = demand("a", 10, cpu_min=F(10), mem_fixed_mib=300, mem_per_worker_mib=100, workers_held=2)
        alloc = rp.allocate(budget(20, pool=1000, total=2000), [x, a, demand("b", mem_per_worker_mib=100)])
        self.assertEqual(alloc.grants[1].cpu, 0)
        self.assertIn(rp.R_DRAIN_REQUIRED, alloc.grants[1].reasons)
        self.assertEqual(alloc.grants[2].cpu, 3)  # 20 − 15 − 2 CPU a còn giữ (không phải 5)
        self.assertLessEqual(alloc.grants[0].mem_mib + alloc.grants[2].mem_mib, 1000 - 500)  # RAM a giữ: 300 + 2 × 100

    def test_held_ram_pressure_uses_reduced_room(self) -> None:
        a = demand("a", mem_fixed_mib=100, mem_per_worker_mib=100, workers_held=1, cpu_min=F(30))
        alloc = rp.allocate(budget(20, pool=1000, total=1000), [a, demand("b", mem_per_worker_mib=50)])
        self.assertEqual(alloc.grants[1].mem_mib, 800)  # 1000 − (100 + 100) giữ → 16 worker × 50
        self.assertEqual(alloc.grants[1].cpu, 16)
        self.assertIn(rp.R_RAM_LIMITED, alloc.grants[1].reasons)

    def test_held_unprofiled_still_counts(self) -> None:  # (c)
        a = demand("a", mem_per_worker_mib=rp.UNKNOWN, mem_service_mib=rp.UNKNOWN, workers_held=2)
        alloc = rp.allocate(budget(4), [a, demand("b")])
        self.assertIn(rp.R_NEEDS_PROFILE, alloc.grants[0].reasons)
        self.assertEqual(cpus(alloc), [0, 0])  # serialized: còn giữ → chưa nhận mới
        self.assertIn(rp.DRAIN, alloc.grants[1].reasons)
        fair = rp.allocate(budget(20, ram_bound_per_worker_mib=100), [a, demand("b")])
        self.assertEqual(fair.grants[1].cpu, 18)  # 2 worker × 1 CPU của a bị trừ
        held_ok = rp.allocate(budget(4), [demand("a", workers_held=1), demand("b")])
        self.assertEqual(cpus(held_ok), [4, 0])  # chuỗi đang chạy được nhận: hành vi cũ giữ nguyên

    # --- AUD-HAR-631: CPU nén được ở serialized_full -----------------------------------------------------------------
    def test_serialized_squeezes_cpu_min_to_capacity(self) -> None:
        for c, low in ((F(1, 2), 1), (F(7, 2), 4)):
            with self.subTest(c=c):
                alloc = rp.allocate(budget(c), [demand("a", cpu_min=F(low))])
                self.assertEqual(cpus(alloc), [c])
                self.assertNotIn(rp.R_INFEASIBLE, alloc.grants[0].reasons)
        ram = rp.allocate(budget(F(1, 2), pool=10, total=10), [demand("a", cpu_min=F(1), mem_fixed_mib=11)])
        self.assertIn(rp.R_INFEASIBLE, ram.grants[0].reasons)
        fair = rp.allocate(budget(8, b_cpu=5), [demand("a", cpu_min=F(6))])
        self.assertIn(rp.R_INFEASIBLE, fair.grants[0].reasons)  # chế độ chia sẻ không nén

    # --- AUD-HAR-632 / 633 -------------------------------------------------------------------------------------------
    def test_ram_env_huge_digit_string(self) -> None:
        env = {rp.RAM_ENV: "9" * 5000}
        self.assertIsNone(rp.ram_bound_from_env(env, managed=False))
        with self.assertRaises(rp.PolicyError):
            rp.ram_bound_from_env(env, managed=True)

    def test_cpu_useful_clamped_by_cpu_max(self) -> None:
        alloc = rp.allocate(budget(20), [demand("a", 20, cpu_max=F(3))])
        self.assertEqual((alloc.grants[0].cpu, alloc.grants[0].workers), (3, 3))
        self.assertIn(rp.R_CAPPED, alloc.grants[0].reasons)

    def test_allocate_rejects_bad_call(self) -> None:
        with self.assertRaisesRegex(rp.PolicyError, "trùng session_id"):
            rp.allocate(budget(8), [demand("a"), demand("a")])
        with self.assertRaisesRegex(rp.PolicyError, "idle_weight"):
            rp.allocate(budget(8), [], idle_weight=-1)

    def test_budget_validation(self) -> None:
        bad = [
            dict(cpu="0"),
            dict(cpu="4", b_cpu="5"),
            dict(cpu="4", pool=-1),
            dict(cpu="4", pool=10, total=5),
            dict(cpu="4", total=0, pool=0),
            dict(cpu="4", aging=-1),
            dict(cpu="4", ram_bound_per_worker_mib=0),
        ]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(rp.PolicyError):
                budget(**kw)

    def test_demand_validation(self) -> None:
        bad = [
            dict(sid=" "),
            dict(cpu_min=F(0)),
            dict(cpu_useful=F(-1)),
            dict(cpu_max=F(0)),
            dict(cpu_per_worker=F(0)),
            dict(mem_per_worker_mib=0),
            dict(weight=0),
            dict(mem_fixed_mib=-1),
            dict(workers_held=-1),
            dict(age_days=F(-1)),
            dict(error_ratio=F(-1)),
            dict(cpu_min=F(5), useful=2),
        ]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(rp.PolicyError):
                demand(str(kw.pop("sid", "a")), kw.pop("useful", 10), **kw)

    def test_parse_demand(self) -> None:
        raw: dict[str, object] = {
            "session_id": "a",
            "cpu_min": "0.5",
            "cpu_useful": 3.5,
            "cpu_max": "unknown",
            "mem_fixed_mib": 100,
            "mem_per_worker_mib": "unknown",
            "mem_service_mib": 0,
        }
        d = rp.parse_demand(raw)
        self.assertEqual((d.cpu_min, d.cpu_useful, d.cpu_max), (F(1, 2), F(7, 2), rp.UNKNOWN))
        self.assertEqual((d.mem_per_worker_mib, d.weight, d.samples, d.age_days), (rp.UNKNOWN, 1, 0, rp.UNKNOWN))
        self.assertEqual(rp.parse_demand({**raw, "weight": 2, "age_days": 3}).weight, 2)
        bad: list[dict[str, object]] = [
            {k: v for k, v in raw.items() if k != "cpu_max"},
            {**raw, "session_id": None},
            {**raw, "cpu_min": None},
            {**raw, "cpu_min": True},
            {**raw, "cpu_min": "nan"},
            {**raw, "cpu_min": "1/0"},
            {**raw, "mem_fixed_mib": 1.5},
            {**raw, "weight": 1.5},
            {**raw, "weight": "unknown"},
            {**raw, "samples": -1},
        ]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(rp.PolicyError):
                rp.parse_demand(item)

    # --- audit delta 2026-12-01 ---------------------------------------------------------------------------------------
    def test_unused_excludes_held_by_running_chains(self) -> None:
        ds = [
            demand("x", cpu_min=F(15), workers_held=1, mem_per_worker_mib=1),
            demand("a", cpu_min=F(10), workers_held=2, mem_fixed_mib=300, mem_per_worker_mib=100),
        ]
        alloc = rp.allocate(budget(20, pool=1000, total=1000), ds)
        held_ram = 300 + 2 * 100  # chuỗi `a` không được nhận nhưng vẫn giữ 2 worker thật (2 CPU, 500 MiB)
        granted = sum(g.mem_mib for g in alloc.grants)
        self.assertEqual(sum(cpus(alloc)), 18)  # 20 − 2 CPU đang giữ
        self.assertEqual((alloc.cpu_unused, alloc.ram_unused_mib), (0, 1000 - granted - held_ram))
        free = rp.allocate(budget(20, pool=1000, total=1000), [demand("a", 4)])
        self.assertEqual(free.cpu_unused, 16)  # không chuỗi giữ: chỗ trống như cũ

    def test_cpu_min_above_cpu_max_rejected(self) -> None:
        with self.assertRaisesRegex(rp.PolicyError, "cpu_min ≤ cpu_max"):
            demand("a", 20, cpu_min=F(5), cpu_max=F(3))
        self.assertEqual(demand("a", 20, cpu_min=F(3), cpu_max=F(3)).cpu_max, 3)
        self.assertEqual(demand("a", 20, cpu_min=rp.UNKNOWN, cpu_max=F(3)).cpu_max, 3)
        self.assertEqual(demand("a", 20, cpu_min=F(5), cpu_max=rp.UNKNOWN).cpu_min, 5)

    def test_huge_numbers_rejected_as_policy_error(self) -> None:
        raw: dict[str, object] = {
            "session_id": "a",
            "cpu_min": 1,
            "cpu_useful": 2,
            "cpu_max": "unknown",
            "mem_fixed_mib": 0,
            "mem_per_worker_mib": 1,
            "mem_service_mib": 0,
        }
        huge: list[object] = ["1e10000000", "9" * 5000, 10**5000, "1/" + "9" * 5000, "1e-10000000", " 1_0 ", "inf"]
        for n, value in enumerate(huge):  # nhãn theo chỉ số: `repr`/`str` của số khổng lồ tự ném ValueError
            for key in ("cpu_min", "weight", "age_days"):
                with self.subTest(case=n, key=key), self.assertRaises(rp.PolicyError):
                    rp.parse_demand({**raw, key: value})
        self.assertEqual(rp.parse_demand({**raw, "cpu_min": " 1e2 ", "cpu_useful": "1e3"}).cpu_min, 100)
        with self.assertRaises(rp.PolicyError):
            rp.Demand("a", F(1), F(2), 0, 1, 0, workers_held=-(10**5000))  # thông báo không in giá trị


class FairSplitTest(unittest.TestCase):
    """T-5242 (ADR-0121): phần nguyên của `fair_shared` mà khay dùng; D-683 đặt ngưỡng điều phối ở 6 CPU."""

    def test_spec_examples_and_integer_remainder(self) -> None:
        cases = [
            ("20 → 10/10", [20, 20], 20, [10, 10]),
            ("18 → 9/9", [99, 99], 18, [9, 9]),
            ("2/18", [2, 25], 20, [2, 18]),
            ("6/8 bão hoà, không tạo worker vô ích", [6, 8], 20, [6, 8]),
            ("12 → 4/4/4", [12, 12, 12], 12, [4, 4, 4]),
            ("một mình dùng cả ngân sách", [20], 20, [20]),
            ("nhu cầu vượt ngân sách bị kẹp", [50], 17, [17]),
            ("17 lẻ: phần dư cho đơn vị vào trước", [20, 20], 17, [9, 8]),
            ("phần dư theo phần lẻ lớn nhất", [3, 20, 20], 12, [3, 5, 4]),
            ("rỗng", [], 20, []),
        ]
        for label, wants, total, want in cases:
            with self.subTest(label):
                self.assertEqual(rp.fair_split(wants, total), want)

    def test_never_exceeds_total_or_demand_and_is_work_conserving(self) -> None:
        rng = random.Random(5242)
        for _ in range(300):
            total = rng.randint(1, 64)
            wants = [rng.randint(1, 80) for _ in range(rng.randint(1, 6))]
            got = rp.fair_split(wants, total)
            self.assertLessEqual(sum(got), total)
            self.assertTrue(all(0 <= g <= min(w, total) for g, w in zip(got, wants, strict=True)), (wants, total))
            self.assertEqual(sum(got), min(total, sum(min(w, total) for w in wants)), (wants, total))
            # max-min: đơn vị chưa đủ nhu cầu lệch nhau tối đa 1 worker; đơn vị đã đủ không nhận hơn đơn vị chưa đủ.
            short = [g for g, w in zip(got, wants, strict=True) if g < w]
            full = [g for g, w in zip(got, wants, strict=True) if g >= w]
            low = min(short, default=max(got))
            self.assertLessEqual(max(short, default=low) - low, 1, (wants, total))
            self.assertTrue(all(g <= low + 1 for g in full), (wants, total))  # +1: phần dư làm tròn

    def test_managed_floor_is_six_cpus(self) -> None:
        self.assertEqual(rp.MANAGED_MIN_CPU, 6)  # D-683


if __name__ == "__main__":
    unittest.main()
