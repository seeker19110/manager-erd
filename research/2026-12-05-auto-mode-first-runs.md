# Chế độ quyền Auto — điều quan sát được trong một phiên cloud thật (2026-12-05)

> Phục vụ `T-5270` ([PLAN](../docs/autopilot/PLAN-auto-mode-2026-12-04.md), [nghiên cứu gốc](2026-12-04-auto-mode.md)). Nguồn: một phiên
> Claude Code cloud làm việc trên repo này nhiều giờ, gồm mở và theo dõi một PR, hai lần rà bằng subagent, hai lượt `git commit` qua
> cổng, một lần bị tóm tắt context. Đây là **quan sát một phiên**, không phải đo có kiểm soát; mục nào không đủ chứng cứ ghi
> "chưa kết luận". **Không biết phiên chạy ở Auto hay chế độ khác** — phiên không đọc được chế độ quyền của chính nó — nên mọi
> mục dưới đây chỉ có nghĩa nếu phiên đang ở Auto (cần chủ dự án xác nhận ở bộ chọn chế độ quyền).

## Kết quả theo câu hỏi của T-5270

| Câu hỏi | Quan sát | Kết luận |
|---|---|---|
| `pr reviewed` có bị xét như merge/tự phê duyệt không | Chạy `xt.py pr reviewed --clean …` đăng review lên PR #1058: thành công, `.autopilot/reviews.json` có bản ghi `published: true`; không từ chối, không hộp thoại | Không bị chặn trong phiên này (1 lần) |
| Dấu `xt-review` có bị xét như tự phê duyệt không | Dấu được đăng cùng lệnh trên, không có từ chối nào ở sổ | Không bị chặn (1 lần) |
| `gh pr ready` có bị xét như merge không | `gh api -X POST …/pulls/1058/ccr/ready_for_review` trả `{"draft":false}`; chưa dùng dạng `gh pr ready` | Không bị chặn qua REST (1 lần); dạng `gh pr ready` chưa thử |
| Có lần nén do hội thoại quá dài cho bộ phân loại trước mốc `autoCompactWindow` | Phiên bị tóm tắt một lần, nhưng `.autopilot/compactions.jsonl` **không tồn tại** sau đó | Giải thích được (đọc mã 2026-12-05): `pre-compact.sh` thoát ngay khi chưa có `.autopilot/state.json`, tức vòng chưa `loop init`; phiên này chưa chạy `loop init` (`.autopilot/` chỉ có `guard-log.jsonl`, `reviews.json`, `state.lock`). Không phải lỗi hook; chưa chạy hook với payload giả nên chưa xác nhận bằng chạy |
| Lần chặn trong subagent có đi cùng hộp thoại ở phiên chính không | Hai reviewer báo guard chặn lệnh (ghi `.claude/settings.json`; lệnh `-c` nạp `xt`); đó là **guard hook**, không phải bộ phân loại; phiên chính không thấy hộp thoại | Chưa kết luận cho bộ phân loại: chưa có từ chối nào của bộ phân loại trong subagent |

## Sổ từ chối của bộ phân loại

`xt.py loop denied` in rỗng sau cả phiên: **không có từ chối nào của bộ phân loại** được ghi. Hai cách đọc, chưa phân biệt được:
(a) phiên ở Auto và bộ phân loại không chặn gì; (b) phiên không ở Auto, hoặc hook `PermissionDenied` không chạy ở phiên cloud.
Muốn phân biệt: xem chế độ quyền thật của phiên, và chạy một lệnh mà bộ phân loại chắc chắn từ chối rồi đếm sổ.

## Việc cần làm tiếp (không làm trong task này)

- Xác nhận thiếu `compactions.jsonl` là do chưa `loop init`: `loop init` rồi chạy `bash .claude/hooks/pre-compact.sh` với payload giả, xem tệp. Phiên dài thật (T-5231) phải `loop init` trước, nếu không không có số nén.
- Thử `gh pr ready` dạng lệnh gốc ở phiên Auto đã xác nhận chế độ.
- Cần lấy số 14 ngày từ sổ (`T-5269`) trước khi kết luận về tần suất chặn.
