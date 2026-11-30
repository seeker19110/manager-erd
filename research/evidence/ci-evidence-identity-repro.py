"""Tái hiện audit danh tính bằng chứng CI (T-5217): payload giả, không gọi API, không đụng repo thật.

Chạy từ gốc repo: python3 -I research/evidence/ci-evidence-identity-repro.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import xt  # noqa: E402

GH = {"id": 15368}  # app github-actions


def run(cid, name, status, conclusion, started, app=GH, **extra):
    return {
        "id": cid,
        "name": name,
        "status": status,
        "conclusion": conclusion,
        "started_at": started,
        "app": app,
        **extra,
    }


def verdict(runs, statuses=(), required=()):
    pr = {"statusCheckRollup": xt.rest_rollup(list(runs), list(statuses)), "requiredChecks": list(required)}
    return xt._ci_blocker(pr)


def show(label, got):
    print(f"{label}: {got}")


# G1. Hai workflow cùng app, cùng tên job `test`; bản của workflow phụ xanh và muộn hơn bản đỏ của ci.yml.
show(
    "G1 cùng tên khác workflow (REST)",
    verdict(
        [
            run(1, "test", "completed", "failure", "2026-11-30T10:00:00Z", check_suite={"id": 111}),
            run(2, "test", "completed", "success", "2026-11-30T10:05:00Z", check_suite={"id": 222}),
        ]
    ),
)
# G1b. Cùng ca ở đường GraphQL (--pr-json) có workflowName: đỏ không bị che.
gql = [
    {
        "__typename": "CheckRun",
        "name": "test",
        "workflowName": "ci",
        "status": "COMPLETED",
        "conclusion": "FAILURE",
        "startedAt": "2026-11-30T10:00:00Z",
        "databaseId": 1,
    },
    {
        "__typename": "CheckRun",
        "name": "test",
        "workflowName": "extra",
        "status": "COMPLETED",
        "conclusion": "SUCCESS",
        "startedAt": "2026-11-30T10:05:00Z",
        "databaseId": 2,
    },
]
show("G1b cùng ca (GraphQL)", xt._ci_blocker({"statusCheckRollup": gql}))

# G2. Attempt: xanh rồi chạy lại đỏ / đỏ rồi chạy lại xanh / chạy lại đang xếp hàng chưa có started_at.
show(
    "G2a xanh rồi đỏ",
    verdict(
        [
            run(1, "ci", "completed", "success", "2026-11-30T10:00:00Z"),
            run(2, "ci", "completed", "failure", "2026-11-30T10:10:00Z"),
        ]
    ),
)
show(
    "G2b đỏ rồi xanh",
    verdict(
        [
            run(1, "ci", "completed", "failure", "2026-11-30T10:00:00Z"),
            run(2, "ci", "completed", "success", "2026-11-30T10:10:00Z"),
        ]
    ),
)
show(
    "G2c chạy lại queued",
    verdict([run(1, "ci", "completed", "success", "2026-11-30T10:00:00Z"), run(2, "ci", "queued", None, None)]),
)
tie = [dict(c, databaseId=None, startedAt=None) for c in gql[:1]] + [
    {"__typename": "CheckRun", "name": "test", "workflowName": "ci", "status": "COMPLETED", "conclusion": "SUCCESS"}
]
tie[0].pop("startedAt")
show("G2d GraphQL hoà hạng (đỏ + xanh)", xt._ci_blocker({"statusCheckRollup": tie}))

# G3. Required check không ghim app: commit status giả tên `ci` thay check-run bị bỏ qua.
req = [{"context": "ci"}]
show(
    "G3a required không ghim: check-run skipped + status `ci` success",
    verdict(
        [run(1, "ci", "completed", "skipped", "2026-11-30T10:00:00Z")], [{"context": "ci", "state": "success"}], req
    )
    or "None (được merge)",
)
show(
    "G3b required ghim app 15368: cùng payload",
    verdict(
        [run(1, "ci", "completed", "skipped", "2026-11-30T10:00:00Z")],
        [{"context": "ci", "state": "success"}],
        [{"context": "ci", "appId": 15368}],
    ),
)
show(
    "G3c required ghim app 15368: check-run `ci` của app khác 42 success",
    verdict(
        [run(1, "ci", "completed", "success", "2026-11-30T10:00:00Z", app={"id": 42})],
        (),
        [{"context": "ci", "appId": 15368}],
    ),
)

# G4. Không có check bắt buộc: một check xanh bất kỳ (kể cả kiểm tiêu đề) đủ làm bằng chứng CI.
show(
    "G4 không required, chỉ `pr-title` xanh",
    verdict([run(1, "pr-title", "completed", "success", "2026-11-30T10:00:00Z")]) or "None (được merge)",
)

# G5. Check của dispatch/push trên `main` khác SHA: danh sách check-run lấy theo SHA của head nên không lẫn.
shas = []
orig = xt._gh_api
xt._gh_api = lambda path, paged=False: shas.append(path) or []
try:
    xt._gh_api("o/r/commits/HEADSHA/check-runs?per_page=100", True)
finally:
    xt._gh_api = orig
show("G5 URL check-run theo head SHA", shas)
show(
    "G5b rollup chỉ nhận danh sách đưa vào (không có trường sha để so)",
    sorted(
        {
            k
            for c in xt.rest_rollup([run(1, "ci", "completed", "success", "2026-11-30T10:00:00Z", head_sha="OLD")], [])
            for k in c
        }
    ),
)

# G6. Base đổi sau khi test: không strictBaseRepo thì check_live_base không hỏi nhánh đích.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import xt_merge_queue as q  # noqa: E402

d = {"verdict": "merge", "head": "a" * 40, "hard_waived": [], "pr": 1}


class Boom:
    def _live_base_distance(self, *a):
        raise AssertionError("đã hỏi nhánh đích")


show("G6a ruleset không strict", q.check_live_base(Boom(), {"baseRefName": "main"}, d)["verdict"])
