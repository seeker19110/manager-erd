#!/usr/bin/env python3
"""Read-only probes of the current X-Templates review decision functions.

Run with Python >=3.13:
  python3.13 review_runtime_probe.py /absolute/path/to/X-Templates

This script imports the existing repository, patches only in-memory reads, and
does not invoke merge, review publication, GitHub, or state mutation commands.
It is an audit demonstrator, not a replacement for the project's test suite.
Source baseline: 64ed03c924a0e3172a49d642bbbe7077c3f4db9e.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    args = parser.parse_args()
    repository = args.repository.resolve()
    if not (repository / "scripts" / "xt.py").is_file():
        parser.error("repository must contain scripts/xt.py")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repository / "scripts"))
    import xt

    revision = subprocess.check_output(["git", "-C", str(repository), "rev-parse", "HEAD"], text=True).strip()
    head, old_head = "a" * 40, "b" * 40
    paths = [
        "xt.yaml",
        "xt.yaml.backup",
        ".claude/settings.json",
        ".claude/settings.json.example",
        ".github/workflows/readme.md",
        "docs/xt.yaml",
        "scripts/xt.py",
    ]
    with patch.object(xt, "_committed_xt_keys", return_value={"merge_review": "optional"}):
        immediate = xt.immediate_effect_paths(repository, "HEAD", paths, "")

    pull = {
        "number": 1,
        "headRefOid": head,
        "baseRefName": "main",
        "state": "OPEN",
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "mergeStateStatus": "CLEAN",
        "statusCheckRollup": [{"__typename": "StatusContext", "context": "ci", "state": "SUCCESS"}],
        "files": [{"path": "src/auth/login.py", "additions": 12, "deletions": 2}],
        "xtReviews": [{"head": head, "clean": False, "at": "2026-11-30T00:00:00Z"}],
    }
    optional = xt.optional_review_decision(pull, 3, [], True, "harden")
    scope = "c" * 64
    review = {"head": old_head, "clean": True, "at": "2026-11-30T00:00:00Z", "scope": scope}
    current = {"head": head, "lane": "chuẩn", "head_scope": scope, "base_merge_of": []}
    equal_scope_without_chain = xt.review_gate(current, [review])["state"]
    equal_scope_with_chain = xt.review_gate({**current, "base_merge_of": [old_head]}, [review])["state"]
    changed_scope_with_chain = xt.review_gate(
        {**current, "base_merge_of": [old_head], "head_scope": "d" * 64}, [review]
    )["state"]
    same_head_changed_scope = xt.review_gate(current, [{**review, "head": head, "scope": "d" * 64}])["state"]

    assert "xt.yaml.backup" in immediate
    assert ".claude/settings.json.example" in immediate
    assert ".github/workflows/readme.md" in immediate
    assert optional["high_risk"] and optional["eligible"] and optional["review"] == "optional"
    assert equal_scope_without_chain == "missing"
    assert equal_scope_with_chain == "ok"
    assert changed_scope_with_chain == "missing"
    assert same_head_changed_scope == "ok"
    result = {
        "repository_revision": revision,
        "expected_baseline_revision": "64ed03c924a0e3172a49d642bbbe7077c3f4db9e",
        "immediate_paths": {
            "flagged": immediate,
            "source": "scripts/xt.py:7228-7267",
            "interpretation": "File entries currently use prefix matching; suffix lookalikes trigger early review.",
        },
        "optional_high_risk_with_blocking_mark": {
            "verdict": optional["verdict"],
            "review": optional["review"],
            "eligible": optional["eligible"],
            "high_risk": optional["high_risk"],
            "source": "scripts/xt.py:13053-13069",
            "interpretation": "Intentional ADR-0079 semantics; this is not proof that the change is safe.",
        },
        "review_evidence": {
            "same_head_changed_scope": same_head_changed_scope,
            "new_head_equal_scope_no_merge_chain": equal_scope_without_chain,
            "new_head_equal_scope_with_merge_chain": equal_scope_with_chain,
            "new_head_changed_scope_with_merge_chain": changed_scope_with_chain,
            "source": "scripts/xt.py:17671-17689; tests/test_review_scope.py",
            "interpretation": "Scope equality alone cannot reuse evidence; same-head scope is currently ignored by design.",
        },
        "status": "all current-behavior assertions passed",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
