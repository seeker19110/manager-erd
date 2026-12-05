# ADR-0134: Bậc model của mọi nhà cung cấp tự nhận diện từ `model-tiers.json`, ghim bằng băm

- **Trạng thái:** Đã chấp nhận ngày 2026-12-05 (D-735).
- **Thay một phần:** [ADR-0114](0114-codex-model-tiers.md) — câu "các bậc tin cậy được đóng trong mã cổng": bậc nay suy từ
  bảng JSON của khung, còn hàng rào (dự án đích không nới được luật review) giữ bằng băm ghim. Phần còn lại giữ nguyên.
- **Liên quan:** [ADR-0098](0098-model-tiers-and-role-mapping.md) (bảng bậc, vai), [ADR-0132](0132-reviewer-top-minus-one-all-vendors.md).
- **Trạng thái triển khai:** Đã triển khai — `scripts/xt_tiers.py` (`load`, `canonical`, `PIN`, `NAME_VENDORS`);
  `scripts/xt.py` (`MODEL_TABLE`, `MODEL_TIER`, `MODEL_VENDOR`, `MODEL_FAMILY_RE` suy từ bảng); cảnh báo `doctor` ở
  `scripts/xt_review_ceiling.py`; đăng ký ở `scripts/install.py`, `scripts/xt_pack.py`, `xt.yaml`; test `tests/test_xt_tiers.py`.

## Bối cảnh

Bậc model nằm hai nơi: bảng JSON (`framework/templates/harness/model-tiers.json`) và hai dict khoá cứng trong `xt.py`
(`CLAUDE_MODEL_TIERS`, `CODEX_MODEL_TIERS`) cùng regex họ liệt kê tên Claude. Thêm nhà cung cấp hay model phải sửa mã, và
`at_ceiling` của ADR-0132 chỉ đúng khi mã và bảng đồng bộ (test canh). Chủ dự án yêu cầu (2026-12-05): tự nhận diện, không
khoá cứng. ADR-0114 đóng bậc trong mã cổng có lý do: nếu mã đọc bảng mà dự án đích sửa được bảng của mình thì sửa bảng là
nới được luật review.

## Quyết định

1. Một nguồn: `model-tiers.json`. `xt_tiers.load` suy từ đó: bậc (thứ tự `tiers`, 1 = nhẹ nhất), họ (bí danh nếu mục có
   `alias`, không thì ID), nhà cung cấp. `MODEL_TIER`, `MODEL_VENDOR`, họ trong `MODEL_FAMILY_RE` và so ID Codex đều lấy
   từ bảng; nhà cung cấp mới có bậc cùng thang vào luôn, kể cả `top-1` của nó cho `at_ceiling`.
2. Ghim: bảng chỉ có hiệu lực khi `digest` (băm phần máy dùng: thứ tự bậc và họ/bậc/ID; chữ ghi chú, giá, nguồn không
   tính) bằng `xt_tiers.PIN` đóng trong mã. Đổi bảng thì đặt lại `PIN` bằng `python3 scripts/xt_tiers.py`; test
   `test_pin_matches_the_framework_table` đỏ khi quên.
3. Fail-closed: bảng thiếu, hỏng hay lệch băm → các bảng rỗng (`Tiers.ok` False), chỉ còn `NAME_VENDORS` (họ nhận ra bằng tên
   như `gpt`, `gemini` để biết nhà cung cấp). Không reviewer nào vào được trần, không họ nào có bậc; `doctor` cảnh báo. Review **sạch** bị từ chối có lý do
   (không kiểm được trần nên không nhận), kể cả khác nhà cung cấp; `--blocking`/`--inconclusive` vẫn chạy (rà #1058).
4. `xt.py` chạy lẻ (thiếu `xt_tiers.py`) vẫn chạy với bảng rỗng. Module nạp bằng `_exec_source` (đọc mã nguồn, không pyc).
5. Nhà cung cấp chưa có bậc xác minh (Google, xAI, Cursor, Copilot, OpenCode) **không** được thêm vào bảng: không có bậc thì
   reviewer của họ không vào trần (theo ADR-0114). Muốn thêm: tra nguồn chính thức, ghi ngày ở `model-tiers.json`, đặt lại `PIN`.

## Phương án đã xét

- **Đọc bảng + ghim băm (chọn, D-735).** Một nguồn, không dict cứng, giữ hàng rào ADR-0114.
- **Sinh dict trong mã từ bảng.** Giữ nguyên ADR-0114 nhưng vẫn là hai nơi cần lệnh sinh; loại.
- **Đọc thẳng JSON không ghim.** Linh hoạt nhất nhưng dự án đích tự nới luật review bằng cách sửa bảng; loại.

## Hệ quả

- Thêm nhà cung cấp/model = sửa bảng JSON + `PIN`; không sửa dict hay regex. `xt.py` bớt khối dict cứng.
- Dự án đích sửa `model-tiers.json` của mình: bảng rỗng cho tới khi cài lại khung; `doctor` báo.
- `.pyz` không mang bảng JSON: ở đó bảng rỗng (fail-closed) cho tới khi artefact đóng gói kèm bảng — nợ ghi nhận.

## Rủi ro

- Băm đóng trong mã nên sửa cả `PIN` lẫn bảng trong dự án đích vẫn nới được; đây cùng mức tin cậy với mọi mã cổng ở dự án đích
  (`install.py` ghi đè, `doctor --drift` thấy lệch), không tệ hơn dict đóng trong mã.
- Quên đặt lại `PIN` khi sửa bảng → bảng rỗng ở dự án đích sau khi cập nhật; test của khung chặn trước khi phát hành.

## Đường lùi

ADR mới thay ADR này: trả hai dict và regex vào `xt.py`, gỡ `xt_tiers.py` cùng các dòng đăng ký ở `install.py`,
`xt_pack.py`, `xt.yaml`; test `test_model_tiers.py` vẫn canh mã khớp bảng.
