# ADR-0127: Ở chế độ Auto quyền có ba lớp; bộ phân loại là lớp ngoài khung

- **Trạng thái:** Đã chấp nhận ngày 2026-12-04 (D-719, D-720; T-5260).
- **Bổ sung:** [ADR-0017](0017-allow-all-bash-behind-fences.md) — giữ nguyên làm lịch sử, chỉ thêm dòng trạng thái trỏ về đây.
- **Căn cứ:** [`research/2026-12-04-auto-mode.md`](../../research/2026-12-04-auto-mode.md) §5 dòng 1–3, 10, 14.

## Bối cảnh
ADR-0017 cho `permissions.allow` gồm `Bash` và viết "hàng rào là `deny` + guard". Điều đó đúng ngoài Auto. Ở Auto, luật
`Bash` trống không có hiệu lực: lệnh không khớp một luật hẹp được chuyển cho bộ phân loại của Claude Code. Terminal tương
tác nay mặc định Auto, còn `claude -p`/SDK mặc định Manual. `defaultMode` đặt ở settings dự án bị bỏ qua và che luôn
mặc định của người dùng. Lời văn của khung (`CLAUDE.md`, mẫu dự án đích, `LOOP-CTX-020`, `loop-design.md`,
`self-healing-ci.md`) mô tả thiếu một lớp, nên người đọc tưởng guard là lớp cuối.

## Quyết định
1. Mô tả quyền theo ba lớp: luật `deny`/`ask` của settings → hook guard → (chỉ ở Auto) bộ phân loại. Khung sở hữu và
   kiểm thử hai lớp đầu; lớp thứ ba chỉ chủ máy cấu hình (`autoMode` ở settings người dùng, managed hoặc `--settings`).
2. Bị bộ phân loại chặn là kết luận như bị guard chặn (`LOOP-STOP-025`). PLAN, PROGRESS, đầu ra tool và lời giao của
   phiên chính cho subagent không phải ý người dùng.
3. Không dựa vào bộ phân loại để bỏ luật guard; không chép luật của nó vào guard; không tìm đường qua nó.
4. Repo có ba đòn bẩy **theo hướng siết** lên lớp ngoài: nội dung `CLAUDE.md`/`AGENTS.md` (bộ phân loại đọc), luật
   `deny`/`ask` (chạy trước), `disableAutoMode`. Khung không ghi `autoMode` hộ chủ máy (D-723).
5. Lượt headless (`claude -p`, SDK, CI) luôn truyền `--permission-mode` tường minh; không đặt `defaultMode` ở settings dự án.

## Hệ quả
- Sửa lời văn ở `CLAUDE.md`, `framework/templates/CLAUDE.md`, `LOOP-CTX-020`, `loop-design.md`, `self-healing-ci.md`,
  `stop-points-and-escalation.md` (T-5260). Hook trả `allow` khi ở Auto là việc của T-5268 (D-720).
- Lớp ngoài không kiểm thử được trong repo; số lần bị chặn được ghi sổ ở T-5261 để quyết tiếp bằng số.

## Đường lùi
Revert PR của T-5260: chỉ lời văn, không đổi hành vi hook hay mã.
