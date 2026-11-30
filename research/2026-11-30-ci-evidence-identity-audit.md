# Audit danh tính bằng chứng CI của `pr next` và đường merge (T-5217)

> 2026-11-30 · tại `481d23e3` · chỉ đọc mã (`scripts/xt.py`: `_ci_blocker`, `_ci_buckets`, `_latest_checks`, `rest_rollup`, `_pr_rest_details`, `_required_specs`; `scripts/xt_merge_queue.py`: `check_live_base`). Không gọi API thật, không đụng repo thật: mọi ca chạy bằng payload giả qua một tệp.

Lệnh tái hiện chung (từ gốc repo, exit 0, in một dòng mỗi ca):

```
python3 -I research/evidence/ci-evidence-identity-repro.py
```

## Cách máy lấy bằng chứng CI

`_pr_rest_details` đọc `commits/{head_sha}/check-runs` và `commits/{head_sha}/status` rồi `rest_rollup` gộp; `_ci_blocker` quyết `fix`/`wait`/`human`. Khoá "bản mới nhất" của REST là `app.id/name`; của GraphQL (`--pr-json`) là `typename/appId/workflowName/name`. Check bắt buộc đối chiếu theo `context` + `integration_id` (AUD-HAR-408 đã sửa phần ghim app). Chỉ khi ruleset có `strict`, `check_live_base` hỏi nhánh đích sống.

## Bảng

| Khoảng hở | Lệnh tái hiện (ca) | Kết quả | Mức | Hướng sửa (chỉ mô tả) |
|---|---|---|---|---|
| Check xanh của commit cũ nhận cho head mới | ca G5, G5b | Không tái hiện: URL check-run dựng từ `head.sha` của chính lần đọc; `rest_rollup` chỉ nhận danh sách của head đó. Ca đã thử: URL theo SHA; payload mang `head_sha: OLD` vẫn không có trường nào để so (không cần vì danh sách đã theo SHA) | 🟢 không phải hở | Giữ. Ghim head lúc merge đã có (ADR-0096) |
| Hai workflow cùng app, cùng tên job: bản xanh muộn che bản đỏ (REST) | ca G1 vs G1b | **Tái hiện**: REST `_ci_blocker` trả `None` (được merge); cùng dữ liệu qua GraphQL (`workflowName` trong khoá) trả `fix` "CI đỏ: test". Hai đường quyết khác nhau cho cùng head. GitHub tự tính check đỏ cùng tên là đỏ, nên máy lỏng hơn GitHub. Chưa có va chạm tên thật giữa các workflow của repo này (kiểm job trong `.github/workflows/*.yml`), nên hở tiềm ẩn | 🟠 | Khoá REST thêm `check_suite.id` (hoặc đọc `workflow_run` của suite) và giữ mọi bản mới nhất theo từng suite; hoặc khi cùng `app/name` có nhiều suite thì đỏ thắng |
| Dispatch/`push` trên nhánh PR cùng tên check | G1 (cùng cơ chế) | Check-run của `workflow_dispatch`/`push` trên chính SHA head gắn vào cùng danh sách, rollup REST không có `event` nên không phân biệt với `pull_request` (kết quả như G1) | 🟠 (gộp G1) | Như G1; thêm lọc `event` qua suite nếu cần |
| Dispatch/`push` trên `main` bị nhận cho PR | G5 | Không tái hiện: check-run của `main` nằm ở SHA khác, truy vấn theo head không thấy. Chỉ lẫn khi head PR trùng SHA commit `main` (PR không có commit riêng) — ca không dựng được vì PR rỗng không mở được | 🟢 không phải hở | Giữ |
| Attempt đỏ sau attempt xanh | G2a | Không tái hiện: bản mới nhất (`started_at`, rồi `id`) đỏ → `fix` | 🟢 | Giữ |
| Attempt xanh sau attempt đỏ (rerun) | G2b | Đúng thiết kế: trả `None`, giống GitHub | 🟢 | Giữ |
| Rerun đang xếp hàng, chưa có `started_at` | G2c | Không tái hiện hở: coi là mới nhất → `wait` (chiều chặt) | 🟢 | Giữ |
| GraphQL hoà hạng (không `startedAt`, không `databaseId`) | G2d | Không tái hiện: giữ cả hai, đỏ thắng → `fix` | 🟢 | Giữ |
| Required check không ghim app: status giả tên `ci` thay check-run bị bỏ qua | G3a | **Tái hiện**: check-run `ci` skipped + commit status `ci` success → `None` (được merge). Ghim `integration_id` (G3b) và app khác (G3c) đều bị chặn → `human`. Là ngữ nghĩa của chính GitHub cho rule không ghim; hở chỉ khi dự án không ghim | 🟢 | Tài liệu ghim `integration_id` cho mọi check bắt buộc (ADR-0034/`quality-gates.md`); `doctor` cảnh báo rule thiếu `integration_id` |
| Không có check bắt buộc, chỉ một check không kiểm mã xanh | G4 | **Tái hiện**: không required, chỉ `pr-title` xanh → `None` (được merge). `NON_CI_CHECKS` chỉ loại `merge-gate` và `pr-steward`; `pr-title`, `links` hay `secret-scan` xanh được tính là "bằng chứng CI". Chạm khi workflow test không chạy (lọc đường dẫn, workflow bị xoá/đổi tên trong PR) và repo chưa có ruleset check bắt buộc | 🟠 | Khi `required` rỗng, đòi ít nhất một check thuộc danh mục "kiểm mã" khai ở `xt.yaml` (hoặc so tên với job test của workflow trên head); hoặc `human` khi không có check bắt buộc nào |
| Base đổi sau khi test (cây đã test ≠ cây merge) | G6a | Đúng thiết kế khi ruleset không strict: `check_live_base` không hỏi nhánh đích (`strictBaseRepo` vắng) → vẫn `merge`. Check `pull_request` chạy trên cây merge tại thời điểm chạy, gắn vào head. Repo khung có ruleset strict (ADR-0034 §Hệ quả) nên không dính; dự án đích không strict dựa CI trên `main` bắt lỗi kết hợp | 🟢 | Ghi rõ trong `pr next` khi ruleset không strict: "bằng chứng CI có thể cũ so với nhánh đích; CI trên `main` là lưới đỡ" |
| Workflow bị PR sửa để tạo check cùng tên xanh | không dựng | Không tái hiện riêng: sửa cổng/CI là việc có kiểm soát riêng (làn chuẩn, review) — ngoài phạm vi danh tính check | 🟢 | Giữ |
| Trạng thái commit quá 100 mục (`status?per_page=100`, một trang) | không dựng | Không tái hiện: endpoint combined status trả mỗi context một bản mới nhất; cần >100 context mới cắt. Ca đã thử: đọc mã, không có payload thật | 🟢 | Phân trang nếu có dự án đích nhiều context |

## Phát hiện thật (đăng ký ở `docs/ops/AUDIT-STATUS.md`)

- AUD-HAR-617 🟠 — G1: khoá REST thiếu workflow/suite, hai workflow cùng tên job che nhau.
- AUD-HAR-618 🟠 — G4: không có check bắt buộc thì check không kiểm mã xanh (`pr-title`…) đủ làm bằng chứng CI.
- AUD-HAR-619 🟢 — G3a: rule required không ghim app nhận commit status giả.
- AUD-HAR-620 🟢 — G6: ruleset không strict, `pr next`/merge không nói bằng chứng CI có thể cũ so với nhánh đích.

Sửa là task đăng ký sau; audit này không đổi mã công cụ.
