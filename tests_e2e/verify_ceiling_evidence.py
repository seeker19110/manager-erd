"""Bộ kiểm bằng chứng trần chất lượng: tag-drill, pilot, rollout (SPEC-ceiling-evidence).

Chỉ đọc bằng chứng đã lưu rồi đối chiếu trạng thái live qua API chỉ đọc (GET). Không tạo, không sửa, không xoá gì ở
đích. Thiếu nguồn, sai identity/head/digest hoặc nguồn live lỗi thì đỏ.
"""

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

Fetch = Callable[[str], Any]

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
TESTER_RE = re.compile(r"^tester-[0-9a-f]{8}$")
DRILL_OPS = {(op, target) for op in ("create", "update", "delete") for target in ("tag", "asset")}
PILOT_STAGES = (
    "brief",
    "options",
    "prototype",
    "ui_gate",
    "task_trial",
    "production",
    "rollback",
    "monitoring",
)
OPEN_STATES = ("no_events", "window_open")
DEFAULT_REGISTRY = Path(__file__).resolve().parents[1] / "docs" / "ops" / "registry.json"


class EvidenceError(ValueError):
    """Bằng chứng thiếu, sai hoặc lệch trạng thái live."""


def require(ok: bool, message: str) -> None:
    if not ok:
        raise EvidenceError(message)


def obj(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise EvidenceError(f"{name} phải là object")
    return value


def text(data: dict[str, Any], key: str, pattern: re.Pattern[str] | None = None) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise EvidenceError(f"Thiếu {key}")
    require(pattern is None or pattern.match(value) is not None, f"{key} sai định dạng")
    return value


def items(data: dict[str, Any], key: str) -> list[Any]:
    value = data.get(key)
    if not isinstance(value, list) or not value:
        raise EvidenceError(f"Thiếu danh sách {key}")
    return value


def all_green(runs: Any, name: str) -> None:
    """Có ít nhất một check-run và mọi check-run đều `success`."""
    if not isinstance(runs, list) or not runs:
        raise EvidenceError(f"{name}: không có check-run live")
    require(all(isinstance(r, dict) and r.get("conclusion") == "success" for r in runs), f"{name}: CI live đỏ")


def header(data: dict[str, Any], kind: str) -> str:
    require(type(data.get("schema")) is int and data["schema"] == 1, "Sai schema (cần 1)")
    require(data.get("kind") == kind, f"kind phải là {kind}")
    text(data, "captured_at", TIME_RE)
    return text(data, "repo", REPO_RE)


def identity(data: dict[str, Any]) -> str:
    who = obj(data.get("identity"), "identity")
    require(who.get("permission") in ("admin", "write", "read"), "identity.permission không hợp lệ")
    return text(who, "login")


def load(path: Path) -> dict[str, Any]:
    try:
        return obj(json.loads(path.read_text(encoding="utf-8")), "Bằng chứng")
    except json.JSONDecodeError as error:
        raise EvidenceError(f"Bằng chứng không phải JSON: {error}") from error


def live(fetch: Fetch, path: str) -> dict[str, Any]:
    """Một lần đọc live; lỗi nguồn thì đỏ."""
    try:
        return obj(fetch(path), f"Phản hồi live {path}")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise EvidenceError(f"Không đọc được nguồn live {path}: {error}") from error


def gh_get(path: str) -> Any:
    """Nguồn live mặc định: `gh api` với đúng phương thức GET."""
    result = subprocess.run(["gh", "api", "--method", "GET", path], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise OSError(f"gh api thoát mã {result.returncode}")
    return json.loads(result.stdout)


# --- tag-drill -------------------------------------------------------------------------------------------------


def check_drill_op(entry: Any, ref: str) -> tuple[str, str]:
    op = obj(entry, "operations[]")
    key = (str(op.get("op")), str(op.get("target")))
    require(key in DRILL_OPS, f"Thao tác {key} không thuộc tạo/sửa/xoá tag/asset")
    require(op.get("ref") == ref, f"Thao tác {key} nhắm ref khác {ref}")
    text(op, "command")
    text(op, "at", TIME_RE)
    code = op.get("exit_code")
    require(type(code) is int, f"Thao tác {key} thiếu mã thoát")
    require(op.get("expected") == "denied", f"Thao tác {key} phải mong đợi bị chặn")
    require(op.get("observed") == op.get("expected"), f"Thao tác {key}: quan sát khác mong đợi")
    require(code != 0, f"Thao tác {key} bị chặn nhưng mã thoát là 0")
    return key


def verify_tag_drill(data: dict[str, Any], fetch: Fetch | None = None) -> str:
    repo = header(data, "tag-drill")
    login = identity(data)
    ref = text(data, "ref")
    sha = text(data, "head", SHA_RE)
    ruleset = obj(data.get("ruleset"), "ruleset")
    require(type(ruleset.get("id")) is int, "Thiếu ruleset.id")
    require(ruleset.get("enforcement") == "active", "Ruleset chưa ở chế độ active")
    seen = [check_drill_op(entry, ref) for entry in items(data, "operations")]
    require(
        set(seen) == DRILL_OPS and len(seen) == len(DRILL_OPS), "Thiếu hoặc trùng thao tác tạo/sửa/xoá tag và asset"
    )
    if fetch is not None:
        live_ruleset = live(fetch, f"repos/{repo}/rulesets/{ruleset['id']}")
        require(live_ruleset.get("enforcement") == "active", "Ruleset live không active")
        live_ref = obj(live(fetch, f"repos/{repo}/git/ref/{ref}").get("object"), "object của ref live")
        require(live_ref.get("sha") == sha, "SHA của ref live khác bằng chứng")
        live_user = live(fetch, "user")
        require(live_user.get("login") == login, "Identity live khác identity trong bằng chứng")
    return f"tag-drill {repo} {ref}: {len(seen)} thao tác bị chặn đúng mong đợi"


# --- pilot -----------------------------------------------------------------------------------------------------


def check_stages(data: dict[str, Any]) -> None:
    stages = [obj(entry, "stages[]") for entry in items(data, "stages")]
    names = [str(stage.get("name")) for stage in stages]
    require(names == list(PILOT_STAGES), "Các giai đoạn pilot thiếu, thừa hoặc sai thứ tự")
    for stage in stages:
        status = stage.get("status")
        require(status in ("ok", *OPEN_STATES), f"Giai đoạn {stage['name']} có trạng thái lạ")
        if status == "ok":
            text(stage, "at", TIME_RE)
            text(stage, "source")
        else:
            require(stage.get("at") is None, f"Giai đoạn {stage['name']} chưa có sự kiện thì at phải null")
    monitoring = stages[-1]
    incidents = data.get("incidents")
    require(isinstance(incidents, list), "Thiếu danh sách incidents")
    require(monitoring["status"] == "ok" or incidents == [], "Theo dõi chưa có sự kiện mà vẫn khai incident")


def check_receipt(data: dict[str, Any], name: str, head: str, digest: str) -> None:
    receipt = obj(obj(data.get("receipts"), "receipts").get(name), f"receipts.{name}")
    subject = obj(receipt.get("subject"), f"receipts.{name}.subject")
    require(subject.get("head") == head, f"Receipt {name} khác head của pilot")
    require(subject.get("digest") == digest, f"Receipt {name} khác digest của pilot")
    text(receipt, "finished", TIME_RE)


def verify_pilot(data: dict[str, Any], fetch: Fetch | None = None) -> str:
    repo = header(data, "pilot")
    head = text(data, "head", SHA_RE)
    digest = text(data, "digest", DIGEST_RE)
    check_stages(data)
    for name in ("production", "rollback"):
        check_receipt(data, name, head, digest)
    ci = obj(data.get("ci"), "ci")
    require(ci.get("repo") == repo and ci.get("head") == head, "CI thuộc repo hoặc head khác pilot")
    require(ci.get("conclusion") == "success", "CI ở head của pilot chưa xanh")
    browser = obj(data.get("browser"), "browser")
    require(browser.get("result") == "passed", "Thử trình duyệt chưa qua")
    require(browser.get("head") == head and browser.get("digest") == digest, "Thử trình duyệt khác head/digest")
    ledger = obj(data.get("slice_ledger"), "slice_ledger")
    require(ledger.get("head") == head, "Sổ lát khác head của pilot")
    text(ledger, "slice")
    testers = items(data, "testers")
    require(all(isinstance(t, str) and TESTER_RE.match(t) for t in testers), "Người thử phải dùng mã ẩn danh")
    if fetch is not None:
        all_green(live(fetch, f"repos/{repo}/commits/{head}/check-runs").get("check_runs"), repo)
    return f"pilot {repo}@{head[:12]}: {len(PILOT_STAGES)} giai đoạn đối chiếu"


# --- rollout ---------------------------------------------------------------------------------------------------


def registry_repos(path: Path) -> set[str]:
    try:
        products = obj(json.loads(path.read_text(encoding="utf-8")), "Registry").get("products")
    except json.JSONDecodeError as error:
        raise EvidenceError(f"Registry không phải JSON: {error}") from error
    if not isinstance(products, list):
        raise EvidenceError("Registry thiếu products")
    repos = {p.get("repo") for p in products if isinstance(p, dict) and isinstance(p.get("repo"), str)}
    require(bool(repos) and len(repos) == len(products), "Registry rỗng hoặc có repo trùng/thiếu tên")
    return {str(repo) for repo in repos}


def check_rollout_repo(entry: Any, release: dict[str, Any], fetch: Fetch | None) -> str:
    row = obj(entry, "repos[]")
    repo = text(row, "repo", REPO_RE)
    pull = obj(row.get("pr"), f"{repo}.pr")
    require(type(pull.get("number")) is int and pull.get("merged") is True, f"{repo}: PR nâng cấp chưa merge")
    head = text(pull, "head", SHA_RE)
    ci = obj(row.get("ci"), f"{repo}.ci")
    require(ci.get("head") == head and ci.get("conclusion") == "success", f"{repo}: CI chưa xanh ở head của PR")
    manifest = obj(row.get("manifest"), f"{repo}.manifest")
    require(manifest.get("version") == release.get("version"), f"{repo}: manifest khác phiên bản release")
    require(manifest.get("hash") == release.get("artifact_sha256"), f"{repo}: hash manifest khác artifact release")
    if fetch is not None:
        live_pr = live(fetch, f"repos/{repo}/pulls/{pull['number']}")
        require(live_pr.get("merged") is True, f"{repo}: PR live chưa merge")
        require(obj(live_pr.get("head"), "head live").get("sha") == head, f"{repo}: head PR live khác bằng chứng")
        all_green(live(fetch, f"repos/{repo}/commits/{head}/check-runs").get("check_runs"), repo)
    return repo


def verify_rollout(data: dict[str, Any], fetch: Fetch | None = None, registry: Path = DEFAULT_REGISTRY) -> str:
    source = header(data, "rollout")
    release = obj(data.get("release"), "release")
    text(release, "tag")
    text(release, "version")
    text(release, "head", SHA_RE)
    text(release, "artifact_sha256", DIGEST_RE)
    if fetch is not None:
        live_release = live(fetch, f"repos/{source}/releases/tags/{release['tag']}")
        require(live_release.get("tag_name") == release["tag"], "Release live không có tag đã khai")
        live_tag = obj(live(fetch, f"repos/{source}/git/ref/tags/{release['tag']}").get("object"), "object của tag")
        require(live_tag.get("sha") == release["head"], "SHA tag live khác release trong bằng chứng")
    done = [check_rollout_repo(entry, release, fetch) for entry in items(data, "repos")]
    expected = registry_repos(registry)
    require(len(done) == len(set(done)), "Repo trùng trong bằng chứng rollout")
    require(
        set(done) == expected,
        f"Repo rollout lệch registry: thiếu {sorted(expected - set(done))}, thừa {sorted(set(done) - expected)}",
    )
    return f"rollout {release['version']}: {len(done)}/{len(expected)} repo đạt"


def main(argv: list[str] | None = None, fetch: Fetch | None = gh_get) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("tag-drill", "pilot", "rollout"))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--offline", action="store_true", help="chỉ kiểm cấu trúc, CHƯA đối chiếu live")
    args = parser.parse_args(argv)
    source = None if args.offline else fetch
    try:
        data = load(args.evidence)
        if args.kind == "rollout":
            summary = verify_rollout(data, source, args.registry)
        elif args.kind == "pilot":
            summary = verify_pilot(data, source)
        else:
            summary = verify_tag_drill(data, source)
    except (OSError, EvidenceError) as error:
        print(f"Bằng chứng chưa đạt: {error}", file=sys.stderr)
        return 1
    print(f"{summary}. {'CHƯA đối chiếu live (--offline).' if source is None else 'Đã đối chiếu live.'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
