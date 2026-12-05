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

    def test_new_vendor_is_recognised_without_touching_code(self):
        """Thêm nhà cung cấp vào bảng (đúng thang) là đủ: có họ, bậc, nhà cung cấp; reviewer `top-1` của họ vào được trần."""
        doc = copy.deepcopy(TABLE)
        doc["vendors"]["acme"] = {
            "bottom": {"id": "acme-s"},
            "top-2": {"id": "acme-m"},
            "top-1": {"alias": "boa", "id": "acme-l"},
            "top": {"id": "acme-xl"},
        }
        tiers = xt_tiers.build(doc)
        self.assertEqual((tiers.by_alias["boa"], tiers.by_id["acme-xl"], tiers.by_id["acme-m"]), (3, 4, 2))
        self.assertNotIn("acme-l", tiers.by_id)  # mục có bí danh: họ là bí danh, không phải ID
        self.assertEqual((tiers.vendor["boa"], tiers.vendor["acme-xl"]), ("acme", "acme"))
        merged = {**tiers.by_alias, **tiers.by_id}

        def family(name: str) -> str | None:
            return name if name in merged else None

        for effort in ("high", "xhigh"):
            self.assertTrue(xt_review_ceiling.at_ceiling("boa", effort, merged, family), effort)
        self.assertFalse(xt_review_ceiling.at_ceiling("boa", "max", merged, family))
        self.assertFalse(xt_review_ceiling.at_ceiling("acme-xl", "xhigh", merged, family))  # frontier
        self.assertFalse(xt_review_ceiling.at_ceiling("acme-m", "xhigh", merged, family))  # top-2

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
        family = xt_tiers.EMPTY.by_alias.get
        self.assertFalse(xt_review_ceiling.at_ceiling("opus", "high", {}, family))
        clean = unittest.mock.Mock(clean=True, reviewer_effort="high", reviewer_model="gpt-5")
        err = xt_review_ceiling.reviewer_ceiling_error(clean, {}, family)
        self.assertIn("ADR-0134", err or "")
        clean.clean = False
        self.assertIsNone(xt_review_ceiling.reviewer_ceiling_error(clean, {}, family))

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


if __name__ == "__main__":
    unittest.main()
