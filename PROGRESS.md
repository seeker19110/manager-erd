# PROGRESS.md — Khung X-Templates

> Giai đoạn hiện tại: G8 Vận hành & tiến hoá (khung 3.37.0, pha `harden` — D-136) · Cập nhật: 2026-11-29

## Đang làm

- 2026-11-29 **3.37.0 cắt bản** (D-654): 156 commit từ v3.36.0; [audit delta](docs/ops/AUDIT-REPORT-2026-11-29-delta.md) sáu lô — 1 🔴 sửa (AUD-CODE-070, #926), 11 🟠 chấp nhận hạn 2026-12-15/31, 27 🟢 mở. **Đã phát hành**: tag `v3.37.0` ở `297e7bf5` (workflow_dispatch 2026-11-29; App phát hành mới + bypass ruleset tag). Sau đó: AUD-HAR-595/596 sửa, mở lại #925 (T-5219); T-5041 mở.
- **Factory**: [MVP ghi chú](docs/ops/FACTORY-PILOT-1.md) có bốn ca xanh (#699); quyền triển khai, trần duyệt và G7 đã nối (#701); `feedback routine-check` (#700). Điều kiện vận hành và số đo còn thiếu ở [PLAN](docs/autopilot/PLAN-factory-e2e.md).
- **Guard** (#704, D-530): chặn đường lách tag phiên bản (`--follow-tags`, `fetch` vào `refs/tags/`, cụm cờ `gh release`, glob) — AUD-SEC-996/997 (#704), 999 (#707) đã sửa. Nợ 🟢: AUD-HAR-449/450/451/455/456, AUD-SEC-998, AUD-TEST-133/135, AUD-XFEAT-050.
- Dự án đích ([registry](docs/ops/registry.json)): X-Company, xboss, dhcb, x-shop và hotel-manager ở 3.34.0; X-Scanner giữ 3.29.0 (D-609); X-Agents loại khỏi đích (D-610). [Pilot lọc tầng](research/2026-11-20-hotel-floor-pilot.md) từ checkout đến merge mất 18 phút 11 giây. Còn mở bài kiểm host Codex/Gemini.
- D-457: PLAN factory-A/BE đã lưu kho. `LOOP-ORCH-020`: chỉ tăng agent khi có số. [Đã phân loại 10 nhóm phản hồi công cụ](docs/ops/FEEDBACK-ROUTINE-CHECK.md). Hoãn: T-1690/T-1691 (quét lại SEC-091…099); rà `seeker19110/stored` chờ chủ repo (hạn xét 2026-12-31).

## Tiếp theo
1. **Tối ưu khung** ([PLAN](docs/autopilot/PLAN-optimize-2026-11-26.md), D-608/D-609/D-610; [nghiên cứu](research/2026-11-26-framework-optimization.md) 10 hướng, 31 lát): đợt 1 `T-5032`…`T-5037` không chạm tệp nóng; còn lại ở "Đợt sau". Dự án đích hoãn nâng (D-610).
2. **Kế hoạch cải tiến** ([PLAN](docs/autopilot/PLAN-improve-2026-11-23.md), D-544): đợt 1–2 xong, phát hành 3.36.0. Còn: T-4007 xong (App + bypass ruleset tag chạy thật, 2026-11-29); tách sâu `guard.py` ([PLAN](docs/autopilot/PLAN-guard-split-2026-11-22.md), D-542) về đợt 4. Phiên `stored` merge tài liệu `framework/` vào `main` làm lệch vân tay GO-NO-GO — dừng chúng khi đang cắt bản. Ngoài PLAN: stored XT-H-117…139; `pre-push.sh`; AUD-HAR-436; AUD-TEST-126.
3. Hạn: 2026-12-31 rà stored; **2027-01-21** xét lại hàng rào guard + đánh giá sandbox Bash opt-in (D-331/D-332, ADR-0072) và các chấp nhận AUD-SEC-406/931/943/955/965.
4. Ruleset `main` đủ 5 check; hai ruleset tag active từ 2026-11-28. Việc của người: T-4007; xoá stash `d497-dup`, `d498-dup-x9`; `XT_STEWARD_TOKEN`, Dependabot security updates (RUNBOOK-PR-STEWARD §1).
5. Còn: máy hoá `LOOP-HARNESS-031`, `LOOP-STOP-030`; task `[perf]` trong `loop` (D-041); URL phiên do máy chủ MCP gắn vào thân PR; ép báo "đã đo/chưa đo" cho UI (`LOOP-DESIGN-021`); tách khung khỏi đích bằng `.pyz` ([PLAN](docs/autopilot/PLAN-tool-independence-2026-11-24.md), ADR-0097: P0–P1 xong).
6. [PLAN-harden](docs/autopilot/PLAN-harden-2026-11-24.md): T-5001–5008, T-5014–5016 đã merge (#797–#799). Còn AUD-HAR-567 phần pseudo/cuộn lồng. T-5020/5017/5018 chờ admin, người thử hoặc môi trường thật; cổng ký còn NO-GO.
7. Giữ cổng: C901 ≤ 10, `mypy --strict`, coverage dòng + nhánh 100 %, `changelog-check`, trần byte (`tests/test_docs_budget.py`, ADR-0043), không ngưỡng thời gian/CPU cứng (BASE-GATE-005), quy ước tên định danh ở `scripts/AGENTS.md` — không `noqa`/pragma; nới trần chỉ bằng ADR (ADR-0092).
8. **Dễ tiếp cận, đa host** ([PLAN](docs/autopilot/PLAN-approach-2026-11-28.md), D-650…D-652; [đối chiếu](research/2026-11-28-external-roadmap-assessment.md)): `T-5115` xong; 9 task mở.
9. **Tối ưu có bằng chứng** ([PLAN](docs/autopilot/PLAN-optimize-2026-11-29.md), D-653): 5 task. AEF ([PLAN](docs/autopilot/PLAN-aef-2026-11-29.md), D-656): 3 SPEC. UACM ([PLAN](docs/autopilot/PLAN-uacm-2026-11-29.md), D-659). CPU/RAM toàn chuỗi ([PLAN](docs/autopilot/PLAN-resource-2026-11-30.md), D-667): 8 task; xong T-5237/5238/5239/5240 (#961/#962/#967/#964); nợ rà #964 (AUD-HAR-630…633) đã sửa; T-5241 và T-5244 huỷ (D-716); **mã điều phối CPU đã gỡ** (D-717, ADR-0126).
10. **Chế độ quyền Auto** ([PLAN](docs/autopilot/PLAN-auto-mode-2026-12-04.md), D-719…D-723; [nghiên cứu](research/2026-12-04-auto-mode.md)): `T-5260`…`T-5273` mở; làm trước `T-5268` (guard không trả `allow` khi ở Auto) và `T-5265` (`merge_actor`).

## Quyết định
> Chi tiết ở `docs/adr/` và `docs/autopilot/DECISIONS.md` (D-NNN); ở đây chỉ giữ điều chưa có nhà khác.
- Khung = thư viện yêu cầu có ID + ghép blueprint + máy kiểm "xong" (ADR-0001); hook fail-open về luồng, fail-closed về hành động nguy hiểm (ADR-0002); blueprint theo quy mô S/M (ADR-0003/0004/0012).
- Luật VN: Luật 91/2025/QH15 + NĐ 356/2025 (thay NĐ 13/2023 từ 01/01/2026); Luật ANM 116/2025 (01/07/2026). OWASP LLM Top 10 2026; EU AI Act Đ.50 áp dụng 02/08/2026. Mặc định OSI: OpenTofu, Valkey.
- Repo khung: CPython ≥ 3.13, CI 3.15.2 (D-545, ADR-0094); `mypy --strict`; coverage 100 % (cả subprocess); `changelog-check`/`progress-check` trong `lint`; PROGRESS chỉ ghi SHA trên `main` (squash-merge). Tên: X-stored → X-Templates (ADR-0006/0007).
- Commit/PR không ghi tên model hay URL phiên AI (LOOP-HARNESS-027); tag phát hành qua `release-tag.yml` — gọi bằng REST `workflow_dispatch` (`gh workflow run` cần GraphQL, bị chặn trong phiên).
- Autopilot: tự duyệt (ADR-0008), một phiên (ADR-0009), phản hồi dự án đích (ADR-0010), cổng rỗng là đỏ (ADR-0011), `doctor --fix` đầu tiên; pha build/harden (ADR-0031), tối giản pha build (ADR-0033). Merge theo làn (ADR-0013…0032), steward (ADR-0027): merge ghim head, không auto-merge, không `merge-gate` (ADR-0036). Guard không hỏi người (ADR-0018/0019). Reviewer năng lực cao hơn người viết (D-161): cần review thì spawn agent mới và chỉ định `model`. Cấu hình agent theo loại việc, `max_rethink` 1/PR (ADR-0061).
- Phiên nhiều lát: mỗi lát một nhánh từ `origin/main`, mở PR tuần tự; guard chặn force-push; sửa PR đang mở khi cây bẩn → worktree riêng.
- Sửa thân PR (chân trang do máy chủ MCP gắn) từng kích `edited` → chỉ `pr-title.yml` nghe `edited`. Phiên khung không merge được PR ở repo khác → để `pr-steward` của dự án merge ghim head.
- CI đã gỡ macOS (2026-10-17). Nợ chấp nhận: 4 MUST/module là phán đoán; số điều NĐ 356/2025 chưa đối chiếu bản gốc. D-142 chưa làm: tách `xt.py`, merge queue, reviewer LLM mọi PR, thu nhỏ guard. ADR-0075 lập kế hoạch song song worktree theo file (T-3850).
- Coverage cục bộ < 100 % khi `coverage` cài ở site người dùng: hook chạy `python3 -I` nên tiến trình con không được đo — CI là cổng coverage (đo 2026-11-05).

## Bàn giao phiên
- 2026-12-04: #1034–#1039 đã merge — huỷ T-5241/T-5244 và gỡ mã điều phối CPU (D-716/D-717), T-5229 lớp token cache (#1036), T-5230 quan sát nén (#1037), T-5218 phần giao thức (#1038), T-5231 giao thức phiên dài (#1039). Kế: chốt instance và chạy tám task (T-5218) cùng chuỗi 20 (T-5231) đều chờ chủ dự án duyệt ngân sách token; T-3853 (SPEC đã chốt, D-713). Mở: AUD-HAR-657, 670–672, 689, 691–693, 699, 700.
- 2026-12-01: **3.39.0 đã phát hành** (tag `v3.39.0` ở `943ba624`, D-679). Audit delta: nợ chấp nhận hạn 2027-01-21 (D-678). `loop` BLOCKED: người `unblock`/`resolve`.
- Mốc `main` `6c7ce823` (#979). Mở: AUD-HAR-541, 567/568, 581.
- Cắt bản: CPython 3.15.2 (`dev-task.sh bootstrap`, `XT_PYTHON`); ký bằng `python3 scripts/xt.py release-sign --note …`. "Tiếp tục": đọc [sổ audit](docs/ops/AUDIT-STATUS.md) và CHANGELOG.
- Container mới: `scripts/dev-task.sh setup`; trước khi đẩy `gate-fast`, CI là cổng đầy đủ. Gate cục bộ: `coverage` và `pip` phải ở site-packages của `python3` (hook chạy `python3 -I`) — venv đầu PATH; G7 cần `fetch --unshallow --tags`; `release-check` chạy ở worktree sạch.
