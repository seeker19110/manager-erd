"""Test T-1901: `plan_waves` (hàm thuần) và `xt.py plan waves` (chia task `[ ]` thành đợt song song)."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt

# Rút gọn từ PLAN-3.14-app.md (ID, sau/files, exec: deep) — nhúng cứng vì file thật được tick dần.
PLAN_314 = """
### Lát
- [ ] `T-1901` t (files: scripts/xt.py, tests/test_plan_waves.py) — Gate: `true`
- [ ] `T-1902` t (sau: T-1901; files: framework/11-autonomous-loop/orchestration-and-subagents.md, README.md, CHANGELOG.md) — Gate: `true`
- [ ] `T-1911` t (files: docs/specs/SPEC-app.md) — Gate: `true`
- [ ] `T-1912` t (sau: T-1911; files: scripts/xt_app/__init__.py, scripts/xt_app/server.py, tests/test_app_server.py) (exec: deep) — Gate: `true`
- [ ] `T-1913` t (sau: T-1912; files: scripts/xt.py, tests/test_app_cli.py) — Gate: `true`
- [ ] `T-1914` t (sau: T-1911; files: scripts/app/index.html, scripts/app/app.css, scripts/app/app.js, scripts/app/views/, tests/test_app_static.py) — Gate: `true`
- [ ] `T-1915` t (sau: T-1912; files: xt.yaml, tests/shard-weights.json) — Gate: `true`
- [ ] `T-1921` t (sau: T-1912; files: scripts/xt_app/api_overview.py, tests/test_app_overview.py) — Gate: `true`
- [ ] `T-1922` t (sau: T-1912; files: scripts/xt_app/api_catalog.py, tests/test_app_catalog.py) — Gate: `true`
- [ ] `T-1923` t (sau: T-1913, T-1914, T-1921; files: scripts/app/views/overview.js) — Gate: `true`
- [ ] `T-1924` t (sau: T-1913, T-1914, T-1922; files: scripts/app/views/catalog.js) — Gate: `true`
- [ ] `T-1931` t (sau: T-1912; files: scripts/xt_app/api_compose.py, tests/test_app_compose.py, scripts/xt.py) (exec: deep) — Gate: `true`
- [ ] `T-1932` t (sau: T-1913, T-1914, T-1931; files: scripts/app/views/compose.js) — Gate: `true`
- [ ] `T-1941` t (sau: T-1912; files: scripts/xt_app/api_blueprint.py, tests/test_app_blueprint.py) — Gate: `true`
- [ ] `T-1942` t (sau: T-1913, T-1914, T-1941; files: scripts/app/views/blueprint.js) — Gate: `true`
- [ ] `T-1951` t (sau: T-1901, T-1912; files: scripts/xt_app/api_plan.py, tests/test_app_plan.py) — Gate: `true`
- [ ] `T-1952` t (sau: T-1913, T-1914, T-1951; files: scripts/app/views/plan.js) — Gate: `true`
- [ ] `T-1961` t (sau: T-1912; files: scripts/xt_app/api_loop.py, tests/test_app_loop.py) — Gate: `true`
- [ ] `T-1962` t (sau: T-1913, T-1914, T-1961; files: scripts/app/views/loop.js) — Gate: `true`
- [ ] `T-1971` t (sau: T-1912; files: scripts/xt_app/api_pr.py, tests/test_app_pr.py) (exec: deep) — Gate: `true`
- [ ] `T-1972` t (sau: T-1913, T-1914, T-1971; files: scripts/app/views/pr.js) — Gate: `true`
- [ ] `T-1981` t (sau: T-1913, T-1914; files: scripts/install.py, tests/test_install.py, scripts/xt.py, tests/test_doctor.py) — Gate: `true`
- [ ] `T-1982` t (sau: T-1981, T-1923, T-1924, T-1932, T-1942, T-1952, T-1962, T-1972; files: README.md) — Gate: `true`
- [ ] `T-1991` t (files: research/) — Gate: `true`
- [ ] `T-1992` t (sau: T-1991, T-1982; files: tests_e2e/, requirements-e2e.txt, .github/workflows/ci.yml, scripts/app/vendor/, docs/ops/DEPENDENCIES.md, license-allow.json) (exec: deep) — Gate: `true`
- [ ] `T-1993` t (sau: T-1992; files: BLUEPRINT.md, BLUEPRINT-BACKLOG.md) — Gate: `true`
- [ ] `T-1996` t (sau: T-1993; files: VERSION, CHANGELOG.md, README.md, PROGRESS.md) — Gate: `true`
- [ ] `T-1997` t (sau: T-1996) — Gate: `true`
- [ ] `T-1998` t (sau: T-1997) — Gate: `true`
"""

EXPECTED_314 = [
    ["T-1901", "T-1911", "T-1991"],
    ["T-1902", "T-1912", "T-1914"],
    ["T-1913", "T-1915", "T-1921", "T-1922", "T-1941"],
    ["T-1931", "T-1951", "T-1961", "T-1971"],
    ["T-1923", "T-1924", "T-1932", "T-1942", "T-1952"],
    ["T-1962", "T-1972", "T-1981"],
    ["T-1982"],
    ["T-1992"],
    ["T-1993"],
    ["T-1996"],
    ["T-1997"],
    ["T-1998"],
]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def task(tid, state=" ", after=(), files=(), extra=""):
    """Một dòng task `[ ]`/`[x]`/`[~]` với ghi chú `sau:`/`files:`."""
    notes = []
    if after:
        notes.append("sau: " + ", ".join(after))
    if files:
        notes.append("files: " + ", ".join(files))
    return f"- [{state}] `{tid}` t{tid[-1]} ({'; '.join(notes)}){extra} — Gate: `true`"


class PlanWavesTest(unittest.TestCase):
    """`plan_waves` + CLI `plan waves`."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "p"
        self.base.mkdir()
        env = unittest.mock.patch.dict(
            os.environ, {"GIT_CEILING_DIRECTORIES": str(self.base.parent), "CLAUDE_PROJECT_DIR": str(self.base)}
        )
        env.start()
        self.addCleanup(env.stop)

    def waves(self, lines, deferred=None, mx=5):
        path = self.base / "plan.md"
        write(path, "\n".join(lines) + "\n")
        return xt.plan_waves(xt.parse_plan(path), deferred or {}, mx)

    @staticmethod
    def ids(out):
        return [[t["id"] for t in w["tasks"]] for w in out["waves"]]

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = xt.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def check_invariant(self, lines, deferred=None, mx=5):
        out = self.waves(lines, deferred, mx)
        got = sorted([t["id"] for w in out["waves"] for t in w["tasks"]] + [b["id"] for b in out["blocked"]])
        want = sorted(ln.split("`")[1] for ln in lines if ln.startswith("- [ ]"))
        self.assertEqual(got, want)  # mỗi task mở đúng một lần
        return out

    # (1) hàm thuần
    def test_empty_plan(self):
        """PLAN rỗng hoặc chỉ task đã đóng → không đợt, không chặn."""
        self.assertEqual(self.waves([]), {"waves": [], "blocked": []})
        self.assertEqual(self.waves([task("T-001", "x"), task("T-002", "~")]), {"waves": [], "blocked": []})

    def test_output_shape(self):
        """Mỗi task có đúng id/title/tier/topology/files; kết quả có đúng hai khoá."""
        out = self.waves([task("T-001", files=["a.py"], extra=" (exec: deep)")])
        self.assertEqual(set(out), {"waves", "blocked"})
        t = out["waves"][0]["tasks"][0]
        self.assertEqual((out["waves"][0]["wave"], t["id"], t["tier"], t["files"]), (1, "T-001", "deep", ["a.py"]))
        self.assertEqual(set(t), {"id", "title", "tier", "topology", "files"})
        self.assertEqual(t["topology"], "self")

    def test_disjoint_files_share_wave(self):
        """Files không giao → cùng đợt; giao (thư mục chứa file) → tách đợt khác nhóm."""
        out = self.check_invariant(
            [task("T-001", files=["a/x.py"]), task("T-002", files=["b.py"]), task("T-003", files=["a/"])]
        )
        self.assertEqual(self.ids(out), [["T-001", "T-002"], ["T-003"]])

    def test_first_fit_goes_to_earlier_group(self):
        """First-fit: task sau lấp nhóm đầu nếu hợp, dù đã có nhóm sau."""
        out = self.waves([task("T-001", files=["a"]), task("T-002", files=["a"]), task("T-003", files=["c"])])
        self.assertEqual(self.ids(out), [["T-001", "T-003"], ["T-002"]])

    def test_group_cap(self):
        """Nhóm đủ max_parallel → mở nhóm mới."""
        lines = [task(f"T-00{i}", files=[f"f{i}"]) for i in range(1, 5)]
        self.assertEqual(self.ids(self.check_invariant(lines, mx=3)), [["T-001", "T-002", "T-003"], ["T-004"]])
        self.assertEqual(len(self.waves(lines, mx=1)["waves"]), 4)

    def test_missing_files_stands_alone(self):
        """Task thiếu files đứng riêng; không ai vào nhóm đó, nó cũng không vào nhóm có files."""
        lines = [task("T-001"), task("T-002", files=["a"]), task("T-003"), task("T-004", files=["b"])]
        out = self.check_invariant(lines)
        self.assertEqual(self.ids(out), [["T-001"], ["T-002", "T-004"], ["T-003"]])

    def test_dependencies_levels(self):
        """Đợt theo tầng sau:; dependency đã đóng hoặc ngoài file không chặn."""
        lines = [
            task("T-001", "x", files=["a"]),
            task("T-002", after=["T-001", "T-777"], files=["b"]),
            task("T-003", after=["T-002"], files=["c"]),
            task("T-004", after=["T-002", "T-003"], files=["d"]),
            task("T-005", "~", files=["e"]),
            task("T-006", after=["T-005"], files=["f"]),
        ]
        out = self.check_invariant(lines)
        self.assertEqual(self.ids(out), [["T-002", "T-006"], ["T-003"], ["T-004"]])

    def test_critical_chain_fills_spare_slot(self):
        # Lịch theo tầng xếp T-003 sau hai việc độc lập, rồi còn hai tầng phải chờ.
        lines = [
            task("T-001", files=["a"]),
            task("T-002", files=["b"]),
            task("T-003", files=["c"]),
            task("T-004", after=["T-003"], files=["d"]),
            task("T-005", after=["T-004"], files=["e"]),
        ]
        self.assertEqual(
            self.ids(self.check_invariant(lines, mx=2)), [["T-003", "T-001"], ["T-004", "T-002"], ["T-005"]]
        )

    def test_falls_back_when_long_chain_order_adds_a_wave(self):
        lines = [
            task("T-001", files=["a"]),
            task("T-002", files=["c"]),
            task("T-003", files=["b"]),
            task("T-004", after=["T-002"], files=["a"]),
            task("T-005", files=["a"]),
            task("T-006", after=["T-003"], files=["a"]),
        ]
        self.assertEqual(
            self.ids(self.check_invariant(lines, mx=2)), [["T-001", "T-002"], ["T-003", "T-005"], ["T-004"], ["T-006"]]
        )

    def test_long_reverse_chain_has_one_wave_per_dependency(self):
        lines = [task("T-1000", files=["f"])]
        for i in range(1001, 2100):
            lines.append(task(f"T-{i}", after=[f"T-{i - 1}"], files=["f"]))
        self.assertEqual(self.ids(self.check_invariant(lines[::-1])), [[f"T-{i}"] for i in range(1000, 2100)])

    def test_handoff_batches_first_wave_context_and_blocked_tasks(self):
        path = self.base / "plan.md"
        write(
            path,
            "\n".join(
                [
                    task("T-004", after=["T-001"], files=["later"]),
                    task("T-001", files=["one"]),
                    task("T-002", files=["two"]),
                    task("T-003", files=["held"]),
                ]
            ),
        )
        xt.write_state({"active": True, "deferred": {"T-003": {"reason": "chờ"}}, "plan": "plan.md"}, self.base)
        rc, out, err = self.run_main("plan", "waves", "--handoff")
        self.assertEqual((rc, err), (0, ""))
        result = json.loads(out)
        self.assertEqual(result["wave_count"], 2)
        self.assertEqual(result["blocked"], [{"id": "T-003", "reason": "đã defer: chờ"}])
        self.assertEqual([p["task"] for p in result["tasks"]], ["T-001", "T-002"])
        for packet in result["tasks"]:
            rc, individual, err = self.run_main("context", "--task", packet["task"], "--json")
            self.assertEqual((rc, err), (0, ""))
            self.assertEqual(
                packet,
                {
                    **json.loads(individual),
                    # T-3851 (ADR-0075): hai task sẵn sàng `files:` không giao → song song mặc định, giao `executor`
                    "topology": "parallel",
                    "tier": "default",
                    "executor": "executor",
                    "escalated": False,
                    "default_failures": 0,
                    "wave": ["T-001", "T-002"],
                },
            )
        write(path, task("T-003", files=["held"]))
        self.assertEqual(json.loads(self.run_main("plan", "waves", "--handoff")[1])["tasks"], [])

    def test_handoff_requires_evidence_and_keeps_independent_work_ready(self):
        path = self.base / "plan.md"
        write(
            path,
            "\n".join(
                [
                    task("T-001", "x", files=["api"]),
                    task("T-002", after=["T-001"], files=["ui"]),
                    task("T-003", after=["T-002"], files=["e2e"]),
                    task("T-004", files=["docs"]),
                ]
            ),
        )
        self.assertEqual(self.run_main("loop", "init", "--plan", "plan.md")[0], 0)
        status = json.loads(self.run_main("loop", "status", "--json")[1])
        self.assertEqual((status["verdict"], status["task"]), ("verify", "T-001"))
        dispatch = ("plan", "waves", "--handoff")
        result = json.loads(self.run_main(*dispatch)[1])
        self.assertEqual([p["task"] for p in result["tasks"]], ["T-004"])
        self.assertEqual([b["id"] for b in result["blocked"]], ["T-001", "T-002", "T-003"])
        self.assertEqual(result["blocked"][0]["reason"], status["reason"])
        self.assertEqual(self.run_main("loop", "record", "--task", "T-001", "--", "true")[0], 0)
        ready = json.loads(self.run_main(*dispatch)[1])
        self.assertEqual([p["task"] for p in ready["tasks"]], ["T-002", "T-004"])
        self.assertEqual(ready["blocked"], [])

    def test_handoff_accepts_carried_evidence_and_isolates_explicit_plan(self):
        path = self.base / "plan.md"
        lines = "\n".join([task("T-001", "x", files=["api"]), task("T-002", after=["T-001"], files=["ui"])])
        write(path, lines)
        write(self.base / "other.md", lines)
        st = {"active": True, "plan": "plan.md", "started": "2026-03-01T00:00:00Z"}
        xt.write_state(st, self.base)
        write(
            xt.state_dir(self.base) / "evidence" / "T-001.json",
            json.dumps({"cmd": "true", "exit_code": 0, "finished": "2026-02-01T00:00:00Z"}),
        )
        dispatch = ("plan", "waves", "--handoff")
        self.assertEqual(json.loads(self.run_main(*dispatch)[1])["tasks"], [])
        xt.write_state({**st, "carried": ["T-001"]}, self.base)
        self.assertEqual([p["task"] for p in json.loads(self.run_main(*dispatch)[1])["tasks"]], ["T-002"])
        xt.write_state({**st, "deferred": {"T-002": {"reason": "chờ"}}}, self.base)
        standalone = json.loads(self.run_main(*dispatch, "--plan", "other.md")[1])
        self.assertEqual(standalone["blocked"], [])
        self.assertEqual([p["task"] for p in standalone["tasks"]], ["T-002"])

    def test_handoff_matches_executor_escalation_after_two_failed_gates(self):
        path = self.base / "plan.md"
        write(path, task("T-001", files=["a"], extra=" (topo: parallel)").replace("`true`", "`false`"))
        self.assertEqual(self.run_main("loop", "init", "--plan", "plan.md")[0], 0)
        for _ in range(2):
            self.assertEqual(
                self.run_main("loop", "record", "--task", "T-001", "--executor", "executor", "--", "false")[0], 1
            )
        status = json.loads(self.run_main("loop", "status", "--json")[1])
        packet = json.loads(self.run_main("plan", "waves", "--handoff")[1])["tasks"][0]
        self.assertEqual((status["tier"], status["executor"]), ("deep", "executor-deep"))
        for field in ("task", "topology", "tier", "executor", "escalated", "default_failures"):
            self.assertEqual(packet[field], status[field])

    def test_handoff_and_status_reject_the_same_unreadable_or_malformed_plan(self):
        path = self.base / "plan.md"
        predecessor = task("T-001", files=["api"])
        successor = task("T-002", after=["T-001"], files=["ui"])
        write(path, predecessor + "\n" + successor)
        self.assertEqual(self.run_main("loop", "init", "--plan", "plan.md")[0], 0)
        for content, verdict, reason in [
            ((predecessor.replace("`T-001`", "T-001") + "\n" + successor).encode(), "verify", "dòng 1"),
            (b"# PLAN\n", "blocked", "không có task"),
            (b"\xff", "blocked", "UTF-8"),
        ]:
            with self.subTest(reason=reason):
                path.write_bytes(content)
                status = json.loads(self.run_main("loop", "status", "--json")[1])
                self.assertEqual(status["verdict"], verdict)
                self.assertIn(reason, status["reason"])
                rc, out, err = self.run_main("plan", "waves", "--handoff")
                self.assertEqual((rc, out), (2, ""))
                self.assertIn(status["reason"], err)

        path.unlink()
        missing = json.loads(self.run_main("loop", "status", "--json")[1])
        self.assertEqual(missing["verdict"], "blocked")
        self.assertIn("không thấy PLAN", missing["reason"])
        self.assertEqual(self.run_main("plan", "waves", "--handoff")[:2], (2, ""))

    def test_handoff_refuses_ambiguous_or_locked_work(self):
        path = self.base / "plan.md"
        args = ("plan", "waves", "--handoff", "--plan", "plan.md")
        write(path, "\n".join([task("T-001", after=["T-001"], files=["a"]), task("T-001", "x", files=["b"])]))
        self.assertIn("ID task trùng", self.run_main(*args)[2])
        write(path, "Giai đoạn sản phẩm: 2 (C-001)\n" + task("T-001", files=["a"]))
        self.assertEqual(self.run_main("stage", "init")[0], 0)
        rc, out, err = self.run_main(*args)
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("đang mở giai đoạn 1", err)
        xt.write_state({"active": True, "blocked": True, "blocked_reason": "cần xác nhận"}, self.base)
        self.assertIn("cần xác nhận", self.run_main(*args)[2])
        write(xt.state_dir(self.base) / "state.json", "{")
        self.assertIn("state.json", self.run_main(*args)[2])

    def test_deferred_and_propagation(self):
        """Task defer bị chặn kèm lý do; task chờ nó bị chặn lan; dep chặn liệt kê đủ."""
        lines = [
            task("T-001", files=["a"]),
            task("T-002", files=["b"]),
            task("T-003", after=["T-001", "T-002"], files=["c"]),
            task("T-004", after=["T-003"], files=["d"]),
            task("T-005", files=["e"]),
        ]
        out = self.check_invariant(lines, {"T-001": {"reason": "cần khoá"}, "T-002": "chờ người"})
        self.assertEqual(self.ids(out), [["T-005"]])
        self.assertEqual(
            out["blocked"],
            [
                {"id": "T-001", "reason": "đã defer: cần khoá"},
                {"id": "T-002", "reason": "đã defer: chờ người"},
                {"id": "T-003", "reason": "chờ T-001, T-002 bị chặn"},
                {"id": "T-004", "reason": "chờ T-003 bị chặn"},
            ],
        )

    def test_propagation_independent_of_order(self):
        """Task đứng trước dependency bị chặn vẫn bị chặn lan (lặp tới ổn định)."""
        lines = [
            task("T-001", after=["T-002"], files=["a"]),
            task("T-002", after=["T-003"], files=["b"]),
            task("T-003", files=["c"]),
        ]
        out = self.check_invariant(lines, {"T-003": {"reason": "x"}})
        self.assertEqual([b["id"] for b in out["blocked"]], ["T-001", "T-002", "T-003"])

    def test_cycle_and_bad_links(self):
        """Chu trình sau: và ghi chú hỏng → blocked; task chờ chúng bị chặn lan."""
        lines = [
            task("T-001", after=["T-002"], files=["a"]),
            task("T-002", after=["T-001"], files=["b"]),
            "- [ ] `T-003` ba (sau: ; files: c) — Gate: `true`",
            task("T-004", after=["T-001", "T-003"], files=["d"]),
            task("T-005", files=["e"]),
        ]
        out = self.check_invariant(lines)
        self.assertEqual(self.ids(out), [["T-005"]])
        reasons = {b["id"]: b["reason"] for b in out["blocked"]}
        self.assertEqual(reasons["T-001"], "trên chu trình `sau:`")
        self.assertTrue(reasons["T-003"].startswith("ghi chú `sau:`/`files:`/`topo:`/`exec:` không đọc được: sau:"))
        self.assertEqual(reasons["T-004"], "chờ T-001, T-003 bị chặn")

    def test_closed_dep_blocked_does_not_matter(self):
        """Dependency đã đóng dù cũng defer không chặn task mở."""
        out = self.waves([task("T-001", "x", files=["a"]), task("T-002", after=["T-001"], files=["b"])], {"T-001": {}})
        self.assertEqual(self.ids(out), [["T-002"]])

    # (2) bảng 12 đợt
    def test_plan_314_table(self):
        """Tái hiện bảng "Phân chia việc" của PLAN-3.14-app (mọi task `[ ]`) — bảng lập ở trần 5 (trước ADR-0061)."""
        path = self.base / "p314.md"
        write(path, PLAN_314)
        out = xt.plan_waves(xt.parse_plan(path), {}, 5)
        self.assertEqual(
            xt.WAVE_MAX_DEFAULT, 3
        )  # ADR-0135: mặc định 3 (trước 4, ADR-0061); trần cứng 5 là LOOP-ORCH-008
        self.assertTrue(all(len(w["tasks"]) <= 3 for w in xt.plan_waves(xt.parse_plan(path), {})["waves"]))
        self.assertEqual(self.ids(out), EXPECTED_314)
        self.assertEqual(out["blocked"], [])
        self.assertEqual([w["wave"] for w in out["waves"]], list(range(1, 13)))

    # (3) CLI
    def test_cli_text(self):
        """Văn bản: dòng đợt, dòng chặn, dòng tổng; exit 0 dù có blocked. AUD-DOC-149: nhãn topology khác `self`, `(deep)`
        chỉ khi `parallel` — task `self` ghi `exec: deep` không được giao agent nào."""
        write(
            self.base / "docs" / "autopilot" / "PLAN.md",
            "\n".join(
                [
                    task("T-001", files=["a"], extra=" (topo: parallel; exec: deep)"),
                    task("T-002", files=["b"]),
                    task("T-003", files=["c"]),
                    task("T-004", after=["T-003"], files=["d"]),
                    task("T-005", files=["e"], extra=" (exec: deep)"),
                    task("T-006", files=["f"], extra=" (topo: review)"),
                ]
            ),
        )
        xt.write_state({"deferred": {"T-003": {"reason": "chờ người", "at": "t"}}}, self.base)
        rc, out, err = self.run_main("plan", "waves", "--max", "4")  # không có vòng: mặc định docs/autopilot/PLAN.md
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual(
            out.splitlines(),
            [
                "Đợt 1 (4 task): T-001 [parallel] (deep) · T-002 · T-005 · T-006 [review]",
                "⛔ T-003 — đã defer: chờ người",
                "⛔ T-004 — chờ T-003 bị chặn",
                "6 task mở → 1 đợt (2 bị chặn)",
            ],
        )

    def test_cli_json_default_plan_from_state(self):
        """--json in đúng dict; mặc định --plan lấy từ state của vòng; --max áp dụng."""
        write(self.base / "docs" / "autopilot" / "PLAN.md", task("T-009", files=["z"]))
        write(self.base / "other.md", "\n".join([task("T-001", files=["a"]), task("T-002", files=["b"])]))
        xt.write_state({"active": True, "plan": "other.md"}, self.base)
        rc, out, _ = self.run_main("plan", "waves", "--json", "--max", "1")
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertEqual(self.ids(data), [["T-001"], ["T-002"]])
        self.assertEqual(data["blocked"], [])
        rc, out, _ = self.run_main("plan", "waves", "--plan", "docs/autopilot/PLAN.md", "--json")
        self.assertEqual(self.ids(json.loads(out)), [["T-009"]])
        write(self.base / "five.md", "\n".join(task(f"T-10{i}", files=[f"f{i}"]) for i in range(5)))
        rc, out, _ = self.run_main("plan", "waves", "--plan", "five.md", "--json")  # mặc định 3 (ADR-0135)
        self.assertEqual([len(w) for w in self.ids(json.loads(out))], [3, 2])
        rc, out, _ = self.run_main("plan", "waves", "--plan", "five.md", "--json", "--max", "5")
        self.assertEqual([len(w) for w in self.ids(json.loads(out))], [5])

    def test_cli_errors(self):
        """--max ngoài 1..5 (AUD-XFEAT-041: trần cứng LOOP-ORCH-008) và PLAN thiếu → stderr, exit 2."""
        for bad in ("0", "6"):
            with self.subTest(max=bad):
                rc, out, err = self.run_main("plan", "waves", "--max", bad)
                self.assertEqual((rc, out), (2, ""))
                self.assertIn("✗ --max phải trong 1..5 (trần cứng LOOP-ORCH-008)", err)
        rc, out, err = self.run_main("plan", "waves")
        self.assertEqual((rc, out), (2, ""))
        self.assertIn("✗ Không thấy PLAN:", err)

    def test_loose_topo_exec_tags_are_bad_links(self):
        """AUD-XFEAT-040: `topo:`/`exec:` viết sai (hoa thường, dấu cách trước `:`, giá trị lạ) không lặng lẽ thành
        `self`/`default` — vào `bad_links`, task bị chặn như `sau:`/`files:` hỏng; dạng đúng không bị báo."""
        bad = ("Topo: Parallel", "TOPO: audit", "topo : parallel", "topo: paralel", "exec: Deep", "Exec: deep")
        good = ("topo: parallel", "topo:review", "exec: deep", "exec: default", "topo: audit; exec: deep")
        lines = [task(f"T-1{i:02d}", files=[f"b{i}"], extra=f" ({tag})") for i, tag in enumerate(bad)]
        lines += [task(f"T-2{i:02d}", files=[f"g{i}"], extra=f" ({tag})") for i, tag in enumerate(good)]
        out = self.check_invariant(lines)
        blocked = {b["id"]: b["reason"] for b in out["blocked"]}
        self.assertEqual(sorted(blocked), [f"T-1{i:02d}" for i in range(len(bad))])
        for i, tag in enumerate(bad):
            with self.subTest(tag=tag):
                self.assertIn(tag, blocked[f"T-1{i:02d}"])
        tasks = xt.parse_plan(self.base / "plan.md")
        self.assertEqual(tasks[0]["bad_links"], ["Topo: Parallel"])
        self.assertTrue(all(t["bad_links"] == [] for t in tasks[len(bad) :]))
        self.assertIn("ghi chú `sau:`/`files:`/`topo:`/`exec:` không đọc được: Topo: Parallel", blocked["T-100"])

    def test_topo_exec_mentioned_in_title_or_backtick_not_bad(self):
        """Review T-3635 (AUD-XFEAT-040): chỉ kiểm `topo:`/`exec:` trong nhóm ngoặc, bỏ span backtick — tiêu đề nhắc
        `topo:`/`Exec: x` hay ghi chú trong ngoặc trích `topo:` trong backtick không làm task bị chặn."""
        ok = (
            " Sửa thông báo khi PLAN thiếu `topo:`",
            " Topo: Parallel là sai chính tả",
            " (ghi chú `topo:` và `Exec: Deep`)",
            " (topo: review; ví dụ `topo : x`)",
        )
        lines = [task(f"T-1{i:02d}", files=[f"o{i}"], extra=ex) for i, ex in enumerate(ok)]
        lines.append(task("T-200", files=["z"], extra=" Nhắc `topo:` (Topo: Review)"))
        out = self.check_invariant(lines)
        self.assertEqual([b["id"] for b in out["blocked"]], ["T-200"])
        tasks = xt.parse_plan(self.base / "plan.md")
        self.assertEqual([t["bad_links"] for t in tasks], [[], [], [], [], ["Topo: Review"]])
        self.assertEqual(tasks[3]["topology"], "review")

    def test_cli_unknown_subcommand_handler(self):
        """cmd_plan với lệnh con lạ → 2 (nhánh phòng thủ như cmd_loop)."""
        self.assertEqual(xt.cmd_plan(unittest.mock.Mock(plan_cmd="nope")), 2)


if __name__ == "__main__":
    unittest.main()
