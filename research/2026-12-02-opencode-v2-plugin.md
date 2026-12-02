---
title: OpenCode 2.x — API plugin, đường nạp, cách chặn tool (đầu vào T-5119)
kind: research
updated: 2026-12-02
---

# OpenCode 2.x — API plugin cho adapter guard (T-5119)

> Ngày đọc: 2026-12-02. Hai lớp nguồn, mức bằng chứng khác nhau:
> - **Lớp A — tóm tắt thứ cấp:** trang tài liệu và trang phát hành đọc qua WebFetch; công cụ trả bản tóm tắt do mô hình nhỏ
>   viết, có trích dẫn, **không phải bản gốc từng byte**. Chưa kiểm npm registry, SHA gói hay license qua registry.
> - **Lớp B — mã nguồn gốc:** tệp đọc nguyên văn qua `gh api repos/anomalyco/opencode/contents/<đường>?ref=<ref>` ở tag
>   `v2.4.3` (commit `4e517ca4987fd57daffef1b47dd16c31c165b114`) và nhánh `dev` (commit
>   `d94fbc493576dcf840aba2ba18180305710c0ec7`, 2026-12-02T13:24:54Z). Dòng nào ghi "tag = dev" thì đã so hai bản.
>
> Chưa chạy OpenCode 2.x thật; mọi kết luận về hành vi lúc chạy là suy từ mã, không phải payload thật (ADR-0064/0068).

## 1. Lớp A — dữ kiện từ tài liệu (tóm tắt thứ cấp)

| Mục | Dữ kiện | URL |
|---|---|---|
| Repo | `anomalyco/opencode`, nhánh `dev` (không thấy nói về `sst/opencode` hay chuyển hướng) | <https://github.com/anomalyco/opencode/releases> |
| "Latest" | v1.19.6, 17 Nov 2026; ghi chú: OpenCode 1 "now offers an upgrade to OpenCode 2.0", "Plugins made for OpenCode 1 need an update." | cùng trang |
| Dòng 2.x | Đã phát hành: v2.3.0 (13 Nov) … v2.4.3 (29 Nov); không gắn "Latest" | cùng trang |
| Gói plugin V2 | `@opencode/plugin` (không còn `@opencode-ai/plugin`); khuyên `effect` peer `^4.0.0` | <https://github.com/anomalyco/opencode/tree/dev/packages/plugin> |
| Thư mục plugin V2 | dự án `.opencode/plugins/` (nạp tự động); toàn cục `~/.config/opencode/plugins/`; V2 vẫn quét cả `.opencode/plugin/` | <https://opencode.ai/docs/plugins/> · <https://opencode.ai/docs/build/plugins/migrate-v1> |
| Cấu hình V2 | khoá `plugins` (số nhiều) trong `opencode.json(c)`; V1 là `plugin`; đường dẫn cục bộ trong config phải trỏ tới THƯ MỤC | <https://opencode.ai/docs/build/plugins#load> |
| Tên tệp trong thư mục plugin | có `package.json` name+exports: nạp theo exports; không có: `server` (hoặc `index`), `tui`, `rpc` đuôi .ts/.tsx/.js | cùng trang |
| Dạng export V2 | `export default Plugin.define({ id: "…", async setup(ctx) { … } })`; `id` ổn định bắt buộc; hàm trả về từ setup = dọn dẹp | <https://opencode.ai/docs/build/plugins/server> |
| Hook tool V2 | `ctx.tool.hook("execute.before", (event) => …)` / `"execute.after"`; event có `event.tool`, `event.input`; doc: "Inspect or replace tool input before execution" | server · migrate-v1 |
| Cách chặn trong tài liệu | Trang Server không ghi giá trị trả về/ném lỗi chặn cho `execute.before`. Cách được ghi: `ctx.permission.hook("evaluate", (event) => …)` đặt `effect` = "allow" \| "ask" \| "deny" kèm `message`; từ chối → `Tool.Error` mang lý do | server · <https://opencode.ai/docs/policies> |
| SessionStart | Không có hook tương đương được ghi; gần nhất `session.hook("fork")`, `ctx.event.subscribe(…)` | server |
| Breaking 1.x→2.x | "V1 plugin implementations do not run in V2."; `plugin`→`plugins`; object→`Plugin.define`; `@opencode-ai/plugin`→`@opencode/plugin`; `permission.ask`→`permission.hook("evaluate")`; có thể xuất cả V1 (`server()`) và V2 (`setup()`) từ một default export; V1 cần ≥ 1.18.29 | migrate-v1 |
| AGENTS.md | đọc AGENTS.md từ workspace đi lên; thư mục không có AGENTS.md thì đọc CLAUDE.md; AGENTS.md thắng CLAUDE.md | <https://opencode.ai/docs/rules/> |
| Skill | dự án: `.opencode/skills`, tương thích `.claude/skills`, `.agents/skills`; toàn cục `~/.config/opencode/skills`, `~/.claude/skills`, `~/.agents/skills` | <https://opencode.ai/docs/skills/> |

## 2. Lớp B — đọc nguyên văn mã nguồn

| Câu hỏi (SPEC §8.2.1) | Dữ kiện | Tệp (tag `v2.4.3`) |
|---|---|---|
| Gói, phiên bản, license | `@opencode/plugin` `2.4.3`, `MIT`; export `.` → `src/promise/index.ts` (API Promise), `./effect` → API Effect | `packages/plugin/package.json` (đọc ở `dev`) |
| Chữ ký plugin | `interface Plugin { id: string; setup: (context: Context) => Promise<Cleanup \| void> \| Cleanup \| void }`; `define(plugin) { return plugin }` | `packages/plugin/src/promise/plugin.ts` |
| Thư mục cấp dự án | `ctx.location.directory`, `ctx.location.project.directory` (đường tuyệt đối). `ctx` **không** có `$` shell như V1 | `promise/plugin.ts`, `packages/schema/src/location.ts` |
| Đường nạp | quét `<thư mục>/plugin` và `<thư mục>/plugins`; nhận tệp `.ts`/`.js` đứng riêng và thư mục con (tag = dev). Tài liệu dòng 1.x (cùng tag) ghi thư mục dự án `.opencode/plugins/`, khoá cấu hình `plugin` | `packages/core/src/plugin/source-directory.ts`, `services/site/src/docs/v1/content/plugins.mdx` |
| Hook `execute.before` | event `{ tool: string, info?, codemode, sessionID, agent, messageID, id, input: unknown }`; `tool`, `input` sửa được | `promise/tool.ts` |
| Cách chặn ở `execute.before` | chú thích "Only execute.before may reject a call; a rejection fails that call alone, like an Effect hook."; callback bọc `Effect.tryPromise({ …, catch: toolError })`, `toolError` đổi lỗi thường thành `Tool.Error({ message })` — **ném lỗi trong callback chặn đúng lời gọi đó** (tag = dev) | `promise/adapter.ts` (dòng 265–284), `packages/core/src/plugin/hooks.ts` ("Only tool execute.before may fail: a Tool.Error rejects the call before it runs.") |
| Hook `permission.evaluate` | event `{ sessionID, agent?, action: string, resources: string[], metadata?, source?, effect, message? }` — **không có tên tool hay đối số**. Chỉ chạy khi tool gọi `permission.assert`, và không chạy nếu luật cấu hình đã `deny` | `promise/permission.ts`, `packages/core/src/permission.ts` (`evaluateInput`) |
| `resources` của shell | lệnh được tách bởi bộ quét: `resources` = `resource` của từng lệnh con; chỉ khi quét lỗi mới là nguyên chuỗi lệnh | `packages/core/src/shell/permissions.ts` |
| Tên tool dựng sẵn | `shell` (`command`, `workdir?`), `write` (`path`, `content`), `edit` (`path`, `oldString`, `newString`), `patch` (`patchText`, ngữ pháp `*** Add File:` / `Update File:` / `Delete File:` / `Move to:`) | `packages/core/src/tool/plugin/{shell,write,edit,patch}.ts`, `tool/patch-grammar.txt` |

## 3. Hệ quả cho adapter
- Guard của khung xét **nguyên lệnh** và đối số tool. Hook `execute.before` có đủ; `permission.evaluate` chỉ có lệnh con đã tách
  và không có tên tool, nên không giữ được hợp đồng của mẫu 1.x (SPEC §8.2.2) nếu chỉ dùng hook này.
- Tên tool `patch` của 2.x khác `apply_patch` mà adapter 1.x nhận; khoá `patchText` giống.
- Quyết định D-704 (2026-12-02): mẫu `opencode-v2-xt.ts` chặn bằng ném lỗi trong `execute.before`. Cơ chế này dựa trên mã
  nguồn tag v2.4.3 (commit `4e517ca4`), **không có trong tài liệu**; chưa chạy thật trên OpenCode 2.x.
- Mẫu V2 đặt ở `.opencode/plugins/xt.ts` được nạp (tệp `.ts` đứng riêng); đây cũng là đích của mẫu 1.x.

## 4. Chưa xác minh
- Hành vi lúc chạy thật trên OpenCode 2.x (chưa có payload thật); hook có chạy ở `opencode run` không.
- Tên sự kiện kiểu `session.created` ở V2; chưa có hợp đồng tương đương SessionStart.
- Số phiên bản npm của `opencode-ai` dòng 2.x; trạng thái đổi tên repo.
- Plugin V2 gọi tiến trình con (`node:child_process`) được không — `ctx` không có `$` như V1; chưa đọc runtime, chưa chạy.
- Đặt tên MCP ở V2 (`<server>_<tool>` như V1 hay khác).
