# ADR-0126: Gỡ điều phối CPU (khay CPU, lease, chính sách chia công bằng)

- **Trạng thái:** Đã chấp nhận ngày 2026-12-03 (D-717, chủ dự án yêu cầu).
- **Thay:** [ADR-0112](0112-machine-cpu-share-tray.md), [ADR-0113](0113-resource-lease-admission.md), [ADR-0115](0115-cpu-lease-cancellation.md), [ADR-0121](0121-fair-shared-cpu-policy.md). Bốn ADR này giữ nguyên làm lịch sử, không sửa.
- **Nối tiếp:** D-712 (đóng T-5244, để WSL chia CPU), D-716 (huỷ T-5241 và T-5244).

## Bối cảnh
Khay CPU (T-5082) rồi lease, chính sách `fair` và adapter (T-5238…T-5245) cấp ngân sách CPU cho việc nặng trên máy dev. Chủ dự án chốt không đo thêm và để scheduler của WSL/hệ điều hành chia CPU. Phần điều phối còn nợ nhiều bề mặt tin cậy (tệp lease, symlink, biến môi trường `XT_CPU_SHARE_ID`: AUD-HAR-634, 635, 637, 642, 646, 647) mà không có số đo nào cho thấy lợi ích.

## Quyết định
1. Gỡ `scripts/xt_cpu_share.py`, `scripts/xt_resource_registry.py`, `scripts/xt_resource_policy.py` và test của chúng.
2. Gỡ các điểm nối: `xt.py` (`NO_TRAY`, `xt_held`, `xt_argv`), `xt_field.py`, `dev-task.sh` (`cpu_share_wrap`, `adapter_on`, `cpu_checkpoint`, `cpu_share_jobs`, nhánh `managed` của `gate-par`), `xt.yaml` (`test`, `test_fast`), mẫu `xt.yaml`, danh sách của `install.py` và `xt_pack.py`.
3. Bỏ các biến `XT_CPU_SHARE`, `XT_CPU_SHARE_ID`, `XT_CPU_SHARE_LEASE`, `XT_CPU_RESERVE`, `XT_CPU_SLOTS`, `XT_CPU_HIGH`, `XT_CPU_LOW`, `XT_CPU_HEAD`, `XT_CPU_POLICY`, `XT_RESOURCE_*`. `XT_JOBS` còn là biến người dùng đặt cho `pytest -n`.
4. Giữ `scripts/xt_resource_baseline.py`: `xt_history.py` (T-5251) dùng nó để đọc grant, nguồn điện và SHA khi ghi sổ lịch sử. Nó không điều phối gì.
5. Số tiến trình mặc định: `test` = số nhân, `test_fast` = `ceil(nproc/2)`, `test-shard` = `XT_JOBS` nếu người dùng đặt, không thì số nhân; pytest-xdist `auto`. Đây là đường chạy cũ khi khay tắt, nên hành vi mặc định không đổi.
6. `LOOP-ORCH-025` thành `MAY` "Ngừng dùng". Mục audit gắn với mã đã gỡ đóng bằng `bác bỏ`.

## Hệ quả
- Hết khoá lease trên đĩa, hết cây tiến trình do khay quản lý, hết ~4 000 dòng mã và test.
- Nhiều phiên chạy gate cùng lúc không còn được xếp hàng hay chia CPU; chúng cạnh tranh qua scheduler của hệ điều hành. Nếu thấy triệu chứng thật, mở lại bằng đo (T-5251 đang thu dữ liệu).

## Đường lùi
Revert PR gỡ mã. ADR-0112 §Đường lùi mô tả cách bỏ khay; chiều ngược lại là khôi phục các tệp từ git.
