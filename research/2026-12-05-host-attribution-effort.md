# Ghi công AI và effort theo host agent — đọc ngày 2026-12-05

> Phục vụ ADR-0133 (tắt ghi công) và ADR-0132/0134 (reviewer, bậc theo nhà cung cấp). Dữ kiện do agent tra cứu nguồn sống ngày
> 2026-12-05; phiên chỉ vào được `github.com`, `raw.githubusercontent.com` và npm, nên tài liệu chính thức của nhiều host
> **không đọc được**. Mục chưa xác minh ghi rõ; không đưa vào cấu hình của khung.

## Ghi công (commit/PR)

| Host | Mặc định | Khoá tắt | Cấp dự án commit được? | Trạng thái trong khung |
|---|---|---|---|---|
| Claude Code | `Co-Authored-By` + "Generated with" + URL phiên cloud | `attribution` `{commit, pr, sessionUrl}` | Có (`.claude/settings.json`) | **Đã cấu hình** (ADR-0133) |
| Copilot CLI (`@github/copilot` 1.0.121) | Có: trailer co-author từ 0.0.410; PR chưa thấy | `includeCoAuthoredBy: false` (từ 1.0.10; có hiệu lực ở ACP từ 1.0.107, `-p` từ 1.0.110 khi repo tin cậy) | Có ("repository settings"); **đường dẫn tệp chưa xác minh** | Chưa cấu hình (thiếu đường dẫn) |
| Codex CLI (0.174.0) | Có, bằng lời dặn cho model: trailer `Co-authored-by: Codex` và dòng PR | Mâu thuẫn: tài liệu (thứ cấp) nêu `commit_attribution = ""`, nhưng schema ở HEAD không có khoá đó và cờ nằm ở cài đặt tài khoản phía server | **Chưa kết luận**; khoá phía server không commit vào repo | Chưa cấu hình; dựa vào guard |
| Cursor CLI | Có (chỉ nguồn diễn đàn): `Made-with: Cursor`, `Co-authored-by: Cursor` | `attribution.attributeCommitsToAgent`/`attributePRsToAgent: false` ở `~/.cursor/cli-config.json` (diễn đàn; nhiều báo cáo khoá bị bỏ qua) | Chỉ thấy cấp người dùng | Chưa cấu hình |
| Gemini CLI (0.72.0) | Không thấy trong system prompt/tài liệu cấu hình; chưa quét toàn mã | — | — | Không cần |
| Grok CLI (`xai-org/grok-build`) | Không thấy trong prompt; chưa quét toàn mã | — | — | Không cần |
| OpenCode (1.19.6) | Không thấy ở HEAD (PR cũ từng có) | — | — | Không cần |
| Antigravity CLI (thay Gemini CLI) | Chưa xác minh | Chưa xác minh | Chưa xác minh | Chưa cấu hình |

Hệ quả cho khung: chỉ Claude Code có khoá đã xác minh và đặt được ở cấp dự án (đã cấu hình). Copilot cần đường dẫn tệp
settings của repo trước khi thêm. Với mọi host, guard `ai_attribution: forbid` (`LOOP-HARNESS-027`) vẫn là lớp chặn cuối vì cấu hình
host không đảm bảo (Codex phía server, Cursor khoá bị bỏ qua ở vài chế độ).

## Effort

| Host | Các mức | Cách đặt (tên khoá/cờ) | Vai/subagent riêng |
|---|---|---|---|
| Codex | `low, medium, high, xhigh` và với model lớn thêm `max`, `ultra` (`gpt-6-luna` dừng ở `max`) | `model_reasoning_effort`; subagent `agents.default_subagent_reasoning_effort` | `agents.<tên>.config_file` (chưa xác minh có nhận effort) |
| Copilot CLI | `none`, tới `xhigh`; `max` chỉ với model Anthropic | `--reasoning-effort`/`--effort`, `effortLevel`; agent: trường `reasoning-effort` (1.0.66) | Có, trong định nghĩa agent |
| Grok CLI | `none, minimal, low, medium, high, xhigh, max` tuỳ model | `models.default_reasoning_effort`, `--effort`; chỉ ở `~/.grok/config.toml` | Không thấy khoá effort riêng cho subagent |
| Gemini CLI | Không có thang tên; `thinkingBudget` (số) hoặc `thinkingLevel` | `modelConfigs…thinkingConfig` | `agents.overrides` (dạng chưa xác minh) |
| OpenCode | Theo catalog model | `model: provider/id#variant`, `variants[].settings.reasoningEffort` | Frontmatter agent có `model#variant` |

Hệ quả: trần `xhigh` của reviewer (ADR-0132) là chính sách của khung, đọc từ lời khai `--reviewer-effort`; không phải mọi host có
thang `low…xhigh` giống Claude/Codex, và vài host cho mức trên `xhigh` (`max`, `ultra`) mà khung từ chối cho reviewer.

## Model Google và xAI (không đưa vào bảng bậc)

`ai.google.dev` và `docs.x.ai` không truy cập được nên không có nguồn đọc trực tiếp; số liệu chỉ là tóm tắt tìm kiếm, tự mâu thuẫn
(vd Gemini 4 Argon vừa mới nhất vừa nằm mục "Legacy"). Theo ADR-0114/0134 các nhà cung cấp này **không có bậc** trong
`model-tiers.json` cho tới khi đọc được trang model chính thức và ghi ngày. Cần cho phép hai host trên trong mạng của phiên để tra lại.

## Chưa xác minh

Khoá `commit_attribution` của Codex ở bản phát hành; đường dẫn tệp settings repo và mặc định của `includeCoAuthoredBy` ở Copilot;
toàn bộ Cursor (nguồn diễn đàn) và Antigravity; quét toàn mã Gemini/Grok/OpenCode tìm ghi công; mọi giá, ID và trạng thái ổn định
của model Google/xAI.
