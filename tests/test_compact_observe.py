"""T-5230 (SPEC-uacm §2, §3, §7): bản ghi quan sát nén ở PreCompact — số đo hoặc `unknown` kèm mã lý do, bộ đếm theo vòng,
checkpoint có phiên bản, không đổi trạng thái vòng, không chặn nén."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt
import xt_compact

PLAN = "- [ ] `T-001` việc — Gate: `true`\n"
FILE = xt_compact.FILE


def line(mid: str, at: str, inp: int, cr: int, cw: int = 0) -> str:
    usage = {"input_tokens": inp, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cw}
    return json.dumps({"type": "assistant", "timestamp": at, "message": {"id": mid, "usage": usage}})


class PureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def transcript(self, *lines: str) -> str:
        path = self.tmp / "t.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    def test_advance_counts_per_loop_and_resets_on_new_loop(self) -> None:
        first = xt_compact.advance({"started": "L1"}, "2026-12-04T00:00:00+00:00")
        self.assertEqual((first["seq"], first["prev_at"]), (1, None))
        second = xt_compact.advance({"started": "L1", "compactions": first}, "2026-12-04T00:10:00+00:00")
        self.assertEqual((second["seq"], second["prev_at"]), (2, "2026-12-04T00:00:00+00:00"))
        fresh = xt_compact.advance({"started": "L2", "compactions": second}, "2026-12-04T01:00:00+00:00")
        self.assertEqual((fresh["seq"], fresh["prev_at"]), (1, None))
        junk = xt_compact.advance({"started": "L1", "compactions": {"loop": "L1", "seq": "x"}}, "t")
        self.assertEqual(junk["seq"], 1)
        self.assertEqual(xt_compact.advance({"compactions": "rác"}, "t")["seq"], 1)

    def test_status_notes(self) -> None:
        comp = {"loop": "L1", "seq": 3, "last_at": "2026-12-04T00:00:00+00:00"}
        self.assertEqual(
            xt_compact.status_notes({"started": "L1", "compactions": comp}),
            ["nén context: 3 lần trong vòng này, gần nhất 2026-12-04T00:00:00+00:00"],
        )
        for st in (
            {},
            {"started": "L2", "compactions": comp},
            {"started": "L1", "compactions": {"loop": "L1", "seq": "3", "last_at": "x"}},
            {"started": "L1", "compactions": {"loop": "L1", "seq": 3}},
        ):
            self.assertEqual(xt_compact.status_notes(st), [])

    def test_read_usage_merges_by_message_id_keeping_largest(self) -> None:
        path = self.transcript(
            line("m1", "2026-12-04T00:00:00Z", 10, 100),
            line("m1", "2026-12-04T00:00:00Z", 10, 900, 50),  # usage tích luỹ: bản lớn nhất thắng
            line("m1", "2026-12-04T00:00:00Z", 10, 100),
            "không phải json",
            json.dumps([1]),
            json.dumps({"message": {"id": "x"}}),
            json.dumps({"message": {"usage": {}}}),
            line("m2", "2026-12-04T00:05:00Z", 5, 0),
        )
        rows, why = xt_compact.read_usage(path)
        self.assertEqual((why, [r["total"] for r in rows], [r["cr"] for r in rows]), ("", [960, 5], [900, 0]))

    def test_message_seen_again_after_another_id_is_the_last_turn(self) -> None:
        path = self.transcript(
            line("a", "2026-12-04T00:00:00Z", 10, 0),
            line("b", "2026-12-04T00:01:00Z", 50, 0),
            line("a", "2026-12-04T00:02:00Z", 100, 0),
        )
        rows, _ = xt_compact.read_usage(path)
        self.assertEqual(xt_compact.measure(rows, None)[0]["ctx_before"], 100)

    def test_read_usage_failure_codes(self) -> None:
        self.assertEqual(xt_compact.read_usage(None), ([], "no_transcript"))
        self.assertEqual(xt_compact.read_usage(""), ([], "no_transcript"))
        self.assertEqual(xt_compact.read_usage(str(self.tmp / "thiếu")), ([], "no_transcript"))
        self.assertEqual(xt_compact.read_usage(str(self.tmp)), ([], "unreadable"))  # thư mục, không phải tệp
        path = self.transcript(line("m", "2026-12-04T00:00:00Z", 1, 1))
        with unittest.mock.patch.object(xt_compact, "BYTE_CAP", 5):
            self.assertEqual(xt_compact.read_usage(path), ([], "over_byte_cap"))
        ticks = iter(range(0, 100))
        self.assertEqual(xt_compact.read_usage(path, clock=lambda: next(ticks) * 10.0), ([], "over_time_cap"))
        (self.tmp / "bad.jsonl").write_bytes(b"\xff\xfe\n")
        self.assertEqual(xt_compact.read_usage(str(self.tmp / "bad.jsonl")), ([], "unreadable"))
        self.assertEqual(xt_compact.read_usage(self.transcript("{}", "x")), ([], "no_usage"))

    def test_measure_weights_tokens_and_filters_since_previous(self) -> None:
        rows = [
            {"at": "2026-12-04T00:00:00Z", "cr": 900, "total": 1000},
            {"at": "2026-12-04T00:10:00Z", "cr": 0, "total": 9000},
            {"at": None, "cr": 5, "total": 5},
        ]
        values, reasons = xt_compact.measure(rows, None)
        self.assertEqual((values["ctx_before"], values["hit_since_prev"], reasons), (5, round(905 / 10005, 6), {}))
        values, _ = xt_compact.measure(
            rows, "2026-12-04T00:05:00+00:00"
        )  # chỉ lượt sau lần nén trước, bỏ lượt thiếu giờ
        self.assertEqual(values["hit_since_prev"], 0.0)
        values, reasons = xt_compact.measure(rows[:2], "2026-12-05T00:00:00+00:00")  # không lượt nào sau → mẫu số 0
        self.assertEqual((values["hit_since_prev"], reasons), ("unknown", {"hit_since_prev": "no_usage"}))
        naive = xt_compact.measure([{"at": "2026-12-04T00:10:00", "cr": 1, "total": 2}], "2026-12-04T00:05:00+00:00")
        self.assertEqual(naive[0]["hit_since_prev"], 0.5)


class IntegrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.tmp / "docs" / "autopilot").mkdir(parents=True)
        (self.tmp / "docs" / "autopilot" / "PLAN.md").write_text(PLAN, encoding="utf-8")
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.tmp))
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "xt.py"), "loop", "init", "--single-session"],
            check=True,
            env=env,
            capture_output=True,
            cwd=self.tmp,
        )

    def checkpoint(self, payload: dict | str) -> None:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        xt.loop_checkpoint(text, self.tmp)

    def records(self) -> list[dict]:
        text = (self.tmp / ".autopilot" / FILE).read_text(encoding="utf-8")
        return [json.loads(x) for x in text.splitlines()]

    def state(self) -> dict:
        return json.loads((self.tmp / ".autopilot" / "state.json").read_text(encoding="utf-8"))

    def test_three_compactions_count_and_leave_loop_state_alone(self) -> None:
        """CTX-04, BUD-01, BUD-02: seq 1→3, gap_s từ lần hai; trần vòng, đếm lỗi, `single_session` không đổi."""
        keys = (
            "iterations",
            "max_iterations",
            "deadline",
            "same_failure_count",
            "last_failure_task",
            "blocked",
            "single_session",
        )
        before = {k: self.state().get(k) for k in keys}
        for _ in range(3):
            self.checkpoint({"trigger": "auto"})
        recs = self.records()
        self.assertEqual([r["seq"] for r in recs], [1, 2, 3])
        self.assertIsNone(recs[0]["gap_s"])
        self.assertIsInstance(recs[2]["gap_s"], float)
        self.assertEqual({k: self.state().get(k) for k in keys}, before)
        self.assertEqual(self.state()["compactions"]["seq"], 3)

    def test_record_fields_with_transcript_and_privacy(self) -> None:
        path = self.tmp / "tr.jsonl"
        path.write_text(line("m1", "2000-01-01T00:00:00Z", 100, 900) + "\n", encoding="utf-8")
        self.checkpoint({"trigger": "manual", "transcript_path": str(path), "compact_summary": "BÍ MẬT HỘI THOẠI"})
        self.checkpoint({"trigger": "auto", "transcript_path": str(path)})
        first, second = self.records()
        self.assertEqual((first["schema"], first["trigger"], first["ctx_before"]), (1, "manual", 1000))
        self.assertEqual(first["hit_since_prev"], 0.9)
        self.assertEqual(first["inferred"], [])  # lần đầu: không có lần trước để suy đoán
        self.assertEqual(
            second["label"], {"name": "CONTINUE", "unknown": ["hit_since_prev"]}
        )  # không lượt nào sau lần nén 1
        self.assertEqual(second["reasons"]["hit_since_prev"], "no_usage")
        raw = (self.tmp / ".autopilot" / FILE).read_text(encoding="utf-8")
        self.assertNotIn("BÍ MẬT", raw)
        self.assertNotIn(str(path), raw)  # không lưu đường dẫn transcript

    def test_inferred_is_separate_from_measure(self) -> None:
        path = self.tmp / "tr.jsonl"
        self.checkpoint({"trigger": "auto"})
        path.write_text(line("m1", "2999-01-01T00:00:00Z", 100, 0) + "\n", encoding="utf-8")
        self.checkpoint({"trigger": "auto", "transcript_path": str(path)})
        rec = self.records()[1]
        self.assertEqual(rec["hit_since_prev"], 0.0)  # số đo
        self.assertEqual(rec["inferred"][0]["basis"], "suy đoán, chưa kiểm")  # nhận định "do nén" chỉ ở inferred
        self.assertNotIn("nén", json.dumps({k: v for k, v in rec.items() if k != "inferred"}, ensure_ascii=False))

    def test_missing_transcript_and_bad_trigger_are_unknown_with_reason(self) -> None:
        """CTX-05."""
        with unittest.mock.patch.object(xt, "_git_head", return_value=None):
            self.checkpoint({"trigger": "boom"})
        rec = self.records()[0]
        self.assertEqual((rec["ctx_before"], rec["hit_since_prev"], rec["trigger"], rec["head"]), ("unknown",) * 4)
        self.assertEqual(
            rec["reasons"],
            {
                "ctx_before": "no_transcript",
                "hit_since_prev": "no_transcript",
                "trigger": "bad_schema",
                "head": "unreadable",
            },
        )
        self.assertEqual(rec["label"]["unknown"], ["ctx_before", "hit_since_prev"])

    def test_bad_payload_still_records_with_unknown_trigger(self) -> None:
        for text in ("không phải json", "[1]"):
            self.checkpoint(text)
        recs = self.records()
        self.assertEqual([r["trigger"] for r in recs], ["unknown", "unknown"])
        self.assertEqual([r["reasons"]["trigger"] for r in recs], ["bad_schema", "bad_schema"])

    def test_head_is_recorded_when_known(self) -> None:
        with unittest.mock.patch.object(xt, "_git_head", return_value="a" * 40):
            self.checkpoint({"trigger": "auto"})
        rec = self.records()[0]
        self.assertEqual(rec["head"], "a" * 40)
        self.assertNotIn("head", rec["reasons"])

    def test_unparsable_previous_time_makes_gap_unknown(self) -> None:
        self.checkpoint({"trigger": "auto"})
        st = self.state()
        st["compactions"]["last_at"] = "không phải giờ"
        (self.tmp / ".autopilot" / "state.json").write_text(json.dumps(st), encoding="utf-8")
        self.checkpoint({"trigger": "auto"})
        rec = self.records()[1]
        self.assertEqual((rec["gap_s"], rec["reasons"]["gap_s"]), ("unknown", "unreadable"))

    def test_checkpoint_has_schema_and_total_and_status_skips_wrong_version(self) -> None:
        for i in range(25):
            (self.tmp / f"f{i:02}.txt").write_text("x", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        self.checkpoint("{}")
        cp = self.state()["checkpoint"]
        self.assertEqual((cp["schema"], len(cp["dirty"])), (xt.CHECKPOINT_SCHEMA, 20))
        self.assertGreater(cp["dirty_total"], 20)
        st = self.state()
        self.assertTrue(any("nén context: 1 lần" in n for n in xt._status_notes(st, self.tmp)))
        self.assertTrue(any("checkpoint trước nén" in n for n in xt._status_notes(st, self.tmp)))
        for bad in ({"schema": 99}, {"schema": None}):
            st["checkpoint"] = {**st["checkpoint"], **bad}
            self.assertFalse(any("checkpoint trước nén" in n for n in xt._status_notes(st, self.tmp)))
        del st["checkpoint"]["schema"]
        self.assertFalse(any("checkpoint trước nén" in n for n in xt._status_notes(st, self.tmp)))

    def test_write_failure_warns_and_never_raises(self) -> None:
        err = io.StringIO()
        with (
            unittest.mock.patch.object(xt, "_append_line", side_effect=OSError("đầy")),
            contextlib.redirect_stderr(err),
        ):
            self.checkpoint({"trigger": "auto"})
        self.assertIn("không ghi được bản ghi quan sát nén: OSError", err.getvalue())
        self.assertEqual(self.state()["checkpoint"]["schema"], 1)  # checkpoint vẫn ghi

    def test_missing_module_degrades_to_plain_checkpoint(self) -> None:
        with unittest.mock.patch.dict(sys.modules, {"xt_compact": None}):
            self.checkpoint({"trigger": "auto"})
            self.assertEqual(xt._status_notes(self.state(), self.tmp)[-1][:10], "checkpoint")
        self.assertFalse((self.tmp / ".autopilot" / FILE).exists())
        self.assertEqual(self.state()["checkpoint"]["schema"], 1)

    def test_record_ignores_missing_counter(self) -> None:
        for comp in (None, {}, {"seq": 1}, {"seq": "1", "last_at": "t"}):
            xt_compact.record(xt, self.tmp, "{}", comp)
        self.assertFalse((self.tmp / ".autopilot" / FILE).exists())


if __name__ == "__main__":
    unittest.main()
