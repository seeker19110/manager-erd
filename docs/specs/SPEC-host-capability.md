# SPEC-host-capability — Hợp đồng năng lực host máy đọc

| Trường | Giá trị |
|---|---|
| ID tính năng | AEF năng lực host (`T-5220`; ca CAP-01, CAP-02 của hồ sơ) |
| Trạng thái | Draft — chưa có mã; mã là task riêng, đăng ký khi SPEC được duyệt |
| Phiên bản | 0.1 (2026-12-02) |
| Luật sẵn có (không chép lại) | ADR-0064, ADR-0068 lát D (mức hỗ trợ), ADR-0082, ADR-0097 (bề mặt hợp đồng) |
| Nguồn | [Ma trận host](../../framework/templates/harness/README.md) (T-5118), [`tests/test_adapters.py`](../../tests/test_adapters.py), [đối chiếu AEF](../../research/2026-11-29-aef-proposal-reconciliation.md) |
| Kế hoạch | [`PLAN-aef-2026-11-29.md`](../autopilot/PLAN-aef-2026-11-29.md) |

## 1. User story
Là người điều phối việc trên nhiều host, tôi muốn hỏi máy "host này, bản này, có làm được thao tác kia không" và nhận
câu trả lời kèm nguồn và hạn, để không giao việc cần một rào mà host không có.

## 2. Bản ghi năng lực
Một dòng là một bộ (thao tác, host, phiên bản host).

| Trường | Ý nghĩa | Ràng buộc |
|---|---|---|
| `operation` | `pretool_shell`, `pretool_edit`, `pretool_mcp`, `pretool_read`, `stop`, `session_start`, `pre_compact`, `skill`, `ask` | tập đóng; thêm giá trị là đổi hợp đồng |
| `host` | tên host đúng như `xt_adapter.HOSTS`, thêm `claude` | không bí danh |
| `version` | chuỗi bản đã đọc hoặc đã chạy | bắt buộc; không có thì `unknown` |
| `state` | `supported`, `unsupported`, `unknown` | xem §3 |
| `source` | `live_fixture`, `documented_payload`, `source_read`, `none` | bắt buộc |
| `evidence` | đường tệp fixture hoặc tài liệu trong repo | bắt buộc khi `state` khác `unknown` |
| `checked` | ngày ISO 8601 | bắt buộc |
| `expires` | ngày ISO 8601 | bắt buộc; mặc định `checked` + 90 ngày |

Bản máy đọc là một tệp JSON `{"schema": 1, "capabilities": [...]}`, thứ tự dòng tất định (host, thao tác, phiên bản).

## 3. Luật trạng thái
1. Chỉ `source: live_fixture` (payload thật kèm bản và ngày, `tests/fixtures/harness/<host>/`) mới được `supported`.
2. `unsupported` cần nguồn nói rõ host không có thao tác (`source_read` hoặc tài liệu); vắng thông tin là `unknown`.
3. Quá `expires` thì người đọc coi như `unknown`; tệp không tự sửa.
4. **Năng lực bắt buộc mà `unknown` là không đủ.** Hàm đọc trả "không đủ" cho `unknown`, `unsupported`, dòng thiếu, tệp
   hỏng hay `schema` lạ.
5. Khớp phiên bản là khớp nguyên chuỗi; không suy bản mới hơn từ bản cũ.

## 4. Sinh, không viết tay
- Dữ liệu sinh từ ma trận host của T-5118 và bảng payload của `tests/test_adapters.py`; không có danh sách thứ hai
  chỉnh tay. Muốn máy đọc được ma trận thì chuyển ma trận thành dữ liệu rồi sinh bảng Markdown từ đó (một nhà).
- Vị trí đề xuất: `framework/templates/harness/host-capability.json`. Khi hiện thực, thêm số `schema` vào mục (3) của
  `tests/fixtures/contract-surface.json` (ADR-0097); đây là thêm vào, không phá hợp đồng.
- Test đối chiếu: mọi host trong `xt_adapter.HOSTS` có dòng cho mọi `operation`; tệp sinh lại trùng byte.

## 5. Tiêu chí chấp nhận
- **CAP-01** · Given dòng (`pretool_shell`, `codex`, bản X) chỉ có `documented_payload` · When hỏi năng lực bắt buộc ·
  Then trạng thái đọc ra không phải `supported` và câu trả lời là "không đủ".
- **CAP-02** · Given dòng `supported` từ `live_fixture` đã quá `expires`, hoặc hỏi một bản host không có dòng ·
  When hỏi · Then đọc ra `unknown`, "không đủ", kèm mã lý do (`expired`, `no_row`).
- **CAP-03** · Given tệp JSON hỏng hoặc `schema` khác 1 · When đọc · Then "không đủ" với `bad_file`; không ném lỗi ra
  hook.
- **CAP-04** · Given dòng `state: supported` với `source` khác `live_fixture` · When kiểm tệp · Then kiểm đỏ.

## 6. Hiện trạng khi viết
Theo README adapter: chưa host nào ngoài Claude Code có payload thật. Vậy bản sinh đầu tiên không được có dòng
`supported` cho các host đó. Dòng của `claude` cũng chỉ `supported` khi có fixture live trong repo; "host gốc" không tự
là bằng chứng.

## 7. Ngoài phạm vi
Chọn host cho một việc (`T-5221`), đổi dispatch, chạy host thật để lấy fixture (tốn hạn mức tài khoản của chủ dự án).

## 8. Câu hỏi mở
- [ ] [không chặn] Hạn 90 ngày có hợp với nhịp phát hành của từng host không — xét lại khi có hai lượt làm mới.
- [ ] [chặn hiện thực] Ma trận T-5118 có cột chữ tự do ("34 sự kiện; …"): phải tách thành trường trước khi sinh.

## Thay đổi
| Phiên bản | Ngày | Gì | Duyệt |
|---|---|---|---|
| 0.1 | 2026-12-02 | tạo (T-5220) | phiên chính |
