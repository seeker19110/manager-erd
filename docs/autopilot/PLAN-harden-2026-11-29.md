# PLAN — Hardening X-Templates sau 3.37.0 (đợt cổng ký)

> Duyệt D-660 (phiên chính tự duyệt, ADR-0008). Mốc `3fe49a5d`. Pha `harden`, quy mô S.

## Mục tiêu

- `release-check` đang NO-GO ở ba hàng: `audit` (AUD-HAR-608/609 🟢 nợ review mở), `verify` (chưa kiểm lại cuối), `review_debt` (diff sau SHA quét chưa rà delta). PR #941 sửa AUD-HAR-606/607 đang nháp, chờ CI.
- Việc mới của PLAN khác (UACM #940, AEF, tối ưu, đa host, T-5081/T-5223 chờ người) là build/cải tiến, không chặn cổng ký: giữ ở PLAN sở hữu chúng.

## Ngân sách

- Số vòng theo `--single-session`. Timeout mỗi Gate 1200 giây. Chi phí dịch vụ ngoài 0.

## Task

- [x] `T-5232` AUD-HAR-608: `context --symbols` không kèm `--json` in thêm dòng `symbols` ở chế độ chữ (nguồn: audit:AUD-HAR-608) (files: scripts/xt.py, tests/test_xt_cli.py, tests/fixtures/autonomy/scope.json, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_xt_cli.ContextPackTest tests.test_docs_budget`
- [x] `T-5233` AUD-HAR-609: `dependency_edges` bỏ tên bị che bởi tham số/biến cục bộ khỏi bí danh để không kéo cạnh xấp xỉ (sau: T-5232; nguồn: audit:AUD-HAR-609) (files: scripts/xt_guard_profile.py, tests/test_guard_profile.py, tests/fixtures/autonomy/scope.json, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_guard_profile`
- [x] `T-5234` AUD-HAR-610: `is_top_model` chuẩn hoá NFKC và khớp từ đặc trưng của họ gpt/codex để tên viết tắt hoặc số toàn khổ không lọt trần reviewer (nguồn: audit:AUD-HAR-610) (files: scripts/xt_review_ceiling.py, tests/test_model_tiers.py, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_model_tiers`
- [x] `T-5235` AUD-HAR-611: `review_family_config_error` từ chối `reviewer_effort` vượt trần của ADR-0110 để cấu hình và `pr reviewed` thống nhất (sau: T-5234; nguồn: audit:AUD-HAR-611) (files: scripts/xt.py, scripts/xt_review_ceiling.py, tests/test_merge.py, tests/test_model_tiers.py, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_merge tests.test_model_tiers tests.test_docs_budget`
- [x] `T-5236` AUD-HAR-613: ngưỡng chuyển tầng sâu của task `(exec: mech)` chỉ cộng 1 khi topology là parallel (sau: T-5235; nguồn: audit:AUD-HAR-613) (files: scripts/xt.py, tests/test_xt_core.py, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_xt_core tests.test_docs_budget`

## Cổng ký

- Sau khi #941 và các lát trên đã merge: `audit delta` từ SHA quét gần nhất, trả nợ review theo lô, đóng AUD-HAR-608/609 trong sổ, `python3 scripts/xt.py loop verify --all`, `python3 scripts/xt.py release-check --json`, rồi `loop next-step --objective harden-to-signoff`.
