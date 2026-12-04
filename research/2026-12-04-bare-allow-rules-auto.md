# Luật allow tên trần còn hiệu lực ở chế độ Auto — `Edit`, `Write`, `WebFetch`, `WebSearch` (T-5273)

> Ngày: 2026-12-04 · Trạng thái: rà và đề xuất; **không đổi settings hay guard** (T-5273: không tự nới, không tự siết) ·
> Căn cứ: [nghiên cứu chế độ Auto](2026-12-04-auto-mode.md) §5 dòng 13 · Đề xuất: [ADR-0129](../docs/adr/0129-narrow-bare-allow-rules.md)

## Câu hỏi
`.claude/settings.json` có `permissions.allow` = `Read`, `Edit`, `Write`, `Glob`, `Grep`, `WebFetch`, `WebSearch`, `Bash`.
Ở Auto, luật cho phép thực thi tùy ý (`Bash(*)`, tên trần `Bash`) bị bỏ, nên Bash sang bộ phân loại. Bốn luật còn lại
không bị bỏ và quyết ở bước allow, trước bộ phân loại. Với từng luật: guard đang chặn gì, điều gì đi thẳng?

## Nguồn (đọc 2026-12-04)
- TL1 — https://code.claude.com/docs/en/permissions: "To pre-approve paths outside them too, write the bare name of each
  tool you want, such as `Edit` or `Read`." · "Some calls still aren't pre-approved, such as writes to protected paths and
  reads from network paths." · "`WebFetch` | Matches all web fetch requests" · "using WebFetch alone doesn't prevent network
  access. If Bash is allowed, Claude can still use `curl`".
- TL2 — https://code.claude.com/docs/en/permission-modes: khoá `permissions.blockWritesOutsideWorkingDirectories`
  (≥ 2.1.314) làm Claude Code "refuses `Write`, `Edit`, and `NotebookEdit` calls there"; danh sách đường dẫn được bảo vệ
  (`.git`, `.claude` trừ `.claude/worktrees/`, `.vscode`, `.idea`, `.husky`, `.devcontainer`; tệp `.gitconfig`, `.bashrc`,
  `.bash_profile`, `.zshrc`, `.profile`, `.envrc`, `.npmrc`, `.mcp.json`, `.claude.json`) và bảng theo chế độ: ở `auto`
  ghi vào đường dẫn được bảo vệ do bộ phân loại quyết — phần này đọc qua bản tóm tắt của công cụ tải trang, **chưa đối chiếu
  nguyên văn**.
- REPO — chạy `guard.py edit` với payload `Write` + `permission_mode: auto` (2026-12-04, nhánh có T-5268).

## Kết quả

| Luật | Guard chặn | Đi thẳng, không qua bộ phân loại (ở Auto) | Đánh giá |
|---|---|---|---|
| `Edit`, `Write` | Công tắc tắt hook, tệp git/cấu hình git (cả `~/.gitconfig`), hook git, dòng ký GO-NO-GO, tệp bí mật trong dự án, cache CLI; hỏi→cho qua với cấu hình cổng/harness, bằng chứng, migration đã có, test bị làm yếu | Mọi tệp **ngoài dự án** không thuộc danh sách bảo vệ: `~/.ssh/authorized_keys`, `~/.config/autostart/*.desktop`, `~/.local/bin/*` (đứng trước PATH), `~/.config/systemd/user/*`, tệp của repo khác trên máy. REPO: guard trả im lặng (`NONE`) cho `~/.bashrc`, `~/.ssh/authorized_keys`, `~/.config/autostart/x.desktop`, `/tmp/x.txt` | **Lỗ.** `~/.bashrc`, `.claude`… vẫn sang bộ phân loại vì là đường bảo vệ (TL2), nhưng nhiều đường dai dẳng khác thì không |
| `WebFetch` | Không có hook nào khớp `WebFetch` | Mọi URL, kể cả URL mang dữ liệu trong query (rò dữ liệu một chiều) | **Lỗ nhỏ hơn**: `curl` qua Bash đã sang bộ phân loại, còn `WebFetch` thì không; nội dung trả về là dữ liệu, không phải chỉ thị (AGENTS.md §3) |
| `WebSearch` | Không có hook | Truy vấn tìm kiếm (chuỗi do agent đặt) | Rủi ro thấp: không chọn được máy đích; không tìm thấy tài liệu riêng cho Auto |
| `Read`, `Glob`, `Grep` | `deny` tĩnh cho `.env*`, khoá, `.netrc`… | Đọc tệp khác | Ngoài phạm vi T-5273 (chỉ đọc) |

## Đề xuất (ADR-0129, chủ dự án duyệt 2026-12-04 — D-725)
1. Đặt `permissions.blockWritesOutsideWorkingDirectories: true` ở settings của khung (claude_min_version 2.1.332 đã đủ):
   đóng nhóm ghi ngoài thư mục làm việc ở mọi chế độ. Thư mục tạm cần ghi khai qua `additionalDirectories` hoặc dùng
   scratchpad của phiên. Phải đo trước: worktree ngoài cây (`../wt-*`), `~/.claude/projects/*/memory/` và scratchpad có
   thể bị chặn theo.
2. Thay `WebFetch` tên trần bằng danh sách `WebFetch(domain:…)` của các nguồn sống hay dùng, hoặc bỏ khỏi `allow` để ở
   Auto nó sang bộ phân loại.
3. Giữ `WebSearch`.
4. Không thêm luật guard cho đường dẫn ngoài dự án: đó là việc của lớp settings (đặt đúng nhà), không chép luật lớp ngoài vào guard (D-720).

## Chưa xác minh
Bảng protected paths đầy đủ và hàng `plan` của TL2 (chỉ có bản tóm tắt); `blockWritesOutsideWorkingDirectories` có chặn
cả ghi vào worktree phụ đã đăng ký và thư mục memory của Claude Code hay không — cần thử trên máy trước khi bật.
