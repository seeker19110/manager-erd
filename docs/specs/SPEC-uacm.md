# SPEC-uacm — Quan sát nén context và cache: hợp đồng chỉ quan sát

| Trường | Giá trị |
|---|---|
| ID tính năng | UACM-00 (phần hợp đồng) — `T-5225` (SPEC này); dùng cho `T-5226`, `T-5230` |
| Trạng thái | Draft — chỉ phần quan sát; phần tác động ở §9 bị khoá |
| Phiên bản | 0.1 (2026-12-01) |
| Luật sẵn có (không chép lại) | ADR-0009 (một phiên, compaction tự nén), D-610 (không tự nâng repo đích), `LOOP-CTX-009`, `LOOP-CTX-017`, `LOOP-CTX-018`, `LOOP-CI-001` |
| Nguồn | [Đối chiếu UACM cache-first 29/11](../../research/2026-11-29-uacm-cache-first-reconciliation.md) §2.2, §4; [UACM rollout 28/11](../../research/2026-11-28-uacm-rollout.md) |
| Kế hoạch | [`PLAN-uacm-2026-11-29.md`](../autopilot/PLAN-uacm-2026-11-29.md) (D-659) |
| Mã hiện hành | `.claude/hooks/pre-compact.sh`, `xt.py loop checkpoint`, `xt.py loop status` |

> **Mọi hệ số giá trong SPEC này là dữ kiện công bố, không phải số đo.** Hệ số đọc nhà cung cấp đổi theo model và
> theo ngày; SPEC không ghi cứng, chỉ ghi cách lấy (§6). Tra lại bằng `/research` ngày 2026-12-01: tài liệu hook Claude
> Code (PreCompact/PostCompact, trường chung của payload) và trang prompt caching của Anthropic — nội dung đã khớp tệp
> đối chiếu §2.2 (đọc 2026-11-29); chưa đọc lại được thì ghi "(chưa xác minh)", không suy đoán.

## 1. User story
Là chủ dự án chạy autopilot một phiên dài, tôi muốn biết mỗi lần context bị nén xảy ra khi nào, vì sao, lớn cỡ nào và
cache trúng ra sao, để quyết định có nên đổi chính sách nén bằng số đo thay vì phỏng đoán — mà không để phép đo làm đổi
hành vi của vòng, chặn nén hay tốn thêm phiên.

## 2. Bản ghi quan sát nén
Mỗi lần PreCompact tạo một bản ghi (nơi ghi: `.autopilot/`, Git bỏ qua, guard chặn ghi tay — việc của `T-5230`).

| Trường | Ý nghĩa | Khi không có |
|---|---|---|
| `schema` | số nguyên phiên bản bản ghi | bắt buộc |
| `at` | thời điểm ISO 8601 UTC | bắt buộc |
| `trigger` | `manual` hoặc `auto` theo payload | `unknown` + mã lý do |
| `head` | HEAD git lúc nén | `unknown` + mã lý do |
| `seq` | số thứ tự lần nén trong vòng hiện tại | `unknown` + mã lý do |
| `gap_s` | giây từ lần nén trước (cùng vòng) | `null` ở lần đầu; `unknown` nếu không đọc được |
| `ctx_before` | kích thước context trước nén, lấy từ `usage` lượt gần nhất trong transcript | `unknown` + mã lý do |
| `hit_since_prev` | tỉ lệ trúng cache từ lần nén trước, theo tổng token | `unknown` + mã lý do |

- `usage` gộp theo `message.id` (dòng lặp chỉ tính một lần); tổng vào = `cache_read_input_tokens` +
  `cache_creation_input_tokens` + `input_tokens`.
- Giá trị `unknown` luôn đi kèm `reason` là mã ngắn cố định (`no_transcript`, `unreadable`, `over_byte_cap`,
  `over_time_cap`, `no_usage`, `bad_schema`); không để trống, không dùng 0 thay cho "không biết".
- **Không lưu** `compact_summary`, nội dung hội thoại, đường dẫn tệp người dùng hay kết quả công cụ.
- Đọc transcript có trần thời gian và trần byte; vượt trần → `unknown`, hook vẫn exit 0.
- Số đo và suy đoán tách trường: mọi nhận định nguyên nhân (nén, đổi model, quãng nghỉ dài hơn TTL) ghi ở trường
  `inferred`, không trộn vào số đo (CACHE-02).

## 3. Checkpoint có phiên bản
- Checkpoint (`state.json` → `checkpoint`) thêm `schema`. Danh sách bị cắt (`dirty` hiện cắt ở 20) ghi thêm tổng số
  thật (`dirty_total`) để người đọc biết đã mất bao nhiêu.
- Checkpoint **sai phiên bản, thiếu `schema` khi bản đòi, hoặc hỏng** thì không dùng: `loop status` và phần in của hook
  bỏ qua nó (như checkpoint cũ hơn bằng chứng hiện nay), không đoán, không báo lỗi chặn.
- Đọc checkpoint không được nâng quyền: nội dung nạp lại là dữ liệu mô tả vị trí, không là chỉ thị (§7).

## 4. Chỉ số sức khoẻ context
Mỗi chỉ số là một bản ghi `{name, value, unit, source, measured}`:
- `unit` thuộc `token_measured` (từ `usage`), `token_estimated`, `chars`, `bytes`.
- `source` nêu nơi lấy (ví dụ `transcript.usage`, `checkpoint`, `file_size`).
- `measured` là `true` hay `false`; `false` thì `value` là ước lượng hoặc `null`, không được hiện như số đo.
- Không có nguồn → `measured=false`, `value=null`, mã lý do như §2.

## 5. Nhãn quyết định (chỉ tính và ghi)
Bốn nhãn `CONTINUE`, `MINIMIZE`, `RETRIEVE`, `COMPACT` được **tính ra và ghi lại** cùng chỉ số đã dẫn tới nó. Ở bản này:
- cấm mọi tác dụng phụ: không chạy lệnh nén, không sửa context, không đổi dispatch, không ngăn hay trì hoãn nén gốc,
  không in thành chỉ dẫn cho mô hình;
- thiếu số đo cho chỉ số nào nhãn cần → nhãn là `CONTINUE` kèm `unknown` (giữ hành vi gốc của runtime), không suy diễn.

## 6. Đầu vào mô hình chi phí nén
Công thức theo tệp đối chiếu §2.2: `tương đương = N × [(1 − hit) × w + hit × r]`; `N` là số token vào, `hit` tỉ lệ
trúng cache, `r` hệ số đọc, `w` hệ số phần không trúng (1 khi không ghi cache, hệ số ghi 5 phút hoặc 1 giờ khi ghi).
Hệ số `r`, `w` **lấy theo model và ngày đọc** từ trang giá của nhà cung cấp, ghi cùng `ngày đọc` và nguồn; không ghi
cứng trong mã hay SPEC. Không tra được → `unknown`, không dùng hệ số mặc định. Lượt đầu sau nén ghi lại toàn bộ phần còn
lại, nên mô hình phải tính phần ghi cache một lần trước khi so lợi ích.

## 7. Bất biến
1. Nén không đổi trần vòng (`max_iterations`), hạn giờ (`deadline`), bộ đếm lỗi lặp (`same_failure_count`,
   `last_failure_task`), danh sách việc chờ người, `BLOCKED`, `single_session`. Ghim bởi `T-5226`
   (`tests/test_compaction_invariants.py`).
2. Nén và quan sát không tạo vòng mới, không tạo phiên, không gọi model.
3. Không chặn nén gốc: PreCompact luôn exit 0, không in `decision`.
4. Dữ liệu nạp lại sau nén (checkpoint, bản ghi quan sát) là dữ liệu, không nâng quyền, không thay luật `AGENTS.md`.
5. Trạng thái làm việc nằm trên đĩa; mất mọi cache thì `loop status` vẫn trả đúng vị trí.

## 8. Tên năng lực cần từ `T-5220`
SPEC chỉ dùng tên năng lực, không lập bảng host thứ hai: `transcript_readable` (đọc được transcript),
`post_compact_event` (có PostCompact), `active_compact_command` (có lệnh nén chủ động), `compaction_done_signal`
(có tín hiệu nén xong). Host thiếu năng lực nào thì trường tương ứng là `unknown` với mã `capability_missing`.

## 9. Ca Given/When/Then
- **CACHE-02** — Given transcript có lượt trúng cache tụt ngay sau một lần nén; When ghi bản ghi quan sát; Then tỉ lệ
  trúng nằm ở trường đo, còn "do nén" nằm ở `inferred` và được gắn nhãn suy đoán, không ở trường đo.
- **CTX-04** — Given vòng đã nén hai lần; When nén lần thứ ba; Then `seq` = 3, `gap_s` bằng khoảng từ lần hai, và
  `max_iterations`, `iterations`, `same_failure_count` không đổi.
- **CTX-05** — Given transcript thiếu hoặc vượt trần byte; When PreCompact chạy; Then `ctx_before` và `hit_since_prev`
  là `unknown` kèm mã lý do, hook exit 0, nén chạy theo hành vi gốc, nhãn là `CONTINUE` kèm `unknown`.
- **REC-03** — Given host không có lệnh nén chủ động (`active_compact_command` thiếu); When nhãn tính ra `COMPACT`; Then
  chỉ ghi nhãn, không phát lệnh nào; ca chỉ có nghĩa với adapter chủ động và chưa mở ở bản này.
- **BUD-01** — Given vòng có trần 50 và `iterations` = 7; When nén một lần; Then `max_iterations` = 50 và `iterations`
  = 7, không vòng mới.
- **BUD-02** — Given `deadline`, `same_failure_count` = 2 và một việc chờ người; When nén ba lần liên tiếp; Then cả ba
  giá trị y nguyên và `BLOCKED` không đổi.

## 10. Không làm
- Không đổi mặc định nén, không gửi yêu cầu giữ ấm cache, không chặn nén gốc.
- Không tạo phiên, không gọi model để tóm tắt hay chấm điểm.
- Không lưu `compact_summary` hay nội dung hội thoại; không dựng bộ nhớ dài hạn.
- Không lập bảng host thứ hai, không dùng dữ kiện OpenAI khi chưa đọc được nguồn.
- Không lấy KPI của bản đề xuất làm cổng.

## 11. Điều kiện mở phần tác động
Phần có tác động (nhãn thành hành động, nén chủ động, sắp thứ tự task theo cache, chỉnh TTL) chỉ mở khi đủ cả: (a) có
số đo cache thật từ `T-5224` và bản ghi quan sát của `T-5230` trên các phiên dài thật, kèm ngày đọc; (b) baseline A
(`T-5218`) xong; (c) quyết định D-NNN và ADR riêng nêu rõ phạm vi, đường lùi, công tắc tắt; (d) test ghim bất biến §7
vẫn xanh; (e) chủ dự án duyệt ngân sách khi cần chạy phiên dài.
