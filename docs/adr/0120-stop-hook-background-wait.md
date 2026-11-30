# ADR-0120: `loop wait` — Stop hook cho dừng khi chờ việc nền, không tính vòng

- **Trạng thái:** Đã chấp nhận ngày 2026-11-30 (D-671, D-677).
- **Quyết định nguồn** (sổ `docs/autopilot/DECISIONS.md`):
  - D-671: chọn khai báo chờ có bằng chứng (`loop wait` ghi hạn chờ; Stop hook cho dừng không tính vòng khi hạn còn hiệu lực, có trần), thay cho "không đếm vòng khi idle" và "nâng `max_iterations`".
  - D-677: Stop hook tôn trọng khoá chờ cả khi `stop_hook_active` là `true`; chỉ xét hạn, pid sống và `max_waits`.
- **Liên quan:** [ADR-0009](0009-single-session-autopilot.md), [ADR-0052](0052-loop-state-rev-progress-perf-v2-next-step.md), [ADR-0106](0106-client-design-approval-gate.md); `LOOP-DESIGN-008`, `LOOP-DESIGN-029`.

## Bối cảnh

Stop hook (`xt.py loop hook-stop`, qua `.claude/hooks/stop-guard.sh`) chặn mọi lượt dừng khi verdict còn `continue`/`verify` và tăng `iterations` mỗi lần chặn. Vòng một phiên thường dừng để **chờ** việc nền: CI của PR, subagent, `merge-watch` (`LOOP-DESIGN-029`). Mỗi lần như thế tốn một vòng của trần `max_iterations`, buộc model sinh một lượt rỗng, và lặp lại thì chạm trần 8 lần chặn liên tiếp không có tool call của Claude Code (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`, docs hooks-guide, xác minh 2026-10-13). Chủ dự án yêu cầu sửa cho cả khung và dự án đích.

## Yếu tố quyết định

- Không lượt model vô ích khi chỉ chờ; không cộng vòng.
- Vẫn theo bằng chứng (P1): cho dừng chỉ khi có khai báo chờ còn hiệu lực trên đĩa, không theo lời model.
- Có trần chống lách: hạn chờ, tiến trình phải sống, số lần cho dừng mỗi vòng.
- Fail-open như Stop hook (`LOOP-DESIGN-010`); `xt.py` giữ trần dòng (T-5016).

## Phương án đã xét (D-671)

1. **Khai báo chờ có bằng chứng** — `loop wait --reason … [--pid N] [--ttl S]` ghi hạn chờ vào state; Stop hook cho dừng không tăng vòng khi hạn còn hiệu lực, có trần. Chọn.
2. **Chỉ không đếm vòng khi trạng thái không đổi giữa hai lần dừng**, vẫn chặn dừng — loại: model vẫn phải sinh lượt rỗng, trần 8 lần chặn vẫn chạm.
3. **Giữ nguyên, nâng `max_iterations`** — loại: che lỗi, không sửa; vẫn tốn lượt.

## Quyết định

- Lệnh mới `xt.py loop wait --reason TEXT [--pid N] [--ttl SEC] [--clear]` ghi `wait = {reason, since, until, pid?}` vào `.autopilot/state.json` qua `update_state`. `--ttl` mặc định 900 giây; không `--pid` thì kẹp tối đa 900, có `--pid` thì trần cứng 3600. `--pid` phải là tiến trình đang sống lúc gọi (`os.kill(pid, 0)`; ngoài POSIX coi như không kiểm được → từ chối). Vòng không chạy, thiếu `--reason`, `--ttl ≤ 0`, hay đã dùng hết lượt chờ → exit 2. `--clear` xoá khoá.
- `hook_stop`: vòng đang chạy, verdict `continue`/`verify` và `wait` còn hiệu lực (`now < until`, pid nếu có còn sống, `waits_granted < max_waits`) → cho dừng (rỗng, exit 0), không tăng `iterations`, tăng `waits_granted`, ghi một dòng `hook-stop.log`. Khoá hết hạn, pid chết, hỏng hay **chạm trần `max_waits`** → xoá cả khoá, ghi log, chặn như cũ; khi đã hết lượt, `loop wait` mới trả exit 2. `max_waits` mặc định 60 mỗi vòng — **đề xuất, chưa đo**. Lượt của phiên khác và stdin hỏng đi đường `_stop_skip` như trước (không tiêu lượt chờ).
- `stop_hook_active` không được xét (D-677). Trong vòng một phiên, gần như mọi lượt Stop sau lần chặn đầu là lượt do chính Stop hook kích; loại lượt này thì câu nhắc "`loop wait` rồi dừng" không bao giờ có tác dụng. Cho dừng là hướng an toàn và không tạo vòng chặn vô hạn; hạn ttl, pid và `max_waits` đủ chặn lạm dụng. Ngữ nghĩa cờ (giữ `true` suốt chuỗi tiếp diễn, kể cả khi có tool call xen giữa) theo docs hooks, **chưa xác minh bằng phiên thật**.
- Lệnh tiến triển `loop record/decide/defer/block/resolve/unblock/stop` xoá `wait` trước khi chạy (xoá lỗi → cảnh báo, lệnh vẫn chạy).
- Lý do chặn dừng thêm một câu: chờ việc nền thì `loop wait --reason … [--pid …]` rồi dừng, không dừng trống. `loop status` in dòng chờ; `--json` có khoá `wait`.
- Logic ở module tuỳ chọn `scripts/xt_loop_wait.py`; `xt.py` nạp qua `addon()` (tổng quát hoá `design_module`, ADR-0106) và chỉ thêm dòng nối. Bản cài thiếu module: không có `loop wait`, Stop hook như cũ.

## Hệ quả

- Tốt: chờ CI/subagent/merge-watch không còn tốn vòng hay lượt model; vẫn có trần và dấu vết (`waits_granted`, `hook-stop.log`).
- Xấu: thêm một khoá state; pid có thể bị hệ điều hành tái dùng trong hạn ttl (trần 3600 giây giới hạn thiệt hại). Model khai `loop wait` rồi dừng liên tục được cho dừng tới `max_waits` lần mỗi vòng mà không tiến triển; một lần khai cho dừng nhiều lần trong hạn ttl (tới `max_waits`), lý do ghi trong state. **Rủi ro dừng hẳn:** khai `loop wait` khi không có việc nền nào sẽ báo về (không `--pid`, không `run_in_background`/subagent đang chạy) rồi dừng thì không sự kiện nào gọi lại model — autopilot đứng yên tới khi người gõ; trước ADR này hook ép làm tiếp. Vì vậy câu nhắc chỉ cho khai khi việc nền sẽ báo về, và nên kèm `--pid`. `max_waits` hiện là hằng số (không có cờ chỉnh) — chữ "mặc định 60" chỉ là giá trị đó.
- Khoá `wait` ghi và xoá ở gốc dự án (`CLAUDE_PROJECT_DIR`, như `hook-stop`), không theo worktree của cwd — làm lát kế ở worktree khi chờ CI (LOOP-DESIGN-029) vẫn khai được; lệnh tiến triển xoá khoá ở cùng gốc.
- Hạn chế đã biết: câu nhắc `loop wait` trong lý do chặn dừng là chữ cố định trong `xt.py`, nên bản cài thiếu `xt_loop_wait.py` vẫn thấy câu nhắc tới lệnh không có (gọi sẽ ra lỗi argparse). Hiện câu nhắc theo điều kiện tốn thêm dòng `xt.py`, vốn đang ở đúng trần.
- `xt.py` chạm đúng trần dòng (23 626/23 626): lần thêm kế phải tách logic trước.
- **Dự án đích** phải cài lại khung (`install.py`, hoặc artefact `xt_pack.py`) để có `xt_loop_wait.py` và lệnh `loop wait`; cần cắt bản để đích nhận.
- Đường lùi: xoá `xt_loop_wait.py` (hoặc bỏ nhánh `wait` trong `hook_stop` và `cmd_loop`) — hành vi về như cũ: chặn mọi lần dừng khi còn việc. Khoá `wait` còn sót trong state bị bỏ qua.

## Xác nhận

`tests/test_loop_wait.py`: cho dừng không tăng vòng; hết hạn, pid chết, khoá hỏng, chạm `max_waits` → chặn và xoá khoá; `stop_hook_active: true` với khoá hợp lệ được cho dừng, với khoá hết hạn vẫn chặn; phiên khác; stdin hỏng; kẹp `--ttl`; `--pid` chết bị từ chối; `--clear`; lệnh tiến triển xoá khoá; lỗi khoá fail-open; nhiều lượt Stop đồng thời không vượt trần; bản cài thiếu module; đường thật qua `stop-guard.sh`. Đồng hồ và pid giả, không sleep.

## Điều kiện đọc lại

- Số đo thật cho thấy `max_waits` 60 quá thấp/cao (đếm `waits_granted` lúc vòng kết thúc).
- Claude Code đổi ngữ nghĩa `stop_hook_active` hay trần chặn liên tiếp; hoặc phiên thật cho thấy model lạm dụng `loop wait` để dừng không tiến triển.
- Có công cụ không dùng Stop hook cần cùng cơ chế (vòng ngoài `loop run`).

## Implementation status

Đã làm ở nhánh `fix/stop-hook-wait-r` (PR #968).
