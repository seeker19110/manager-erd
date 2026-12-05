"""ADR-0134 (D-735): bậc model tự nhận diện từ `model-tiers.json`, ghim băm — thêm nhà cung cấp chỉ sửa bảng; bảng lệch
băm thì rỗng (fail-closed, ADR-0114)."""

from __future__ import annotations

import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import xt
import xt_review_ceiling
import xt_tiers

TABLE = json.loads(xt_tiers.table_path(ROOT / "scripts").read_text(encoding="utf-8"))


class TiersTest(unittest.TestCase):
    def install_table(self, doc: object, name: str = "model-tiers.json") -> Path:
        """Dựng `<tmp>/scripts` kèm bảng ở đúng chỗ `table_path` trỏ tới; trả thư mục `scripts`."""
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        scripts = tmp / "scripts"
        scripts.mkdir()
        target = xt_tiers.table_path(scripts)
        target.parent.mkdir(parents=True)
        target.with_name(name).write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
        return scripts

    def test_pin_matches_the_framework_table(self):
        """Bảng của khung đúng băm đã ghim; đổi bảng mà quên đặt lại `PIN` thì test này đỏ và in băm mới."""
        self.assertEqual(xt_tiers.digest(TABLE), xt_tiers.PIN, "đặt xt_tiers.PIN = python3 scripts/xt_tiers.py")
        self.assertTrue(xt.MODEL_TABLE.ok)

    def test_tables_are_derived_from_the_json(self):
        anthropic, openai = TABLE["vendors"]["anthropic"], TABLE["vendors"]["openai"]
        ranks = {tier: i for i, tier in enumerate(TABLE["tiers"], 1)}
        self.assertEqual(xt.MODEL_TABLE.by_alias, {anthropic[t]["alias"]: r for t, r in ranks.items()})
        self.assertEqual(xt.MODEL_TABLE.by_id, {openai[t]["id"]: r for t, r in ranks.items()})
        self.assertEqual(xt.MODEL_TIER, {**xt.MODEL_TABLE.by_alias, **xt.MODEL_TABLE.by_id})
        self.assertEqual(xt.model_vendor("opus"), "anthropic")
        self.assertEqual(xt.model_vendor("gpt-6.2-sol"), "openai")
        self.assertEqual(xt.model_vendor("gemini"), "google")  # họ nhận bằng tên, không có bậc

    def use_table(self, doc: dict[str, Any]) -> xt_tiers.Tiers:
        """Cho `xt.py` dùng bảng dựng từ `doc` (như khi bảng đó được ghim) cho tới hết test; trả bảng."""
        tiers = xt_tiers.build(doc)
        merged = {**tiers.by_alias, **tiers.by_id}
        patch = unittest.mock.patch.multiple(xt, MODEL_TABLE=tiers, MODEL_TIER=merged, MODEL_VENDOR=tiers.vendor)
        self.enterContext(patch)
        return tiers

    @staticmethod
    def acme(table: dict[str, Any]) -> dict[str, Any]:
        """`table` thêm nhà cung cấp `acme` chỉ khai ID (không bí danh), đủ bốn bậc."""
        doc = copy.deepcopy(table)
        names = ("lite", "mid", "pro", "ultra")
        doc["vendors"]["acme"] = {tier: {"id": f"acme-1-{n}"} for tier, n in zip(doc["tiers"], names)}
        return doc

    def test_new_vendor_is_recognised_without_touching_code(self):
        """AUD-HAR-727: nhà cung cấp mới chỉ khai ID vào được trần qua đường thật của `pr reviewed --clean` (nhận diện họ,
        năng lực, trần), không sửa mã; tiền tố chỉ nhận đúng tên nhà cung cấp của ID theo bảng."""
        tiers = self.use_table(self.acme(TABLE))
        self.assertEqual((tiers.by_id["acme-1-pro"], tiers.vendor["acme-1-ultra"]), (3, "acme"))

        def review(reviewer: str, author: str, effort: str | None = "high", author_effort: str | None = None):
            ns = unittest.mock.Mock(clean=True, reviewer_model=reviewer, author_model=author)
            ns.reviewer_effort, ns.author_effort = effort, author_effort
            record = {"clean": True, "reviewer_model": reviewer, "author_model": author}
            record.update(reviewer_effort=effort, author_effort=author_effort)
            return xt._review_models_error(ns), xt._ledger_clean_valid(record)

        for reviewer in ("acme-1-pro", "ACME-1-Pro", "acme/acme-1-pro"):
            for effort in ("high", "xhigh"):
                with self.subTest(reviewer=reviewer, effort=effort):
                    self.assertEqual(review(reviewer, "acme-1-ultra", effort, "max"), (None, True))
        self.assertEqual(review("acme-1-pro", "claude-fable-5-2"), (None, True))  # trần nhận mọi người viết
        self.assertIn("không nhận diện", review("openai/acme-1-pro", "acme-1-ultra")[0] or "")  # tiền tố sai nhà
        self.assertIn("bậc thấp hơn", review("acme-1-mid", "acme-1-pro")[0] or "")  # dưới trần: luật năng lực cũ
        self.assertEqual(review("acme-1-ultra", "acme-1-pro"), (None, False))  # bậc cao nhất: trần từ chối
        self.assertFalse(review("acme-1-pro", "acme-1-ultra", "max")[1])  # effort vượt trần: không còn ở trần
        keys = {"reviewer_model_family": "acme-1-pro", "author_model_family": "acme-1-ultra", "reviewer_effort": "high"}
        self.assertIsNone(xt.review_family_config_error(keys))  # cấu hình xt.yaml đi cùng đường

    def test_every_vendor_must_declare_every_tier(self):
        """AUD-HAR-728: thêm bậc chỉ cho một nhà cung cấp, hay bỏ một bậc của nhà khác, làm bảng không hợp lệ (fail-closed):
        frontier của nhà kia không trượt xuống `top-1` mà vào trần."""
        extra = copy.deepcopy(TABLE)
        extra["tiers"].append("ultra")
        extra["vendors"]["anthropic"]["ultra"] = {"alias": "zenith", "id": "claude-zenith-6"}
        dropped = copy.deepcopy(TABLE)
        del dropped["vendors"]["openai"]["top"]
        empty_vendor = {**copy.deepcopy(TABLE), "vendors": {**TABLE["vendors"], "acme": {}}}
        # họ trùng giữa hai nhà (đủ bậc): nhà sau đè nhà trước nên đỉnh tính theo nhà bị lệch — phải bị từ chối
        dup_family = copy.deepcopy(TABLE)
        dup_family["vendors"]["acme"] = {
            "bottom": {"id": "acme-1-lite"},
            "top-2": {"id": "acme-1-mid"},
            "top-1": {"id": "acme-1-pro"},
            "top": {"alias": "fable", "id": "acme-1-ultra"},
        }
        for label, doc in (
            ("ultra chỉ anthropic", extra),
            ("openai bỏ top", dropped),
            ("nhà rỗng", empty_vendor),
            ("họ trùng giữa hai nhà", dup_family),
        ):
            with self.subTest(label):
                tiers = xt_tiers.build(doc)
                self.assertIs(tiers, xt_tiers.EMPTY)
                for model in ("gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "fable", "opus"):
                    self.assertFalse(xt_review_ceiling.at_ceiling(model, "high", tiers, xt.model_family), model)
        extra["vendors"]["openai"]["ultra"] = {"id": "gpt-7-nova"}
        self.assertTrue(xt_tiers.build(extra).ok)  # thêm bậc cho mọi nhà: hợp lệ
        self.assertEqual(xt_tiers.incomplete({}, []), [])

    def test_top_is_per_vendor(self):
        """AUD-HAR-728: đỉnh và `top-1` tính theo từng nhà cung cấp, kể cả với bảng dựng tay không qua `build`."""
        tiers = self.use_table(self.acme(TABLE))  # `xt.model_family` nhận `acme-1-*`
        uneven = xt_tiers.Tiers(  # anthropic thêm bậc thứ năm, openai và acme không: `build` từ chối, ở đây dựng tay
            {**tiers.by_alias, "zenith": 5}, tiers.by_id, {**tiers.vendor, "zenith": "anthropic"}, True
        )
        family = xt.model_family
        self.assertTrue(xt_review_ceiling.at_ceiling("fable", "high", uneven, family))  # anthropic: top-1 nay là fable
        self.assertFalse(xt_review_ceiling.at_ceiling("opus", "high", uneven, family))
        self.assertFalse(xt_review_ceiling.at_ceiling("gpt-6.2-astra", "high", uneven, family))  # openai: vẫn đỉnh
        self.assertTrue(xt_review_ceiling.is_top_model("gpt-6.2-astra", uneven, family))
        self.assertTrue(xt_review_ceiling.at_ceiling("gpt-6.2-sol", "high", uneven, family))
        self.assertTrue(xt_review_ceiling.at_ceiling("acme-1-pro", "high", uneven, family))
        self.assertIn(
            "bậc cao nhất", xt_review_ceiling.reviewer_ceiling_error(self.clean("gpt-6.2-astra"), uneven, family)
        )
        self.assertIsNone(xt_review_ceiling.reviewer_ceiling_error(self.clean("gpt-6.2-sol"), uneven, family))

    @staticmethod
    def clean(model: str) -> unittest.mock.Mock:
        return unittest.mock.Mock(clean=True, reviewer_effort="high", reviewer_model=model)

    def test_digest_ignores_prose_and_prices_but_not_tiers(self):
        doc = copy.deepcopy(TABLE)
        doc["note"], doc["as_of"] = "đổi chữ", "2099-01-01"
        doc["vendors"]["openai"]["top-1"]["price"] = "99/99"
        self.assertEqual(xt_tiers.digest(doc), xt_tiers.digest(TABLE))
        doc["vendors"]["openai"]["top-1"]["id"] = "gpt-6.2-sol-x"  # đổi ID = đổi luật review
        self.assertNotEqual(xt_tiers.digest(doc), xt_tiers.digest(TABLE))

    def test_load_accepts_pinned_table_and_fails_closed_otherwise(self):
        good = self.install_table(TABLE)
        self.assertTrue(xt_tiers.load(good).ok)
        tampered = copy.deepcopy(TABLE)
        tampered["vendors"]["openai"]["top-2"]["id"] = "gpt-6.1-terra"  # đổi vai/bậc: dự án tự nâng model của mình
        tampered["vendors"]["openai"]["top-1"], tampered["vendors"]["openai"]["top-2"] = (
            tampered["vendors"]["openai"]["top-2"],
            tampered["vendors"]["openai"]["top-1"],
        )
        for label, scripts in (
            ("lệch băm", self.install_table(tampered)),
            ("không phải JSON", self.install_table("không phải JSON")),
            ("không phải object", self.install_table("[]")),
            ("bậc không băm được", self.install_table({"tiers": [["top"]], "vendors": {"anthropic": {}}})),
            ("lồng quá sâu", self.install_table("[" * 100000)),
            ("thiếu bảng", self.install_table(TABLE, name="khac.json")),
        ):
            with self.subTest(label):
                tiers = xt_tiers.load(scripts)
                self.assertFalse(tiers.ok)
                self.assertEqual((tiers.by_alias, tiers.by_id), ({}, {}))
                self.assertEqual(tiers.vendor, xt_tiers.NAME_VENDORS)

    def test_malformed_entries_are_skipped(self):
        for doc in ({}, {"tiers": "x", "vendors": {}}, {"tiers": ["top"], "vendors": []}):
            self.assertEqual(xt_tiers._entries(doc), [], doc)
        self.assertEqual(xt_tiers.canonical({"tiers": "x"}), xt_tiers.canonical({}))  # `tiers` hỏng coi như rỗng
        doc = {
            "tiers": ["top"],
            "vendors": {"a": [], "b": {"top": "x"}, "c": {"top": {"id": ""}}, "d": {"top": {"id": "m"}}},
        }
        self.assertEqual(xt_tiers._entries(doc), [("d", "m", 1, "m")])

    def test_main_prints_the_digest(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(xt_tiers.main(), 0)
        self.assertEqual(out.getvalue().strip(), xt_tiers.PIN)
        run = subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "xt_tiers.py")], capture_output=True, text=True
        )
        self.assertEqual((run.returncode, run.stdout.strip()), (0, xt_tiers.PIN))

    def test_empty_table_rejects_clean_reviews_instead_of_crashing(self):
        """Bảng rỗng (fail-closed): không có bậc thì không biết trần — `at_ceiling` False, review sạch bị từ chối có lý do,
        `--blocking`/`--inconclusive` vẫn qua; trước đây `max()` của bảng rỗng ném ValueError."""
        family, empty = xt.model_family, xt_tiers.EMPTY
        self.assertFalse(xt_review_ceiling.at_ceiling("opus", "high", empty, family))
        clean = self.clean("gpt-5")
        err = xt_review_ceiling.reviewer_ceiling_error(clean, empty, family)
        self.assertIn("ADR-0134", err or "")
        clean.clean = False
        self.assertIsNone(xt_review_ceiling.reviewer_ceiling_error(clean, empty, family))

    def test_xt_runs_alone_with_an_empty_table(self):
        """`xt.py` chép riêng (thiếu `xt_tiers.py` và bảng) vẫn chạy: bảng rỗng, không văng lỗi (fail-closed)."""
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (tmp / "scripts").mkdir()
        (tmp / "scripts" / "xt.py").write_bytes((ROOT / "scripts" / "xt.py").read_bytes())
        code = "import sys; sys.path.insert(0, sys.argv[1]); import xt; print(xt.MODEL_TABLE.ok, xt.MODEL_TIER)"
        run = subprocess.run(
            [sys.executable, "-c", code, str(tmp / "scripts")], capture_output=True, text=True, cwd=tmp
        )
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "False {}"), run.stderr)

    def test_doctor_warns_when_table_is_empty_and_is_silent_otherwise(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))

        def finding(*parts: str) -> tuple[str, ...]:
            return parts

        self.assertEqual(xt_review_ceiling.doctor_findings(finding, base, {}), [])
        found = xt_review_ceiling.doctor_findings(finding, base, {}, False)
        self.assertEqual([f[1] for f in found], ["warn"])
        self.assertIn("ADR-0134", found[0][2])
        for cause in ("thiếu bậc", "họ trùng", "không có mục hợp lệ"):  # AUD-HAR-739: đủ các lý do bảng rỗng
            self.assertIn(cause, found[0][2])
        self.assertIn("họ trùng", xt_review_ceiling.reviewer_ceiling_error(self.clean("opus"), xt_tiers.EMPTY, str))

    def test_vendors_without_valid_entries_fail_closed(self):
        """AUD-HAR-741: bảng có `vendors` nhưng không mục nào hợp lệ không được `ok` với bảng rỗng — `doctor` phải báo."""
        for doc in ({"tiers": TABLE["tiers"], "vendors": {"x": {}}}, {"tiers": TABLE["tiers"], "vendors": {}}, {}):
            with self.subTest(doc=doc):
                tiers = xt_tiers.build(doc)
                self.assertIs(tiers, xt_tiers.EMPTY)
                self.assertFalse(tiers.ok)

    def test_fallback_family_never_yields_a_table_id(self):
        """AUD-HAR-738: ID chỉ gồm chữ cái không lọt luật tiền tố qua nhánh dự phòng (bỏ số và dấu) của `model_family`."""
        doc = copy.deepcopy(TABLE)
        doc["vendors"]["acme"] = {t: {"id": f"acme{n}"} for t, n in zip(doc["tiers"], ("lite", "mid", "pro", "ultra"))}
        self.use_table(doc)
        for name in ("acmepro", "ACMEPRO", "acme/acmepro"):
            self.assertEqual(xt.model_family(name), "acmepro", name)
        for name in ("openai/acmepro", "evil/acmepro", "a-c-m-e-p-r-o", "acme-pro"):
            with self.subTest(name=name):
                self.assertNotIn(xt.model_family(name), xt.MODEL_TABLE.by_id)
                ns = unittest.mock.Mock(clean=True, reviewer_model=name, author_model="acmeultra")
                ns.reviewer_effort, ns.author_effort = "high", None
                self.assertIn("không nhận diện", xt._review_models_error(ns) or "")
        self.assertEqual((xt.model_family("Claude Opus 5.5"), xt.model_family("llama3")), ("opus", "llama"))
        self.assertEqual(xt.model_family("mystery-7"), "mystery")  # tên lạ ngoài bảng: dự phòng như cũ

    def test_short_top_id_does_not_make_every_model_frontier(self):
        """AUD-HAR-740: ID đỉnh không có đoạn chữ ≥ 4 (`zz-9`) không được làm mọi reviewer thành bậc cao nhất."""
        doc = copy.deepcopy(TABLE)
        doc["vendors"]["zz"] = {t: {"id": f"zz-{n}"} for t, n in zip(doc["tiers"], (1, 3, 5, 9))}
        tiers = self.use_table(doc)
        family = xt.model_family
        self.assertTrue(xt_review_ceiling.is_top_model("zz-9", tiers, family))
        self.assertTrue(xt_review_ceiling.is_top_model("vendor/ZZ 9", tiers, family))  # biến thể tự ghi vẫn bị nhận
        for model in ("gpt-6.2-sol", "opus", "zz-5"):
            self.assertFalse(xt_review_ceiling.is_top_model(model, tiers, family), model)
        self.assertTrue(xt_review_ceiling.at_ceiling("zz-5", "high", tiers, family))


if __name__ == "__main__":
    unittest.main()
