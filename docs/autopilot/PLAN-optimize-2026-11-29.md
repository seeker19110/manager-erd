# PLAN X-Templates 2026-11-29 — tối ưu có bằng chứng: đối soát, nguồn đo, CI

> Duyệt: D-653 (phiên chính tự duyệt, ADR-0008; chủ dự án yêu cầu "lập kế hoạch hoàn thiện phần này") · Căn cứ: [đối chiếu bản kế hoạch tối ưu 29/11](../../research/2026-11-29-optimization-proposal-reconciliation.md) · Bổ sung, không thay [Revision 4 §0.5](../../research/2026-11-26-unified-upgrade-plan.md) · D-610 vẫn hiệu lực

## Tóm tắt
- PLAN này chỉ đăng ký năm task mới cho phần chưa có nhà. Các gói đã có task (T-5009/5010/5011, T-5072, T-5113, T-5116, T-5120, T-5213) giữ nguyên ID, Gate và PLAN cũ; bảng ánh xạ ở mục 2 của tệp đối chiếu.
- Thứ tự: `T-5214` đối soát trước; `T-5215` chốt hợp đồng đo trước khi làm T-5010; `T-5216`, `T-5217` độc lập, làm khi chờ CI; `T-5218` sau T-5011.
- Không nới cổng (coverage 100 %, `mypy --strict`, C901 ≤ 10, trần byte/dòng). Đổi mẫu CI dự án đích nhận → dòng CHANGELOG; dự án đích nhận khi cắt bản kế (D-610).
- Chưa đăng ký (giữ điều kiện của Revision 4 dòng 107): tách đơn vị `bytes` của context (C17), schema/fingerprint context, handoff dùng chung packet, tinh giản AGENTS/CLAUDE, trọng số shard và giảm ma trận CI. Mở lại khi lịch #11 và #12 đã merge và có số đo chi phí thật từ T-5010/T-5011.

## Ngân sách
- Số vòng: `--single-session` · Chi phí dịch vụ ngoài: 0 · Timeout Gate: 1200 giây · Hạn xét lại: 2026-12-31.

## Task

### Đợt 0 — trạng thái thống nhất
- [x] `T-5214` đối soát T-ID ↔ PR ↔ Gate: chạy Gate của T-5067, T-5075 trên `main` rồi đánh dấu khi xanh; T-5069, T-5040, T-3996, T-4007 ghi phần còn lại ngay trên dòng task, không đánh dấu; PROGRESS bỏ câu "ruleset tag live chưa có" (hai ruleset tag active từ 2026-11-28) — giữ dấu vết đính chính, không lập backlog thứ hai (files: docs/autopilot/PLAN-upgrade-2026-11-27.md, docs/autopilot/PLAN-optimize-2026-11-26-b.md, docs/autopilot/PLAN-guard-split-2026-11-22.md, docs/autopilot/PLAN-improve-2026-11-23.md, PROGRESS.md; topo: parallel) — Gate: `python3 scripts/xt.py audit check docs/ops/AUDIT-STATUS.md && python3 -m unittest tests.test_plan_files && python3 scripts/xt.py progress-check`

### Đợt 1 — nguồn đo đủ trước khi kết luận
- [x] `T-5215` SPEC-slice-ledger thêm hợp đồng đo: đơn vị là task nghiệm thu, chi phí cohort gồm lượt đỏ/huỷ/retry/review; `cost_id` chống đếm trùng khi phát lại; thiếu cost của một lượt → tổng đầy đủ là `null` kèm độ phủ; `actual` và `estimated` hai tổng riêng, không cộng khác tiền tệ; phạm vi main/subagent ghi rõ, không cộng hai lần; episode `ci-triage` không cộng chồng cost task; ca Given/When/Then cho T-5010 (sau: T-5214; files: docs/specs/SPEC-slice-ledger.md; topo: parallel) — Gate: `test -s docs/specs/SPEC-slice-ledger.md && python3 scripts/check-links.py && python3 scripts/xt.py validate`
- Sau `T-5215`: làm `T-5009` → `T-5010` → `T-5011` theo [PLAN-harden](PLAN-harden-2026-11-24.md); T-5010 dùng ca của T-5215 làm test bắt buộc.

### Nhánh độc lập — làm khi chờ CI
- [x] `T-5216` concurrency CI theo danh tính PR: group của sự kiện `pull_request` dùng số PR, push/`workflow_dispatch` giữ `run_id`; `cancel-in-progress` chỉ áp cho PR như cũ; áp cho mọi workflow đang dùng `head_ref` ở repo khung và mẫu dự án đích; test ghim ba ca: hai PR khác số cùng `head_ref` → group khác, hai push cùng PR → cùng group, main/dispatch không bị huỷ (files: .github/workflows/ci.yml, .github/workflows/pack-web-api.yml, framework/templates/ci.yml, framework/templates/packs/web-api-ts/managed/.github/workflows/pack-acceptance.yml, framework/templates/packs/web-api-ts/starter/.github/workflows/dev-preview.yml, tests/test_ci.py, CHANGELOG.md; topo: parallel) — Gate: `python3 -m unittest tests.test_ci && python3 scripts/xt.py ci-check`
- [x] `T-5217` audit danh tính bằng chứng CI của `pr next`/merge: kiểm head, base, tree đã test, workflow, nguồn check, attempt cũ và dispatch trên `main`; mỗi khoảng hở phải có lệnh tái hiện trên repo tạm, ghi vào sổ audit với mức; không tái hiện được thì ghi "không tái hiện" kèm ca đã thử; sửa là task riêng đăng ký sau (files: research/, docs/ops/AUDIT-STATUS.md; topo: parallel) — Gate: `python3 scripts/xt.py audit check docs/ops/AUDIT-STATUS.md && python3 scripts/check-links.py`
- [x] `T-5219` cổng commit bị bỏ qua mà không báo trên Windows Git Bash (phát hiện 2026-11-29 khi làm T-5216: commit có lỗi `ruff format` vẫn qua): `pre-bash-guard.sh` so `git rev-parse --show-toplevel` (`C:/Users/…`) với `pwd -P` (`/c/Users/…`), coi checkout chính là "repo ngoài dự án" rồi `ask_strict` thoát 0 ở chính sách mặc định; đăng ký hàng audit trước khi sửa; chuẩn hoá đường dẫn vật lý trước mọi phép so trong nhánh commit (cả `same_repo_root` cho worktree); khi vẫn không xác định được thì nói ra, không lặng lẽ bỏ cổng; test bằng payload giả và shim `git` trả cách viết khác của cùng thư mục, cộng một lần thử thật trên Git Bash (files: .claude/hooks/pre-bash-guard.sh, tests/test_hooks.py, docs/ops/AUDIT-STATUS.md, CHANGELOG.md; topo: review; exec: deep) — Gate: `python3 -m unittest tests.test_hooks tests.test_docs_budget`
- [x] `T-5246` CI mẫu dự án đích tách khoá sàn `coverage` khỏi job `gate` (chủ dự án báo hai lượt coverage dồn vào trần 30 phút, chưa đo): job `coverage` song song `gate`, trần 40 phút, chỉ chạy khi `floor` còn phải chạy khoá đó; `gate` chạy `floor --run --skip e2e --skip coverage`; `quality.needs` gồm `coverage` (ADR-0123) (files: framework/templates/ci.yml, framework/templates/xt.yaml, tests/test_ci_template.py, framework/10-workflow/ci-cd-pipeline.md, framework/11-autonomous-loop/harness-files.md, docs/adr/0123-template-ci-coverage-job.md, README.md, CHANGELOG.md; exec: deep) — Gate: `python3 -m unittest tests.test_ci_template tests.test_ci`

### Đợt 2 — baseline A (Revision 4 §0.4)
- [ ] `T-5218` (đã xong phần giao thức, manifest và kiểm: [giao thức](../../research/2026-12-04-baseline-a-protocol.md); CÒN: chốt instance, rà độc lập nghiệm thu, chạy tám task — chờ chủ dự án duyệt ngân sách) baseline A trên 8 task: chốt cohort (tài liệu thuần, sửa CLI nhỏ, lỗi guard, nhiều module, CI đỏ, định vị trong tệp lớn, resume sau compact với cây bẩn, review khi base đổi), nghiệm thu đóng băng trước khi chạy và do lượt rà độc lập xác nhận; manifest ghi schema, SHA, host, cấu hình, tokenizer, công thức; ước token × 1,5 trước khi chạy; kết luận mở hay không mở B theo ngưỡng Revision 4 (≥ 2/8 thiếu ngữ cảnh hoặc ≥ 30 % token định vị), số không quan sát được ghi `unknown`; test kiểm manifest và tổng hợp phát lại cùng kết quả (sau: T-5011; files: research/, tests/test_baseline_manifest.py, tests/fixtures/baseline/; exec: deep) — Gate: `python3 -m unittest tests.test_baseline_manifest && python3 scripts/xt.py validate`

## Việc đã có nhà (không đăng ký lại)
T-5072 (symbols, không analyzer thứ hai) · T-5113 (validator skill tách chuẩn chung và mở rộng host) · T-5120, T-5081 (phục hồi phiên) · T-5116 (tư vấn tự chủ, không tự đổi `merge_autonomy`) · T-5118 và backlog host · PLAN-guard-split · T-5213/T-5079 (G7).

## Việc cần chủ dự án
- Chạy thật các host để kiểm hook/skill (điều kiện đổi nhãn "thử nghiệm"); thời hạn giữ dữ liệu thô của phép đo T-5218.
