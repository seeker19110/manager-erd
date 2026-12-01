# Baseline CPU/RAM — 1, 4 và 20 CPU (T-5241)

> Ngày đo: 2026-12-01 · SHA nền `c8a149c8` · CPython 3.15.2 · WSL2 kernel 6.18.33.1, RAM 20003 MiB · Công cụ: `scripts/xt_resource_baseline.py` (schema 1) · Dữ liệu thô: [`data/resource-baseline/cpu1-unit.json`](data/resource-baseline/cpu1-unit.json)

## Phạm vi và quyết định
- Chủ dự án đã đặt `.wslconfig` còn 1 CPU; grant applied đo được: `sched_getaffinity` = 1, cgroup `unknown` (không có `cpu.max`).
- **Mức thấp nhất của ma trận là 6 CPU; bỏ 1/2/3** (chủ dự án, 2026-12-01: máy ≤ 3 CPU khó xảy ra và đo quá chậm — `gate-fast` ở 1 CPU lượt đầu ~36 phút; sau đó nâng mức tối thiểu từ 4 lên 6). Ma trận còn **6 CPU và máy lớn**; T-5241 chưa đóng cho tới khi có hai mức đó (chưa có số `gate` ở 6 CPU: cần chủ máy đặt `.wslconfig` `processors=6`). Số 1 và 4 CPU dưới đây giữ làm tham chiếu, không dùng làm mốc nghiệm thu. Đổi ma trận so với SPEC-resource-budget (tiêu chí nghiệm thu T-5241, trước đây 1/2/3/4) là quyết định của chủ dự án, ghi ở **D-680** (bỏ 1/2/3) và **D-682** (mức thấp nhất 6); SPEC và PLAN đã sửa theo.
- Lượt đo `gate-fast` ở 1 CPU bị dừng sớm theo yêu cầu (chạy ~44 phút, lượt đầu ~36 phút, chưa ghi tệp) nên **không có số `gate-fast`**; ghi `unknown`, không ước lượng.

## Số đo (tập unit: `tests.test_cpu_share tests.test_resource_policy`, 5 mẫu, exit 0)
| Chỉ số | Nhỏ nhất | Trung vị | Lớn nhất |
|---|---|---|---|
| Wall (giây) | 8,339 | 8,589 | 8,922 |
| CPU-time con (giây) | 7,16 | 7,33 | 7,71 |
| Dùng CPU (CPU-time / wall / grant) | 0,849 | 0,859 | 0,864 |
| Đỉnh RSS (MiB) | 183,0 | 183,0 | 183,0 |
| PSI `some` cpu, độ lệch (µs) | 1 296 307 | 1 459 148 | 1 943 154 |

PSI memory = 0 và io ≈ 0–14 ms: nút thắt là CPU, không phải RAM/IO. Công thức ở `formulas` trong manifest. Đỉnh RSS (`peak_scope: single_process`) là RSS lớn nhất của **một** tiến trình con, luỹ kế qua các mẫu; không phải đỉnh RAM cả việc (SPEC-resource-budget: không dùng làm đỉnh cả việc). Chưa tách chờ mạng/setup và chưa có trace queue/pha (phần còn lại của T-5241).

- Lượt đo `gate-fast` ở 4 CPU (3 mẫu) chạy ~50 phút rồi bị hủy: máy đang bật **chế độ tiết kiệm pin** nên số không đáng tin (dùng CPU ~70 % trên 4 lõi, tải trung bình ~2,4), không có tệp kết quả. Đã đo lại khi cắm sạc (mục dưới); từ #977 manifest ghi nguồn điện (`conditions.power_online`, nguồn `Mains` nào đang cắm), không ghi xung nhịp CPU (không đọc được ở WSL2). Bốn manifest đã commit đo trước đó nên chưa có `conditions`.

## Phát hiện
1. **Hai test đỏ ở 1 CPU** — `tests.test_resource_registry`: `test_verified_owner_runs_nested_and_jobs_trusts_it` và `test_umask_002_keeps_tray_usable` kỳ vọng `jobs` = `"2"` nhưng máy 1 CPU trả `"1"` (giả định ≥ 2 CPU trong test). **Đã sửa** (ghim `sched_getaffinity` bằng mock). Chạy lại dưới `taskset -c 0` còn lộ thêm `HoldersTest.test_real_descendant_carries_marker` đỏ do race: trên 1 CPU cha đọc `environ` ngay sau `exec`, trước khi con dựng xong; test nay chờ bằng `poll_until`. Hai module `test_resource_registry` và `test_resource_baseline` xanh ở 1 CPU (kiểm lại ở #979); chưa chạy toàn bộ bộ test ở 1 CPU.
2. Công cụ từ chối manifest có mẫu thoát khác 0 (suýt ghi baseline của lệnh hỏng ở lần đo đầu); nay manifest không hợp lệ được ghi sang `<out>.invalid` (không thành baseline, nhưng không mất các mẫu đã đo).

## Số đo `gate` ở 4 CPU và máy lớn (20 CPU)
> Ngày đo: 2026-12-01 · SHA `ce1eca91` · máy cắm sạc · lệnh `scripts/dev-task.sh gate` (exit 0 mọi mẫu) · dữ liệu thô: [`cpu4-gate-trayoff-s1.json`](data/resource-baseline/cpu4-gate-trayoff-s1.json), [`s2`](data/resource-baseline/cpu4-gate-trayoff-s2.json), [`cpu20-gate.json`](data/resource-baseline/cpu20-gate.json)

| Mức | Mẫu | Wall (giây) | CPU-time (giây) | Dùng CPU / affinity | Đỉnh RSS (MiB) |
|---|---|---|---|---|---|
| 4 CPU | 2 (mỗi tệp 1) | 922,0–927,5 | 3319–3336 | 0,899–0,900 | 2873,0–2873,6 (một tiến trình) |
| 20 CPU | 3 | 572,7–610,4 (trung vị 596,3) | 5473–5917 | 0,478–0,485 | 2872,8–2873,9 |

- Từ 4 lên 20 CPU `gate` chỉ nhanh ~1,55 lần; CPU-time tăng (3319–3336 → 5473–5917 giây). Đỉnh RSS một tiến trình giữ ~2,81 GiB (2873 MiB) ở cả hai mức; đây là số của tiến trình lớn nhất nên **không** cho biết RAM tổng của các worker song song, và các bảng này chưa có số cả cây (xem mục "Đỉnh RAM cả cây" bên dưới; ở 4 CPU chưa đo bằng bản có lấy mẫu cây). Kết luận "không phải RAM" chỉ dựa trên PSI memory gần 0; nút thắt là độ song song/phần tuần tự.
- Khay CPU ở 20 CPU: `reserve = ceil(20/8) = 3`, `usable = 17`, `slots = 5` (`xt_cpu_share.shape`, đã chạy). Tỷ lệ dùng CPU ở trên chia cho affinity (20), không cho 17; chia cho 17 ≈ 0,56. `.wslconfig` ghi "18 worker, dự phòng 2" là sai so với công thức.
- Chưa rõ: tệp 4 CPU đặt tên `trayoff` nhưng manifest không ghi biến môi trường/khay bật hay tắt ở cả hai mức, nên so sánh có thể chưa cùng điều kiện (`unknown`). Mức 4 CPU chỉ có 2 mẫu (mỗi tệp 1); chưa đủ để nói về độ dao động.

Hiệu đính: mô tả công thức `peak_rss_mib` và trường `peak_scope` trong bốn manifest đã sửa sau khi đo (theo review); số đo không đổi.

Trạng thái: SPEC-resource-budget §2.6 chưa được người duyệt chốt/đóng băng lúc đo (đang Draft); các số trên là baseline tham chiếu, không phải đo nghiệm thu.

## Đỉnh RAM cả cây của `gate` (20 CPU, đo bằng công cụ có lấy mẫu cây tiến trình)
> Ngày đo: 2026-12-01 · SHA `31a14952` + commit nhánh · cắm sạc (`conditions.power_online: true`), biến khay `XT_CPU_*`/`XT_JOBS`/`CI` đều `unset` · `scripts/dev-task.sh gate`, 2 mẫu, `sampling_interval_s` = 1 · dữ liệu thô: [`cpu20-gate-tree.json`](data/resource-baseline/cpu20-gate-tree.json)

| Mẫu | Wall (giây) | Dùng CPU / 20 | Đỉnh RSS một tiến trình (MiB) | **Đỉnh RSS cả cây (MiB)** | Đỉnh số tiến trình |
|---|---|---|---|---|---|
| 1 | 618,3 | 0,487 | 2868,7 | 6459,3 | 2932 |
| 2 | 620,2 | 0,487 | 2872,6 | 6435,8 | 2925 |

- Đỉnh RAM cả cây ≈ **6,3 GiB**, gấp hơn 2 lần số một tiến trình (~2,8 GiB): số một tiến trình ở các bảng trên **không** là RAM của `gate`.
- Cẩn trọng: đây là **tổng RSS**, đếm trùng bộ nhớ dùng chung (thư viện, trang chia sẻ), nên có thể **thừa** so với RAM thật; đồng thời có thể **thiếu** do hụt đỉnh ngắn hơn khoảng lấy mẫu 1 giây, tiến trình mồ côi (cha thoát trước, ví dụ double-fork) rơi khỏi cây, và tmpfs/page cache/bộ nhớ kernel không nằm trong RSS. Đây là ước lượng, không phải cận. PSS (`smaps_rollup`) chính xác hơn nhưng chậm hơn nhiều với ~2900 tiến trình.
- Trần RAM WSL là 20 GB; đỉnh cả cây ≤ 6,5 GiB nên một phiên `gate` chưa chạm trần, nhưng chưa đo nhiều phiên cùng lúc.
- Pha (`phases`, theo tên tiến trình con trực tiếp) chỉ thô: 6–8 đoạn, không nhận ra `lint`/`typecheck`/`test`; cần nhãn pha từ launcher mới tách được. Chờ mạng/setup chưa tách được (ba đoạn đầu của mẫu 1: `bash` 1–4 giây, `bash,git` 5–23 giây, `bash,git,sleep` 24–106 giây; mẫu 2 lệch khoảng 1 giây; có `sleep` là dấu hiệu chờ, chưa chứng minh).
- Chưa có số cả cây ở 4 CPU (hai tệp 4 CPU đo bằng bản công cụ cũ); cần đo lại để so.

## Còn lại của T-5241
Khay bật/tắt và nguồn điện đã ghi vào manifest (`conditions`); xung nhịp CPU không đọc được ở WSL2 nên manifest không có trường này. Thời hạn giữ dữ liệu thô chốt ở D-681 (giữ manifest trong git, không lưu trace thô). Nhãn pha từ launcher đã nối (`XT_PHASE_FILE`: `guard`, từng task, `tray_wait`, `start`) nên manifest đo từ bản này tách được `lint`/`typecheck`/`test` và thời gian xếp hàng khay; các tệp đã commit ở trên đo trước đó nên vẫn dùng tên tiến trình. Còn: chờ mạng/setup ngoài khay; nhiều phiên cùng lúc; PSI/RAM trần WSL 20 GB. (Đã đo `gate` ở 6 CPU bằng bản có nhãn pha: mục dưới.)

## Số đo `gate` ở 6 CPU (mức thấp nhất của ma trận, D-682)
> Ngày đo: 2026-12-01 · SHA `fc482beb` · cắm sạc (`power_online: true`) · biến khay `XT_CPU_*`/`XT_JOBS`/`CI` đều `unset` · `scripts/dev-task.sh gate`, 2 mẫu, exit 0 cả hai, `sampling_interval_s` = 1, có nhãn pha · dữ liệu thô: [`cpu6-gate.json`](data/resource-baseline/cpu6-gate.json)

| Mẫu | Wall (giây) | CPU-time (giây) | Dùng CPU / 6 | Đỉnh RSS một tiến trình (MiB) | Đỉnh RSS cả cây (MiB) | Đỉnh số tiến trình |
|---|---|---|---|---|---|---|
| 1 | 993,6 | 3386 | 0,568 | 2873,4 | 3633,2 | 2919 |
| 2 | 1013,6 | 3459 | 0,569 | 2873,4 | 3653,9 | 2922 |

- So với 20 CPU (wall ~596–620 giây, CPU-time 5473–5917): 6 CPU chậm hơn ~1,6 lần nhưng dùng ít CPU-time hơn ~40 %. Mức 4 CPU (~925 giây) đo bằng bản công cụ cũ nên chỉ so tham khảo.
- Dùng CPU chỉ ~0,57 trên 6 lõi: nút thắt là phần tuần tự/độ song song, không phải thiếu lõi. PSI cpu ~110 giây, memory 0,03–0,36 giây: không phải RAM.
- Đỉnh RAM cả cây ≈ 3,6 GiB (tổng RSS, có đếm trùng; xem cảnh báo ở mục cả cây).
- Nhãn pha tách được `format` (~25–41 giây), `build` (~37 giây), `test` chiếm phần lớn (đoạn dài nhất ~250 giây), `lint` cuối ~55 giây; hai mẫu khớp thứ tự. `tray_wait` không xuất hiện vì khay không bật.
- **D-683**: máy dưới 6 CPU không điều phối; ma trận chỉ còn 6 CPU và máy lớn, nên hai mức nghiệm thu của T-5241 đã có số `gate`.
