# Mẫu đo cache của chính khung (T-5224)

> Ngày đo: 2026-12-03 · Host: Claude Code 2.1.333–2.1.334, một máy · Script: [`sample.py`](evidence/uacm-cache/sample.py) · Số liệu: [`SAMPLE.json`](evidence/uacm-cache/SAMPLE.json)

## Cách đo
`python3 -I research/evidence/uacm-cache/sample.py <thư mục transcript của repo> <tệp ra> 6`: sáu phiên mới nhất có từ 50 lượt trả lời, gộp `message.usage` theo `message.id`. Kết quả chỉ có số đếm; không nội dung hội thoại, mã phiên hay tên model. Hai phiên đã qua nén (3, 5), bốn phiên có subagent (2–5).

"Lượt tụt" là lượt có tỉ lệ trúng dưới 0,5 ngay sau lượt từ 0,5 trở lên, tổng vào từ 20 000 token. **Nguyên nhân là suy đoán** theo sự kiện đứng trước (nén, đổi model, đổi effort, nghỉ quá TTL), không phải số nhà cung cấp trả.

## Số đo (cộng sáu phiên)
| Luồng | Tổng token vào | Tỉ lệ trúng mỗi phiên | TTL của lớp ghi | Token không trúng ở các lượt tụt |
|---|---|---|---|---|
| Phiên chính | 191,2 triệu | 0,984–0,993 | chỉ 1 giờ | 0,25 triệu (0,13 % tổng vào) |
| Subagent | 343,2 triệu | 0,947–0,971 | chỉ 5 phút | khoảng 8,0 triệu (2,3 % tổng vào), trong đó khoảng 7,9 triệu đoán do nghỉ quá TTL (44 lượt) |

Lớp ghi cache của subagent cộng lại khoảng 15,5 triệu token: các lượt tụt đoán do nghỉ quá TTL chiếm khoảng một nửa.

Phần ký tự của kết quả công cụ trong phiên chính: 0,23–0,79 (**ước lượng** theo ký tự, không phải token).

## Kết luận
- **C05 (TTL, breakpoint): có lý do xét lại, riêng cho subagent.** Lớp ghi 5 phút cùng 44 lượt tụt sau quãng nghỉ dài hơn 5 phút. Chưa đủ để đổi mặc định: nguyên nhân là suy đoán, một host, một máy, và chưa so giá ghi của lớp 1 giờ với phần đọc tiết kiệm được.
- **C02 (sửa prefix): chưa thấy lý do.** Phiên chính trúng từ 0,984; lượt tụt "không rõ" chỉ vài lượt, mỗi lượt dưới 0,1 triệu token.
- Không đổi hành vi nào ở lát này.

## Giới hạn
Chưa đo phiên cloud hay host khác. Số model mỗi phiên là 1 nên chưa quan sát được lượt tụt do đổi model hay đổi effort.
