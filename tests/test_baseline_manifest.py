"""T-5218: manifest baseline A — kiểm hợp lệ, số không biết là `unknown`, kết luận mở B theo ngưỡng, tổng hợp phát lại."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "baseline"
_spec = importlib.util.spec_from_file_location(
    "baseline", ROOT / "research" / "evidence" / "baseline-a" / "baseline.py"
)
assert _spec and _spec.loader
baseline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(baseline)


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class ValidateTest(unittest.TestCase):
    def test_fixtures_are_valid_and_labelled_synthetic(self) -> None:
        for name in ("manifest-planned.json", "manifest-synthetic-run.json"):
            with self.subTest(name=name):
                manifest = load(name)
                self.assertEqual(baseline.validate(manifest), [])
                self.assertTrue(manifest["synthetic"])  # không phải số đo thật

    def test_header_errors(self) -> None:
        manifest = load("manifest-planned.json")
        for key, bad in (
            ("schema", 2),
            ("repo_sha", "xyz"),
            ("host", {"name": "x"}),
            ("config", []),
            ("tokenizer", ""),
            ("formula", None),
            ("estimate", {"base_tokens": 1}),
            ("estimate", {"base_tokens": 100, "multiplier": 1.2, "budget_tokens": 200}),
            ("estimate", {"base_tokens": 100, "multiplier": 1.5, "budget_tokens": 149}),
            ("tasks", "không phải danh sách"),
        ):
            with self.subTest(key=key, bad=bad):
                self.assertTrue(baseline.validate({**manifest, key: bad}))
        self.assertEqual(baseline.validate([]), ["manifest phải là object"])

    def test_task_set_and_fields(self) -> None:
        manifest = load("manifest-planned.json")
        short = {**manifest, "tasks": manifest["tasks"][:7]}
        self.assertIn("tasks phải đúng tám loại, mỗi loại một task", baseline.validate(short))
        dup = copy.deepcopy(manifest)
        dup["tasks"][1]["kind"] = dup["tasks"][0]["kind"]
        self.assertTrue(baseline.validate(dup))
        for key, bad in (("id", "X1"), ("kind", "khác"), ("acceptance_sha256", "ab"), ("frozen_at", "hôm qua")):
            broken = copy.deepcopy(manifest)
            broken["tasks"][0][key] = bad
            with self.subTest(key=key):
                self.assertTrue(baseline.validate(broken))
        self.assertTrue(baseline.validate({**manifest, "tasks": ["x"]}))

    def test_run_requires_confirmed_acceptance_frozen_before_start(self) -> None:
        base = load("manifest-synthetic-run.json")

        def with_task(**change: object) -> list[str]:
            m = copy.deepcopy(base)
            m["tasks"][0].update(change)
            return baseline.validate(m)

        self.assertTrue(with_task(acceptance_review=None))  # chưa rà độc lập
        self.assertTrue(with_task(acceptance_review={"verdict": "rejected", "at": "2026-12-05T01:00:00Z"}))
        late = {"verdict": "confirmed", "at": "2026-12-05T09:00:00Z"}
        self.assertTrue(with_task(acceptance_review=late))  # rà sau khi chạy
        self.assertTrue(with_task(frozen_at="2026-12-05T05:00:00Z"))  # đóng băng sau khi chạy
        self.assertTrue(with_task(run="x"))

    def test_run_fields(self) -> None:
        base = load("manifest-synthetic-run.json")
        for path, bad in (
            ("outcome", "xanh"),
            ("tokens", {"in": 1}),
            ("tokens", {"in": -1, "out": 0, "cr": 0, "cw5": 0, "cw1h": 0, "rs": 0}),
            ("locating_tokens", -1),
            ("locating_tokens", 0.5),
            ("context_misses", True),
        ):
            m = copy.deepcopy(base)
            m["tasks"][0]["run"][path] = bad
            with self.subTest(field=path, bad=bad):
                self.assertTrue(baseline.validate(m))
        m = copy.deepcopy(base)
        m["tasks"][0]["run"]["context_misses"] = "unknown"
        m["tasks"][0]["run"]["tokens"]["cr"] = "unknown"
        self.assertEqual(baseline.validate(m), [])  # không biết thì ghi `unknown`


class SummarizeTest(unittest.TestCase):
    def runs(self, **per_task: dict) -> dict:
        m = load("manifest-synthetic-run.json")
        for index, change in per_task.items():
            m["tasks"][int(index[1:])]["run"].update(change)
        return m

    def test_planned_manifest_is_unknown_not_closed(self) -> None:
        out = baseline.summarize(load("manifest-planned.json"))
        self.assertEqual((out["tasks_run"], out["variant_b"], out["locating_share"]), (0, "unknown", "unknown"))

    def test_all_known_and_below_threshold_closes_b(self) -> None:
        out = baseline.summarize(load("manifest-synthetic-run.json"))
        self.assertEqual((out["variant_b"], out["context_misses_known"]), ("not_open", 0))

    def test_two_context_misses_open_b(self) -> None:
        out = baseline.summarize(self.runs(t0={"context_misses": 1}, t3={"context_misses": 1}))
        self.assertEqual(out["variant_b"], "open")
        self.assertEqual(baseline.summarize(self.runs(t0={"context_misses": 1}))["variant_b"], "not_open")

    def test_locating_share_threshold_opens_b(self) -> None:
        tokens = {"in": 1000, "out": 0, "cr": 0, "cw5": 0, "cw1h": 0, "rs": 0}
        out = baseline.summarize(self.runs(t0={"tokens": tokens, "locating_tokens": 300}))
        self.assertTrue(out["locating_share"] > 0.09)
        everything = {f"t{i}": {"tokens": tokens, "locating_tokens": 300} for i in range(8)}
        self.assertEqual(baseline.summarize(self.runs(**everything))["variant_b"], "open")  # đúng 30 %

    def test_unknown_values_never_close_b(self) -> None:
        out = baseline.summarize(self.runs(t2={"context_misses": "unknown"}))
        self.assertEqual((out["variant_b"], out["context_misses_unknown"]), ("unknown", 1))
        out = baseline.summarize(self.runs(t2={"locating_tokens": "unknown"}))
        self.assertEqual((out["variant_b"], out["locating_unknown"]), ("unknown", 1))
        unknown_total = {"in": "unknown", "out": 0, "cr": 0, "cw5": 0, "cw1h": 0, "rs": 0}
        self.assertEqual(baseline.summarize(self.runs(t2={"tokens": unknown_total}))["locating_unknown"], 1)

    def test_known_misses_over_threshold_open_b_even_with_unknowns(self) -> None:
        out = baseline.summarize(self.runs(t0={"context_misses": 2}, t1={"context_misses": "unknown"}))
        self.assertEqual(out["variant_b"], "open")  # số chưa biết chỉ làm tổng lớn hơn

    def test_zero_total_tokens_is_unknown_share(self) -> None:
        zero = {k: 0 for k in baseline.LAYERS}
        out = baseline.summarize(self.runs(**{f"t{i}": {"tokens": zero, "locating_tokens": 0} for i in range(8)}))
        self.assertEqual(out["locating_share"], "unknown")

    def test_summary_replays_byte_for_byte(self) -> None:
        first = json.dumps(baseline.summarize(load("manifest-synthetic-run.json")), sort_keys=True)
        again = json.dumps(baseline.summarize(copy.deepcopy(load("manifest-synthetic-run.json"))), sort_keys=True)
        self.assertEqual(first, again)


class MainTest(unittest.TestCase):
    def call(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = baseline.main(["baseline.py", *argv])
        return code, out.getvalue(), err.getvalue()

    def test_valid_manifest_prints_summary_twice_identically(self) -> None:
        path = str(FIXTURES / "manifest-synthetic-run.json")
        first, second = self.call(path), self.call(path)
        self.assertEqual(first[0], 0)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first[1])["variant_b"], "not_open")

    def test_errors(self) -> None:
        self.assertEqual(self.call()[0], 2)
        self.assertEqual(self.call("/không/có/tệp.json")[0], 2)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{}", encoding="utf-8")
            code, _, err = self.call(str(bad))
            self.assertEqual(code, 1)
            self.assertIn("✗ schema phải là 1", err)


if __name__ == "__main__":
    unittest.main()
