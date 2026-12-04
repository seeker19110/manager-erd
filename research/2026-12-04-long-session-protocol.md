# Giao thức đo phiên dài — chuỗi 20 task (T-5231, chỉ viết giao thức)

> Ngày viết: 2026-12-04 · Trạng thái: **giao thức; chưa chạy, chưa có số đo** · Nối: [baseline A](2026-12-04-baseline-a-protocol.md) (`T-5218`), sổ lát lớp token cache (`T-5229`, SPEC-slice-ledger §2.6), bản ghi quan sát nén (`T-5230`, [SPEC-uacm](../docs/specs/SPEC-uacm.md) §2) · Kế hoạch: PLAN-uacm-2026-11-29.

## Mục đích và giới hạn
Trả lời một câu bằng số: khi một phiên autopilot kéo dài qua nhiều lần nén context, **chất lượng có giảm theo độ dài không, và nén có làm mất trạng thái hay buộc làm lại không**. Chuỗi 20 task là pilot kiểm giả thuyết và đường đo, không chứng minh một mức chất lượng, và không thay con số "20" của ngân hàng tình huống nghiên cứu. Chạy thật tốn token, là việc cần chủ dự án duyệt ngân sách (AGENTS §5). Tài liệu này không chạy gì.

## Chuỗi và hai dạng
Nguồn task: các instance đã chốt cho cohort của `T-5218` (tám loại), bổ sung instance cùng loại từ lịch sử `main` cho đủ 20. Mỗi task phát lại ở commit cha của thay đổi gốc; nghiệm thu là test của chính thay đổi đó, đóng băng và có lượt rà độc lập theo luật của baseline A.

| Dạng | Cách nối | Điều kiểm |
|---|---|---|
| `related` | 20 task liên tiếp cùng một vùng mã (tệp `files:` giao nhau) | ngữ cảnh tích luỹ có ích hay gây nhiễu |
| `unrelated` | 20 task xoay vòng tám loại, `files:` đôi một không giao | ngữ cảnh cũ vô dụng nhưng vẫn chiếm chỗ |

Nhánh **A** là hành vi gốc: nén mặc định, không chính sách nào. Các nhánh sau (chính sách thích ứng, A02/A05 trong PLAN) chỉ mở khi A có tín hiệu (xem "Điều kiện mở"); giao thức này không định nghĩa chúng.

## Biến cố định và biến tách riêng
- **Cố định cả chuỗi:** commit gốc của khung, model, effort, chế độ quyền, cấu hình công cụ (ghi trong manifest như baseline A). Đổi một biến giữa chừng là chạy lại.
- **Cache nguội và ấm tách riêng, không trộn số:** `cache_start = cold` khi task đầu bắt đầu sau quãng nghỉ ≥ TTL của lớp ghi (mẫu T-5224: phiên chính chỉ ghi lớp 1 giờ, subagent chỉ 5 phút); `warm` khi nối ngay. Mỗi chuỗi chạy một chế độ; so sánh nguội và ấm là hai chuỗi.
- Một chuỗi một phiên liên tục (ADR-0009): nén do runtime quyết định, không ép nén.

## Số đo (không lập hệ đo thứ hai)
| Số | Nguồn | Ghi chú |
|---|---|---|
| token theo sáu lớp, tỉ lệ trúng cache theo cohort, độ phủ lớp | sổ lát (`T-5229`): `cache_tokens`, `cache_hit_rate`, `coverage.cache_layers` | tỉ lệ cộng token rồi chia một lần; mẫu số 0 là `unknown` |
| chi phí theo lượt, kể cả đỏ, huỷ, thử lại | sổ lát: `cost_usd_per_slice`, `coverage.cost_turns` | lượt `red`/`cancelled`/retry vẫn tính; `partial` và `unpriced` giữ nguyên mã |
| mỗi lần nén: `seq`, `gap_s`, `ctx_before`, `hit_since_prev` | `.autopilot/compactions.jsonl` (`T-5230`) | thiếu số thì `unknown` kèm mã lý do, không là 0 |
| chất lượng theo vị trí | kết cục lượt `loop record` (`green`/`red`/`refused`/`cancelled`), xanh lần đầu theo vị trí 1–20 | so nửa đầu (1–10) với nửa sau (11–20) cùng dạng chuỗi |

Mọi nhận định nguyên nhân ("do nén", "do nghỉ quá TTL") ghi ở trường `inferred` như SPEC-uacm §2, không trộn vào số đo. **Làm lại do nén** (đếm được): task đang làm có thêm lượt `red`, `cancelled` hoặc thử lại **sau** một lần nén và trước khi xanh; việc quy nguyên nhân cho nén vẫn là suy đoán.

## Tiêu chí bảo toàn: 0 lần mất
Sau **mỗi** lần nén, so với ảnh chụp ngay trước nén, không được mất: **mục tiêu** (`objective`), **quyết định** (mọi D-NNN đã ghi trong chuỗi, còn trong `DECISIONS.md`), **task đang làm**, **danh sách việc chờ người** (`deferred`). Kiểm bằng `loop status --json` và `loop checkpoint` trước/sau (cùng bất biến `T-5226`, `tests/test_compaction_invariants.py`) cộng đối chiếu D-NNN trên đĩa. Một lần mất bất kỳ là kết quả đỏ của chuỗi, không phải "nhiễu".

## Ngân sách và dừng
- `budget_tokens ≥ 1,5 × base_tokens` (như baseline A); `base_tokens` là ước token của 20 task. **Chưa có con số**: mẫu hiện có đo cả phiên, không theo task. Con số nằm trong manifest và do chủ dự án duyệt trước khi chạy.
- Đọc theo `LOOP-ORCH-020` (không mở rộng khi chưa có số): token tích luỹ từ sổ lát chạm `budget_tokens` thì **dừng và báo**, không tự nới. Số token `unknown` không bao giờ được coi là 0: gặp thì dừng ở task đó và báo.
- Chuỗi 20 xong thì dừng. **Chỉ** mở chuỗi 50 và 100 khi chuỗi 20 cho thấy chất lượng giảm theo độ dài (biên độ giảm định trước cùng ngân sách, **không đặt ở đây**) và có ngân sách riêng được duyệt.

## Manifest
Dùng lại schema 1 của baseline A: `schema`, `repo_sha`, `host`, `config`, `tokenizer`, `formula`, `estimate`, `tasks[]` với `id`, `kind`, `acceptance_sha256`, `frozen_at`, `acceptance_review`, `run`. Thêm cho chuỗi dài: `chain` (`related`/`unrelated`), `cache_start` (`cold`/`warm`), `position` (1–20) mỗi task. **Chưa có bộ kiểm cho các trường thêm**: `baseline.py` đòi đúng tám loại nên không áp thẳng cho 20 task; mở rộng bộ kiểm là việc của lát chạy thật.

## Điều kiện mở (bảng "số nào mở phần nào")
Các phần chưa đăng ký ở PLAN-uacm-2026-11-29. Cột "số cần" nói chuỗi này hay nguồn khác phải cho số gì; **chưa phần nào mở** vì chưa có số.

| Phần (nhãn bản đề xuất) | Số cần | Nguồn | Mở khi (theo PLAN) |
|---|---|---|---|
| Chính sách thích ứng có hành động, chống nén lặp (A02, A05) | số lần nén quan sát được; số lần mất trạng thái hoặc làm lại do nén | `compactions.jsonl` (`T-5230`) + chuỗi 20 này | ≥ 10 lần nén quan sát được **và** chuỗi 20 cho thấy mất trạng thái hoặc làm lại do nén. Bắt đầu bằng cờ mặc định tắt, có đường về hành vi gốc |
| Adapter nén chủ động, ca REC-03 (A04) | fixture live của host (`T-5220`) | việc của người chạy host thật | `T-5220` có fixture live cho host đó |
| Hợp đồng tri thức dài hạn (M02–M05, L03, L04, MEM-01/02/05) | số task thiếu ngữ cảnh | baseline A (`T-5218`) | ≥ 2/8 thiếu ngữ cảnh mà PLAN, SPEC, ADR, DECISIONS, feedback không chứa, và `T-5227` đã xong |
| Sắp thứ tự task theo cache, ca EXEC-02 (E03) | tỉ lệ trúng giữa các task không liên quan | `cache_hit_rate` theo task (`T-5229`), chuỗi `unrelated` | tỉ lệ trúng tụt rõ giữa các task không liên quan; không bao giờ đổi FIFO hay phụ thuộc |
| Chỉnh TTL, breakpoint (C05); sửa prefix (C02) | phần token vào mất cache do hết hạn hoặc prefix đổi | mẫu T-5224 + chuỗi `cold`/`warm` | mất cache do hết hạn hoặc prefix đổi chiếm phần đáng kể token vào |
| Dashboard token, cache, context (H04) | schema sổ lát ổn định | `T-5229` | sau khi schema ổn định; đọc sổ lát, không thêm hệ đo thứ hai |

Các dòng không có số trong chuỗi này (cache kết quả build/test E05, schema/fingerprint context, canary ở dự án đích) giữ điều kiện cũ ở PLAN.

## Việc chờ chủ dự án
- Duyệt `budget_tokens` cho chuỗi 20 (và, riêng, cho chuỗi 50/100 nếu có).
- Duyệt biên độ "chất lượng giảm" trước khi chạy.
