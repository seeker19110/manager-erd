# PLAN X-Templates 2026-12-03 — L4: phát hành canary trong hàng rào

> Duyệt: D-715 (phiên chính tự duyệt, ADR-0008; chủ dự án yêu cầu nâng L4 rồi chọn "theo đề xuất tốt nhất" 2026-12-03). Nền: D-714 (`merge_autonomy: L4`, #1030 — hiện L4 chạy y hệt L3, `merge-check` chỉ so `< 3`/`< 2`).

## Tóm tắt
- **L4 = L3 + phát hành canary tự động trong hàng rào** (bảng "Mức tự chủ L0–L4", `stop-points-and-escalation.md`): bậc canary trong `deploy`, cổng SLO đọc số đo thật rồi tự quay lui, kill switch. Không gỡ guard; tiền thật, dữ liệu người dùng thật, dịch vụ trả phí/khoá thật vẫn cần người.
- Ngoại lệ cứng giữ theo `merge_hard_exceptions` (repo này `auto`). Định nghĩa L4 trên giấy đòi "làn kiến trúc luôn có người": ADR của `T-5252` phải chốt rõ L4 độc lập với khoá này hay không, không để hai chỗ nói ngược nhau (rà #1030).
- Chưa có deploy production thật: thử bằng adapter giả trên repo khung (`T-5258`); điều kiện lên mức "hệ rủi ro thấp, có phê duyệt quản trị" do chủ dự án xác nhận khi có đích thật.
- Nền có sẵn: `xt_deploy.py` (`deploy run|rollback`, smoke, digest, `grant-check`, sổ triển khai — SPEC-factory-deploy), `perf`/`FIELD-<ngày>.json`, `xt_flow.py` khối `autonomy` (chỉ tư vấn).

## Ngân sách
- Số vòng: `--single-session` · Chi phí dịch vụ ngoài: 0 · Timeout Gate: 1200 giây · Hạn xét lại: 2027-01-21.
- Ước lượng (`LOOP-CTX-019`, đã nhân 1,5): ADR + SPEC khoảng 0,4 triệu token; mã và test bốn task khoảng 2,5 triệu. Số thật ghi vào sổ lát.

## Task

### Đợt 0 — hợp đồng (chỉ tài liệu)
- [ ] `T-5252` ADR-0126: định nghĩa L4 có hành vi (canary + cổng SLO + kill switch), quan hệ với `merge_hard_exceptions`, điều kiện lên mức và hạ mức tự động (2 tuần lỗi lọt xấu hơn baseline, hoặc 1 vi phạm phân tách đặc quyền); không sửa ADR cũ, ghi dòng trạng thái ở ADR-0015/0020 nếu bị thay một phần (files: docs/adr/, docs/autopilot/DECISIONS.md, CHANGELOG.md; topo: review) — Gate: `python3 scripts/xt.py validate && python3 scripts/check-links.py`
- [ ] `T-5253` SPEC-l4-canary: schema bậc canary trong sổ triển khai (tỉ lệ, cửa sổ quan sát, trạng thái `canary|promoted|rolled_back|halted`), khoá `xt.yaml` (`canary_percent`, `canary_window_minutes`, `canary_slo_*`; thuộc `HARD_GATED_KEYS`), cổng SLO đọc số nào và `unknown` thì xử ra sao (không đọc được số = không thăng cấp), kill switch, ca S-NNN và ca biên (sau: T-5252; files: docs/specs/SPEC-l4-canary.md, framework/11-autonomous-loop/stop-points-and-escalation.md, CHANGELOG.md; topo: review) — Gate: `python3 scripts/xt.py validate && python3 scripts/check-links.py`

### Đợt 1 — mã (mỗi task một PR)
- [ ] `T-5254` `merge_decision` và guard có nhánh L4 theo ADR-0126 (không còn nhãn "L3" cứng — AUD-HAR-694), test phủ L4 trên đường merge và guard (AUD-HAR-695); không nới quyền ngoài ADR (sau: T-5252; files: scripts/xt.py, .claude/hooks/guard.py, tests/test_hooks.py, CHANGELOG.md; exec: deep; topo: review) — Gate: `python3 -m unittest tests.test_hooks tests.test_docs_budget && python3 scripts/xt.py validate`
- [ ] `T-5255` bậc canary trong `deploy run --env prod`: lên một phần, ghi sổ, chưa thăng cấp cho tới khi cổng SLO đạt; mọi kiểm quyền của §2.3 giữ nguyên (sau: T-5253; files: scripts/xt_deploy.py, tests/test_deploy_canary.py, CHANGELOG.md; exec: deep; topo: review) — Gate: `python3 -m unittest tests.test_deploy_canary && python3 -m mypy --strict --python-version 3.13 scripts/xt_deploy.py`
- [ ] `T-5256` cổng SLO tự quay lui: đọc số đo canary (perf/field), vượt ngưỡng hoặc `unknown` → `deploy rollback`, ghi lý do vào sổ; ngưỡng đọc ở `xt.yaml` đã commit trên nhánh chính, không đổi tại chỗ (sau: T-5255; files: scripts/xt_deploy.py, scripts/xt_field.py, tests/test_deploy_canary.py, CHANGELOG.md; exec: deep; topo: review) — Gate: `python3 -m unittest tests.test_deploy_canary tests.test_field && python3 -m mypy --strict --python-version 3.13 scripts/xt_deploy.py`
- [ ] `T-5257` kill switch `xt.py deploy halt --env E`: dừng thăng cấp và quay lui bản canary; luôn được guard cho chạy, không cần quyền deploy (người hay agent bấm đều được); ghi sổ (sau: T-5255; files: scripts/xt_deploy.py, .claude/hooks/guard.py, tests/test_deploy_canary.py, CHANGELOG.md; exec: deep; topo: review) — Gate: `python3 -m unittest tests.test_deploy_canary tests.test_hooks`

### Đợt 2 — thử và đo
- [ ] `T-5258` thử trọn vòng bằng adapter giả trên repo khung: canary đạt → thăng cấp; SLO vượt → tự quay lui; `unknown` → không thăng cấp; kill switch giữa chừng. Bằng chứng ghi vào `research/`; `xt_flow` khối `autonomy` đọc được số lần can thiệp và lỗi lọt để tư vấn mức (sau: T-5256, T-5257; files: research/, scripts/xt_flow.py, tests/test_flow.py, CHANGELOG.md; topo: review) — Gate: `python3 -m unittest tests.test_flow tests.test_deploy_canary && python3 scripts/xt.py validate`

## Việc cần người (không tự làm)
- Chỉ định đích production thật (nếu muốn áp dụng ngoài repo khung) và xác nhận "phê duyệt quản trị" cho L4 — điều kiện lên mức ghi ở bảng L0–L4.
- Ngưỡng SLO thật của sản phẩm đích: mặc định lấy từ ngân sách perf/field hiện có, người duyệt khi có đích.
