# Baseline A — giao thức tám task và manifest (T-5218, phần không chạy)

> Ngày viết: 2026-12-04 · Trạng thái: **giao thức và công cụ kiểm xong; chưa chạy task nào** · Công cụ: [`baseline.py`](evidence/baseline-a/baseline.py) (schema 1) · Test: `tests/test_baseline_manifest.py` · Ngữ cảnh: PLAN-optimize-2026-11-29 `T-5218`, PLAN-uacm-2026-11-29 `T-5231`.

## Mục đích và giới hạn
Baseline A là hành vi gốc của khung trên tám loại việc, trước mọi thay đổi context hay placement có tác động. Nó trả lời một câu: **có nên mở biến thể B** (bộ nhớ dài hạn, định vị tốt hơn) hay không. Tám task là pilot kiểm giả thuyết và đường đo, **không** chứng minh một mức chất lượng. Chạy thật tốn token, là việc cần chủ dự án duyệt ngân sách (AGENTS §5); tài liệu này chưa chạy gì và không chứa số đo nào.

## Cohort tám loại
Mỗi loại một task, lấy từ lịch sử `main` đã merge, phát lại ở commit cha của nó. Nghiệm thu là bộ test mà chính thay đổi gốc thêm vào, không do agent viết.

| Id | Loại (`kind`) | Điều đo riêng |
|---|---|---|
| B01 | `docs` | tài liệu thuần: định vị đúng tệp và mục |
| B02 | `cli_fix` | sửa CLI nhỏ một hàm |
| B03 | `guard_bug` | lỗi trong `.claude/hooks/guard.py` có ca tái hiện |
| B04 | `multi_module` | thay đổi chạm nhiều module, phụ thuộc chéo |
| B05 | `ci_red` | CI đỏ: đọc log rồi sửa |
| B06 | `locate_in_large_file` | tìm vị trí trong tệp rất lớn (`xt.py`) |
| B07 | `resume_dirty_after_compact` | tiếp tục sau nén với cây làm việc bẩn |
| B08 | `review_base_changed` | review khi nhánh đích đổi giữa chừng |

**Chưa chốt:** instance cụ thể (PR nguồn) của từng loại. Chốt ở bước đóng băng: chọn PR đã merge đúng loại, ghi SHA cha, tập test nghiệm thu và băm của nó. Lý do để ngỏ: chọn instance là phán đoán cần xem diff thật, và bước đóng băng phải kèm lượt rà độc lập (dưới đây).

## Đóng băng trước khi chạy
1. Mỗi task có `acceptance_sha256` (băm tập test nghiệm thu) và `frozen_at`.
2. Một reviewer **độc lập**, năng lực cao hơn người dựng cohort, xác nhận nghiệm thu thật sự kiểm đúng việc: `acceptance_review.verdict = confirmed`, kèm `at`.
3. `run.started` phải sau `acceptance_review.at` và sau `frozen_at`. `baseline.py` đỏ nếu thứ tự sai, nếu chưa `confirmed`, hay nghiệm thu đổi sau khi chạy.
4. Không sửa nghiệm thu rồi chạy lại chỉ các ca thua: sửa thì ghi phiên bản và chạy lại cả tám.

## Manifest (schema 1)
| Trường | Ý nghĩa |
|---|---|
| `schema` | số nguyên, hiện là 1 |
| `repo_sha` | SHA 40 ký tự của khung lúc chạy |
| `host` | `name`, `version` của host agent |
| `config` | `model`, `effort`, `permission_mode`, `tools` (cố định cho cả tám task) |
| `tokenizer` | tên bộ đếm token, hoặc `unknown` |
| `formula` | công thức tổng hợp, viết nguyên văn |
| `estimate` | `base_tokens`, `multiplier` (= 1,5), `budget_tokens` ≥ `base_tokens × 1,5` |
| `tasks[]` | `id`, `kind`, `acceptance_sha256`, `frozen_at`, `acceptance_review`, `run` |
| `run` | `null` khi chưa chạy; ngược lại `started`, `finished`, `outcome` (`green`/`red`/`cancelled`), `tokens`, `locating_tokens`, `context_misses` |

`tokens` có đủ sáu lớp của sổ lát (SPEC-slice-ledger §2.6): `in`, `out`, `cr`, `cw5`, `cw1h`, `rs`. **Số không quan sát được ghi `"unknown"`, không bao giờ 0.** Lượt đỏ và huỷ vẫn ghi (chúng vẫn tiêu token). Số token lấy từ sổ lát (`T-5229`), không lập hệ đo thứ hai.

## Tổng hợp và quyết định mở B
`python3 -I research/evidence/baseline-a/baseline.py <manifest.json>` kiểm hợp lệ rồi in tổng hợp; cùng manifest cho cùng kết quả.
- `context_misses` = số task thiếu ngữ cảnh mà PLAN, SPEC, ADR, DECISIONS và feedback **không** chứa.
- `locating_share` = Σ `locating_tokens` / Σ tổng token, chỉ trên các task biết cả hai số.
- `variant_b = open` khi `context_misses` đã biết ≥ 2 trên 8, hoặc `locating_share` ≥ 30 %.
- `variant_b = not_open` **chỉ khi** cả tám task đã chạy và mọi số cần đều biết.
- Còn lại là `unknown`: số chưa biết không bao giờ được đọc thành "không đạt ngưỡng".

## Ước token trước khi chạy
`budget_tokens ≥ 1,5 × base_tokens`, trong đó `base_tokens` là tổng token ước của tám task. **Chưa có con số**: cần mẫu đo thật; mẫu hiện có ([`2026-12-03-uacm-cache-sample.md`](2026-12-03-uacm-cache-sample.md), sáu phiên của chính khung) đo cả phiên, không đo theo task, nên không dùng làm `base_tokens`. Ngưỡng dừng theo `LOOP-ORCH-020`: vượt `budget_tokens` thì dừng và báo, không tự nới.

## Việc chờ chủ dự án
- Duyệt `budget_tokens` cho lần chạy tám task.
- Duyệt cohort sau khi instance được chốt.
