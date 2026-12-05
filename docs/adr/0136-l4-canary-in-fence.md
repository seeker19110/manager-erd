# ADR-0136: L4 là phát hành canary trong hàng rào, độc lập với quyền merge

- **Trạng thái:** Đề xuất — chờ PR duyệt; mã ở T-5254…T-5257 ([PLAN L4](../autopilot/PLAN-l4-canary-2026-12-03.md))
- **Trạng thái triển khai:** Chưa triển khai (hiện `merge_autonomy: L4` chạy y hệt L3, D-714)
- **Ngày:** 2026-12-05
- **Quyết định:** D-739 (nền: D-714, D-715). PLAN ghi nhầm số ADR-0126 (số đó thuộc `remove-cpu-coordination`); số đúng là 0136.
- **Không thay** ADR-0015 (auto-merge L3) và ADR-0020 (`merge_hard_exceptions`): L4 không đổi ai được merge, nên hai ADR đó giữ nguyên, không ghi dòng "bị thay một phần".

## Bối cảnh
Bảng "Mức tự chủ L0–L4" (`stop-points-and-escalation.md`) định nghĩa L4 là "phát hành canary — spec, giám sát, kill switch;
làn kiến trúc luôn có người — chỉ hệ rủi ro thấp, có phê duyệt quản trị". Mã hiện chỉ so `merge_autonomy` với `< 3`/`< 2`,
nên L4 không có hành vi riêng và câu "làn kiến trúc luôn có người" chưa nói rõ quan hệ với `merge_hard_exceptions` (rà #1030).

## Quyết định
1. **L4 = L3 + một quyền duy nhất: thăng cấp canary tự động ở `deploy`.** L4 không đổi quyền merge (ADR-0015/0020 giữ nguyên).
   Người merge hay máy merge vẫn do `merge_autonomy` ≤ L3 và `merge_hard_exceptions` quyết, độc lập với L4.
2. **"Làn kiến trúc luôn có người" được cưỡng chế bằng khoá, không bằng chữ:** `canary_percent`, `canary_window_minutes`,
   `canary_slo_*` thuộc `HARD_GATED_KEYS` (đổi chúng là ngoại lệ cứng), và cổng SLO đọc ngưỡng từ `xt.yaml` đã commit trên
   nhánh chính, không đọc từ cây làm việc. Agent không tự nới ngưỡng rồi tự thăng cấp trong cùng một PR.
3. **Canary chỉ là bậc lên một phần:** bản mới nhận `canary_percent` lưu lượng, quan sát `canary_window_minutes`, rồi cổng SLO
   quyết `promoted` hoặc `rolled_back`. Không đọc được số đo (`unknown`) thì **không thăng cấp**; quá ngưỡng hoặc `unknown`
   ở cuối cửa sổ thì `deploy rollback` kèm lý do trong sổ. Mọi kiểm quyền deploy hiện có (grant, digest, smoke) giữ nguyên.
4. **Kill switch:** `xt.py deploy halt --env E` dừng thăng cấp và quay lui bản canary; guard luôn cho chạy (người hay agent
   bấm đều được), không cần quyền deploy. Đây là lệnh duy nhất của nhóm `deploy` được nới như vậy, vì nó chỉ giảm rủi ro.
5. **Lên mức do chủ khai, hạ mức tự động theo số đo.**
   - Lên L4: chỉ khi chủ dự án đặt `merge_autonomy: L4` (khoá đã nằm trong `HARD_GATED_KEYS`), và đủ điều kiện: hệ rủi ro
     thấp, có phê duyệt quản trị (chủ xác nhận), khối `autonomy` của `xt_flow` báo đủ điều kiện (số đo đọc được, không `null`).
     Máy không tự nâng mức.
   - Hạ mức hiệu lực xuống L3 **tự động**, mức khai trong `xt.yaml` giữ nguyên để chủ thấy: (a) trong 14 ngày lỗi lọt xấu
     hơn baseline; hoặc (b) một vi phạm phân tách đặc quyền (agent dùng quyền deploy/merge ngoài khoá, tắt cổng SLO, sửa
     ngưỡng tại chỗ). Từ L3 trở lại L4 cần chủ xác nhận lại và hai tuần sạch.
6. **Chưa có deploy production thật:** thử bằng adapter giả trên repo khung (T-5258). Tiền thật, dữ liệu người dùng thật,
   dịch vụ trả phí/khoá thật vẫn cần người (AGENTS.md §5).

## Phương án đã xét
- **L4 chỉ thêm thăng cấp canary; nâng mức do chủ, hạ mức tự động (chọn, D-739).** Quyền nới ở đúng một chỗ, có cổng đo và kill switch.
- **L4 kéo theo nới `merge_hard_exceptions`.** Loại: nới hai quyền cùng lúc, và trái ADR-0020 (khoá thuộc về chủ).
- **L4 tự lên mức khi đủ số đo.** Loại: một lỗi đo hay số đo bị làm đẹp sẽ tự cấp thêm quyền; nâng quyền phải do người khai.

## Hệ quả và rủi ro
- `merge_decision` và guard cần nhánh L4 thật (T-5254; AUD-HAR-694/695): hiện nhãn "L3" còn cứng.
- Thêm khoá `xt.yaml` vào `HARD_GATED_KEYS` làm PR đổi chúng thành ngoại lệ cứng — đúng ý, nhưng với `merge_hard_exceptions: auto` PR đó vẫn tự merge; tức khoá chặn nằm ở việc cổng SLO đọc nhánh chính, không ở việc có người bấm. Chủ muốn có người cho ngưỡng thì đặt `merge_hard_exceptions: human`.
- Số đo "lỗi lọt xấu hơn baseline" phụ thuộc `introduced_by` của `incident check` (D-700); thiếu dữ liệu thì không đủ điều kiện lên mức (mặc định chặt).
- Canary với adapter giả chứng minh logic, chưa chứng minh SLO thật; điều kiện lên mức ở hệ thật do chủ xác nhận.

## Đường lùi
Đặt `merge_autonomy: L3` trong `xt.yaml` (hạ về L3 không cần mã); nếu cần gỡ hẳn, ADR mới thay ADR này và bỏ các khoá `canary_*`.
