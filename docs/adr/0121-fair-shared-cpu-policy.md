# ADR-0121: Chế độ `fair_shared` opt-in cho khay CPU (chia công bằng có mượn)

- **Trạng thái:** Đã chấp nhận ngày 2026-12-01 (T-5242, RM2-04; D-683). Chế độ mới là opt-in tới khi `T-5244` kết luận theo ngưỡng SPEC-resource-budget §2.6.
- **Tiếp nối:** D-630 (cổng tải), D-633 (việc đầu `ceil(2u/3)`, `slots` là trần), D-636 (`XT_CPU_SLOTS` là trần, `XT_JOBS` là cách dành chỗ); [ADR-0113](0113-resource-lease-admission.md), [ADR-0115](0115-cpu-lease-cancellation.md); [SPEC-resource-budget](../specs/SPEC-resource-budget.md) §2.3, §2.5, §3.
- **Thay một phần ADR-0113, chỉ khi bật `XT_CPU_POLICY=fair`:** phần cấp của việc (`share`: việc đầu `ceil(2·usable/3)`, việc sau phần còn lại) và việc mọi việc nhường PR đầu hàng đang chờ. Phần còn lại của ADR-0113 (lease, cổng tải, trần `slots`, suất thêm của PR đầu hàng, RAM ước lượng, `XT_JOBS` là nhu cầu tối đa) giữ nguyên ở cả hai chế độ. Không đặt cờ thì hành vi là ADR-0113 (đóng băng làm baseline đo).

## Bối cảnh

ADR-0113 cấp cho việc đầu tối đa `ceil(2·usable/3)` CPU và không lấy lại phần đó khi việc khác tới (D-633, D-636 chọn giữ để không đổi hành vi đã đo). SPEC-resource-budget §2.3 đề xuất `fair_shared`: chia theo phiên đang có việc, phần vượt phần công bằng là phần mượn, trả khi nhu cầu đổi. D-683 (chủ dự án, 2026-12-01): máy dưới 6 CPU không điều phối; nhánh `serialized_full` (C ≤ 4) và chuyển C = 4 ↔ 5 qua `TRANSITION_DRAIN` ra khỏi phạm vi T-5242. Sổ khay giao thức 2 (T-5239) đã có target/applied/pending và `update`/`ack`; hàm chính sách thuần (T-5240) đã có `water_fill`.

## Quyết định

`XT_CPU_POLICY`: rỗng hoặc `baseline` = ADR-0113 (mặc định); `fair` = chế độ dưới đây; giá trị khác là lỗi cấu hình (`run` dừng mã 2, `jobs` trả `1`), không âm thầm chọn chính sách.

1. **D-683:** với `fair`, máy có dưới `MANAGED_MIN_CPU` = 6 CPU hiệu dụng (affinity cắt theo quota cgroup, làm tròn xuống) không điều phối: `probe` trả rỗng, `run` chạy lệnh như khay tắt, `jobs` trả giá trị dự phòng. `baseline` vẫn điều phối mọi cỡ máy như cũ.
2. **Đơn vị chia** là phiên đã khai (`XT_RESOURCE_SESSION`); lease không khai phiên là một đơn vị riêng. Nhu cầu của đơn vị = tổng `want` của các lease (`want` = `XT_JOBS` hoặc `usable` lúc xin, ghi trên lease); lease không có `want` (baseline, bản cũ) tính bằng phần đang giữ.
3. **Phần của phiên** = `xt_resource_policy.fair_split`: max-min ngang quyền theo nhu cầu trên `usable` (giữ `reserve` của ADR-0113), làm tròn xuống rồi chia phần dư từng worker. Phép tính chính sách (không phải số đo): ngân sách 20, hai nhu cầu ≥ 10 → 10/10; 18 → 9/9; nhu cầu 2 và 18 trên 20 → 2/18. Việc mới nhận `min(phần trống, phần của phiên − phần phiên đang giữ)`; một mình thì dùng cả `usable`.
4. **Phần mượn** ghi trên lease: `borrowed` = phần vượt `usable // max(2, số phiên)` (số phiên gồm phiên xin). Có ≥ 2 phiên thì là phần trên phần chia đều; chạy một mình là phần trên nửa `usable` — phần sẽ trả khi phiên thứ hai tới, công bố trước khi cho mượn (SPEC §2.2 `malleable`, bảng §2.3 "20, phần trên 10 là mượn"). Việc mới được tính vào phần chia (khay chưa đầy, không phải nhường PR đầu hàng) mà nhận ít hơn phần của mình thì, dưới cùng khoá, hạ target của lease đơn giao thức 2 đang chạy của phiên khác về phần của chúng bằng `reg.propose` (một epoch cho cả lượt). Phần trả vẫn bị trừ tới khi workload `ack` hoặc lệnh kết thúc (`reg.reserve`, SPEC §2.5 mục 8): việc mới chỉ tăng sau khi phía nhả đã giảm. Sau `ack`, lease giữ `jobs` CPU đầu danh sách của nó, phần sau cấp lại được. Không hạ lease giao thức 1, lease `RECOVERY_REQUIRED`, lease `applied`/`target` sai kiểu, hay phiên có nhiều lease (chưa có quy tắc chia trong phiên). **Cổng tải đóng vẫn hạ target** (chỉ hạ, không cấp thêm): áp lực CPU cao không được biến phần mượn thành quyền giữ (SPEC §2.5 mục 7; ca §3 "A dùng 20, B READY → target 10/10"); bản đầu chỉ hạ khi cổng mở nên dưới tải A giữ 20 vô hạn (review #983). Khay đầy hay phải nhường PR đầu hàng thì không hạ: việc xin chưa được tính vào phần chia.
5. **Ưu tiên có chặn:** việc khác chỉ nhường PR đầu hàng đang chờ khi phiên của PR đó đang giữ dưới `usable // số phiên` (phiên đang giữ, phiên của PR đầu hàng và người xin). PR đầu hàng vẫn bỏ qua cổng tải và có suất thêm như ADR-0113, nhưng phần CPU của nó là phần của phiên như mọi phiên — không độc chiếm.

## Hệ quả và giới hạn

- Chưa có workload nào `ack` (adapter co giãn là T-5243): thực tế phần mượn trả khi lệnh của phiên mượn kết thúc (`malleable: none` của SPEC §2.2); việc mới chờ tới lúc đó hoặc nhận phần trống. Thời gian chờ này là thứ T-5244 phải đo so với baseline; không hứa nhanh hơn.
- Việc nhận một phần (phần trống < phần của phiên) không tự nở thêm khi phía kia trả; lần xin sau của phiên mới nhận đủ.
- **Nợ cho T-5243 — nâng lại target:** target đã hạ không tự nâng khi phiên kia bỏ đi (hết hạn chờ, huỷ, xong); nay dễ gặp hơn vì việc bị cổng tải chặn cũng hạ target. Chưa gây hại khi chưa workload nào `ack` (phía nhả vẫn chạy đủ `jobs`); adapter co giãn T-5243 phải có đường nâng (`reg.propose` target cao hơn khi phần trống cho phép, qua kiểm ngân sách của `transact`) trước khi ack thật.
- **Nợ cho T-5243 — affinity sau ack:** sổ chỉ tính `jobs` CPU đầu danh sách của lease đã ack, nhưng affinity của tiến trình nhả vẫn là cả danh sách cũ; ghim lại affinity khi áp target mới là việc của adapter, không phải của khay.
- **Cập nhật 2026-12-01 (T-5243, lát đầu):** đã trả nợ ack, nâng lại target và ghim affinity bằng `xt_cpu_share.py checkpoint` ở ranh giới task của `dev-task.sh`. Chỉ lệnh của lease (con trực tiếp của chủ) được ack; khi nâng lại target không xét cổng tải. Khi `fair` bật, mục đầu ("chưa có workload nào `ack`") không còn đúng với `gate`/`gate-fast`. Còn lại cho lát 2: `run_gate_shell`, `mutate-guard`, `test-weights` gọi thẳng, `perf field-export`, chế độ `run --same-group`; danh mục `xt_cpu_share.py paths` ghi chúng là `boundary`.
- **Cập nhật 2026-12-01 (T-5245, lát 2):** các đường chạy trên qua khay khi bật adapter (opt-in như D-688): `run_gate_shell`/`perf field-export` qua `run --same-group`, `mutate-guard`/`test-weights`/`perf sample`/`trial` giữ lease cho chính xt.py; danh mục ghi `managed (opt-in)`.
- CI máy nhỏ (< 6 CPU) phủ đường có điều phối bằng launcher giả lập probe (số CPU, áp lực) trong `FairConcurrencyTest`; ca trên probe thật chỉ điều phối ở máy ≥ 6 CPU.
- `slots` vẫn là trần số việc: máy 6–7 CPU có `slots` = 1, nên phiên thứ hai chờ khay chứ không chia, trừ khi đặt `XT_CPU_SLOTS`.
- Chế độ là thiết lập theo tiến trình: mọi client của cùng khay nên đặt cùng giá trị. Client `baseline` bỏ qua `want`/`pending` và không hạ ai; client `fair` coi lease baseline là nhu cầu bằng phần đang giữ.
- Phần RAM (dominant share) của `allocate` chưa nối; RAM vẫn theo ước lượng `XT_RESOURCE_RAM_PER_WORKER` của ADR-0113. `serialized_full`/`transition_drain` của `xt_resource_policy` chỉ còn là thiết kế tham khảo (D-683).
- `baseline` không phụ thuộc `xt_resource_policy.py` (chỉ nạp khi bật `fair`).

## Đường lùi

Bỏ đặt `XT_CPU_POLICY` (hoặc đặt `baseline`) trả về ADR-0113 ngay, không cần sửa sổ: lease có `want`/`pending` vẫn đọc được. Gỡ chế độ: hoàn tác lát T-5242.
