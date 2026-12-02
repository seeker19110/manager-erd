# ADR-0125: PROGRESS đo bằng ký tự, hook nạp theo thứ tự ưu tiên mục

- **Trạng thái:** Đã chấp nhận ngày 2026-12-02 (T-5120, [SPEC-accessible-multihost](../specs/SPEC-accessible-multihost.md) §9).
- **Thay một phần:** [ADR-0091](0091-progress-hook-cap-and-split-constraints.md), chỉ quyết định 1 (trần `PROGRESS.md` và
  hook 8 192 byte, cắt từ cuối). Quyết định 2, 3 và phần "Ràng buộc bổ sung cho ADR-0090" giữ nguyên.
- **Trạng thái triển khai:** Đã triển khai: `scripts/xt.py` (`PROGRESS_MAX_CHARS`, `PROGRESS_PRIORITY_MAX_CHARS`,
  `cmd_progress_check`), `.claude/hooks/session-start.sh` (chú thích hai trần, bước ghép PROGRESS), `tests/test_hooks.py`
  (`SessionStartUtf8Test`), `tests/test_xt.py` (`ProgressCheckTest`).

## Bối cảnh

Trần kênh của `additionalContext` là 10 000 ký tự (code.claude.com/docs/en/hooks, đọc 2026-11-28). Hook giữ tổng ≤ 9 800 và
cho PROGRESS phần còn lại sau khối Autopilot, Git và dòng luật. Theo ADR-0091, hook cắt PROGRESS **từ cuối**: cắt 8 192 byte,
rồi cắt theo ngân sách ký tự. `progress-check` đo byte. Đo ngày 2026-11-28 (SPEC §9.1): PROGRESS của repo khung có 8 187 byte,
khoảng 7 294 ký tự. Khi khối Autopilot đầy, ngân sách còn khoảng 6 600 ký tự. Phần bị cắt là **Bàn giao phiên**, mục cần nhất
để "tiếp tục", trong khi mục **Quyết định** (đã có nhà ở ADR và DECISIONS.md) vẫn còn đủ. Đo bằng byte cũng phạt tiếng Việt,
vì mỗi ký tự có dấu chiếm 2–3 byte.

## Quyết định

1. **Thứ tự ưu tiên khi thiếu chỗ** (hook). Phần ưu tiên gồm dòng 1, `## Đang làm`, `## Tiếp theo` và `## Bàn giao phiên`.
   PROGRESS (4 mục awk giữ lại, chuẩn hoá NFC và LF) vượt ngân sách thì hook làm lần lượt:
   1. Thay thân mục Quyết định bằng đúng một dòng `[mục Quyết định không nạp vì thiếu chỗ — đọc PROGRESS.md]`.
   2. Nếu vẫn vượt, cắt từ cuối mục Tiếp theo kèm dấu cắt hiện có. Đang làm và Bàn giao giữ nguyên.
   3. Nếu vẫn vượt (không có mục Tiếp theo, hoặc Đang làm và Bàn giao tự chúng quá dài), cắt từ cuối như trước, một dấu.

   Đầu ra giữ thứ tự mục như trong tệp.
2. **Đo bằng ký tự.** Hook bỏ bước cắt 8 192 byte và không chặn trước theo byte nào: bốn mục đi vào bước ghép qua stdin
   (không qua đối số, nên không vướng trần độ dài đối số), để bước 1.1 thấy cả tệp. Chặn byte trước bước ưu tiên từng làm mất
   mục Bàn giao mà không có dấu cắt khi mục Quyết định phình (review #1007). `progress-check` có hai trần:
   - `PROGRESS_MAX_CHARS` = **8 800** cho cả tệp. Vượt thì **đỏ**, như trần byte trước đây.
   - `PROGRESS_PRIORITY_MAX_CHARS` = **5 000** cho dòng 1 cộng ba mục ưu tiên. Vượt thì chỉ **cảnh báo** (exit 0): nêu số ký tự
     từng mục và gợi ý dời việc ở Tiếp theo sang PLAN. Luật mới không được làm dự án đích đỏ ngay khi nâng bản; hook vẫn xử lý
     phần vượt bằng bước 1.2. Nâng cảnh báo thành lỗi là một ADR sau ít nhất một bản phát hành.
   - Phép đo của `progress-check`: dòng 1 + 1, cộng với mỗi mục khác Quyết định là `len("## <tên>\n<thân>") + 1`. Phép đo
     này không nhỏ hơn số ký tự hook ghép (hook bỏ `\n` cuối tệp và chuẩn hoá NFC), nên phần ưu tiên ≤ trần thì bước 1.2
     không xảy ra.
3. **Hai trần ở một nơi, test ghim.** Hook ghi `PROGRESS_LIMIT_CHARS=` và `PROGRESS_PRIORITY_CHARS=` trong chú thích, vì
   hook cắt theo ngân sách thật chứ không theo hai trần này; gán biến mà không dùng thì shellcheck (SC2034) đỏ. Test ghim hai
   số bằng hằng của `xt.py`.

## Phép tính hai trần

Đo bằng chính hook: dựng repo giả, không có `PROGRESS.md`, khi đó `additionalContext` đúng bằng phần còn lại (`rest`). Ngân
sách PROGRESS = `9 800 − len(rest) − len(head) − 2`, với `head` = `===== PROGRESS.md (trạng thái phiên trước) =====\n` (49).

| Ca | Điều kiện | `len(rest)` | Ngân sách | Trần |
|---|---|---|---|---|
| Xấu nhất | Khối Autopilot 2 400 ký tự; nhánh và repo đúng 200 byte ASCII, nên dòng gợi ý tên phiên lặp lại cả hai; log 1 200 byte; dòng luật trỏ `.xtemplates/framework` | 4 667 | 5 082 | Ưu tiên: 5 082 − 71 = 5 011 → **5 000** |
| Tham chiếu | Autopilot tắt; nhánh và repo 40 ký tự; log 3 dòng khoảng 300 ký tự; dòng luật `.xtemplates/framework` | 862 | 8 887 | Cả tệp: → **8 800** (≥ 8 192) |

Số 71 là cái giá của dòng thay thế: `## Quyết định` (13), xuống dòng (1) và dòng thay thế (57). Dấu `\n` nối mục đã có trong
phép đo `+ 1` của `progress-check`. Ca xấu nhất với phần ưu tiên đúng 5 000 cho tổng 9 788 ký tự (ACC-120-1). Phần dư 12 ký tự
và 200 ký tự đến trần kênh đủ cho số tệp chưa commit dài thêm vài chữ số. Các số lấy từ hook ở lúc ADR này được viết. Đổi khối
Git, Autopilot hay dòng luật thì đo lại, vì ACC-120-1/2 sẽ đỏ.

Dự án đích: PROGRESS cũ ≤ 8 192 byte có ≤ 8 192 ký tự nên không đỏ khi nâng bản. Nếu phần ưu tiên quá 5 000 thì nhận cảnh báo.

## Hệ quả

- Bàn giao phiên và Đang làm không còn bị cắt vì mục Quyết định dài.
- PROGRESS tiếng Việt được thêm chỗ: tệp 9 500 byte mà ≤ 8 800 ký tự vẫn xanh.
- Ở phiên có Autopilot đầy, mục Quyết định có thể chỉ còn dòng trỏ tệp; phiên cần thì đọc `PROGRESS.md`.

## Đường lùi

Revert commit của T-5120: hook trở lại cắt từ cuối với `PROGRESS_LIMIT=8192`, `progress-check` trở lại `PROGRESS_MAX_BYTES`.
Không có dữ liệu nào trên đĩa đổi định dạng.

## Phương án đã xét

- **Giữ ADR-0091 (cắt từ cuối, 8 192 byte):** loại. Mất Bàn giao phiên trước Quyết định, và tiếng Việt bị phạt theo byte.
- **Nâng trần lên 100 kB hoặc nạp PROGRESS qua kênh khác:** loại. Trần kênh là 10 000 ký tự, ADR-0089 đã thử 40 960 byte và gây
  AUD-HAR-461. Đổi kênh là đổi giao thức phiên, cần ADR riêng (SPEC §9.4).
- **Trần ưu tiên đỏ ngay:** loại. Dự án đích sẽ đỏ khi nâng bản mà chưa kịp dọn PROGRESS (giữ đường lùi, AGENTS.md §4).
