# ADR-0122: `--harness gemini` cũng sinh gương skill `.agents/skills`

- **Trạng thái:** Đã chấp nhận ngày 2026-12-02 (T-5114, [SPEC-accessible-multihost](../specs/SPEC-accessible-multihost.md) §4).
- **Tiếp nối:** [ADR-0082](0082-codex-harness-generated.md) (bộ sinh gương), [ADR-0064](0064-multi-provider-harness.md) lát B (adapter hook).

## Bối cảnh

Trong sáu host có adapter, Cursor, Copilot và OpenCode đọc thẳng `.claude/skills`; Codex đọc gương `.agents/skills` do ADR-0082 sinh. Gemini CLI không đọc `.claude/skills`: trang geminicli.com/docs/cli/skills (đọc 2026-12-02) nêu skill ở `.gemini/skills/` và bí danh `.agents/skills/`, không nêu cấu hình bật riêng. Kết quả: `--harness gemini` chỉ ghi `.gemini/settings.json` nên Gemini không nhận skill nào của khung.

## Phương án đã xét

1. **Sinh gương `.gemini/skills`.** Thêm một cây thứ hai cùng nội dung, một đường dẫn mới phải quản hash.
2. **Dùng bí danh `.agents/skills` bằng bộ sinh có sẵn.** Cùng cây với Codex: tệp sinh đúng một lần dù bật một hay hai host; không thêm đường dẫn.
3. **Không làm** (người dùng tự chép). Gemini là host duy nhất không có skill khung.

## Quyết định

Chọn phương án 2.

1. Phần **skill** của bộ sinh chạy khi `--harness` có `codex` hoặc `gemini` (`MIRROR_HOSTS`, `mirror_hosts`). Phần **agent** (`.codex/agents`), `model` theo `--codex-models` và `.codex/hooks.json` vẫn chỉ khi có `codex`.
2. Luật ghi giữ nguyên (`classify_bytes`: `copied`/`kept`/`updated`/`kept-own`/`updated-new`/`skipped-source`; không đọc/ghi xuyên symlink). Hash ghi ở map `codex_files` của manifest cho mọi tệp `.agents/skills/*`, dù host nào sinh: một chủ cho một đường dẫn, đổi tên map làm hỏng nâng cấp của dự án đã cài; tên `codex_files` là tên lịch sử. Khi chỉ chạy `gemini`, các bản ghi `.codex/*` đã có được giữ nguyên.
3. `--plan --harness gemini` liệt kê các tệp `.agents/skills/*` với hành động như cài thật. Log: `✓ skill mirror (.agents/skills) cho <host,…>`.
4. Không sửa `.gemini/settings.json` ngoài khoá hook khung đã quản; trang tài liệu không đòi cấu hình bật skill.
5. **Không sinh cho Cursor, Copilot, OpenCode:** các host này đọc thẳng `.claude/skills`, một gương thứ hai chỉ tạo bản trùng có thể lệch.

## Hệ quả và đường lùi

Dự án đích dùng Gemini nhận gương ở lần `install.py --harness gemini` kế. Đường lùi: bỏ `gemini` khỏi `MIRROR_HOSTS`; tệp đã sinh thành của dự án (như bỏ `codex` hiện nay: không xoá tệp, không cập nhật nữa).
