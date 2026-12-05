# ADR-0133: Harness tắt ghi công AI ở cấp settings (`attribution`) để khớp `ai_attribution`

- **Trạng thái:** Đã chấp nhận ngày 2026-12-05 (D-734).
- **Nghiên cứu:** [ghi công và effort theo host](../../research/2026-12-05-host-attribution-effort.md) — chỉ Claude Code có
  khoá đã xác minh ở cấp dự án; host khác (Copilot, Codex, Cursor) chưa đủ dữ kiện nên dựa vào guard.
- **Liên quan:** `LOOP-HARNESS-027` (`ai_attribution: forbid`), [ADR-0018](0018-deny-dangerous-allow-rest.md).
- **Trạng thái triển khai:** Đã triển khai — `.claude/settings.json` (khoá `attribution`); `scripts/install.py`
  (`_merge_attribution` trong `settings_changes`); test `tests/test_install.py`.

## Bối cảnh

Claude Code tự thêm `Co-Authored-By` và dòng "Generated with Claude Code" vào commit/PR, và phiên cloud thêm URL phiên.
Repo khung cấm ghi tên model hay URL phiên trong artefact (`ai_attribution: forbid`, `LOOP-HARNESS-027`), nên guard chặn
mỗi commit đầu tiên của phiên rồi agent phải sửa lại. Chủ dự án yêu cầu (2026-12-05): đưa luật vào settings của repo và áp
cho cả dự án đích để khỏi sửa lại.

## Quyết định

1. `.claude/settings.json` của khung khai `"attribution": {"commit": "", "pr": "", "sessionUrl": false}`. Dạng object chạy
   trên cả bản Claude Code cũ; dạng `"attribution": false` (cần bản mới) bị bản cũ từ chối kèm bỏ qua cả file settings,
   nên không dùng.
2. Dự án đích: bản cài mới nhận khoá cùng file; `install.py` với `settings.json` đã có chỉ thêm `attribution` khi dự án
   **chưa** đặt `attribution` hay khoá cũ `includeCoAuthoredBy`; khoá của dự án giữ nguyên (báo cáo `attribution_added`).
3. Guard và `ai_attribution` không đổi: settings chỉ ngăn Claude Code sinh dòng ghi công; guard vẫn chặn khi có.

## Phương án đã xét

- **Khoá trong settings dự án + gộp có điều kiện (chọn).** Mọi phiên dùng settings dự án đều không sinh dòng ghi công.
- **Chỉ nhắc agent trong `AGENTS.md`.** Đã có nhưng bị dòng ghi công mặc định của host đè, nên vẫn phải sửa.
- **`"attribution": false`.** Bản Claude Code cũ bỏ qua cả file settings (mất hook, guard): loại.

## Hệ quả

- Dự án đích muốn giữ ghi công đặt `attribution` của mình trước khi cài; đã có thì không bị đè.
- Phiên nhiều repo trên hạ tầng Anthropic và thread trong project không đọc `attribution` từ settings repo (theo tài
  liệu Claude Code, đọc 2026-12-05, chưa xác minh bằng chạy thật): guard vẫn là lớp chặn cuối.

## Đường lùi

Gỡ khoá `attribution` khỏi `.claude/settings.json` và `_merge_attribution` khỏi `install.py`; dự án đích đã nhận khoá tự
xoá hoặc sửa trong settings của mình.
