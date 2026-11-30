# X-Templates — Kế hoạch tối ưu CPU, RAM và luồng commit

**Ngày nghiên cứu:** 30/11/2026, múi giờ Việt Nam.\
**Phạm vi:** X-Templates Core, cơ chế phân phối tới dự án đích, nhiều phiên trên cùng miền tài nguyên; ưu tiên Linux/WSL2.\
**Snapshot mã nguồn:** main tại **70ac74db6a2dbc875d67d4d5792af10854cf94db**.\
**Trạng thái:** tài liệu nghiên cứu và kế hoạch đề xuất để review; chưa triển khai mã sản phẩm, thay cấu hình Windows/WSL hoặc cập nhật PLAN chính thức.\
**Yêu cầu của chủ dự án:** một lượt commit được sử dụng ngân sách CPU lớn; RAM động có trần 20 GB; CPU và RAM cùng ràng buộc, điều kiện nào đạt trước quyết định mức cấp phát.

## 1. Quyết định kiến trúc đề xuất

Nâng cấp bộ điều phối **scripts/xt_cpu_share.py hiện có** thành cơ chế cấp CPU/RAM theo tác vụ và theo pha, với **tối đa một chủ sở hữu lượt CPU cao trong mỗi miền tài nguyên**. Lượt commit nhận tối đa phần CPU còn được phép và RAM thực sự còn dùng được. Các tác vụ khác tiếp tục công việc nhẹ hoặc sử dụng phần ngân sách chưa được cấp khi không làm trì hoãn công việc ưu tiên.

Trần tài nguyên là giới hạn tối đa. Số worker vận hành được chọn từ phép đo hiệu quả, có thể thấp hơn trần. Với cấu hình tham chiếu 14 CPU logic, phần dự phòng 2 CPU cho phép trần 12 CPU tương đương; RAM WSL2 tối đa 20 GB là trần của toàn máy ảo.

Thứ tự ưu tiên đầu tư:

1. Đo hiện trạng và làm rõ mức bảo đảm CPU/RAM.
2. Sửa đường cấp phát đang giữ khóa khi lấy mẫu CPU và độ trễ đánh thức hàng chờ.
3. Hoàn thiện RAM admission, vòng đời lease và tương thích phiên bản.
4. Thêm một lượt commit dùng ngân sách lớn, cấp phát theo pha và kiểm soát ngân sách con.
5. Giảm kiểm tra trùng khi chứng minh được cùng đầu vào; cải thiện test weights và batching có kiểm chứng.
6. Mở rộng cưỡng chế bằng hệ điều hành và fairness nâng cao khi số đo cho thấy cần thiết.

Không cần dựng lại registry, test selector, shard engine, hệ thống merge hay một daemon bắt buộc. T-5082, T-5069 và T-5072 đã có triển khai tại snapshot được kiểm tra. [R01][R02][R03]

### 1.1. Điều chỉnh so với đề xuất ban đầu

| Đề xuất ban đầu | Phương án sau nghiên cứu |
|---|---|
| Một phiên giữ tài nguyên lớn từ đầu tới cuối commit | Một chủ lượt CPU cao; cấp và trả CPU/RAM theo pha hoặc batch có ranh giới an toàn |
| Số worker bằng maxcore − 2 hoặc 90% CPU | Đây là trần; chọn worker theo CPU, RAM, số việc hữu ích và đường cong hiệu năng |
| Tăng RAM WSL lên 20 GB là đủ | Cần đồng thời bật và hiệu chỉnh RAM admission trong manager |
| Chỉ đếm phiên đang chạy | Đếm lease thực sự, ngân sách con và cây tiến trình còn sống |
| Đợi bằng vòng lặp backoff dài | Hàng đợi có thứ tự, đánh thức khi tài nguyên được trả và kiểm tra lại nguyên tử |
| Tăng CPU để commit nhanh hơn | Đo queue, startup/import, test, I/O và phần trùng lặp; tối ưu đúng phần chi phối |

Đây là lựa chọn kỹ thuật đề xuất. Việc bật mặc định phụ thuộc vào benchmark và nghiệm thu, không có tỷ lệ tăng tốc được cam kết trước.

## 2. Hiện trạng đã xác minh

### 2.1. Mốc và nguồn

Đã đọc mã nguồn và tài liệu tại cùng commit 70ac74db. Commit này có thời điểm 30/11/2026, 12:02:11 giờ Việt Nam. PR #954 đã merge ngày 30/11/2026 lúc 11:43:18 giờ Việt Nam; trạng thái nháp còn trong mô tả PR là nội dung cũ. Kế hoạch không tiếp tục coi #954 là PR đang nháp. [R00][R15]

**Đối chiếu trước khi trình PR:** main đã tiến tới `01b1e30e2ca7f55a348080c3f241cff8b8f4cde1` qua [PR #956](https://github.com/www-donghanhcungban-org/X-Templates/pull/956), tại 12:31:43 ngày 30/11/2026, giờ Việt Nam. [Delta so với snapshot nghiên cứu](https://github.com/www-donghanhcungban-org/X-Templates/compare/70ac74db6a2dbc875d67d4d5792af10854cf94db...01b1e30e2ca7f55a348080c3f241cff8b8f4cde1) bổ sung module và kiểm thử sổ lát, cùng danh sách phân phối/typecheck và trọng số shard; không đổi bộ điều phối CPU/RAM, runner hoặc các hook được phân tích. Benchmark triển khai phải ghim lại revision và tập test mới.

Tài liệu tham chiếu ngày 27/11/2026 ghi host 32 GB RAM, WSL2 14 CPU logic / 12 GB RAM. Chỉ đạo mới thay trần RAM mong muốn bằng 20 GB. Cấu hình đang chạy trên laptop chưa được đọc trực tiếp trong nghiên cứu này.

### 2.2. Những phần đã triển khai

| Thành phần | Hiện trạng tại snapshot | Hệ quả cho kế hoạch |
|---|---|---|
| T-5082, xt_cpu_share.py | Lease CPU nguyên tử, RAM ước lượng khi bật, affinity, cổng tải, ưu tiên PR đầu hàng | Mở rộng thành phần hiện hữu |
| Ngân sách CPU | 14 CPU → reserve 2, usable 12, job đầu 8, job sau tối đa 4 | Chế độ burst 12 cần thay đổi policy, không chỉ đổi biến môi trường |
| Tích hợp runner | Các đường gate, test, shard, lint, typecheck, build, E2E đi qua manager theo phạm vi hiện hữu | Kiểm parity và khoảng hở, không viết wrapper thứ hai |
| gate-par | Chia 1 worker cho lint, 1 cho typecheck, phần còn lại cho build rồi test; ngân sách nhỏ chạy tuần tự | Mở rộng hợp đồng ngân sách con cho adapter tùy chỉnh |
| Phân phối | Manager và xt_shard đã có trong installer, pack, typecheck | Mọi module mới tiếp tục cập nhật đủ ba danh sách |
| Test selection, weighted shards | Đã có test-select, LPT và trọng số; T-5069 đã tách xt_shard | Cải thiện dữ liệu và lịch local |
| Full-test coverage | Đã có thư mục tạm riêng, parallel files, combine, cleanup | Bổ sung bằng chứng đủ shard/test, không chỉ thêm thư mục tạm |
| Lint và guard | Đã gom xt.py checks và tránh một số lần hỏi guard trùng trong cùng gate | Đo phần startup còn lại trước khi tối ưu |
| CI | Có weighted shards, coverage sysmon và kiểm tương thích Python 3.13 | Không lập lại dự án bật sysmon hoặc xây shard mới |

Nguồn: runner, cấu hình core, PLAN, CI và ADR hiện hành. [R01][R02][R03][R04][R05][R06][R07]

### 2.3. Khoảng trống quyết định

**A. RAM chưa được kiểm mặc định.** Đường RAM chỉ bật khi XT_RESOURCE_RAM_PER_WORKER là số nguyên dương. Khi unset hoặc không hợp lệ, phép cấp phát không dùng kiểm tra RAM. Reserve khi bật mặc định 512 MiB. Vì vậy chỉ đặt WSL memory=20GB chưa đáp ứng yêu cầu đồng thời CPU/RAM. [R01][R05]

**B. Một slot không đồng nghĩa 12 worker.** Hàm share giới hạn lượt đầu ở ceil(2 × usable / 3). Đặt XT_CPU_SLOTS=1 và XT_JOBS=12 vẫn chỉ cấp 8 trên cấu hình 14 CPU. [R01]

**C. Lấy mẫu CPU trong khóa.** attempt giữ flock rồi gọi phép đo CPU có khoảng lấy mẫu 0,5 giây. Những phiên khác phải chờ khóa trong khoảng này. Cần đưa việc lấy mẫu ra ngoài vùng khóa, sau đó xác minh dữ liệu và tính lại ngân sách trong giao dịch. [R01]

**D. Đánh thức chậm và chưa có fairness rõ.** Backoff tăng từ 1 tới 30 giây. Khi lease vừa được trả, waiter có thể còn ngủ. Bản ghi chờ chưa có ticket FIFO, thời điểm vào hàng và aging. Cờ head hiện mang nghĩa PR đầu hàng, không phải mọi commit tương tác. [R01]

**E. RAM đang được tính bảo thủ.** Từ headroom đã phản ánh RAM đang dùng, mã trừ thêm toàn bộ reservation đang sống. ADR-0113 ghi rõ đây là cách bảo thủ vì chưa có số đo từng cây tiến trình. Cần có usage accounting tin cậy trước khi chỉ trừ phần cam kết chưa dùng. [R05]

**F. Vòng đời còn giới hạn.** ADR-0115 bảo vệ một số đường hủy trên Linux không TTY bằng process group/subreaper. SIGKILL supervisor, tiến trình đổi nhóm, TTY và hậu duệ sống sau khi leader thoát vẫn cần xử lý hoặc báo capability giới hạn. Không được thu hồi chỉ vì supervisor chết trong khi workload còn chạy. [R01][R06]

**G. Registry và context cần hợp đồng phiên bản.** Cache theo user chưa có domain/schema/boot identity đầy đủ. Biến XT_CPU_SHARE_ID hiện làm bỏ qua wrapper ở một số đường mà chưa xác minh lại owner. Đây là hợp đồng phối hợp cần làm chắc hơn; không coi biến môi trường là hàng rào bảo mật. [R01]

**H. Chỉ số áp lực đang gộp nhiều ý nghĩa.** max(CPU busy, loadavg/n, CPU PSI some) trộn mức sử dụng và mức chờ, có thể khác phạm vi tài nguyên. Ngưỡng 85/70 là chính sách admission hiện hành, không phải quota CPU. Thay chính sách cần ADR nối tiếp và số đo. [R04][S02]

### 2.4. Kiểm chứng nhỏ đã thực hiện

Gọi các hàm thuần từ đúng source được ghim, không khởi chạy workload:

~~~json
{
  "effective_cpus": 14,
  "reserve": 2,
  "usable": 12,
  "slots": 3,
  "requested_workers": 12,
  "first_grant": 8,
  "second_grant": 4,
  "ram_cost_when_unset": null
}
~~~

Probe trả exit 0. Đây là xác minh hành vi tính toán, không phải benchmark WSL, kiểm thử đầy đủ của repo hay bằng chứng tốc độ.

## 3. Các phương án đã so sánh

| Phương án | Điểm mạnh | Hạn chế | Quyết định |
|---|---|---|---|
| Giữ cơ chế 8+4 hiện tại | Đã có code, ít thay đổi | RAM opt-in, queue dài, chưa có commit burst | Giữ làm baseline và rollback |
| Tuần tự toàn bộ gate, mỗi lượt tối đa 12 | Đơn giản, dễ chống hai việc CPU nặng tranh nhau | Có thể giữ ngân sách khi đang chạy phần tuần tự hoặc chờ I/O; throughput kém với tác vụ nhỏ | Giữ làm chế độ đối chứng |
| Một commit burst và cấp tài nguyên theo pha | Giữ yêu cầu một chủ CPU cao, tận dụng phần chưa cấp, ưu tiên commit | Cần lifecycle, ngân sách con và ranh giới pha rõ | Phương án đích ưu tiên |
| Weighted multi-resource fairness đầy đủ | Hữu ích khi nhiều repo có nhu cầu CPU/RAM khác nhau | Phức tạp, dự báo workload chưa đủ tốt | Xem xét sau khi FIFO/aging bộc lộ hạn chế |
| Offload toàn bộ sang CI/server | Giảm tải local trong các trường hợp phù hợp | Thêm độ trễ, hạ tầng và hợp đồng dữ liệu; không thay được local gate bắt buộc | Tùy chọn tương lai |

DRF là cơ sở nghiên cứu về fairness nhiều loại tài nguyên. Thuộc tính lý thuyết của DRF không tự áp dụng cho scheduler local có ước lượng sai, ưu tiên commit và tác vụ không thể ngắt. Bản đầu nên dùng priority, FIFO và aging dễ kiểm chứng. [S08]

## 4. Mục tiêu và bất biến

### 4.1. Mục tiêu đo được

- Giảm thời gian từ yêu cầu commit tới hoàn tất, tính cả queue.
- Giảm CPU-time cho các kiểm tra tương đương bị thực thi lặp.
- Duy trì throughput của toàn nhóm phiên ở mức chấp nhận được.
- Ngăn cấp ngân sách CPU/RAM chồng nhau trong phạm vi quản lý.
- Hạn chế swap và độ trễ do thiếu RAM/I/O bằng admission sớm.
- Bảo đảm phiên chờ biết đang chờ CPU, RAM, lượt burst, tác vụ ưu tiên hay recovery.
- Tự thích nghi theo máy; cấu hình 14 CPU / 20 GB chỉ thuộc profile máy của chủ dự án.

### 4.2. Bất biến phải giữ

- Giữ commit_gate fast/full của từng dự án; core hiện dùng fast. Giữ full gate/CI/release theo chính sách.
- Giữ tập test bắt buộc, coverage core 100% dòng và nhánh, exit code, signal và lỗi discovery/import.
- Không biến thiếu RAM, missing shard, timeout hoặc tác vụ chưa chạy thành pass.
- Không hạ Guard, hook hoặc quyền merge để đạt KPI.
- Một ngân sách cha phải bao phủ tất cả nhánh chạy đồng thời thuộc tác vụ.
- Chỉ trả ngân sách sau khi xác minh công việc sở hữu tài nguyên đã kết thúc.
- Dữ liệu registry hỏng hoặc không rõ phiên bản không được diễn giải là “trống”.
- Không ghi cứng 20 GB vào mọi dự án; dùng cấu hình máy và discovery.
- Giữ stdlib, tương thích CPython ≥3.13, strict typecheck, quy tắc complexity và line budget của repo.
- Giữ D-610: triển khai core và kiểm fixture phân phối; không tự mở PR nâng các repository đích thật.

Các yêu cầu dự án lấy từ AGENTS, xt.yaml và ADR. [R02][R04][R05][R06][R08]

## 5. Kiến trúc đề xuất

Một bộ điều phối duy nhất gồm các trách nhiệm discovery, telemetry, allocator, registry, queue, supervisor và adapter. Giữ entry point xt_cpu_share.py và đường gọi dev-task.sh; chỉ tách module khi trách nhiệm tăng đủ để cần tách.

~~~mermaid
flowchart TD
    A["Hook hoặc task runner"] --> B["Nhận dạng tác vụ và pha"]
    B --> C{"Có kiểm tra tương đương đang chạy?"}
    C -- "Có bằng chứng snapshot" --> D["Theo dõi kết quả chung"]
    C -- "Không" --> E["Hàng đợi ưu tiên"]
    E --> F{"Đủ CPU, RAM và quyền burst?"}
    F -- "Chưa đủ" --> E
    F -- "Đủ" --> G["Ghi lease nguyên tử"]
    G --> H["Supervisor và ngân sách con"]
    H --> I["Chạy pha và ghi số đo"]
    I --> J["Xác minh kết thúc rồi trả lease"]
    J --> E
~~~

Nhánh dùng kết quả chung chỉ bật sau khi hoàn thành gói snapshot/receipt. Bản đầu vẫn chạy kiểm tra mới. Hàng đợi tài nguyên chỉ điều khiển local execution; hàng merge PR hiện có vẫn giữ vai trò và thứ tự riêng.

### 5.1. Phạm vi resource domain

Domain phải mô tả miền mà các bên cùng quan sát tiến trình, ngân sách và registry. Ví dụ: một user trong cùng Ubuntu WSL, nhiều repo và worktree.

Domain identity có thể kết hợp boot identity, user, namespace/cgroup boundary và khả năng quan sát. Không dùng path hash đơn lẻ làm bằng chứng tách biệt vật lý. Hai domain cùng chịu hạn mức cha vẫn có thể tranh nhau; khi không có coordinator chung, chỉ công bố giới hạn cục bộ.

Một registry trong Ubuntu không tự quản lý toàn Windows, user khác, distro khác hoặc container không chia sẻ hợp đồng. Muốn kiểm soát tổng ở cấp host cần adapter/coordinator riêng, chưa phải yêu cầu bắt buộc của bản đầu.

### 5.2. Ba mức bảo đảm

| Mức | Bảo đảm | Điều kiện |
|---|---|---|
| Admission | Tổng ngân sách đã cấp không vượt ngân sách quản lý | Mọi bên trong domain dùng cùng giao thức |
| Tool control | Worker và các nhánh tuân thủ ngân sách | Adapter được kiểm chứng; lệnh tùy chỉnh có hợp đồng |
| OS enforcement | Giới hạn tác động lên nhóm tiến trình ở cấp hệ điều hành | Có capability và quyền delegation phù hợp |

RAM theo dự báo không phải hard limit. CPU worker count không phải CPU time quota. Mỗi kết quả info/status phải công bố mức bảo đảm thực sự đang có.

## 6. Chính sách CPU và RAM

### 6.1. CPU khả dụng và trần cho burst

CPU hiệu dụng là mức nhỏ nhất của affinity/cpuset và quota được xác minh, xét cgroup cha. Giữ quota dạng phân số; worker vẫn là số nguyên.

Với miền có ít nhất 4 CPU tương đương, trần burst đề xuất:

~~~text
C_burst_ceiling = min(
    0.90 × C_effective,
    C_effective − 2,
    ngân sách sau reserve của policy máy
)
~~~

Ví dụ 14 CPU, reserve hiện hữu 2: trần 12 CPU tương đương. Nếu chính sách máy giữ lại nhiều hơn, trần thấp hơn tiếp tục có hiệu lực. Đối với C_effective < 4, kể cả quota phân số 0,5/1,5/2,5/3,5, dùng chính sách riêng bảo đảm còn khả năng chạy một worker tuần tự trong quota hệ điều hành; không áp phép trừ 2 gây ngân sách âm.

Ngân sách còn cấp mới bằng trần quản lý trừ các reservation gốc đang sống. Chỉ cộng mỗi cây tác vụ một lần trong sổ toàn domain; sublease của pha/child là phần chia bên trong reservation cha, không cộng lại vào tổng CPU hoặc RAM toàn miền. Nếu chuyển quyền sở hữu reservation giữa các pha, cập nhật phải nguyên tử. Khi quota bên ngoài bị hạ xuống thấp hơn tổng cam kết, dừng cấp mới và chuyển chế độ suy giảm tới khi workload drain hoặc cơ chế OS có hiệu lực; không sửa số trên sổ rồi coi worker cũ đã mất.

Burst eligibility cho phép vượt trần share 2/3 hiện tại, nhưng luôn chịu CPU còn lại, RAM và test parallelism. Mode chia sẻ cũ vẫn tồn tại làm đối chứng/rollback.

### 6.2. Ba lớp RAM

1. **Trần WSL2:** memory=20GB cho toàn VM, thuộc cấu hình máy.
2. **Ngân sách quản lý:** giới hạn hiệu lực sau reserve hệ thống và tải đang dùng.
3. **Lease của tác vụ:** chi phí nền cộng phần dành cho worker trong pha đang chạy.

WSL có thể dùng bộ nhớ theo nhu cầu trong trần cấu hình. Cơ chế thu hồi cache và độ trễ hoàn trả RAM phụ thuộc phiên bản/cấu hình. 32 − 20 không có nghĩa Windows chắc chắn còn trống 12 GB. [S04]

Công thức admission đề xuất:

~~~text
H = min(
    MemAvailable của miền,
    headroom của cgroup hiện tại và từng cgroup cha có giới hạn,
    headroom của giới hạn bổ sung đã xác minh
)

U = tổng trên reservation gốc max(0, reservation_i − observed_owned_usage_i)

RAM_for_new_work = max(0, H − RAM_reserve − U)

M_requested(w) = M_fixed + w × M_worker_conservative + M_child_services
~~~

H đã phản ánh phần đang dùng. Vì vậy chỉ trừ U khi có phép đo per-job cùng phạm vi và đủ mới. Khi chưa đo được, giữ fallback bảo thủ hiện hữu, ghi rõ lý do và giới hạn khả năng burst. Không đơn giản xóa phép trừ reservation.

Với Docker/database/browser do task dùng nhưng nằm ngoài subtree, adapter phải đưa chi phí vào hợp đồng hoặc báo không thể bảo đảm phạm vi.

### 6.3. Điều kiện nào đạt trước

Tác vụ được cấp w lớn nhất mà đồng thời thỏa:

~~~text
CPU_cost(w) ≤ CPU_available
M_requested(w) ≤ RAM_for_new_work
w ≤ task_parallelism
w ≤ user_requested_max
có quyền burst nếu yêu cầu chế độ CPU cao
~~~

Sau đó bộ chọn hiệu năng có thể lấy w nhỏ hơn nếu phép đo cho thấy thời gian hoàn thành gần tối ưu với tài nguyên thấp hơn.

Nếu RAM không đủ cho một worker cùng chi phí nền, chờ hoặc báo workload không thể vừa ngân sách. Không dùng max(1, ...) để bỏ qua giới hạn RAM.

### 6.4. Ước lượng RAM

Profile theo project, loại task, runtime/tool version và kích thước/nhóm test. Lưu peak hoặc percentile bảo thủ cùng margin; mẫu ít phải hiện độ tin cậy thấp. Không chuyển mọi peak thành một percentile “chắc chắn” khi chỉ đo vài lượt.

Cần tách:

- chi phí nền của runner và các service;
- RAM của worker;
- các nhóm test nặng khác thường;
- page cache và bộ nhớ được chia sẻ;
- khác biệt giữa RSS, số cộng RSS của process và memory.current của cgroup.

Unknown profile dùng mức thận trọng và giới hạn concurrency; không coi unknown là vô hạn. Bật RAM admission mặc định cho core sau khi có hiệu chỉnh; custom command giữ trạng thái capability rõ ràng cho tới khi adapter đủ thông tin.

### 6.5. Điều khiển thích ứng

Đo CPU utilization, CPU throttling, RAM headroom, memory/I/O PSI, swap và thời gian hoàn thành. PSI mô tả thời gian workload bị trì hoãn vì thiếu tài nguyên; nó khác với tỷ lệ CPU bận. [S02]

- CPU bận cao, throughput tốt, RAM/I/O bình thường: tiếp tục trong trần.
- RAM thấp hoặc memory pressure tăng bền: dừng cấp mới, hạ nhu cầu ở batch/lượt sau.
- I/O pressure cao: giảm đồng thời các nhóm I/O nặng dù CPU còn dư.
- Lợi ích tăng worker rất nhỏ: giữ mức thấp hơn.
- Phục hồi ổn định qua nhiều cửa sổ: tăng một bước ở điểm an toàn.
- Giữ hysteresis/cooldown; không thay worker mỗi mẫu đo.

Đây là bộ điều khiển admission, không phải cơ chế tự kill test để lấy lại RAM.

## 7. Registry, hàng đợi và vòng đời

### 7.1. Khóa ngắn, lease dài

Lấy mẫu có thời gian chờ ở ngoài khóa. Trong khóa: đọc state, xác minh owner/schema/domain, kiểm độ mới telemetry, tính lại tất cả ngân sách và ghi lease bằng thao tác nguyên tử. Không sleep, chờ tác vụ hoặc gọi lệnh ngoài trong vùng khóa.

Telemetry cũ hoặc sai generation phải được đo lại ở ngoài khóa hoặc xử lý bảo thủ. Ngân sách phải được tái kiểm trong khóa để hai phiên không cùng dùng một snapshot trống.

### 7.2. Hợp đồng lease phiên bản mới

Các trường cần thiết:

| Nhóm | Nội dung |
|---|---|
| Phiên bản | schema, protocol capability, generation/epoch |
| Danh tính | lease ID ngẫu nhiên, domain, boot identity, owner PID/start identity, process group/cgroup khi có |
| Công việc | project, task class, phase, parent lease, identity đầu vào nếu áp dụng |
| Tài nguyên | CPU budget dạng chính xác, worker cap, RAM reservation, mức quan sát, accounting timestamp |
| Lịch | queued sequence, priority, queued time, deadline nếu có, burst owner |
| Vòng đời | QUEUED, ACQUIRED, RUNNING, DRAINING, RELEASED, FAILED/CANCELLED, RECOVERY_REQUIRED |

Generation/nonce giúp chặn thông điệp cập nhật cũ, nhưng không tự dừng process cũ. Fencing registry không thay cho process containment.

### 7.3. Hàng đợi và ưu tiên

Đề xuất phân loại:

- Guard và thao tác nhẹ cần phản hồi nhanh: đường riêng trong phần dự phòng.
- Commit tương tác: ưu tiên lượt cấp tài nguyên nặng.
- Gate của PR đầu hàng: giữ liên kết với PR queue hiện hữu, xác minh đúng caller.
- Test/build thông thường.
- Benchmark/audit nền.

Thứ tự chi tiết giữa commit và PR-head được ghi trong ADR nối tiếp để không âm thầm đổi D-630/D-633. Mọi lớp đều chịu cùng ngân sách CPU/RAM; ưu tiên không cho phép cấp vượt.

FIFO theo ticket trong cùng lớp. Aging hoặc giới hạn chuỗi lượt ưu tiên giúp công việc nền không bị đói. Giá trị thời gian/chuỗi ban đầu chỉ bật thử và phải đo; test dùng clock giả để kiểm chính sách, không dùng thời gian thực cố định dễ flaky.

Đánh thức khi release/generation đổi. Có thể dùng notification nền tảng hoặc polling ngắn có jitter với trần đã đo; giữ polling fallback khi mất notification. Không cần daemon thường trực trong bản đầu.

### 7.4. Một chủ burst và nhường theo batch

- Chỉ một lease/nhóm pha có quyền CPU cao.
- Khi commit tới, ngừng cấp batch nền lớn mới; batch đang chạy hoàn tất bình thường.
- Chỉ lấy phần tài nguyên thực sự đã được trả.
- Tác vụ nền nhỏ được chạy trong phần chưa cấp khi không vi phạm ưu tiên hoặc reservation.
- Không cho mượn một reservation chỉ vì biểu đồ CPU tức thời thấp.
- Không tự suspend/freeze job đang giữ lock, rồi cho job phụ thuộc vào lock đó chạy.
- Task không có checkpoint có thể làm commit chờ tới khi task kết thúc. Không hứa thời gian chờ tuyệt đối nếu command không có giới hạn phù hợp.

### 7.5. Kết thúc và phục hồi

Supervisor phải xử lý cả thành công, lỗi, hủy, deadline, launcher crash và normal leader exit khi còn hậu duệ.

- Có cgroup được quản lý: kiểm subtree đã rỗng trước release; tận dụng populated notification khi được hỗ trợ.
- Chỉ có process group: công bố phạm vi quản lý; kiểm identity, nhóm và tiến trình đã biết; đánh dấu recovery khi còn nghi ngờ.
- SIGKILL/TTY/setsid: bắt buộc có ca kiểm riêng và capability cụ thể.
- Heartbeat/TTL hết hạn kích hoạt xác minh, không tự cấp lại.
- Có orphan chưa xác minh được: giữ reservation/quarantine và báo lý do; không dùng PID trùng để kill.
- Owner khởi chạy chưa ghi xong process identity: state ACQUIRED/SPAWNING giữ tài nguyên cho tới khi recovery xác định kết quả.

Linux cgroup có cơ chế theo dõi process trong cả subtree; giới hạn và thông báo rỗng phụ thuộc hierarchy/capability. [S01]

### 7.6. Tương thích phiên bản

Dùng registry và entry point hiện hữu. Migration phải xét các client cũ đang chạy; không mở một thư mục “v2” độc lập rồi cho hai thế hệ cùng cấp tài nguyên.

Bản đầu của protocol mới: dừng admission mới trong giai đoạn nâng, chờ lease cũ kết thúc, kiểm không còn workload cũ, đồng thời nâng cấp hoặc vô hiệu hóa đường khởi chạy client cũ bằng cơ chế vận hành có hiệu lực. Chỉ sau đó chuyển epoch/schema và mở admission. Việc không thấy lease cũ ở một thời điểm không ngăn một client cũ chạy sau đó. Client mới không thể tự buộc client cũ chưa hiểu protocol phải từ chối. Nếu không kiểm soát được các entry point cũ, phải giữ cầu tương thích được cả hai phía hỗ trợ hoặc chưa bật policy/protocol mới; không chỉ tạo schema mới rồi hứa mixed-version an toàn.

Rollback gồm cả code và registry protocol. Giữ nguyên dữ liệu chẩn đoán; không xóa registry đang có lease để “sửa nhanh”.

## 8. Ngân sách con và các pha

Giữ gate-par hiện tại làm baseline. Bổ sung parent-owned budget cho những adapter có thể tạo song song nhiều tầng.

Ví dụ một lượt được cấp 12 CPU tương đương:

| Pha | Hành vi đề xuất |
|---|---|
| Chuẩn bị/kiểm cấu hình | Nhận ngân sách nhỏ phù hợp; giữ quyền ưu tiên nếu cần pha kế |
| Lint/typecheck | Chia theo nhu cầu đo được và tổng ngân sách; không tự mỗi nhánh lấy 12 |
| Test | Có thể nhận tới 12 khi CPU/RAM/scaling cho phép |
| Gộp kết quả/coverage | Hạ yêu cầu ở ranh giới xác nhận worker test đã hết |
| Hoàn tất Git | Trả phần tài nguyên nặng; giữ kiểm dữ liệu/commit theo hợp đồng riêng |

Không tạo quãng hở snapshot giữa validation và commit. Việc trả CPU không cho phép thay đổi dữ liệu đã được xác nhận. Ngay trước khi tạo commit, đối chiếu candidate index/tree cuối cùng và các đầu vào khác của hợp đồng với snapshot đã kiểm. Formatter hoặc hook sửa nội dung sau validation làm receipt cũ mất hiệu lực và yêu cầu kiểm lại phù hợp.

Context cha/con cần kiểm lease ID, owner/process ancestry, domain và generation. Child không acquire lại tài nguyên cha đang giữ; không bỏ quản lý chỉ vì tồn tại một chuỗi XT_CPU_SHARE_ID.

GNU make jobserver là tham chiếu cho shared slots và hoàn trả tài nguyên khi lệnh con kết thúc. Dùng ý tưởng hợp đồng, không buộc core Python chuyển sang Make. [S09]

## 9. Giảm lượng công việc trước khi tăng tài nguyên

### 9.1. Đo đường hoàn thành commit

Timeline phải tách queue, snapshot/fingerprint, guard, startup/import, discovery, thực thi test, gộp coverage và Git. Cải thiện runtime nhưng làm queue dài hơn chưa chắc có lợi.

Dùng cProfile và importtime để tìm phần chi phối; dùng lượt không gắn profiler để so sánh hiệu năng cuối. Python phân biệt profiling với benchmarking vì profiler tạo overhead. [S10][S11]

Số startup khoảng 250 ms trong chú thích xt.yaml và số compile trong nghiên cứu cũ chỉ là dữ liệu lịch sử. Không lấy chúng làm baseline mới của máy 20 GB.

### 9.2. Tránh thực thi trùng đang diễn ra

Thứ tự hợp lý:

1. Kiểm đường wrapper/hook nào thực sự đang chạy trùng bằng trace.
2. Hợp nhất yêu cầu đang chạy khi cùng snapshot bất biến và cùng hợp đồng gate.
3. Thử tái sử dụng kết quả hoàn tất của các phép kiểm xác định, có đầy đủ đầu vào.
4. Chỉ sau đó nghiên cứu cache test rộng hơn.

Follower của một lần kiểm tra chung không đặt thêm toàn bộ CPU/RAM. Hủy một follower không được hủy job mà bên khác còn cần. Owner thất bại hoặc mất khả năng xác minh phải truyền trạng thái lỗi/không rõ; không phát receipt thành công từ kết quả dở.

### 9.3. Điều kiện snapshot và receipt

Receipt cần ràng buộc tối thiểu:

- nội dung thực sự được kiểm, gồm tracked/staged/unstaged/untracked có ảnh hưởng;
- working directory và đường dẫn có ảnh hưởng;
- gate fast/full/release, tập test và phiên bản chính sách chọn;
- lệnh, toolchain, interpreter, dependencies thực cài, lockfile, cấu hình;
- môi trường và service state có ảnh hưởng, hoặc khai rõ không cache được;
- phiên bản framework/hook/guard liên quan;
- kết quả đầy đủ, mã thoát, artifacts, trạng thái process đã kết thúc.

HEAD SHA không đủ. Git write-tree biểu diễn index, trong khi lệnh test có thể đọc working tree. Hash trước/sau không loại được ca thay đổi rồi đổi lại giữa lúc test. Cần snapshot bất biến hoặc cơ chế loại trừ thay đổi bao phủ mọi tác nhân; thiếu điều kiện thì chạy mới. [S12][S13]

Cảnh báo về source đổi trong lúc build và cache sai đầu vào cũng được mô tả trong tài liệu Bazel. Áp dụng nguyên tắc identity, không chuyển dự án sang Bazel. [S14]

Hook hiện đã có đường tránh lặp theo CLAUDECODE và sự tồn tại pre-bash-guard. Đây không phải receipt gắn snapshot. Việc thay cơ chế này phải có gate parity riêng và xét các lệnh stage rồi commit trong cùng command. [R09][R10]

### 9.4. Cache ưu tiên

Ưu tiên cache chuẩn của công cụ và những phép kiểm thuần, có khóa đầu vào đầy đủ. Cache thành công chỉ được tiêu thụ khi mọi điều kiện khớp. TTL dùng dọn dữ liệu; không dùng TTL làm chứng minh kết quả còn đúng.

Chưa bật mặc định cache kết quả test phụ thuộc thời gian, mạng, random, DB hoặc trạng thái ngoài snapshot. Không cache tùy tiện quyết định cho phép của Guard. Receipt lưu riêng có version và ghi nguyên tử; file trong worktree do task tùy ý ghi không tự trở thành bằng chứng hợp lệ.

### 9.5. Weighted scheduling và batching

Tái sử dụng xt_shard và lịch sử weights. Tối ưu mới có thể gồm:

- bắt đầu các nhóm dài sớm để giảm phần đuôi;
- kết hợp trọng số thời gian với ước lượng RAM của nhóm;
- cập nhật/giảm trọng số lịch sử khi runtime hoặc cấu trúc test đổi;
- nhóm một số lớp ngắn đã chứng minh tương thích để giảm startup.

D-079 hiện chạy một lớp trên một process. Batching thay đổi isolation và có thể thay số lần setUpModule, ngay cả khi vẫn giữ thứ tự theo module. Cần ADR, whitelist thử nghiệm, kiểm fixture/cleanup/global state và fallback mỗi lớp một process. [R02][S15]

Persistent workers xuyên nhiều gate giữ lại RAM và trạng thái; chỉ đưa vào giai đoạn sau nếu startup thực sự chi phối và có bằng chứng reset đúng. Bản đầu ưu tiên batch hữu hạn, kết thúc cùng gate.

### 9.6. Đủ test và đủ coverage

Coverage.py gộp số liệu theo tên source file. Parallel files và combine không tự chứng minh mọi shard của đúng snapshot đã hoàn tất. [S16]

Giữ cơ chế thư mục tạm hiện có. Bổ sung ở nơi còn thiếu:

- expected test/shard manifest;
- run identity và digest snapshot/tool/config;
- completion record từng shard;
- đối chiếu tập test yêu cầu với tập đã thực thi và kết quả;
- chỉ combine artifacts được liệt kê thuộc đúng run;
- lỗi khi thiếu shard, discovery/import lỗi, coverage chưa flush hoặc identity sai.

100% coverage không thay thế bằng chứng chạy đủ tập test. Không mở rộng phạm vi dùng cache hoặc selection chỉ vì coverage vẫn xanh.

### 9.7. I/O và vị trí dữ liệu

Kiểm tra repo, môi trường Python, dependency cache và temporary output có nằm trên filesystem phù hợp không. Microsoft khuyến nghị file dùng bởi Linux tools nằm trong filesystem WSL để có hiệu năng tốt hơn so với thao tác xuyên Windows mount. [S17]

Nếu đã đặt đúng thì đánh dấu không có việc cần làm. Giới hạn retention log/cache theo dung lượng thật; không tự flush page cache toàn hệ thống hoặc di chuyển repo đang làm việc chỉ để tạo benchmark đẹp.

## 10. Cấu hình và giao diện

### 10.1. Cấu hình máy WSL2

Trong phần wsl2 của cấu hình hiện có, thay giá trị memory thành 20GB. Không tạo section trùng hoặc ghi đè toàn bộ file.

~~~ini
[wsl2]
memory=20GB
~~~

Xác minh số CPU hiện hành; cấu hình tham chiếu là 14. Giữ các cài đặt swap, networking, autoMemoryReclaim và cài đặt khác, trừ khi có nghiên cứu riêng chứng minh cần đổi. Áp dụng sau khi các job kết thúc vì restart WSL dừng các distro đang chạy. [S04]

Sau restart: kiểm memory limit quan sát trong Linux, quota/affinity, cgroup và info của manager. Nếu vẫn thấy giới hạn thấp hơn, dùng mức quan sát thực tế và chẩn đoán nguồn giới hạn; không cấp theo con số 20 được ghi trong tài liệu.

### 10.2. Profile thử nghiệm cho máy chủ dự án

| Tham số | Điểm bắt đầu | Cách quyết định giá trị cuối |
|---|---|---|
| CPU logic WSL | Xác minh 14 theo cấu hình tham chiếu | Discovery thực tế |
| Trần CPU burst | Tối đa 12 CPU tương đương nếu CPU hiệu dụng vẫn 14 | min của quota, reserve và giới hạn 90%/C−2 |
| Trần RAM WSL | 20 GB | Cấu hình máy và xác minh sau restart |
| RAM reserve trong WSL | Thử 2 GiB, không coi là giá trị phổ quát | Headroom, memory pressure, service background |
| Số worker ban đầu | Lấy 8 hiện hành làm baseline; thử 6/8/10/12 khi đủ RAM | Điểm tốt nhất theo latency/throughput/peak |
| Số chủ burst | 1 | Bất biến theo yêu cầu |
| Cache kết quả test | Chưa bật rộng | Snapshot/receipt và parity đạt |
| Backend OS | Tự phát hiện capability | Chỉ bật mức có thể xác minh |

Reserve 2 GiB là giả thuyết thử nghiệm của profile máy. Ngân sách còn cho worker còn phải trừ chi phí nền và cam kết chưa dùng.

### 10.3. Phân biệt thứ đã có và thứ đề xuất

| Giao diện | Trạng thái tại snapshot | Kế hoạch |
|---|---|---|
| XT_CPU_SHARE, XT_JOBS, XT_CPU_RESERVE, XT_CPU_SLOTS | Đã có | Giữ tương thích; yêu cầu không được vượt grant |
| XT_CPU_HIGH, XT_CPU_LOW | Đã có, cổng tải 85/70 mặc định | Giữ baseline; policy mới cần ADR và đo |
| XT_RESOURCE_RAM_PER_WORKER | Đã có, số nguyên dương bật RAM admission | Thêm profile/auto có hợp đồng rõ |
| XT_RESOURCE_RAM_RESERVE | Đã có, MiB, mặc định 512 khi bật RAM | Profile máy đề xuất riêng sau benchmark |
| XT_RESOURCE_WAIT_TIMEOUT | Đã có, giây | Tách queue deadline và gate runtime |
| XT_CPU_HEAD | Đã có, PR-head | Không dùng thay danh tính commit tương tác |
| info, jobs, probe, run | Đã có ở xt_cpu_share.py | Mở rộng status/capability/memory mode |
| class, phase, burst, explain, queue, profile auto | Đề xuất | Chỉ công bố CLI sau khi có implementation và tests |

Không đưa lệnh “auto” mới vào hướng dẫn dùng ngay nếu parser hiện tại chưa hỗ trợ. Một số chuỗi không hợp lệ đang rơi về unset; cần thêm validation để không tắt kiểm RAM ngoài ý muốn.

### 10.4. Thông tin người dùng cần thấy

Ví dụ nội dung status đích, không phải lệnh hiện đã có:

~~~text
Tác vụ: commit / test-fast
Trạng thái: chờ RAM
CPU: yêu cầu 12, còn có thể cấp 12
RAM: cần 10.8 GiB, còn có thể cấp 7.4 GiB
Phương án: cấp 8 worker khi tới lượt
Chủ lượt CPU cao: tác vụ A
Thời gian chờ và runtime: ghi riêng
Mức bảo đảm: admission + adapter; chưa có hard memory limit
~~~

Không ghi plaintext secrets, toàn bộ environment hoặc command có credential vào telemetry. Lưu identity tối thiểu, số đo cục bộ và retention có giới hạn.

## 11. Bản đồ mã nguồn và ownership

| Thành phần | File hiện hữu | Thay đổi dự kiến |
|---|---|---|
| Manager và CLI | scripts/xt_cpu_share.py | Context, policy, telemetry, trạng thái và wiring |
| Module resource mới khi cần | Tên sẽ chốt theo conventions | Tách registry/supervisor/policy khi tăng trách nhiệm; giữ một entry point |
| Task runner | scripts/dev-task.sh | Task class, phase boundaries, parent/child budget, trace |
| Lệnh core | xt.yaml | Dùng grant đúng; thay đổi test strategy có ADR riêng |
| Hook commit | .claude/hooks/pre-bash-guard.sh; framework/templates/git-hooks/pre-commit | Nhận dạng commit, validation receipt khi đủ điều kiện |
| Shard/test | scripts/xt_shard.py; tests/shard-weights.json | Weights, local order và batch thử nghiệm |
| Phân phối | scripts/install.py; scripts/xt_pack.py; framework/templates/xt.yaml | Đồng bộ module, capability, hợp đồng lệnh và rollback |
| Test | tests/test_cpu_share.py; tests/test_commit_gate.py; tests/test_hooks.py; tests/test_ci_shard.py | Ca mới theo rủi ro; tránh test lặp implementation |
| Chất lượng phân phối | tests/test_install.py; tests/test_pack.py; tests/test_docs_budget.py | Fresh/upgrade/mixed-version/rollback/line caps |
| Tài liệu quản trị | ADR mới, PLAN hiện hành, AUDIT-STATUS, CHANGELOG | Trạng thái có bằng chứng, quyết định thay policy |

Tên module mới và nhãn gói dưới đây là thiết kế đề xuất, chưa phải file/task đã tạo. Không làm phình xt.py/guard.py khi đang chịu trần dòng. Một owner chịu trách nhiệm thay đổi từng file chung; các nhánh độc lập mới làm song song.

### 11.1. Nối với công việc hiện hữu

- T-5082 đã xong phần nền. Tạo các task kế tiếp theo cơ chế PLAN, không mở lại như chưa từng triển khai.
- T-5069/T-5072 đã hoàn thành. Tái sử dụng kết quả, không xây engine trùng.
- D-633/D-636 và AUD-HAR-581 cần được đối chiếu khi thay lịch 8+4. Mốc chấp nhận hiện tại của AUD-HAR-581 là 31/12/2026; đây là mốc xem xét nợ đã ghi, không phải tự đặt hạn phát hành. [R11]
- ADR-0112/0113/0115 là nền. Ghi ADR nối tiếp, giữ lịch sử và chỉ rõ phần bị thay.
- PR #954 đã merge; tài liệu chất lượng hợp nhất là nguồn liên kết, không còn nơi để cập nhật nháp. [R15]
- D-610 vẫn điều chỉnh phạm vi rollout dự án đích.

## 12. Kế hoạch triển khai chi tiết

Các nhãn RM2 là mã gói nghiên cứu, chưa phải task ID hay PR đã đăng ký. Mỗi gói được chia thành PR đủ nhỏ theo quy tắc repo. “Owner” là vai trò chức năng, không giả định đã có người được phân công.

### RM2-00 — Baseline, contract và thông tin trạng thái

**Ưu tiên:** bắt đầu trước mọi thay đổi policy.\
**Owner:** người duy trì resource manager; người kiểm chứng hiệu năng.\
**Phụ thuộc:** đối chiếu lại HEAD, PLAN, quyết định và toolchain lúc triển khai.

**Công việc:**
- Chốt workload đại diện và snapshot; lập danh sách entry point.
- Ghi queue/runtime theo pha, CPU-time, peak, swap/PSI, grant và capability.
- info phải cho biết RAM admission đang bật hay tắt và lý do.
- Đo baseline 8+4 trên cấu hình hiện hành; đo lại sau trần WSL 20 GB được áp dụng.
- Chụp danh sách test và gate contract trước tối ưu.

**Đầu ra:** baseline report, schema telemetry tối thiểu, hợp đồng CPU/RAM, nguồn dữ liệu và giới hạn.\
**Nghiệm thu:** cùng workload cho số test/kết quả tương đương; không thay hành vi cấp phát; telemetry không làm lộ dữ liệu.\
**Đường lùi:** tắt tracing mới; giữ info tối thiểu.\
**Ước lượng:** 2–3 ngày công, gồm phép đo trực tiếp trên máy.

### RM2-01 — Vòng đời lease và tương thích registry

**Ưu tiên:** nền cho bật burst rộng.\
**Owner:** người duy trì supervisor/registry.\
**Phụ thuộc:** RM2-00.

**Công việc:**
- Thêm schema, domain, boot/process identity, generation và trạng thái recovery.
- Định nghĩa rõ normal exit còn con, cancel, SIGKILL, TTY, setsid.
- Xác minh context cha thay vì tin cờ môi trường đơn lẻ.
- Giữ lease tới lúc phạm vi workload được xác minh rỗng; công bố trường hợp best-effort.
- Thiết kế migration drain phiên cũ, rollback và mixed-version refusal.

**File chính:** manager; module registry/supervisor nếu cần; tests/test_cpu_share.py; ADR và installer protocol.\
**Đầu ra:** hợp đồng lifecycle và compatibility, implementation, tests.\
**Nghiệm thu:** không cấp lại tài nguyên khi tiến trình cũ còn sống trong các backend được công bố hỗ trợ; registry hỏng/incompatible không thành trống.\
**Đường lùi:** tắt mode mới, drain rồi dùng protocol cũ; giữ dữ liệu recovery.\
**Ước lượng:** 3–5 ngày công.

### RM2-02 — CPU/RAM admission đúng phạm vi

**Ưu tiên:** bắt buộc cho yêu cầu “điều kiện nào đạt trước”.\
**Owner:** người duy trì allocator/discovery.\
**Phụ thuộc:** RM2-00 và contract của RM2-01.

**Công việc:**
- Discovery cgroup mount/ancestor đúng, cpuset/affinity và quota phân số.
- RAM theo fixed overhead + worker cost + service cost.
- Dùng telemetry per-job để tính phần reservation chưa dùng; fallback bảo thủ.
- Xử lý unset/invalid/unknown profile rõ ràng, không im lặng bỏ kiểm RAM ở mode yêu cầu quản lý.
- Chặn admission khi memory pressure/headroom không cho phép; phân biệt tạm thiếu và workload không thể vừa.
- Thử profile WSL 20 GB, reserve 2 GiB như giả thuyết ban đầu.

**Đầu ra:** allocator đa tài nguyên, data profile, reason codes CPU/RAM/profile/capability.\
**Nghiệm thu:** atomic CPU+RAM, không double-count khi đo đủ, không bỏ reservation khi thiếu đo, quota 0,5/1,5/2,5 được xử lý đúng.\
**Đường lùi:** giữ fallback bảo thủ và mode hiện hành; không tự xóa gate.\
**Ước lượng:** 2–4 ngày công.

### RM2-03 — Rút ngắn critical section và đánh thức hàng chờ

**Ưu tiên:** cải thiện nhỏ, có thể phát hành sớm.\
**Owner:** người duy trì admission/queue.\
**Phụ thuộc:** RM2-00; phối hợp file với RM2-01.

**Công việc:**
- Lấy mẫu CPU ngoài flock; tái kiểm ngân sách và telemetry generation trong khóa.
- Thêm ticket/queued time, FIFO cùng lớp.
- Đánh thức khi lease thay đổi, fallback polling ngắn có jitter.
- Tách deadline admission khỏi runtime gate, bảo toàn timeout ngoài của hook.
- Thêm aging/công bằng theo chính sách được ghi.

**Đầu ra:** admission ngắn và queue có khả năng giải thích.\
**Nghiệm thu:** không có sleep chờ lấy mẫu trong khóa; không lost wakeup gây chờ vô hạn; race hai requester không cấp trùng; hủy waiter dọn entry.\
**Đường lùi:** queue policy cũ sau khi drain trạng thái tương thích.\
**Ước lượng:** 1–2 ngày công.

### RM2-04 — Một lượt commit nhận ngân sách lớn

**Ưu tiên:** hiện thực hóa lựa chọn của chủ dự án.\
**Owner:** người duy trì policy và commit runner.\
**Phụ thuộc:** RM2-01, RM2-02, RM2-03.

**Công việc:**
- Thêm task class commit riêng; giữ nghĩa PR-head hiện có.
- Một burst owner trong domain, có thể được cấp tới trần 12 trên cấu hình tham chiếu khi đủ RAM.
- Cho phép policy burst vượt share 2/3 hiện hành, không vượt budget chung.
- Định nghĩa pha, batch yield của background, admission cho phần còn trống.
- Thay chính sách 8+4 bằng mode opt-in có ADR; giữ baseline.
- Thử FIFO/aging với commit liên tục và PR-head chờ.

**Đầu ra:** mode burst, trạng thái owner/queue, candidate benchmark.\
**Nghiệm thu:** hai commit đồng thời chỉ một owner; CPU/RAM thực cấp đúng; không cấp trên reservation cũ; pha tuần tự không giữ toàn bộ grant khi có thể nhả an toàn.\
**Đường lùi:** mode chia sẻ hiện hành, cùng quality gate.\
**Ước lượng:** 2–3 ngày công.

### RM2-05 — Ngân sách con, adapter và pha core

**Ưu tiên:** cần trước khi công bố tổng tài nguyên được kiểm soát.\
**Owner:** người duy trì runner/adapters.\
**Phụ thuộc:** RM2-02 và RM2-04.

**Công việc:**
- Hợp đồng parent/child budget cho mọi nhánh chạy đồng thời.
- Kiểm gate-par hiện hữu; adapter custom không tự lấy toàn máy.
- Map task core qua grant, giữ command/argv/shell semantics.
- Dự án đích khai worker contract theo tool/version; không nối flag phỏng đoán.
- Đo phase overhead để chọn mức chi tiết vừa đủ.

**Đầu ra:** core adapter đúng và fixture cho một số stack đại diện.\
**Nghiệm thu:** tổng child grant không vượt parent; nested không deadlock; command lỗi vẫn lỗi; service ngoài subtree được khai rõ.\
**Đường lùi:** chạy pha tuần tự trong grant, giữ lệnh của dự án.\
**Ước lượng:** 2–3 ngày công.

### RM2-06 — Phân phối, tương thích và tài liệu vận hành

**Ưu tiên:** bắt buộc trước phát hành cho dự án đích.\
**Owner:** người duy trì installer/package.\
**Phụ thuộc:** các gói core thuộc release.

**Công việc:**
- Đồng bộ installer, pack, typecheck và templates.
- Test source/artefact theo cơ chế đóng gói hiện hành.
- Fresh install, upgrade, reinstall, rollback, custom hook/config và managed drift.
- Hai bản khác nhau chạy cùng miền phải phối hợp hoặc từ chối có chẩn đoán.
- Hướng dẫn bật 20 GB thuộc máy, không đóng cứng vào template.

**Đầu ra:** package có capability đúng, migration/rollback guide.\
**Nghiệm thu:** core và tối thiểu hai fixture đích dùng cùng budget khi đúng domain; hook/lệnh riêng được giữ.\
**Đường lùi:** package trước sau khi workload mới drain.\
**Ước lượng:** 1–2 ngày công.

### RM2-07 — Benchmark đối chứng và quyết định bật mặc định

**Ưu tiên:** cổng chọn phương án.\
**Owner:** người kiểm chứng hiệu năng; người duy trì policy duyệt kết quả.\
**Phụ thuộc:** RM2-00 đến RM2-06 theo phạm vi.

**Công việc:** so 8+4 hiện hữu, tuần tự tối đa 12 và burst theo pha; chạy 1/2/4 phiên, CPU/RAM/I/O pressure và commit đến giữa batch nền.\
**Đầu ra:** báo cáo số đo, đường cong worker, decision record, hạn chế và rollback đã thử.\
**Nghiệm thu:** đạt bất biến; cải thiện end-to-end phù hợp mục tiêu đã chốt; throughput/interaction không giảm ngoài mức được chấp nhận.\
**Đường lùi:** giữ opt-in nếu lợi ích chưa rõ.\
**Ước lượng:** 2–3 ngày công, có thể tăng nếu độ nhiễu cao.

### RM2-08 — Snapshot receipt và hợp nhất kiểm tra trùng

**Ưu tiên:** giai đoạn sau; có thể đem lại lợi ích lớn nếu trace chứng minh trùng lặp.\
**Owner:** người duy trì commit gate/validation.\
**Phụ thuộc:** baseline, lifecycle, budget; contract snapshot riêng.

**Công việc:** immutable input, identity đầy đủ, owner/follower, cache static allowlist, cancellation, receipt ghi nguyên tử và invalidation.\
**Nghiệm thu:** mismatch index/worktree/tool/config không reuse; mutation giữa run không phát chứng cứ sai; owner chết không có xanh giả.\
**Đường lùi:** cache miss/chạy mới; không bỏ gate.\
**Ước lượng:** 3–6 ngày công; chưa tính mở rộng test hermetic trên nhiều stack.

### RM2-09 — Weights, batching và startup

**Ưu tiên:** sau khi profiling chỉ ra phần chi phối.\
**Owner:** người duy trì test/shard.\
**Phụ thuộc:** baseline và parity manifests.

**Công việc:** weights mới, long-first local, memory-heavy groups, opt-in batch test ngắn, profiling import/compile.\
**Nghiệm thu:** giữ test membership, outcomes, fixtures và coverage; ca state leak không bị che; lợi ích vượt overhead điều phối.\
**Đường lùi:** một lớp một process và weights cũ.\
**Ước lượng:** 2–4 ngày công cho thử nghiệm phạm vi hẹp.

### RM2-10 — Cưỡng chế OS và nền tảng bổ sung

**Ưu tiên:** theo capability và nhu cầu thực.\
**Owner:** người duy trì platform adapter.\
**Phụ thuộc:** registry/lifecycle và budget contract.

**Công việc:** delegated cgroups Linux/WSL, quota cho subtree; backend Windows Job Objects khi có môi trường; macOS giữ mức được chứng minh. Benchmark affinity hiện hữu với quota/shared pool phù hợp, không đoán P/E core theo CPU ID.\
**Nghiệm thu:** báo đúng capability; quota áp đúng nhóm; lỗi limit hiện rõ; không nhận là hỗ trợ Windows/TTY chỉ từ fixture Linux.\
**Đường lùi:** worker caps + admission đã kiểm chứng.\
**Ước lượng:** 3–7 ngày công cho một backend bổ sung; lịch phụ thuộc máy/runner.

## 13. Thứ tự và nguồn lực

~~~mermaid
flowchart TD
    A["RM2 00 Baseline"] --> B["RM2 01 Lifecycle và registry"]
    A --> C["RM2 02 CPU RAM"]
    B --> C
    A --> D["RM2 03 Khóa và queue"]
    B --> E["RM2 04 Commit burst"]
    C --> E
    D --> E
    E --> F["RM2 05 Ngân sách con"]
    F --> G["RM2 06 Phân phối"]
    G --> H["RM2 07 Benchmark và rollout"]
    A --> I["RM2 08 Receipt sau contract snapshot"]
    B --> I
    C --> I
    A --> J["RM2 09 Weights và batching"]
    B --> K["RM2 10 Backend OS"]
    C --> K
~~~

Các nhánh độc lập có thể nghiên cứu/test fixture song song. Nếu cùng sửa manager/runner, một owner tích hợp để tránh xung đột. Không tạo nhiều PR mở xếp chồng trái quy tắc repo.

Ước lượng RM2-00 đến RM2-07 khoảng **15–25 ngày công**, tương đương khoảng **3–5 tuần** với một người triển khai chính và review sẵn có. Đây là ước lượng lập kế hoạch, chưa phải cam kết; phụ thuộc việc đo trên WSL, mức sửa lifecycle và khả năng tách PR. RM2-08 đến RM2-10 là các gói mở rộng được chọn theo bằng chứng, không chặn bản đầu nếu chưa cần.

Có thể giao sớm RM2-03 và phần info/telemetry sau khi kiểm chứng độc lập; không phải đợi hoàn thành toàn bộ gói nâng cao mới nhận lợi ích.

## 14. Thiết kế benchmark

### 14.1. Tách tác động tăng RAM khỏi tác động scheduler

| Nhóm | RAM WSL | Policy | Mục đích |
|---|---:|---|---|
| A0 | Cấu hình thực tế trước thay đổi | Hiện hành 8+4 theo grant thật | Baseline trước thay đổi máy |
| A1 | 20 GB | Cùng policy hiện hành | Tách lợi ích riêng của tăng trần RAM |
| B | 20 GB | Một gate nặng, tối đa 12 khi đủ RAM | Đối chứng tuần tự đơn giản |
| C | 20 GB | Một commit burst, CPU/RAM theo pha | Phương án đích |
| C+ | 20 GB | C + một tối ưu pipeline được bật riêng | Đo phần lợi ích tăng thêm |

Nếu cấu hình hiện tại đã khác 12 GB, A0 ghi đúng cấu hình quan sát. Không gọi A0 là 12 GB chỉ vì tài liệu cũ nói vậy.

Các nhóm phải giữ cùng code ứng dụng, tập test, toolchain, coverage contract và điều kiện nền. B và C dùng cùng RAM estimator, reserve và admission; thay estimator hoặc mode RAM là một biến thử riêng. Chỉ thay biến đang nghiên cứu. RAM admission hiện hành chưa bật thì ghi đúng trạng thái; việc bật ước lượng mới là biến riêng cần phân tích.

### 14.2. Workload

| Nhóm | Ca chính |
|---|---|
| Một phiên | Gate nhỏ, gate-fast thay đổi source, full test |
| Hai phiên | Hai gate đồng thời; commit tới khi full test đã chạy |
| Bốn phiên | Nhiều repo/worktree; commit xen background liên tục |
| Tải khác nhau | Một task CPU nặng; một task RAM nặng; task I/O |
| Test identity | Cùng HEAD khác staged/worktree; dependency/config đổi |
| Thiếu tài nguyên | Headroom giảm, quota cha hạ, swap/PSI tăng |
| Chờ và hủy | Hủy khi chờ, hủy khi chạy, owner chết, orphan |
| Phân phối | Core và hai fixture đích cùng domain; phiên bản khác nhau |

Không cần chạy tích Descartes toàn bộ ma trận. Dùng screening để chọn điểm nghẽn, sau đó chạy sâu trên các case quyết định.

### 14.3. Chọn worker

Thử 1/2/4/6/8/10/12 khi tài nguyên và phiên bản policy cho phép. Ở baseline hiện hữu, XT_JOBS=12 không ép grant thành 12; phải ghi worker thực được cấp. Phép thử 10/12 cần mode candidate đã triển khai hoặc harness benchmark được kiểm soát, không sửa biến rồi giả định hiệu lực.

Bắt đầu 3–5 lượt screening cho full test. Chọn hai ứng viên tốt nhất và lặp thêm khi nhiễu đáng kể. Với gate ngắn cần phân tích tail latency, lập kế hoạch ít nhất khoảng 30 mẫu mỗi case rồi tăng nếu biến động lớn; cỡ mẫu này là điểm bắt đầu, không tự làm p95 đáng tin trong mọi phân phối.

Sau screening và chọn worker/policy, chạy một đợt xác nhận riêng bằng các lần lặp hoặc workload chưa dùng để chọn ứng viên, với ngưỡng nghiệm thu đã cố định. Không dùng cùng mẫu nhiễu vừa chọn cấu hình vừa chứng minh đạt 15% hoặc p95.

Interleave A/B hoặc ABBA; ghi nguồn điện, nhiệt/tải nền, cache ứng dụng lạnh/ấm, vị trí filesystem. Không chạy hai phép baseline độc lập cùng lúc. Không dùng profiler cho lượt đo kết quả cuối.

### 14.4. Số đo bắt buộc

- End-to-end commit: từ yêu cầu tới kết thúc.
- Queue time và execution time từng pha.
- Thời gian giữ burst ownership, CPU/RAM reserved so với used.
- CPU-time toàn nhóm; worker thực sinh; CPU throttling.
- Peak memory theo nhóm và phạm vi accounting; không dùng max RSS của một process thay toàn nhóm.
- RAM headroom, swap in/out, memory/I/O PSI.
- Test manifest, outcomes, coverage, discovery failures.
- Throughput toàn nhóm và độ phản hồi tác vụ nhẹ.
- Scheduler overhead, lock hold time, wakeup-to-admit.
- Cache/coalescing hit rate, thời gian fingerprint và lượng công việc tránh được.

MemAvailable có ý nghĩa rộng hơn MemFree; cần dùng nguồn đo phù hợp thay vì xem page cache như RAM hoàn toàn không thể dùng. [S03]

### 14.5. Tiêu chí chọn phương án

Bất biến tính đúng là điều kiện bắt buộc. Ngưỡng hiệu năng dự kiến để bắt đầu đánh giá:

| Chỉ tiêu | Ngưỡng đề xuất |
|---|---|
| Cấp phát chồng CPU/RAM trong ca quản lý | 0 |
| Hai chủ burst cùng domain | 0 |
| Xanh giả, mất test bắt buộc, stale receipt | 0 |
| Thu hồi lease khi workload còn sống trong backend cam kết | 0 |
| End-to-end median commit dưới 2/4 phiên | Mục tiêu giảm ít nhất 15% so A1, hoặc chứng minh lợi ích queue đáng kể |
| Throughput toàn nhóm | Mục tiêu không giảm quá 5% so A1 với cùng workload |
| Tail latency | Không tăng có ý nghĩa; chỉ kết luận khi đủ mẫu |
| Memory pressure | Không tạo OOM/swap regression trong workload nghiệm thu đã xác định |
| Gate đơn lẻ không được lợi từ burst | Overhead mới phải nhỏ và có số đo; lợi ích trong nhiễu thì không bật mặc định |
| Phân phối/rollback | Fresh, upgrade, mixed-version và rollback đều qua |

15% và 5% là ngưỡng lập kế hoạch cần chốt sau baseline và trước chọn kết quả; không phải số đo đã đạt. Có thể giữ nhiều profile nếu một policy không tối ưu cho mọi task. Không giảm chất lượng gate để đạt KPI.

## 15. Ma trận kiểm thử có mục tiêu

| Nhóm | Ca cần kiểm | Kết quả mong đợi |
|---|---|---|
| Discovery | cpuset/affinity khác host, quota 0,5/1,5/2,5, ancestor chặt hơn, mount lạ | Capacity đúng phạm vi hoặc degraded rõ |
| Atomic admission | Hai/nhiều requester cùng đọc telemetry | Tổng grant trong ngân sách, một burst owner |
| CPU/RAM cùng giới hạn | CPU đủ RAM thiếu; RAM đủ CPU thiếu; cả hai đủ | Chọn điều kiện ràng buộc trước |
| Không đủ một worker | Fixed overhead đã vượt ngân sách | Chờ hoặc lỗi rõ, không ép chạy |
| Memory accounting | Usage đang dùng, reservation chưa dùng, số đo cũ, legacy entry | Không bỏ cam kết; không double-count khi đủ số đo |
| Underestimate | Worker vượt dự báo, headroom giảm nhanh | Dừng cấp mới/ghi lỗi tài nguyên; không báo pass giả |
| Capacity đổi | Quota/memory limit cha giảm lúc job chạy | Không cấp thêm; không thu hồi trên giấy |
| Lock và queue | Sampling ngoài lock, notify mất, waiter cancel, backoff | Không lost wakeup/starvation do bug |
| Priority/fairness | Commit liên tục, PR-head chờ, background dài | Đúng policy đã ghi, có aging ở điểm an toàn |
| Lifecycle | SIGINT/TERM/HUP, SIGKILL, normal leader exit, TTY, setsid | Cleanup/recovery đúng capability, không cấp lại sớm |
| Registry | Ghi dở, file hỏng, symlink/quyền sai, boot/PID reuse | Dừng/chẩn đoán, không coi trống |
| Compatibility | Bản cũ và mới, client cũ khởi chạy sau migration, migration dở, rollback | Đường cũ bị chặn/nâng cấp có hiệu lực hoặc còn cầu tương thích; không hai sổ cấp độc lập |
| Nested | Nhiều child đòi hết parent, context stale, env giả | Budget tổng đúng hoặc context bị từ chối |
| Snapshot/receipt | Staged/worktree lệch, đổi rồi đổi lại, tool/env/config khác | Không reuse khi không chứng minh tương đương |
| Coalescing | Nhiều follower, hủy follower, owner crash | Một execution hợp lệ, kết quả/lỗi truyền đúng |
| Test completeness | Thiếu shard, zero tests bất thường, import error, stale coverage | Gate đỏ hoặc chạy lại theo policy |
| Batching | Fixture call count, globals/env/cwd/signals/threads | Tương thích đã chứng minh hoặc giữ isolation cũ |
| Exit/signal | Pipeline fail, timeout, lệnh không tồn tại | Bảo toàn semantics hiện hành |
| Distribution | Core + fixture đích, custom hooks, .pyz/source, drift | Cùng capability đúng, giữ cấu hình riêng |
| Platform | Linux thực, WSL thực, Windows/Git Bash thực nếu công bố | Không lấy mô phỏng làm bằng chứng hỗ trợ thật |

Tái sử dụng tests/test_cpu_share.py và các regression hiện có. Thêm kiểm thử cho rủi ro mới thay vì lặp lại công thức vào test. Những assertion về queue/aging dùng deterministic clock/events. Benchmark riêng không trở thành unit test timing dễ flaky.

Các lệnh gate hiện hành cần dùng theo phạm vi khi triển khai, ví dụ:

~~~bash
python3 -m unittest tests.test_cpu_share
python3 -m unittest tests.test_install tests.test_pack tests.test_ci_shard
scripts/dev-task.sh typecheck
scripts/dev-task.sh gate-fast
~~~

Sau đó full gate/CI/review theo quy định repo và phạm vi sửa hook/CI. Danh sách này là hướng dẫn nghiệm thu tương lai; nghiên cứu hiện tại chưa chạy các gate này trên implementation mới.

## 16. Cưỡng chế OS và các giới hạn cần công bố

### 16.1. Linux và WSL2

Ưu tiên detection và delegated cgroup khi môi trường cho phép. CPUQuota của systemd tính phần trăm một CPU; 12 CPU tương đương là 1200%, không phải 90%. CPU quota và CPU affinity có mục đích khác nhau. [S05]

MemoryHigh tạo áp lực reclaim/throttle; MemoryMax là hàng rào có thể dẫn tới OOM. Hai mức này không thay cho RAM admission và không phải cơ chế tự giảm worker. Lỗi do limit phải hiển thị đúng và giữ kết quả gate thất bại. [S01][S05]

Không yêu cầu root/admin mặc định. Nếu chưa có delegation, báo admission + adapter + khả năng process-group thay vì hứa hard limit.

### 16.2. Windows và macOS

Windows Job Objects có cơ chế nhóm process, accounting và giới hạn; cần kiểm version, inheritance/breakaway và môi trường thực trước khi công bố hỗ trợ. [S06]

macOS và các môi trường thiếu backend tương đương giữ mức best-effort được kiểm chứng. Nợ thử Git Bash thật hiện có cần được theo dõi cùng rollout hook; không đóng nợ từ mô phỏng Linux.

### 16.3. Giới hạn không thể giải quyết chỉ bằng registry

- Workload ngoài manager vẫn có thể chiếm CPU/RAM.
- User/distro/container khác cần phối hợp hoặc hạn mức cha.
- RAM prediction có thể thấp hơn thực tế.
- CPU logic không tương đương các nhân vật lý đồng nhất, nhất là CPU hybrid.
- CPU lease không khóa index/worktree để chống các phiên cùng sửa dữ liệu.
- Task không checkpoint có thể kéo dài thời gian chờ commit.
- Tăng trần WSL không bảo đảm Windows luôn đủ RAM; muốn adaptive theo host cần telemetry Windows riêng.

## 17. Rollout, rollback và quyết định phát hành

| Đợt | Phạm vi | Điều kiện chuyển |
|---|---|---|
| R0 | Quan sát trên policy hiện hành | Có baseline và capability rõ |
| R1 | Thử opt-in Linux/WSL trong fixture | Atomic admission, lifecycle, RAM và queue tests đạt |
| R2 | Core trên máy tham chiếu 20 GB | Benchmark A1/B/C, latency và throughput được chấp nhận |
| R3 | Core + nhiều fixture đích | Phân phối, shared domain, custom command và rollback đạt |
| R4 | Bật mặc định phần đã chứng minh trong khung | Full CI/review, ADR/PLAN/CHANGELOG, release gate đạt |
| R5 | Adapter/OS/cache nâng cao | Có nhu cầu, số đo và nghiệm thu riêng |

Dự án đích thật nhận nâng cấp qua quy trình hiện hành và quyền của từng dự án. Kế hoạch này không tự mở canary hoặc PR nâng các repository đích.

Rollback từng tối ưu giữ nguyên tập test và gate. Cờ XT_CPU_SHARE=off là đường cũ đã có nhưng không phải cách khắc phục mặc định cho registry hỏng; nếu cần rollback, phải biết workload nào còn chạy và protocol nào đang sở hữu tài nguyên. Không xóa lease sống.

### 17.1. Checklist Go

- [ ] HEAD/PLAN/ADR đã được đối chiếu lại khi bắt đầu triển khai.
- [ ] Cấu hình 20 GB đã được xác minh trên máy thực nếu dùng trong báo cáo.
- [ ] RAM admission bật đúng, unknown/invalid không im lặng thành vô hạn.
- [ ] CPU/RAM cùng kiểm trong một giao dịch, nested budgets đúng.
- [ ] Một burst owner, priority/FIFO/aging đúng policy.
- [ ] Không giữ khóa trong phép lấy mẫu chờ.
- [ ] Normal exit, cancel, SIGKILL, TTY/setsid có kết luận theo capability.
- [ ] Migration bản cũ/mới và rollback không cấp chồng.
- [ ] Giữ toàn bộ test/coverage/exit/guard semantics.
- [ ] Cache/receipt chỉ bật với snapshot đúng; phần chưa chứng minh tắt.
- [ ] Benchmark có dữ liệu gốc, queue/runtime, số mẫu và uncertainty.
- [ ] Installer/package/template phù hợp, không ghi cứng máy cá nhân.
- [ ] Chỉ công bố nền tảng đã thử thật.
- [ ] Mọi quyết định thay policy có ADR nối tiếp và task được đăng ký đúng nhà.
- [ ] Full CI/review/release gate theo repo đạt; D-610 được giữ.

## 18. Việc có thể bắt đầu ngay

1. Đối chiếu lại snapshot main và đăng ký các task kế tiếp T-5082, không tạo task trùng.
2. Ghi ADR cho CPU burst, RAM tự động và lifecycle/compatibility, nêu rõ phần thay D-633/D-636.
3. Bổ sung info/tracing và đo baseline hiện hành.
4. Trên máy Windows có quyền truy cập, chỉnh memory=20GB, restart sau khi job kết thúc và xác minh trong WSL.
5. Làm lát nhỏ bỏ sampling dưới flock, giữ nguyên quyết định cấp phát để dễ đo tác động riêng.
6. Song song chuẩn bị fixtures RAM/lifecycle và harness benchmark; một owner tích hợp code manager.
7. Chỉ bật burst sau khi RAM, lifecycle và registry compatibility đạt.
8. Đo A1/B/C rồi quyết định profile mặc định; sau đó chọn receipt/batching theo hotspot.

Ưu tiên thực tế là **RAM đúng và vòng đời đúng trước khi tăng mức cấp phát**, đồng thời giao sớm cải tiến khóa và queue ít rủi ro. Khi đã có nền này, thử burst 12 và giảm công việc trùng để tìm lợi ích tốt nhất.

## 19. Bằng chứng và trạng thái bàn giao

### Đã thực hiện trong nghiên cứu

- Đọc kế hoạch tham chiếu ngày 27/11/2026 và các yêu cầu mới trong trao đổi.
- Xác minh main và trạng thái PR #954 qua GitHub.
- Đọc manager, runner, xt.yaml, ADR-0112/0113/0115, PLAN và các nguồn phân phối/test liên quan tại commit ghim.
- Đối chiếu tài liệu chính thức Linux, Microsoft, Python, Git, Coverage.py, GNU Make, Bazel và nghiên cứu DRF.
- Chạy probe hàm thuần exit 0 xác minh grant 8+4 trên giả lập 14 CPU và trạng thái RAM unset.
- Lập phương án, gói công việc, test matrix, benchmark, rollout và rollback.

### Chưa phải kết quả triển khai

- Chưa benchmark workload trên laptop của chủ dự án.
- Chưa thay memory=20GB trên máy Windows thực.
- Chưa triển khai các thay đổi mã nguồn được đề xuất hoặc cập nhật PLAN chính thức, ADR và task state; các gói RM2 chưa có PR triển khai.
- Gate/CI cho mã triển khai đề xuất chưa chạy vì chưa có thay đổi thực thi; kiểm tra tài liệu được ghi riêng trong PR nghiên cứu.
- Các tỷ lệ hiệu năng, ngày công và giá trị profile là mục tiêu/ước lượng; phải được hiệu chỉnh bằng số đo.

## 20. Nguồn đối chiếu

Nguồn repository ghim cùng commit để tránh trộn hiện trạng. Link PR là trạng thái đọc ngày 30/11/2026. Tài liệu nền tảng được dùng để kiểm semantics; đề xuất scheduler và ngưỡng nghiệm thu là quyết định kỹ thuật của kế hoạch, không phải kết quả benchmark của các tài liệu đó.

| Mã | Nguồn | Nội dung chính |
|---|---|---|
| R00 | [Commit nghiên cứu][R00] | Mốc mã nguồn và thời điểm |
| R01 | [xt_cpu_share.py][R01] | CPU/RAM, lock, queue, lifecycle |
| R02 | [xt.yaml][R02] | Gate và lệnh chuẩn core |
| R03 | [PLAN upgrade][R03] | T-5082/T-5069/T-5072 và phần còn lại |
| R04 | [ADR-0112][R04] | Khay CPU, cổng tải và số đo lịch sử |
| R05 | [ADR-0113][R05] | Lease CPU/RAM, cách tính bảo thủ |
| R06 | [ADR-0115][R06] | Cancellation, subgroup, TTY/SIGKILL |
| R07 | [CI workflow][R07] | Shard và coverage hiện hữu |
| R08 | [AGENTS][R08] | Bất biến và quy tắc triển khai |
| R09 | [Pre-commit template][R09] | Cơ chế tránh gate trùng hiện tại |
| R10 | [Pre-bash guard][R10] | Commit preflight và hợp đồng hook |
| R11 | [Audit status][R11] | AUD-HAR-581 và nợ nền tảng liên quan |
| R12 | [dev-task.sh][R12] | Wrapper và gate-par |
| R13 | [Installer][R13] | Phân phối module |
| R14 | [Package builder][R14] | Danh sách module/artefact |
| R15 | [PR #954][R15] | Đã merge; nghiên cứu chất lượng hợp nhất |
| R16 | [xt_shard.py][R16] | Shard/weights hiện hữu |
| S01 | [Linux cgroup v2][S01] | Hierarchy, CPU/memory, process lifecycle |
| S02 | [Linux PSI][S02] | Áp lực CPU/RAM/I/O |
| S03 | [Linux proc filesystem][S03] | MemAvailable và telemetry |
| S04 | [WSL configuration][S04] | Memory VM, .wslconfig và restart |
| S05 | [systemd resource control][S05] | CPUQuota, memory thresholds |
| S06 | [Windows Job Objects][S06] | Nhóm process và accounting |
| S08 | [DRF paper][S08] | Fairness nhiều tài nguyên |
| S09 | [GNU Make job slots][S09] | Hợp đồng ngân sách lồng |
| S10 | [Python profiler][S10] | Profiling khác benchmark |
| S11 | [Python command line][S11] | Import time |
| S12 | [Git write-tree][S12] | Identity của index |
| S13 | [Git worktree][S13] | Worktree và index |
| S14 | [Bazel caching][S14] | Rủi ro input/env và cache |
| S15 | [Python unittest][S15] | Class/module fixture và isolation |
| S16 | [Coverage combine][S16] | Gộp dữ liệu theo source filename |
| S17 | [WSL filesystems][S17] | Vị trí dữ liệu và hiệu năng |

[R00]: https://github.com/www-donghanhcungban-org/X-Templates/commit/70ac74db6a2dbc875d67d4d5792af10854cf94db
[R01]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/scripts/xt_cpu_share.py
[R02]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/xt.yaml
[R03]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/docs/autopilot/PLAN-upgrade-2026-11-27.md
[R04]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/docs/adr/0112-machine-cpu-share-tray.md
[R05]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/docs/adr/0113-resource-lease-admission.md
[R06]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/docs/adr/0115-cpu-lease-cancellation.md
[R07]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/.github/workflows/ci.yml
[R08]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/AGENTS.md
[R09]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/framework/templates/git-hooks/pre-commit
[R10]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/.claude/hooks/pre-bash-guard.sh
[R11]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/docs/ops/AUDIT-STATUS.md
[R12]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/scripts/dev-task.sh
[R13]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/scripts/install.py
[R14]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/scripts/xt_pack.py
[R15]: https://github.com/www-donghanhcungban-org/X-Templates/pull/954
[R16]: https://github.com/www-donghanhcungban-org/X-Templates/blob/70ac74db6a2dbc875d67d4d5792af10854cf94db/scripts/xt_shard.py
[S01]: https://docs.kernel.org/admin-guide/cgroup-v2.html
[S02]: https://docs.kernel.org/accounting/psi.html
[S03]: https://docs.kernel.org/filesystems/proc.html
[S04]: https://learn.microsoft.com/en-us/windows/wsl/wsl-config
[S05]: https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html
[S06]: https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects
[S08]: https://www.usenix.org/legacy/events/nsdi11/tech/full_papers/Ghodsi.pdf
[S09]: https://www.gnu.org/software/make/manual/html_node/Job-Slots.html
[S10]: https://docs.python.org/3.13/library/profile.html
[S11]: https://docs.python.org/3.13/using/cmdline.html
[S12]: https://git-scm.com/docs/git-write-tree
[S13]: https://git-scm.com/docs/git-worktree
[S14]: https://bazel.build/remote/caching
[S15]: https://docs.python.org/3.13/library/unittest.html
[S16]: https://coverage.readthedocs.io/en/latest/commands/cmd_combine.html
[S17]: https://learn.microsoft.com/en-us/windows/wsl/filesystems
