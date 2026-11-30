# X-Templates — Ngân sách CPU/RAM cho toàn chuỗi công việc và nhiều phiên

**Ngày nghiên cứu:** 30/11/2026, múi giờ Việt Nam.\
**Phạm vi:** toàn chuỗi chuẩn bị môi trường, phát triển, kiểm tra, commit, CI, đóng gói, phát hành và vận hành; nhiều phiên, repo và worktree trong cùng miền tài nguyên; ưu tiên Linux/WSL2.\
**Snapshot:** phân tích manager ban đầu tại **70ac74db6a2dbc875d67d4d5792af10854cf94db**; mở rộng danh mục đường chạy tại **dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383**.\
**Trạng thái:** nghiên cứu và kế hoạch trong PR nháp; chưa thay mã chạy, cấu hình Windows/WSL, PLAN chính thức, ADR hoặc task state.\
**Yêu cầu cập nhật:** từng phiên đăng ký nhu cầu thực của cả chuỗi; CPU và RAM cùng giới hạn; máy có **≤4 CPU hiệu dụng** chạy từng chuỗi nặng với toàn bộ ngân sách khả dụng; máy **>4 CPU** chia động để mọi phiên tiến triển hợp lý. RAM WSL mong muốn có trần 20 GB cho toàn VM.

## 1. Quyết định kiến trúc đề xuất

Mở rộng **scripts/xt_cpu_share.py hiện có** thành bộ điều phối nhiều tài nguyên theo **phiên → chuỗi công việc → pha → tác vụ con**. Mọi công việc có khả năng dùng ngân sách lớn đăng ký trước khi khởi chạy. Nhận dạng công việc thực, đo nhu cầu và tốc độ theo số worker, rồi cấp phát trong một sổ chung của miền thực thi.

Hai chế độ tách bạch:

| CPU hiệu dụng của miền | Chính sách đích | Quyền sử dụng |
|---|---|---|
| 0 < C ≤ 4 | Một chuỗi nặng hoạt động tại một thời điểm | Chuỗi được quyền dùng đủ C CPU và RAM an toàn còn khả dụng; worker nội bộ vẫn có thể song song |
| C > 4 | Chia động theo nhu cầu và công bằng giữa các phiên | Có phần chia công bằng và phần mượn lúc còn dư; phân bổ lại khi phiên vào/ra hoặc đổi pha |

**Chỉ đạo mới thay đề xuất “một chủ burst” cho máy lớn.** Không để phiên đến trước giữ cố định C−2 trong khi phiên khác có nhu cầu hợp lệ đang chờ. Nếu ngân sách chung là 20 CPU và hai phiên có cùng trọng số, đủ RAM, cùng dùng hữu ích được 10 CPU trở lên, điểm phân chia là khoảng 10/10. Nếu policy máy giữ 2 CPU và ngân sách chung chỉ còn 18, điểm phân chia là 9/9. Nếu một phiên chỉ dùng hiệu quả 2 CPU, phiên kia có thể mượn phần còn lại. Các ví dụ là phép tính chính sách, chưa phải số đo hiệu năng.

Trần tài nguyên không phải số tài nguyên bắt buộc tiêu thụ. Phần mượn chỉ hợp lệ khi có cách trả hoặc điều chỉnh thật. CPU có thể chia thời gian bằng backend phù hợp; RAM đang dùng chỉ được giải phóng khi worker/service giảm hoặc kết thúc. Tối ưu thời gian hoàn thành toàn nhóm, thời gian chờ và độ công bằng; không dùng mục tiêu CPU/RAM luôn 100% làm tiêu chuẩn thành công.

Thứ tự đầu tư:

1. Lập danh mục mọi đường chạy và đo nhu cầu theo pha, bao gồm hậu duệ và service ngoài cây tiến trình.
2. Hoàn thiện registry chung, danh tính phiên/chuỗi, RAM admission, lifecycle và tương thích phiên bản.
3. Giao sớm sửa sampling dưới khóa và đánh thức hàng chờ, giữ baseline để so sánh.
4. Triển khai chế độ tuần tự toàn tài nguyên cho máy nhỏ và chia công bằng có mượn cho máy lớn.
5. Bổ sung adapter worker, checkpoint và accounting; đóng các đường chạy trực tiếp còn hở.
6. Tối ưu lựa chọn worker theo số đo, giảm kiểm tra trùng, weights/batching; mở rộng backend khi có bằng chứng.

Tái sử dụng registry, test selector, shard engine và hệ thống merge hiện hữu. T-5082, T-5069, T-5072 đã có triển khai tại snapshot gốc. Giao thức mới cần một chủ quyết định nguyên tử trong domain; chưa bắt buộc dựng daemon thường trực. [R01][R02][R03]

### 1.1. Điều chỉnh và phạm vi hiệu lực

| Ý tưởng cũ hoặc cách hiểu chưa đủ | Quyết định sau yêu cầu mới |
|---|---|
| Tối ưu riêng lúc commit | Đăng ký mọi chuỗi nặng trong toàn quy trình; git commit thường chỉ là pha cuối nhẹ |
| Một phiên lớn giữ C−2 hoặc 90% | Máy lớn chia công bằng theo nhu cầu; các con số này chỉ có thể là trần chung của profile máy, không là quyền cố định của một phiên |
| Máy 4 CPU chỉ dùng 2 hoặc 3 | Máy ≤4 CPU cấp đủ 1/2/3/4 tương ứng cho một chuỗi; không áp C−1, C−2, 90% hoặc share 2/3 |
| Chỉ gắn nhãn nặng/nhẹ | Hồ sơ định lượng CPU-time, RAM peak, đường cong thời gian theo worker, độ song song hữu ích và độ tin cậy |
| Chia đều mãi theo số cửa sổ đang mở | Chia theo phiên có nhu cầu chạy thực; phiên đang đọc/chờ mạng không giữ CPU nặng |
| Tăng RAM WSL lên 20 GB là đủ | Trần toàn VM + admission theo RAM an toàn + đo cây tiến trình/service |
| Trả lease khi launcher thoát | Chỉ trả phần tài nguyên đã xác minh không còn bị workload sở hữu |
| Fairness nâng cao để sau | Chia công bằng và chống chiếm giữ là yêu cầu của bản đầu trên máy lớn; dự báo lợi ích nâng cao có thể triển khai sau |

Mọi thuật toán và ngưỡng dưới đây là đề xuất cần triển khai và nghiệm thu. Không có tỷ lệ tăng tốc được cam kết trước.

## 2. Hiện trạng đã xác minh

### 2.1. Mốc và nguồn

Đã đọc mã nguồn và tài liệu tại cùng commit 70ac74db. Commit này có thời điểm 30/11/2026, 12:02:11 giờ Việt Nam. PR #954 đã merge ngày 30/11/2026 lúc 11:43:18 giờ Việt Nam; trạng thái nháp còn trong mô tả PR là nội dung cũ. Kế hoạch không tiếp tục coi #954 là PR đang nháp. [R00][R15]

**Đối chiếu trước khi trình PR:** main đã tiến tới `01b1e30e2ca7f55a348080c3f241cff8b8f4cde1` qua [PR #956](https://github.com/www-donghanhcungban-org/X-Templates/pull/956), tại 12:31:43 ngày 30/11/2026, giờ Việt Nam. [Delta so với snapshot nghiên cứu](https://github.com/www-donghanhcungban-org/X-Templates/compare/70ac74db6a2dbc875d67d4d5792af10854cf94db...01b1e30e2ca7f55a348080c3f241cff8b8f4cde1) bổ sung module và kiểm thử sổ lát, cùng danh sách phân phối/typecheck và trọng số shard; không đổi bộ điều phối CPU/RAM, runner hoặc các hook được phân tích. Benchmark triển khai phải ghim lại revision và tập test mới.

**Mở rộng nghiên cứu toàn chuỗi:** đã đối chiếu main tại `dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383` (#957, 13:05:36 ngày 30/11/2026, giờ Việt Nam). Delta từ 01b1e30e sửa sổ lát/worktree và đường thiếu module; không đổi CPU manager, dev-task, xt.yaml, hooks, pack hoặc CI. Danh mục ở §5 dùng mốc mới này; các phát hiện manager ở §2 giữ snapshot gốc. [Q00]

Tài liệu tham chiếu ngày 27/11/2026 ghi host 32 GB RAM, WSL2 14 CPU logic / 12 GB RAM. Chỉ đạo mới thay trần RAM mong muốn bằng 20 GB. Cấu hình đang chạy trên laptop chưa được đọc trực tiếp trong nghiên cứu này.

### 2.2. Những phần đã triển khai

| Thành phần | Hiện trạng tại snapshot | Hệ quả cho kế hoạch |
|---|---|---|
| T-5082, xt_cpu_share.py | Lease CPU nguyên tử, RAM ước lượng khi bật, affinity, cổng tải, ưu tiên PR đầu hàng | Mở rộng thành phần hiện hữu |
| Ngân sách CPU | 14 CPU → reserve 2, usable 12, job đầu 8, job sau tối đa 4 | Chia động và chế độ máy nhỏ cần đổi policy, không chỉ đổi biến môi trường |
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

**I. Chưa có mô hình nhu cầu và chia lại giữa các phiên.** worker_budget chỉ cấp phần còn lại cho requester mới; run áp affinity/XT_JOBS một lần rồi đợi kết thúc. Registry chưa có session demand/target/applied/ack. Grant hiện tại không phải bộ tối ưu theo đường cong tốc độ/RAM của từng pha. Biến môi trường worker chỉ là yêu cầu; adapter của từng tool và cơ chế cập nhật grant mới quyết định được mức dùng thực. Các đường mutation, benchmark, generic executor và service ngoài subtree cần kiểm riêng ở §5. [R01][Q02][Q03]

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

| Phương án | Lợi ích | Hạn chế | Quyết định |
|---|---|---|---|
| Giữ share 2/3 rồi phần còn lại | Đã có code, đường lùi rõ | Phụ thuộc thứ tự tới; thiếu nhu cầu theo pha và chia lại | Baseline/rollback |
| Một chuỗi dùng toàn ngân sách | Dễ kiểm soát peak và tranh chấp | Máy lớn có thể bỏ phí tài nguyên khi chuỗi không dùng hết | Bắt buộc cho C≤4 theo yêu cầu; đối chứng trên máy lớn |
| Chia đều cố định C/N | Dễ giải thích cho việc giống nhau | Phiên idle hoặc bão hòa sớm vẫn giữ phần; không xét RAM | Chỉ là điểm xuất phát trong ca đồng nhất |
| Chia động có trọng số, xét CPU/RAM và cho mượn phần dư | Phù hợp nhiều phiên; trả phần dư khi nhu cầu đổi | Cần profile, checkpoint và backend đúng capability | Phương án đích cho C>4 |
| Tối đa throughput bằng cách luôn ưu tiên job hiệu quả nhất | Có thể giảm tổng thời gian ở một số workload | Có thể bỏ đói job khác, phụ thuộc dự báo | Chỉ dùng lợi ích biên để chọn phần dư trong ràng buộc công bằng |
| Offload sang runner khác | Giảm tranh chấp local nếu đủ điều kiện | Có chi phí chuyển dữ liệu, queue và môi trường | Tùy chọn theo workload/domain |

DRF xét phần tài nguyên chiếm tỷ lệ lớn nhất của mỗi bên khi có nhiều loại tài nguyên. Kế hoạch dùng nguyên tắc này để tránh chia CPU mà bỏ quên RAM. Đây là **heuristic có ràng buộc cho job local**, không tuyên bố giữ đầy đủ định lý DRF khi worker rời rạc, dự báo sai, có ưu tiên hoặc job không thể ngắt. [S08]

Không có một tỷ lệ cố định tối ưu mọi workload. Hai việc có khả năng tăng tốc tuyến tính có thể hoàn tất cả nhóm trong thời gian tương tự dù chạy lần lượt hoặc chia đều; việc có hiệu suất giảm khi tăng worker thường hưởng lợi từ chia sẻ. Điều cần quyết định bằng benchmark là mean/p95 thời gian từ lúc yêu cầu, thời điểm xong cả nhóm và mức chờ lâu nhất, với cùng lượng công việc và chất lượng.

## 4. Mục tiêu và bất biến

### 4.1. Mục tiêu đo được

- Giảm thời gian từ yêu cầu tới hoàn tất của từng chuỗi và của toàn nhóm phiên, tính cả queue.
- Giảm CPU-time cho các kiểm tra tương đương bị thực thi lặp.
- Tăng throughput hữu ích, giữ công bằng và giới hạn starvation ở những checkpoint đã cam kết.
- Ngăn cấp ngân sách CPU/RAM chồng nhau trong phạm vi quản lý.
- Hạn chế swap và độ trễ do thiếu RAM/I/O bằng admission sớm.
- Giải thích được phần chia công bằng, phần mượn, nhu cầu chưa đáp ứng và lý do chờ CPU/RAM/checkpoint/recovery.
- Tự thích nghi theo máy; cấu hình 14 CPU / 20 GB chỉ thuộc profile máy của chủ dự án.

### 4.2. Bất biến phải giữ

- Giữ commit_gate fast/full của từng dự án; core hiện dùng fast. Giữ full gate/CI/release theo chính sách.
- Giữ tập test bắt buộc, coverage core 100% dòng và nhánh, exit code, signal và lỗi discovery/import.
- Không biến thiếu RAM, missing shard, timeout hoặc tác vụ chưa chạy thành pass.
- Không hạ Guard, hook hoặc quyền merge để đạt KPI.
- Một ngân sách cha bao phủ mọi nhánh đồng thời; nhiều child không tạo thêm suất công bằng cho cùng phiên.
- C≤4: đúng một chuỗi nặng hoạt động; C>4: phần mượn không trở thành quyền giữ độc chiếm.
- Sổ chỉ ghi giảm cam kết sau khi backend/worker đã áp dụng thật; RAM của service tồn tại lâu vẫn được tính.
- Chỉ trả ngân sách sau khi xác minh công việc sở hữu tài nguyên đã kết thúc.
- Dữ liệu registry hỏng hoặc không rõ phiên bản không được diễn giải là “trống”.
- Không ghi cứng 20 GB vào mọi dự án; dùng cấu hình máy và discovery.
- Giữ stdlib, tương thích CPython ≥3.13, strict typecheck, quy tắc complexity và line budget của repo.
- Giữ D-610: triển khai core và kiểm fixture phân phối; không tự mở PR nâng các repository đích thật.

Các yêu cầu dự án lấy từ AGENTS, xt.yaml và ADR. [R02][R04][R05][R06][R08]

## 5. Kiến trúc và danh mục toàn chuỗi

Giữ entry point xt_cpu_share.py và dev-task.sh. Bộ điều phối có discovery, telemetry/profile, allocator, registry/queue, supervisor và adapter. Tách module theo trách nhiệm khi cần; một giao thức chung phục vụ mọi repo trong cùng miền.

~~~mermaid
flowchart TD
    A["Phiên và chuỗi đăng ký"] --> B["Xác định pha và hồ sơ nhu cầu"]
    B --> C{"CPU hiệu dụng ≤4?"}
    C -- "Có" --> D["Một chuỗi dùng toàn ngân sách"]
    C -- "Không" --> E["Chia công bằng và cho mượn phần dư"]
    D --> F["Kiểm CPU và RAM nguyên tử"]
    E --> F
    F --> G["Adapter chạy và đo toàn workload"]
    G --> H["Checkpoint hoặc kết thúc"]
    H --> B
~~~

### 5.1. Resource domain và nơi thực thi

Domain là miền cùng quan sát ngân sách, tiến trình và registry: ví dụ một user trong cùng Ubuntu WSL, nhiều repo/worktree. Identity kết hợp boot, user, namespace/cgroup boundary và capability; path khác nhau không chứng minh có máy khác nhau. Hai domain dưới cùng quota cha vẫn có thể tranh nhau.

Đăng ký ở **nơi thực sự chạy compute**. CLI Docker local có thể giao việc cho daemon/BuildKit local, container, Kubernetes hoặc máy remote. Hosted CI của repo chạy trên runner của từng job; không kéo các VM độc lập vào hàng tuần tự của WSL cá nhân. Self-hosted runner dùng chung một máy phải tham gia cùng ngân sách phù hợp; `CI=true` không chứng minh isolation. [W07][W11][Q09]

Một sổ trong WSL không tự kiểm soát Windows, user khác, distro khác hoặc container không phối hợp. Chỉ công bố bảo đảm trong phạm vi đo và cưỡng chế được; muốn phủ host cần coordinator/hạn mức cha tương ứng.

### 5.2. Ba mức bảo đảm

| Mức | Bảo đảm | Điều kiện |
|---|---|---|
| Admission | Tổng cam kết khả thi theo ngân sách và ước lượng đã chốt | Mọi launcher trong domain dùng chung giao thức |
| Tool control | Worker và nhánh con tuân thủ grant/checkpoint | Adapter theo tool/version được kiểm chứng |
| OS enforcement | Giới hạn hoặc chia thời gian cho nhóm workload thực | Backend và delegation phù hợp, gồm service ngoài subtree khi có |

Worker count không phải CPU quota; RAM dự báo không phải hard limit. Status phải hiện cả mức bảo đảm, phần không quản lý được và độ trễ chia lại. Lệnh tùy ý chạy ngoài các launcher được quản lý không tự được bao phủ.

### 5.3. Khi nào bắt buộc đăng ký

Ba lớp dưới đây là **policy đề xuất**, không phải số đo khẳng định mọi lần gọi đều nặng:

- **H — bắt buộc:** họ công việc có thể tạo tải lớn, hoặc lệnh tùy chỉnh chưa chứng minh giới hạn. Đăng ký trước khi chạy; cache hit hợp lệ có thể kết thúc nhanh.
- **C — có điều kiện:** được đi đường nhẹ khi hợp đồng tool, scope đầu vào, cấu hình và profile còn hiệu lực chứng minh giới hạn nhỏ. Thiếu bằng chứng chuyển H trước khi khởi chạy.
- **L — nhẹ:** thao tác điều khiển/đọc có phạm vi hữu hạn; nếu phát sinh tác vụ con nặng, child phải xin ngân sách trước khi chạy.

Không chờ CPU lên 90% hoặc RAM gần hết mới đăng ký. Không dùng tên alias, số file, một cờ môi trường tự khai hoặc số giây đơn lẻ làm tiêu chuẩn duy nhất. Áp concurrency/rate budget cho tổng các việc nhẹ để hàng trăm child “nhẹ” không trở thành đường vượt quản lý. Resource class không thay quyền thực thi, guard hay phê duyệt phát hành.

### 5.4. Danh mục công việc cần quản lý

| Đoạn quy trình | Lớp mặc định | Thành phần ngân sách và ranh giới đăng ký |
|---|---|---|
| Đọc/sửa file nhỏ, xem status/plan/PR | L | Chỉ thao tác hữu hạn; index/generate lớn là job riêng |
| Bootstrap, cài dependency sạch/cache lạnh | H | Resolver, giải nén, hash, lifecycle script, wheel/native build; đăng ký trước install có thể sinh compute [W01][W02][W03] |
| Kiểm cache/dependency metadata | C | Kiểm scope và script thực; cache ấm không tự chứng minh nhẹ |
| Lint/typecheck/phân tích toàn dự án | H | Parser, AST/type graph, dependency closure, workers [W04] |
| Format/syntax một file | C | Tool/plugin có thể mở rộng tới toàn project; format toàn repo đánh giá lại |
| Test suite, integration, coverage | H | Worker, fixture, DB/app, subprocess, gộp coverage; test đơn nhỏ có thể C |
| Mutation, fuzz, ma trận test | H | Fan-out và lượt lặp; giới hạn cả số child lẫn ngân sách mỗi child |
| Browser E2E/visual | H | Browser theo worker, app/DB, video/trace/screenshot; tính cả setup/teardown [W05] |
| Compile/link, bundle/minify, codegen, build tài liệu | H | Phân biệt compiler, linker hoặc các pha ít song song; native thread pools cũng phải nhận budget |
| Watch/dev server | C | Initial build/rebuild nặng đăng ký; RAM thường trú được tính riêng khi idle |
| Docker/BuildKit build, import/export, nhiều kiến trúc | H | Đăng ký daemon/builder thực, layer/compression và child build; giới hạn số step không thay quota của từng step [W07][W08] |
| Security scan, CodeQL, SBOM/index toàn kho | H/C | Full history/database/analysis là H; API/metadata nhỏ là C; một số scan có bước build [W09] |
| Git commit thường, rev-parse/status/diff nhỏ | L/C | Hook có gate thì gate là H; command lớn/full tree đánh giá scope |
| Clone/fetch/push lớn, gc/repack/index-pack/bundle | H/C | Pack, delta, nén/hash và hook; thread count có thể làm tăng RAM; không coi mọi push là chỉ chờ mạng [W10] |
| Đóng gói/archive/release verification | H/C | Theo dữ liệu và thuật toán thực; script publish có thể gọi build [W01] |
| Deploy/preview/rollback smoke/acceptance | H/C | Build/test local, client transfer, service/DB ở đúng domain; quyền deploy được xét riêng |
| CI gates/shards/release | H ở runner | Registry theo máy/miền chạy job; remote wait local là L [W11] |
| Migration/import/reindex/backup/restore DB lớn | H | Server DB và client nén/transfer; hai phía có thể khác domain [W12][W13] |
| Load/performance/soak test | H | Generator và target, CPU/RAM/I/O; cô lập thí nghiệm khi cần, không ép generator bão hòa làm sai phép đo [W14] |
| Suy luận local, embeddings, semantic indexing | H | Runtime/model resident, batch, preprocessing; GPU/VRAM là ngân sách riêng nếu có [W15][W16] |
| API remote, đợi CI/approval/network | L tại client | Chỉ nhả compute ở checkpoint đã xác minh; preprocess/download giải nén lớn là pha H riêng |
| Cleanup/cache eviction/maintenance lớn | C | Scope scan/delete/archive; không tự flush cache cả máy để cải thiện biểu đồ |

Install là ví dụ cần theo dõi cả chuỗi: thời gian tải mạng có thể nối ngay sang native build. Adapter chưa kiểm soát được ranh giới thì giữ reservation của pha đó; không nhả rồi để script tự chuyển sang compute không qua admission.

### 5.5. Đường chạy thực tế của X-Templates

| Đường hiện hữu | Kết luận tại snapshot mới | Việc phải làm |
|---|---|---|
| dev-task gate/gate-fast/gate-par/test/shard/lint/typecheck/build/e2e | Đã đi qua manager; gate-par chia ngân sách con ở mức hiện có | Mở rộng session/chain/phase; giữ gate semantics [Q01][Q02] |
| setup/bootstrap | Chưa ở danh sách wrapper, có thể cài/build dependency | Bọc trước đường nặng, không gắn nhãn mọi setup đều compile [Q02] |
| run_gate_shell | Generic executor chưa tự acquire; loop/blueprint/floor/stage/release có thể gọi vào | Chặn tại biên thực thi, kế thừa lease đã xác minh, giữ mã thoát/evidence [Q03] |
| mutate-guard | ThreadPoolExecutor theo args.jobs, direct path chưa nhận XT_JOBS | Adapter và registration cho execution; --list vẫn nhẹ [Q03] |
| test-weights trực tiếp | Chạy test tuần tự để đo trọng số; wrapper dev-task đã có | Bọc đường trực tiếp; giữ tính hợp lệ thí nghiệm, không ép song song [Q02][Q03] |
| perf sample/trial, field-export | Gọi subprocess/lặp workload trực tiếp; field-check nhỏ | Đăng ký experiment hoặc pha thực, ghi grant và interference [Q03][Q04] |
| autonomy-bench | Duyệt corpus fixture chính sách và file tạm | Profile theo corpus; không mô tả thành inference hay tải app thật [Q03] |
| Core build | xt.yaml gọi xt.py stats, chỉ thống kê metadata | Phân loại theo command thực, không áp profile biên dịch [Q01][Q03] |
| Core pack/install/upgrade | Pack dùng ZIP_STORED; installer copy/render; upgrade gọi blueprint-status không --run | Profile đọc/hash/copy theo scope; không giả định tự chạy full build/test sản phẩm [Q05][Q06] |
| Pack web-api-ts | Build tạo tar/gzip và hash, không compile TypeScript; Vitest chưa nhận XT_JOBS | Adapter worker theo version và profile đóng gói thực [Q07][Q10] |
| Pack preview/Docker Compose | Build/save/load/compose ngoài cây CLI; compose chưa có CPU/RAM limit | Theo dõi builder/container ID, owned/shared service và đúng domain [Q08][Q11] |
| App serve, DB, watch, daemon | Có process/service sống dài hơn command khởi chạy | Tính RAM tồn tại lâu; active burst đăng ký, idle không giữ toàn CPU |
| loop run/API/merge polling | Có thể chủ yếu đợi remote; local child mới dùng compute | Giữ record phiên, chỉ cấp lease cho nhu cầu thực [Q03] |
| CI hosted hiện tại | Có nhiều shard/job trên runner riêng; manager có đường bỏ qua khi CI | Khai báo isolation rõ; shared self-hosted cần chung allocator, không tin riêng CI=true [Q09][R01] |

Đây là kiểm đường thực thi, chưa phải kết quả đo CPU/RAM cho từng command. Native Node/Go/Rust/Make và thư viện tạo thread có parallel defaults riêng; đặt XT_JOBS không tự điều khiển tất cả. Registry mới phải đi cùng adapter đã kiểm chứng. Existing lint batching, shard weights, gate-par và evidence reuse được giữ.

## 6. Định lượng nhu cầu và phân bổ CPU/RAM

### 6.1. Ngân sách chung và chế độ máy nhỏ

CPU hiệu dụng C là mức nhỏ nhất của affinity/cpuset và quota được xác minh, xét cgroup cha. Giữ quota dạng phân số; không lấy số CPU host làm ngân sách của container.

| C hiệu dụng | Chế độ | CPU được quyền dùng của một chuỗi nặng |
|---|---|---|
| 0,5 / 1,5 / 2,5 / 3,5 | serialized_full | Đủ 0,5 / 1,5 / 2,5 / 3,5 tương đương; quota phân số giữ nguyên |
| 1 / 2 / 3 / 4 | serialized_full | Đủ 1 / 2 / 3 / 4; chỉ một chuỗi nặng trong domain |
| >4 | fair_shared | Phần chia công bằng cộng phần mượn hợp lệ trong ngân sách chung |

Ở serialized_full, không giữ một phần CPU cố định cho chuỗi nặng thứ hai; PR-head không tạo thêm slot. “Toàn bộ RAM” nghĩa quyền dùng tới headroom an toàn sau hệ thống, workload ngoài quản lý và RAM service đã dùng/cam kết. Không malloc trước toàn RAM, không cấp 20 GB riêng cho từng phiên, không vượt quota cha. Control/status/cancel/heartbeat nhẹ vẫn chạy được. Công việc ngoài domain vẫn có thể tranh CPU; đây không phải độc quyền toàn máy vật lý.

Ở fair_shared, xác định **B_CPU = ngân sách CPU chung của domain**. Trần C−2/90% nếu profile máy chọn giữ lại chỉ áp cho B_CPU, không cho riêng phiên đầu. Profile tham chiếu 14 CPU có thể bắt đầu với B_CPU=12 để so baseline; profile throughput có thể thử tới C nếu đáp ứng độ phản hồi và điều kiện máy. Không mặc định mọi máy 20 CPU chỉ được dùng 18.

Worker là đơn vị thực thi, CPU là năng lực theo thời gian. Một worker vẫn có thể chạy dưới quota 0,5 CPU; tool tuần tự có thể chỉ dùng 1 dù entitlement là 4. Đủ CPU không bỏ qua RAM. Khi C đi qua ngưỡng 4, chuyển mode ở checkpoint/drain: C giảm từ 5 xuống 4 khi nhiều chuỗi sống thì dừng admission mới và chuyển TRANSITION_DRAIN; không ghi “đã tuần tự” trước khi thực tế chỉ còn một chuỗi.

### 6.2. “Nặng bao nhiêu” là hồ sơ nhiều chiều

Không gom mọi nhu cầu thành một điểm nặng duy nhất. Mỗi **pha** cần hồ sơ dưới đây, rồi ghép thành chuỗi có quan hệ trước/sau và song song:

| Trường | Đơn vị/ý nghĩa | Dùng để quyết định |
|---|---|---|
| CPU work | CPU-second của toàn workload | Tổng lượng xử lý; khác thời gian chạy thực |
| C_min / C_useful / C_max | CPU tương đương, độ song song hữu ích, giới hạn tool | Mức tối thiểu khả thi, điểm nên cấp, trần có thể dùng |
| T(w), throughput(w) | Thời gian/tốc độ tại w worker và grant đã ghi | Cấp thêm worker có thực sự rút ngắn công việc không |
| M_fixed, M(w), service footprint | MiB/GiB, peak hoặc upper estimate có margin | Admission và chọn worker cùng CPU |
| Scope và cache | Số/nhóm test, dữ liệu, graph, cache lạnh/ấm | Phân biệt hai lần chạy cùng tên nhưng chi phí khác |
| I/O, PSI, throttling | Dữ liệu quan sát và thời gian bị chậm | Nhận biết bottleneck ngoài CPU, tránh thêm worker gây thrash |
| Remaining work | Nhóm/batch còn lại, khoảng thời gian dự báo | Ước lượng lợi ích/độ trễ; unknown phải hiện rõ |
| Malleability | Có đổi worker được không, checkpoint ở đâu, thời gian tới checkpoint | Khi nào phần mượn có thể trả thật |
| Provenance/confidence | Tool/runtime/config/hardware, số mẫu, tuổi profile, sai số | Chấp nhận profile hoặc dùng fallback bảo thủ |

Ví dụ giả định: một pha có 80 CPU-second và chạy 20 giây thì mức CPU thực dùng trung bình khoảng 4 CPU tương đương. Con số đó chưa chứng minh cấp 8 CPU sẽ còn 10 giây: có thể bị giới hạn bởi phần tuần tự, I/O hoặc dependency. Phải đo T(w) ở các mức hợp lệ. Job đang bị quota 9 CPU không tự có useful demand chỉ 9; dùng backlog/parallelism và đường cong đo, nếu không nó có thể không bao giờ tăng lại khi đối thủ kết thúc.

Với pha nối tiếp, không cộng mọi peak RAM thành một reservation giữ suốt chuỗi. Lấy nhu cầu của pha sắp chạy cộng service còn sống; với nhánh đồng thời phải cộng nhu cầu đồng thời và xử lý phần chia sẻ đúng phạm vi. Phần công việc còn lại có thể dự báo để lập lịch, nhưng không giữ tài nguyên cho mọi pha tương lai.

### 6.3. Đo, học profile và xử lý lần đầu

Ưu tiên accounting toàn nhóm: CPU-time của workload, peak memory cùng phạm vi, wall time và số worker/grant thực. Khi backend có số đo cgroup, dùng chúng với capability detection; fallback process tree phải hiện giới hạn, đặc biệt service ngoài subtree và bộ nhớ dùng chung. Không lấy max RSS một process làm peak cả job. [S01][S03]

Khóa profile tối thiểu gồm project/task/phase, command và config digest, runtime/tool/dependency version, nhóm/kích thước input, trạng thái cache, hardware/quota class và adapter version. Profile hiệu năng không thay identity receipt kiểm tra đúng đầu vào ở §9.

Quy trình đề xuất:

1. Lần đầu: profile từ adapter đáng tin + giới hạn bảo thủ; unknown không được coi RAM vô hạn. Nếu không dự báo nổi mức tối thiểu an toàn thì chờ/khai rõ cần profile, không bỏ admission.
2. Đo ngay trong các lần chạy công việc thật; không chạy cả suite nhiều lần trước mọi commit chỉ để lập lịch.
3. Lưu T(w), CPU-time, peak, lượng việc hoàn thành và interference; mẫu ít ghi confidence thấp, không gọi một peak là p95 tin cậy.
4. Thử 1/2/4/... worker khi tài nguyên cho phép trong benchmark kiểm soát, rồi chọn điểm có lợi cho toàn nhóm. Không ngoại suy tuyến tính RAM/tốc độ tới mức chưa kiểm chứng.
5. Đổi tool/input class/cache/hardware đáng kể thì hạ độ tin cậy hoặc invalidation; cập nhật dự báo, biên an toàn và lỗi ước lượng sau run.

M(w) có thể bắt đầu bằng M_fixed + w × M_worker + M_services, nhưng đây là mô hình gần đúng. Cache, shared memory, browser, linker và native allocator có thể phi tuyến; dữ liệu thực quyết định envelope. Peak của run bị quota/pressure lớn cần gắn nhãn điều kiện, không dùng như mẫu độc lập không nhiễu.

### 6.4. RAM admission đồng thời với CPU

Ba lớp RAM: trần toàn WSL/VM; ngân sách quản lý; reservation của workload/phase. memory=20GB là trần VM theo nhu cầu, không bảo đảm Windows còn trống đúng 32−20 GB. [S04]

~~~text
H = min(MemAvailable đúng miền,
        headroom ở cgroup hiện tại và từng ancestor có giới hạn,
        headroom của hạn mức bổ sung đã xác minh)

U = tổng reservation gốc max(0, reservation_i − observed_owned_usage_i)
RAM_for_new_work = max(0, H − RAM_reserve − U)

Một ứng viên chỉ khả thi nếu đồng thời:
  CPU_cost(ứng viên) vừa ngân sách áp dụng;
  phần RAM cam kết tăng thêm ≤ RAM_for_new_work;
  worker/parallelism/capability của tool cho phép;
  mode, fairness và checkpoint cho phép.
~~~

H đã phản ánh RAM đang dùng. Chỉ trừ U theo công thức khi usage per-job đủ mới, cùng phạm vi, không double-count child/service. Chưa có số đo thì giữ fallback bảo thủ hiện hữu và ghi rõ mức underutilization; không xóa toàn bộ reservation khỏi phép tính. “Phần tăng thêm” xét cả reservation cũ của cùng job, không cấp lại nguyên gói như job mới.

Không đủ RAM cho fixed overhead + một worker thì chờ hoặc báo không thể vừa. Không dùng max(1, ...) để ép chạy. Quota hoặc memory limit cha giảm thì dừng admission mới, cập nhật target và drain thật; không chỉnh sổ thành đủ trong khi workload cũ vẫn sống.

RAM dùng để **so fairness** là dung lượng quản lý trong cùng epoch, có định nghĩa ổn định và accounting phù hợp; không dùng headroom còn trống thay mẫu số vì headroom tự giảm khi cấp việc. Admission vẫn dùng headroom mới nhất và cam kết chưa dùng. Nếu chưa tính được RAM share đáng tin, báo fairness CPU + RAM admission bảo thủ, không nhận đủ đa tài nguyên.

### 6.5. Chia công bằng giữa các phiên trên máy lớn

Đơn vị chia cấp ngoài là phiên đã xác minh, không phải số process. Nhiều chuỗi/child của một phiên cùng dùng phần của phiên đó. Phiên idle có record nhưng không giữ CPU; phiên cần RAM chưa vừa vẫn được ghi nhận trong hàng chờ và aging.

Với CPU là bottleneck, cùng mức ưu tiên và RAM đủ, nền dễ kiểm chứng là **weighted max-min theo nhu cầu**:

~~~text
cpu_target_i = min(cpu_useful_demand_i, lambda × weight_i)
Chọn lambda để phân phối hết B_CPU mà các nhu cầu hợp lệ có thể dùng.
Trọng số mặc định của các phiên ngang quyền = 1.
~~~

Khi RAM cũng ràng buộc, xét nhu cầu dưới dạng các ứng viên worker/batch khả thi. Chỉ số định hướng cho một phiên trong lúc giải bài toán phân bổ:

~~~text
dominant_share_i = max(cpu_target_i / B_CPU,
                       committed_memory_i / B_RAM) / weight_i
~~~

Ưu tiên nâng phiên có share thấp/thiếu phần đã cam kết, với aging cho waiter; mỗi bước phải vừa cả CPU/RAM. Fixed memory, granularity và job không ngắt được có thể không cho các share bằng nhau. Ghi target cùng grant đã áp dụng và lý do lệch; không tuyên bố đây là DRF lý tưởng. Tổng reservation gốc được tính một lần; sublease chỉ chia trong parent. [S08]

cpu_target trong công thức là phương án allocator đang xét, không phải bằng chứng phiên đã được phục vụ. Fairness deficit/aging qua thời gian dùng grant đã xác nhận và CPU service thực đo, cùng RAM còn cam kết; một phiên target=9 nhưng applied=0 vẫn là phiên chưa được phục vụ. Không trộn target tương lai với accounting lịch sử.

Ví dụ tính toán riêng với **pool quản lý 18 CPU / 18 GiB**, đã loại dự phòng và overhead, không phải mặc định của WSL 20 GB:

| Phiên | Chi phí giả định mỗi worker | Một phân bổ khả thi | Phần tài nguyên chi phối |
|---|---|---|---|
| A | 1 CPU + 0,5 GiB | 12 worker = 12 CPU + 6 GiB | max(12/18, 6/18) = 2/3 |
| B | 1 CPU + 2 GiB | 6 worker = 6 CPU + 12 GiB | max(6/18, 12/18) = 2/3 |
| Tổng | — | 18 CPU + 18 GiB | Vừa cả hai điều kiện |

Chia 9/9 worker trong ví dụ này cần 22,5 GiB nên không khả thi. Phân bổ 12/6 minh họa vì sao công bằng đa tài nguyên không luôn là CPU bằng nhau. Dữ liệu thực còn phải tính fixed/service memory, envelope và khả năng tăng tốc.

Thuật toán thực dụng cho bản đầu:

1. Thu thập phiên/pha READY, lượng việc còn lại, min/useful/max, RAM và checkpoint; xác minh live grants và telemetry.
2. Chọn tập có thể chạy đồng thời với RAM tối thiểu, theo lượt công bằng và aging. Nếu mọi phiên không cùng vừa RAM thì một số phải xếp hàng; không hứa mỗi phiên luôn có 1/N RAM.
3. Cấp mức khả thi ban đầu, rồi tăng từng quantum/batch theo thiếu hụt phần công bằng. Dừng khi CPU, RAM, I/O hoặc parallelism đạt giới hạn.
4. Phân phối phần dư cho phiên còn dùng hữu ích; ưu tiên lợi ích tăng thêm đã đo khi không vi phạm fairness/aging. Khi chưa có T(w) đáng tin, dùng round-robin công bằng, không bịa dự báo.
5. Ghi generation, target, phần mượn, cam kết RAM và capability nguyên tử; áp thay đổi qua backend/adapter. Chỉ tăng grant bên nhận sau khi giảm phía nhả đã có hiệu lực hoặc backend chia CPU đã xác nhận.
6. Tính lại khi phiên tới/rời, pha đổi, batch xong, capacity/pressure đổi; polling chỉ là fallback. Hysteresis/cooldown tránh đổi worker liên tục.

Để không bỏ đói job RAM lớn, sau ngưỡng chờ đã chốt, dừng backfill có thể kéo dài việc giải phóng lượng RAM cần cho job đó. Job nhỏ chỉ lấp chỗ trống nếu hoàn tất/nhả trước reservation bảo vệ đã cam kết; không liên tục nhét job mới khiến job lớn không bao giờ vừa. Job vượt tổng capacity phải báo không khả thi, không chờ vô hạn. Backfill theo thời lượng và reservation bảo vệ có tiền lệ trong scheduler thực tế; ở đây chỉ mượn nguyên tắc, không thêm Slurm làm dependency. [W18]

### 6.6. Phần mượn, CPU chia thời gian và RAM không thu hồi trên giấy

Phần chia công bằng là target trong tập nhu cầu hiện tại, không phải CPU vật lý cố định. Phần mượn dùng được khi chưa có người cần, nhưng có điều kiện hoàn trả. Tách hai vòng điều khiển:

- **CPU:** trên backend phù hợp, parent giới hạn tổng ngân sách và sibling weights chia thời gian giữa các phiên hoạt động; child nhàn cho bên khác dùng phần dư. Per-child quota nếu dùng phải cập nhật theo target, tránh cap cố định làm CPU dư bị bỏ phí. Kernel mô tả weights là cơ chế work-conserving; weights không thay RAM admission. [S01][S05]
- **Worker/RAM:** thay mức song song tại batch/checkpoint mà adapter hỗ trợ; worker cũ kết thúc rồi mới nhả phần RAM tương ứng. Không kill test, freeze process giữ lock hoặc hạ memory limit như cách chia lại thông thường.

Trọng số ưu tiên phiên trong policy khác trọng số CPU-time của backend. Adapter phải ánh xạ CPU targets hợp lệ sang weights/quota thích hợp; không mặc định hai policy weight=1 luôn đòi hai CPU shares bằng nhau khi RAM đã làm target khác. Đồng thời kiểm cpuset/affinity thực cho phép đạt share và mượn phần dư, tránh kế thừa pinning cũ khiến đổi weight không có hiệu lực mong muốn.

Không có backend chia CPU thời gian thì chỉ hứa fairness ở checkpoint có thể thực hiện. Một command không có checkpoint/worker control có thể giữ phần tới khi kết thúc; trước khi cho mượn phải ghi rõ giới hạn này, ưu tiên batch hữu hạn hoặc profile bảo thủ. Một daemon nhỏ được chọn sau này cũng không tự tạo checkpoint cho lệnh tùy ý.

Backend OS cho phép giảm entitlement CPU của một job đang có nhiều worker mà không nhất thiết kill worker; RAM những worker đó vẫn được giữ trong sổ cho tới khi giải phóng. Nếu RAM chưa đủ cho phiên mới thì nó vẫn chờ RAM. Khi chưa thể cho phiên đó runnable, bên đang chạy được mượn CPU nhàn để sớm hoàn tất/nhả RAM; không ép xuống target danh nghĩa rồi bỏ trống phần CPU còn lại. Grant mục tiêu, grant đang hiệu lực và workers đang drain phải được hiển thị riêng.

### 6.7. Ví dụ 20 CPU và mục tiêu nhanh toàn diện

Giả sử B_CPU=20, các phiên ngang quyền, profile/capability hợp lệ và RAM đủ; bảng là ví dụ thiết kế:

| Nhu cầu thực | Phân bổ hợp lý | Lý do |
|---|---|---|
| A và B đều dùng hiệu quả ≥10 CPU | Khoảng 10/10 | Điểm công bằng cho workload CPU tương tự |
| A chỉ dùng hữu ích 2, B dùng được ≥18 | 2/18 | Không giữ 8 CPU nhàn cho A |
| Chỉ A READY và dùng được 20 | Tới 20, phần vượt share khi có cạnh tranh là phần mượn | Tận dụng lúc không có nhu cầu khác; phải có cơ chế chia lại |
| B tới khi A đang dùng phần mượn | Target mới theo nhu cầu; áp CPU share/quota hoặc chờ checkpoint có ghi rõ | Không mặc định người tới trước giữ 18 mãi |
| A bão hòa ở 6, B ở 8 | 6/8; còn 6 có thể dùng cho việc đủ điều kiện khác | Không tạo worker vô ích để đạt 100% |
| RAM chỉ đủ một pha lớn | Chạy pha đó và bảo vệ lượt job đang chờ | CPU dư không làm RAM xuất hiện |
| Một phiên chỉ chờ CI remote | Không giữ local heavy CPU | Chuỗi còn record; resume local phải xin lại |

Nếu B_CPU=18 do policy máy, hàng đầu trở thành 9/9; không chia 18 cho A rồi coi B chỉ có phần còn lại của máy. Ngược lại, 18/2 có thể đúng nếu B thực sự chỉ cần 2. Công bằng được xét cùng nhu cầu, khả năng tăng tốc và thời gian đã nhận tài nguyên.

Thử nghiệm minh họa, không phải benchmark repo: T(10)=60 giây và T(20)=50 giây cho hai job giống nhau. Chạy lần lượt ở 20 cho thời điểm xong 50/100 giây, trung bình 75; chia 10/10 cho cả hai xong ở 60, trung bình 60. Với tăng tốc tuyến tính hoàn hảo, thời điểm xong cả nhóm có thể bằng nhau và chạy job ngắn trước có lợi về trung bình. Vì thế không hứa một policy thắng mọi chỉ số; chốt ưu tiên công bằng/latency/throughput trước khi chọn từ số đo.

### 6.8. Điều khiển theo áp lực và lợi ích

CPU bận cao mà throughput còn tốt không phải lỗi cần chặn. PSI đo thời gian bị trì hoãn vì thiếu tài nguyên, khác utilization. [S02] Dùng pressure, headroom, throttling, swap và throughput để quyết định:

- Memory pressure bền hoặc headroom giảm: dừng admission mới, giảm nhu cầu batch sau; giữ lỗi tài nguyên đúng semantics.
- I/O pressure tăng và tiến độ giảm: giảm nhóm cùng I/O dù CPU còn trống.
- Thêm worker không giảm thời gian đáng kể: dừng tăng, chuyển phần dư cho job khác có lợi.
- Phục hồi ổn định: thử tăng một bước ở checkpoint, không đổi theo từng mẫu nhiễu.

Thời gian còn lại là dự báo có khoảng bất định. Không dùng việc tự khai “sắp xong” để vượt hàng vô hạn. Fairness/aging là ràng buộc; lợi ích biên là cách sử dụng phần linh hoạt, không thay toàn bộ hàng chờ.

## 7. Registry, đăng ký từng phiên và vòng đời

### 7.1. Đăng ký tự động và ba lớp danh tính

Mỗi phiên độc lập được launcher/hook đăng ký hoặc gắn lại session identity đã xác minh. Người dùng không cần nhập tay trước từng lệnh. Có ba đối tượng khác nhau:

1. **Session record:** danh tính gốc, trạng thái và tổng nhu cầu; đơn vị chia công bằng. Phiên chưa có việc READY không giữ CPU nặng.
2. **Chain record:** cả chuỗi và quan hệ dependency/phase; tồn tại cả khi chờ tài nguyên hoặc remote.
3. **Lease/sublease:** quyền tài nguyên đang hiệu lực cho đoạn chạy và các child; không cấp trùng cha/con.

CLI trực tiếp không có session context nhận root identity theo hợp đồng launcher. Child kế thừa phải kiểm parent/domain/owner/generation, không tin biến môi trường đơn lẻ. Mở thêm process/chain trong cùng phiên không tạo phần chia mới. Session ID không phải ranh giới bảo mật chống người dùng cố ý khai nhiều phiên; nếu cần công bằng theo người/project phải thêm cấp principal phù hợp, không suy diễn từ PID.

Tất cả phiên cần đăng ký để hệ thống biết active, READY, WAIT_EXTERNAL và nhu cầu sắp tới. Tuy nhiên **không chia theo số cửa sổ mở** và không giữ trước ngân sách cho phiên đang suy nghĩ/đọc. Session registration khác resource admission.

### 7.2. Khóa ngắn, quyết định nguyên tử

Sampling chờ, đọc process chậm và lệnh ngoài đều ở ngoài khóa. Trong khóa: đọc state, xác minh domain/schema/owner, kiểm telemetry freshness, tính vector target cho tập phiên, kiểm CPU/RAM và ghi allocation epoch nguyên tử. Không sleep hoặc chờ workload trong flock.

Mọi cập nhật áp grant phải gắn generation và acknowledgement. Một transaction giữ reservation cũ cho tới khi có bằng chứng giảm thực; transaction khác không dùng trước phần pending reclaim. CPU backend dùng weights được mô tả theo mô hình riêng: tổng fair targets nằm trong pool, parent cap ràng buộc tổng CPU thực; các **ceiling có thể chồng** không được cộng như reservation độc quyền. RAM reservation vẫn cộng theo mức cam kết thực.

Giữ một authority quyết định ở mỗi epoch, dù là lock cùng state hoặc một coordinator được bầu. Supervisors/clients nhận thông báo và fallback polling có giới hạn. Cần kiểm owner mất giữa tính target, áp backend và ack; process/state cũ không được tự cấp chồng. Thiết kế daemon hay không chốt sau khi đo độ phức tạp, không bắt buộc một service thường trực chỉ để tạo sổ.

### 7.3. Hợp đồng dữ liệu đề xuất

| Nhóm | Trường cần thiết |
|---|---|
| Phiên bản/phạm vi | schema, protocol capability, domain, boot identity, allocation epoch/generation |
| Danh tính | session/chain/lease/parent ID; owner PID/start identity; process group/cgroup; nonce |
| Nhu cầu | task/phase, READY hoặc đang đợi dependency; min/useful/max CPU, M(w), profile version/confidence, remaining work |
| Phân bổ | fair target, applied CPU grant/ceiling, borrowed CPU, worker cap thực, committed RAM, observed usage và timestamp, pending reclaim/ack |
| Thực thi ngoài subtree | builder/container/service ID, domain, owned/shared, reference count và cách accounting |
| Lịch | ticket/time, weight/priority có giới hạn, fairness deficit, aging, queue/runtime deadline riêng |
| Input/evidence | manifest, snapshot/candidate identity khi cần; không chứa secrets hoặc toàn bộ environment |
| Capability | CPU backend, worker resize, checkpoint, memory accounting, containment, giới hạn tốt nhất có thể |
| Vòng đời | trạng thái chuỗi, trạng thái lease, outcome và bằng chứng drain tách riêng |

Generation/fencing từ chối cập nhật cũ, nhưng không làm process cũ tự biến mất. Trạng thái “xong lệnh” và “đã trả tài nguyên” là hai sự kiện khác nhau.

### 7.4. Hàng đợi, ưu tiên và phân chia lại

Mặc định phiên ngang quyền có weight=1. Commit tương tác/PR-head có thể nhận weight hoặc ưu tiên bắt đầu **có giới hạn và có ADR**, không thêm slot trong mode ≤4 và không bỏ đói mọi phiên thường. Priority/FIFO/aging xử lý thứ tự và chờ; không thay allocator định lượng ở §6.

Trong cùng lớp dùng ticket FIFO; ghi fairness trên cửa sổ thời gian để công việc đến sau không luôn chịu thiệt. Aging và cơ chế bảo vệ job RAM lớn áp ở checkpoint. Thời gian/quantum chỉ chốt sau baseline, test dùng clock/events giả thay sleep thời gian thực.

Đánh thức khi đăng ký READY, release, đổi phase/demand/capacity hoặc generation. Không giữ backoff 30 giây trong khi grant đã trả mà waiter chưa biết. Đo ready→target→applied riêng; không báo đã chia lại chỉ vì JSON đổi.

### 7.5. Vòng đời chuỗi và checkpoint

~~~text
REGISTERED → QUEUED → ADMITTED → RUNNING_PHASE → CHECKPOINT
  CHECKPOINT → RUNNING_PHASE                 (đổi pha trong grant)
  CHECKPOINT → WAIT_EXTERNAL → RESUME_QUEUED  (nhả compute thật, xin lại khi cần)
  RUNNING_PHASE/CHECKPOINT → DRAINING → RELEASED
  lỗi/hủy/crash → DRAINING hoặc RECOVERY_REQUIRED → RELEASED sau xác minh
~~~

Trong mode máy nhỏ, các pha kế nhau thuộc cùng đoạn heavy không nhường slot chỉ vì đo thấy CPU thấp; chỉ chuyển lượt tại kết thúc hoặc checkpoint nhả quyền rõ ràng. Khi WAIT_EXTERNAL/resume, chuỗi trở lại hàng chờ theo policy, không tự lấy grant cũ. Thao tác nhẹ điều khiển/hủy không cần heavy permit.

Được vào WAIT_EXTERNAL khi adapter xác nhận không còn child/external compute dùng grant cũ. Service idle còn sống phải giữ reservation RAM riêng hoặc chuyển ownership nguyên tử. Không tự coi network wait là checkpoint: install có thể chuyển sang compile ngay sau download. Remote CI/API wait được nhả compute local khi điều kiện này đạt; snapshot/dependency đổi trong thời gian chờ phải được kiểm lại lúc resume.

Không suspend/freeze lệnh đang giữ lock để giả lập checkpoint. Git index/worktree locks và resource lease là hai loại khóa khác nhau; quy định thứ tự, không giữ khóa sửa dữ liệu trong lúc xếp hàng tài nguyên tạo vòng chờ. Sau khi nhận tài nguyên phải kiểm lại snapshot phù hợp.

### 7.6. Kết thúc, service và phục hồi

Supervisor xét thành công/lỗi/hủy/deadline, launcher crash và normal leader exit còn hậu duệ. Có containment thì xác minh phạm vi rỗng; chỉ process group thì công bố giới hạn, dùng start identity và danh sách đã biết. SIGKILL, TTY, setsid và khoảng ACQUIRED/SPAWNING chưa ghi identity phải có recovery riêng.

Docker/BuildKit, browser service, DB hoặc runtime local có thể sống ngoài subtree. Adapter theo dõi ID thực và ownership; command CLI thoát chưa có nghĩa job hoàn tất. Shared service chỉ tính một lần ở cấp domain, phân bổ attribution có hợp đồng; refcount không tự chứng minh service hết việc. Không dừng hoặc thu hồi service của bên khác. Daemon giữ RAM sau lệnh là nhu cầu thường trú, không thành RAM đã trả. [W06][W07][W16]

Heartbeat/TTL hết hạn kích hoạt xác minh, không cấp lại tự động. Orphan chưa rõ thì quarantine reservation và báo recovery; không kill theo PID trùng. Cancellation giữ exit/signal semantics và chỉ giải phóng phần đã được chứng minh.

### 7.7. Tương thích phiên bản

Dùng registry/entry point hiện hữu; không mở sổ v2 độc lập rồi để client v1 vẫn cấp trên sổ cũ. Migration: dừng admission mới, drain workload cũ, nâng hoặc vô hiệu hóa có hiệu lực mọi launcher cũ trong domain, rồi mới chuyển epoch/schema. Không thấy lease cũ ở một thời điểm không ngăn client cũ khởi chạy sau đó.

Nếu không kiểm soát được entry point cũ, giữ cầu tương thích cả hai phía hiểu hoặc chưa bật protocol mới. Rollback bao gồm code, schema và grants đang sống; giữ chẩn đoán, không xóa registry để “sửa nhanh”. Self-hosted runner, source/.pyz và template đã cài phải cùng hợp đồng hoặc từ chối có lý do.

## 8. Ngân sách con và adapter toàn chuỗi

Giữ gate-par hiện có làm baseline. Context đã xác minh đưa session/chain/phase và sublease cho child; child không acquire lại như một root mới và không tự mỗi nhánh lấy toàn máy. Tất cả nhánh đồng thời, native thread pool và service nằm trong envelope cha.

Ví dụ trên domain có B_CPU=12: một phiên READY có thể mượn tới 12 khi hữu ích; hai phiên nhu cầu tương tự có target 6+6; ba phiên 4+4+4. Các con số còn chịu RAM và checkpoint. Một chuỗi được **grant hiện hành 6** có thể có các pha:

| Pha | Hợp đồng ngân sách |
|---|---|
| Chuẩn bị dependency/cache | Theo profile install thực; chỉ nhả khi có checkpoint được điều khiển |
| Lint/typecheck | Chia tổng 6 theo nhu cầu của các nhánh; pha đơn chỉ dùng mức có ích |
| Test/mutation/build | Worker nhận grant thực, không lấy số CPU host; batch cập nhật target khi hỗ trợ |
| Coverage/package/hash | Giảm worker sau drain pha trước; service còn sống vẫn tính RAM |
| Git commit | Trả heavy compute khi validation xong và không còn hậu duệ; giữ hợp đồng snapshot |
| CI remote/deploy wait | Chain record vẫn còn; local heavy permit được nhả tại checkpoint đúng |
| Resume smoke/acceptance | Xin lại trước compute, kiểm input/domain/service thay đổi |

Máy C=4 áp cùng hợp đồng cha/con với CPU entitlement 4 và chỉ một heavy chain. Tuần tự giữa các chuỗi không đồng nghĩa test phải chỉ một worker. Ngược lại, test-weights/perf thí nghiệm có thể cần tuần tự nội bộ để số đo hợp lệ; “được dùng toàn bộ” không buộc công cụ tiêu thụ toàn bộ.

Adapter phải map grant sang option/API đúng tool/version: test workers, browser workers, native threads, builder parallelism và service limits có ý nghĩa khác nhau. Không nối flag phỏng đoán hoặc cho rằng XT_JOBS là hợp đồng phổ quát. GNU Make jobserver là tham chiếu về ngân sách lồng và trả token; không cần chuyển core Python sang Make. [S09]

Trả CPU trước commit không được tạo quãng hở bằng chứng: đối chiếu candidate index/tree cuối cùng và các input với snapshot đã kiểm. Formatter/hook sửa nội dung làm receipt cũ mất hiệu lực. Resource lease không thay exclusion/validation dữ liệu và không tự cho phép bỏ gate đã yêu cầu.

## 9. Giảm lượng công việc trước khi tăng tài nguyên

### 9.1. Đo đường hoàn thành toàn chuỗi

Timeline tách dependency/setup, queue, snapshot/fingerprint, guard, startup/import, discovery, compute/test, gộp coverage, Git, package và wait/resume remote. Ghi resource domain của từng pha. Cải thiện runtime nhưng làm queue dài hơn chưa chắc có lợi.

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

### 10.2. Profile thử nghiệm

| Tham số | Điểm bắt đầu | Cách quyết định |
|---|---|---|
| CPU hiệu dụng | Xác minh discovery, không mặc định luôn 14 | Affinity/cpuset/quota cha và capability |
| Mode | C≤4: serialized_full; C>4: fair_shared | Theo yêu cầu mới và capacity thực |
| CPU pool máy nhỏ | Đủ C, không reserve CPU cố định | Một heavy chain; RAM vẫn admission |
| CPU pool máy lớn | Baseline máy tham chiếu 14 có pool 12 | Đo policy reserve/độ phản hồi; có thể thử tới C |
| RAM WSL tham chiếu | Trần 20 GB cho VM | Xác minh máy thật sau thay đổi |
| RAM reserve | Thử 2 GiB trên máy tham chiếu | Giả thuyết, không áp phổ quát; dựa headroom/pressure |
| Trọng số phiên | 1 cho các phiên ngang quyền | Ưu tiên khác phải có ADR và bound |
| Worker | Demand + grant đã áp dụng + RAM + T(w) | Không lấy C/N hoặc XT_JOBS đơn lẻ làm kết quả cuối |
| Checkpoint/quantum | Theo adapter, có deadline/latency công bố | Đo thời gian trả phần mượn và overhead |
| Cache/receipt | Chưa bật rộng | Chỉ phần chứng minh snapshot và parity |
| OS backend | Tự phát hiện capability | Không có quyền thì công bố cooperative boundary |

20 GB và 2 GiB khác đơn vị; telemetry/config hiển thị rõ byte/MiB/GiB và nguồn giới hạn. Không lấy 20 GB làm B_RAM khả dụng nếu kernel/service/host limit khiến thấp hơn.

### 10.3. Đã có và đề xuất

| Giao diện | Hiện trạng | Kế hoạch |
|---|---|---|
| XT_CPU_SHARE, XT_JOBS, XT_CPU_RESERVE, XT_CPU_SLOTS | Đã có | Giữ tương thích; worker/grant áp dụng không vượt requested max; nhu cầu có thể lớn hơn grant hiện tại; slots là override concurrency, không phải công thức fairness mới |
| XT_CPU_HIGH, XT_CPU_LOW | Đã có, cổng tải 85/70 | Baseline; utilization cao không tự là lý do từ chối policy work-conserving |
| XT_RESOURCE_RAM_PER_WORKER | Số nguyên dương mới bật admission | Profile/auto có validation, fixed/service cost và confidence |
| XT_RESOURCE_RAM_RESERVE | MiB, mặc định 512 khi bật | Profile máy và accounting rõ |
| XT_RESOURCE_WAIT_TIMEOUT | Đã có | Queue deadline riêng runtime; ghi latency checkpoint |
| XT_CPU_HEAD | PR-head hiện hữu | Không tự tạo extra slot/độc quyền trong mode mới |
| info, jobs, probe, run | Đã có | Status nhu cầu/target/applied/borrowed/pressure/capability |
| register/update/rebalance/explain/phase/checkpoint | Đề xuất giao thức | Tên CLI/API chỉ chốt khi có implementation/tests |

Chưa có lệnh “auto” mới để người dùng chạy ngay. Sửa environment của supervisor sau launch không đổi worker của process cũ. Parser phải chặn cấu hình không hợp lệ thay vì im lặng làm RAM admission tắt.

### 10.4. Status cần giải thích được quyết định

Ví dụ thiết kế khi CPU pool=18 và hai phiên ngang quyền; số RAM minh họa:

~~~text
Domain: 20 CPU hiệu dụng; CPU pool 18; mode fair_shared
Phiên A: cần hữu ích 18; fair target 9; applied CPU 9; workers cũ đang drain
Phiên B: cần hữu ích 12; fair target 9; applied CPU 9
RAM A: cam kết 7 GiB, đang dùng 6 GiB; chưa được nhả vì worker còn sống
RAM B: cam kết 5 GiB, đang dùng 4 GiB
Chia lại: target và backend CPU đã xác nhận; worker/RAM chờ checkpoint
Đo riêng: queue, runtime, ready→target, target→applied
Mức bảo đảm: CPU backend + RAM admission + adapter; phần ngoài miền được khai rõ
~~~

Nếu RAM chưa đủ cho B thì status phải ghi B chờ RAM và applied=0, không trình bày target như đã chạy. Khi ≤4, status hiện owner chuỗi duy nhất, entitlement C và thứ tự chờ. Giữ thông tin điều khiển ngắn, không đưa cơ chế nội bộ vào đường dùng thường khi không giúp quyết định.

Telemetry không ghi plaintext secrets, toàn bộ environment hoặc command chứa credential; lưu identity tối thiểu, retention cục bộ hữu hạn.

## 11. Bản đồ mã nguồn và ownership

| Thành phần | File hiện hữu | Thay đổi dự kiến |
|---|---|---|
| Manager và CLI | scripts/xt_cpu_share.py | Session/chain, vector allocation, target/applied/borrowed, profile và wiring |
| Module resource mới khi cần | Tên sẽ chốt theo conventions | Tách registry/supervisor/policy khi tăng trách nhiệm; giữ một entry point |
| Task runner | scripts/dev-task.sh | Setup và mọi heavy boundary, phase/checkpoint, parent/child budget, adapter |
| Generic/direct executor | scripts/xt.py; scripts/xt_field.py | run_gate_shell, mutation, perf, test-weights, export; giữ guard và argv/exit semantics |
| Service/pack adapter | web-api-ts scripts và compose; app server | Worker thực, builder/container/service identity và resident accounting |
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

RM2 là nhãn gói nghiên cứu, chưa là task ID hoặc PR triển khai. Owner là vai trò, chưa gán người. Mỗi gói chia thành lát/PR đúng quy tắc repo; tạo task/ADR chính thức khi bắt đầu implementation. Ước lượng dưới đây là giả thuyết cho core và fixture đại diện, không bao gồm mọi stack trong danh mục.

### RM2-00 — Danh mục, baseline và contract định lượng

**Owner:** người duy trì manager, người kiểm chứng hiệu năng.\
**Phụ thuộc:** ghim lại HEAD/PLAN/ADR, máy và toolchain.

**Công việc:**

- Biến §5 thành manifest entry point: command thực, launcher, domain, class H/C/L, adapter và service.
- Chốt profile schema §6.2, provenance, confidence, unknown fallback và cửa sổ fairness.
- Trace queue/phase, CPU-time, peak, grant/usage, PSI và lượng việc; tách setup/remote wait.
- Đo baseline hiện hành theo grant thật trên 1/2/3/4 CPU và máy lớn; đo lại riêng tác động RAM 20 GB khi có máy thực.
- Chụp test manifest và quality contract; chốt mục tiêu makespan/turnaround/wait trước chọn kết quả.

**Đầu ra:** inventory có bằng chứng, telemetry/profile contract và baseline.\
**Nghiệm thu:** không đổi allocation hiện tại; scope/unknown được giải thích; telemetry không lộ dữ liệu.\
**Đường lùi:** tắt tracing tăng thêm, giữ info tối thiểu.\
**Ước lượng:** 2–4 ngày công.

### RM2-01 — Session, chain, lifecycle và protocol

**Owner:** registry/supervisor.\
**Phụ thuộc:** RM2-00.

**Công việc:**

- Thêm session/chain/phase identity, schema/domain/boot/process, epoch/nonce và context xác minh.
- Tách target/applied/borrowed/pending reclaim; giao thức update/ack chịu được crash giữa chừng.
- Mô hình WAIT_EXTERNAL/resume, DRAINING/RECOVERY_REQUIRED, resident/shared service.
- Giữ reservation tới khi bằng chứng đủ; kiểm normal exit còn con, SIGKILL, TTY, setsid và SPAWNING.
- Migration phải kiểm soát client cũ khởi chạy sau chuyển epoch; rollback cả protocol.

**Đầu ra:** contract và module thực thi theo responsibility; tests lifecycle/mixed version.\
**Nghiệm thu:** child không mua thêm suất; không cấp lại RAM còn sống; stale update bị từ chối; sổ hỏng không thành trống.\
**Đường lùi:** dừng admission, drain có kiểm chứng, dùng protocol đã tương thích.\
**Ước lượng:** 4–6 ngày công.

### RM2-02 — Discovery, profile và allocator CPU/RAM

**Owner:** allocator/discovery.\
**Phụ thuộc:** RM2-00 và contract RM2-01.

**Công việc:**

- Giữ CPU quota phân số xuyên policy; tách capacity, fair target, worker và ceiling.
- RAM fixed/worker/service, envelope theo input/cache, phần cam kết chưa dùng và fallback.
- Hàm policy thuần nhận toàn bộ active/READY demand, trả vector allocation và lý do; không chỉ cấp requester mới.
- CPU max-min có xét nhu cầu; RAM feasibility và dominant share theo pool ổn định; weighted/aging theo ADR.
- Minimum bundle, job không vừa capacity, bảo vệ job RAM lớn khỏi backfill vô hạn.
- Validation unknown/unset/invalid; chế độ yêu cầu quản lý không âm thầm tắt RAM admission.

**Đầu ra:** policy deterministic, profile store/version và reason codes.\
**Nghiệm thu:** CPU/RAM cùng kiểm; sum/accounting đúng; mẫu ít không thành dự báo chắc chắn; CPU 0,5/3,5 giữ đúng.\
**Đường lùi:** baseline cùng gate, RAM fallback bảo thủ.\
**Ước lượng:** 3–5 ngày công.

### RM2-03 — Khóa ngắn, queue và sự kiện

**Owner:** admission/queue.\
**Phụ thuộc:** RM2-00; phối hợp file RM2-01.

**Công việc:**

- Sampling ngoài flock, kiểm freshness/generation trong transaction.
- Ticket/time, notification và fallback polling; tránh lost wakeup.
- Sự kiện READY/phase/release/capacity kích tính lại; queue deadline riêng runtime.
- Aging và lượt được bảo vệ có clock giả để test, không dùng sleep làm assertion.

**Đầu ra:** latency lock/queue đo được; có thể phát hành độc lập trước đổi policy.\
**Nghiệm thu:** không block sampling trong khóa, hai requester không cấp trùng, cancel waiter dọn đúng.\
**Đường lùi:** policy cũ sau kiểm compatibility, không bỏ gate.\
**Ước lượng:** 1–2 ngày công.

### RM2-04 — Hai mode và phân bổ lại phần mượn

**Owner:** policy/supervisor; phối hợp backend.\
**Phụ thuộc:** RM2-01/02/03; phần RM2-10 nếu công bố chia CPU ngay khi đang chạy.

**Công việc:**

- C≤4: một heavy chain, entitlement đủ C; bỏ share 2/3/reserve CPU/extra slot của head trong mode mới.
- C>4: phần công bằng theo session, solo borrowing, vector target và reclaim/ack an toàn.
- Khi đối thủ thiếu RAM chưa runnable, cho bên đang chạy dùng CPU dư để sớm nhả RAM; không giữ CPU nhàn chỉ vì target danh nghĩa.
- Chuyển C=4↔5 qua TRANSITION_DRAIN/checkpoint; weight ưu tiên có bound, không head độc chiếm vô hạn.
- Worker-only backend công bố thời gian tới checkpoint; CPU backend có weights/cap phải test applied thật.
- Giữ baseline opt-in/rollback, ADR nối tiếp D-630/D-633/D-636.

**Đầu ra:** serialized_full/fair_shared candidate, status explain và event trace.\
**Nghiệm thu:** 20-pool hai demand tương tự thành 10/10; 18-pool thành 9/9; solo→hai phiên chia lại đúng capability; nhiều child không tăng entitlement; ≤4 không có hai heavy owner.\
**Đường lùi:** drain mode mới rồi baseline cùng quality contract.\
**Ước lượng:** 3–5 ngày công.

### RM2-05 — Đóng đường chạy hở và adapter core

**Owner:** runner/adapters.\
**Phụ thuộc:** RM2-02/04 và protocol RM2-01.

**Công việc:**

- Tích hợp dev-task setup/bootstrap, generic run_gate_shell, mutation, perf/test-weights/field-export và nhánh release có compute.
- Parent/sublease cho gate-par và mọi nhánh; giữ argv/shell/guard/exit semantics và evidence reuse hiện có.
- Adapter worker core tại batch boundary; thử khả năng GNU xargs hiện hữu khi phù hợp, không giả định môi trường nào cũng có cùng phiên bản.
- Vitest/browser/native threads, Docker builder/service trong fixture đại diện; CLI quota không được thay container accounting.
- WAIT_EXTERNAL và resident services; unknown custom command công bố capability, không tự suy flag.

GNU xargs có điều chỉnh parallelism khi chạy với chế độ phù hợp; giảm chờ command cũ xong. Tín hiệu liên tiếp có thể gộp, nên adapter phải quan sát/ack trạng thái, không coi gửi tín hiệu là đã nhả tài nguyên. Đây là một hướng thử, không bắt buộc dựa vào signal cho mọi stack. [W17]

**Đầu ra:** coverage manifest chứng minh launcher→profile→lease→descendants→release; adapter core và fixture đã chọn.\
**Nghiệm thu:** không nested deadlock/cấp trùng, service ngoài cây được tính, alias build=stats không bị coi compile.\
**Đường lùi:** pha/batch tuần tự trong grant; giữ lệnh và gate.\
**Ước lượng:** 3–6 ngày công cho phạm vi đã chọn; adapter stack khác lập gói riêng.

### RM2-06 — Phân phối và vận hành

**Owner:** installer/package/templates.\
**Phụ thuộc:** các module core thuộc release.

**Công việc:** đồng bộ installer/pack/typecheck; fresh/upgrade/source/.pyz/custom hooks; shared-domain và mixed-version; policy cho shared self-hosted; rollback và hướng dẫn profile máy không hardcode 14/20.

**Đầu ra:** artefact/capability đúng và migration guide.\
**Nghiệm thu:** core cùng tối thiểu hai fixture đích chia chung đúng miền; host CI khác nhau không chung hàng WSL; giữ config/hook riêng và D-610.\
**Đường lùi:** package cũ sau drain protocol mới.\
**Ước lượng:** 2–3 ngày công.

### RM2-07 — Benchmark độc lập và chọn mặc định

**Owner:** kiểm chứng hiệu năng; maintainer duyệt kết quả.\
**Phụ thuộc:** candidate RM2-00…06, backend theo phạm vi công bố.

**Công việc:** ma trận §14 gồm baseline, tuần tự, chia đều, chia động, profile; 1/2/3/4 CPU và máy lớn; 1/2/4 phiên cùng lúc/đến muộn, workload khác loại, memory-limited và unknown. Đo grant applied thật, cả queue và makespan, kiểm manifest/coverage.

**Đầu ra:** dữ liệu gốc, uncertainty, đường cong T(w)/M(w), decision record và rollback thực.\
**Nghiệm thu:** bất biến đạt, không bỏ đói, lợi ích đủ theo tiêu chí đã chốt; không kết luận chỉ từ CPU bận hơn.\
**Đường lùi:** giữ opt-in nếu lợi ích chưa rõ.\
**Ước lượng:** 3–5 ngày công, tăng nếu cần nhiều lần đo/môi trường.

### RM2-08 — Snapshot receipt và hợp nhất kiểm tra trùng

**Owner:** commit gate/validation. **Phụ thuộc:** baseline/lifecycle, contract snapshot riêng.

Immutable input, identity đầy đủ, owner/follower, allowlist cache, cancellation và invalidation. Nghiệm thu không reuse khi index/worktree/tool/config lệch; mutation giữa run không phát chứng cứ sai. Đường lùi luôn là cache miss/chạy mới. **Ước lượng:** 3–6 ngày công cho phạm vi hẹp; không tự mở rộng cache test mọi stack.

### RM2-09 — Weights, batching và startup

**Owner:** test/shard. **Phụ thuộc:** profiling và parity manifests.

Tái dùng xt_shard; thêm RAM-heavy grouping, long-first khi hợp lý, thử batch whitelist và startup/import tối ưu. Nghiệm thu đủ test/outcomes/fixture/coverage, không state leak. Đường lùi một class/process và weights cũ. **Ước lượng:** 2–4 ngày công thử nghiệm hẹp.

### RM2-10 — Backend CPU/RAM ở cấp OS

**Owner:** platform adapter. **Phụ thuộc:** registry/lifecycle và budget contract.

Linux/WSL có delegation: parent CPU cap, sibling session weights và memory accounting; kiểm tổng domain, target/ceiling khác reservation, actual service containment. Windows Job Objects/macOS theo capability/môi trường thật. Đo shared pool so affinity pinning, không đoán CPU hybrid theo ID.

Phần backend Linux cần đưa lên cùng RM2-04 nếu release hứa CPU chia lại trong lúc command đang chạy. Bản chỉ checkpoint có thể giao trước với giới hạn công bố. MemoryHigh/Max là bảo vệ, không là công cụ thu hồi RAM tự động. Nghiệm thu quota đúng scope và lỗi limit đúng kết quả. **Ước lượng:** 3–7 ngày công cho một backend, phụ thuộc máy/runner; không gộp mọi OS vào cùng con số.

## 13. Thứ tự, phạm vi và nguồn lực

~~~mermaid
flowchart TD
    A["00 Inventory và baseline"] --> B["01 Protocol và lifecycle"]
    A --> C["02 Profile và allocator"]
    B -- "Contract" --> C
    A --> D["03 Lock và queue"]
    B --> E["04 Hai mode và chia lại"]
    C --> E
    D --> E
    B --> K["10 Backend theo capability"]
    K -. "Khi chia CPU lúc đang chạy" .-> E
    E --> F["05 Launcher và adapter"]
    F --> G["06 Phân phối"]
    G --> H["07 Benchmark và rollout"]
    A --> I["08 Receipt khi đủ contract"]
    B -- "Lifecycle" --> I
    A --> J["09 Weights và batching"]
~~~

RM2-03 và telemetry có thể giao sớm với policy cũ. Policy thuần và fixture nghiên cứu độc lập có thể làm song song; một owner tích hợp từng file chung. Không tạo PR xếp chồng trái quy tắc repo.

Phạm vi core + các fixture đã chọn của RM2-00…07 tạm ước lượng **21–36 ngày công**, khoảng **4–7 tuần** với một người triển khai chính và review sẵn có. Đây là ước lượng kỹ thuật chưa có cam kết, cần chốt lại sau inventory/baseline; thay ước lượng 15–25 ngày công của đề xuất commit-burst hẹp trước đây. Backend RM2-10 nếu cần và mọi adapter stack bổ sung được tính riêng. RM2-08/09 chọn theo hotspot; không chặn fairness cơ bản.

Phát hành theo capability thực: core cooperative trước nếu đủ, CPU backend khi kiểm thật đạt, rồi stack/service adapters. Không gọi “phủ toàn chuỗi mọi lệnh” khi manifest vẫn có execution boundary không được kiểm soát.

## 14. Thiết kế benchmark

### 14.1. Tách biến thay đổi

| Nhóm | Policy | Mục đích |
|---|---|---|
| A0 | Hiện hành trên cấu hình RAM thực trước thay đổi | Baseline nguồn, ghi grant thật |
| A1 | Cùng policy sau trần WSL 20 GB đã được xác minh | Tách riêng tác động tăng RAM |
| B | Một heavy chain dùng toàn pool | Đối chứng tuần tự trên máy lớn; mode yêu cầu trên máy nhỏ |
| C | Chia đều cố định theo phiên READY, cùng RAM estimator | Đối chứng đơn giản cho fairness |
| D | Chia động có nhu cầu và mượn, chưa dùng dự báo lợi ích nâng cao | Đo lợi ích allocator/phase/checkpoint |
| E | D + T(w)/M(w) và chọn phần dư theo lợi ích | Đo phần lợi ích của profile |
| E+ | E + một tối ưu pipeline riêng | Tách receipt/batching khỏi scheduler |

A0 không tự là 12 GB chỉ vì tài liệu cũ ghi vậy. Với máy khác không ép 20 GB; benchmark dùng capacity thật. Mọi nhóm so sánh giữ code ứng dụng, workload/arrival trace, tập test, toolchain, coverage và điều kiện nền. B…E giữ cùng RAM estimator/reserve; thay RAM mode là một biến riêng. Baseline RAM opt-in chưa bật phải ghi rõ.

Máy ≤4 so mode hiện hành với serialized_full ở từng 1/2/3/4 CPU, cùng RAM/manifest. Candidate không được giữ cap 4→2/3 rồi nhận là đã thử toàn CPU. Quota phân số kiểm bằng fixture và runner thực theo capability; không lấy mock làm kết luận hiệu năng máy thật.

### 14.2. Workload quyết định

| Nhóm | Ca chính |
|---|---|
| Một phiên | Setup cache lạnh/ấm, gate-fast/full, mutation, build/package |
| Nhiều phiên giống nhau | 2/4 phiên ngang quyền, cùng đến và đến lệch nhau |
| Solo borrowing | A dùng phần dư rồi B READY; đo target/applied và thời gian trả |
| Khác nhu cầu | CPU-bound, RAM-bound, I/O-bound; bão hòa sớm; ít việc hữu ích |
| RAM khó vừa | Minimum bundles không đồng thời vừa; waiter lớn với nhiều job nhỏ tới sau |
| Chuỗi dài | Local compute → service/remote wait → resume, nhiều pha có peak khác nhau |
| Unknown/profile lỗi | Tool/input/cache đổi, thiếu mẫu, underprediction và throttling |
| Fairness | Một phiên nhiều child, priority liên tục, job nguyên khối/không checkpoint |
| Capacity đổi | Headroom giảm, quota cha hạ, chuyển 4↔5, swap/PSI tăng |
| Identity/lifecycle | Staged/worktree lệch, hủy/chết/orphan/service ngoài subtree |
| Phân phối | Core + hai fixture cùng domain, shared self-hosted, version khác nhau |

Không chạy tích Descartes mọi case. Screening chọn điểm nghẽn rồi xác nhận sâu các tình huống quyết định; các phép benchmark độc lập không chạy đồng thời gây nhiễu nhau.

### 14.3. Chọn worker

Thử 1/2/3/4 trên máy nhỏ; 1/2/4/6/8/10/12 và mức cao hơn tới pool trên máy lớn khi khả thi, có lượng việc và RAM đủ. Ở baseline hiện hữu, XT_JOBS=12 không ép grant thành 12; phải ghi worker thực được cấp. Phép thử vượt grant baseline cần mode candidate đã triển khai hoặc harness benchmark được kiểm soát, không sửa biến rồi giả định hiệu lực.

Bắt đầu 3–5 lượt screening cho full test. Chọn hai ứng viên tốt nhất và lặp thêm khi nhiễu đáng kể. Với gate ngắn cần phân tích tail latency, lập kế hoạch ít nhất khoảng 30 mẫu mỗi case rồi tăng nếu biến động lớn; cỡ mẫu này là điểm bắt đầu, không tự làm p95 đáng tin trong mọi phân phối.

Sau screening và chọn worker/policy, chạy một đợt xác nhận riêng bằng các lần lặp hoặc workload chưa dùng để chọn ứng viên, với ngưỡng nghiệm thu đã cố định. Không dùng cùng mẫu nhiễu vừa chọn cấu hình vừa chứng minh đạt 15% hoặc p95.

Interleave A/B hoặc ABBA; ghi nguồn điện, nhiệt/tải nền, cache ứng dụng lạnh/ấm, vị trí filesystem. Không chạy hai phép baseline độc lập cùng lúc. Không dùng profiler cho lượt đo kết quả cuối.

### 14.4. Số đo bắt buộc

- Makespan toàn nhóm với cùng arrival trace; mean/p95/max turnaround từng chuỗi từ lúc yêu cầu, gồm queue.
- Queue time và execution time từng pha.
- Fair target/applied/borrowed mỗi phiên, CPU/RAM reserved so với used; ready→target→applied và pending reclaim.
- CPU-time toàn nhóm; worker thực sinh; CPU throttling.
- Peak memory theo nhóm và phạm vi accounting; không dùng max RSS của một process thay toàn nhóm.
- RAM headroom, swap in/out, memory/I/O PSI.
- Test manifest, outcomes, coverage, discovery failures.
- Throughput toàn nhóm, fairness deficit/worst wait và độ phản hồi tác vụ nhẹ; sai số T(w)/M(w)/ETA.
- Scheduler overhead, lock hold time, wakeup-to-admit.
- Cache/coalescing hit rate, thời gian fingerprint và lượng công việc tránh được.

MemAvailable có ý nghĩa rộng hơn MemFree; cần dùng nguồn đo phù hợp thay vì xem page cache như RAM hoàn toàn không thể dùng. [S03]

### 14.5. Tiêu chí chọn phương án

Bất biến tính đúng là điều kiện bắt buộc. Ngưỡng hiệu năng dự kiến để bắt đầu đánh giá:

| Chỉ tiêu | Ngưỡng đề xuất |
|---|---|
| Cam kết RAM vượt ngân sách hoặc grant CPU vượt hợp đồng backend | 0; CPU ceilings chồng dưới parent cap không phải reservation độc quyền chồng |
| Hai heavy owner ở mode C≤4 | 0; entitlement đủ C theo discovery |
| C>4 hai/nhiều phiên READY | Chia đúng nhu cầu/weight; không giữ phần mượn vô hạn; child không tạo thêm suất |
| Rebalance | Target/applied có bằng chứng; thời gian theo capability/checkpoint đã chốt trước phép xác nhận |
| Xanh giả, mất test bắt buộc, stale receipt | 0 |
| Thu hồi lease khi workload còn sống trong backend cam kết | 0 |
| Makespan và turnaround dưới 2/4 phiên | Mục tiêu khởi đầu cải thiện makespan ≥15% so A1 trên case tranh chấp đã chọn; báo cả mean/p95 để thấy đánh đổi |
| Throughput toàn nhóm | Mục tiêu không giảm quá 5% so A1 với cùng workload |
| Tail latency | Không tăng có ý nghĩa; chỉ kết luận khi đủ mẫu |
| Memory pressure | Không tạo OOM/swap regression trong workload nghiệm thu đã xác định |
| Gate đơn lẻ không được lợi từ chia lại | Overhead mới phải nhỏ và có số đo; lợi ích trong nhiễu thì không bật mặc định |
| Phân phối/rollback | Fresh, upgrade, mixed-version và rollback đều qua |

15% và 5% là ngưỡng lập kế hoạch cần chốt sau baseline và trước chọn kết quả; không phải số đo đã đạt. Có thể giữ nhiều profile nếu một policy không tối ưu cho mọi task. Không giảm chất lượng gate để đạt KPI.

## 15. Ma trận kiểm thử có mục tiêu

| Nhóm | Ca cần kiểm | Kết quả mong đợi |
|---|---|---|
| Discovery | cpuset/affinity khác host, quota 0,5/1,5/2,5/3,5, ancestor chặt hơn, mount lạ | Capacity đúng phạm vi hoặc degraded rõ |
| Atomic admission | Hai/nhiều requester cùng đọc telemetry, crash giữa target/apply/ack | Không cấp RAM hai lần; CPU theo mô hình reservation/shared pool đã khai; không đánh đồng applied với target |
| Máy nhỏ | 1/2/3/4 CPU, hai repo/phiên, PR-head xuất hiện | Một heavy chain; CPU entitlement đủ C; RAM vẫn ràng buộc |
| Máy lớn | Equal demand, demand chỉ 2 CPU, solo→hai/ba/bốn phiên | Nhu cầu quyết định share; phần dư được dùng và trả theo capability |
| Session fairness | Một phiên mở nhiều chain/child; phiên idle | Không tăng số suất; idle không giữ CPU heavy |
| CPU backend | Sibling ceilings chồng dưới parent cap, weights và quota | Không cộng ceiling như reservation; tổng thực trong pool; công bố scope |
| Memory fairness | CPU-heavy/RAM-heavy, minimum bundle lớn, backfill liên tục | Không hard-share làm job không thể chạy; aging bảo vệ lượt lớn |
| Quantitative profile | Cache/tool/input đổi, ít mẫu, bị throttling | Hạ confidence/invalidate; usage không tự bằng useful demand |
| CPU/RAM cùng giới hạn | CPU đủ RAM thiếu; RAM đủ CPU thiếu; cả hai đủ | Chọn điều kiện ràng buộc trước |
| Không đủ một worker | Fixed overhead đã vượt ngân sách | Chờ hoặc lỗi rõ, không ép chạy |
| Memory accounting | Usage đang dùng, reservation chưa dùng, số đo cũ, legacy entry | Không bỏ cam kết; không double-count khi đủ số đo |
| Underestimate | Worker vượt dự báo, headroom giảm nhanh | Dừng cấp mới/ghi lỗi tài nguyên; không báo pass giả |
| Capacity đổi | Quota/memory limit cha giảm, chuyển 4↔5 lúc nhiều job sống | TRANSITION_DRAIN; không cấp thêm/thu hồi trên giấy |
| Lock và queue | Sampling ngoài lock, notify mất, waiter cancel, backoff | Không lost wakeup/starvation do bug |
| Priority/fairness | Commit liên tục, PR-head chờ, background dài | Đúng policy đã ghi, có aging ở điểm an toàn |
| Lifecycle | SIGINT/TERM/HUP, SIGKILL, normal leader exit, TTY, setsid | Cleanup/recovery đúng capability, không cấp lại sớm |
| Registry | Ghi dở, file hỏng, symlink/quyền sai, boot/PID reuse | Dừng/chẩn đoán, không coi trống |
| Compatibility | Bản cũ và mới, client cũ khởi chạy sau migration, migration dở, rollback | Đường cũ bị chặn/nâng cấp có hiệu lực hoặc còn cầu tương thích; không hai sổ cấp độc lập |
| Nested | Nhiều child đòi hết parent, context stale, env giả | Budget tổng đúng hoặc context bị từ chối |
| Whole workflow | Setup/native build, generic runner, mutation/perf/weights/direct paths | Mọi heavy launch trong manifest đăng ký trước; alias nhẹ không bị ép profile nặng |
| WAIT_EXTERNAL | Remote wait rồi resume khi input đổi; service còn RAM | CPU được nhả thật, RAM vẫn tính, resume xin lại và revalidate |
| External service | Docker CLI thoát trước build/container; shared DB/browser/daemon | Theo workload ID, không trả sớm/đếm trùng/dừng service bên khác |
| Light aggregate | Nhiều task nhỏ cùng fan-out thành tải lớn | Rate/concurrency budget; không bypass bằng nhãn nhẹ |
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

Ưu tiên detection và delegated cgroup khi môi trường cho phép. CPUQuota của systemd tính phần trăm một CPU: 4 CPU tương đương 400%, 12 tương đương 1200%. CPU weights chia thời gian giữa sibling trong hierarchy; quota đặt trần, affinity giới hạn nơi chạy. Thiết kế fair_shared ưu tiên shared CPU pool có accounting phù hợp thay chia cứng CPU ID khiến phần nhàn không mượn được. [S05]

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
- Task không checkpoint hoặc không có thời lượng tối đa có thể kéo dài thời gian chờ; không hứa bound tuyệt đối chỉ nhờ FIFO/aging.
- Demand/profile có thể sai; 100% CPU hoặc RAM không chứng minh công việc hoàn thành nhanh hơn.
- Suspend/throttle giữ lại RAM; không dùng nó làm bằng chứng memory release. [W19]
- Tăng trần WSL không bảo đảm Windows luôn đủ RAM; muốn adaptive theo host cần telemetry Windows riêng.

## 17. Rollout, rollback và quyết định phát hành

| Đợt | Phạm vi | Điều kiện chuyển |
|---|---|---|
| R0 | Quan sát trên policy hiện hành | Có baseline và capability rõ |
| R1 | Thử opt-in Linux/WSL trong fixture | Atomic admission, lifecycle, RAM và queue tests đạt |
| R2 | Core trên máy nhỏ và máy lớn tham chiếu | Benchmark A1/B/C/D/E theo phạm vi, fairness/makespan/latency được chấp nhận |
| R3 | Core + nhiều fixture đích | Launcher coverage, service/shared domain, custom command và rollback đạt |
| R4 | Bật mặc định phần đã chứng minh trong khung | Full CI/review, ADR/PLAN/CHANGELOG, release gate đạt |
| R5 | Adapter/OS/cache nâng cao | Có nhu cầu, số đo và nghiệm thu riêng |

Dự án đích thật nhận nâng cấp qua quy trình hiện hành và quyền của từng dự án. Kế hoạch này không tự mở canary hoặc PR nâng các repository đích.

Rollback từng tối ưu giữ nguyên tập test và gate. Cờ XT_CPU_SHARE=off là đường cũ đã có nhưng không phải cách khắc phục mặc định cho registry hỏng; nếu cần rollback, phải biết workload nào còn chạy và protocol nào đang sở hữu tài nguyên. Không xóa lease sống.

### 17.1. Checklist Go

- [ ] HEAD/PLAN/ADR đã được đối chiếu lại khi bắt đầu triển khai.
- [ ] Cấu hình 20 GB đã được xác minh trên máy thực nếu dùng trong báo cáo.
- [ ] RAM admission bật đúng, unknown/invalid không im lặng thành vô hạn.
- [ ] CPU/RAM cùng kiểm trong một giao dịch, nested budgets đúng.
- [ ] C≤4 đủ C, một heavy chain; C>4 share/borrowing/rebalance đúng policy.
- [ ] Mỗi phiên đăng ký, child không tăng suất; RAM chưa drain không bị cấp lại.
- [ ] Profile có nguồn/scope/confidence; measured usage không bị nhầm thành useful demand.
- [ ] Manifest toàn chuỗi, service ngoài subtree, hosted/self-hosted domain có kết luận.
- [ ] Target/applied/ceiling/reservation tách đúng; fairness và độ trễ theo capability đã đo.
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

## 18. Việc có thể bắt đầu khi triển khai

1. Ghim lại main/PLAN, chuyển inventory và các gói RM2 thành task kế tiếp T-5082; không mở lại việc đã hoàn thành.
2. Ghi ADR cho hai mode CPU, session fairness, RAM profile và protocol/resize; nêu phần thay D-630/D-633/D-636.
3. Lấy baseline và sửa lock/wakeup độc lập, giữ current policy để đo tác động.
4. Trên máy Windows được truy cập, chỉnh memory=20GB sau khi job dừng, restart và xác minh thực; đây là việc triển khai máy riêng.
5. Xây policy thuần và profile trước; đồng thời hoàn thiện registry/lifecycle/ack để target áp được thật.
6. Tích hợp core và các direct launch còn hở; kiểm ≤4 đủ tài nguyên tuần tự và >4 nhiều phiên công bằng.
7. Đo scenario solo→hai phiên, CPU/RAM khác loại, WAIT_EXTERNAL/resume, service và command không checkpoint.
8. Benchmark xác nhận riêng, quyết định capability/profile mặc định; chọn receipt/batching khi trace chứng minh lợi ích.

Ưu tiên là **accounting và vòng đời đúng, chia công bằng theo nhu cầu, rồi tận dụng phần dư**. Tăng worker chỉ có giá trị khi giảm thời gian hoàn thành hữu ích và không làm phiên khác bị giữ ngoài lâu hơn mức policy chấp nhận.

## 19. Bằng chứng và trạng thái bàn giao

### Đã thực hiện trong nghiên cứu

- Đọc yêu cầu ban đầu và hai lần bổ sung: toàn chuỗi/≤4 tuần tự, rồi định lượng nhu cầu và chia công bằng nhiều phiên.
- Đối chiếu source manager ở 70ac74db, delta #956 và danh mục đường chạy ở dca8d0bc/#957; PR #954 đã merge.
- Đọc manager/runner/generic executor, mutation/perf/weights, setup, pack/upgrade, template service và CI để phân biệt có wrapper với khoảng hở.
- Đối chiếu tài liệu primary về kernel/WSL, các tool/build/service, DRF, jobserver, checkpoint/backfill và CPU/RAM semantics.
- Giữ probe hàm thuần exit 0 của baseline 14 CPU →8+4, RAM unset; không đổi ý nghĩa thành benchmark candidate.
- Mở rộng kế hoạch hai mode, profile định lượng, session/chain lifecycle, adapter, test matrix và benchmark; các ví dụ số đều ghi rõ là giả định/chính sách.

### Chưa phải kết quả triển khai

- Chưa có số đo workload trên laptop, chưa đổi `.wslconfig` hoặc xác minh 20 GB đang có hiệu lực.
- Chưa triển khai allocator/resize/profile hay cập nhật PLAN/ADR/task state; RM2 chưa là PR code.
- Cổng kiểm tra cho tài liệu được ghi trong PR; không thay bằng chứng benchmark/hard-limit/quality gate của implementation chưa tồn tại.
- Ước lượng ngày công, tốc độ, reserve và ngưỡng nghiệm thu cần baseline và phép xác nhận độc lập.
- Chưa bảo đảm arbitrary shell ngoài launcher, mọi service/stack hoặc mọi OS; phạm vi phát hành phải theo capability đã thử.

## 20. Nguồn đối chiếu

Nguồn R ghim snapshot gốc; Q ghim snapshot mở rộng dca8d0bc. Phân biệt rõ hai mốc và delta, không trộn thành một thời điểm giả. Link PR là trạng thái đọc ngày 30/11/2026. Tài liệu nền tảng được dùng để kiểm semantics; đề xuất scheduler và ngưỡng nghiệm thu là quyết định kỹ thuật của kế hoạch, không phải kết quả benchmark của các tài liệu đó.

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
| Q00 | [Commit inventory mới][Q00] | #957 và mốc mở rộng toàn chuỗi |
| Q01 | [Task config mới][Q01] | Command thực của core |
| Q02 | [Runner mới][Q02] | Wrapper, setup, gate-par, native tools |
| Q03 | [Generic/direct executor][Q03] | Gate shell, mutation, perf, weights, release |
| Q04 | [Field exporter][Q04] | Subprocess export |
| Q05 | [Distribution upgrade][Q05] | Installer và blueprint parse-only |
| Q06 | [Core pack][Q06] | ZIP_STORED và smoke |
| Q07 | [Web pack build][Q07] | Tar/gzip/hash thực |
| Q08 | [Preview runner][Q08] | Docker builder/save/load/compose |
| Q09 | [CI mới][Q09] | Hosted runners/shards/E2E |
| Q10 | [Web pack test][Q10] | Vitest và Postgres |
| Q11 | [Compose template][Q11] | Service ownership và giới hạn hiện tại |
| W01 | [npm lifecycle][W01] | Install/pack/publish có thể gọi build |
| W02 | [pip build system][W02] | Build environment/dependencies/wheel |
| W03 | [Cargo build scripts][W03] | Child build/codegen |
| W04 | [TypeScript references][W04] | Build/typecheck dependency graph |
| W05 | [Playwright parallelism][W05] | Worker/browser footprint |
| W06 | [Gradle daemon][W06] | Service và bộ nhớ thường trú |
| W07 | [Docker builder drivers][W07] | Nơi thực thi build thực |
| W08 | [BuildKit configuration][W08] | Parallel build steps |
| W09 | [CodeQL database create][W09] | Build/analysis và resource hints |
| W10 | [Git pack-objects][W10] | Pack threads và RAM |
| W11 | [GitHub hosted runners][W11] | Miền runner khác local |
| W12 | [PostgreSQL pg_dump][W12] | Backup workload |
| W13 | [PostgreSQL pg_restore][W13] | Restore/index song song |
| W14 | [k6 large tests][W14] | Generator resource và validity |
| W15 | [SentenceTransformer API][W15] | Batch và compute local |
| W16 | [Ollama FAQ][W16] | Runtime/model residency |
| W17 | [GNU xargs parallelism][W17] | Đổi concurrency và chờ child hoàn tất |
| W18 | [Slurm scheduling][W18] | Backfill theo thời lượng và lượt được bảo vệ |
| W19 | [Slurm preemption][W19] | Suspend không trả RAM |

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

[Q00]: https://github.com/www-donghanhcungban-org/X-Templates/commit/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383
[Q01]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/xt.yaml
[Q02]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/scripts/dev-task.sh
[Q03]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/scripts/xt.py
[Q04]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/scripts/xt_field.py
[Q05]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/scripts/xt_distribution.py
[Q06]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/scripts/xt_pack.py
[Q07]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/framework/templates/packs/web-api-ts/starter/scripts/build.ts
[Q08]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/framework/templates/packs/web-api-ts/managed/scripts/dev-preview.mjs
[Q09]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/.github/workflows/ci.yml
[Q10]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/framework/templates/packs/web-api-ts/starter/scripts/test-with-postgres.sh
[Q11]: https://github.com/www-donghanhcungban-org/X-Templates/blob/dca8d0bc427c17f2d97b6a6fc3fdb7c108c92383/framework/templates/packs/web-api-ts/managed/ops/dev/compose.yaml
[W01]: https://docs.npmjs.com/using-npm/scripts.html/
[W02]: https://pip.pypa.io/en/stable/reference/build-system/
[W03]: https://doc.rust-lang.org/cargo/reference/build-scripts.html
[W04]: https://www.typescriptlang.org/docs/handbook/project-references.html
[W05]: https://playwright.dev/docs/test-parallel
[W06]: https://docs.gradle.org/current/userguide/gradle_daemon.html
[W07]: https://docs.docker.com/build/builders/drivers/
[W08]: https://docs.docker.com/build/buildkit/configure/
[W09]: https://docs.github.com/en/code-security/reference/code-scanning/codeql/codeql-cli-manual/database-create
[W10]: https://git-scm.com/docs/git-pack-objects
[W11]: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
[W12]: https://www.postgresql.org/docs/current/app-pgdump.html
[W13]: https://www.postgresql.org/docs/current/app-pgrestore.html
[W14]: https://grafana.com/docs/k6/latest/testing-guides/running-large-tests/
[W15]: https://sbert.net/docs/package_reference/sentence_transformer/model.html
[W16]: https://docs.ollama.com/faq
[W17]: https://www.gnu.org/software/findutils/manual/html_node/find_html/Controlling-Parallelism.html
[W18]: https://slurm.schedmd.com/sched_config.html
[W19]: https://slurm.schedmd.com/preempt.html
