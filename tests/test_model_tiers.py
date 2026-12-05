"""ADR-0098: bảng bậc model theo nhà cung cấp là nguồn duy nhất cho vai của agent; agent Claude, gương Codex, tài liệu và
mẫu cho dự án đích phải khớp bảng."""

from __future__ import annotations

import json
import re
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import xt

TIERS = json.loads((ROOT / "framework" / "templates" / "harness" / "model-tiers.json").read_text(encoding="utf-8"))
AGENTS = {p.stem: p.read_text(encoding="utf-8") for p in sorted((ROOT / ".claude" / "agents").glob("*.md"))}


def frontmatter(text: str) -> dict[str, str]:
    block = text.split("---", 2)[1]
    return dict(line.split(": ", 1) for line in block.strip().splitlines() if ": " in line)


class ModelTiersTest(unittest.TestCase):
    def test_shape_and_order(self):
        self.assertEqual(TIERS["schema"], 1)
        self.assertEqual(TIERS["tiers"], ["bottom", "top-2", "top-1", "top"])
        self.assertRegex(TIERS["as_of"], r"^\d{4}-\d{2}-\d{2}$")
        for vendor in ("anthropic", "openai"):
            for tier in TIERS["tiers"]:
                with self.subTest(vendor=vendor, tier=tier):
                    self.assertTrue(TIERS["vendors"][vendor][tier]["id"])
        self.assertTrue(TIERS["vendors"]["anthropic"]["verified"])
        self.assertFalse(TIERS["vendors"]["openai"]["verified"])  # thứ bậc suy từ docs, chưa chính thức

    def test_anthropic_order_matches_the_machine_ranking(self):
        ranks = [xt.MODEL_TIER[TIERS["vendors"]["anthropic"][t]["alias"]] for t in TIERS["tiers"]]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(len(set(ranks)), len(ranks))
        for t in TIERS["tiers"]:
            entry = TIERS["vendors"]["anthropic"][t]
            self.assertEqual(xt.model_family(entry["id"]), entry["alias"])

    def test_every_agent_has_a_role_and_its_model_matches_the_tier(self):
        self.assertEqual(set(TIERS["roles"]), set(AGENTS), "agent và bảng vai phải cùng tập")
        for name, text in AGENTS.items():
            with self.subTest(agent=name):
                tier = TIERS["roles"][name]
                self.assertEqual(frontmatter(text)["model"], TIERS["vendors"]["anthropic"][tier]["alias"])

    def test_review_agents_are_top_minus_one_and_explore_is_read_only_bottom(self):
        for name in ("reviewer", "reviewer-alt"):
            self.assertEqual(TIERS["roles"][name], "top-1")  # D-558, D-559
        self.assertEqual(TIERS["roles"]["explore"], "bottom")
        tools = {t.strip() for t in frontmatter(AGENTS["explore"])["tools"].split(",")}
        self.assertEqual(tools, {"Read", "Glob", "Grep"})  # chỉ đọc, không Bash

    def test_reviewers_are_pinned_to_opus_high_with_120_turns(self):
        # ADR-0110 (D-623, D-625), ADR-0132: opus, `reviewer` effort high và `reviewer-alt` xhigh, 120 lượt một lần chạy;
        # không dặn giao model/effort của phiên chính
        for name, effort in (("reviewer", "high"), ("reviewer-alt", "xhigh")):
            with self.subTest(agent=name):
                meta = frontmatter(AGENTS[name])
                self.assertEqual(meta["model"], "opus")
                self.assertEqual(meta["effort"], effort)
                self.assertEqual(meta["maxTurns"], "120")
                self.assertNotIn("effort cao nhất", AGENTS[name])
                self.assertNotIn("giao kèm `model`", AGENTS[name])
        skills = [
            (ROOT / d / "skills" / "review" / "SKILL.md").read_text(encoding="utf-8") for d in (".claude", ".agents")
        ]
        self.assertEqual(skills[0], skills[1])
        orch = (ROOT / "framework" / "11-autonomous-loop" / "orchestration-and-subagents.md").read_text(
            encoding="utf-8"
        )
        for text in (*skills, orch):
            self.assertNotIn("giao kèm `model: fable`", text)
            self.assertNotIn("effort `max`)", text)
            self.assertIn("ADR-0110", text)
        for text in skills:
            self.assertIn("--inconclusive", text)
            self.assertIn("--author-effort medium", text)
        self.assertTrue((ROOT / "docs" / "adr" / "0110-reviewer-effort-ceiling-and-routing.md").is_file())

    def test_deep_executor_defaults_to_opus_medium_and_pairs_with_reviewer_high(self):
        # D-627: mặc định của vai là medium (không phải tham số lần gọi); cặp (medium, high) hợp lệ. ADR-0131 (D-732):
        # reviewer ở trần opus/high nhận cả (high, high); dưới trần cùng họ không cao hơn thì vẫn bị từ chối
        meta = frontmatter(AGENTS["executor-deep"])
        self.assertEqual((meta["model"], meta["effort"], meta["maxTurns"]), ("opus", "medium", "160"))
        reviewer = frontmatter(AGENTS["reviewer-alt"])
        self.assertIsNone(
            xt.review_capability_error(reviewer["model"], meta["model"], reviewer["effort"], meta["effort"])
        )
        self.assertIsNone(xt.review_capability_error("opus", "opus", "high", "high"))
        self.assertIsNotNone(xt.review_capability_error("opus", "opus", "medium", "medium"))

    def test_main_session_rule(self):
        self.assertEqual(
            TIERS["main_session"],
            {
                "plan_spec_decision": "top-1",  # D-605: lập PLAN/SPEC ở Opus; Fable chỉ khi chủ dự án bật
                "write_code": "top-1",
                "write_code_max_effort": "xhigh",
                "top_opt_in": TIERS["main_session"]["top_opt_in"],
            },
        )
        self.assertIn("D-605", TIERS["main_session"]["top_opt_in"])
        self.assertLess(
            xt.EFFORTS.index("xhigh"), xt.EFFORTS.index("max")
        )  # thang effort: `max` vẫn trên `xhigh` (reviewer không dùng, ADR-0110)

    def test_mechanical_executor_is_bottom_with_a_capped_budget(self):
        # D-605: việc cơ học có Gate ở bậc nhẹ nhất; đỏ một lần chuyển `executor`, turn thấp để prompt dưới 100K.
        self.assertEqual(TIERS["roles"]["executor-mech"], "bottom")
        meta = frontmatter(AGENTS["executor-mech"])
        self.assertLessEqual(int(meta["maxTurns"]), 40)
        self.assertNotIn("effort", meta)
        body = AGENTS["executor-mech"]
        for phrase in ("Gate", "`executor`", "không thử sửa lần hai"):
            self.assertIn(phrase, body)
        rank = xt.MODEL_TIER
        self.assertLess(rank[meta["model"]], rank[frontmatter(AGENTS["reviewer"])["model"]])  # LOOP-ORCH-005

    def test_every_agent_declares_a_positive_turn_cap(self):
        # LOOP-ORCH-008 (MUST@L), AUD-HAR-563: install.py chép mọi agent sang dự án đích; agent có Write/Edit cần trần turn
        for name, text in AGENTS.items():
            with self.subTest(agent=name):
                self.assertRegex(frontmatter(text).get("maxTurns", ""), r"^[1-9][0-9]*$")

    def test_four_agents_pin_the_two_prevention_lines(self):
        # T-5045 (C11): guard chặn lệnh vừa ghi vừa đọc cùng một tệp; lệnh chạy dài chia lượt ≤ 4 phút (TTL cache 5 phút)
        for name in ("executor", "executor-deep", "reviewer", "reviewer-alt"):
            with self.subTest(agent=name):
                self.assertIn("hai lệnh Bash riêng", AGENTS[name])
                self.assertIn("lượt ≤ 4 phút", AGENTS[name])

    def test_codex_mirror_has_every_agent(self):
        mirror = {p.stem for p in (ROOT / ".codex" / "agents").glob("*.toml")}
        self.assertEqual(mirror, set(AGENTS))
        openai = TIERS["vendors"]["openai"]
        ranked = {openai[tier]["id"]: rank for rank, tier in enumerate(TIERS["tiers"], 1)}
        self.assertEqual(xt.MODEL_TABLE.by_id, ranked)
        for name in AGENTS:
            with self.subTest(agent=name):
                doc = tomllib.loads((ROOT / f".codex/agents/{name}.toml").read_text(encoding="utf-8"))
                self.assertEqual(doc["model"], openai[TIERS["roles"][name]]["id"])

    def test_docs_and_templates_are_in_sync(self):
        orch = (ROOT / "framework" / "11-autonomous-loop" / "orchestration-and-subagents.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("ADR-0098", orch)
        self.assertNotIn("giao `reviewer-alt` với `model: fable`", orch)  # câu cũ trái D-558
        for path in ("AGENTS.md", "framework/templates/AGENTS.md"):
            self.assertIn("`explore`", (ROOT / path).read_text(encoding="utf-8"), path)
        readme = (ROOT / "framework" / "templates" / "harness" / "README.md").read_text(encoding="utf-8")
        for vendor in ("anthropic", "openai"):
            for tier in ("bottom", "top-1", "top"):
                self.assertIn(TIERS["vendors"][vendor][tier]["id"], readme, f"README thiếu {vendor}/{tier}")
        self.assertTrue(re.search(r"top-1.*rà code", readme))
        for vendor in TIERS["unverified_vendors"]:
            self.assertTrue(TIERS["unverified_vendors"][vendor])

    # ADR-0110 (T-5071): máy cưỡng chế trần reviewer — effort ≤ high, không bậc cao nhất.
    def err(self, **kw):
        import argparse

        from xt_review_ceiling import reviewer_ceiling_error

        ns = argparse.Namespace(clean=True, reviewer_model="opus", reviewer_effort="high")
        for k, v in kw.items():
            setattr(ns, k, v)
        return reviewer_ceiling_error(ns, xt.MODEL_TABLE, xt.model_family)

    def test_within_ceiling_is_accepted(self):
        for effort in (None, "low", "medium", "high", "xhigh"):  # ADR-0132: trần là xhigh
            self.assertIsNone(self.err(reviewer_effort=effort), effort)

    def test_effort_above_xhigh_is_refused(self):
        self.assertIn("vượt trần", self.err(reviewer_effort="max") or "")

    def test_top_tier_reviewer_is_refused(self):
        for model in ("fable", "claude-fable-5-2", "tier:top", "gpt-6.2-astra"):
            self.assertIn("bậc cao nhất", self.err(reviewer_model=model) or "", model)
        for model in (  # AUD-HAR-604: biến thể do người khai tự ghi vẫn là bậc cao nhất
            "gpt-6.2-astra-preview",
            "openrouter/anthropic/claude-fable-5-2-20261101",
            "OpenAI/GPT-6.2-ASTRA",
            "GPT 6.2 Astra",  # rà lô: tên hiển thị, dấu gạch/gạch dưới/chấm khác nhau
            "gpt-6-2-astra",
            "gpt_6.2_astra",
            "GPT Astra",  # AUD-HAR-610: viết tắt và số toàn khổ
            "gpt-astra",
            "astra-gpt-6.2",
            "gpt-6.２-astra",
        ):
            self.assertIn("bậc cao nhất", self.err(reviewer_model=model) or "", model)
        for model in ("tier:top-1", "sonnet", "gpt-6.2-sol", "gpt-6.2-sol-preview", "", "lạ"):
            self.assertIsNone(self.err(reviewer_model=model), model)

    # ADR-0131 (D-732): reviewer ở đúng trần opus/high nhận clean bất kể bậc người viết; mọi kiểm khác giữ.
    def ledger_ok(self, reviewer, author, reviewer_effort=None, author_effort=None):
        record = {"clean": True, "reviewer_model": reviewer, "author_model": author}
        record.update(reviewer_effort=reviewer_effort, author_effort=author_effort)
        return xt._ledger_clean_valid(record)  # cùng chuỗi kiểm với `pr reviewed --clean` (năng lực + trần)

    def test_reviewer_at_ceiling_accepts_any_author(self):
        for author, effort in (
            ("claude-opus-5-5", "xhigh"),
            ("opus", "max"),
            ("Opus 5.5", None),
            ("claude-fable-5-2", "max"),
            ("fable", None),
            ("sonnet", "max"),
        ):
            for reviewer in ("opus", "claude-opus-5-5", "Opus 5.5", "anthropic/claude-opus-5-5"):
                with self.subTest(reviewer=reviewer, author=author, effort=effort):
                    self.assertIsNone(xt.review_capability_error(reviewer, author, "high", effort))
                    self.assertTrue(self.ledger_ok(reviewer, author, "high", effort))

    def test_reviewer_below_ceiling_keeps_capability_rule(self):
        for reviewer_effort, author_effort in (("medium", "high"), ("medium", "medium"), ("low", None), (None, "low")):
            with self.subTest(reviewer_effort=reviewer_effort, author_effort=author_effort):
                err = xt.review_capability_error("opus", "claude-opus-5-5", reviewer_effort, author_effort)
                self.assertIn("cùng họ", err or "")
                self.assertFalse(self.ledger_ok("opus", "claude-opus-5-5", reviewer_effort, author_effort))
        self.assertIn("bậc thấp hơn", xt.review_capability_error("opus", "fable", "medium", "low") or "")
        self.assertIsNone(xt.review_capability_error("opus", "opus", "medium", "low"))  # luật cũ: effort cao hơn
        self.assertIn("cùng họ", xt.review_capability_error("sonnet", "sonnet", "high", "high") or "")  # trần là opus

    def test_reviewer_above_ceiling_is_still_refused(self):
        self.assertFalse(self.ledger_ok("opus", "claude-opus-5-5", "max", "high"))  # năng lực qua, trần từ chối
        self.assertFalse(self.ledger_ok("opus", "fable", "max", "low"))
        self.assertFalse(self.ledger_ok("claude-fable-5-2", "opus", "high", "high"))  # bậc cao nhất không phải trần
        self.assertTrue(self.ledger_ok("opus", "claude-opus-5-5", "xhigh", "high"))  # ADR-0132: xhigh nằm trong trần
        self.assertIn("vượt trần", self.err(reviewer_effort="max") or "")

    def test_at_ceiling_needs_exact_family_effort_and_not_top(self):
        from xt_review_ceiling import at_ceiling

        def ok(model, effort):
            return at_ceiling(model, effort, xt.MODEL_TABLE, xt.model_family)

        for model, effort in (  # ADR-0132: model top-1 của mọi nhà cung cấp, effort high hoặc xhigh
            ("claude-opus-5-5", "high"),
            ("opus", "xhigh"),
            ("gpt-6.2-sol", "high"),
            ("gpt-6.2-sol", "xhigh"),
            ("openai/gpt-6.2-sol", "xhigh"),
        ):
            self.assertTrue(ok(model, effort), (model, effort))
        for model, effort in (
            ("opus", None),
            ("opus", "medium"),
            ("opus", "max"),
            ("opus", "HIGH"),  # giá trị lạ không phải trần
            (None, "high"),
            ("", "high"),
            ("fable", "high"),
            ("sonnet", "xhigh"),  # top-2 không phải trần
            ("gpt-6.1-terra", "xhigh"),
            ("gpt-6.2-astra", "xhigh"),  # bậc cao nhất
            ("gpt-6.2-sol", "max"),
            ("tier:top-1", "high"),  # bậc khai báo không phải tên model
            ("claude-opus-5-5-fable", "high"),  # tên lai chứa ID bậc cao nhất: thiên về từ chối
        ):
            self.assertFalse(ok(model, effort), (model, effort))

    def test_only_clean_marks_are_limited(self):
        self.assertIsNone(self.err(clean=False, reviewer_effort="max", reviewer_model="fable"))

    def test_unknown_effort_is_left_to_other_checks(self):
        self.assertIsNone(self.err(reviewer_effort="ultra"))

    def doctor(self, base, environ):
        from xt_review_ceiling import doctor_findings

        return doctor_findings(lambda *a: a, base, environ)

    def test_doctor_reports_env_above_ceiling(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(self.doctor(base, {}), [])
            self.assertEqual(self.doctor(base, {"CLAUDE_CODE_EFFORT_LEVEL": "high"}), [])
            found = self.doctor(base, {"CLAUDE_CODE_EFFORT_LEVEL": " MAX "})
            self.assertEqual([f[1] for f in found], ["warn"])
            self.assertIn("ADR-0110", found[0][2])

    def test_doctor_reads_project_settings_env(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / ".claude").mkdir()
            settings = base / ".claude" / "settings.json"
            for text, count in (
                ('{"env": {"CLAUDE_CODE_EFFORT_LEVEL": "max"}}', 1),  # ADR-0132: `xhigh` là trần mới, `max` vượt
                ('{"env": {"CLAUDE_CODE_EFFORT_LEVEL": "xhigh"}}', 0),
                ('{"env": {"CLAUDE_CODE_EFFORT_LEVEL": "medium"}}', 0),
                ('{"env": {"CLAUDE_CODE_EFFORT_LEVEL": 5}}', 0),
                ('{"env": "x"}', 0),
                ("[]", 0),
                ("không phải JSON", 0),
            ):
                settings.write_text(text, encoding="utf-8")
                self.assertEqual(len(self.doctor(base, {})), count, text)
            settings.unlink()
            self.assertEqual(self.doctor(base, {}), [])

    def test_doctor_reads_local_settings_too(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / ".claude").mkdir()
            (base / ".claude" / "settings.local.json").write_text(
                '{"env": {"CLAUDE_CODE_EFFORT_LEVEL": "max"}}', encoding="utf-8"
            )
            found = self.doctor(base, {})
            self.assertEqual(len(found), 1)
            self.assertIn("settings.local.json", found[0][2])

    def test_orchestration_doctor_reports_without_reviewer_tier(self):
        """Review #936: cấu hình mặc định không khai `reviewer_tier`; cảnh báo phải chạy cả khi đó."""
        import os
        import tempfile
        from unittest import mock

        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            clean = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_EFFORT_LEVEL"}
            with mock.patch.dict(os.environ, clean, clear=True):
                self.assertEqual([f for f in xt._doctor_orchestration(base) if "EFFORT_LEVEL" in f.msg], [])
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_EFFORT_LEVEL": "max"}):
                found = [f for f in xt._doctor_orchestration(base) if "EFFORT_LEVEL" in f.msg]
            self.assertEqual([f.level for f in found], ["warn"])

    def test_doctor_defaults_to_process_environment(self):
        import os
        import tempfile
        from unittest import mock

        from xt_review_ceiling import doctor_findings

        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CLAUDE_CODE_EFFORT_LEVEL": "max"}):
            self.assertEqual(len(doctor_findings(lambda *a: a, Path(d))), 1)


if __name__ == "__main__":
    unittest.main()
