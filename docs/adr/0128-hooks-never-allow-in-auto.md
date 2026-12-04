# ADR-0128: Ở chế độ Auto hook của khung không trả `allow`

- **Trạng thái:** Đã chấp nhận ngày 2026-12-04 (D-720; T-5268).
- **Bổ sung:** [ADR-0013](0013-machine-decides-when-to-merge.md), [ADR-0014](0014-pr-per-slice-and-machine-merge.md) — giữ nguyên làm lịch sử; ngoài Auto hai ADR đó vẫn áp dụng.
- **Nối tiếp:** [ADR-0127](0127-auto-mode-three-layers.md) (ba lớp quyền ở Auto).
- **Trạng thái triển khai:** Đã triển khai — `.claude/hooks/guard.py` `main` (điều kiện `permission_mode` ngay sau
  `apply_policy`, áp cho mọi chế độ hook kể cả `XT_GUARD_POLICY=strict`); test
  `tests/test_hooks.py::TypedDecisionTest::test_auto_mode_never_allows`,
  `MergeGuardPinnedMergeTest::test_auto_mode_pinned_merge_hook_silent`.

## Bối cảnh
ADR-0013/0014 cho guard trả `allow` khi lệnh merge đã qua `xt.py merge-check` và ghim head, ở ba hook:
`pre-bash-guard.sh`, `pre-mcp-guard.sh`, `permission-request.sh`. Ở Auto, hook trả `allow` có thể thay việc rà của bộ
phân loại, và `PermissionRequest` là nơi duyệt duy nhất khi Auto rơi về hỏi hoặc khi bật `denyInsteadOfPrompting`
(`research/2026-12-04-auto-mode.md` §5 dòng 6). Auto mặc định chặn merge PR chưa có người duyệt; hook của repo không được
là bên duyệt điều lớp ngoài đang xét.

## Quyết định
1. Khi payload hook có `permission_mode` = `auto`, guard chỉ trả `deny` hoặc im lặng: quyết định `allow` (sau chính
   sách) thành im lặng (`decision` rỗng, mã `NONE`). Áp cho `PreToolUse` (Bash, MCP, Edit) và `PermissionRequest`.
2. `deny` giữ nguyên ở mọi chế độ. Ngoài Auto (thiếu khoá, `default`, `acceptEdits`, `dontAsk`, `bypassPermissions`,
   `plan`) giữ hành vi ADR-0013/0014.
3. Đầu ra `core` (adapter host khác, ADR-0064) không đổi: ở đó `allow` nghĩa là "không chặn", không phải lời duyệt của
   Claude Code.

## Hệ quả
- Ở Auto, lệnh merge đủ điều kiện đi tiếp tới luật settings và bộ phân loại; bị chặn là kết luận (`LOOP-STOP-025`).
  Ai merge khi phiên ở Auto do `merge_actor` quyết (T-5265, D-722).
- Thêm một điều kiện theo `permission_mode`, test bằng payload giả; không gỡ luật chặn nào.

## Đường lùi
Bỏ hai dòng điều kiện `permission_mode` trong `main` (revert PR của T-5268); ADR-0013/0014 còn nguyên.
