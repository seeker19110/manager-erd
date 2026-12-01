"""Bộ kiểm bằng chứng trần: ca tốt chạy, ca xấu (thiếu nguồn, sai identity/head/digest, live lệch) phải đỏ."""

import contextlib
import copy
import io
import json
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests_e2e import verify_ceiling_evidence as ev

HEAD = "a" * 40
OTHER = "b" * 40
DIGEST = "c" * 64
REPO = "acme/core"
AT = "2026-12-01T10:00:00Z"
PRODUCTS = ["acme/one", "acme/two"]


def drill() -> dict:
    ops = [
        {
            "op": op,
            "target": target,
            "ref": "refs/tags/v1.0.0",
            "command": f"gh api -X {op}",
            "exit_code": 1,
            "expected": "denied",
            "observed": "denied",
            "at": AT,
        }
        for op in ("create", "update", "delete")
        for target in ("tag", "asset")
    ]
    return {
        "schema": 1,
        "kind": "tag-drill",
        "repo": REPO,
        "captured_at": AT,
        "identity": {"login": "owner", "permission": "admin"},
        "ref": "refs/tags/v1.0.0",
        "head": HEAD,
        "ruleset": {"id": 7, "enforcement": "active"},
        "operations": ops,
    }


def pilot() -> dict:
    stages = [{"name": n, "status": "ok", "at": AT, "source": f"src-{n}"} for n in ev.PILOT_STAGES]
    receipt = {"subject": {"head": HEAD, "digest": DIGEST}, "finished": AT}
    return {
        "schema": 1,
        "kind": "pilot",
        "repo": "acme/hotel",
        "captured_at": AT,
        "head": HEAD,
        "digest": DIGEST,
        "stages": stages,
        "incidents": [],
        "receipts": {"production": receipt, "rollback": copy.deepcopy(receipt)},
        "ci": {"repo": "acme/hotel", "head": HEAD, "conclusion": "success"},
        "browser": {"result": "passed", "head": HEAD, "digest": DIGEST},
        "slice_ledger": {"head": HEAD, "slice": "PLAN-x/T-1"},
        "testers": ["tester-0123abcd"],
    }


def rollout() -> dict:
    rows = [
        {
            "repo": name,
            "pr": {"number": i + 1, "merged": True, "head": HEAD},
            "ci": {"head": HEAD, "conclusion": "success"},
            "manifest": {"version": "3.40.0", "hash": DIGEST},
        }
        for i, name in enumerate(PRODUCTS)
    ]
    return {
        "schema": 1,
        "kind": "rollout",
        "repo": REPO,
        "captured_at": AT,
        "release": {"tag": "v3.40.0", "version": "3.40.0", "head": HEAD, "artifact_sha256": DIGEST},
        "repos": rows,
    }


def live_source() -> dict:
    ok = {"check_runs": [{"conclusion": "success"}]}
    table = {
        f"repos/{REPO}/rulesets/7": {"enforcement": "active"},
        f"repos/{REPO}/git/ref/refs/tags/v1.0.0": {"object": {"sha": HEAD}},
        "user": {"login": "owner"},
        "repos/acme/hotel/commits/" + HEAD + "/check-runs": ok,
        f"repos/{REPO}/releases/tags/v3.40.0": {"tag_name": "v3.40.0"},
        f"repos/{REPO}/git/ref/tags/v3.40.0": {"object": {"sha": HEAD}},
    }
    for i, name in enumerate(PRODUCTS):
        table[f"repos/{name}/pulls/{i + 1}"] = {"merged": True, "head": {"sha": HEAD}}
        table[f"repos/{name}/commits/{HEAD}/check-runs"] = ok
    return table


class Case(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.registry = self.root / "registry.json"
        self.registry.write_text(json.dumps({"products": [{"repo": r} for r in PRODUCTS]}), encoding="utf-8")
        self.table = live_source()
        self.calls = []

    def fetch(self, path):
        self.calls.append(path)
        value = self.table[path]
        if isinstance(value, Exception):
            raise value
        return value

    def bad(self, call, data, message, fetch="live"):
        source = self.fetch if fetch == "live" else None
        with self.assertRaises(ev.EvidenceError) as caught:
            call(data, source)
        self.assertIn(message, str(caught.exception))


class TagDrillTest(Case):
    def test_good_offline_and_live(self):
        self.assertIn("6 thao tác", ev.verify_tag_drill(drill()))
        self.assertIn("6 thao tác", ev.verify_tag_drill(drill(), self.fetch))
        self.assertEqual(len(self.calls), 3)

    def test_envelope_errors(self):
        for mutate, message in (
            (lambda d: d.update(schema=2), "schema"),
            (lambda d: d.update(schema=True), "schema"),
            (lambda d: d.update(kind="pilot"), "kind"),
            (lambda d: d.update(captured_at="hôm qua"), "captured_at"),
            (lambda d: d.update(repo="khong-co-gach"), "repo"),
            (lambda d: d.pop("repo"), "Thiếu repo"),
            (lambda d: d.update(repo="  "), "Thiếu repo"),
            (lambda d: d.update(identity=None), "identity"),
            (lambda d: d["identity"].update(permission="root"), "permission"),
            (lambda d: d["identity"].pop("login"), "login"),
            (lambda d: d.update(head="abc"), "head"),
            (lambda d: d.pop("ref"), "Thiếu ref"),
            (lambda d: d.update(ruleset=[]), "ruleset"),
            (lambda d: d["ruleset"].update(id="7"), "ruleset.id"),
            (lambda d: d["ruleset"].update(enforcement="evaluate"), "active"),
            (lambda d: d.update(operations=[]), "operations"),
            (lambda d: d.update(operations="x"), "operations"),
        ):
            with self.subTest(message=message):
                data = drill()
                mutate(data)
                self.bad(ev.verify_tag_drill, data, message, fetch=None)

    def test_operation_errors(self):
        for mutate, message in (
            (lambda o: o.update(op="rename"), "không thuộc"),
            (lambda o: o.update(ref="refs/tags/khac"), "ref khác"),
            (lambda o: o.pop("command"), "command"),
            (lambda o: o.pop("at"), "at"),
            (lambda o: o.pop("exit_code"), "mã thoát"),
            (lambda o: o.update(exit_code="1"), "mã thoát"),
            (lambda o: o.update(expected="allowed", observed="allowed"), "mong đợi bị chặn"),
            (lambda o: o.update(observed="allowed"), "quan sát khác"),
            (lambda o: o.update(exit_code=0), "mã thoát là 0"),
        ):
            with self.subTest(message=message):
                data = drill()
                mutate(data["operations"][0])
                self.bad(ev.verify_tag_drill, data, message, fetch=None)
        data = drill()
        data["operations"][0] = "không phải object"
        self.bad(ev.verify_tag_drill, data, "operations[]", fetch=None)

    def test_missing_or_duplicate_operation(self):
        data = drill()
        data["operations"].pop()
        self.bad(ev.verify_tag_drill, data, "Thiếu hoặc trùng", fetch=None)
        data = drill()
        data["operations"].append(copy.deepcopy(data["operations"][0]))
        self.bad(ev.verify_tag_drill, data, "Thiếu hoặc trùng", fetch=None)

    def test_live_mismatch(self):
        cases = (
            (f"repos/{REPO}/rulesets/7", {"enforcement": "disabled"}, "Ruleset live"),
            (f"repos/{REPO}/git/ref/refs/tags/v1.0.0", {"object": {"sha": OTHER}}, "SHA của ref"),
            (f"repos/{REPO}/git/ref/refs/tags/v1.0.0", {}, "object của ref"),
            ("user", {"login": "ke-la"}, "Identity live"),
            ("user", OSError("mất mạng"), "Không đọc được nguồn live"),
            ("user", ["không phải object"], "Phản hồi live"),
            ("user", ValueError("JSON hỏng"), "JSON hỏng"),
            ("user", subprocess.TimeoutExpired("gh", 1), "Không đọc được"),
        )
        for path, value, message in cases:
            with self.subTest(path=path, message=message):
                self.table = live_source()
                self.table[path] = value
                self.bad(ev.verify_tag_drill, drill(), message)


class PilotTest(Case):
    def test_good_offline_and_live(self):
        self.assertIn("8 giai đoạn", ev.verify_pilot(pilot()))
        self.assertIn("8 giai đoạn", ev.verify_pilot(pilot(), self.fetch))

    def test_open_states_without_events_are_allowed(self):
        data = pilot()
        data["stages"][-1].update(status="window_open", at=None)
        data["stages"][-1].pop("source")
        ev.verify_pilot(data)
        data["stages"][-1]["status"] = "no_events"
        ev.verify_pilot(data)

    def test_fabricated_incident_is_rejected(self):
        data = pilot()
        data["stages"][-1].update(status="no_events", at=None)
        data["incidents"] = [{"id": "giả"}]
        self.bad(ev.verify_pilot, data, "mà vẫn khai incident", fetch=None)
        data = pilot()
        data["incidents"] = [{"id": "thật"}]
        ev.verify_pilot(data)

    def test_errors(self):
        for mutate, message in (
            (lambda d: d["stages"].pop(), "giai đoạn pilot"),
            (lambda d: d["stages"].reverse(), "giai đoạn pilot"),
            (lambda d: d["stages"][0].update(status="skipped"), "trạng thái lạ"),
            (lambda d: d["stages"][0].pop("source"), "source"),
            (lambda d: d["stages"][0].update(at="x"), "at"),
            (lambda d: d["stages"][0].update(status="no_events"), "at phải null"),
            (lambda d: d.pop("incidents"), "incidents"),
            (lambda d: d.update(digest="d" * 63), "digest"),
            (lambda d: d["receipts"].pop("rollback"), "receipts.rollback"),
            (lambda d: d["receipts"]["production"]["subject"].update(head=OTHER), "Receipt production khác head"),
            (lambda d: d["receipts"]["rollback"]["subject"].update(digest="d" * 64), "Receipt rollback khác digest"),
            (lambda d: d["receipts"]["production"].pop("finished"), "finished"),
            (lambda d: d["ci"].update(repo="acme/khac"), "CI thuộc repo"),
            (lambda d: d["ci"].update(head=OTHER), "CI thuộc repo"),
            (lambda d: d["ci"].update(conclusion="failure"), "CI ở head"),
            (lambda d: d["browser"].update(result="failed"), "trình duyệt chưa qua"),
            (lambda d: d["browser"].update(digest="d" * 64), "khác head/digest"),
            (lambda d: d["browser"].update(head=OTHER), "khác head/digest"),
            (lambda d: d["slice_ledger"].update(head=OTHER), "Sổ lát"),
            (lambda d: d["slice_ledger"].pop("slice"), "slice"),
            (lambda d: d.update(testers=[]), "testers"),
            (lambda d: d.update(testers=["Nguyễn Văn A"]), "ẩn danh"),
            (lambda d: d.update(testers=[7]), "ẩn danh"),
        ):
            with self.subTest(message=message):
                data = pilot()
                mutate(data)
                self.bad(ev.verify_pilot, data, message, fetch=None)

    def test_live_mismatch(self):
        path = f"repos/acme/hotel/commits/{HEAD}/check-runs"
        for value, message in (
            ({"check_runs": []}, "không có check-run"),
            ({}, "không có check-run"),
            ({"check_runs": [{"conclusion": "success"}, {"conclusion": "failure"}]}, "CI live đỏ"),
            ({"check_runs": ["x"]}, "CI live đỏ"),
        ):
            with self.subTest(message=message):
                self.table[path] = value
                self.bad(ev.verify_pilot, pilot(), message)


class RolloutTest(Case):
    def run_rollout(self, data, fetch=True):
        return ev.verify_rollout(data, self.fetch if fetch else None, self.registry)

    def test_good(self):
        self.assertIn("2/2 repo", self.run_rollout(rollout(), fetch=False))
        self.assertIn("2/2 repo", self.run_rollout(rollout()))

    def test_errors(self):
        for mutate, message in (
            (lambda d: d["release"].pop("tag"), "tag"),
            (lambda d: d["release"].update(head="x"), "head"),
            (lambda d: d["release"].update(artifact_sha256="x"), "artifact_sha256"),
            (lambda d: d.update(repos=[]), "repos"),
            (lambda d: d["repos"][0]["pr"].update(merged=False), "chưa merge"),
            (lambda d: d["repos"][0]["pr"].update(number="1"), "chưa merge"),
            (lambda d: d["repos"][0]["ci"].update(head=OTHER), "CI chưa xanh"),
            (lambda d: d["repos"][0]["ci"].update(conclusion="failure"), "CI chưa xanh"),
            (lambda d: d["repos"][0]["manifest"].update(version="3.39.0"), "phiên bản release"),
            (lambda d: d["repos"][0]["manifest"].update(hash="d" * 64), "hash manifest"),
            (lambda d: d["repos"][0].pop("pr"), "pr"),
            (lambda d: d["repos"].pop(), "thiếu ['acme/two']"),
            (lambda d: d["repos"].append(dict(d["repos"][0], repo="acme/ngoai")), "thừa ['acme/ngoai']"),
            (lambda d: d["repos"].append(copy.deepcopy(d["repos"][0])), "trùng"),
        ):
            with self.subTest(message=message):
                data = rollout()
                mutate(data)
                with self.assertRaises(ev.EvidenceError) as caught:
                    self.run_rollout(data, fetch=False)
                self.assertIn(message, str(caught.exception))

    def test_live_mismatch(self):
        cases = (
            (f"repos/{REPO}/releases/tags/v3.40.0", {"tag_name": "v9"}, "Release live"),
            (f"repos/{REPO}/git/ref/tags/v3.40.0", {"object": {"sha": OTHER}}, "SHA tag live"),
            ("repos/acme/one/pulls/1", {"merged": False, "head": {"sha": HEAD}}, "PR live chưa merge"),
            ("repos/acme/one/pulls/1", {"merged": True, "head": {"sha": OTHER}}, "head PR live"),
            (f"repos/acme/one/commits/{HEAD}/check-runs", {"check_runs": []}, "không có check-run"),
            (f"repos/acme/one/commits/{HEAD}/check-runs", {"check_runs": [{"conclusion": "neutral"}]}, "CI live đỏ"),
            ("repos/acme/two/pulls/2", OSError("404"), "Không đọc được"),
        )
        for path, value, message in cases:
            with self.subTest(path=path, message=message):
                self.table = live_source()
                self.table[path] = value
                with self.assertRaises(ev.EvidenceError) as caught:
                    self.run_rollout(rollout())
                self.assertIn(message, str(caught.exception))

    def test_registry_errors(self):
        for content, message in (
            ("{", "Registry không phải JSON"),
            ("[]", "Registry phải là object"),
            ('{"products": 1}', "thiếu products"),
            ('{"products": []}', "rỗng"),
            ('{"products": [{"repo": "a/b"}, {"repo": "a/b"}]}', "rỗng hoặc có repo trùng"),
            ('{"products": [{"repo": "a/b"}, 5]}', "rỗng hoặc có repo trùng"),
        ):
            with self.subTest(content=content):
                self.registry.write_text(content, encoding="utf-8")
                with self.assertRaises(ev.EvidenceError) as caught:
                    ev.registry_repos(self.registry)
                self.assertIn(message, str(caught.exception))


class CliTest(Case):
    def run_cli(self, kind, data, *extra, fetch=None):
        path = self.root / f"{kind}.json"
        if isinstance(data, str):
            path.write_text(data, encoding="utf-8")
        elif data is not None:
            path.write_text(json.dumps(data), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        argv = [kind, str(path), "--registry", str(self.registry), *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ev.main(argv, fetch or self.fetch)
        return code, out.getvalue(), err.getvalue()

    def test_each_kind_live_and_offline(self):
        for kind, data in (("tag-drill", drill()), ("pilot", pilot()), ("rollout", rollout())):
            with self.subTest(kind=kind):
                code, out, _ = self.run_cli(kind, data)
                self.assertEqual((code, "Đã đối chiếu live" in out), (0, True))
                code, out, _ = self.run_cli(kind, data, "--offline")
                self.assertEqual((code, "CHƯA đối chiếu live" in out), (0, True))

    def test_failures_exit_one(self):
        code, _, err = self.run_cli("pilot", dict(pilot(), digest="d" * 63))
        self.assertEqual((code, "chưa đạt" in err), (1, True))
        code, _, err = self.run_cli("pilot", "{không phải json")
        self.assertEqual((code, "không phải JSON" in err), (1, True))
        code, _, err = self.run_cli("pilot", "[]")
        self.assertEqual((code, "phải là object" in err), (1, True))
        code, _, err = self.run_cli("pilot", None)
        self.assertEqual((code, "chưa đạt" in err), (1, True))
        code, _, err = self.run_cli("tag-drill", "﻿{}")
        self.assertEqual(code, 1)

    def test_default_fetch_is_read_only_gh_get(self):
        done = subprocess.CompletedProcess([], 0, stdout='{"login": "owner"}', stderr="")
        with mock.patch.object(ev.subprocess, "run", return_value=done) as run:
            self.assertEqual(ev.gh_get("user"), {"login": "owner"})
        self.assertEqual(run.call_args.args[0], ["gh", "api", "--method", "GET", "user"])
        failed = subprocess.CompletedProcess([], 4, stdout="", stderr="")
        with mock.patch.object(ev.subprocess, "run", return_value=failed):
            with self.assertRaises(OSError):
                ev.gh_get("user")

    def test_main_uses_gh_get_by_default(self):
        path = self.root / "d.json"
        path.write_text(json.dumps(drill()), encoding="utf-8")
        with mock.patch.object(ev, "gh_get", side_effect=OSError("không có gh")):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = ev.main(["tag-drill", str(path)], ev.gh_get)
        self.assertEqual((code, "Không đọc được" in err.getvalue()), (1, True))

    def test_script_entry_point(self):
        path = self.root / "bằng-chứng.json"
        path.write_text("{}", encoding="utf-8")
        script = Path(ev.__file__)
        with mock.patch.object(sys, "argv", [str(script), "pilot", str(path), "--offline"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(caught.exception.code, 1)

    def test_empty_evidence_with_unicode_path(self):
        path = self.root / "bằng-chứng.json"
        path.write_text("{}", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ev.main(["rollout", str(path), "--offline"], None), 1)


if __name__ == "__main__":
    unittest.main()
