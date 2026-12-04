# Cấu hình GitHub của repo khung — giá trị cũ và đổi ngày 2026-12-04

> Quyền: chủ dự án cho phép tự đổi qua API với repo thuộc `www-donghanhcungban-org` (D-730). Mỗi hàng có giá trị cũ để
> khôi phục bằng một lệnh ngược. Nguồn: `gh api` GET ngày 2026-12-04, trước khi đổi. Căn cứ:
> [`research`](../../research/2026-12-04-auto-mode.md) và báo cáo kiểm cấu hình GitHub cùng ngày (docs.github.com đọc 2026-12-04).

| Cài đặt | Giá trị cũ | Giá trị mới | Lý do | Lệnh khôi phục |
|---|---|---|---|---|
| `allow_auto_merge` | `true` | `false` | ADR-0036: khung không dùng auto-merge của GitHub (không ghim head); runbook nói nên tắt, thực tế đang bật | `gh api -X PATCH repos/OWNER/REPO -F allow_auto_merge=true` |
| `has_wiki` | `true` | `false` | Không dùng; bề mặt thừa | `gh api -X PATCH repos/OWNER/REPO -F has_wiki=true` |
| `security_and_analysis.secret_scanning` | `disabled` | `enabled` | Miễn phí cho repo public; gitleaks chỉ quét sau push | `-f 'security_and_analysis[secret_scanning][status]=disabled'` |
| `security_and_analysis.secret_scanning_push_protection` | `disabled` | `enabled` | Chặn bí mật ngay lúc đẩy | `-f 'security_and_analysis[secret_scanning_push_protection][status]=disabled'` |
| `security_and_analysis.dependabot_security_updates` | `disabled` | `enabled` | Có `dependabot.yml` version updates nhưng không có PR bảo mật | `-f 'security_and_analysis[dependabot_security_updates][status]=disabled'` |
| Dependabot alerts (`vulnerability-alerts`) | tắt (404) | bật | Điều kiện của security updates | `gh api -X DELETE repos/OWNER/REPO/vulnerability-alerts` |
| `actions/permissions/workflow` `can_approve_pull_request_reviews` | `true` | `false` | Workflow không được tự duyệt PR; không workflow nào dùng | `gh api -X PUT repos/OWNER/REPO/actions/permissions/workflow -F can_approve_pull_request_reviews=true -f default_workflow_permissions=read` |
| `actions/permissions` `sha_pinning_required` | `false` | `true` | Mọi `uses:` đã ghim SHA (kiểm bằng grep và `ci-check`) | `gh api -X PUT repos/OWNER/REPO/actions/permissions -F enabled=true -f allowed_actions=all -F sha_pinning_required=false` |

**Đã áp dụng** ngày 2026-12-04 (cả tám hàng, chủ dự án duyệt lại từng bước), kiểm lại bằng `gh api` GET: `allow_auto_merge`
`false`, `has_wiki` `false`, `secret_scanning` và `secret_scanning_push_protection` `enabled`,
`dependabot_security_updates` `enabled`, `vulnerability-alerts` 204, `can_approve_pull_request_reviews` `false`,
`sha_pinning_required` `true`. Theo dõi: nếu một PR dùng action chưa ghim SHA thì CI đỏ — ghim SHA hoặc dùng lệnh khôi phục.

Giữ nguyên: squash-only, xoá nhánh sau merge, `default_workflow_permissions: read`, ruleset `main`
(`strict_required_status_checks_policy: true`, 5 check), hai ruleset tag.

## Dự án đích cùng tài khoản (registry, D-730)

Áp cùng tám cài đặt cho sáu repo của `docs/ops/registry.json`, đều thuộc `www-donghanhcungban-org`, có quyền admin,
không có `uses:` chưa ghim SHA. Đã kiểm lại bằng GET: cả sáu `allow_auto_merge` `false`, `has_wiki` `false`,
`secret_scanning`/`push_protection`/`dependabot_security_updates` `enabled`, alerts 204, `can_approve` `false`,
`sha_pinning_required` `true`. Khôi phục: cùng lệnh ở bảng trên, thay `OWNER/REPO`.

| Repo | auto-merge | wiki | secret scanning | push protection | Dependabot sec. updates | alerts | can_approve | sha pinning |
|---|---|---|---|---|---|---|---|---|
| hotel-manager | true | true | disabled | disabled | disabled | tắt | true | false |
| X-Company | true | true | disabled | disabled | disabled | tắt | true | false |
| xboss | true | true | disabled | disabled | disabled | bật | false | false |
| dhcb | true | true | disabled | disabled | disabled | tắt | false | false |
| x-shop | true | true | disabled | disabled | disabled | tắt | true | false |
| X-Scanner | false | true | disabled | disabled | disabled | bật | false | false |

(Giá trị cũ, cột "alerts" = `vulnerability-alerts` trước khi đổi.)

Việc cần người, chưa làm: chuyển repo sang tổ chức để dùng merge queue của GitHub (đổi URL, secret, environment);
loại và hạn của `XT_STEWARD_TOKEN`; bypass App ở `tags-create.json` (file `[]`, live có App `5973824`).
