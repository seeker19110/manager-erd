# ADR-0123: CI mẫu chạy khoá sàn `coverage` ở job riêng, song song `gate`

- **Trạng thái:** Đã chấp nhận ngày 2026-12-02 (T-5246; hướng do phiên chính duyệt theo tiền lệ job `e2e`).
- **Làm rõ:** [ADR-0039](0039-minimal-target-ci-jobs.md) (CI mẫu tối thiểu số job) — thêm một ngoại lệ có điều kiện cho câu
  "không tách lại build/typecheck/lint/test thành job riêng"; `LOOP-HARNESS-023` (sàn M/L), AUD-XFEAT-020 (`floor --run` ở CI),
  `WF-CI-001`, `WF-CI-025`.

## Bối cảnh

Job `gate` của `framework/templates/ci.yml` (trần 30 phút) chạy `dev-task.sh gate-par` (lệnh `test`, ngưỡng coverage nằm
trong đó) rồi `xt.py floor --run --skip e2e`. Ở quy mô M/L pha `harden`, khoá sàn `coverage` khác lệnh `test` thì `floor`
chạy nó: hai lượt coverage nối nhau trong cùng một job.

**Triệu chứng do chủ dự án báo:** hai lượt coverage dồn vào một job 30 phút, sát hoặc vượt trần. **Chưa có số đo** (chưa có
thời lượng từng lượt, chưa biết phần nào chiếm trần); nguyên nhân "hai lượt nối nhau" là giả thuyết từ đọc mẫu, chưa đo.

## Phương án đã xét

1. **Nới trần `gate`.** Một dòng; nhưng đường găng vẫn là tổng hai lượt, và nới trần không dựa trên số đo.
2. **Job `coverage` riêng, song song `gate`** (như `e2e` đã tách). Đường găng thành max thay vì tổng; một lần cài phụ thuộc
   thêm khi khoá áp dụng.
3. **Chia shard coverage** (`test_list`/`test_unit`/`test_combine`). Nặng nhất; ADR-0039 chỉ cho khi đo thấy là đường dài nhất.

## Quyết định

Chọn phương án 2.

1. `gate` chạy `floor --run --skip e2e --skip coverage`; các khoá sàn khác (`format_check`, kiểm kiểu) giữ ở `gate`.
2. Job `coverage` (tên check `coverage`, không `needs`, không `if` cấp job): đọc `floor --json`; chỉ khi kế hoạch còn phải chạy
   khoá `coverage` (M/L, pha harden, khác lệnh của `gate-par`) mới cài toolchain/`setup` rồi chạy `floor --run` với `--skip`
   mọi khoá khác của kế hoạch (tính từ kế hoạch, không liệt kê cứng). Không áp → xanh, không cài gì: hành vi như bước sàn cũ.
3. Trần `timeout-minutes: 40` = trần một lệnh sàn (`XT_RECORD_TIMEOUT`, mặc định 1800 giây) + ~10 phút checkout/toolchain/`setup`
   — suy từ cấu hình, chưa đo.
4. `quality.needs: [gate, coverage, e2e]`, giữ `if: always()`: `coverage` đỏ, huỷ hoặc bị bỏ qua → `quality` đỏ. D-096 không
   đổi (`require lint test` vẫn ở `gate`). Ruleset và tên check bắt buộc (`quality`, `gitleaks`) không đổi.

## Hệ quả và đường lùi

Dự án đích nhận mẫu mới khi cài lại với `--with-github` (copy-if-absent: `ci.yml` đã sửa thì gộp tay từ `ci.yml.xtemplates-new`).
Thêm một runner song song mỗi lần chạy (job không áp xong trong vài chục giây). Đường lùi: bỏ job `coverage`, bỏ khỏi
`quality.needs`, trả `--skip coverage` khỏi bước sàn của `gate` — mẫu về như trước; không có trạng thái cần dọn.

**Chuyển sang chia shard (phương án 3) khi** số đo trên dự án đích cho thấy riêng job `coverage` (không tính `setup`) vẫn
chiếm quá ~80 % trần 40 phút, hoặc là đường dài nhất của CI ở ≥ 3 lần chạy liên tiếp — khi đó khai `test_list`/`test_unit`/
`test_combine` theo `WF-CI-025` và ghi ADR mới kèm số đo.
