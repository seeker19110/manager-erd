# SPEC-resource-budget — Ngân sách CPU/RAM theo phiên → chuỗi → pha: hợp đồng định lượng trước khi đo

| Trường | Giá trị |
|---|---|
| ID tính năng | RM2-00 (phần hợp đồng) — `T-5237` (SPEC này); dùng cho `T-5238`…`T-5244` |
| Trạng thái | **Huỷ (D-716, D-717)** — T-5241 và T-5244 huỷ, mã điều phối CPU đã gỡ ([ADR-0126](../adr/0126-remove-cpu-coordination.md)); giữ làm lịch sử |
| Phiên bản | 0.1 (2026-11-30) |
| Luật sẵn có (không chép lại) | ADR-0113 (lease và RAM admission), ADR-0115 (huỷ lease), D-630/D-633/D-636 (khay CPU T-5082), D-610 (không tự nâng repo đích), `LOOP-CI-001` (không nới cổng) |
| Nguồn | [Nghiên cứu CPU/RAM toàn chuỗi](../../research/2026-11-30-cpu-ram-commit-optimization.md) §4–§7, §14–§15 |
| Kế hoạch | [`PLAN-resource-2026-11-30.md`](../autopilot/PLAN-resource-2026-11-30.md) (D-667) |
| Mã hiện hành | [`ADR-0113`](../adr/0113-resource-lease-admission.md), [`ADR-0115`](../adr/0115-cpu-lease-cancellation.md), `scripts/xt_cpu_share.py` |

> **Mọi con số, công thức và thuật toán trong SPEC này là đề xuất chưa đo.** Ví dụ 10/10, 9/9, 12/6 là phép tính
> chính sách, không phải số đo hiệu năng. SPEC không cam kết bất kỳ tỉ lệ tăng tốc nào; kết luận chỉ đến từ `T-5244`
> theo ngưỡng đã đóng băng ở §2.6.

## 1. User story
Là chủ dự án chạy nhiều phiên agent trên một máy (tham chiếu: WSL2 14 CPU, trần RAM mong muốn 20 GB — profile riêng
của máy này, không mã cứng), tôi muốn mỗi phiên khai nhu cầu thật của cả chuỗi (setup → lint/test/build → commit →
chờ CI → nghiệm thu) để: máy ≤ 4 CPU chạy trọn một chuỗi nặng với đủ CPU thay vì bị chặn ở 2/3; máy lớn chia CPU/RAM
công bằng giữa các phiên đang có việc, cho mượn phần dư và lấy lại khi nhu cầu đổi; không phiên nào chờ vô hạn; không
cổng nào xanh giả vì thiếu tài nguyên. Hôm nay khay (`xt_cpu_share.py`) chỉ cấp CPU cho người xin mới theo thứ tự tới,
RAM chỉ kiểm khi `XT_RESOURCE_RAM_PER_WORKER` được đặt, và không có khái niệm phiên/chuỗi/pha.

## 2. Giao ước

### 2.1 Định danh: phiên → chuỗi → pha → tác vụ con
| Cấp | Khoá | Ý nghĩa | Ghi chú |
|---|---|---|---|
| Domain | `domain` = băm của (`boot_id`, uid, cgroup/namespace gốc, thư mục khay) | Miền cùng thấy ngân sách, tiến trình, sổ | Đường dẫn khác nhau không chứng minh máy khác; hai domain dưới cùng quota cha vẫn tranh nhau |
| Phiên bản sổ | `schema` (số nguyên), `protocol` (danh sách capability) | Client đọc được sổ hay không | Không hiểu `schema` → từ chối có lý do, không đọc như sổ trống |
| Khởi động | `boot` = `/proc/sys/kernel/random/boot_id` (hoặc tương đương) | Chống PID tái dùng qua lần khởi động | Thiếu nguồn → `unknown`, không bỏ kiểm |
| Kỷ nguyên | `epoch` (tăng đơn điệu mỗi lần ghi phân bổ), `nonce` ngẫu nhiên mỗi lease | Fencing cập nhật cũ | Cập nhật mang `epoch` cũ bị từ chối; process cũ không tự biến mất |
| Phiên | `session_id` | **Đơn vị chia công bằng** | Phiên không có việc READY không giữ CPU nặng; không phải ranh giới bảo mật |
| Chuỗi | `chain_id` (thuộc một phiên) | Cả chuỗi và quan hệ pha trước/sau, song song | Tồn tại cả khi chờ tài nguyên hay chờ remote |
| Pha | `phase` (tên + `task`, ví dụ `gate-fast/test`) | Gắn hồ sơ nhu cầu §2.2 | Pha nối tiếp không cộng dồn peak RAM |
| Lease / sublease | `lease_id`, `parent_id`; chủ = (PID, thời điểm khởi động tiến trình), process group / cgroup | Quyền tài nguyên đang hiệu lực | Child kế thừa **phải** kiểm parent/domain/owner/epoch; nhiều child chia trong parent, không tạo suất mới |

Vòng đời chuỗi (theo nghiên cứu §7.5): `REGISTERED → QUEUED → ADMITTED → RUNNING_PHASE ⇄ CHECKPOINT`;
`CHECKPOINT → WAIT_EXTERNAL → RESUME_QUEUED`; `→ DRAINING → RELEASED`; lỗi/huỷ/crash → `DRAINING` hoặc
`RECOVERY_REQUIRED` → `RELEASED` sau xác minh. "Xong lệnh" và "đã trả tài nguyên" là hai sự kiện khác nhau.

### 2.2 Hồ sơ nhu cầu (một hồ sơ cho mỗi pha)
Mỗi trường mang giá trị **hoặc** `unknown` (chuỗi literal) — không dùng `0`, `null` hay vắng khoá thay cho `unknown`.

| Trường | Kiểu / đơn vị | Bắt buộc | Khi `unknown` |
|---|---|---|---|
| `schema` | số nguyên | có | — (thiếu → hồ sơ không hợp lệ) |
| `key` | `{project, task, phase, cmd_digest, config_digest, tool_versions, input_class, cache_state, hw_class, adapter_version}` | có | Thiếu thành phần nào → hồ sơ không khớp được, dùng fallback bảo thủ |
| `cpu_seconds` | CPU-giây của toàn workload (gồm hậu duệ) | có | Lập lịch theo `cpu_min`/`cpu_max` khai báo, không đoán |
| `wall_seconds` | giây | có | Như trên |
| `cpu_min` / `cpu_useful` / `cpu_max` | CPU tương đương, cho phép phân số (0,5; 3,5) | có | `cpu_min` = 1 worker; `cpu_useful` = `cpu_max` của tool nếu biết, không thì grant hiện hành |
| `curve_t` | danh sách `{w, grant_cpu, wall_seconds, n}` — đường cong T(w) | không | Chưa có điểm nào: không ngoại suy, chia vòng tròn công bằng |
| `mem_fixed_mib` / `mem_per_worker_mib` / `mem_service_mib` | MiB, đỉnh hoặc cận trên có biên | có | **RAM `unknown` không phải vô hạn**: dùng cận bảo thủ khai trong cấu hình; không có cận → chờ và báo "cần hồ sơ", không bỏ admission |
| `curve_m` | danh sách `{w, peak_mib, scope, n}` — đường cong M(w) | không | Dùng mô hình gần đúng `mem_fixed + w × mem_per_worker + mem_service`, gắn `confidence: low` |
| `peak_scope` | `cgroup` \| `process_tree` \| `single_process` | có | `single_process` (max RSS một tiến trình) không được dùng làm đỉnh cả việc |
| `malleable` | `{resize: bool, checkpoint: "batch"\|"phase"\|"none", seconds_to_checkpoint}` | có | `none`: phần mượn chỉ trả khi lệnh kết thúc — phải công bố trước khi cho mượn |
| `remaining` | `{units, unit_name, eta_seconds_low, eta_seconds_high}` | không | ETA hiện `unknown`, không thay bằng số tự khai "sắp xong" |
| `pressure` | `{cpu_psi, mem_psi, io_psi, throttled_seconds}` khi đo | không | Ghi `unknown`, không suy từ loadavg |
| `confidence` | `high` \| `medium` \| `low` + `samples`, `age_days`, `error_ratio` | có | Mặc định `low`; 1–2 mẫu không bao giờ là `high` (đề xuất ngưỡng ở §2.6) |
| `provenance` | `{source: "measured"\|"declared"\|"default", host_class, sha, measured_at (UTC ISO 8601), conditions}` | có | `conditions` ghi khi đo dưới quota/áp lực — mẫu đó không là mẫu độc lập |

Đổi tool, lớp input, trạng thái cache hay phần cứng đáng kể → hạ `confidence` hoặc vô hiệu hồ sơ. Hồ sơ không thay
receipt chứng minh đầu vào (ngoài phạm vi, RM2-08). Hồ sơ và telemetry **không** chứa bí mật hay toàn bộ biến môi
trường; giá trị chuỗi đi qua `redact()` như sổ lát ([SPEC-slice-ledger](SPEC-slice-ledger.md) §2.2).

### 2.3 Ngân sách và hai chế độ
- **C** = CPU hiệu dụng của domain = min(affinity/cpuset, quota cgroup hiện tại và mọi cgroup cha đã xác minh); giữ
  phân số. Không lấy số CPU host làm ngân sách container.
- **B_CPU** = ngân sách CPU chung của domain; **B_RAM** = dung lượng RAM quản lý của cùng epoch (mẫu số công bằng).
- **RAM cho việc mới** (nghiên cứu §6.4): `H = min(MemAvailable, headroom cgroup hiện tại và các cha có giới hạn)`;
  `U = Σ max(0, reservation_i − usage_đo_i)` chỉ khi số đo per-job mới, cùng phạm vi; chưa có số đo thì giữ cách trừ
  bảo thủ hiện hành của ADR-0113. `RAM_for_new = max(0, H − RAM_reserve − U)`. Không đủ `mem_fixed + 1 worker` → chờ
  hoặc báo không khả thi; **không** `max(1, …)` để ép chạy.

| C | Chế độ | Hợp đồng |
|---|---|---|
| 0 < C ≤ 4 | `serialized_full` | Đúng **một chuỗi nặng** hoạt động trong domain; chuỗi đó được dùng đủ C (1/2/3/4 hoặc 0,5/1,5/2,5/3,5) và RAM tới headroom an toàn. Không share 2/3, không reserve CPU cố định, PR-head không tạo slot thêm. Lệnh điều khiển/status/huỷ nhẹ vẫn chạy. |
| C > 4 | `fair_shared` | Chia theo phiên có việc READY: `cpu_target_i = min(cpu_useful_i, λ × weight_i)`, chọn λ để dùng hết B_CPU mà nhu cầu hợp lệ dùng được; weight mặc định 1. Khi RAM ràng buộc, nâng dần phiên có `dominant_share_i = max(cpu_i/B_CPU, mem_i/B_RAM)/weight_i` thấp nhất, mỗi bước vừa cả CPU lẫn RAM. Phần vượt phần công bằng là **phần mượn**, trả ở checkpoint khi nhu cầu đổi. |

**D-683 (chủ dự án 2026-12-01): máy dưới 6 CPU không điều phối** (tắt khay/chia CPU, chạy như thường); hàng `serialized_full` ở trên chỉ còn là thiết kế tham khảo, chưa triển khai ở T-5242 cho tới khi đổi D-683.

Chuyển C = 4 ↔ 5 (quota đổi lúc nhiều chuỗi sống): dừng admission mới, trạng thái `TRANSITION_DRAIN`, không ghi "đã tuần
tự" khi thực tế còn hơn một chuỗi nặng. Trần của profile máy (vd C − 2) chỉ áp cho B_CPU, không cho riêng phiên đầu.

**Phép tính chính sách (không phải số đo)**, giả định phiên ngang quyền, RAM đủ, hồ sơ hợp lệ:

| B_CPU | Nhu cầu hữu ích | Phân bổ đề xuất |
|---|---|---|
| 20 | A ≥ 10, B ≥ 10 | 10 / 10 |
| 18 (máy giữ 2) | A ≥ 9, B ≥ 9 | 9 / 9 — không cấp 18 cho A rồi để B nhận phần sót |
| 20 | A = 2, B ≥ 18 | 2 / 18 |
| 20 | chỉ A READY, dùng được 20 | 20, trong đó phần trên 10 là mượn, trả khi B READY |
| 20 | A bão hoà ở 6, B ở 8 | 6 / 8, còn 6 cho việc khác đủ điều kiện; không tạo worker vô ích |
| 12 | ba phiên tương tự | 4 / 4 / 4 |
| 18 CPU / 18 GiB | A: 1 CPU + 0,5 GiB/worker; B: 1 CPU + 2 GiB/worker | 12 / 6 worker (dominant share 2/3 mỗi bên); 9 / 9 cần 22,5 GiB nên không khả thi |

### 2.4 Danh mục đường chạy
Lớp (nghiên cứu §5.3, là chính sách đề xuất): **H** đăng ký bắt buộc trước khi chạy · **C** đi đường nhẹ khi hợp đồng
tool/scope/hồ sơ chứng minh giới hạn nhỏ, thiếu bằng chứng → H · **L** thao tác điều khiển hữu hạn, child nặng phải tự
xin. Cột "Kiểm" ghi trạng thái **ngày 2026-11-30 trên `origin/main` `c63c38c0`** bằng grep, không chép từ nghiên cứu.

| Đường chạy | Launcher | Domain | Lớp | Adapter worker | Service ngoài cây | Kiểm |
|---|---|---|---|---|---|---|
| `dev-task.sh gate/gate-fast/gate-par/test/test-shard/test-combine/test-weights/lint/typecheck/build/e2e` | `cpu_share_wrap` → `xt_cpu_share.py run` (dev-task.sh dòng 93–98) | WSL user | H | `XT_JOBS` → `xargs -P` của `test` và `test_fast` (xt.yaml dòng 16, 41) | không | **Đã kiểm trên mã** |
| Bỏ bọc khi `XT_CPU_SHARE_ID` có sẵn, `XT_CPU_SHARE=off`, hoặc `CI` khác rỗng/`false`/`0` | `cpu_share_wrap`; `off()` trong `xt_cpu_share.py` | — | — | — | — | **Đã kiểm trên mã** (biến môi trường là tín hiệu phối hợp, chưa xác minh chủ) |
| `dev-task.sh setup` (`pip install --require-hashes`, xt.yaml dòng 20) | dev-task.sh, không qua khay | WSL user | H khi cache lạnh, C khi ấm | không | không | **Đã kiểm trên mã**: không nằm trong danh sách bọc |
| `dev-task.sh bootstrap` (`uv python install`, `venv`, `pip install`) | dev-task.sh, không qua khay | WSL user | H | không | không | **Đã kiểm trên mã**: không nằm trong danh sách bọc |
| `run_gate_shell` (`bash -o pipefail -c`, `start_new_session`) — gọi từ `loop record`, Gate PLAN, release/stage | `xt.py` (hàm `run_gate_shell`, 7 chỗ gọi) | WSL user | H (lệnh tuỳ ý chưa chứng minh giới hạn) | không | có thể (app server `setsid`) | **Đã kiểm trên mã**: `xt.py` không tham chiếu `xt_cpu_share`/`XT_JOBS`; Gate gọi `dev-task.sh` thì được bọc gián tiếp, lệnh khác thì không |
| `xt.py mutate-guard` | `ThreadPoolExecutor(max_workers=args.jobs)`, `--jobs` mặc định `os.cpu_count()` | WSL user | H (`--list` là L) | không nhận `XT_JOBS` | không | **Đã kiểm trên mã** |
| `xt.py test-weights` gọi trực tiếp | `measure_test_weights` → `subprocess.Popen` tuần tự | WSL user | H, tuần tự có chủ đích (đo hợp lệ) | không | không | **Đã kiểm trên mã**: chỉ đường `dev-task.sh test-weights` được bọc |
| `xt.py perf field-export` | `xt_field.export` → `subprocess.run` | WSL user | C (chưa đo) | không | không | **Đã kiểm trên mã**: không qua khay |
| `xt.py perf sample/trial` | `_perf_sample_cmd` / `_perf_trial_cmd` | WSL user | H (thí nghiệm) | không | không | Đã kiểm: không qua khay; cách gọi workload bên trong **chưa kiểm** chi tiết |
| `xt.py autonomy-bench` | `xt.py` | WSL user | C (duyệt corpus fixture) | không | không | Chưa kiểm hồ sơ; có trong `xt.py` |
| `build` của core | xt.yaml `build: python3 scripts/xt.py stats` | WSL user | L/C — thống kê metadata, không biên dịch | không | không | **Đã kiểm trên mã**: không áp hồ sơ biên dịch |
| `git commit` (hook gọi `gate-fast`, `commit_gate: fast` ở xt.yaml) | hook → dev-task.sh | WSL user | L, phần gate là H | qua `gate-fast` | không | **Đã kiểm trên mã** (`commit_gate`); hook chưa đọc trong SPEC này |
| Pack/install/upgrade core | `scripts/install.py`, `scripts/xt_pack.py` | WSL user | C | không | không | Chưa kiểm (ngoài bốn tệp đã grep) |
| Pack web-api-ts (Vitest), pack preview/Docker Compose | lệnh của pack | WSL user / daemon Docker | H | Vitest chưa nhận `XT_JOBS` (theo nghiên cứu) | có (builder, container) | Chưa kiểm |
| App serve, DB, watch, daemon | lệnh dự án đích | WSL user / service | C (RAM thường trú tính riêng) | không | có | Chưa kiểm |
| `loop run`, chờ CI/merge (`pr next`, `merge-watch`) | `xt.py` | client WSL; compute ở remote | L tại client | — | — | Chưa kiểm hồ sơ |
| CI hosted | runner GitHub, mỗi job một VM | runner riêng | H ở runner | shard có trọng số | — | Đã kiểm: khay tự tắt khi `CI` (xem dòng 2); runner dùng chung tự host chưa có hợp đồng |

`T-5243` biến bảng này thành manifest máy đọc; dòng "chưa kiểm" phải được kiểm hoặc công bố là ranh giới không quản lý.
Bảng trên là ảnh chụp ngày 2026-11-30. Trạng thái hiện hành là nguồn máy đọc `python3 scripts/xt_cpu_share.py paths`
(`xt_resource_registry.PATHS`): mỗi dòng ghi `managed` (qua khay, có test) hoặc `boundary` (ranh giới công bố, kèm lý
do). Từ T-5243 lát đầu, `setup`/`bootstrap` chỉ vào khay khi bật adapter (`XT_CPU_POLICY=fair` hoặc
`XT_RESOURCE_MANIFEST`). Từ T-5245, cùng điều kiện đó áp cho `run_gate_shell`, `perf field-export` (`run --same-group`),
`mutate-guard`, `test-weights` gọi thẳng và `perf sample`/`trial` (lease của chính xt.py).

### 2.5 Bất biến (vi phạm = lỗi, không phải nhiễu)
1. **Không cấp lại RAM còn sống**: chỉ ghi giảm cam kết RAM sau khi worker/service đã thật sự giảm hoặc kết thúc; TTL hết
   hạn kích xác minh, không tự cấp lại; orphan chưa rõ → quarantine reservation.
2. **Child không mua thêm suất**: mọi nhánh, child, native thread pool, service con nằm trong envelope của parent; mở thêm
   chuỗi trong cùng phiên không tạo phần công bằng mới.
3. **Sổ hỏng không thành sổ trống**: JSON hỏng, ghi dở, `schema`/`domain`/`boot` lạ, symlink hay quyền sai → dừng
   admission và chẩn đoán; không diễn giải là "không ai giữ gì".
4. **Biến môi trường không là hàng rào bảo mật**: `XT_CPU_SHARE_ID`, `XT_JOBS`, `CI` là tín hiệu phối hợp; child kế thừa
   phải được kiểm parent/domain/owner/epoch; `session_id` không chống người cố ý khai nhiều phiên.
5. **Telemetry không ghi bí mật**: không ghi biến môi trường đầy đủ, token, argv chứa khoá; chuỗi đi qua `redact()`.
6. Không biến thiếu RAM, shard thiếu, timeout hay tác vụ chưa chạy thành pass; giữ nguyên mã thoát/signal hiện hành.
7. `serialized_full`: không bao giờ có hai chủ chuỗi nặng cùng lúc; `fair_shared`: phần mượn không thành quyền giữ vô hạn.
8. Chỉ tăng grant bên nhận sau khi giảm phía nhả đã có hiệu lực (ack) hoặc backend chia CPU đã xác nhận.
9. Không sleep/đo/chờ workload trong `flock`; một authority quyết định mỗi epoch.
10. Không mã cứng 14 CPU hay 20 GB vào dự án nào; dùng discovery và profile máy.

### 2.6 Mục tiêu và ngưỡng chấp nhận — ĐÓNG BĂNG trước khi `T-5241` đo
Định nghĩa (đo theo cùng arrival trace, cùng tập test, toolchain, coverage): **makespan** = lúc chuỗi cuối xong − lúc
yêu cầu đầu tiên; **turnaround** của chuỗi = lúc xong − lúc yêu cầu (gồm hàng chờ); **chờ lâu nhất** = max qua mọi chuỗi
của (lúc có grant applied ≥ `cpu_min` và RAM tối thiểu − lúc READY). Mốc so sánh: A1 (policy hiện hành trên RAM đã xác
minh, nghiên cứu §14.1). Cột cuối để người duyệt sửa **trước** khi đo; sau khi đo, đổi ngưỡng là kết quả không hợp lệ.

| Chỉ tiêu | Ngưỡng đề xuất (chưa đo) | Người duyệt sửa |
|---|---|---|
| RAM cam kết vượt ngân sách; hai chủ nặng khi C ≤ 4; thu hồi lease khi workload còn sống; xanh giả/mất test | 0 lần trên toàn ma trận | |
| Makespan, ca tranh chấp 2 phiên và 4 phiên trên máy lớn | Cải thiện ≥ 15 % so A1, và khoảng tin cậy 95 % (bootstrap) của chênh lệch không chứa 0 | |
| Turnaround mean / p95 mỗi chuỗi | Mean không xấu hơn A1; p95 không tăng quá 10 % | |
| Chờ lâu nhất | ≤ 1,25 × A1 trên cùng ca; và ≤ 120 giây trong ca solo → hai phiên khi adapter có checkpoint `batch` | |
| Throughput toàn nhóm (đơn vị việc/giờ) | Không giảm quá 5 % so A1 | |
| Một phiên, một gate (không tranh chấp) | Overhead ≤ max(3 %, 0,5 giây) trên trung vị wall time | |
| Máy C ≤ 4 (`serialized_full` so A0/A1 ở cùng C) | Không chậm hơn; chưa hứa nhanh hơn | |
| Thời gian giữ khoá (sau `T-5238`) | p95 ≤ 50 ms; không có lần giữ khoá ≥ 0,5 giây (khoảng lấy mẫu hiện hành) | |
| Đánh thức → nhận (sau `T-5238`) | p95 ≤ 1 giây khi có lease trả, thay vì backoff tới 30 giây | |
| Chia lại target → applied | ≤ `seconds_to_checkpoint` đã công bố + 5 giây | |
| Áp lực RAM | 0 OOM, không tăng swap-in so A1 trên workload nghiệm thu | |
| Độ tin cậy hồ sơ | `high` cần ≥ 5 mẫu, tuổi ≤ 14 ngày, sai số dự báo ≤ 20 %; dưới đó `medium`/`low` | |
| Cỡ mẫu | Full test: ≥ 5 lượt sàng lọc, xác nhận trên lượt/workload riêng; gate ngắn: ≥ 30 mẫu/ca; xen kẽ ABBA | |

Không kết luận chỉ từ CPU bận hơn. Lợi ích nằm trong nhiễu → giữ opt-in.

## 3. Ca biên (Given/When/Then)
- (T-5238) Given hai requester cùng gọi `attempt`, When `measure` chậm 0,5 giây, Then việc lấy mẫu xảy ra ngoài `flock`,
  thời gian giữ khoá không gồm 0,5 giây đó.
- (T-5238) Given mẫu CPU lấy ngoài khoá, When trong khoá thấy `epoch`/số lease đã đổi từ lúc lấy mẫu, Then tính lại ngân
  sách trên trạng thái mới (hoặc lấy mẫu lại), không cấp theo số cũ.
- (T-5238) Given hai requester đồng thời và ngân sách chỉ đủ một, Then đúng một nhận, người kia vào hàng chờ; tổng CPU cấp
  không vượt usable.
- (T-5238) Given waiter đang ngủ, When một lease được trả, Then waiter được đánh thức (đồng hồ giả) trước khi hết khoảng
  backoff, không chờ tới 30 giây.
- (T-5238) Given waiter bị huỷ (SIGINT), Then bản ghi chờ bị dọn và không chặn người kế.
- (T-5238) Given `measure` ném lỗi, Then giữ hành vi cũ (đường lùi), không cấp vượt và không treo.
- (T-5239) Given sổ có dòng JSON hỏng hoặc `schema` lạ, When client xin lease, Then dừng admission kèm chẩn đoán, không coi
  sổ trống.
- (T-5239) Given client cũ khởi chạy sau khi domain chuyển `epoch`, When nó ghi lease, Then bị từ chối có lý do.
- (T-5239) Given `XT_CPU_SHARE_ID` đặt tay trỏ lease không thuộc tổ tiên của tiến trình, Then không được bỏ qua wrapper,
  phải xin như root mới hoặc bị từ chối.
- (T-5239) Given supervisor bị SIGKILL còn hậu duệ chạy (`setsid`), Then reservation giữ nguyên tới khi xác minh hết hậu
  duệ; trạng thái `RECOVERY_REQUIRED`, không cấp lại.
- (T-5239) Given PID trùng sau khởi động lại (khác `boot`), Then lease cũ không được coi là còn sống.
- (T-5239) Given một phiên mở ba chuỗi đồng thời, Then cả ba dùng chung phần của phiên, không thành ba suất.
- (T-5240) Given B_CPU = 20, hai phiên `cpu_useful` ≥ 10, RAM đủ, Then hàm chính sách trả 10/10 kèm mã lý do.
- (T-5240) Given B_CPU = 18, hai phiên như trên, Then 9/9.
- (T-5240) Given A `cpu_useful` = 2, B ≥ 18, B_CPU = 20, Then 2/18.
- (T-5240) Given pool 18 CPU / 18 GiB, A 1 CPU + 0,5 GiB/worker, B 1 CPU + 2 GiB/worker, Then 12/6 worker, không trả 9/9.
- (T-5240) Given `mem_per_worker_mib` = `unknown` và không có cận bảo thủ, Then không cấp, mã lý do "cần hồ sơ", không coi
  RAM vô hạn.
- (T-5240) Given chế độ quản lý bật và `XT_RESOURCE_RAM_PER_WORKER` = `abc`, Then lỗi cấu hình, không âm thầm tắt kiểm RAM.
- (T-5240) Given C = 3,5, Then `serialized_full` với entitlement 3,5 giữ phân số, không làm tròn xuống 3.
- (T-5240) Given hồ sơ chỉ 2 mẫu, Then `confidence` không phải `high`, chính sách dùng biên bảo thủ.
- (T-5240) Given job RAM lớn chờ quá ngưỡng aging, When job nhỏ tới liên tục, Then dừng backfill có thể trì hoãn việc giải
  phóng RAM cho job lớn; job vượt tổng capacity báo không khả thi.
- (T-5241) Given đo baseline trên 6 CPU và máy lớn (D-680 bỏ 1/2/3, D-682 đặt mức thấp nhất là 6; chủ dự án 2026-12-01), Then manifest ghi `schema`, SHA, host, toolchain, công thức và grant applied
  thật; số không quan sát được ghi `unknown`.
- (T-5241) Given lượt có chờ mạng trong setup, Then thời gian chờ mạng tách riêng khỏi compute.
- (Ngừng dùng — D-683: máy dưới 6 CPU không điều phối; chỉ còn thiết kế tham khảo, không phải ca nghiệm thu T-5242) Given
  C = 4 và hai phiên có chuỗi nặng READY, Then đúng một chuỗi chạy với entitlement 4; chuỗi kia QUEUED.
- (Ngừng dùng — D-683, như trên) Given C = 4 và PR-head tới khi một chuỗi đang chạy, Then không mở slot thứ hai.
- (T-5242) Given A chạy một mình dùng 20 trên B_CPU = 20, When B READY nhu cầu ≥ 10, Then target 10/10; A trả phần mượn ở
  checkpoint kế; applied của B chỉ tăng sau ack giảm của A. Cổng tải đóng khi B xin cũng vậy: target A vẫn hạ về 10,
  B chỉ chưa được cấp (ADR-0121 mục 4).
- (Ngừng dùng — D-683, như trên) Given C đổi từ 5 xuống 4 khi hai chuỗi đang sống, Then `TRANSITION_DRAIN`, không nhận chuỗi mới, không ghi
  "tuần tự" khi còn hai chuỗi.
- (T-5242) Given phiên có weight ưu tiên cao gửi việc liên tục, Then phiên thường vẫn được phục vụ trong ngưỡng chờ lâu
  nhất §2.6.
- (T-5242) Given mặc định chưa đổi, Then không đặt cờ opt-in thì hành vi bằng baseline.
- (T-5243) Given `dev-task.sh setup` với cache lạnh, Then đăng ký lease trước khi `pip install` chạy.
- (T-5243) Given `gate-par` chạy lint, typecheck, test song song, Then tổng sublease không vượt lease cha.
- (T-5243) Given `run_gate_shell` chạy lệnh tuỳ ý không có hồ sơ, Then lệnh đi lớp H, capability "chưa biết" được công
  bố, không tự chèn cờ worker; mã thoát và guard (126) giữ nguyên.
- (T-5243) Given `mutate-guard` không có `--list`, Then số luồng lấy theo grant, không theo `os.cpu_count()`.
- (T-5243) Given `build` = `xt.py stats`, Then không áp hồ sơ biên dịch.
- (T-5244) Given kết quả benchmark trong khoảng nhiễu của ngưỡng §2.6, Then giữ opt-in, ghi quyết định.
- (T-5244) Given hai fixture đích cùng domain và một runner CI hosted, Then hai fixture chung một khay, runner không vào hàng
  của WSL.

## 4. Không làm
- Không đổi mặc định cấp phát (share 2/3, reserve, slots, cổng tải 85/70) trước khi `T-5244` có số theo §2.6.
- Không dựng daemon thường trực chỉ để giữ sổ; authority mỗi epoch là khoá + trạng thái, xét lại sau khi đo độ phức tạp.
- Không cam kết tỉ lệ tăng tốc nào; 15 %/5 % ở §2.6 là ngưỡng nghiệm thu, không phải dự báo.
- Không backend OS (cgroup, Job Object) — RM2-10; không receipt snapshot — RM2-08; không batching/weights — RM2-09.
- Không mã cứng 14/20 vào khung; không sửa `.wslconfig` của máy (việc chủ dự án, `T-5241`); không mở PR nâng repo đích
  (D-610).
- Không kill test, freeze tiến trình giữ khoá hay hạ memory limit làm cách chia lại thông thường.

## 5. Kiểm
- `T-5237` (SPEC này): `test -s docs/specs/SPEC-resource-budget.md && python3 scripts/check-links.py && python3 scripts/xt.py validate`.
- `T-5238`: `python3 -m unittest tests.test_cpu_share tests.test_docs_budget` phủ các ca (T-5238) ở §3 bằng đồng hồ giả.
- `T-5239`: `python3 -m unittest tests.test_cpu_share tests.test_resource_registry tests.test_install tests.test_pack
  tests.test_docs_budget` phủ ca (T-5239), gồm SIGKILL/`setsid` và client cũ sau epoch.
- `T-5240`: `python3 -m unittest tests.test_resource_policy tests.test_docs_budget`; mọi bảng §2.3 là ca test của hàm thuần.
- `T-5241`: `python3 -m unittest tests.test_resource_baseline && python3 scripts/xt.py validate`; dữ liệu thô ở `research/`.
- `T-5242`: `python3 -m unittest tests.test_cpu_share tests.test_resource_policy tests.test_docs_budget` + ADR mới nối tiếp
  D-630/D-633/D-636.
- `T-5243`: `python3 -m unittest tests.test_cpu_share tests.test_commit_gate tests.test_docs_budget`; mọi dòng §2.4 có
  trạng thái "đã kiểm" hoặc ranh giới công bố.
- `T-5244`: `python3 -m unittest tests.test_install tests.test_pack tests.test_resource_baseline && python3 scripts/xt.py
  validate`; báo cáo so từng ngưỡng §2.6, kèm dữ liệu gốc.

## 6. Câu hỏi mở (phiên chính quyết, ghi D-NNN; SPEC không tự chọn)
1. **Nguồn `session_id`.** (a) launcher sinh và ghi ở thư mục khay theo phiên agent; (b) lấy định danh phiên của
   harness agent. (a) chạy cả ngoài agent nhưng cần gắn lại khi phiên tiếp tục; (b) không có với CLI trực tiếp. Ảnh
   hưởng `T-5239`, `T-5243`.
2. **Đơn vị công bằng.** (a) phiên (như SPEC); (b) thêm cấp principal (người/dự án) trên phiên. (b) chống khai nhiều
   phiên nhưng tăng phạm vi `T-5240`.
3. **B_CPU trên máy lớn.** (a) C − 2 như baseline 14 → 12; (b) C, giữ độ phản hồi bằng ưu tiên lệnh nhẹ. Ảnh hưởng ví
   dụ 18/20 ở `T-5242` và số đo `T-5244`.
4. **RAM_reserve mặc định.** (a) 512 MiB hiện hành; (b) 2 GiB trên máy tham chiếu; (c) tỉ lệ của H. Ảnh hưởng `T-5240`,
   `T-5241`.
5. **Nơi lưu hồ sơ.** (a) thư mục khay theo user (chung domain, nhiều repo); (b) `.autopilot/` theo checkout (guard chặn
   ghi tay, không chia giữa repo). Ảnh hưởng `T-5239`, `T-5240`.
6. **Runner CI tự host dùng chung máy.** (a) giữ khay tắt khi `CI` như hiện tại; (b) bật khi có khai báo runner chung.
   Ảnh hưởng `T-5243`, `T-5244`.
7. **Ranh giới C = 4 với quota dao động.** (a) chuyển ngay khi C vượt 4; (b) có trễ (hysteresis) và thời gian giữ. Ảnh
   hưởng `T-5242`.
8. **Ngưỡng §2.6** (15 %, 10 %, 1,25 ×, 120 giây, 50 ms, 1 giây, ≥ 5 mẫu/14 ngày/20 %) — người duyệt sửa cột cuối trước
   `T-5241`; không sửa sau khi đo.
9. **Giữ dữ liệu thô benchmark** bao lâu và có đưa vào repo không (kích thước, trần `docs/`) — việc chủ dự án ở `T-5241`.
