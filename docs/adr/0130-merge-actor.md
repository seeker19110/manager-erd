# ADR-0130: Khoá `merge_actor` chọn ai merge PR

- **Trạng thái:** Đã chấp nhận ngày 2026-12-04 (D-722; T-5265).
- **Thay một phần:** [ADR-0013](0013-machine-decides-when-to-merge.md) — phiên agent tự merge khi `merge-check` = `merge`
  chỉ còn đúng khi `merge_actor: session`. Phần còn lại của ADR-0013 (verdict, làn, mức tự chủ, ghim head) giữ nguyên.
- **Nối tiếp:** [ADR-0027](0027-pr-steward-on-github.md) (job `pr-steward`), [ADR-0128](0128-hooks-never-allow-in-auto.md) (hook
  không trả `allow` ở Auto).
- **Trạng thái triển khai:** Đã triển khai — `scripts/xt_merge_actor.py` (`effective`, `on_check`, `on_next`, `doctor`);
  `scripts/xt.py` gọi ở `cmd_merge_check`, `cmd_pr` (`pr next`), `_steward_one`, `doctor_findings`; PR nới khoá bị
  `_hard_key_changed` bắt qua `loosened`; test `tests/test_merge_actor.py`.

## Bối cảnh
Ở chế độ Auto, bộ phân loại mặc định chặn merge PR chưa có người duyệt (`research/2026-12-04-auto-mode.md`). Phiên làm theo
`do` của `pr next` (ADR-0013) sẽ cố ý chạm một kết luận đã biết; thử rồi đổi đường sau khi bị chặn là điều
`LOOP-STOP-025` cấm. Trong khi đó đa số PR của repo khung đã do job `pr-steward` trên CI merge ghim head.

## Quyết định
1. Khoá `merge_actor` ở `xt.yaml`, ba giá trị (chặt dần):
   - `session` — phiên merge khi đủ điều kiện (hành vi ADR-0013). Chỉ chủ dự án đặt.
   - `steward` — **mặc định**. Phiên không gọi lệnh merge: `merge-check` của phiên trả `wait`, `pr next` trả `wait` kèm
     `chạy nền xt.py merge-watch --pr N`; job `pr-steward` merge ghim head. Chờ steward là **chờ thụ động**: không
     `pr steward --apply`, không `workflow_dispatch`, không đẩy commit hay đăng dấu nhằm kích merge.
   - `human` — luôn chờ người: `pr next` trả `defer-human`, `merge-check` trả `human`, steward cũng không merge.
2. Vắng/rỗng → `steward`; giá trị lạ → `human` (giá trị hỏng không nới quyền merge); `doctor` báo lỗi.
3. Khoá hiệu lực là giá trị chặt hơn giữa cây làm việc và `xt.yaml` đã commit ở nhánh đích (như `merge_autonomy`).
   Không đọc được nhánh đích → coi nhánh đích là `steward`. PR **nới** khoá là ngoại lệ cứng (`HARD_KEY_REASON`, luôn
   người merge): giá trị ở đầu PR lỏng hơn ở đáy (merge-base) hoặc ở đầu nhánh đích hiện tại, theo thứ tự human >
   steward > session (vắng = `steward`, lạ = `human`; không đọc được đầu nhánh đích → cần người), hoặc khoá lặp ở đầu
   PR — so cả đầu nhánh đích vì PR tách trước khi chủ siết khoá, chỉ dời dòng cũ, merge sạch mà đè khoá mới. Thêm khoá bằng `steward`, siết sang `human`, giữ nguyên → không cần người vì khoá này;
   đổi sang `session` (từ `steward`/`human`/vắng) luôn cần người. Khoá không thuộc `HARD_GATED_KEYS` (nhóm đó cần người
   ở mọi lần đổi, kể cả khi siết).
4. `steward` mà repo không có workflow chạy `pr steward --apply` (`.github/workflows/*.yml|yaml`, dòng không phải chú
   thích) → `pr next` trả `defer-human` nêu hai lựa chọn cho chủ dự án: cài workflow `pr-steward`
   (`install.py --with-github`) hoặc đặt `merge_actor: session`/`human`. `doctor` cảnh báo cùng điều kiện.
5. Làn derived (ADR-0087) giữ luật riêng: chỉ steward merge, kể cả khi `merge_actor: session`.

## Hệ quả
- Guard đọc `merge-check` của phiên nên ở `steward`/`human` lệnh merge của phiên không đủ điều kiện (`MERGE_INELIGIBLE`).
  `pr steward --apply` chạy trong phiên được guard xét như merge ở T-5272.
- `merge-watch` ở `steward` chờ tới khi PR đóng (steward merge) hoặc hết `--max-minutes`; steward chết (token, workflow)
  thì PR nằm chờ — dấu hiệu là `merge-watch` hết giờ lặp lại và `merge_queue_stall_minutes`.
- Dự án đích nâng bản: hành vi đổi từ "phiên merge" sang "chờ steward". Dự án muốn giữ cũ đặt `merge_actor: session`
  (PR đó cần người merge). PR nâng bản chỉ thêm `merge_actor: steward` hay đặt `human` không cần người vì khoá này.

## Phương án đã loại
- Khoá thuộc `HARD_GATED_KEYS` (mọi PR chạm khoá cần người): PR thêm `steward` (bằng mặc định) hay siết sang `human`
  cũng phải merge tay, kể cả chính PR T-5265 và mỗi lần dự án đích nâng bản; chỉ nới mới đổi quyền merge.
- Phiên thử merge, bị chặn thì chuyển sang chờ: cố ý chạm kết luận đã biết; cần trạng thái phiên (D-722).
- Khung khuyên thêm ngoại lệ merge vào `autoMode` của người dùng: gỡ luật an toàn là quyền của chủ dự án.
- Auto-merge của GitHub kèm bắt buộc review: đảo ADR-0036.

## Đường lùi
Đặt `merge_actor: session` ở `xt.yaml` của dự án (qua PR người merge, vì đó là nới khoá); hoặc revert PR của T-5265.
