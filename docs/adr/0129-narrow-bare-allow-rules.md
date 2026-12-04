# ADR-0129: Thu hẹp luật allow tên trần `Edit`/`Write`/`WebFetch`

- **Trạng thái:** Chấp nhận ngày 2026-12-04 — chủ dự án duyệt cả hai việc (D-725); đề xuất từ T-5273. Triển khai qua
  T-5274 (`WebFetch` theo domain) và T-5275 (`blockWritesOutsideWorkingDirectories`, thử trên máy trước khi bật).
- **Liên quan:** [ADR-0017](0017-allow-all-bash-behind-fences.md), [ADR-0127](0127-auto-mode-three-layers.md).
- **Căn cứ:** [`research/2026-12-04-bare-allow-rules-auto.md`](../../research/2026-12-04-bare-allow-rules-auto.md).

## Bối cảnh
Ở Auto, luật `Bash` tên trần bị bỏ nên lệnh Bash sang bộ phân loại; `Edit`, `Write`, `WebFetch` tên trần thì không bị bỏ
và quyết ở bước allow. Tên trần `Edit`/`Write` cho ghi cả ngoài thư mục làm việc (tài liệu permissions, đọc 2026-12-04);
trừ danh sách đường dẫn được bảo vệ, các tệp như `~/.ssh/authorized_keys`, `~/.config/autostart/*` đi thẳng — guard
không có luật cho chúng. `WebFetch` tên trần khớp mọi URL.

## Quyết định đề xuất
1. Thêm `permissions.blockWritesOutsideWorkingDirectories: true` vào `.claude/settings.json` của khung (cài sang dự án
   đích), sau khi thử trên máy rằng worktree phụ, scratchpad và thư mục memory vẫn ghi được hoặc khai qua
   `additionalDirectories`.
2. Thay `WebFetch` bằng danh sách `WebFetch(domain:…)` của nguồn sống hay dùng (tài liệu Claude Code, GitHub, PyPI,
   npm, OSV…) hoặc bỏ khỏi `allow`.
3. Giữ `WebSearch`, `Read`, `Glob`, `Grep`.

## Phương án đã xét
- **Thêm luật guard chặn ghi ngoài dự án:** loại — trùng việc của settings, guard không phải nhà của luật đường dẫn ngoài
  dự án, và khó đúng với worktree/scratchpad.
- **Giữ nguyên:** loại nếu chủ dự án chấp nhận chi phí đo — lỗ ghi dai dẳng ngoài dự án là thật.

## Đường lùi
Gỡ khoá `blockWritesOutsideWorkingDirectories` và trả lại `WebFetch` tên trần trong `.claude/settings.json`.
