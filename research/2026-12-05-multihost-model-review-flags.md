# Cờ rà-bằng-model của Codex, Gemini CLI và Copilot CLI so với `LOOP-STOP-028` (T-5271)

> Ngày: 2026-12-05 · Trạng thái: đối chiếu và đề xuất; **không đổi guard, settings hay `LOOP-STOP-028`** (T-5271) ·
> Căn cứ: tài liệu chính thức đọc 2026-12-05 qua WebFetch (bản tóm tắt của model nhỏ, có thể lệch chữ) · Liên quan: [PLAN-approach](../docs/autopilot/PLAN-approach-2026-11-28.md)

## Câu hỏi
`LOOP-STOP-028` chặn agent mở CLI agent khác với cờ "tự duyệt mọi công cụ" và liệt kê cả `--approve-for-me` của Codex.
Mỗi host có cờ nào thực chất là **rà bằng model** (không phải duyệt hết) không?

## Bảng dữ kiện (đọc 2026-12-05)
| Host | Cờ / khoá (đúng chữ trên trang) | Hành vi theo tài liệu | Duyệt hết? |
|---|---|---|---|
| Codex | `--approve-for-me, --not-so-yolo` | "Use automatic approval review with `on-request` approvals and the `workspace-write` sandbox"; xung đột `--sandbox` và `--yolo` | **Không** — reviewer subagent có thể từ chối |
| Codex | `approvals_reviewer = user \| auto_review` | `auto_review` đẩy prompt đủ điều kiện (dưới `on-request`/granular) sang reviewer; mặc định `user` | Không |
| Codex | `--yolo` / `--dangerously-bypass-approvals-and-sandbox` | "Run every command without approvals or sandboxing" | **Có** |
| Codex | `-a never`, `approval_policy=never`, `sandbox_mode=danger-full-access` | không hỏi / không sandbox | Có |
| Gemini CLI | `--approval-mode` = `default`, `auto_edit`, `yolo`, `plan` | `yolo` = "all tools are auto-approved"; `--yolo` đã deprecated | `yolo`: Có; còn lại: Không |
| Gemini CLI | `security.enableConseca` (mặc định `false`) | checker dùng LLM (mô tả ngắn; đoạn về hành vi chỉ thấy qua kết quả tìm kiếm — thứ cấp) | Không |
| Copilot CLI | `--allow-all-tools` | "blanket tool permissions without a model safety review or individual approval prompts" | **Có** |
| Copilot CLI | `--allow-all` = `--yolo` | `--allow-all-tools --allow-all-paths --allow-all-urls` | Có |
| Copilot CLI | `--assisted-approval` / `COPILOT_ASSISTED_APPROVAL=true` / `/permissions assisted` | model rà yêu cầu quyền (mặc định GPT Luna), việc không chắc thì hỏi người; chỉ cho chạy không tương tác; "takes precedence over `--allow-all-tools`" | **Không** |
| Copilot CLI | `--autopilot` | chỉ tiếp diễn lượt; không ngầm cấp quyền | Không |

Nguồn: Codex — learn.chatgpt.com/docs/developer-commands (từ developers.openai.com/codex/cli/reference), …/config-file/config-reference, …/sandboxing/auto-review.
Gemini — geminicli.com/docs/cli/cli-reference/, …/reference/configuration/, …/reference/policy-engine/.
Copilot — docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference, …/concepts/customizations/allowing-safe-commands, …/concepts/agents/copilot-cli/autopilot.

Cả ba nhà nói lớp rà bằng model **không thay sandbox**; Codex: "not a deterministic security guarantee".

## Kết luận
1. `--approve-for-me` của Codex **không phải** "tự duyệt mọi công cụ". Nó là chế độ rà bằng model trong sandbox `workspace-write`; chế độ duyệt hết là `--yolo`. `LOOP-STOP-028` đang xếp nó cùng nhóm `--yolo` — chặt hơn cần thiết.
2. Chặt hơn cần thiết vẫn là phía an toàn: agent lồng không chạy hook của khung, nên lớp rà của host là lớp duy nhất và có đường fail-open (Copilot: không bật được assisted ở chế độ tự động thì chỉ cảnh báo stderr). Giữ chặn là lựa chọn đúng cho tới khi có số đo.
3. Cờ Copilot `--assisted-approval` và khoá Codex `approvals_reviewer=auto_review` chưa nằm trong danh sách của `LOOP-STOP-028`; đúng, vì chúng không duyệt hết.

## Đề xuất (cần ADR riêng, không làm trong task này)
- ADR mới sửa `LOOP-STOP-028`: tách "rà bằng model" khỏi "duyệt hết" và quyết định giữ chặn hay cho `--approve-for-me`/`--assisted-approval` kèm điều kiện (sandbox bật, deny rule giữ, không `--yolo`). Khuyến nghị: **giữ chặn** đến khi chạy thật được payload hook của từng host (còn mở ở PLAN-approach), vì phiên lồng không có hook của khung.
- Khi sửa, đồng bộ `guard.py` và test (`tests/`) theo mẫu cờ ở bảng trên.

## Chưa xác minh
- Mặc định `approval_policy`/`sandbox_mode` của Codex; `--full-auto` còn tồn tại không; model reviewer của Codex và nơi nó chạy; phần trang sau 100 000 ký tự của Codex/Gemini/Copilot.
- Dòng bảng nguyên văn của `--assisted-approval` (chỉ thấy câu precedence và biến môi trường); mặc định chế độ quyền của Copilot khi không cấu hình ("manual or assisted").
- Hành vi Conseca của Gemini (thứ cấp: kết quả tìm kiếm và issue bên thứ ba #25829); thứ tự ưu tiên tầng policy (trang tự mâu thuẫn); quan hệ Gemini CLI với Antigravity CLI.
- Trạng thái repo, giấy phép SPDX, commit SHA của ba CLI (lệnh tải bị guard chặn — không đi đường khác).
- Đối chiếu nguyên văn ba cờ quyết định trước khi chép vào ADR.
