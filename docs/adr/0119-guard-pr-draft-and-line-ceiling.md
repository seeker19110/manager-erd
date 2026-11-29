# ADR-0119: Guard chặn PR mở không nháp (LOOP-STOP-031) và nới trần dòng của guard thêm 64 dòng

- **Trạng thái:** Đã chấp nhận ngày 2026-11-29 (D-655, T-5077).
- **Liên quan:** [ADR-0105](0105-merge-queue-by-pr-number.md), [ADR-0018](0018-deny-dangerous-allow-rest.md), [ADR-0104](0104-guard-line-ceiling-for-glob-only-tags.md).

## Bối cảnh

`LOOP-STOP-031` (a) đòi mọi PR mở bằng `gh pr create --draft` hoặc MCP `create_pull_request` với `draft: true`, để chỉ PR số nhỏ nhất cùng nhánh đích chạy CI. Luật mới là chữ trong khung; chưa có máy chặn nên agent mở PR không nháp vẫn qua và kích CI ngoài hàng đợi.

## Quyết định

- Guard chặn hai dạng lúc đặt: `gh pr create|new` và MCP `create_pull_request`. Hàm `draft_rule` và `mcp_draft` nằm cạnh `title_rule`/`mcp_title`, nối vào đúng hai chỗ gọi của chúng.
- **Danh sách đóng.** `gh pr create` chỉ qua khi guard thấy cờ nháp ở vị trí cờ: `--draft`, `--draft=true` (và các giá trị `PFLAG_TRUE`), hay cụm cờ ngắn. Cụm được đọc **từng chữ như pflag** (`_gh_short_cluster`): `d e f w` là bool, `=` sau một chữ bool đặt giá trị cho chính chữ đó (`-dd=false`, `-ed=0` là không nháp), chữ ăn giá trị (`t b F B H a l m p r T R`) nuốt phần còn lại của cụm hoặc token kế (`-dt x` là nháp; `-td x` là tiêu đề `d`), chữ lạ → chặn. Cờ đặt nhiều lần lấy lần cuối (`--draft --draft=false` bị chặn). Giá trị của cờ khác (`-b --draft`, `--title --draft`) và mọi thứ sau `--` không tính là cờ. Chữ còn mở rộng lúc chạy (`$FLAGS`) bị chặn; lý do ghi rõ viết `--draft`. Hai review độc lập liên tiếp tìm ra lách ở dạng `=` của cờ ngắn gộp; lớp lỗi lặp nên chuyển từ vá ca sang phân tích từng chữ, kèm test sinh biến thể mọi cụm `[dfw]{1,3}`. MCP: chỉ `draft` đúng bằng `true` (chuỗi `"true"`, số `1` đều bị chặn).
- **Phạm vi.** Chỉ áp khi `xt.yaml` của dự án khai tường minh `merge_queue: fifo` (mẫu cài sẵn và repo khung đều khai). Guard không import `xt.py` nên không đọc được mặc định "bật"; repo không khai khoá, hay khai `off`, không bị ảnh hưởng.
- **Không có ngoại lệ trong guard** (D-655): biến môi trường do chính agent đặt được và khoá `xt.yaml` agent cũng sửa được, đều là đường lách. Hotfix không nháp do người tự chạy ở terminal của họ, ngoài phiên agent.
- Giới hạn đã biết (review 2026-11-29): mở PR bằng `gh api repos/*/pulls`, GraphQL `createPullRequest` hay `curl` chưa bị luật nháp chặn; việc riêng, ghi nợ 🟠. Cờ ngắn nhận giá trị qua `=` (`-d=false`) được tính như cờ nháp.
- Ngoài phạm vi: `xt.py upgrade open-pr` và workflow `xt-field.yml` mở PR không nháp, là việc riêng sau T-5075.

Nâng `LINE_CAPS` của `.claude/hooks/guard.py` từ 24.689 lên 24.753, đúng số đo sau sửa. Trần của các tệp khác giữ nguyên.

Phương án đã xét: (1) tiền tố biến môi trường cho phép ngoại lệ (đơn giản nhưng agent tự đặt); (2) khoá `xt.yaml` cho ngoại lệ (thêm một lớp diff, agent vẫn sửa được); (3) áp luật cho mọi repo không cần khoá (chặn cả repo không dùng hàng đợi, và đòi sửa nhiều test hiện có dùng `gh pr create` không nháp). Chọn không ngoại lệ và áp theo khoá tường minh.

## Hệ quả

- Guard mới là tập cha của guard cũ: chỉ thêm một lý do chặn; không lệnh nào được nới. Corpus `guard.json` thêm 6 ca (chặn, cờ cuối thắng, hai ca đối chứng nháp và `merge_queue: off`, hai ca MCP).
- Lệnh `gh pr create` và `create_pull_request` trong sáu tệp test cũ (`test_green_gh`, `test_guard_audit1019`, `test_guard_default_deny`, `test_guard_signoff8`, `test_guard_signoff9`, `test_guard_strict`) kỳ vọng "qua" hay một lý do chặn khác nên được thêm `--draft`/`draft: True`; chúng tiếp tục kiểm đúng luật của mình.
- Dạng chặn oan chấp nhận được: lệnh dựng từ biến (`$FLAGS`) và chữ cờ lạ trong cụm; viết `--draft` là đủ.
- Dự án đích nhận luật khi cài lại khung.
- Nới trần lần sau vẫn cần ADR riêng.
