"""T-5229 (SPEC-slice-ledger §2.6): lớp token cache của `--cost`, giá theo lớp, tỉ lệ trúng theo cohort, độ phủ lớp."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt
import xt_flow
import xt_slice

PRICE = "price_in=1,price_out=5,price_cr=0.1,price_cw5=1.25,price_cw1h=2,source=bảng giá,as_of=2026-12-02"


def cost_event(spec: str, slice_id: str = "P/T-1") -> dict:
    cost_id, data = xt.parse_cost(spec)
    return {"kind": "cost", "ref": cost_id, "slice": slice_id, "at": "2026-12-02T00:00:00Z", "data": data}


class ParseLayersTest(unittest.TestCase):
    def test_layers_provider_and_layer_prices_are_kept(self) -> None:
        cid, data = xt.parse_cost(f"id=a,in=100,out=10,cr=900,cw5=50,cw1h=0,rs=3,provider=anthropic,{PRICE},price_rs=7")
        self.assertEqual(cid, "a")
        self.assertEqual(data["tokens"], {"in": 100, "out": 10, "cr": 900, "cw5": 50, "cw1h": 0, "rs": 3})
        self.assertEqual(data["provider"], "anthropic")
        self.assertEqual(data["price"]["usd_per_mtok_cache_read"], 0.1)
        self.assertEqual(data["price"]["usd_per_mtok_cache_write_1h"], 2)
        self.assertEqual(data["price"]["usd_per_mtok_reasoning"], 7)

    def test_plan_is_text_and_old_shape_unchanged(self) -> None:
        self.assertEqual(
            xt.parse_cost("id=p,in=1,out=2,plan=Max 5x")[1], {"tokens": {"in": 1, "out": 2}, "plan": "Max 5x"}
        )
        self.assertEqual(xt.parse_cost("id=a,in=1,out=2")[1], {"tokens": {"in": 1, "out": 2}})

    def test_bad_layer_args_are_rejected(self) -> None:
        for bad in (
            "id=a,in=1,out=1,cr=-1",
            "id=a,in=1,out=1,cr=1,cr=2",
            "id=a,in=1,out=1,cw5=x",
            "id=a,in=1,out=1,rs=inf",
            "id=a,usd=1,cr=1",
            "id=a,in=1,out=1,price_cr=-1",
            "id=a,cr=1",
        ):
            with self.subTest(spec=bad), self.assertRaises(ValueError):
                xt.parse_cost(bad)


class PricingTest(unittest.TestCase):
    def test_layers_are_priced_by_their_own_price(self) -> None:
        ev = cost_event(f"id=a,in=100,out=10,cr=900,cw5=50,{PRICE}")
        usd, why = xt_flow.cost_per_slice([ev])
        self.assertEqual((usd, why), ({"P/T-1": round((100 * 1 + 10 * 5 + 900 * 0.1 + 50 * 1.25) / 1e6, 6)}, ""))

    def test_missing_price_of_a_used_layer_is_unpriced(self) -> None:
        ev = cost_event("id=a,in=100,out=10,cr=900,price_in=1,price_out=5,source=s,as_of=2026-12-02")
        self.assertEqual(xt_flow.cost_per_slice([ev]), (None, "unpriced"))
        no_date = cost_event("id=a,in=100,out=10,cr=900,price_in=1,price_out=5,price_cr=1,source=s")
        self.assertEqual(xt_flow.cost_per_slice([no_date]), (None, "unpriced"))
        text = cost_event(f"id=a,in=1,out=1,{PRICE}")
        text["data"]["tokens"]["cr"] = "nhiều"
        self.assertEqual(xt_flow.cost_per_slice([text]), (None, "unpriced"))

    def test_zero_token_layer_needs_no_price(self) -> None:
        ev = cost_event("id=a,in=100,out=10,cw1h=0,price_in=1,price_out=5,source=s,as_of=2026-12-02")
        self.assertEqual(xt_flow.cost_per_slice([ev])[1], "")
        self.assertIsNotNone(xt_flow.cost_per_slice([ev])[0])

    def test_reasoning_falls_back_to_output_price(self) -> None:
        ev = cost_event("id=a,in=0,out=0,rs=1000000,price_in=1,price_out=5,source=s,as_of=2026-12-02")
        self.assertEqual(xt_flow.cost_per_slice([ev]), ({"P/T-1": 5.0}, ""))
        own = cost_event("id=b,in=0,out=0,rs=1000000,price_in=1,price_out=5,price_rs=9,source=s,as_of=2026-12-02")
        self.assertEqual(xt_flow.cost_per_slice([own]), ({"P/T-1": 9.0}, ""))

    def test_plan_reports_usage_only_and_stays_out_of_usd(self) -> None:
        plan = cost_event("id=p,in=100,out=10,cr=50,plan=Max")
        usd = cost_event("id=u,usd=2")
        self.assertEqual(xt_flow.cost_per_slice([plan]), ({}, ""))
        self.assertEqual(xt_flow.cost_per_slice([plan, usd]), ({"P/T-1": 2.0}, ""))
        self.assertEqual(xt_flow.cache_tokens([plan])[0]["cr"], 50)


class CacheMetricsTest(unittest.TestCase):
    def test_hit_rate_is_token_weighted_not_mean_of_rates(self) -> None:
        events = [cost_event("id=a,in=100,out=1,cr=900"), cost_event("id=b,in=9000,out=1,cr=0")]
        self.assertEqual(xt_flow.cache_hit_rate(events), (0.09, ""))
        self.assertIn("sum(in + cr + cw5 + cw1h)", xt_flow.CACHE_HIT_DENOMINATOR)

    def test_write_layers_count_in_denominator(self) -> None:
        events = [cost_event("id=a,in=100,out=1,cr=900,cw5=50")]
        self.assertEqual(xt_flow.cache_hit_rate(events), (round(900 / 1050, 6), ""))
        self.assertEqual(
            xt_flow.cache_tokens(events)[0], {"in": 100, "out": 1, "cr": 900, "cw5": 50, "cw1h": 0, "rs": 0}
        )

    def test_empty_denominator_is_null_no_events_not_zero(self) -> None:
        self.assertEqual(xt_flow.cache_hit_rate([]), (None, "no_events"))
        self.assertEqual(xt_flow.cache_tokens([]), (None, "no_events"))
        zero = [cost_event("id=a,in=0,out=5,cr=0")]
        self.assertEqual(xt_flow.cache_hit_rate(zero), (None, "no_events"))

    def test_legacy_lines_are_missing_not_zero(self) -> None:
        legacy, layered = cost_event("id=old,in=10,out=1"), cost_event("id=new,in=100,out=1,cr=900")
        self.assertEqual(xt_flow.cache_layers([legacy, layered]), {"events_total": 2, "events_with_layers": 1})
        self.assertEqual(xt_flow.cache_hit_rate([legacy, layered]), (0.9, ""))
        usd_only = cost_event("id=u,usd=1")
        self.assertEqual(xt_flow.cache_layers([usd_only]), {"events_total": 1, "events_with_layers": 0})

    def test_replayed_cost_id_counts_once(self) -> None:
        one = cost_event("id=a,in=100,out=1,cr=900")
        self.assertEqual(xt_flow.cache_hit_rate([one, dict(one)]), (0.9, ""))
        self.assertEqual(xt_flow.cache_layers([one, dict(one)])["events_total"], 1)


class NormalizeUsageTest(unittest.TestCase):
    def test_anthropic_input_excludes_cache(self) -> None:
        raw = {
            "input_tokens": 100,
            "cache_read_input_tokens": 900,
            "cache_creation_input_tokens": 50,
            "cache_creation": {"ephemeral_5m_input_tokens": 50, "ephemeral_1h_input_tokens": 0},
            "output_tokens": 7,
        }
        self.assertEqual(
            xt_slice.normalize_usage("Anthropic", raw), {"in": 100, "out": 7, "cr": 900, "cw5": 50, "cw1h": 0}
        )

    def test_anthropic_write_without_ttl_is_unknown(self) -> None:
        self.assertIsNone(xt_slice.normalize_usage("anthropic", {"input_tokens": 1, "cache_creation_input_tokens": 5}))
        self.assertEqual(xt_slice.normalize_usage("anthropic", {"input_tokens": 1})["cw5"], 0)

    def test_openai_input_includes_cache_and_output_includes_reasoning(self) -> None:
        raw = {
            "input_tokens": 12000,
            "input_tokens_details": {"cached_tokens": 4000},
            "output_tokens": 1186,
            "output_tokens_details": {"reasoning_tokens": 1024},
        }
        self.assertEqual(xt_slice.normalize_usage("openai", raw), {"in": 8000, "out": 162, "cr": 4000, "rs": 1024})

    def test_openai_cache_write_and_inconsistent_numbers_are_unknown(self) -> None:
        write = {
            "input_tokens": 12000,
            "input_tokens_details": {"cached_tokens": 4000, "cache_write_tokens_details": {"ttl_30m_tokens": 7000}},
        }
        self.assertIsNone(xt_slice.normalize_usage("openai", write))
        twelve = {"input_tokens": 9, "input_tokens_details": {"cache_write_tokens_details": {"ttl_12h_tokens": 1}}}
        self.assertIsNone(xt_slice.normalize_usage("openai", twelve))
        self.assertIsNone(
            xt_slice.normalize_usage("openai", {"input_tokens": 1, "input_tokens_details": {"cached_tokens": 2}})
        )
        self.assertIsNone(
            xt_slice.normalize_usage("openai", {"output_tokens": 1, "output_tokens_details": {"reasoning_tokens": 2}})
        )

    def test_unverified_provider_is_unknown_and_junk_counts_are_zero(self) -> None:
        self.assertIsNone(xt_slice.normalize_usage("acme", {"input_tokens": 1}))
        self.assertEqual(
            xt_slice.normalize_usage("anthropic", {"input_tokens": True, "output_tokens": -3, "x": 1})["in"], 0
        )


if __name__ == "__main__":
    unittest.main()
