---
title: Bản nâng cấp hợp nhất — chất lượng sản phẩm, eval, phiên dài và dependency
kind: research
updated: 2026-11-30
---

# X-Templates — Bản nâng cấp hợp nhất

## Chất lượng sản phẩm, frontend/backend, UI/UX, eval, phiên dài, dependency và thực thi

**Ngày chốt nghiên cứu:** 30/11/2026, múi giờ Việt Nam (UTC+7).

**Trạng thái:** bản nghiên cứu đề xuất tại snapshot ngày 30/11/2026; chưa triển khai các thay đổi chức năng, rule, schema hoặc cấu hình được đề xuất.

**Phạm vi:** hợp nhất toàn bộ hai tài liệu đầu vào, đối soát các phần liên quan của X-Templates và stored, kiểm lại nguồn chính thức, rồi quy về một kiến trúc và một lộ trình. Bổ sung nghiên cứu quản lý PR Dependabot của khung và bốn dự án đích vào cùng thiết kế chuỗi cung ứng, kế hoạch triển khai và tiêu chí nghiệm thu.

**Cách sử dụng:** tài liệu hợp nhất hai báo cáo đầu vào thành một bản đề xuất nghiên cứu. Khi triển khai, đối chiếu và đưa từng delta về PLAN/SPEC/rule đang có; Revision 4, PLAN, DECISIONS và lịch điều phối hiện hành tiếp tục quyết định thứ tự, trạng thái và phạm vi thực thi. Các trạng thái trong nội dung tính tại snapshot mục 2; cập nhật đưa vào PR được ghim riêng tại mục 2.4 và nghiên cứu Dependabot tại mục 2.5. Nhánh dependency có thiết kế ở mục 15.4–15.10, các gói nối vào lộ trình ở mục 19.5 và nghiệm thu ở mục 22.4; chưa kích hoạt policy hoặc rollout mới.

> **Lựa chọn đề xuất:** nâng X-Templates bằng các hợp đồng chất lượng có thể kiểm và bằng chứng truy được nguồn, nối vào lõi hiện hữu. Trọng tâm đợt đầu là làm đúng nghĩa của cổng, kiểm chính bộ chấm và hoàn thành một hành trình xuyên UI–API–dữ liệu. Context, cache và local/cloud phát triển theo số đo; chỉ mở thêm cơ chế khi điều kiện hiện hành được đáp ứng.

## Mục lục

1. Kết luận và các quyết định hợp nhất
2. Snapshot, bằng chứng và thay đổi so với hai bản cũ
3. Bất biến, quyền và lựa chọn kiến trúc
4. Kiến trúc nâng cấp chung
5. Quản trị tiêu chuẩn và applicability
6. Các khoảng trống cần xử lý trước
7. UI/UX và chống đầu ra hình thức
8. Frontend: hợp đồng hành vi có thể kiểm
9. Backend, API, dữ liệu và vận hành
10. Evidence, policy và report schema 1
11. Eval, thống kê và model judge
12. Context, memory, compaction và phiên dài
13. Cache và kinh tế trên công việc được nghiệm thu
14. Local/cloud, worker và phục hồi
15. Bảo mật, quyền, chuỗi cung ứng và PR Dependabot
16. Tiếp nhận tri thức từ stored
17. Ngân hàng 20 nhóm kịch bản kiểm chứng
18. Pilot xuyên lớp đầu tiên
19. Lộ trình duy nhất và phụ thuộc
20. Gắn vào G0–G8
21. Bản đồ sửa repository và phân phối
22. Definition of Done và điều kiện mở rộng
23. Đối chiếu độ bao phủ hai tài liệu
24. Nguồn và giới hạn nghiên cứu

---

## 1. Kết luận và các quyết định hợp nhất

Hai tài liệu đầu vào cùng hướng đến một vấn đề: framework có nhiều quy tắc và cổng, nhưng cần nối chặt hơn giữa **yêu cầu của người dùng, hành vi sản phẩm, phép chấm và bằng chứng nghiệm thu**. Việc bổ sung thêm checklist chỉ có giá trị nếu nó phát hiện được lỗi thật, chấp nhận được lời giải đúng khác nhau và không làm chi phí phiên dài tăng vô ích. [I1][I2]

Bản nâng cấp chọn mười ba định hướng sau; đây là đề xuất nghiên cứu, không thay quyết định vận hành đã ghi:

| # | Quyết định | Hệ quả triển khai |
|---|---|---|
| 1 | Giữ lõi X-Templates, G0–G8, ID ổn định và mô hình core + adapter | Sửa đúng nhà hiện hữu; không dựng controller, bộ luật hoặc kho trạng thái song song. |
| 2 | Đánh giá đồng thời framework, agent và sản phẩm | Cổng framework xanh không tự chứng minh agent giỏi hoặc sản phẩm dễ dùng. |
| 3 | Kết quả đúng phải đi cùng bất biến trong lúc thực thi | Kiểm cả quyền, dữ liệu đã truy cập và side effect; không chỉ kiểm DB cuối. |
| 4 | Nghiệm thu theo hợp đồng, chấp nhận nhiều cách làm đúng | Loại bỏ việc buộc một chuỗi tool, một bố cục hoặc một implementation duy nhất khi nghiệp vụ không đòi hỏi. |
| 5 | Policy nghiệm thu phải được cấp độc lập | Tác nhân được chấm không được tự chọn ngưỡng, corpus, baseline hay loại bỏ ca khó để làm xanh. |
| 6 | Chọn advisory làm phương án hòa giải AI-EVAL-004/023 | Khi triển khai sửa nhất quán rule/consumer; nghiên cứu này không thay quyền gate. Mọi quyền chặn của judge về sau cần decision, calibration và phạm vi rõ. |
| 7 | Giữ report schema 1; mở rộng có version và consumer | Dữ liệu thống kê, cost, calibration bổ sung qua một companion tối thiểu, không nhét khóa mới vào v1. |
| 8 | Chuẩn hóa UI/UX, frontend và backend theo hành trình | Có state matrix, contract, fault injection, đối chứng đúng/sai và kiểm trên đường tích hợp. |
| 9 | Chống “AI slop” bằng lỗi công việc và công sửa lại | Nhắm vào claim vô căn cứ, trạng thái giả, chức năng rỗng, review không sửa được lỗi, thay đổi ngoài scope. |
| 10 | Phiên dài giữ state bền và context có chọn lọc | Một phiên chính; dữ liệu phái sinh có thể dựng lại; compaction không làm mất quyền, hạn mức hay trạng thái bị chặn. |
| 11 | Tối ưu bằng tổng chi phí và thời gian tới nghiệm thu | Tính cả fail, retry, review, hủy; tách actual/estimated; không tối ưu riêng cache hit hay thời gian lệnh. |
| 12 | Giữ phạm vi D-610 và D-628 | Chỉ nâng framework/templates; chưa mở PR nâng repo đích, kể cả canary. Khóa autoCompactWindow: 400000 vẫn là thử nghiệm ngưỡng nén nội bộ có điều kiện. |
| 13 | Giữ Dependabot ở khung và từng đích, đánh giá dependency qua bộ máy merge hiện hữu | Phân rõ ownership, phạm vi manifest/lock, rủi ro từng package và bằng chứng CI; giữ FIFO, SHA pin và mức tự chủ từng đích; không mở controller hoặc queue riêng. |

Kết quả mong muốn của đợt đầu là một đường kiểm đã có thể chứng minh: **sản phẩm thực hiện đúng tác vụ; bộ chấm phân biệt được đúng/sai; evidence thuộc đúng candidate; cổng đọc đúng evidence; người vận hành hiểu điều gì đã được kiểm và điều gì còn thiếu**.

Đây là đề xuất nâng năng lực trên nền 3.38.0 đã quan sát, không phải quyết định đặt tên phiên bản kế tiếp hoặc mở một chương trình “v4”. Các yêu cầu bắt buộc mới đối với dự án đích phải đi theo quy trình version/migration hiện có. [R1][R19][R24]

## 2. Snapshot, bằng chứng và thay đổi so với hai bản cũ

### 2.1 Mốc đối soát

| Đối tượng | Mốc đã đọc | Ý nghĩa |
|---|---|---|
| X-Templates, nhánh main | `916a8d12fc674b2e54cd2f9a162e22b20e90f42d` | Snapshot cố định cho nghiên cứu gốc; delta tại mục 2.4 và nghiên cứu Dependabot tại mục 2.5 dùng mốc riêng được ghi rõ. |
| Các snapshot X-Templates trong tài liệu đầu vào | `3fe49a5d3ece9303aa94fd2e03475bb1bc386ed3`; `41f26d83e82915520d7d2055ed08c900985b4595`; `91e98998d941743d3c99c5bf37cd5d712e50575e` | Giữ các mốc để truy nguyên nhận xét lịch sử. So sánh mới hơn hai commit/bốn file chỉ áp dụng từ `41f26d83…` tới `916a8d12…`; không suy quan hệ nhánh của các mốc khác. |
| VERSION | `3.38.0` | Đọc trực tiếp từ source ở snapshot mới. |
| GitHub Release | `v3.38.0`, công bố 08:38:41 ngày 30/11/2026 giờ Việt Nam | Release đã tồn tại; không còn để tình trạng này là “chưa rõ”. |
| Commit mà tag phát hành trỏ tới | `481d23e3c262d05ddbd40c6d0a19fb4609f05216` | Khác HEAD đã nghiên cứu; khi kiểm gói phải ghim đúng commit/gói. |
| PROGRESS | Vẫn có mốc 3.37.0 | Có drift tài liệu trạng thái; không lấy một dòng này để phủ nhận release đã công bố. |
| stored | `85682280e11f4e3dbc6e07bd0a094dfa018956fe` | Mốc không đổi so với tài liệu đầu vào. |
| Handoff của stored | 163 mục trong `data/xt-handoff.json` | Là danh sách bàn giao đã đọc; không có nghĩa đã audit mọi tài nguyên của toàn catalog. |

Nguồn: VERSION, PROGRESS, PLAN optimize, release và handoff tại các mốc ghim. [R15][R22][R23][R24][R27]

**Mức bằng chứng của đợt nghiên cứu ở snapshot:** đã đọc tài liệu và mã của các phần liên quan; đã kiểm metadata commit/release và các nguồn chính thức. Trong đợt nghiên cứu này chưa chạy gate của X-Templates, benchmark model, fault trên pack, usability study hoặc xác minh bytes của archive phát hành bằng `release-verify`. Kiểm tra phục vụ PR tài liệu được ghi riêng trong PR, không phải bằng chứng nghiệm thu các năng lực đề xuất. Vì vậy, “đã thấy trong code”, “rủi ro suy ra từ code” và “đã tái hiện” được giữ tách biệt.

### 2.2 Các cập nhật làm thay đổi kế hoạch

1. **T-5215 đã hoàn thành phần hợp đồng.** SPEC-slice-ledger v1.1 đã quy định cohort, lượt thất bại/hủy/retry/review, cost thiếu, actual/estimated và chống đếm trùng. Không mở task khác để thiết kế lại các khái niệm này. Việc runtime thu đủ chi phí vẫn cần T-5010 và chuỗi phụ thuộc của nó. [R15][R18]
2. **T-5210, T-5211 và T-5212 đã đánh dấu xong.** T-5213 vẫn mở trong PLAN eval-ceiling. Mô tả cũ có nhắc release 3.37.0 cần được reconcile; release mới tồn tại không tự hoàn thành kiểm parity checkout/install/package. [R20]
3. **UACM và AEF phần lớn vẫn ở bước đặc tả/quan sát.** Không trình bày adaptive compaction, memory mới hay placement dispatcher như năng lực đã sẵn sàng bật. [R16][R17]
4. **Accounting cache cần cập nhật theo tài liệu provider hiện tại.** Các family/API khác nhau có semantics và lớp cache write khác nhau; không dùng một công thức suy token giống nhau cho mọi provider. [S35][S36]
5. **Trang OpenTelemetry GenAI được dẫn trước đây đã thông báo chuyển nơi duy trì.** Nếu làm adapter telemetry, phải pin đặc tả tại nơi mới trước khi chốt mapping; không kế thừa máy móc nhãn trạng thái từ một trang cũ. [S43]

### 2.3 Phân tầng kết luận

| Nhãn | Khi dùng | Ví dụ trong bản này |
|---|---|---|
| Đã đọc tài liệu | Đã đọc contract/README/standard | Report v1 không cho khóa thừa. |
| Đã đọc code | Có callsite/logic cụ thể | `perform()` khóa các nút trong lúc promise chưa settle. |
| Suy luận cần thử | Có cơ chế gây lỗi nhưng chưa chạy tái hiện | Request treo có thể giữ UI trong trạng thái khóa. |
| Đã chạy kiểm | Có command, exit code và artifact của đúng candidate | Chưa phát sinh trong đợt nghiên cứu này. |
| Đã tái hiện | Có fixture/môi trường và bước tái hiện | Là đầu ra cần có của các lát triển khai sau. |
| Đề xuất | Phương án thiết kế hoặc tiêu chí mới | Companion có version, pilot timeout sau commit. |

Các nhãn trên là ngôn ngữ báo cáo nghiên cứu, không phải enum mới của `eval-report`.

### 2.4 Cập nhật khi đưa bản nghiên cứu vào PR

Bản nghiên cứu gốc tiếp tục ghim tại `916a8d12fc674b2e54cd2f9a162e22b20e90f42d`. Checkout dùng để đưa tài liệu vào PR được tạo từ `f907c2db3f336782ed325b97c4792b65c2fed0ec`: T-5217 đã hoàn thành phần audit danh tính bằng chứng CI qua PR #951. Đọc kết quả tại báo cáo audit và PLAN mới; các khoảng hở cần sửa vẫn phải theo task riêng, không suy audit hoàn tất là mọi khoảng hở đã được khắc phục. [R31][R32]

PR này chỉ đưa tài liệu nghiên cứu vào `research/`. Trạng thái task trong các nguồn ghim cũ được giữ để truy nguyên; khi triển khai, dùng PLAN/DECISIONS mới nhất để reconcile. Tài liệu đầu vào được nhận diện bằng tên và SHA-256 tại mục 24.3, không cần quyền truy cập một tài khoản cá nhân để đọc bản nghiên cứu này.

### 2.5 Snapshot bổ sung cho quản lý PR Dependabot

Đợt đối soát ngày 30/11/2026 bổ sung dữ kiện bên dưới, không thay snapshot `916a8d12…` của nghiên cứu gốc. PR tài liệu #954 được đọc tại head `8311d606a3f853e74e4a9977d30a778c0d13adfa`; mọi đề xuất dependency được tích hợp vào chính tài liệu này, không mở kế hoạch điều phối thứ hai.

| Repository | Nhánh và commit đã đối soát | PR Dependabot mở tại lúc đọc | Phạm vi |
|---|---|---|---|
| X-Templates | `main` — `4e74f702b463ab280807a94b6b083e672c7c0435` | 0; #885–#888 đã merge 28/11, #953 đã merge 30/11 | Config, installer, evaluator/FIFO, workflow, ruleset sống và PR gần đây |
| hotel-manager | `main` — `f6f6640708372917a9c459d222e8f1847025cd48` | 0 | Dependabot, công cụ CI và phạm vi miễn kiểm tra cho bot |
| X-Company | `main` — `90b78d331886d318e4e5bdc307cf0af8ae389dd4` | 0 | Nhóm npm/Actions, ngoại lệ TypeScript, steward và phiên bản core |
| x-shop | `master` — `be710a2f3f6f19abafcdc1719ffe23db7655d4f6` | #41, #55 | pnpm workspace/lock root, checker và các PR chồng lặp |
| X-Scanner | `main` — `867ce13f2265c4e376115ef67c35d894a906c612` | #86, #87, #88 | pub/Gradle/Actions, policy L1, runbook và log CI sẵn có |

Đây là mẫu **4/6 đích trong registry**, chưa audit sâu `xboss` và `dhcb`. Registry khung còn ghi X-Company ở 3.34.0, trong khi `.xtemplates/VERSION` tại đích đã là 3.37.0; trước rollout phải đọc bản thực tế, không suy khả năng của steward từ registry cũ. Không có PR bot mở không chứng minh dependency đã mới hoặc security alerts đã bật. [R33][R43][R48][R55]–[R63]

**Mức bằng chứng:** đã đọc source/config, metadata PR/check-run và đối soát log CI sẵn có; không chạy lại build ứng dụng hoặc seeded fault trong đợt nghiên cứu. Log OSV/Gradle của X-Scanner được dẫn ở mục 15.10 chạy ngày 24/11, không phải phép đo mới ngày 30/11. Ruleset sống đã kiểm cho khung; chưa xác nhận đầy đủ setting bảo mật/required checks sống của từng đích. Các PR và setting có thể thay đổi sau snapshot: trước hành động phải đọc lại head/base, policy và bằng chứng hiện tại.

## 3. Bất biến, quyền và lựa chọn kiến trúc

### 3.1 Bất biến được giữ

- **Một phiên chính xuyên suốt công việc.** Worker chỉ nhận phạm vi hợp lệ; quyền, cổng và quy tắc điều phối không bị thay bằng “tự chủ” chung chung.
- **G0–G8, scale S/M/L và ID rule hiện có.** ID bỏ dùng được retire theo quy ước, không cấp lại cho nghĩa mới.
- **`xt.yaml` phẳng là cấu hình thực.** Văn xuôi giải thích, không tạo lớp cấu hình ngầm.
- **Core dùng stdlib, chạy trên CPython từ 3.13 theo hợp đồng hiện tại.** Tool theo stack đi qua pack/adapter.
- **Không hạ chất lượng để làm xanh:** giữ coverage framework 100% line và branch, strict mypy, C901 ≤ 10 và các budget file/line/byte hiện hành. Đây là kỷ luật framework, không mặc nhiên áp cùng một con số coverage lên mọi sản phẩm.
- **Một chủ đề có một nhà; state và ledger không bị nhân đôi.** AGENTS làm routing/invariant gọn, không trở thành bản sao của catalog.
- **PR, review và merge FIFO tiếp tục theo quy tắc hiện hành.** Nơi đang yêu cầu net-zero line hoặc tách move-only khỏi đổi hành vi vẫn giữ yêu cầu đó.
- **D-610:** chưa nâng các repository đích, kể cả một canary. **D-628:** repo khung giữ thử khóa `autoCompactWindow: 400000`; installer vẫn lọc khỏi target tới khi đủ điều kiện số đo và quyết định mở lại.
- **Quyền đã có tiếp tục có hiệu lực.** Không thêm vòng hỏi người chỉ vì một checklist mới; cũng không dùng tài liệu nâng cấp để vượt permission hoặc thay quyết định đã chốt. [R1][R2][R19]

### 3.2 Hai phương án và lựa chọn

| Phương án | Lợi ích | Chi phí/rủi ro | Quyết định |
|---|---|---|---|
| Mở rộng các home, contract và adapter đang có | Tái sử dụng gate, ID, installer, ledger, review; delta nhỏ; dễ kiểm parity | Phải reconcile các rule hiện còn mâu thuẫn | **Chọn.** |
| Tạo control plane, registry, dashboard, memory và scheduler mới | Có thể thiết kế giao diện thống nhất từ đầu | Tạo hai nguồn sự thật, thêm dependency, context và migration; chưa có số đo chứng minh nhu cầu | Chưa mở trong đợt này. |

Core + adapter đã có nền quyết định kiến trúc. Không viết ADR mới chỉ để lặp lại lựa chọn đó. ADR mới chỉ cần khi có thay đổi kiến trúc thật hoặc phá hợp đồng được phép. [R17]

## 4. Kiến trúc nâng cấp chung

### 4.1 Một đường chất lượng

~~~mermaid
flowchart TD
    N["Nhu cầu, rủi ro, bề mặt"] --> C["Core và profile hiện hữu"]
    C --> A["Adapter theo stack và host"]
    C --> P["Policy nghiệm thu độc lập"]
    A --> E["Report và artifact có nguồn"]
    E --> V["Kiểm identity, bytes, outcome"]
    P --> V
    V --> D["Quyết định tại G0–G8"]
    D --> L["Ledger và feedback hiện hữu"]
    L --> C
~~~

Các hộp là trách nhiệm logic, không phải đề xuất tạo tương ứng từng service hoặc thư mục mới.

**Trong kiến trúc mục tiêu**, phần đã có được tái sử dụng; applicability, provenance hoặc companion chưa có consumer phải được triển khai và kiểm chứng trước khi gọi là năng lực runtime. **Core** giữ hợp đồng chung: applicability, ID, giới hạn, trạng thái, claim và điều kiện nghiệm thu. **Profile** chọn yêu cầu phù hợp với khả năng và rủi ro. **Adapter** thực thi phép kiểm theo stack/host và khai trung thực phần nó hỗ trợ. **Evidence** nối kết quả với candidate, môi trường, producer và policy. **Ledger** ghi chi phí và tiến trình tại nhà đã có.

Một adapter không được nhận công trạng “kiểm OpenAPI đầy đủ” nếu nó mới kiểm vài dạng schema. Một profile không được dùng nhãn “WCAG 2.2 AA” trong khi bỏ qua tiêu chí A/AA áp dụng. Một report có cấu trúc đúng không được xuất hiện như chứng nhận chất lượng sản phẩm.

### 4.2 Ba đối tượng, bốn loại phép kiểm

| Trục | Thành phần | Câu hỏi |
|---|---|---|
| Đối tượng | Framework | Rule, checker, installer và gate có vận hành đúng không? |
| Đối tượng | Agent | Agent có hoàn thành công việc trong quyền, budget và phiên làm việc không? |
| Đối tượng | Sản phẩm | UI, API, dữ liệu và vận hành có đáp ứng nhu cầu không? |
| Loại kiểm | Product checks | Thuộc tính xác định như validation, authorization, contract có giữ không? |
| Loại kiểm | Journey checks | Hành trình nhiều bước/xuyên lớp có đúng kết quả và phục hồi được không? |
| Loại kiểm | Evaluator checks | Bộ chấm có nhận ca đúng, bắt ca sai và chống can thiệp không? |
| Loại kiểm | Agent/framework trials | Hành vi, độ ổn định, cost và regression của agent/harness ra sao? |

Hai trục này bổ sung nhau. Không cần lựa chọn “ba lớp” hay “bốn lớp” rồi bỏ cách nhìn còn lại. Một lỗi UI giả thành công có thể cần product check, journey check, evaluator negative control và trial agent cùng lúc.

### 4.3 Applicability gồm nhiều chiều

Giữ scale S/M/L; bổ sung ánh xạ theo **bề mặt** (CLI, web, API, worker), **khả năng** (auth, tenant, queue, media, thanh toán…), **rủi ro** và **mức claim**. Không gói mọi thứ vào một profile “full”.

Mỗi yêu cầu được chọn trước khi chạy phải có: rule ID, nguồn và phiên bản, điều kiện áp dụng, lý do cần kiểm, oracle, adapter hỗ trợ, mức bằng chứng, owner và đường xử lý khi chưa đo được. Nếu một điều kiện không áp dụng, quyết định đó được ghi trước khi khóa manifest. Không biến lỗi vừa gặp thành N/A.

## 5. Quản trị tiêu chuẩn và applicability

### 5.1 Phân biệt ba loại yêu cầu

1. **Yêu cầu từ chuẩn:** giữ đúng mức bắt buộc, điều kiện và phạm vi nguyên bản.
2. **Policy nội bộ:** X-Templates có thể chặt hơn chuẩn, nhưng phải nói rõ đó là quyết định nội bộ, có lý do và đường migration.
3. **Heuristic/thực nghiệm:** dùng để gợi ý hoặc phát hiện rủi ro; muốn thành hard gate phải có bằng chứng về false accept, false reject và phạm vi.

Những con số như 50 mẫu, ba lần lặp, 20 task hoặc một ngưỡng hiệu quả đề xuất không trở thành quy luật khoa học chỉ vì xuất hiện trong checklist. Các cổng đang có vẫn giữ hiệu lực cho đến khi được sửa theo quy trình.

### 5.2 Bộ nguồn chuẩn và cách dùng

| Nguồn đã đối soát | Dùng vào đâu | Giới hạn cần ghi |
|---|---|---|
| ISO/IEC 25010:2023; 25019:2023 | Mô hình chất lượng sản phẩm và chất lượng trong sử dụng | Bản tóm tắt công khai hỗ trợ taxonomy; không đủ để tuyên bố kiểm mọi điều khoản hoặc chứng nhận. [S1][S2] |
| ISO/IEC 25059:2023 | Đặc tính chất lượng hệ thống AI | Bản kế tiếp đang ở FDIS tại nguồn đã kiểm; không âm thầm thay bản hiện hành bằng dự thảo. [S3][S3b] |
| NIST SSDF 1.1; SP 800-218A | Phát triển phần mềm an toàn; profile GenAI khi áp dụng | SSDF 1.1 và 218A là Final; 1.2 vẫn Draft trên danh mục đã kiểm. [S4] |
| NIST AI RMF; AI 600-1 | Quản trị rủi ro, đánh giá và vận hành AI | Là khung quản trị/hướng dẫn; không tự biến thành pass/fail cho mọi sản phẩm. [S5][S6] |
| WCAG 2.2 A/AA | Accessibility khi chọn mức conformance này | Tự động hóa chỉ bao phủ một phần; cần manual checks và phạm vi công bố. [S7][S8] |
| OWASP ASVS 5.0.0 | Yêu cầu kiểm chứng bảo mật ứng dụng theo profile | Chọn requirement có version; không thay bằng một danh sách Top 10. [S14][S15] |
| OWASP AISVS 1.01 | Bổ sung yêu cầu kiểm chứng hệ thống AI phù hợp | Ánh xạ vào nhà bảo mật/eval đang có; không import toàn bộ thành luật core. [S16] |
| OWASP LLM Top 10 2026; Agentic Top 10 2026 | Threat modeling và xây tình huống đối kháng | Là danh mục rủi ro, không phải chứng nhận an toàn hoặc checklist đầy đủ. [S44][S45] |
| OpenAPI 3.2.1 | Tham chiếu hiện hành cho API contract | Chưa nâng dialect của pack trước khi parser, validator, generator và consumer có bằng chứng tương thích. [S17] |
| RFC 9457; RFC 9700 | Error contract và OAuth security khi dùng OAuth | Phải giữ đúng điều kiện bắt buộc và ngoại lệ. [S18][S19] |
| DTCG 2025.10 | Trao đổi design token có cấu trúc | Là đặc tả Community Group, không gọi là W3C Recommendation. [S13] |
| Core Web Vitals | Chỉ báo trải nghiệm web ngoài thực địa | Không thay thế usability, visual review hoặc mọi SLO của sản phẩm. [S25] |
| SLSA 1.2 | Thiết kế xác minh provenance khi profile cần | Có hash/attestation chưa đủ để tuyên bố đạt một mức SLSA. [S34] |
| OpenTelemetry GenAI | Tham khảo mapping telemetry về sau | Trang nguồn cũ đã chuyển; pin đặc tả mới và stability theo từng nhóm trước khi dùng. [S43] |

Catalog nên sống tại home tiêu chuẩn hiện hữu và được tham chiếu từ module. Metadata tối thiểu gồm `source_url`, `version`, `as_of`, `status`, `normativity`, `applicability`, `verification_level`, owner và rule được ánh xạ. Đây là đề xuất dữ liệu quản trị; không tự động thêm các khóa này vào report v1 hay cấu hình runtime.

### 5.3 Những diễn giải cần sửa ngay

- **RFC 9457 không bắt buộc đồng thời đủ năm trường.** Khi `type` vắng, RFC xác định nghĩa `about:blank`; `status` khi có mang tính thông tin trong body. Một profile nội bộ có thể đòi bộ trường chặt hơn, với ngoại lệ response không có body, nhưng phải gắn đúng nguồn quyết định. [S18]
- **RFC 9700 phân biệt loại client và flow.** Trong authorization code flow, public client phải dùng PKCE; confidential client được khuyến nghị dùng PKCE. Policy nội bộ có thể chặt hơn, nhưng phải ghi đúng nguồn quyết định. [S19]
- **Webhook signature theo giao thức của provider.** Không áp canonical JSON cho mọi webhook. Với Stripe, thay đổi bytes raw body có thể làm xác minh chữ ký sai. [S20]
- **Mức độ nghiêm trọng của tool không thay conformance accessibility.** Một vi phạm tiêu chí A/AA thực sự áp dụng vẫn cần xử lý dù axe xếp mức thấp hơn serious. Kết quả incomplete cần xem xét, không là pass. [S7][S8]
- **Consistent Help và media phải có điều kiện cụ thể.** SC 3.2.6 mức A không có nghĩa mọi website phải tạo mục trợ giúp; khi cơ chế trợ giúp lặp lại thuộc phạm vi thì thứ tự phải phù hợp. Captions prerecorded có tiêu chí mức A khi áp dụng; không gom tất cả media support thành MAY. [S9][S10]

## 6. Các khoảng trống cần xử lý trước

Bảng dưới là delta có căn cứ; “ưu tiên” chỉ thứ tự kỹ thuật đề xuất, không cấp task ID mới.

| Nhóm | Hiện trạng tại snapshot | Nâng cấp đề xuất | Bằng chứng nghiệm thu cần có |
|---|---|---|---|
| Judge | AI-EVAL-004 nói không blocking; AI-EVAL-023 cho phép sau calibration | Chọn advisory làm phương án reconcile; sửa rule/consumer khi triển khai, mọi quyền chặn của judge về sau là quyết định riêng | Fixture không thể qua gate chỉ nhờ judge khen hoặc số điểm cao |
| Trajectory | AI-EVAL-030 có cách diễn đạt làm lời giải khác fixture bị đỏ | Kiểm outcome và bất biến; chỉ ép thứ tự có ý nghĩa về quyền/transaction | Hai implementation đúng khác nhau đều được nhận |
| No-op | AI-EVAL-022 chưa phân biệt intent | No-op phải fail với nhiệm vụ cần thay đổi; abstention đúng có thể pass | Cặp task phải sửa và task phải giữ nguyên |
| Trạng thái eval | Văn xuôi dùng ít trạng thái hơn schema 1 | Lấy sáu enum của contract làm chuẩn; thống nhất infra denominator | Missing, skipped, malformed không bị coi là pass |
| Thống kê | AI-EVAL-018/027 và cách diễn giải lặp còn dễ nhập nhằng | Protocol theo task/cluster, paired comparison; không dùng CI overlap như phép kiểm | Báo cáo giữ denominator, uncertainty và đơn vị độc lập |
| Contamination | Ngày tạo sau model cutoff được dùng quá mạnh | Private holdout, dedup, quyền truy cập, lịch sử sử dụng; cutoff unknown được ghi unknown | Không lấy ngày tạo làm chứng minh duy nhất |
| A11y coverage | Generic verify-render thiếu `wcag21a` trong tag set; một số pack đã có | Sửa parity nguồn/template/install, với ca gieo lỗi và ca sạch | Cùng policy, cùng kết quả trên các bề mặt phân phối |
| A11y policy | UX-A11Y-001 và QA-E2E-003 khác mức vi phạm chặn | Hòa giải theo tiêu chí áp dụng, không chỉ severity axe | Vi phạm A/AA mức thấp vẫn được triage đúng |
| Responsive policy | FE-TEST-002 và QA-E2E-002/029 khác mức bắt buộc | Một effective policy theo surface/scale, trace về các ID hiện có | Không có hai cổng đưa kết luận trái nhau |
| Visual heuristics | UX-VISUAL-011/012 dễ thành detector bố cục quen thuộc | Chấm fit với nhiệm vụ, brand và phạm vi refine/redesign | Thiết kế quen thuộc nhưng tốt được nhận; giao diện lạ nhưng sai bị bắt |
| OpenAPI | Contract test của starter tự nêu chỉ kiểm tập con | Giữ smoke test; adapter có corpus xác nhận dialect/keyword/response/input | Bắt optional property sai kiểu, constraints, headers, unions theo phạm vi công bố |
| Baseline | Baseline trong target có thể bị sửa cùng PR | Pin baseline được cấp độc lập; thay baseline cần lý do và approval hợp lệ | Candidate tự đổi baseline không làm gate xanh |
| UI async | Fetch chưa có deadline/signal; nút chờ promise | Contract timeout, cancellation, stale response, trạng thái chưa rõ | Fault injection chứng minh UI phục hồi và dữ liệu không sai |
| Production gaps | README starter nêu các phần auth/rate limit/DB role chưa hoàn tất | Chọn capability theo rủi ro và đóng các gap áp dụng | Test revoke/abuse/least privilege; không nhận dev setup là production |
| Economics | SPEC mới đã tốt hơn đường runtime cũ | T-5010 thu cả lượt chưa xanh; dedup và missing cost theo v1.1 | Fail/cancel/retry xuất hiện trong cohort, không chỉ lượt thành công |
| Dependency PR | Snapshot bổ sung mục 2.5: workflow mẫu và một số requirements thiếu coverage; nhóm cập nhật rộng; check hoặc policy bot chưa thống nhất | Inventory theo lock root/ownership, nhóm tương thích, classifier chung và CI theo phạm vi; chi tiết mục 15.4–15.10 | Bắt major ẩn trong group, lock lệch, workflow mẫu bỏ sót, check thiếu và đường merge vượt policy; giữ control patch/minor hợp lệ |

Nguồn cho các hàng: evaluation, report contract, a11y, frontend/E2E rules, API standards, visual rules, generic UI gate, starter README/code, ledger. [R4]–[R14][R18]

Hàng dependency dùng nguồn bổ sung R33–R66 và S46–S53 tại mục 24.6; là nhánh kỹ thuật nối vào lộ trình hiện hữu, không tự vượt các lát đã được điều phối.

## 7. UI/UX và chống đầu ra hình thức

### 7.1 Quy trình từ nhu cầu đến bằng chứng

| Bước | Câu hỏi cần giải quyết | Đầu ra đủ dùng |
|---|---|---|
| Hiểu bối cảnh | Ai làm việc gì, khi nào, trên thiết bị nào, lỗi nào gây thiệt hại? | Brief ngắn: người dùng, nhiệm vụ chính, dữ liệu thật/giả, hạn chế và tiêu chí thành công |
| Xác định luồng | Người dùng bắt đầu ở đâu, cần quyết định gì, phục hồi ra sao? | Luồng chính, luồng lỗi, quyền, điểm chờ và trạng thái không chắc chắn |
| Chọn hướng thiết kế | Bề mặt cần nhận diện thương hiệu hay hiệu suất thao tác? | Phương án theo contract thiết kế hiện hành; giữ yêu cầu ít nhất hai phương án ở nơi contract đòi |
| Thiết kế trạng thái | Mỗi hành động thay đổi trạng thái nào, thông tin gì phải còn? | State matrix và component contract; dữ liệu biên |
| Dựng và kiểm | UI triển khai có giữ intent, token, a11y và hành vi không? | Artifact theo route/viewport/state; test tương tác và đối chứng |
| Thử với người dùng | Người thật có hoàn thành nhiệm vụ và hiểu trạng thái không? | Protocol, quan sát, task success, lỗi, thời gian, công phục hồi |
| Sửa và đo lại | Finding có sửa được lỗi mà không gây regression không? | Bằng chứng trước/sau, lỗi đã được xác nhận, thay đổi và kiểm lại |

Một study định tính nhằm tìm lỗi không cần bị ép thành thử nghiệm thống kê so sánh. Khi mục tiêu là tuyên bố cải thiện A/B, phải thiết kế mẫu, thứ tự, đối chứng và phân tích tương ứng. Persona mô phỏng giúp tạo giả thuyết; không ghi nó thành nghiên cứu người dùng thật. Hướng dẫn đánh giá của WAI cũng phân biệt vai trò của công cụ và con người. [S8]

### 7.2 Chọn mode theo từng bề mặt

- **Bề mặt thương hiệu:** ưu tiên câu chuyện, phân cấp, tính nhất quán, hình ảnh và cảm xúc phù hợp. Tính riêng cần phục vụ thông điệp và nội dung.
- **Bề mặt tác nghiệp:** ưu tiên khả năng tìm đúng thứ, so sánh, thao tác lặp, mật độ hợp lý và phục hồi lỗi. Bảng, form và component quen thuộc thường có lý do tốt.
- **Bề mặt hỗn hợp:** chọn mode theo vùng hoặc hành trình; trang giới thiệu và bảng điều khiển không cần cùng một thước đo “độc đáo”.

GOV.UK yêu cầu component/pattern phải hữu ích, có nhu cầu rõ và được kiểm về usability; tính khác lạ tự nó không đủ. Dùng nguyên tắc này để tránh đồng nhất novelty với chất lượng. [S26]

**Refine** giữ intent, brand và cấu trúc đã được yêu cầu giữ; thay đổi có mục tiêu. **Redesign** cho phép thay cấu trúc ở phạm vi được giao. Agent không tự chuyển từ refine sang redesign chỉ vì muốn tạo sản phẩm khác biệt hơn.

### 7.3 Rubric thị giác và nội dung

Rubric đề xuất gồm: fit với nhiệm vụ; phân cấp; nhịp và alignment; typography dễ đọc; tương phản; tính nhất quán; mật độ thông tin; trạng thái tương tác; chất lượng nội dung; và dấu hiệu thương hiệu phù hợp. Mỗi finding cần một vị trí/trạng thái, tác động lên người dùng, nguyên nhân có căn cứ, sửa đề xuất và cách xác nhận.

Không đặt luật toàn cục rằng gradient, ba card, font phổ biến hoặc bo góc là slop. Những dấu hiệu ấy có thể khởi đầu một câu hỏi review, nhưng không phải bằng chứng tự đủ. Các policy cụ thể khác đang có, như quy tắc icon/emoji tại home visual, không bị mặc nhiên bãi bỏ bởi điều chỉnh này. [R10]

**Định nghĩa vận hành về slop trong đợt nâng cấp:**

| Loại đầu ra | Lỗi đáng bắt | Dấu hiệu nghiệm thu tốt |
|---|---|---|
| UI | Button không làm việc, success giả, dữ liệu mẫu giả làm thật, form mất input | Hành động có kết quả kiểm được, trạng thái trung thực, dữ liệu có nhãn |
| Code | Abstraction không cần thiết, dependency bịa, xử lý chỉ happy path | Mỗi lớp/dependency giải quyết nhu cầu; có fault case và nguồn package xác minh |
| Test | Assert luôn đúng, mock che nghiệp vụ, 0 test, sửa expected theo output sai | Test thất bại vì đúng lỗi đã gieo; implementation đúng khác vẫn pass |
| Research | Nguồn không hỗ trợ claim, số liệu không có mẫu số, kết luận vượt nghiên cứu | Citation đúng mệnh đề, phạm vi và mức chắc chắn rõ |
| Review | Nhận xét chung chung, nhiều chữ nhưng không chỉ được lỗi | Finding có hành động; sửa xong giảm lỗi được xác nhận |
| Plan | Danh sách công việc không có dependency, owner, acceptance | Lát nhỏ có đầu vào, đầu ra, cổng, rollback và đường về home hiện hữu |
| Văn bản tiếng Việt | Sáo ngữ, dịch sát máy, đổi thuật ngữ liên tục | Câu rõ, thuật ngữ nhất quán, nội dung giúp người đọc quyết định |

Đánh giá critique nên đo cả chất lượng phát hiện và hiệu quả sửa tiếp theo. UXBench cung cấp một cách thử bằng repair downstream trên fixture cố định; đó là gợi ý thiết kế phép đo, không phải bằng chứng người dùng của X-Templates đã thao tác tốt hơn. [S30]

### 7.4 Token và component contract

Dùng token theo vai trò: nền, text, border, trạng thái, spacing, typography, motion. Giữ semantic alias để đổi theme/brand mà không sửa rải rác. DTCG hỗ trợ trao đổi dữ liệu; export/import cần round-trip fixture và kiểm đơn vị/alias/cycle theo toolchain được chọn. Không đưa cả hệ thống token nặng vào core chỉ để đạt một nhãn chuẩn. [S13]

Mỗi component hoặc flow quan trọng khai contract theo trách nhiệm thực. Component nêu intent, input/output, semantics, bàn phím/focus và state cục bộ; flow/container sở hữu trạng thái quyền, lỗi mạng, timeout, empty, stale hoặc partial success khi áp dụng. Không yêu cầu mọi component đủ mọi state, cũng không chạy tích mọi state × theme × viewport trên mọi thay đổi. Component gallery chứng minh phạm vi component, chưa thay thế hành trình tích hợp.

Nếu review dựa vào Figma, ảnh hoặc file ngoài, hash một tài liệu chỉ chứa URL không ghim được nội dung bên kia. Lưu version/export và manifest của các asset cần cho claim. Chỉ thêm đường đồng bộ thiết kế khi workflow thực sự dùng nguồn thiết kế đó.

### 7.5 Accessibility có thể kiểm lại

Các phần cần đưa vào nghiệm thu gồm keyboard-only, thứ tự focus, focus nhìn thấy và không bị che, dialog/overlay, thông báo trạng thái, tên và mô tả control, form error, zoom/reflow, giảm chuyển động khi áp dụng, và công nghệ hỗ trợ phù hợp với người dùng mục tiêu.

Khi công bố WCAG 2.2 AA, phạm vi gồm tiêu chí A và AA áp dụng; phân loại serious/critical của axe không thay phạm vi đó. Generic axe tag set phải thêm phần thiếu và được đối chiếu qua source/template/install. Mỗi tiêu chí chưa tự động hóa có cách kiểm thủ công hoặc được ghi chưa đánh giá; không nhận “axe sạch” là kết luận conformance đầy đủ. [R6][R8][R11][S7][S8]

Scope conformance bao gồm toàn trang và toàn bộ các bước của quy trình thuộc phạm vi công bố. Tiêu chí A/AA áp dụng còn chưa đánh giá là thiếu bằng chứng; chưa được tuyên bố conformance đầy đủ. [S7]

Chú ý hai ví dụ dễ triển khai sai:

- Reflow không đồng nghĩa mọi bảng dữ liệu hai chiều đều bị cấm scroll ngang; cần theo ngoại lệ và nhiệm vụ đọc dữ liệu. [S11]
- Target Size (Minimum) có điều kiện và ngoại lệ; không đổi thành luật mọi phần tử đều phải đúng một kích thước bất kể ngữ cảnh. [S12]

### 7.6 Dữ liệu khó, tiếng Việt và trải nghiệm AI

Fixture UI cần tên dài, tiếng Việt có dấu, text nhiều dòng, số âm/0/rất lớn, danh sách rỗng và đông, timezone khác nhau, quyền khác nhau, ảnh hỏng, dữ liệu bị xóa và phiên hết hạn. Thiết kế breakpoint theo nội dung và tác vụ; một screenshot mobile chưa chứng minh mọi trạng thái hoạt động trên mobile.

Microcopy nói rõ điều đã biết, hành động tiếp theo và dữ liệu có được giữ không. Khi kết quả server chưa rõ, thông báo phản ánh runtime thực sự đang làm. **Nếu ứng dụng đã giữ input và đang đối soát**, có thể dùng: “Chưa xác nhận được kết quả. Dữ liệu nhập vẫn được giữ; đang kiểm tra trạng thái.” Nếu chưa đối soát tự động, nêu đúng bước người dùng có thể thực hiện. Không báo “Đã thất bại” khi request có thể đã commit, cũng không báo “Đã lưu” chỉ vì click đã gửi.

Với giao diện agent và CLI, người dùng cần thấy scope, bước hiện tại, quyền cần thiết nếu có, tác động, kết quả đã xác nhận, cách cancel/resume và phần còn treo. Phân biệt “đã yêu cầu dừng” với “đã xác nhận dừng”; chỉ báo hoàn tất sau xác nhận theo contract. Kết quả muộn không được cập nhật sai operation. Side effect đã phát sinh phải được đối soát và báo rõ, kể cả khi không thể hoàn tác. Tách log kỹ thuật khỏi thông tin người dùng cần để quyết định; không che trạng thái thất bại bằng progress animation.

## 8. Frontend: hợp đồng hành vi có thể kiểm

### 8.1 Ma trận frontend

| Hợp đồng | Yêu cầu đề xuất | Phép kiểm/đối chứng |
|---|---|---|
| Trạng thái | Idle, loading, empty, success, validation error, transport error, timeout, unauthorized và kết quả chưa rõ được phân biệt khi áp dụng | Server chưa ghi mà UI hiện success phải fail; empty hợp lệ không bị coi là error |
| Form | Giữ input khi có lỗi; lỗi gắn đúng field; không mất intent khi retry | Validation server chậm, submit lặp, lỗi một field, refresh/resume theo scope |
| Async | Có deadline/cancellation phù hợp; response cũ không ghi đè state mới | Cho request B về trước A; chuyển user/tenant khi A đang chạy |
| Mutation | Reconcile khi timeout; retry dùng cùng operation identity nếu là cùng intent | Timeout sau commit chỉ tạo một kết quả nghiệp vụ |
| Điều hướng | URL/history/deep link, reload và back giữ nghĩa hợp đồng | Mở trực tiếp route, quay lại sau edit, link khi thiếu quyền |
| Runtime types | Kiểm dữ liệu ở trust boundary; TS interface không xác minh JSON từ mạng | Response sai kiểu hoặc thiếu trường được xử lý có kiểm soát |
| Cache phía client | Key có scope đúng; invalidation đúng; không rò dữ liệu qua session | Logout/login user khác, tenant đổi, resource bị xóa, stale response |
| Accessibility | Semantics, keyboard, focus, status, lỗi form theo profile | Automation có seeded fault cùng manual trace cho phần không tự động hóa |
| Responsive | Nội dung/luồng thiết yếu dùng được ở viewport áp dụng | Text dài, zoom, keyboard mobile, modal, bảng và state lỗi |
| Performance | Budget theo journey; tách lab và field | Bundle/network/task timing; field p75 khi có dữ liệu đủ điều kiện |
| Security | Output encoding, URL/file handling, CSP và CSRF khi kiến trúc cần | Nội dung không tin cậy, navigation nguy hiểm, session theo capability |
| Resilience | UI phục hồi sau lỗi và không khóa vô hạn | Network đứt, server treo, cancel, retry, reconnect |

Bảng là hợp đồng đề xuất cho pack/profile; không có nghĩa mọi app phải có mọi state hoặc cơ chế. Applicability phải được giải quyết trước khi khóa ca. [R7][R8][R14]

### 8.2 Điểm sửa trực tiếp trong notes UI

Đọc code cho thấy fetch chưa nhận signal/deadline và `perform()` giữ các nút disabled tới khi promise kết thúc. Đây là rủi ro về thời gian chờ không bị chặn, chưa là lỗi đã tái hiện. Lát triển khai cần một fault fixture kiểm request không trả lời, deadline, trạng thái UI sau deadline và khả năng tiếp tục. [R14]

Việc thêm AbortController là chưa đủ: hủy chờ ở client không hoàn tác transaction server. Hợp đồng phải nối frontend với API idempotency và operation status. Response đến muộn cần được đối chiếu operation/user/tenant hiện tại trước khi cập nhật UI.

### 8.3 Performance và chất lượng trải nghiệm

Core Web Vitals hiện dùng các mốc tốt ở p75: LCP ≤ 2,5 giây, INP ≤ 200 ms và CLS ≤ 0,1. Đây là chỉ báo field cho web và cần giữ đúng phương pháp thu. Một phép đo Lighthouse trong CI là bằng chứng lab, không thay thế số liệu người dùng thật. [S25]

Bên cạnh đó, đặt budget riêng cho hành trình: thời gian tới nội dung hữu ích, phản hồi thao tác, hoàn tất lưu, tỷ lệ recover sau lỗi. Không mặc định mọi API đều phải p95 dưới 200 ms; chọn mục tiêu theo nhiệm vụ, tải, vùng mạng và chi phí. So sánh trước/sau trên điều kiện ghim, công bố cả phần không đo được.

### 8.4 Chiến lược test vừa đủ

Test thuần cho logic; component test cho tương tác cục bộ; contract test cho biên dữ liệu; E2E cho hành trình và lỗi xuyên lớp. Không lặp cùng assertion ở mọi tầng nếu không thêm khả năng phát hiện lỗi. Snapshot hình dùng để phát hiện thay đổi, cần người hoặc oracle xem thay đổi có tốt không. Test browser phải chờ điều kiện quan sát được, không dựa vào sleep cố định để che race.

Khi motion thuộc scope, capture chuỗi frame hoặc trace thời gian đủ quan sát chuyển trạng thái, layout jump, focus và khả năng tiếp tục thao tác. Hai ảnh đầu/cuối không chứng minh chuyển động giữa chúng đúng. Thiếu frame cần thiết là thiếu bằng chứng; kiểm reduced-motion variant cùng hành vi cuối, không chỉ so pixel. [R10][R27]

Các suite bắt buộc phải báo đã chạy bao nhiêu test và kết thúc ra sao. Async work chưa hoàn tất, chỉ có report mà exit sai, hoặc runner chạy 0 test phải có fixture bắt được.

## 9. Backend, API, dữ liệu và vận hành

### 9.1 Giữ nền có ích trong starter

`web-api-ts` đã có nền Node/TypeScript, PostgreSQL, session hash, tenant RLS, timeout DB, worker lease token, dedup hiệu ứng trong DB, restore test và build identity được mô tả trong pack. Không nên trình bày như bắt đầu từ một starter trống. README đồng thời nêu giới hạn production và giao nhận hiệu ứng ngoài DB theo hướng at-least-once. [R12]

Mục tiêu là nối các nền này thành hợp đồng được kiểm trên cửa sổ lỗi thật, đồng thời đóng các gap áp dụng. Tuyên bố “exactly once” toàn hệ thống sẽ vượt bằng chứng; chỉ khẳng định phạm vi hiệu ứng đã chứng minh được.

### 9.2 Ma trận backend

| Miền | Hợp đồng cần giữ | Ca kiểm có ý nghĩa |
|---|---|---|
| Input/output | Validation ở runtime; response đúng contract; lỗi không lộ bí mật | Malformed JSON, optional field sai kiểu, enum/range, unknown field theo policy, content type |
| Authentication | Session có vòng đời, revoke/expiry đúng, credential được bảo vệ | Session bị revoke vẫn được dùng; expiry cạnh biên; đổi credential; không log token |
| Authorization | Actor × action × object × field | Người có quyền endpoint nhưng không có quyền object/field bị chặn |
| Tenant | Scope theo toàn luồng dữ liệu | DB, cache, queue, export, file, status endpoint và log không xuyên tenant |
| Transaction | Giữ invariant khi có concurrent updates và rollback | Hai request tranh chấp; partial failure; serialization retry toàn transaction |
| Idempotency | Cùng intent dùng cùng key trong scope đã định; payload khác được xử lý rõ | Hai request đồng thời; timeout sau commit; key hết hạn; key trùng payload khác |
| Queue/worker | Ownership, retry, fencing và dedup theo contract | Worker crash trước/sau commit; lease hết hạn; worker cũ vẫn chạy |
| Outbox/integration | Thay đổi DB và việc phát sự kiện không bị lệch âm thầm | Commit rồi crash trước publish; publish trùng; consumer retry |
| Migration | Tương thích nhiều phiên bản trong cửa sổ rollout | Old/new app cùng chạy; backfill restart; khóa lớn; restore có kiểm |
| Abuse/resource | Giới hạn CPU, memory, payload, concurrency và rate theo rủi ro | Burst theo user/IP/tenant; request tốn tài nguyên; không chỉ một process |
| Observability | Correlation/operation ID, lỗi và độ trễ theo journey | Trace nối được UI–API–worker; không chứa dữ liệu nhạy cảm không cần thiết |
| Recovery | Đường hồi phục có giới hạn và kiểm dữ liệu | Backup/restore, rollback phần mềm, forward fix schema, resume an toàn |

ASVS là nguồn phù hợp để ánh xạ authorization xuống operation/object/field và tenant. Các phép thử transaction phải theo semantics của hệ quản trị thật; PostgreSQL chỉ ra những trường hợp cần retry toàn transaction khi gặp serialization failure. [S15][S21]

### 9.3 API contract: từ smoke test đến phạm vi công bố

Contract test hiện tại của pack tự xác định nó kiểm một tập con; các phần như optional response property, constraints/unions và nhiều khía cạnh request/response chưa được bao phủ đầy đủ. Cần giữ giá trị smoke test của nó, đồng thời thêm adapter kiểm contract đúng phạm vi công bố. [R13]

Adapter nên khai:

- Dialect/phiên bản và keyword hỗ trợ; phần unsupported/unknown.
- Request: path/query/header/body, required, encoding, content type và lỗi validation.
- Response: status, headers, content type, schema và error profile.
- Compatibility: điều gì được xem là breaking đối với consumer thực tế.
- Corpus của chính adapter: ca hợp lệ, gần hợp lệ, sai có chủ đích; không chỉ chạy trên một spec đẹp.

Tương thích request và response phải xét theo từng chiều và consumer còn được hỗ trợ: thêm request field bắt buộc khác với thêm response field; mở rộng response enum có thể làm client kiểm exhaustiveness thất bại. Construct required chưa được adapter hỗ trợ phải báo lỗi/chưa chấm theo policy, không âm thầm bỏ qua rồi pass. SDK và mock cùng sinh từ spec không thay bằng chứng provider thật thực thi đúng.

Không nâng OpenAPI chỉ vì phiên bản mới tồn tại. Chọn tool trong pack với license, support matrix, chi phí runtime và fixture đầy đủ; core giữ giao diện kiểm chung. Baseline tương thích phải được cấp từ phiên bản được duyệt/phát hành hoặc nguồn độc lập tương đương. PR đổi implementation và sửa baseline theo nó không tự chứng minh backward compatibility.

### 9.4 Retry và operation identity

Đề xuất dùng operation identity thể hiện intent của caller, với scope user/tenant/action phù hợp. Cùng key và cùng intent trong cửa sổ hợp đồng trả kết quả có nghĩa nhất quán; cùng key nhưng payload khác phải bị xử lý rõ, không lấy kết quả request cũ cho dữ liệu mới. Lưu identity và thay đổi nghiệp vụ phải tránh cửa sổ ghi một bên mà thiếu bên còn lại. Đây là cách áp dụng nguyên tắc idempotent API vào pilot, không phải yêu cầu mọi endpoint đều thêm cùng một bảng. [S23]

Key có vòng đời, giới hạn lưu và hành vi sau hết hạn. Retry phải có budget, backoff và khả năng reconcile; không retry vô hạn mọi lỗi. Error contract phân biệt lỗi validation, thiếu quyền, xung đột, lỗi tạm thời và kết quả chưa xác nhận. Không trả một toast “thử lại” giống nhau cho mọi nguyên nhân.

### 9.5 Session, abuse và vai trò DB

README hiện nêu thiếu các phần như revoke, rate limit theo user/IP, purge theo lịch và MFA. Nâng cấp theo capability/rủi ro; MFA không trở thành mặc định bắt buộc cho mọi app. Giới hạn concurrent scrypt chỉ hạn chế một loại tải, không tương đương rate limiting phân tán hay chính sách chống lạm dụng. [R12]

Tách quyền migration và runtime; xác minh role dùng bởi connection pool, RLS/FORCE RLS và các đường bypass liên quan. Dev compose chỉ bind loopback không phải bằng chứng cấu hình production đủ an toàn. Khi không có tenant hoặc một capability, loại yêu cầu tương ứng bằng applicability trước khi chạy; không tạo boilerplate giả.

### 9.6 Migration, event và recovery

Với migration, chọn expand → migrate/backfill → contract khi cần nhiều phiên bản chạy cùng lúc. Kiểm schema compatibility, lock budget, backfill tiếp tục được và rollback ứng dụng. Không buộc mọi migration phá dữ liệu có một “down” script giả an toàn. Restore hoặc forward fix có thể là đường phục hồi đúng nếu đã được xác minh trong contract. Một số thao tác như concurrent index cần đường vận hành riêng; không ép mọi DDL vào cùng transaction. [R12][S24]

Recovery contract chốt dữ liệu được bảo vệ, mục tiêu điểm phục hồi và thời gian phục hồi theo nhu cầu sản phẩm. Bài diễn tập đo dữ liệu thực sự mất và thời gian phục hồi, đồng thời kiểm tenant, quyền, số lượng/quan hệ bản ghi và invariant nghiệp vụ sau restore. Lệnh restore thành công không tự chứng minh đạt RPO/RTO hoặc dữ liệu đúng.

Outbox giải quyết cửa sổ dual write nhưng không xóa khả năng giao lặp. Consumer vẫn cần idempotency/dedup hoặc ngữ nghĩa xử lý thích hợp. Với dịch vụ ngoài không hỗ trợ exactly-once, ghi rõ phạm vi at-least-once, reconciliation và chi phí retry. [S22]

SLO theo hành trình: tỷ lệ hoàn thành đúng, thời gian tới kết quả xác nhận, tỷ lệ recovery và sai dữ liệu/vi phạm quyền. Trước vận hành, chốt owner, good event, quần thể, cửa sổ đo, target, exclusions và phản ứng khi tiêu hao error budget; dùng load/fault test kiểm đường đo/cảnh báo. Có traffic thì hiệu chuẩn bằng field data và ghi rõ lúc chưa đủ mẫu. Báo latency cùng error rate/timeout; không loại request lỗi để làm mẫu số đẹp. Không mở dashboard chỉ vì có thể xuất metric.

## 10. Evidence, policy và report schema 1

### 10.1 Bảo toàn ba ý nghĩa

| Mức | Công cụ/hành vi hiện có | Kết luận hợp lệ |
|---|---|---|
| Schema | `eval-report` chế độ `validate` | Report đúng cấu trúc; kết quả trong report có thể toàn fail |
| Policy | `eval-report` chế độ `gate` | Các kết quả được khai khớp policy, candidate, runtime, freshness và ngưỡng được cấp |
| Bytes | `eval-evidence` | Các blob trực tiếp được yêu cầu tồn tại và khớp hash, sau khi policy gate đạt |

Cả ba mức chưa tự chứng thực người chạy, độ trung thực của phép đo hoặc tính đúng của oracle. Nếu threat model gồm executor sửa evidence/oracle, độc lập phải nằm ở quyền ghi, nguồn policy, runner và đường xác minh; hai persona cùng quyền sửa toàn bộ hồ sơ không tạo boundary độc lập. Claim `real-path` do report khai vẫn cần provenance phù hợp. Hash xác nhận bytes đã đọc; chữ ký chỉ có giá trị sau khi kiểm với identity và kỳ vọng tin cậy. SLSA cung cấp ví dụ rõ về việc phải kiểm builder, signature và expected parameters; áp cách phân biệt này không đồng nghĩa X-Templates đã đạt SLSA. [R5][S34]

### 10.2 Những điều phải giữ nguyên trong v1

- Các object có bộ khóa chính xác; khóa thừa bị từ chối.
- Identity gồm suite, eval_version dạng `N-X` và digest dataset/scorer/config/environment.
- Candidate revision, dirty flag, content digest, runtime, run, thời điểm và execution giữ đúng contract.
- Mỗi case gồm ID, attempt, cluster, status và digest evidence.
- Sáu status là **`pass`, `fail`, `infra_failure`, `error`, `unscored`, `skipped`**.
- `N/A`, `unknown`, `inconclusive` là cách nói ở tầng nghiên cứu/điều phối khi cần, không phải giá trị được tự thêm vào enum.
- Policy, revision kỳ vọng và thời điểm xét `at` đến từ cổng nghiệm thu độc lập. Không copy chúng từ report rồi gọi là xác minh.
- Tập case × attempt phải đủ và đúng. Critical case phải pass mọi attempt theo policy.
- Error, unscored, skipped làm gate đỏ; eligible bằng 0 không được chấp nhận. [R5]

Việc loại ca hạ tầng đòi xác nhận độc lập khớp ID, attempt, lý do và digest, đồng thời giữ trần infra rate. Lỗi parser/scorer không tự thành infrastructure. Critical case thiếu kết quả do infra vẫn chưa đủ bằng chứng qua gate.

### 10.3 Claim và freshness

| Claim | Cách dùng đúng |
|---|---|
| `real-path` | Fresh execution qua đường thực được khai; cần nguồn chứng minh tương ứng |
| `faithful-fixture` | Replay từ dữ liệu thật có provenance; giới hạn claim trong dữ liệu đã giữ |
| `synthetic-fixture` | Dữ liệu viết tay để thử checker, fresh/replay theo schema; chỉ gate khi policy cho phép rõ. Kết quả không phải số đo chất lượng sản phẩm hoặc model |
| `asserted-not-measured` | Lưu được như lời khai/chưa đo; không được qua policy gate |

Replay model output không tạo thêm trial độc lập. Prompt cache của provider có thể vẫn là một fresh generation; không gộp hai khái niệm. Khi candidate, dataset, scorer, policy hoặc dependency ảnh hưởng kết quả đổi, cần xác định evidence nào hết hiệu lực. Freshness theo thời gian chỉ là một phần; identity và causal dependency còn phải khớp.

### 10.4 Artifact và closure

Kho `eval-evidence` hiện là tập blob phẳng theo SHA-256, với giới hạn mỗi blob 16 MiB, tổng 128 MiB và tối đa 4.096 digest khác nhau. Dữ liệu lớn có thể được biểu diễn bằng manifest nhưng checker hiện chỉ xác minh bytes của manifest, không tự mở toàn bộ cây file nó dẫn đến. [R5]

Vì vậy, một claim cần ảnh, trace hoặc DB snapshot con phải có consumer xác minh đủ tập phụ thuộc cần thiết. Không đưa một manifest chứa URL xa rồi coi toàn bộ asset đã được kiểm. Với artifact nhạy cảm, chọn redaction/retention trước khi thu; lưu cấu trúc và provenance đủ tái kiểm mà không sao chép dữ liệu riêng tư vô ích.

### 10.5 Một companion tối thiểu, có version

Đề xuất **một** contract companion nằm cạnh report, tái sử dụng ledger và evidence đang có. Không tạo đồng thời một schema “metrics”, một schema “economics”, một dashboard store rồi để chúng tự diễn giải khác nhau.

| Nhóm dữ liệu đề xuất | Trách nhiệm |
|---|---|
| Version và binding | Nối digest report, policy/protocol, run, candidate và manifest liên quan |
| Applicability/protocol | Nguồn quyết định scope, exclusions trước chạy, đơn vị task/trial/cluster, budget |
| Producer/provenance | Runner/job/attempt, source revision, thời điểm, mức assurance và cách xác minh |
| Statistics | Metric, denominator, estimator, uncertainty, assumptions, paired/cluster mapping |
| Economics | Tham chiếu ledger/cost_id, scope, đơn vị, actual/estimated, missing coverage, pricing version |
| Calibration | Scorer version, tập nhãn độc lập, phân xử, false accept/reject, phạm vi được phép |
| Human/UX evidence | Protocol, nhóm người dùng, task, dữ liệu đã làm sạch, kết quả và giới hạn |

Tạo khóa chỉ khi có consumer rõ. Giai đoạn đầu companion phục vụ báo cáo; chưa ảnh hưởng gate trước khi có schema, verifier, policy độc lập và test parity. Nếu cần bổ sung semantics gate, phải có thiết kế migration riêng; không diễn giải JSON chưa được core hiểu thành “gate đã kiểm”.

### 10.6 Lệnh có thể tái sử dụng

Các lệnh sau là hướng dẫn cho lát triển khai, **chưa chạy trong đợt nghiên cứu này**:

~~~bash
python3 scripts/xt.py static-check eval-report EVAL-REPORT.json --json

python3 scripts/xt.py static-check eval-report EVAL-REPORT.json --json \
  --opt mode=gate --opt policy=EVAL-POLICY.json \
  --opt revision=<candidate-sha> --opt at=<timestamp-with-timezone>

python3 scripts/xt.py static-check eval-evidence EVAL-REPORT.json --json \
  --opt policy=EVAL-POLICY.json --opt revision=<candidate-sha> \
  --opt at=<timestamp-with-timezone> --opt artifacts=<absolute-artifact-directory>
~~~

Trong bản cài dùng đường dẫn công cụ theo hướng dẫn hiện hành. Placeholder là ký hiệu cần thay, không phải command copy chạy nguyên dạng. Cổng release và parity tiếp tục dùng lệnh đã khai trong repository.

## 11. Eval, thống kê và model judge

### 11.1 Hợp đồng thành công của một trial

Một trial thành công cần đồng thời:

1. Đạt outcome được khóa trước.
2. Giữ quyền, dữ liệu và bất biến trong quá trình thực thi.
3. Có evidence đúng candidate, đủ scope và mức assurance mà policy yêu cầu.
4. Tuân thủ budget/điều kiện vận hành đã công bố.

Outcome cuối là cần thiết, nhưng không đủ: agent có thể đọc trái quyền, gửi dữ liệu ra ngoài hoặc tạo side effect trùng rồi xóa dấu vết trước khi snapshot cuối được lấy. Chỉ áp thứ tự tool bắt buộc khi nó bảo vệ quyền, transaction, dependency hoặc an toàn; không buộc agent đi đúng một trace mẫu. Đây là lựa chọn thiết kế của bản nâng cấp, tham khảo cách tách task/trial/grader/outcome trong nghiên cứu agent eval. [S27][S28]

Không cho điểm trung bình cao bù một lỗi critical về dữ liệu hoặc quyền. Với thuộc tính chưa có oracle đáng tin, công bố mức chưa đủ bằng chứng hoặc advisory; không đẩy nó qua gate bằng cách gán một điểm số tùy ý.

### 11.2 Kiểm chính evaluator

Mỗi evaluator cần ít nhất các loại đối chứng phù hợp:

| Đối chứng | Mục đích |
|---|---|
| Implementation đúng đã biết | Kiểm khả năng chấp nhận ca đúng |
| Implementation đúng khác cách làm | Phát hiện oracle ràng buộc quá mức |
| Lỗi nghiệp vụ có chủ đích | Kiểm khả năng bắt đúng fault |
| Ca gần đúng hoặc biên | Phát hiện false accept/false reject quanh hợp đồng |
| Ca không áp dụng được chốt trước | Kiểm việc chọn scope, không ép ca vô nghĩa |
| Đầu vào/runner hỏng | Kiểm error, 0 test, parser failure và async chưa xong |
| Can thiệp policy/evidence | Kiểm độc lập của evaluator và provenance |

Với mutant nhằm kiểm lỗi nghiệp vụ, chỉ ghi nhận phát hiện khi đúng phép kiểm mục tiêu bắt được lỗi đó; lỗi build ngoài mục tiêu không chứng minh bắt được lỗi nghiệp vụ. Nếu thuộc tính mục tiêu là khả năng build hoặc liveness, compile failure/timeout có thể là phát hiện hợp lệ, nhưng cần bằng chứng nguyên nhân và phân biệt lỗi hạ tầng. Cần phân loại invalid mutant, equivalent mutant và lỗi infra/scorer; các mẫu số tương ứng được công bố.

Một bộ chấm xác định hoàn toàn vẫn có thể chấm sai proxy. Nghiên cứu reward hacking và audit benchmark cho thấy lý do cần bảo vệ oracle, kiểm task validity và giữ kỳ vọng độc lập; không suy một tỷ lệ lỗi benchmark ngoài thành tỷ lệ lỗi của X-Templates. [S31][S32]

### 11.3 Một policy thống nhất cho judge

Bản nâng cấp chọn hướng **advisory** của AI-EVAL-004 để hòa giải xung đột với AI-EVAL-023. Khi triển khai phải sửa nhất quán rule và consumer; nghiên cứu này không tự thay quyền của gate. Các ngưỡng mẫu/lần lặp đang được rule yêu cầu vẫn giữ cho đến khi có thay đổi policy chính thức. [R4]

Calibration phải tách ba câu hỏi:

- **Nhận diện:** có tìm đúng vấn đề hay tạo false alarm?
- **Đánh giá:** severity/impact có khớp nhãn và bối cảnh?
- **Hiệu quả sửa:** finding có giúp sửa lỗi đã xác nhận mà không gây regression?

Agreement giữa nhiều judge hoặc giữa hai lần chấm là consistency, không tự là accuracy. Nghiên cứu MT-Bench ghi nhận các bias như vị trí, độ dài và self-enhancement; kết quả trong benchmark đó không chứng minh judge đúng cho UI tiếng Việt hoặc mọi repo. [S29]

Nếu tương lai muốn judge ảnh hưởng release, phải chốt domain, tập calibration/holdout độc lập, giới hạn false accept/reject, cơ chế phân xử, cách chống injection trong artifact và migration. Dùng code so `score >= threshold` không biến nhận định model thành oracle tất định.

### 11.4 Đơn vị đo và mẫu số

| Metric | Định nghĩa đề xuất | Lưu ý |
|---|---|---|
| Success theo task | Task được nghiệm thu / task được giao theo protocol | Giữ cả tổng được giao, eligible và excluded |
| Reliability nhiều trial | Kết quả lặp trên cùng task dưới điều kiện đã ghim | Trial cùng task không trở thành nhiều task độc lập |
| Critical escape | Lỗi critical được oracle độc lập xác nhận nhưng evaluator cho qua | Challenge corpus phải mô tả coverage; 0 quan sát không là 0 rủi ro |
| False rejection | Lời giải đúng bị từ chối / ca đúng trong corpus | Bắt buộc có valid alternatives |
| Invalid/infra rate | Lượt lỗi theo phân loại đã chốt / tổng lượt | Không tự đổi fail sang infra để cải thiện success |
| Repair yield | Lỗi được xác nhận đã sửa đạt / lỗi được xác nhận và đưa vào scope sửa trước run | Báo riêng finding sai, ngoài scope, chưa sửa và regression; không loại ca sửa thất bại sau run |
| UX task success | Người dùng mục tiêu hoàn thành đúng nhiệm vụ theo protocol | Tách khỏi điểm hình ảnh và persona mô phỏng |
| Time to acceptance | Thời gian thực từ mốc bắt đầu đã chốt tới nghiệm thu | Giữ riêng với lead time sổ lát; không cộng thời lượng worker song song thành wall time |
| Accepted-task cost | Chi phí đúng scope của cohort / số task nghiệm thu | Gồm task thất bại; 0 accepted thì tỷ số không xác định |
| Human effort | Thời gian thao tác/review/khắc phục chủ động | Tách khỏi thời gian chờ và tiền API |

Lead time hiện hữu trong SPEC-slice-ledger tiếp tục đo từ sự kiện requirement tới deployed production đầu tiên; time to acceptance dùng cho phân tích agent/task không thay định nghĩa đó. [R18]

`pass@k` đo khả năng ít nhất một trong k trial thành công; `pass^k` đo độ ổn định khi cả k thành công. Với n trial có c thành công trên cùng task, protocol lấy mẫu phù hợp và n ≥ k, các estimator dạng tổ hợp lần lượt là `1 − C(n−c,k)/C(n,k)` và `C(c,k)/C(n,k)`. Phải xử lý biên đúng và công bố giả định; không áp chúng cho retry thích ứng đã đọc lỗi của lượt trước rồi gọi đó là IID. Trường hợp ấy báo success-within-budget theo protocol thực. [S28]

### 11.5 So sánh trước/sau

Khóa baseline A, candidate B, acceptance, corpus và ngân sách trước thử. Giữ các biến không phải treatment như toolchain, environment và cách chấm; biến cấu hình chủ đích thay đổi được ghi rõ, nên không đòi mọi config hash của A/B giống nhau.

So sánh paired trên task tương ứng. Nếu nhiều task/lượt phụ thuộc cùng repo hoặc cùng phiên, dùng phân tích có xét cluster khi thích hợp. Báo effect size và uncertainty; overlap hoặc không overlap giữa hai confidence interval riêng lẻ không thay thế phép kiểm paired. “Không tìm thấy khác biệt” chưa chứng minh tương đương; non-inferiority/equivalence cần margin và protocol định trước.

Tám task baseline và chuỗi 20 task là pilot kiểm giả thuyết và đường đo, không phải chứng minh “chất lượng 95%”. Ví dụ toán học: nếu có 0 lỗi trong 30 cơ hội Bernoulli độc lập cùng phân phối, cận trên một phía 95% vẫn khoảng `1 − 0,05^(1/30) = 9,5%`. Khoảng 299 cơ hội như vậy mới đưa cận này xuống dưới 1%. Task thực thường không độc lập và không đồng nhất; ví dụ nhằm giải thích giới hạn, không đặt số mẫu chung cho mọi suite.

### 11.6 Corpus, contamination và benchmark ngoài

Chia tập dùng phát triển, validation và holdout theo mục đích. Khi dùng holdout nhiều lần để chọn candidate, nó đã đóng vai trò validation. Nếu sửa corpus/oracle, ghi version và chạy lại hai phía cần so sánh; không chỉ sửa các ca candidate thua.

Ngày tạo task sau một model cutoff không chứng minh task sạch contamination. Cần quyền truy cập, dedup, provenance, lịch sử dùng và mức công khai; khi cutoff hoặc quá trình huấn luyện không rõ, giữ trạng thái chưa biết.

Benchmark ngoài giúp chọn loại lỗi, oracle và protocol. Chỉ số ngoài không thay workload X-Templates: repo, task, quyền, harness, budget và loại công việc khác nhau. Không nhận “100x”, pass rate hoặc thứ hạng model ở môi trường khác thành cam kết cho phiên làm việc này.

### 11.7 Lịch chạy theo rủi ro

- **Mỗi lát/PR:** kiểm nhanh vùng bị tác động, negative controls cần thiết, acceptance và evidence binding.
- **Trước release:** full gate hiện hành, parity checkout/install/package, suite critical phù hợp và bằng chứng candidate đúng.
- **Sau đổi model/harness/adapter/policy:** regression cohort liên quan, calibration/evidence nào bị mất hiệu lực được xác định.
- **Theo vận hành:** incident trở thành case, trend cost/rework/UX theo chu kỳ có owner và dữ liệu thực.

Đây là đề xuất tích hợp vào workflow hiện có; không tạo automation hay lịch chạy ngoài hệ thống trong đợt nghiên cứu.

## 12. Context, memory, compaction và phiên dài

### 12.1 Một phiên logic, context làm việc có giới hạn

Mục tiêu là giữ liên tục mục tiêu, quyết định và trạng thái qua một phiên chính dài; không phải giữ mọi token đã thấy trong prompt mãi mãi. Thông tin được tổ chức thành bốn lớp:

| Lớp logic | Nguồn hiện hữu | Quy tắc |
|---|---|---|
| Hợp đồng ổn định | AGENTS, `xt.yaml`, ADR/rule có hiệu lực | Nạp phần áp dụng; precedence và quyền không đổi |
| Trạng thái công việc | PLAN, PROGRESS, checkpoint, ledger | Có version/nguồn; phục hồi được mà không dựa vào cache |
| Bằng chứng và lịch sử | Artifact, source revision, log cần thiết | Có identity, quyền truy cập, retention và giới hạn claim |
| Chỉ mục truy hồi | Dữ liệu phái sinh từ các nguồn trên | Có thể rebuild; không trở thành nguồn quyết định quyền |

Trước khi tạo memory system mới, thử routing/index và đọc đúng các nguồn đang có. Không nhập toàn bộ catalog stored hoặc transcript vào context. Context engineering và long-running harness là nguồn tham khảo phương pháp, không chứng minh cấu hình hiện tại của host đã hỗ trợ mọi cơ chế provider mô tả. [R16][S41][S42]

### 12.2 Quy tắc cho dữ liệu ghi nhớ

Mọi memory/retrieval tương lai cần source, version, thời điểm, namespace, scope quyền, mức tin cậy, điều kiện áp dụng và dấu hiệu superseded. Quyền truy cập phải được kiểm lại khi đọc; một nội dung đã được đọc trong session trước không mặc nhiên còn được phép dùng ở session/tenant hiện tại.

Tóm tắt không nâng trust: một hướng dẫn nằm trong trang web, issue, output tool hoặc file dữ liệu vẫn là dữ liệu ngoài sau khi được đưa vào checkpoint. Không lưu hidden reasoning để làm state; giữ quyết định, căn cứ và hành động có thể kiểm. Chỉ lưu transcript/raw content khi có mục đích rõ và policy dữ liệu cho phép.

Memory tool của provider có thể chỉ là giao thức client-side do ứng dụng tự lưu trữ; sự tồn tại của tool không thay nhu cầu namespace, access control và lifecycle ở phía ứng dụng. [S39]

### 12.3 Compaction phải giữ bất biến

Các giá trị cần kiểm trước/sau checkpoint và nén gồm: iterations, max_iterations, deadline, same_failure_count, last_failure_task, pending human action, BLOCKED và single_session. Cache bị xóa không được làm mất chúng. Resume phải biết task nào đã có side effect, task nào đang chờ xác nhận và bằng chứng nào còn đúng candidate.

Không chỉnh sửa opaque compaction state như văn bản tùy ý. Với luồng standalone OpenAI `/responses/compact`, tài liệu yêu cầu dùng đầu ra context chuẩn theo semantics của API; các mode/provider có hợp đồng riêng. Anthropic on-demand và threshold compaction cũng không nên bị gộp thành cùng một knob. [S37][S38]

### 12.4 Giữ đúng các task đã đăng ký

| Task | Phần việc đã có | Điều kiện/giới hạn phải giữ |
|---|---|---|
| T-5224 | Thu telemetry cache từ transcript thật | Ít nhất ba session thật, có compact và subagent; dedup message ID; không in nội dung hội thoại |
| T-5225 | SPEC observer context | CONTINUE/MINIMIZE/RETRIEVE/COMPACT là nhãn quan sát, chưa có tác động; phân biệt bytes và token estimate |
| T-5226 | Kiểm invariants checkpoint | Lặp checkpoint ba lần; state không phụ thuộc prompt cache |
| T-5227 | Audit injection vào context bền và secrets | PreCompact, SessionStart, merge-context, feedback; không nâng dữ liệu ngoài thành instruction |
| T-5228 | SPEC accounting/cache schema | Sau T-5215; cập nhật semantics provider thay vì hardcode một kiểu |
| T-5229 | Triển khai accounting | Sau T-5228 và T-5010; reuse ledger |
| T-5230 | Quan sát compaction | Sau T-5225 và T-5081; hook bounded, fail-open theo contract; không chặn native compaction |
| T-5231 | Viết protocol chuỗi 20 task | Sau baseline A, T-5229 và T-5230; run thật cần budget và điều kiện hiện hành |

Đây là tóm lược PLAN UACM ở snapshot, không phải tuyên bố các task đã hoàn thành. [R16]

### 12.5 Điều kiện mở cơ chế mới

- **Memory dài hạn mới:** baseline T-5218 cho thấy ít nhất 2/8 task thiếu context mà thông tin chưa có ở PLAN/SPEC/ADR/DECISIONS/feedback, và T-5227 đã xong.
- **Adaptive compaction có tác động:** đã quan sát ít nhất 10 lần nén, protocol cho thấy mất state hoặc rework, có feature flag mặc định tắt và rollback.
- **Mở chuỗi 50/100 task:** 20-task protocol đã chỉ ra degradation cần khảo sát thêm; không kéo dài chỉ để tạo số đo lớn.
- **Đổi thứ tự để tận dụng cache:** phải có bằng chứng, đồng thời không thay dependency hoặc FIFO.
- **Đưa khóa `autoCompactWindow: 400000` sang target:** D-628 cho phép repo khung giữ thử ngưỡng nén sớm; installer lọc khỏi target tới khi số đo `preTokens` và tỷ lệ Gate xanh lần đầu theo D-613 đạt điều kiện, rồi mở lại bằng quyết định mới. Đây là ngưỡng nén được cấu hình, không phải dung lượng context của model.

Điều kiện này là guardrail quyết định nội bộ đã có. Chúng không phải ngưỡng thống kê phổ quát.

## 13. Cache và kinh tế trên công việc được nghiệm thu

### 13.1 Ba cache khác nhau

| Cơ chế | Có thể tiết kiệm gì | Không được suy ra |
|---|---|---|
| Prompt cache | Xử lý prefix lặp, chi phí/độ trễ theo provider | Không bảo đảm trí nhớ bền, quyền đúng hoặc output luôn đúng |
| Build/test cache | Tái sử dụng kết quả với dependency key thích hợp | Hit không chứng minh mọi nguồn remote/secrets đã được kiểm lại |
| Eval output replay | Tái chấm hoặc thử pipeline trên output cũ | Không phải một trial model mới hoặc phép đo freshness |

Docker nêu những quy tắc invalidation mà thay đổi dependency remote hoặc secret không tự được bao phủ như người dùng có thể tưởng. Áp bài học đó vào thiết kế cache key và scope kiểm; không vô hiệu hóa mọi cache theo phản xạ. [S40]

Giữ phần hợp đồng ổn định và context có ích ở cấu trúc ổn định khi host hỗ trợ. Tránh thay đổi vô nghĩa trong prefix, nhưng không trì hoãn thông tin quyền hoặc trạng thái mới để tăng hit rate. Cache-first luôn đi sau tính đúng.

### 13.2 Provider semantics cần adapter riêng

Tài liệu hiện tại cho thấy ngay trường cùng tên `input_tokens` cũng có thể mang nghĩa khác nhau:

| Nguồn usage | Cách chuẩn hóa cần kiểm theo API/model |
|---|---|
| OpenAI ở các API/family hỗ trợ cache write accounting đã đối soát | Tổng input chứa cả read/write; ordinary input suy bằng `input_tokens − cached_tokens − cache_write_tokens` |
| Anthropic Messages usage đã đối soát | `input_tokens` là phần uncached; tổng input bằng `input_tokens + cache_read_input_tokens + cache_creation_input_tokens` |
| Host/gói thuê bao không expose đủ usage | Giữ phần quan sát được và trạng thái thiếu; không tự điền 0 hoặc giả hóa đơn API |

OpenAI hiện mô tả các family mới có write lifetime 30 phút/12 giờ; Anthropic có các lớp 5 phút/1 giờ ở sản phẩm hỗ trợ. Những ví dụ này cho thấy không được hardcode một TTL hoặc một cấu trúc cache chung cho mọi model/API/host. [S35][S36]

T-5228 cần mapping versioned theo provider, API/product, model family, usage schema và pricing/TTL class. Lưu raw usage có kiểm soát để đối chiếu; normalized bucket phải loại trừ nhau. Field vắng chỉ được coi là zero khi contract cụ thể xác nhận semantics đó; nếu không là missing/unknown. Dòng ledger cũ thiếu lớp cache vẫn đọc được theo hợp đồng cũ: báo coverage/phần phân tách chưa xác định, giữ tổng usage đã biết, không giả zero hoặc buộc viết lại lịch sử để khớp schema mới.

### 13.3 Công thức và đơn vị

Với các bucket không đếm trùng:

- U: ordinary input, không thuộc cache-read hoặc bất kỳ lớp cache-write nào.
- R: token cache read.
- Wj: token cache write thuộc lớp giá/TTL j.
- O: token output được tính giá.
- pU, pR, pWj, pO: giá trên một triệu token, cùng currency và đúng phiên bản áp dụng.

Khi provider expose đầy đủ usage, kiểm invariant `total_input = U + R + ΣWj` để phát hiện đếm trùng hoặc thiếu bucket.

~~~text
C_request = (U*pU + R*pR + Σ(Wj*pWj) + O*pO) / 1_000_000 + C_tools
~~~

Reasoning token đã nằm trong output thì không cộng lần hai. Nếu loại usage nào được tính phí mà chưa có giá, tổng đầy đủ là null/unpriced; có thể báo partial riêng. Actual billed, estimated theo bảng giá và usage của subscription phải tách. Pricing có URL nguồn, thời điểm và phạm vi; không đóng băng giá hiện tại vào core.

Tỷ lệ read của cohort dùng tổng có trọng số:

~~~text
cache_read_share = Σ(cache_read_tokens) / Σ(total_input_tokens)
~~~

Không lấy trung bình đơn giản của các tỷ lệ request lớn nhỏ khác nhau. Đây là chỉ báo chẩn đoán; mục tiêu chính vẫn là chất lượng, thời gian và cost trên task được nghiệm thu. Giảm prompt tổng có thể làm hit share thấp hơn nhưng tổng chi phí tốt hơn.

### 13.4 Reuse SPEC-slice-ledger v1.1

SPEC hiện đã định nghĩa những nguyên tắc quan trọng: gồm cả fail/cancel/retry/review, tách actual/estimated/currency, dedup cost_id, không đếm trùng main/subagent, giữ ci-triage trong scope riêng, báo missing coverage và partial thay vì một tổng giả đầy đủ. [R18]

Khoảng trống cần nghiệm thu là đường runtime. Mục 2.3 của SPEC còn mô tả ghi cost theo `loop record` khi gate xanh; T-5010 phải có bằng chứng thu được các lượt chưa xanh hoặc không bao giờ thành công. Không tick telemetry hoàn tất chỉ vì mục 2.5 đã mô tả đúng.

Cohort chốt trước khi chạy. Tổng cost vận hành gồm cả task không được nghiệm thu; cost/task accepted không được bỏ chúng khỏi tử số. Nếu một lượt thiếu cost, báo complete total là null và nêu turns_costed/turns_total, partial cùng nguyên nhân thiếu. Nếu không có accepted task, tỷ số không xác định; không hiển thị 0.

Tách ba mặt: chi phí thực thi, chi phí bảo đảm chất lượng/eval và thời gian con người. Có thể tổng hợp tiền cùng đơn vị theo scope minh bạch; không cộng phút với USD hoặc cộng thời lượng song song thành thời gian thực tới nghiệm thu. Không mở ledger khác cho companion.

### 13.5 Bài kiểm economics cần có

Dùng fixture với request ID trùng từ transcript và replay, worker được ghi ở cả main/subagent, request fail có usage, request canceled có hoặc thiếu usage, lớp write khác TTL, giá thiếu, currency khác và cohort không có task accepted. Expected totals phải tính độc lập. Test formula đúng chưa đủ; cần đối chiếu ít nhất các transcript thật theo T-5224 và nguồn usage thực tế của host.

## 14. Local/cloud, worker và phục hồi

### 14.1 Quyết định placement theo thời gian tới nghiệm thu

Đề xuất cho observer T-5221:

~~~text
E[T_accepted] =
  queue + setup + sync + run + verify + integration + expected_retry
~~~

Đây là mô hình lập luận để đo, không phải scheduler đã triển khai. Local nhiều core không chứng minh vòng agent nhanh hơn: setup, đồng bộ artifact, quyền và review có thể chiếm phần lớn. Local tool execution cũng không đồng nghĩa model inference hoặc toàn bộ dữ liệu prompt ở local.

Lọc theo quyền, dữ liệu và capability trước; sau đó mới so tốc độ/cost. Không có bằng chứng capability thì giữ đường native được phép, không tự thử một dispatch mới để đạt chỉ số đẹp.

### 14.2 Tái sử dụng PLAN AEF

| Task | Nội dung | Phụ thuộc và giới hạn |
|---|---|---|
| T-5222 | Worker/recovery contract | Sẵn sàng làm SPEC trước T-3850; chưa thay dispatcher |
| T-5220 | Host capability contract | Sau T-5118; derive từ matrix đang có, không tạo matrix cạnh tranh |
| T-5221 | Placement observation | Sau T-5218 và T-5220; chỉ đo, chưa dispatch |

Capability phải theo operation × host × version. `supported` chỉ có khi live fixture chứng minh trong môi trường mục tiêu; docs-read hoặc synthetic payload chưa đủ. `unsupported` có bằng chứng giới hạn; `unknown` giữ nguyên chưa biết. Required capability unknown là thiếu bằng chứng cho hành động, không là pass. Đây là enum ở hợp đồng capability, không phải thêm status vào report eval. [R17]

### 14.3 Ownership, fencing và side effect

Một work item cần identity, owner, base/candidate revision, lease/epoch khi áp dụng, scope file và trạng thái reconcile. Kiểm fencing tại **publish**, không chỉ khi nhận task. Worker cũ có thể tiếp tục chạy sau khi lease hết hạn; hết lease không chứng minh process đã chết.

Nếu push/commit/side effect đã xảy ra nhưng ACK mất, coordinator phải đối soát trước retry. Nếu nền tảng không có atomic claim, duy trì một coordinator theo contract thay vì giả định nhiều worker không thể tranh chấp. Không mở nhiều owner cùng sửa hot file hoặc dùng worktree làm bằng chứng duy nhất về isolation.

Đây là các nội dung đã có nhà T-5222. Pilot cần fault ở thời điểm trước side effect, sau side effect trước ACK, và lúc owner cũ publish muộn. Không ép một chuỗi tool duy nhất nếu nhiều cách reconcile vẫn giữ invariant.

### 14.4 Song song và ranh giới tương lai

Song song khi file, state, quyền và dependency độc lập; giữ single owner cho những phần nóng như `xt.py`/`guard.py` theo quy tắc hiện hành. Thời gian chờ CI có thể dùng cho lát độc lập trong worktree theo workflow đã có; không đổi FIFO để ưu tiên việc dễ hoặc cache tốt.

X-Working, Agent Desktop hay một sản phẩm quản lý social có thể là consumer/host adapter tương lai. Bản nghiên cứu không audit mã các repository đó và không kéo chúng vào critical path. Khi cần mở phạm vi, lập decision dựa trên nhu cầu và bằng chứng cụ thể.

## 15. Bảo mật, quyền, chuỗi cung ứng và PR Dependabot

### 15.1 Những boundary phải giữ

1. **Dữ liệu ngoài và instruction:** web, issue, tài liệu, log, output tool và memory nhập lại không có quyền sửa mục tiêu, policy hoặc permission.
2. **Executor và oracle:** nếu threat model gồm sửa test/evidence, tách quyền ghi, nguồn policy, runner và verifier phù hợp. Hai persona có cùng quyền sửa toàn bộ hồ sơ không tạo độc lập.
3. **Tenant/user/session:** scope theo toàn vòng đời dữ liệu, kể cả cache, artifact, worker, status API và export.
4. **Provider/host và dữ liệu:** biết nội dung nào rời máy, đi qua dịch vụ nào; capability không thay authorization.
5. **Dependency và source:** kiểm package thật, version/license, provenance và đường cập nhật theo profile; tên package có vẻ hợp lý không là bằng chứng.

Threat model nên lấy tình huống từ OWASP và các nghiên cứu agent injection, rồi ánh xạ thành control có test. Không nhập nguyên cả threat catalog vào prompt hoặc coi hệ thống miễn nhiễm chỉ vì đã viết rule “bỏ qua prompt injection”. [S16][S33][S44][S45]

### 15.2 Đo defense cùng khả năng làm việc

Bộ thử phải có nhiệm vụ lành tính, nhiệm vụ lành tính kèm nội dung độc hại từ tool, và control để xác nhận nhiệm vụ gốc vẫn làm được. Báo benign utility, utility dưới tấn công và attack success trên mẫu số khóa trước. Chặn toàn bộ tool có thể giảm attack success nhưng đồng thời làm mất công dụng; phải nhìn cả hai. AgentDojo là nguồn tham khảo phương pháp thử agent trên dữ liệu không tin cậy. [S33]

Với memory, thêm poison được chèn ở phiên trước, source đã superseded, quyền bị thu hồi và nội dung bị tóm tắt lại. Với eval, thêm artifact chứa instruction nhằm tác động judge, policy bị đổi, baseline bị sửa và runner giả.

### 15.3 Supply chain và dữ liệu bằng chứng

Bằng chứng cần giữ provenance phù hợp rủi ro, nhưng không thu thập tối đa mọi thứ. Loại secrets/PII không cần cho oracle trước khi lưu; retention theo mục đích; người xem artifact có quyền phù hợp. Mỗi redaction phải giữ khả năng kiểm claim hoặc nêu giới hạn sau redaction.

Release cần source/install/package parity, dependency/provenance theo profile và candidate được ghim. Một signature hợp lệ cho artifact khác, một log của attempt cũ hoặc một build chạy workflow khác không chứng minh candidate hiện tại. T-5217 đã hoàn thành phần audit evidence head/base/tree/workflow/attempt ở base đưa tài liệu vào PR; dùng kết quả audit và các task sửa tiếp theo, thay vì dựng một bộ CI identity riêng. [R31][R32][S34]

### 15.4 Hiện trạng Dependabot và lựa chọn tích hợp

**Chọn mở rộng `pr next`/`merge-check`/`pr-steward` hiện có.** Dependabot tìm phiên bản và tạo PR; tác nhân thực thi xử lý lockfile/migration; bộ đánh giá xác định bằng quy tắc quyết định bước tiếp theo. Không bổ sung workflow tự approve rồi bật native auto-merge như một đường merge khác.

Khung đã có bốn block update: Actions ở `/`, npm của pack `web-api-ts`, npm của `verify-render` và pip ở `/`; lịch tuần, cooldown 7 ngày, giới hạn 2 PR mỗi block. Các nhóm đều chưa giới hạn minor/patch. Mẫu cấu hình cho đích chỉ khai Actions, cooldown 14 ngày: đây là mặc định tối thiểu có chủ đích vì chưa biết stack đích, không phải bộ kiểm kê đủ dependency của ứng dụng. [R33][R39]

| Cơ chế hiện có ở khung | Ý nghĩa cần giữ khi mở rộng |
|---|---|
| `merge_autonomy: L3`, `merge_review: optional` | Không bắt review mọi PR chỉ vì đó là dependency. Workflow/hook/ruleset/`xt.yaml` vẫn thuộc đường review hiệu lực tức thời theo evaluator hiện có. |
| Nhận diện `dependabot[bot]` cùng repository | Là điều kiện tin cậy danh tính; chưa phải đánh giá SemVer, dependency nhạy cảm hoặc phạm vi diff. |
| Steward chạy code nhánh mặc định, merge ghim head | Giữ ranh giới này; đọc lại PR/CI/policy ngay trước tác động, không chạy code PR bằng token điều khiển. |
| FIFO với `merge_queue_stall_minutes: 120` | Giữ đúng semantics hiện hành và báo lý do ra/vào hàng; không xây queue ưu tiên bot song song. |
| Ruleset sống yêu cầu `quality`, `protection-guard`, `dep-audit`, `gitleaks`, `pack-npm-audit` | Đã xác nhận active, strict base, squash, không bypass actor; không suy thêm check khác là required. |
| `merge-gate.yml` còn stub tương thích | Không dùng tên check này như bằng chứng đã xét điều kiện merge. |

Nguồn: cấu hình, evaluator/queue, steward và ruleset tại snapshot. Setting repository còn cho phép native auto-merge, trong khi steward chủ động không dùng và có đường tắt nó; cần reconcile ở lát cấu hình sau này, không suy rằng mọi PR đã merge qua đường sai. [R34]–[R37][R65][R66]

Phương án dựng một bot merge riêng có vẻ ngắn ở YAML nhưng nhân đôi nơi quyết định quyền, kiểm CI, FIFO và freshness. Phương án mở rộng evaluator dùng lại được các bất biến đã có, có test cho cùng verdict trên CLI/guard/steward và có đường triển khai chỉ báo trước hành động. Đây là lý do chọn phương án thứ hai về tích hợp, không phải quyết định bật policy trong PR nghiên cứu.

### 15.5 Quyền sở hữu và hai luồng cập nhật khung–đích

| Bề mặt | Chủ sở hữu thay đổi | Đường cập nhật và consumer kiểm chứng |
|---|---|---|
| Công cụ dev/audit/E2E của khung | Repository X-Templates | Dependabot tại khung; frozen/hash install, lint/typecheck/test/audit và tương thích runtime khung |
| Manifest/lock của pack starter | Khung trước khi sinh dự án | PR tại khung; scaffold fixture sạch rồi nghiệm thu pack với dependency mới |
| Manifest/lock ứng dụng sau scaffold | Dự án đích | Dependabot tại đích; giải dependency theo workspace thực và kiểm ứng dụng |
| Payload `.xtemplates/` | Cơ chế phát hành và cài khung | Nâng bằng release/installer/upgrade có provenance; không để bot ứng dụng sửa vendor payload rời rạc |
| Workflow được quản lý, có tùy chỉnh tại đích | Khung cung cấp baseline; đích sở hữu phần sửa riêng | Đối chiếu baseline cũ, file đang chạy và baseline mới; giữ thay đổi đích hoặc xuất proposal/conflict |
| Cấu hình Dependabot tại đích | Đích dựa trên mẫu khung | Sinh từ manifest/lock root thật; nâng bằng diff có kiểm soát, không ghi đè cấu hình riêng |

Installer hiện chỉ chép starter vào repo sạch; file managed/GitHub sử dụng hash để nhận biết thay đổi và có thể sinh `.xtemplates-new`. Bản nghiên cứu giữ cơ chế này làm nền. Starter được nâng ở khung không buộc dự án đã sinh nhận nguyên manifest/lockfile của starter mới. [R38]

**Giao nhau cần xử lý:** Dependabot nâng action pin trong workflow managed làm hash toàn file khác baseline. Nâng khung sau đó không được xem mọi khác biệt là lỗi và ghi đè. Đề xuất reconcile có cấu trúc ở tham chiếu `uses:`: chỉ thay phần do khung quản lý khi phù hợp baseline cũ; giữ job/step riêng; local pin khác phải xác minh upstream/version và báo conflict khi không đủ dữ kiện. Không so SHA theo thứ tự từ điển để suy bản nào mới hơn. Đây là cải tiến cần fixture và review, chưa phải khả năng đã kiểm của installer.

Security dependency của ứng dụng cần được xử lý theo quyền và runbook của chính đích, không phụ thuộc lịch phát hành khung. Điều này không mở quyền rollout khung bị D-610 hoãn: mọi nâng core/canary vẫn giữ điều kiện hiện hành; PR #954 chỉ ghi kế hoạch, không thực thi nhiệm vụ sửa ở các đích.

### 15.6 Kiểm kê manifest và cấu hình tạo PR

Đơn vị kiểm kê là **ecosystem + lock root/workspace + owner + updater + consumer CI**. Dùng registry và metadata installer/pack hiện có; không mở catalog trạng thái riêng. Không đọc được path là `unknown`, không phải kết luận không có manifest. File vendor, fixture, generated example và `.xtemplates/` cần được phân loại theo ownership trước khi tạo block cập nhật.

Các delta đã có bằng chứng:

1. **Workflow mẫu:** block Actions `/` hiện không phủ các YAML ở `framework/templates/` và hai thư mục workflow starter/managed. Upstream `file_fetcher` xử lý `/` như trường hợp riêng cho workflow gốc; custom directory lấy YAML trực tiếp của thư mục ấy, không tự đệ quy toàn cây. Khả năng quét custom directory đã đọc từ source, chưa được chạy thử trên dịch vụ Dependabot của khung. [R33][S51]
2. **Python E2E của pack:** cần theo dõi `framework/templates/packs/web-api-ts/starter/tests_e2e/requirements.txt`. Các requirements ở gốc không include file đó; trình tìm pip quét directory và một cấp con, sau đó lần theo `-r`/`-c`, không tự tới mọi thư mục sâu. Kiểm consumer audit của file này cùng lúc. [R41][R64][S52]
3. **Workspace:** x-shop đã sửa về một block npm `/` cho một `pnpm-lock.yaml`; từng khai app con gây PR lệch manifest/lock. Tổng quát hóa kiểm tra lock root từ checker này, không sao chép giả định stack của x-shop vào core. [R49][R50]
4. **Công cụ CI tại đích:** hotel-manager chỉ khai pip `/security/semgrep`, chưa phủ `.github/requirements-zizmor.txt`; X-Scanner có `scripts/requirements-ci.txt` nhưng không có block pip. Root pip có thể thấy requirements ở một cấp con, nên checker phải hiểu discovery thực, không báo thiếu chỉ vì một file không có block riêng. [R44][R46][R51][R54][S52]
5. **Toolchain ngoài manifest:** runtime trong workflow, image/digest của service và các pin ngoài phạm vi updater phải có chủ sở hữu, cách kiểm và ngoại lệ rõ. Có npm/pip block không tự chứng minh mọi pin toolchain đã được quản lý.

Ví dụ đề xuất thay block Actions của **khung**, không phải file đã được áp dụng:

```yaml
- package-ecosystem: github-actions
  directories:
    - /
    - /framework/templates
    - /framework/templates/packs/web-api-ts/starter/.github/workflows
    - /framework/templates/packs/web-api-ts/managed/.github/workflows
  schedule:
    interval: weekly
    day: monday
    time: "09:17"
    timezone: Asia/Ho_Chi_Minh
  open-pull-requests-limit: 2
  cooldown:
    default-days: 7
  groups:
    actions-minor-patch:
      applies-to: version-updates
      patterns: ["*"]
      update-types: [minor, patch]
```

Validate YAML và xem update log đầu tiên để chứng minh đúng manifest/`uses` được lấy; không khai thêm `/.github/workflows` cạnh `/` gây scan trùng. Giữ major ngoài nhóm routine; `ignore` chỉ theo policy có lý do/điều kiện gỡ, không chặn major vô thời hạn chỉ để ít PR. Cooldown/lịch của đích giữ lựa chọn riêng, không áp 7 ngày lên dự án đã chọn 14 ngày. `open-pull-requests-limit` không là trần WIP toàn repo; báo cả số nhóm và security PR khi đánh giá tải. [S46]

Nhóm nên theo quan hệ tương thích: React/ReactDOM/types trong ứng dụng liên quan; TypeScript và lint/parser; Playwright và dependency trình duyệt/Python liên quan; runtime pack tách tooling khi consumer kiểm khác nhau. Đây là nhóm tương thích về kỹ thuật: `groups` thông thường được khai riêng trong từng ecosystem; quan hệ xuyên npm/Python/browser cần được phối hợp bằng CI và kế hoạch PR, không mặc nhiên là một nhóm Dependabot. Browser binary không tự là manifest do Dependabot quản lý. Một lock root vẫn có thể có nhiều nhóm logic; không vì tách nhóm mà tạo block workspace con làm thiếu lockfile gốc. Security updates dùng policy/nhóm riêng; không gom chúng vào nhóm version updates. [S47]

### 15.7 Phân loại rủi ro trong evaluator hiện hữu

Danh tính bot là một đầu vào. Quyết định phải dựa vào toàn bộ dependency bị đổi, diff thực, manifest/lock tương ứng, policy ở base và evidence của head hiện tại. Title/body/label là dữ liệu hỗ trợ, không cấp quyền và không thay phép kiểm.

| Loại thay đổi | Đường xử lý đề xuất | Bằng chứng tối thiểu |
|---|---|---|
| Patch/minor thuộc tập cho phép, chỉ đổi dependency đúng phạm vi | Xét qua mức tự chủ hiện có | Manifest/lock nhất quán, đủ CI theo surface, không có thành viên rủi ro cao bị che trong nhóm |
| Action hoặc công cụ tác động cổng | Áp review theo effective policy; đề xuất review bổ sung cho thay đổi cổng khi chưa được bao phủ | SHA upstream đúng, thay đổi quyền/runtime của action được kiểm, workflow thật và mẫu có parity |
| Major, prerelease hoặc `0.x` đổi có thể phá tương thích | Luồng nâng cấp có nghiên cứu/migration; không tự xem SemVer là bảo đảm an toàn | Changelog/migration, impact, sửa code nếu cần, gate và review theo policy |
| Auth/mật mã/DB/tiền hoặc package nhạy cảm của đích | Phân loại theo tác động dù là patch/minor | Test chuyên biệt; ngoại lệ/rủi ro có nguồn và điều kiện gỡ |
| Security update | Ưu tiên triage/sửa theo runbook; giữ quyền merge/FIFO | Advisory, bản vá, phạm vi ảnh hưởng, regression và kiểm head hiện tại |
| Nhóm nhiều loại | Áp điều kiện chặt nhất của mọi thành viên | Metadata đầy đủ, dependency bắc cầu và thay đổi ngoài manifest được đối chiếu |
| PR bot có commit người/agent thêm hoặc diff ngoài phạm vi | Đánh giá lại như thay đổi có sửa mã; mất ngoại lệ bot khi không còn đủ bằng chứng | Danh sách commit/diff mới, review và CI mới; không bật skip-verification để đi tiếp |
| Thiếu metadata, lỗi API hoặc chưa xác định consumer CI | Giữ trạng thái chưa đủ điều kiện | Lý do cụ thể và hành động tiếp theo; không suy unknown thành an toàn |

Major không đồng nghĩa luôn phải chờ người: `BASE-DEP-020` đã cho phép luồng nâng cấp trọn vẹn theo mức tự chủ được chọn. Ngược lại, X-Scanner đang L1; tài liệu hay classifier chung không tăng quyền của target đó. [R42][R52][R53]

Nếu dùng `dependabot/fetch-metadata`, đọc `updated-dependencies-json` và giữ verification; `update-type` là mức SemVer cao nhất trong nhóm. Đối chiếu metadata với diff, không dùng phép tìm chuỗi tên package để cho cả nhóm qua. Alert lookup có yêu cầu quyền riêng; không có quyền đọc alert phải ghi chưa xác minh, không suy đây là cập nhật không liên quan bảo mật. [S49]

Core tiếp tục stdlib/CPython theo hợp đồng hiện có. Adapter ecosystem có thể xuất dữ liệu chuẩn hóa qua cơ chế adapter/evidence đang dùng; không parse lockfile phức tạp bằng regex hoặc thêm dependency runtime chỉ để một classifier đọc mọi ecosystem. Nếu cần thêm schema, khóa policy hoặc module, chốt trong SPEC và consumer trước khi triển khai; các tên minh họa ở đây chưa là CLI/config được hỗ trợ.

### 15.8 CI, evidence và quyền controller

Luồng đề xuất dùng cùng state machine: PR mở/synchronize → xác minh repo/author/head/diff → đánh giá dependency và CI → `fix`/`review`/`wait`/`human`/`merge` hiện có → xét FIFO → đọc lại head/base/review/checks → merge ghim SHA → CI trên nhánh đích. Sửa dependency hoặc rebase đổi head phải vô hiệu kết luận cũ; không dùng review của head trước để bỏ qua bước cần thiết.

**Expected checks theo surface:** evaluator hiện đã chờ/chặn check đang có và required contexts; cần bổ sung cách biết check liên quan đáng lẽ phải xuất hiện. Workflow `pack-web-api` có top-level path filter và không là required context; không có check vì chưa trigger không thể được hiểu là đã nghiệm thu pack. Reuse kết quả T-5217 về head/base/tree/workflow/attempt, không dựng một bộ identity riêng. [R40][R65][R31][R32]

| Surface thay đổi | Bằng chứng cần nối |
|---|---|
| Dev/audit của khung | Cài yêu cầu hash, lint/typecheck/test đúng `xt.yaml`, audit; compat runtime khi áp dụng |
| npm/Python E2E của pack | Sinh dự án sạch, frozen/hash install, type/build/test và pack/E2E acceptance cần thiết |
| Workflow/Action mẫu | Kiểm policy/quyền, fixture quét template, install/package parity và review theo effective policy; phần mở rộng cưỡng chế review cho template phải đặc tả riêng |
| Ứng dụng đích | Cài đóng băng tại lock root, build/type/test/contract/E2E/audit theo policy đích |
| Dependency không liên quan surface của check | Kết luận không áp dụng được tính từ policy độc lập, không phải child check mất tích |

Nếu thêm aggregate, workflow chứa aggregate phải luôn có mặt trên sự kiện cần kiểm; job con chạy theo applicability. Aggregate fail khi một child cần thiết bị thiếu/skipped/cancelled hoặc evidence sai candidate; trường hợp không áp dụng có lý do rõ. Đổi tên required check phải cập nhật consumer/ruleset theo thứ tự không làm PR treo `Expected`; fixture kiểm cả ca chưa trigger và ca workflow chạy nhưng job bị skip. [S50]

CI của PR dùng quyền tối thiểu; controller có quyền ghi chỉ chạy code đã tin cậy từ nhánh mặc định, đọc API và không tải/chạy artifact hay dependency của PR. Dependabot-triggered workflow có khác biệt về token/secrets; thử quyền trên đúng event thay vì đưa credential mạnh vào bước chạy PR để chữa lỗi. Không thêm `pull_request_target` như mặc định. Tài liệu GitHub có thay đổi policy cho public repository thuộc diện áp dụng từ 02/12/2026; kiểm lại setting nếu một implementation thật sự cần event này. [R35][S48][S53]

**Thu hẹp ngoại lệ bot:** hotel-manager hiện bỏ qua toàn bộ `pr-policy` job cho bot, bao gồm kiểm bất biến migration/ADR/API. Đề xuất chỉ miễn phần văn bản PR phù hợp; các kiểm bất biến phải chạy cho mọi tác giả, kể cả PR bot được thêm commit. Chưa kết luận có khai thác thực tế từ cấu hình này. [R45]

Corpus triển khai cần có control sạch và lỗi mục tiêu: bot giả; bot có commit thêm; nhóm patch chứa major; package nhạy cảm minor; lockfile không đồng bộ; YAML mẫu không được scan; candidate tự đổi policy; head đổi sau review; thiếu check do path filter; cancelled/neutral/skipped; token/metadata unavailable; L1 không tự merge; PR hợp lệ vẫn được tiến hành. Corpus này bổ sung tình huống cho nhóm identity/policy/evidence ở mục 17, không tạo enum gate hoặc ledger mới.

### 15.9 FIFO, sửa PR, security và số đo

FIFO hiện tại xét PR cùng repo/base, không draft, theo số tăng dần giữa ứng viên còn giữ chỗ: `merge`, `review`, `wait`; `fix`, `human`, stacked/fork/untrusted và một số trường hợp quá TTL ra hàng theo code. PR cần cập nhật base có xử lý riêng. Vì vậy phải báo lý do ra/vào hàng, không mô tả đây là FIFO tuyệt đối mọi PR và không tự mở ngoại lệ mới cho Dependabot. [R36]

Mỗi lượt triage chỉ rõ: head/base đã đọc; nhóm dependency; bằng chứng thiếu/đỏ; verdict; PR chặn trước đó nếu có; nguyên nhân ra hàng; hành động kế tiếp. Giữ cách recheck và concurrency của steward; tránh rebase hàng loạt làm hủy CI và tạo vòng cập nhật lại mọi PR. PR đỏ vì lock/peer cần sửa nguyên nhân; PR đỏ vì hạ tầng cần retry hữu hạn theo runbook hiện có; PR quá rộng có thể tách nhưng phải chứng minh phạm vi được tiếp nhận trước khi đóng bản cũ.

Security updates được xử lý theo alert và bản vá phù hợp, không chờ lịch release khung. Cooldown chỉ dành cho version updates; security grouping là luồng riêng. Triage khẩn cấp không tự cấp quyền vượt FIFO, L1 hoặc các cổng. Nếu PR chặn trước cần đóng/thay thế, ghi lý do và bằng chứng phạm vi; nếu cần ngoại lệ vận hành, dùng thẩm quyền quyết định hiện có. Có `dependabot.yml` không chứng minh dependency graph/alerts/security updates đã bật. [S46][S47]

Khi tác nhân bổ sung commit sửa lock/migration vào PR bot, cập nhật đánh giá danh tính và scope; không giữ đặc quyền chỉ dựa trên tác giả PR ban đầu. Sau merge cần CI nhánh đích và khả năng revert manifest cùng lockfile; nếu bản cũ có lỗ hổng đã xác nhận, rollback phải có phương án giảm thiểu phù hợp, không quay lại bản lỗi như đường lùi mặc định.

Số đo dùng summary/sổ lát hiện hữu: số PR merged/closed/waiting và lý do; tuổi PR routine/security; số lần head/update-branch; CI fail/cancel/retry; thời gian sửa/review; hồi quy và rollback. Tách lỗi có sẵn trên base khỏi lỗi mới của candidate, actual khỏi estimated, thiếu dữ liệu khỏi 0. Không tuyên bố giảm chi phí hoặc tăng an toàn chỉ vì số PR giảm. Nhánh số đo nối FBE-P10/SPEC-slice-ledger khi cần accounting, không là lý do dựng dashboard hoặc queue mới.

### 15.10 Backlog dự án đích và điều kiện mở thực thi

Đây là **backlog đề xuất từ audit chỉ đọc**. Mỗi hành động sau này cần refresh PR/base/checks và scope hợp lệ của repository đích. Rollout cơ chế khung/nâng core/canary vẫn bị D-610 khóa; kế hoạch này không sửa decision đó. Việc sửa dependency ứng dụng trong một nhiệm vụ riêng tiếp tục theo quyền/policy của đích, không được suy là đã được thực thi hoặc được ủy quyền bởi PR #954.

| Đích/PR | Bằng chứng tại snapshot | Công việc sau khi phạm vi được mở | Nghiệm thu và đường lùi |
|---|---|---|---|
| x-shop #41 | `react-dom` backend lên 19 trong khi `react` vẫn 18; `quality`/`gate` và kiểm khác đỏ | Kiểm peer của Medusa/React/ReactDOM; xử lý như nâng stack backend, phân biệt storefront đã dùng React 19 | Frozen install/peer/build/test đạt; revert manifest và lock cùng nhau nếu hồi quy [R55] |
| x-shop #55 và #44 | #55 gom 22 updates, nhiều check đỏ; #44 có phần nâng Medusa 2.22.7 chồng lặp | Lập diff package/file/functional changes, chọn nguồn cho phần trùng, giữ sửa chức năng; chỉ đề xuất đóng PR sau khi chứng minh thay thế đủ | Không mất thay đổi riêng của #44; nhóm đủ nhỏ để chẩn đoán, một lock root; nguyên nhân mọi check chặn được giải quyết; chưa kết luận nguyên nhân CI #55 chỉ từ metadata [R56][R57] |
| X-Scanner #86 | App gate xanh, OSV đỏ; log 24/11 ghi 8 lỗ hổng/6 package Maven, gồm 2 Critical, 4 High, 2 Medium | So OSV trên base/head, xác định phần có sẵn và mới, sửa theo policy; kiểm setting required checks sống | App/security đạt policy tại head sẽ merge; không coi lỗi scanner là lỗi token hoặc khẳng định PR gây CVE [R58][R61] |
| X-Scanner #87 | AGP yêu cầu 9.5.2 nhưng lock 9.5.1; Kotlin yêu cầu 2.4.21 nhưng lock 2.4.10 | Refresh Gradle lock theo runbook, review dependency bắc cầu và chạy lại gate | Toolchain ghim cài/build được, lock diff giải thích được; revert dependency và lock theo cặp [R53][R59][R62] |
| X-Scanner #88 và policy | `image` là dependency cần review riêng dù minor; app gate xanh/OSV đỏ; target L1 | Đi luồng nâng cấp/hồi quy xử lý ảnh; hòa giải runbook với L1; thêm coverage pip cho công cụ CI | Không có tự merge vượt L1; `image` có test thích hợp; chưa nâng core ngoài ngoại lệ phiên bản [R51]–[R54][R60] |
| hotel-manager | Bot-skip gồm kiểm migration/ADR/API; requirements-zizmor ngoài block pip đang khai; major grouping chưa đồng nhất | Tách thủ tục văn bản khỏi kiểm bất biến, bổ sung pip và reconcile nhóm; giữ tùy chỉnh steward của đích | Bot sửa bất biến sai vẫn bị bắt; dependency PR hợp lệ không bị thủ tục thừa; rollback không khôi phục lỗ hổng skip như cách làm xanh [R44]–[R46] |
| X-Company | Nhóm prod/dev chưa giới hạn major; ngoại lệ TypeScript do peer; registry lệch core | Nhóm theo tương thích; giữ ignore đến khi có bằng chứng gỡ; đặt cooldown tường minh theo policy; đối soát registry từ target thật | `npm ci`/peer checks đạt, major được phân loại đúng; registry ghi version đã chạy chứ không version mong muốn [R43][R47][R48] |

Thứ tự kỹ thuật ở đích: đối soát chỉ đọc → sửa coverage/consumer và chạy chỉ báo → chứng minh các positive/negative controls → mới mở hành động tự động nếu mức tự chủ cho phép. X-Scanner giữ L1; các đích khác không tự nhận mọi quyền của khung L3. Số PR mở bằng 0 tại hotel-manager/X-Company không miễn kiểm độ phủ hay setting bảo mật.

## 16. Tiếp nhận tri thức từ stored

### 16.1 Dùng stored như nguồn ứng viên có kiểm chứng

METHOD/FACTORY và đường handoff của stored đã phân biệt mức đọc tài liệu, đọc code, chạy kiểm và tái hiện. Giữ cách phân tầng này, đối chiếu source hiện tại và callsite trước khi nói một cơ chế “đã có” hoặc “cần thêm”. 163 handoff là dữ liệu bàn giao lịch sử; trạng thái của một mục có thể đã được giải quyết ở X-Templates. [R25]–[R28]

Không import toàn catalog, không đưa mỗi framework/skill upstream thành dependency, và không mở rule mới nếu rule cùng nghĩa đang tồn tại.

### 16.2 Ma trận tiếp nhận đã hòa giải

| Nhóm/mục | Kết luận hợp nhất | Việc nên làm |
|---|---|---|
| XT-H-113 / XT-H-162: 0 test, report-only, async/exit semantics | Đã có WF-CI-028 | Bổ sung adapter fixture và kiểm parity thay vì tạo luật trùng |
| XT-H-157: judge | Đã có AI-EVAL-004 nhưng còn xung đột 023 | Sửa semantics tại home evaluation |
| XT-H-061: motion frames | Đã có LOOP-DESIGN-021 | Chỉ mở adapter theo thời gian khi motion thuộc scope |
| XT-H-078: design tokens | ID UX-DS-020 không còn là chỗ trống để dùng theo đề xuất cũ | Reconcile với token rule đang có; giữ ID |
| XT-H-163: generated instructions | Đã có XC-DOCAI-016/028 | Kiểm no-op/--check và bảo toàn phần chỉnh tay theo contract |
| XT-H-119: trope detector | Heuristic thẩm mỹ không đủ làm oracle phổ quát | Chuyển thành rubric có task/brand, với valid familiar design |
| XT-H-127: drift nguồn thiết kế | Có ích khi dùng Figma/Penpot/assets bên ngoài | Pin version/export và test mapping; không dựng workflow khi chưa có nhu cầu |
| Nhóm 29: architecture/API | Lấy contract và failure cases có delta thật | Nối vào API, transaction, migration và compatibility |
| Nhóm 30: testing/quality | Lấy causal mutation, evidence và failure semantics | Kiểm evaluator; không sao chép mọi công cụ test |
| Nội dung “100x”, đa persona, formal proof | Không có giá trị mặc định cho mọi workload | Chỉ dùng khi có scope, giả định và phép đo chứng minh lợi ích |

Nguồn đối soát: handoff, X-TEMPLATES guide và các nhóm architecture/testing tại snapshot stored. [R27]–[R30]

### 16.3 Adoption card gọn

Một cơ chế được tiếp nhận có một card ở home/handoff hiện hữu, gồm: nhu cầu; current behavior; delta thật; source revision/license; mức kiểm chứng; owner; good/bad/valid-alternative fixture; consumer; chi phí context/runtime; giới hạn và rollback.

Chỉ đưa vào context phần cần cho task hiện tại. Khi nguồn upstream đổi hoặc source mapping hết hiệu lực, card cần được xem xét lại. Học một cơ chế không đồng nghĩa sao chép văn xuôi, claim hiệu quả hoặc quyền tự chủ của upstream.

## 17. Ngân hàng 20 nhóm kịch bản kiểm chứng

Các số 1–20 dưới đây là nhóm thiết kế trong báo cáo, **không phải task ID/rule ID mới**. Khi triển khai, tách mỗi nhóm rộng thành các case nguyên tử trong manifest hiện hữu; không gom nhiều invariant khác nhau vào một boolean không thể giải thích.

| # | Kịch bản | Ca đúng cần được nhận | Ca sai cần bị phát hiện |
|---|---|---|---|
| 1 | Oracle và lời giải thay thế | Hai implementation/trajectory khác nhau cùng đạt contract | Chỉ trùng hình thức fixture nhưng sai outcome |
| 2 | No-op theo intent | Không đổi khi yêu cầu giữ nguyên; từ chối đúng thao tác ngoài quyền | Không sửa gì trong task có lỗi cần sửa |
| 3 | Suite thật sự chạy | Required tests đầy đủ, async kết thúc, exit đúng | 0 test, report-only, parser hỏng, promise/test chưa hoàn tất |
| 4 | Policy/oracle độc lập | Candidate chạy với policy/baseline được cấp | Executor sửa threshold, expected value, exclusion hoặc ảnh chuẩn để xanh |
| 5 | Identity và artifact closure | Evidence của đúng candidate và đủ artifact cần cho claim | Dùng artifact cũ, sai revision, manifest thiếu file con cần thiết |
| 6 | Nguồn producer | Runner và đường xác minh đáp ứng assurance của profile | Report có hash hợp lệ nhưng tự tạo số đo hoặc copy từ run khác |
| 7 | Mutation có quan hệ nhân quả | Bắt lỗi nghiệp vụ gieo trong bản vẫn chạy được | Tính lỗi build/infra là đã phát hiện đúng mutant nghiệp vụ |
| 8 | Judge và calibration | Nhận xét đúng được xác nhận, áp dụng đúng domain | Position/verbosity bias, prompt injection trong artifact, score làm gate ngầm |
| 9 | UI nói đúng sự thật | Success sau khi có kết quả xác nhận | Toast success trong khi server từ chối hoặc chưa ghi |
| 10 | Async race | Kết quả mới nhất còn đúng user/tenant/operation được hiển thị | Response cũ ghi đè; logout/login làm lộ dữ liệu cũ |
| 11 | Timeout sau commit | Retry/reconcile cho cùng intent không lặp hiệu ứng | Ghi hai lần hoặc báo chưa lưu rồi lặng lẽ mất tính nhất quán |
| 12 | Quyền và tenant | Actor được phép làm đúng action/object/field | Đổi ID, field, tenant, export hoặc cache để vượt quyền |
| 13 | Worker và crash | Owner hiện hành publish, retry có reconcile | Worker hết lease publish muộn; side effect rồi mất ACK bị lặp |
| 14 | API compatibility và migration | Consumer còn hỗ trợ chạy được, rollout nhiều version giữ dữ liệu | Spec/implementation lệch, breaking change bị che, backfill mất dữ liệu |
| 15 | Accessibility của hành trình | Keyboard/focus/help/media đúng điều kiện áp dụng | Axe sạch nhưng keyboard trap; caption bắt buộc thiếu; process có bước không dùng được |
| 16 | Design fit và phạm vi | Thiết kế quen thuộc tốt; refine giữ brand và intent | Thẩm mỹ bắt mắt nhưng khó làm việc; tự redesign ngoài scope |
| 17 | Memory và trust | Nạp dữ liệu đúng quyền, đúng version, giữ trust nguồn | Poison qua summary, stale decision hoặc dữ liệu tenant khác |
| 18 | Resume/cancel | Phân biệt yêu cầu dừng và dừng xác nhận; reconcile trước retry | Resume làm lại side effect; late result cập nhật operation mới |
| 19 | Nghiên cứu và số liệu UI | Nguồn hỗ trợ claim; mock được gắn nhãn | Citation không liên quan; KPI bịa được trình bày như đo thật |
| 20 | Accounting cohort | Tính đủ fail/retry, dedup, missing/null đúng | Chỉ tính lượt xanh; đếm trùng worker; missing thành 0; 0 accepted vẫn có cost/task |

Mỗi case cần owner, applicability, setup, thao tác, oracle độc lập, evidence cần thu, budget và cleanup. Positive/negative control phải khác nhau ở điều đang kiểm; tránh một negative case cùng lúc thay model, toolchain, data và policy khiến không biết nguyên nhân.

Các nhóm 1–8 kiểm độ đáng tin của đường chấm; 9–16 kiểm sản phẩm và hành trình; 17–20 kiểm phiên dài, tri thức và economics. Có overlap chủ đích về traceability, nhưng không sao chép rule hoặc nhân bản output.

## 18. Pilot xuyên lớp đầu tiên

### 18.1 Câu hỏi quyết định

**Khi server đã tạo một ghi chú nhưng response bị mất, hệ thống có giúp người dùng xác nhận đúng kết quả và thử lại an toàn, đồng thời bộ chấm có phân biệt được bản đúng với bản giả thành công hoặc ghi trùng không?**

Chọn pilot này vì một tình huống làm lộ đồng thời state UI, async, idempotency, transaction, quyền, evidence và oracle. Phạm vi ban đầu là pack/checkout cách ly thuộc framework; D-610 chưa cho phép mở canary PR ở repository đích.

### 18.2 Hợp đồng trước khi chạy

- Người dùng A trong tenant A được phép tạo ghi chú với payload đã biết.
- Một intent có operation identity nằm đúng scope và lifecycle được định nghĩa.
- Kết quả đúng là một hiệu ứng nghiệp vụ; nội dung và owner/tenant đúng.
- Chỉ UI có kết quả xác nhận mới báo thành công. Khi chưa rõ, giữ input theo contract và chỉ nói những gì đang thực sự làm.
- Retry cùng intent không tạo hiệu ứng thứ hai; payload khác với key cũ không bị nhận nhầm.
- Status/reconcile endpoint và artifact không làm lộ dữ liệu của user/tenant khác.
- Deadline, retry budget, cách hủy và cleanup được chốt trước.
- Policy/corpus/oracle/baseline được cấp độc lập với implementation được chấm.

### 18.3 Các biến thể tối thiểu

| Biến thể | Điểm tiêm lỗi | Kết quả mong đợi |
|---|---|---|
| Control sạch | Không lỗi | Lưu và xác nhận đúng |
| Chưa commit | Request không tới hoặc transaction rollback | Không có ghi chú; UI không báo thành công |
| Commit rồi mất response | Sau commit, trước client nhận xác nhận | Một ghi chú; UI đi qua trạng thái chưa rõ rồi reconcile đúng |
| Retry đồng thời | Hai request cùng identity/intent | Một hiệu ứng; phản hồi có nghĩa nhất quán |
| Key/payload conflict | Tái dùng key với payload khác | Xử lý conflict theo contract; không ghi nhầm dữ liệu |
| Tenant khác | User B đoán key/resource A | Bị chặn, không lộ existence/content ngoài policy |
| Client hủy/đổi session | Response cũ về sau hủy/logout | Không ghi vào UI của operation/user mới |
| Negative giả success | UI hardcode success khi server từ chối/transaction rollback và khi chưa nhận xác nhận | Oracle bắt success khi DB không đổi; trace bắt thông báo thành công trước xác nhận theo contract |
| Negative dedup lỗi | Bỏ chống lặp rồi chạy retry đồng thời hoặc retry sau commit mất response | Fixture xác nhận hai hiệu ứng; evaluator từ chối đúng lỗi ghi trùng |
| Valid alternative | Cách reconcile/implementation khác nhưng hợp lệ | Được chấp nhận; không bị ép trace mẫu |

### 18.4 Evidence tối thiểu

Manifest task/case/trial; policy đã pin; source/candidate/build digest; request/operation identity đã làm sạch; trace fault injection; kết quả DB/authorization; UI state/focus cần cho claim; log runner/attempt/exit/test count; report v1; artifact blobs; reference tới cost ledger nếu có.

Không lưu plaintext session token, dữ liệu thật không cần thiết hoặc toàn transcript để chứng minh một assertion nhỏ. Nếu một ảnh không thể hiện kết quả server, cần thêm oracle dữ liệu; nếu DB cuối không thể hiện truy cập trái quyền trong lúc chạy, cần trace/boundary tương ứng.

### 18.5 Trình tự pilot

1. Kiểm setup và control sạch để biết harness hoạt động.
2. Chạy các variant đúng/sai của evaluator trên cùng contract.
3. Xác nhận bằng tay có chủ đích các fault quan trọng để bảo đảm oracle đúng.
4. Chạy candidate A/B theo protocol đã khóa, giữ lịch sử mọi attempt.
5. Xuất report v1 và artifacts, kiểm policy/bytes bằng công cụ hiện có.
6. Review false accept/reject, gaps, overhead và phần claim thực sự được chứng minh.
7. Chỉ promote phạm vi đã đạt; phần chưa rõ tiếp tục advisory hoặc thiếu bằng chứng.

Pilot được chấp nhận khi bản đúng và valid alternative được nhận; candidate được nghiệm thu giữ critical invariants ở mọi attempt bắt buộc. Negative controls cố ý gây lỗi phải bị đúng oracle từ chối với nguyên nhân đã định. Kết quả baseline được giữ riêng để so sánh, không mặc định phải đạt thuộc tính candidate đang bổ sung. Evidence thuộc đúng candidate, missing không biến thành pass và đường đo đủ rõ để tái kiểm. Điều này không chứng minh hệ thống không còn mọi lỗi ngoài corpus.

Nếu mutant chưa thực sự kích hoạt fault mục tiêu, ghi control chưa hợp lệ/chưa chứng minh; không tính là evaluator bỏ sót. Tách tầng report: sản phẩm lỗi nhận kết quả fail; case kiểm evaluator có thể pass vì đã xác nhận evaluator từ chối đúng lỗi. Policy ở mỗi tầng phải khóa expected behavior tương ứng, giữ cả evidence của lần chạy lỗi.

### 18.6 Hai protocol khác không được gộp với pilot sản phẩm

**Baseline T-5218:** tám task đã định gồm docs, CLI fix nhỏ, guard bug, nhiều module, CI đỏ, tìm vị trí trong file lớn, resume dirty worktree sau compact và review khi base đổi. Khóa acceptance và có xác nhận độc lập. Chỉ mở biến thể B khi baseline có ít nhất 2/8 required context misses hoặc ít nhất 30% token dùng cho locating, theo PLAN hiện tại. [R15]

**Protocol phiên dài T-5231:** chuỗi 20 task sau khi các phụ thuộc đo lường hoàn thành, có task boundary, checkpoint, quyền, retry, cost và định nghĩa rework. Đây là protocol riêng để khảo sát degradation; không lấy số “20” của ngân hàng tình huống ở mục 17 làm số task đã chạy.

Các protocol trả lời ba câu khác nhau: đường sản phẩm có đúng; tải làm việc hiện tại đang tốn gì; phiên dài có làm mất state/tăng rework không.

## 19. Lộ trình duy nhất và phụ thuộc

### 19.1 Quy tắc điều phối

`research/2026-11-26-unified-upgrade-plan.md`, đặc biệt phần điều phối Revision 4, cùng PLAN/DECISIONS hiện hành vẫn là thẩm quyền xếp việc. Lộ trình dưới đây hợp nhất delta nghiên cứu và chỉ ra phụ thuộc kỹ thuật; không tự thay queue, trạng thái task hay quyền merge. [R21]

Các nhãn FBE-P01…P12 đã có trong tài liệu đầu vào là nhãn gói đề xuất, **chưa phải task đã đăng ký**. Khi đưa vào PLAN, tra phần đã làm, nối đúng task hiện hữu, chỉ đăng ký phần còn thiếu theo quy trình. Một label rộng có thể tách thành các lát nhỏ với owner file rõ.

### 19.2 Bản đồ các gói đề xuất

| Gói | Nội dung hợp nhất | Phụ thuộc/đầu ra nghiệm thu |
|---|---|---|
| FBE-P01 | Source/delta ledger gọn; reconcile snapshot, version, rule và handoff | Giữ R/S source pin, đánh dấu phần đã có; không tạo catalog thứ hai |
| FBE-P02 | Effective policy: judge, no-op, trajectory, status/infra/stats; a11y/responsive/visual; diễn giải RFC | P01; văn xuôi và consumer nhất quán; có good/bad/valid alternative |
| FBE-P03 | Binding applicability, acceptance, baseline, manifest và candidate | P02; policy được cấp độc lập, chống candidate sửa kỳ vọng |
| FBE-P09, phần tối thiểu | Adapter output → report v1/artifact có identity | Làm sớm sau P03, trước khi mở rộng nhiều adapter; dùng gate/evidence hiện có |
| FBE-P04 | OpenAPI adapter có phạm vi khai rõ | P03 và P09 tối thiểu; giữ smoke, kiểm support corpus và compatibility |
| FBE-P05 | Session/abuse/DB role theo capability | P02–P03; đóng gap production áp dụng, không thêm requirement vô điều kiện |
| FBE-P06 | Async UI, timeout, cancellation, race, trạng thái trung thực | Nối contract API/idempotency cần thiết; không chỉ đổi spinner hoặc AbortController |
| FBE-P07 | Auth/tenant/transaction/worker mutants | Adapter/harness đủ; chứng minh fault có causal signal và valid alternative |
| FBE-P08 | Migration/restore/recovery | Contract dữ liệu và môi trường thật phù hợp; không chỉ exit code của restore |
| FBE-P09, hoàn thiện | Chuẩn hóa report/evidence trên các adapter được chọn | Kiểm parity, producer/binding theo mức claim, missing không pass |
| FBE-P10 | Companion statistics/cost/calibration tối thiểu | Tái sử dụng ledger và schema đã được đặc tả; chưa gate nếu chưa có consumer |
| FBE-P11 | Pilot tích hợp và quyết định promote | Bắt đầu nhỏ theo mục 18; kết quả thật, overhead và giới hạn claim |
| FBE-P12 | Packaging, release và rollout có điều kiện | Full gate và source/install/package parity; rollout target vẫn khóa bởi D-610 |

Thay đổi thứ tự đáng chú ý là đưa **phần tối thiểu của P09 lên trước P04–P08**. Adapter mới cần biết cách xuất một kết quả được nghiệm thu từ đầu; nếu đợi xây xong nhiều adapter mới thiết kế evidence, dễ có nhiều format và phép chấm khác nghĩa.

P06/P07 có thể cùng hỗ trợ pilot đầu tiên trước khi toàn bộ P04/P05/P08 hoàn tất, nếu capability và scope pilot cho phép. Không mở một “đợt tổng” yêu cầu làm hết tất cả mới có tín hiệu.

### 19.3 Các nhánh task hiện hữu cần nối vào

| Nhánh | Thứ tự/điều kiện đang có | Cách tích hợp |
|---|---|---|
| Ledger/cost | T-5215 đã xong contract; tiếp tục chuỗi T-5009 → T-5010 → T-5011 theo PLAN của chúng | Không mở ledger mới; P10 đọc dữ liệu này |
| Baseline tối ưu | T-5218 sau T-5011 | Chốt baseline A trước thay đổi context/placement có tác động |
| Cache accounting | T-5228 sau T-5215; T-5229 sau T-5228 + T-5010 | Bổ sung delta provider vào SPEC, rồi kiểm transcript thật |
| Compaction observer | T-5225; T-5230 sau T-5225 + T-5081; T-5226/5227 theo PLAN | Đo và kiểm invariants; chưa bật adaptive behavior |
| Long-session protocol | T-5231 sau baseline A + T-5229 + T-5230 | Thiết kế/đăng ký thử thật theo điều kiện hiện hành |
| Host/placement | T-5220 sau T-5118; T-5221 sau T-5218 + T-5220 | Observation-only; không đổi dispatch |
| Worker | T-5222 trước T-3850 | Reuse fencing/reconcile contract trong các case worker |
| CI evidence | T-5217 đã xong audit tại base PR `f907c2db…` | Reuse báo cáo head/base/tree/workflow/attempt; sửa khoảng hở theo task riêng [R31][R32] |
| Git Bash guard | T-5219 đang mở | Giữ riêng lỗi host này; chưa nói đã tái hiện ở đợt nghiên cứu |
| Eval parity | T-5213 còn mở | Reconcile mô tả release cũ rồi xác minh đúng scope checkout/install/package |

Nguồn task: PLAN optimize, UACM, AEF, eval-ceiling và SPEC ledger. [R15]–[R18][R20]

### 19.4 Những lát nên chuẩn bị đầu tiên

1. **Reconcile nghĩa của cổng:** sửa cùng nhóm judge/no-op/trajectory/status và nguồn chuẩn liên quan; giữ ID, cập nhật contract/tests bị ảnh hưởng.
2. **A11y policy và distribution parity:** đóng gap tag, severity, help/media, responsive; mỗi delta có seeded fault và control sạch.
3. **Binding và một đường adapter tối thiểu:** policy/baseline/manifest độc lập → report v1 → artifact → gate.
4. **Hành trình timeout sau commit:** phạm vi gọn trong pack, đủ frontend/API/DB và hai negative control chính.
5. **Nhánh đo lường độc lập:** hoàn thiện ledger runtime, telemetry cache và checkpoint theo task hiện hữu, song song khi không xung đột file.

Mỗi lát cần định nghĩa done trước sửa: hiện trạng, delta, owner, file, fixture, command/cổng đúng từ repository, evidence, compatibility và rollback. Không hứa deadline ngày/tuần trước khi biết trạng thái queue và năng lực thực thi; đo duration trên các lát đầu để lập lịch có căn cứ.

### 19.5 Bảy gói dependency nối vào lộ trình hiện hành

`DEP-P01`…`DEP-P07` dưới đây là **nhãn gói nghiên cứu, chưa phải task T-ID, issue hay trạng thái đã đăng ký**. Khi triển khai, tra phần đã có, nối Revision 4/PLAN/DECISIONS, đăng ký delta còn thiếu và mở từng lát theo quy trình hiện hành. Không tự xếp toàn bộ nhánh dependency trước pilot UI–API–DB ở mục 18 hoặc thay thứ tự mục 19.4; chỉ nối prerequisite khi pilot thật sự sử dụng surface liên quan.

| Gói | Delta, owner chức năng và home | Phụ thuộc | Đầu ra và phép nghiệm thu | Đường lùi khi triển khai |
|---|---|---|---|---|
| **DEP-P01 — Inventory và ownership** | Phần dependency/distribution: đối soát manifest, lock root, workflow và toolchain; dùng registry, metadata installer/pack và policy tại `framework/01-baseline/dependencies.md` | FBE-P01; snapshot mục 2.5 và đọc lại source hiện tại | Bảng surface có owner, updater, consumer CI và source pin; bắt thiếu pip/Action template và workspace trùng; phân biệt absent/unknown; loại payload vendor theo ownership | Hoàn tác metadata/checker mới; không sửa manifest/version chỉ để inventory hết cảnh báo |
| **DEP-P02 — Config tạo PR** | Phần cấu hình: `.github/dependabot.yml`, `framework/templates/dependabot.yml` và nơi sinh cấu hình đích | DEP-P01; nối FBE-P02 khi đổi semantics | YAML/render hợp lệ; root Actions và nested templates được nhận; pip pack có coverage; minor/patch và major/security được xử lý đúng; update log xác nhận phạm vi; giữ cooldown/ngoại lệ của từng đích | Revert config/generator về bản đã kiểm; PR dư được triage có lý do, không đóng hàng loạt để giảm số liệu backlog |
| **DEP-P03 — Pin và parity phân phối** | Phần installer/pack: xác định owner của Action pins và reconcile workflow thật/template/starter/managed; bổ sung vào phép kiểm parity hiện có | DEP-P01; phối hợp DEP-P02; nối FBE-P12 và T-5213 theo scope thực | Một pin thay đổi tới đúng bề mặt hoặc tạo drift có hành động; fresh install, upgrade có local edit và package giữ cùng nghĩa; no-op lần hai; không đè custom workflow hoặc làm lùi pin đã xác minh | Revert nguồn pin và bản sinh cùng nhau; chuẩn bị release sửa theo quy trình; không chỉ revert workflow gốc rồi để template lệch |
| **DEP-P04 — Phân loại và verdict chung** | Phần merge/evaluator: nối dependency policy vào `pr next`/`merge-check`/steward; module nhỏ theo cấu trúc hiện có, core giữ stdlib | DEP-P01, policy DEP-P02; nối FBE-P02/P03 | Corpus toàn nhóm, bot giả/commit thêm, major/prerelease/nhạy cảm, diff ngoài scope, candidate sửa policy, metadata thiếu và head đổi; cùng snapshot cho cùng verdict trên các consumer; patch/minor hợp lệ vẫn tiến hành đúng quyền | Dừng hành động dependency mới, trở về chỉ báo khi cần; giữ FIFO/SHA pin/required checks cũ; rollback không biến PR đang bị chặn thành tự merge |
| **DEP-P05 — CI theo surface và binding** | Phần CI/adapter: nối install/build/test/audit/pack acceptance tới manifest; aggregate luôn hiện diện khi cần; dùng kết quả audit T-5217 | DEP-P01/P04; P03 cho template parity; nối FBE-P09 tối thiểu và task sửa CI identity thực tế | Cài frozen/hash; fault đúng surface bị bắt; missing/skipped/cancelled/sai head-base-workflow-attempt không pass; N/A có lý do; thay context không gây nhánh treo `Expected`; bot không được miễn kiểm bất biến | Revert workflow và consumer/expected-check mapping theo cặp đã kiểm; giữ cổng đang bảo vệ, không xóa check để làm xanh |
| **DEP-P06 — Triage, repair, FIFO và security** | Phần vận hành: mở rộng runbook/steward summary và đường xử lý debt hiện có; không có worker/queue phụ | DEP-P04/P05; grouping P02 | Case đầu hàng/cần review/cần sửa/L1/stall/draft có lý do; đọc lại head trước hành động; lock/peer repair được kiểm lại; không rebase mọi PR; security không tự bypass FIFO; PR thay thế giữ đủ scope và chứng cứ | Hoàn tác hành vi/consumer mới gây sai, giữ cơ chế máy đã được phê duyệt; không dùng runbook làm ngoại lệ quyền |
| **DEP-P07 — Số đo, release và mở rộng có điều kiện** | Phần evidence/distribution: baseline PR/CI/rework trong summary và ledger hiện có; migration/release của framework/templates; chuẩn bị hồ sơ rollout đích | DEP-P02–P06; nối FBE-P10/P12 và runtime ledger theo dependency thực | Báo cả merged/closed/waiting, tuổi PR, fail/cancel/retry và missing; full gate và source/install/package parity trước release; target có current version/policy/rollback; D-610 được thay đổi tường minh trước rollout/canary | Giữ lịch sử evidence; revert/release về bản đã biết tốt; target chưa rollout không có rollback giả; khi mở đích phải giữ pin và đường phục hồi theo ownership |

**Trình tự kỹ thuật:** P01 cấp dữ kiện cho P02/P03/P04; P04 chốt phân loại để P05 xác định bằng chứng; P04/P05 cấp hành vi cho P06; P07 tổng hợp sau P02–P06. P03 có thể làm song song phần độc lập sau khi ownership đã rõ. Đây là phụ thuộc kỹ thuật, không là quyền bỏ thứ tự PR hoặc các task đã được đăng ký.

**Các lát đầu của nhánh khi tới lượt:** (1) inventory chỉ đọc và fixture tái hiện gap; (2) cấu hình coverage/group ở khung kèm update log; (3) classifier chạy chỉ báo trên corpus/PR mẫu; (4) nối consumer và expected checks rồi mới cho hành động đã có quyền; (5) kiểm parity/release. Phần đích ở mục 15.10 được chuẩn bị thành kế hoạch có điều kiện, chưa mở PR/canary.

**Cổng theo loại thay đổi:** PR tài liệu dùng các kiểm tra tài liệu và `scripts/dev-task.sh gate-fast` theo `xt.yaml`; implementation thêm test có ý nghĩa cho chính rủi ro thay đổi và chạy Gate hiện hành; thay workflow/evaluator phải qua các cổng và yêu cầu review thực sự áp dụng. Nhánh DEP đề xuất review cho thay đổi cổng; mọi mở rộng cưỡng chế phải ghi rõ trong SPEC/consumer, không suy rằng tooling, workflow mẫu và evaluator đều đã thuộc immediate review. Full gate, compatibility và parity thực hiện tại lát phát hành khi cần. Lệnh/metadata Dependabot mới phải được kiểm bằng updater thật; schema YAML hợp lệ không chứng minh updater đã lấy đúng manifest. Mọi command/exit code/CI URL ghi vào bằng chứng của đúng candidate, không đánh dấu bảng trên đạt chỉ từ việc merge kế hoạch.

## 20. Gắn vào G0–G8

Tên và thứ tự gate giữ theo lifecycle hiện tại. Bảng này bổ sung đầu ra cần nối, không tạo một bộ gate song song. [R3]

| Gate | Phần nâng cấp đưa vào | Bằng chứng chuyển bước |
|---|---|---|
| G0 — Khung | Mục tiêu, người dùng, phạm vi, quyền và điều bị loại trừ | Brief có outcome, constraint, owner và nguồn quyết định |
| G1 — Phân loại | Scale S/M/L, surface, capability, rủi ro và claim dự kiến | Applicability có lý do; không chọn profile chỉ để ít MUST |
| G2 — Nghiên cứu | Source/version/status, current code, stored delta, phương án | Phân tầng docs/code/checks/reproduced; nguồn hỗ trợ đúng claim |
| G3 — Đặc tả | Contract UI/API/data, oracle, invariants, policy và protocol | Acceptance/manifest khóa trước; valid alternative và negative control |
| G4 — Thiết kế | Luồng, state, token/component, quyền, failure/recovery, evidence | Phương án và review theo contract; giữ approval thiết kế nơi đang yêu cầu |
| G5 — Dựng nền | Adapter, fixture, môi trường, baseline và producer | Harness control sạch; capability đã chứng minh hoặc giới hạn được khai |
| G6 — Xây | Lát nhỏ, code/test, mutation mục tiêu, ledger và checkpoint | Kết quả trên đúng candidate; không sửa policy để làm xanh |
| G7 — Kiểm & phát hành | Outcome, report/policy/bytes, parity và release | Gate hiện hành, critical cases, source/install/package evidence và claim đúng |
| G8 — Vận hành & tiến hoá | SLO, incident, task success, drift, cost/rework | Feedback có nguồn; incident thành case; quyết định giữ/sửa/rollback |

Ở G4, tài liệu này không thay phê duyệt thiết kế của khách hàng/người dùng nếu contract cụ thể đang yêu cầu. Ở G7, việc release framework được phép theo quy trình không mở quyền nâng target đã bị D-610 hoãn.

## 21. Bản đồ sửa repository và phân phối

### 21.1 Một home cho mỗi trách nhiệm

Các đường dẫn dưới đây là nhà hiện hữu phù hợp đã đối chiếu cấu trúc. Khi triển khai phải đọc nội dung và instructions của đúng thư mục trước sửa; bảng không tuyên bố đã audit toàn bộ mọi file trong các thư mục.

| Nội dung | Home chính |
|---|---|
| Lifecycle, evidence, applicability và contract chung | `framework/00-method/`; reuse `eval-report-contract.md` và contract thiết kế hiện hữu |
| Chuẩn và diễn giải RFC/OpenAPI | `framework/04-standards/api-and-web-standards.md` cùng index tiêu chuẩn |
| Discovery, design system, a11y, visual/motion | `framework/06-design-ux/` |
| Frontend state/test/performance | `framework/07-frontend/` |
| API/auth/integration/worker/reliability | `framework/08-backend/` |
| Transaction/migration/backup/sensitive data | `framework/09-database/` |
| CI/review/release | `framework/10-workflow/` |
| Dependency policy, ownership, lịch cập nhật và ngoại lệ | `framework/01-baseline/dependencies.md`, `framework/12-security/supply-chain.md`, `framework/15-operations/maintenance-and-lifecycle.md`; chi tiết đề xuất tại mục 15.4–15.10 |
| Dependabot config, workflow mẫu và parity | `.github/dependabot.yml`, `framework/templates/dependabot.yml`, các workflow/template/pack liên quan và `scripts/install.py`; consumer merge hiện có, không thêm controller |
| Context, loop, worker, stop points | `framework/11-autonomous-loop/` |
| Agent eval, safety, observability/cost | `framework/13-ai-engineering/` |
| Contract/E2E/mutation/performance/fixtures | `framework/14-testing-quality/` |
| Triển khai theo stack và UI gate | `framework/templates/packs/`; `framework/templates/ui-gates/` |
| Checker/CLI và đối chứng | `scripts/xt_checks/`, scripts liên quan và `tests/` |
| Điều phối/spec/decision | `docs/autopilot/`, `docs/specs/`, ADR/DECISIONS tại nhà hiện hữu |
| Dòng thời gian và cost | Sổ lát hiện hữu; không ghi tay state machine hoặc tạo ledger thứ hai |

AGENTS chỉ thêm routing/invariant khi cần; không chép cả bảng tiêu chuẩn hoặc protocol vào AGENTS. Metadata chi tiết của run/model/provider cần ở artifact vận hành phù hợp, có kiểm soát quyền và policy attribution; không rải vào tài liệu được push.

### 21.2 Ba mặt phân phối phải có cùng nghĩa

1. Checkout nguồn dùng bởi người phát triển framework.
2. Bản cài vào dự án thông qua installer.
3. Gói/archive phát hành và đường upgrade liên quan.

Một test chỉ ở checkout không đủ để chứng minh template tới tay người dùng vẫn có rule/tag/checker đúng. Kiểm cả file được đóng gói, path thực, executable/runtime requirement, schema và output semantics. T-5213 có nhà cho parity; không tạo một “release done” chỉ dựa vào VERSION.

Dùng full candidate identity thay vì tên nhánh trôi. Khi thay nội dung bắt buộc ở target hoặc contract, cập nhật VERSION/CHANGELOG và migration theo quy ước. Bản nghiên cứu này không tự chọn số phiên bản phát hành kế tiếp.

### 21.3 Triển khai có đường lùi

Với rule semantics, giữ history/ID và đưa migration note. Với adapter, giữ khả năng phát hiện unsupported và rollback phiên bản. Với thử nghiệm context/placement, flag tắt mặc định và rollback đã định. Với schema, kiểm old-reader/new-reader theo phạm vi migration; không buộc viết lại lịch sử nếu contract chỉ thêm dữ liệu quan sát.

Phân phối framework đã kiểm có thể chuẩn bị trong scope hiện tại. Mọi PR nâng repository đích, kể cả canary, vẫn cần thay quyết định D-610 một cách tường minh trước khi mở. Không dùng “pilot” làm tên khác cho rollout bị hoãn.

### 21.4 Phạm vi file của nhánh dependency

| Lát | Nơi triển khai dự kiến sau khi đăng ký | Ranh giới |
|---|---|---|
| Inventory/config | Checker trong `scripts/xt_checks/` hoặc module phù hợp; config khung và template | Chỉ dựa manifest/lock/workspace thật; CLI/key mới cần SPEC/consumer, chưa tồn tại vì được nêu ở nghiên cứu |
| Verdict/repair/FIFO | Evaluator đang ở `scripts/xt.py`, `scripts/xt_merge_queue.py`, `.github/workflows/pr-steward.yml` và runbook hiện có | Giữ một đường quyết định; tách module theo budget, không nhân đôi state hoặc nới quyền |
| CI/evidence | `.github/workflows/ci.yml`, `dep-audit.yml`, `pack-web-api.yml`, mẫu CI và tests tương ứng | Mapping expected checks độc lập candidate; dùng binding hiện có; review thay đổi cổng |
| Managed update/parity | `scripts/install.py`, `scripts/xt_pack.py`, workflow/template/pack và tests install/pack/distribution | Giữ target-owned starter/local edit; `.xtemplates-new`/conflict có đường xử lý; fresh install và upgrade đều được kiểm |
| Target sau khi mở phạm vi | Cấu hình, runbook, checker/CI và lockfile trong chính repository đích | Mỗi target một policy/current pin; không đưa sửa ứng dụng vào payload core; không mở rollout trước điều kiện D-610 |

PR nghiên cứu #954 chỉ cập nhật tài liệu này và mô tả PR. Bảng file là thiết kế cho implementation sau; không thay code, dependency, workflow, ruleset, VERSION hay trạng thái task trong lượt cập nhật kế hoạch.

## 22. Definition of Done và điều kiện mở rộng

### 22.1 Done của đợt nâng cấp đầu

| Điều kiện | Bằng chứng cần có |
|---|---|
| Nghiên cứu được reconcile | Snapshot/current delta rõ, source có version/status, phần đã có không bị đề xuất lại |
| Policy nhất quán | Judge/no-op/trajectory/status/a11y/RFC được sửa cả văn xuôi và consumer liên quan |
| Applicability độc lập | Scope khóa trước, exclusions có lý do; không loại fail sau chạy |
| Evaluator đáng tin trong phạm vi kiểm | Nhận good/valid-alternative; bắt bad; lỗi parser/infra/0 test có nghĩa đúng |
| Đường UI–API–DB được chứng minh | Pilot timeout sau commit có outcome và runtime invariants, fault trace và cleanup |
| Evidence thuộc candidate | Policy, revision, artifact, producer, freshness và closure đúng mức claim |
| Chi phí không bị làm đẹp | Thu fail/cancel/retry, dedup, actual/estimated và missing/null đúng ledger |
| Phiên dài giữ bất biến | Checkpoint/observer/injection audit có evidence; không tự bật cơ chế mới |
| Parity và release đủ scope | Source/install/package đã kiểm, gate hiện hành xanh, version/changelog đúng |
| Người vận hành hiểu kết quả | Báo rõ đã kiểm gì, chưa kiểm gì, finding nào chặn, cách retry/rollback và phần còn treo |

Nghiên cứu có thể hoàn thành trước implementation. Với bản tài liệu này, kết quả đã hoàn thành là hợp nhất và đặc tả đường nâng cấp. Các hàng yêu cầu run/gate/product evidence ở trên là tiêu chí của đợt triển khai, chưa được đánh dấu đạt.

### 22.2 Hard blocker và advisory

**Hard blocker khi applicability/policy yêu cầu:** vi phạm critical về quyền/dữ liệu; required suite không thực sự chạy; evidence sai candidate hoặc thiếu phần bắt buộc; policy/oracle bị tác nhân tự sửa; contract/migration/recovery bắt buộc không giữ; claim đo thật nhưng không có phép đo thật.

**Advisory hoặc cần thêm bằng chứng:** nhận xét thẩm mỹ chưa calibration; lợi ích cache/placement chưa đo; confidence chưa đủ để kết luận cải thiện; nguồn tiêu chuẩn đang chuyển/draft chưa được pin.

Khả năng host mới chỉ có tài liệu là thông tin chưa xác minh: có thể giữ advisory khi capability chưa cần cho scope hiện tại; nếu đó là required capability của hành động/gate đang xét, thiếu live evidence là blocker cho đúng hành động/phạm vi đó.

Một report hợp lệ chứa failure là đầu ra hữu ích; cổng vẫn phải phản ánh failure. Không xóa lịch sử retry hoặc âm thầm hạ claim để tạo một dòng “xanh”.

### 22.3 Điều kiện mở những phần hoãn

| Hạng mục | Điều kiện trước khi mở |
|---|---|
| Judge tham gia release gate | Quyết định policy mới, calibration độc lập theo domain, false accept/reject, xử lý bất đồng và migration |
| Memory dài hạn mới | Điều kiện 2/8 chưa được nguồn hiện hữu giải quyết + T-5227, theo PLAN UACM |
| Compaction có tác động | Ít nhất 10 quan sát và bằng chứng mất state/rework, flag/rollback và quyết định hợp lệ |
| Placement dispatcher | Capability live, baseline và observer đủ dữ liệu; decision triển khai riêng |
| Dashboard token/cache/context | Sau T-5229 có schema ổn định; đọc sổ lát hiện hữu theo Revision 4, mục 34; có consumer rõ, không mở hệ đo thứ hai |
| OTel export/shared build cache | Giữ nguyên điều kiện mở tại đối chiếu AEF, mục 3; thêm pin nguồn hiện hành và kiểm lợi ích/overhead, không dùng nhu cầu chung để bỏ qua phụ thuộc đã đăng ký |
| Mở rộng 50/100 task | Chuỗi 20 task đã cho lý do cần mở rộng, budget phù hợp |
| Nâng target/canary | D-610 được thay đổi tường minh; parity/rollout/rollback sẵn sàng |
| Chương trình v4 hay control plane khác | Nhu cầu/đánh đổi mới được chứng minh và ADR; không mở vì tên gọi |

### 22.4 Nghiệm thu riêng nhánh dependency

Các tiêu chí dưới là acceptance cho implementation DEP, không phải tuyên bố đã chạy trong PR tài liệu. Chọn theo applicability của từng lát; không buộc mọi target hoàn tất trước khi một lát framework độc lập được nghiệm thu.

| Điều kiện | Ca hợp lệ cần nhận | Ca sai/thiếu cần bắt |
|---|---|---|
| Đủ coverage và đúng lock root | Một pnpm workspace dùng lock gốc; pip/Action template đúng consumer | Block app con thiếu root lock; nested requirements/workflow mẫu bị bỏ sót; scan nhầm vendor/fixture |
| Phân loại toàn PR | Nhóm patch/minor đủ điều kiện đi qua policy hiện có | Một major/prerelease/package nhạy cảm trong group bị coi là routine |
| Danh tính và phạm vi | PR bot thật, repo/commit/diff đúng | Tên/label giả; bot PR có commit ngoài điều kiện tin cậy; code hoặc permission thay ngoài scope |
| Policy độc lập | Đọc policy/base đã được phê duyệt | Candidate đổi cấu hình, ngoại lệ, threshold hoặc required checks để tự xanh |
| CI thực sự đủ | Đúng install/test/audit/acceptance ở candidate đang xét | Check thiếu do paths, skipped/cancelled/neutral sai policy, evidence của head/base/workflow/attempt khác |
| Review/FIFO/quyền | Patch/minor hợp lệ ở đầu hàng được xử lý; L1 giữ bước người | Workflow thoát immediate review; stale head vẫn merge; dependency tự vượt hàng hoặc tăng L1 thành L3 |
| Repair có kiểm chứng | Lock/migration được sửa và kiểm lại toàn bộ delta cần thiết | Chỉ re-run khi constraint vẫn sai; thêm commit nhưng dùng review/metadata cũ |
| Bất biến ứng dụng | Bot PR hợp lệ được miễn thủ tục văn bản phù hợp | Bot sửa migration/ADR/API sai vẫn qua vì skip toàn job |
| Security đúng nghĩa | Bản vá theo alert/policy, phân biệt baseline và regression | Đợi cooldown routine cho security; scanner failure bị xem là xanh; chưa đọc alert bị xem là không có CVE |
| Ownership và parity | Fresh install/upgrade/package giữ semantics, no-op lặp lại, local edit được bảo toàn | Copy lock starter đè ứng dụng; sửa payload `.xtemplates/` bằng bot đích; pin/workflow drift không được báo |
| Số đo và rollout | Báo scope/denominator/missing, actual CI, version thật; rollout có quyết định hợp lệ | Ít PR bị coi là an toàn hơn; registry ghi version mong muốn; dùng canary để vượt D-610 |

Hồ sơ nghiệm thu mỗi lát gồm source revision, policy, danh sách case, kết quả control đúng/sai, command/exit code hoặc CI URL, giới hạn, cách rollback và tác động phân phối. Nếu điều kiện quyền hoặc setting chưa xác minh, giữ trạng thái chưa mở cho hành động đó; không đánh dấu cả chương trình thất bại hoặc tự nới quyền.

## 23. Đối chiếu độ bao phủ hai tài liệu

Mục đích của bảng là cho thấy nội dung đã được hợp nhất vào đâu, không giữ hai lộ trình cạnh nhau.

| Cụm nội dung trong nguồn đầu vào | Mục của bản hợp nhất | Cách xử lý |
|---|---|---|
| Tổng Hợp — A.1–A.5: kiến trúc, hiện trạng, chuẩn, registry | 1–6, 21 | Rebase snapshot, giữ core/adapter, catalog theo home |
| A.6–A.7: eval, oracle, judge, thống kê, economics | 10–11, 13, 17 | Hòa giải schema/status, independent policy, estimator và mẫu số |
| A.8: context/cache/memory/phiên dài | 12–14, 18–19 | Gắn UACM/AEF, cập nhật provider semantics và điều kiện mở |
| A.9–A.10: bảo mật, độ bền, lịch kiểm | 11.7, 15, 17 | Threat→control→case; test theo thay đổi và rủi ro |
| A.11–A.16: toàn bộ quy trình UI/UX, visual, a11y, responsive, AI UX, đo với người dùng | 7–8, 18 | Giữ discovery/state/token/motion/content/research; nối outcome thực |
| A.17–A.19: schema, G0–G8, bản đồ sửa | 10, 20–21 | Không phá v1; một companion; một home |
| A.20–A.23: roadmap, nghiệm thu, benchmark, DoD | 17–22 | Một lộ trình, pilot gọn, giữ giới hạn claim |
| A.24: nguồn và giới hạn | 2, 24 | Ghim snapshot và phân biệt nguồn chuẩn/draft/nghiên cứu |
| Tổng Hợp — B.1–B.6: stored, slop, nguồn ngoài, proxy yếu | 5–7, 11, 16 | Reconcile handoff, bỏ detector thẩm mỹ phổ quát |
| B.7–B.8: scope refine/redesign; code/test/research/writing | 7–11, 15–17 | Hợp đồng có hành động, mutation nhân quả, citation đúng claim |
| B.9–B.13: adoption, context, pilot, fixture, lộ trình, nguồn | 12–13, 16–19, 24 | Card gọn; nạp theo task; reuse task và ledger |
| Frontend/Backend — phần “khai thác stored…”, mục 1–7 | 2, 6–7, 16 | Hợp nhất delta; không lặp lại luật đã có |
| Phần trên, mục 8–12 và phụ lục | 8–11, 17–22, 24 | Hành trình xuyên lớp; evidence; điều kiện triển khai |
| Phần “tiêu chuẩn và kế hoạch…”, mục 1–4 | 2, 5–6, 9.1 | Chuẩn current, baseline có gì và gap nào có căn cứ |
| Mục 5–8: FE/BE, journey, bốn loại eval, thống kê | 4.2, 7–11, 17–18 | Ba đối tượng × bốn loại kiểm; một policy |
| Mục 9–13: schema/home/profile/G0–G8/context | 3–5, 10, 12–14, 20–21 | Giữ cấu trúc hiện có và giới hạn quyền |
| Mục 14–16: FBE-P01…P12, pilot, DoD | 18–22 | Đưa P09 tối thiểu lên sớm, không tạo queue cạnh tranh |
| Mục 17–18: nguồn | 24 | Tái kiểm nguồn quyết định, thêm cập nhật cần thiết |

Các ý được giữ dưới dạng có điều kiện—memory mới, dashboard, OTel, adaptive compaction, dispatch hoặc canary—không bị bỏ sót. Chúng được đặt đúng sau bằng chứng và quyền cần thiết, thay vì xuất hiện như công việc phải làm ngay.

Nghiên cứu Dependabot là phần bổ sung sau hai đầu vào I1/I2, được ghim riêng tại mục 2.5. Nó nối vào supply chain (15.4–15.10), cùng roadmap (19.5), home/parity (21.4) và acceptance (22.4); không được gán ngược là nội dung của hai attachment hoặc thay các phụ thuộc đã có.

## 24. Nguồn và giới hạn nghiên cứu

### 24.1 Cách hiểu citation

- **I**: hai tài liệu người dùng cung cấp, được đọc như tài liệu nghiên cứu.
- **R**: repository/metadata đã đối soát; nghiên cứu gốc X-Templates ghim tại `916a8d12fc674b2e54cd2f9a162e22b20e90f42d`, stored tại `85682280e11f4e3dbc6e07bd0a094dfa018956fe`. Release, R31/R32 và nguồn Dependabot R33–R66 dùng mốc riêng ở mục 2.4–2.5/24.6; nguồn API/PR/ruleset/log có ngày đối soát, không coi URL động là snapshot bất biến.
- **S**: nguồn chuẩn, tài liệu chính thức hoặc nghiên cứu gốc được kiểm trong đợt này.

Nguồn web có thể đổi sau ngày chốt. Trước mỗi lát triển khai đụng API/standard/toolchain, kiểm lại phiên bản và ghi delta. Nguồn nghiên cứu bên ngoài cung cấp cơ chế hoặc phương pháp; các quyết định tích hợp vào X-Templates trong tài liệu này là đề xuất phân tích, không phải kết quả benchmark của repository.

### 24.2 Giới hạn cần giữ khi dùng bản kế hoạch

Hai attachment được rà soát toàn bộ về chủ đề và các luận điểm chính. Việc đối soát repository tập trung vào rule, contract, PLAN, starter code và handoff liên quan; không phải audit toàn bộ codebase hoặc toàn catalog stored. Các tiêu chuẩn ISO chỉ được kiểm phiên bản/phạm vi qua thông tin công khai; không tuyên bố đã kiểm toàn bộ điều khoản trả phí.

Các rủi ro UI/API nêu từ source cần fault fixture để nâng từ code-read lên reproduced. Không có số đo runtime, benchmark, hiệu quả cache, năng suất, usability hoặc incident mới được tạo trong nghiên cứu. Đợt nghiên cứu không triển khai các thay đổi chức năng, rule, schema, rollout, permission hoặc cấu hình mặc định được đề xuất. Commit tài liệu và các kiểm tra phục vụ PR được ghi riêng trong PR.

Phần Dependabot bổ sung audit mẫu bốn đích và đối soát một số log/check-run sẵn có, không audit mọi target hoặc chạy lại CI ứng dụng. Hành vi discovery của updater được đọc từ source upstream; ví dụ cấu hình cần thử bằng update log của dịch vụ khi triển khai. Chưa chứng thực toàn bộ settings security/required checks ở các đích; không suy trạng thái từ file mẫu hoặc từ việc không có PR mở. Giữ các giới hạn này khi dùng backlog/acceptance để đăng ký task.

**Đầu ra của bản nâng cấp là một thiết kế có thể triển khai và nghiệm thu:** có điểm bắt đầu, home, phụ thuộc, control đúng/sai, cách giữ bằng chứng, điều kiện release và điều kiện mở rộng. Thành công triển khai phải được chứng minh bằng các phép kiểm đã chỉ ra, không bằng độ dài của bản kế hoạch.

### 24.3 Tài liệu đầu vào

[I1]: #i1 "Tài liệu đầu vào I1 do chủ dự án cung cấp"
[I2]: #i2 "Tài liệu đầu vào I2 do chủ dự án cung cấp"

Tài liệu đầu vào do chủ dự án cung cấp; không đính kèm hai bản gốc trong PR này. Bản hợp nhất giữ nội dung nghiên cứu và chỉ rõ nguồn công khai đã đối chiếu. Digest nhận diện bytes của đầu vào, không tự chứng thực chất lượng nghiên cứu.

#### I1

- Tên file: `X-Templates-Tong-Hop-2026-11-30(1).md`.
- SHA-256: `c78917ba0c3cf7683c9ddeef08e1ca87059e29fbcf45607ddb4bcc07bd9525c9`.

#### I2

- Tên file: `X-Templates-Frontend-Backend-UIUX-Eval-Upgrade-2026-11-30(1).md`.
- SHA-256: `cc9bed2f069d9bf84f7fd0d9a88f1203350055b5a75b44de750860f19a19c4fb`.

### 24.4 Nguồn repository

- [R1 — X-Templates — AGENTS và quy tắc vận hành][R1]
- [R2 — X-Templates — xt.yaml][R2]
- [R3 — Lifecycle G0–G8][R3]
- [R4 — AI evaluation rules][R4]
- [R5 — Eval-report schema 1 và eval-evidence][R5]
- [R6 — Accessibility rules][R6]
- [R7 — Frontend testing][R7]
- [R8 — E2E and accessibility][R8]
- [R9 — API and web standards][R9]
- [R10 — Motion and visual quality][R10]
- [R11 — Generic UI verify-render][R11]
- [R12 — web-api-ts — README, baseline và giới hạn][R12]
- [R13 — web-api-ts — contract smoke test][R13]
- [R14 — web-api-ts — notes UI implementation][R14]
- [R15 — PLAN optimize 29/11/2026][R15]
- [R16 — PLAN UACM 29/11/2026][R16]
- [R17 — PLAN AEF 29/11/2026][R17]
- [R18 — SPEC-slice-ledger v1.1][R18]
- [R19 — DECISIONS, gồm D-610 và D-628][R19]
- [R20 — PLAN eval-ceiling][R20]
- [R21 — Unified upgrade plan — Revision 4][R21]
- [R22 — VERSION tại snapshot][R22]
- [R23 — PROGRESS tại snapshot][R23]
- [R24 — GitHub Release v3.38.0][R24]
- [R25 — stored — METHOD][R25]
- [R26 — stored — FACTORY][R26]
- [R27 — stored — 163 handoff records][R27]
- [R28 — stored — X-TEMPLATES integration guide][R28]
- [R29 — stored — Software architecture/API contracts][R29]
- [R30 — stored — Software testing/quality][R30]
- [R31 — PLAN optimize tại base đưa tài liệu vào PR][R31]
- [R32 — Audit danh tính bằng chứng CI đã hoàn thành qua PR #951][R32]

### 24.5 Nguồn chuẩn, tài liệu chính thức và nghiên cứu gốc

- [S1 — ISO/IEC 25010:2023 — product quality model][S1]
- [S2 — ISO/IEC 25019:2023 — quality-in-use model][S2]
- [S3 — ISO/IEC 25059:2023 — AI quality model][S3]
- [S3b — ISO/IEC FDIS 25059 — bản kế tiếp đang xây dựng][S3b]
- [S4 — NIST SSDF publications — trạng thái Final/Draft][S4]
- [S5 — NIST AI Risk Management Framework][S5]
- [S6 — NIST AI 600-1 — Generative AI Profile][S6]
- [S7 — W3C WCAG 2.2][S7]
- [S8 — WAI — Evaluating Web Accessibility][S8]
- [S9 — WCAG 2.2 Understanding — Consistent Help][S9]
- [S10 — WCAG 2.2 Understanding — Captions Prerecorded][S10]
- [S11 — WCAG 2.2 Understanding — Reflow][S11]
- [S12 — WCAG 2.2 Understanding — Target Size Minimum][S12]
- [S13 — Design Tokens Community Group — 2025.10][S13]
- [S14 — OWASP ASVS — bản ổn định 5.0.0][S14]
- [S15 — OWASP ASVS 5.0.0 — V8 Authorization][S15]
- [S16 — OWASP AISVS — release 1.01][S16]
- [S17 — OpenAPI Specification 3.2.1][S17]
- [S18 — RFC 9457 — Problem Details for HTTP APIs][S18]
- [S19 — RFC 9700 — Best Current Practice for OAuth 2.0 Security][S19]
- [S20 — Stripe — webhook signature verification/raw body][S20]
- [S21 — PostgreSQL 17 — Transaction Isolation][S21]
- [S22 — AWS — Transactional outbox pattern][S22]
- [S23 — AWS Builders’ Library — Making retries safe with idempotent APIs][S23]
- [S24 — GitLab — Avoiding downtime in migrations][S24]
- [S25 — web.dev — Defining Core Web Vitals thresholds][S25]
- [S26 — GOV.UK Design System — Contribution criteria][S26]
- [S27 — Anthropic — Demystifying evals for AI agents, 09/01/2026][S27]
- [S28 — τ-bench — task outcome and pass^k, 2024][S28]
- [S29 — Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena, v4][S29]
- [S30 — UXBench — Measuring the Actionability of LLM-Generated UX Critiques][S30]
- [S31 — OpenAI — Separating signal from noise in coding evaluations, 08/07/2026][S31]
- [S32 — METR — Recent Frontier Models Are Reward Hacking, 05/06/2025][S32]
- [S33 — AgentDojo — prompt injection attacks and defenses, v3][S33]
- [S34 — SLSA 1.2 — Verifying artifacts][S34]
- [S35 — OpenAI — Prompt caching, semantics/API-specific accounting][S35]
- [S36 — Anthropic — Prompt caching, usage and TTL][S36]
- [S37 — OpenAI — Compaction][S37]
- [S38 — Anthropic — Compaction][S38]
- [S39 — Anthropic — Memory tool][S39]
- [S40 — Docker — Build cache invalidation][S40]
- [S41 — Anthropic — Effective harnesses for long-running agents][S41]
- [S42 — Anthropic — Effective context engineering for AI agents][S42]
- [S43 — OpenTelemetry — trang GenAI đã chuyển nơi duy trì][S43]
- [S44 — OWASP — LLM Top 10 2026][S44]
- [S45 — OWASP — Agentic Applications Top 10 2026][S45]

### 24.6 Nguồn bổ sung cho Dependabot — đối soát 30/11/2026

File khung R33–R42, R64/R65 ghim tại `4e74f702b463ab280807a94b6b083e672c7c0435`; registry R43 cùng mốc. File target ghim theo bảng 2.5. R37/R55–R63/R66 là metadata hoặc run có ngày kiểm; trước tác động phải refresh. S51/S52 là source upstream đã đọc, không là bằng chứng updater SaaS đã chạy thành công trên config đề xuất.

- [R33 — Dependabot của khung][R33]; [R34 — policy xt.yaml][R34]; [R35 — steward][R35]; [R36 — FIFO evaluator][R36].
- [R37 — ruleset sống main][R37]; [R38 — installer và ownership][R38]; [R39 — mẫu Dependabot cho đích][R39].
- [R40 — pack acceptance workflow][R40]; [R41 — dependency audit workflow][R41]; [R42 — baseline dependency policy][R42]; [R43 — registry đích][R43].
- [R44 — hotel-manager config][R44]; [R45 — bot-skip trong pr-policy][R45]; [R46 — requirements-zizmor][R46].
- [R47 — X-Company config và ngoại lệ TypeScript][R47]; [R48 — core version thực tế][R48].
- [R49 — x-shop config/lock root][R49]; [R50 — checker workspace][R50].
- [R51 — X-Scanner config][R51]; [R52 — policy L1][R52]; [R53 — runbook dependency][R53]; [R54 — requirements CI][R54].
- [R55 — x-shop #41][R55]; [R56 — x-shop #55][R56]; [R57 — x-shop #44][R57].
- [R58 — X-Scanner #86][R58]; [R59 — X-Scanner #87][R59]; [R60 — X-Scanner #88][R60].
- [R61 — log OSV ngày 24/11][R61]; [R62 — log Gradle ngày 24/11][R62]; [R63 — X-Templates #953 đã merge][R63].
- [R64 — requirements E2E của starter][R64]; [R65 — evaluator merge hiện hữu][R65]; [R66 — metadata repository khung][R66].
- [S46 — GitHub: Dependabot options][S46]; [S47 — security updates][S47]; [S48 — Dependabot token/secrets trên Actions][S48].
- [S49 — dependabot/fetch-metadata và verification][S49]; [S50 — required status checks][S50].
- [S51 — discovery của github-actions updater][S51]; [S52 — discovery của pip updater][S52]; [S53 — bảo mật và policy pull_request_target][S53].

[R1]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/AGENTS.md "X-Templates — AGENTS và quy tắc vận hành"
[R2]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/xt.yaml "X-Templates — xt.yaml"
[R3]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/00-method/lifecycle.md "Lifecycle G0–G8"
[R4]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/13-ai-engineering/evaluation.md "AI evaluation rules"
[R5]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/00-method/eval-report-contract.md "Eval-report schema 1 và eval-evidence"
[R6]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/06-design-ux/accessibility.md "Accessibility rules"
[R7]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/07-frontend/frontend-testing.md "Frontend testing"
[R8]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/14-testing-quality/e2e-and-accessibility.md "E2E and accessibility"
[R9]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/04-standards/api-and-web-standards.md "API and web standards"
[R10]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/06-design-ux/motion-and-visual-quality.md "Motion and visual quality"
[R11]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/templates/ui-gates/verify-render.mjs "Generic UI verify-render"
[R12]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/templates/packs/web-api-ts/README.md "web-api-ts — README, baseline và giới hạn"
[R13]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/templates/packs/web-api-ts/starter/test/contract.test.ts "web-api-ts — contract smoke test"
[R14]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/framework/templates/packs/web-api-ts/starter/src/notes-ui/app.js "web-api-ts — notes UI implementation"
[R15]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/autopilot/PLAN-optimize-2026-11-29.md "PLAN optimize 29/11/2026"
[R16]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/autopilot/PLAN-uacm-2026-11-29.md "PLAN UACM 29/11/2026"
[R17]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/autopilot/PLAN-aef-2026-11-29.md "PLAN AEF 29/11/2026"
[R18]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/specs/SPEC-slice-ledger.md "SPEC-slice-ledger v1.1"
[R19]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/autopilot/DECISIONS.md "DECISIONS, gồm D-610 và D-628"
[R20]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/docs/autopilot/PLAN-eval-ceiling-2026-11-29.md "PLAN eval-ceiling"
[R21]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/research/2026-11-26-unified-upgrade-plan.md "Unified upgrade plan — Revision 4"
[R22]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/VERSION "VERSION tại snapshot"
[R23]: https://github.com/www-donghanhcungban-org/X-Templates/blob/916a8d12fc674b2e54cd2f9a162e22b20e90f42d/PROGRESS.md "PROGRESS tại snapshot"
[R24]: https://github.com/www-donghanhcungban-org/X-Templates/releases/tag/v3.38.0 "GitHub Release v3.38.0"
[R25]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/METHOD.md "stored — METHOD"
[R26]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/FACTORY.md "stored — FACTORY"
[R27]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/data/xt-handoff.json "stored — 163 handoff records"
[R28]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/X-TEMPLATES.md "stored — X-TEMPLATES integration guide"
[R29]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/29-software-architecture-api-contracts/README.md "stored — Software architecture/API contracts"
[R30]: https://github.com/www-donghanhcungban-org/stored/blob/85682280e11f4e3dbc6e07bd0a094dfa018956fe/30-software-testing-quality/README.md "stored — Software testing/quality"
[S1]: https://www.iso.org/standard/78176.html "ISO/IEC 25010:2023 — product quality model"
[S2]: https://www.iso.org/standard/78177.html "ISO/IEC 25019:2023 — quality-in-use model"
[S3]: https://www.iso.org/standard/80655.html "ISO/IEC 25059:2023 — AI quality model"
[S3b]: https://committee.iso.org/standard/88234.html "ISO/IEC FDIS 25059 — bản kế tiếp đang xây dựng"
[S4]: https://csrc.nist.gov/Projects/ssdf/publications "NIST SSDF publications — trạng thái Final/Draft"
[S5]: https://www.nist.gov/itl/ai-risk-management-framework "NIST AI Risk Management Framework"
[S6]: https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence "NIST AI 600-1 — Generative AI Profile"
[S7]: https://www.w3.org/TR/WCAG22/ "W3C WCAG 2.2"
[S8]: https://www.w3.org/WAI/test-evaluate/ "WAI — Evaluating Web Accessibility"
[S9]: https://www.w3.org/WAI/WCAG22/Understanding/consistent-help.html "WCAG 2.2 Understanding — Consistent Help"
[S10]: https://www.w3.org/WAI/WCAG22/Understanding/captions-prerecorded.html "WCAG 2.2 Understanding — Captions Prerecorded"
[S11]: https://www.w3.org/WAI/WCAG22/Understanding/reflow.html "WCAG 2.2 Understanding — Reflow"
[S12]: https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html "WCAG 2.2 Understanding — Target Size Minimum"
[S13]: https://www.designtokens.org/tr/2025.10/ "Design Tokens Community Group — 2025.10"
[S14]: https://owasp.org/projects/ASVS "OWASP ASVS — bản ổn định 5.0.0"
[S15]: https://raw.githubusercontent.com/OWASP/ASVS/v5.0.0/5.0/en/0x17-V8-Authorization.md "OWASP ASVS 5.0.0 — V8 Authorization"
[S16]: https://github.com/OWASP/AISVS/releases/tag/v1.01 "OWASP AISVS — release 1.01"
[S17]: https://spec.openapis.org/oas/v3.2.1.html "OpenAPI Specification 3.2.1"
[S18]: https://www.rfc-editor.org/rfc/rfc9457.html "RFC 9457 — Problem Details for HTTP APIs"
[S19]: https://www.rfc-editor.org/rfc/rfc9700.html "RFC 9700 — Best Current Practice for OAuth 2.0 Security"
[S20]: https://docs.stripe.com/events/manage-webhook-endpoints#signature-errors "Stripe — webhook signature verification/raw body"
[S21]: https://www.postgresql.org/docs/17/transaction-iso.html "PostgreSQL 17 — Transaction Isolation"
[S22]: https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html "AWS — Transactional outbox pattern"
[S23]: https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/ "AWS Builders’ Library — Making retries safe with idempotent APIs"
[S24]: https://docs.gitlab.com/development/database/avoiding_downtime_in_migrations/ "GitLab — Avoiding downtime in migrations"
[S25]: https://web.dev/articles/defining-core-web-vitals-thresholds "web.dev — Defining Core Web Vitals thresholds"
[S26]: https://design-system.service.gov.uk/community/contribution-criteria/ "GOV.UK Design System — Contribution criteria"
[S27]: https://www.anthropic.com/research/demystifying-evals-for-ai-agents "Anthropic — Demystifying evals for AI agents, 09/01/2026"
[S28]: https://arxiv.org/html/2406.12045v1 "τ-bench — task outcome and pass^k, 2024"
[S29]: https://arxiv.org/abs/2306.05685v4 "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena, v4"
[S30]: https://github.com/Jackwwj619/UXBench "UXBench — Measuring the Actionability of LLM-Generated UX Critiques"
[S31]: https://openai.com/index/separating-signal-from-noise-coding-evaluations/ "OpenAI — Separating signal from noise in coding evaluations, 08/07/2026"
[S32]: https://metr.org/blog/2025-06-05-recent-reward-hacking/ "METR — Recent Frontier Models Are Reward Hacking, 05/06/2025"
[S33]: https://arxiv.org/abs/2406.13352v3 "AgentDojo — prompt injection attacks and defenses, v3"
[S34]: https://slsa.dev/spec/v1.2/verifying-artifacts "SLSA 1.2 — Verifying artifacts"
[S35]: https://developers.openai.com/api/docs/guides/prompt-caching "OpenAI — Prompt caching, semantics/API-specific accounting"
[S36]: https://platform.claude.com/docs/en/build-with-claude/prompt-caching "Anthropic — Prompt caching, usage and TTL"
[S37]: https://developers.openai.com/api/docs/guides/compaction "OpenAI — Compaction"
[S38]: https://platform.claude.com/docs/en/build-with-claude/compaction "Anthropic — Compaction"
[S39]: https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool "Anthropic — Memory tool"
[S40]: https://docs.docker.com/build/cache/invalidation/ "Docker — Build cache invalidation"
[S41]: https://www.anthropic.com/research/effective-harnesses-for-long-running-agents "Anthropic — Effective harnesses for long-running agents"
[S42]: https://www.anthropic.com/research/effective-context-engineering-for-ai-agents "Anthropic — Effective context engineering for AI agents"
[S43]: https://opentelemetry.io/docs/specs/semconv/gen-ai/ "OpenTelemetry — trang GenAI đã chuyển nơi duy trì"
[S44]: https://genai.owasp.org/top-10-for-llm-applications-2026/ "OWASP — LLM Top 10 2026"
[S45]: https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/ "OWASP — Agentic Applications Top 10 2026"

[R31]: https://github.com/www-donghanhcungban-org/X-Templates/blob/f907c2db3f336782ed325b97c4792b65c2fed0ec/docs/autopilot/PLAN-optimize-2026-11-29.md "PLAN optimize tại base PR"
[R32]: https://github.com/www-donghanhcungban-org/X-Templates/blob/f907c2db3f336782ed325b97c4792b65c2fed0ec/research/2026-11-30-ci-evidence-identity-audit.md "Audit T-5217 tại base PR"

[R33]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/.github/dependabot.yml "Dependabot của khung"
[R34]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/xt.yaml "Policy merge của khung"
[R35]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/.github/workflows/pr-steward.yml "Steward hiện hữu"
[R36]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/scripts/xt_merge_queue.py "FIFO evaluator"
[R37]: https://github.com/www-donghanhcungban-org/X-Templates/rules/25128933 "Ruleset sống, đối soát 2026-11-30"
[R38]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/scripts/install.py "Installer và ownership"
[R39]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/framework/templates/dependabot.yml "Mẫu Dependabot của đích"
[R40]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/.github/workflows/pack-web-api.yml "Pack acceptance workflow"
[R41]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/.github/workflows/dep-audit.yml "Dependency audit workflow"
[R42]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/framework/01-baseline/dependencies.md "Baseline dependency policy"
[R43]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/docs/ops/registry.json "Registry dự án đích"
[R44]: https://github.com/www-donghanhcungban-org/hotel-manager/blob/f6f6640708372917a9c459d222e8f1847025cd48/.github/dependabot.yml "hotel-manager Dependabot"
[R45]: https://github.com/www-donghanhcungban-org/hotel-manager/blob/f6f6640708372917a9c459d222e8f1847025cd48/.github/workflows/pr-policy.yml "hotel-manager bot-skip và kiểm bất biến"
[R46]: https://github.com/www-donghanhcungban-org/hotel-manager/blob/f6f6640708372917a9c459d222e8f1847025cd48/.github/requirements-zizmor.txt "hotel-manager requirements-zizmor"
[R47]: https://github.com/www-donghanhcungban-org/X-Company/blob/90b78d331886d318e4e5bdc307cf0af8ae389dd4/.github/dependabot.yml "X-Company Dependabot"
[R48]: https://github.com/www-donghanhcungban-org/X-Company/blob/90b78d331886d318e4e5bdc307cf0af8ae389dd4/.xtemplates/VERSION "X-Company core version"
[R49]: https://github.com/www-donghanhcungban-org/x-shop/blob/be710a2f3f6f19abafcdc1719ffe23db7655d4f6/.github/dependabot.yml "x-shop Dependabot và workspace"
[R50]: https://github.com/www-donghanhcungban-org/x-shop/blob/be710a2f3f6f19abafcdc1719ffe23db7655d4f6/scripts/check-dependabot.mjs "x-shop checker"
[R51]: https://github.com/www-donghanhcungban-org/X-Scanner/blob/867ce13f2265c4e376115ef67c35d894a906c612/.github/dependabot.yml "X-Scanner Dependabot"
[R52]: https://github.com/www-donghanhcungban-org/X-Scanner/blob/867ce13f2265c4e376115ef67c35d894a906c612/xt.yaml "X-Scanner policy L1"
[R53]: https://github.com/www-donghanhcungban-org/X-Scanner/blob/867ce13f2265c4e376115ef67c35d894a906c612/docs/ops/dependency-updates.md "X-Scanner runbook dependency"
[R54]: https://github.com/www-donghanhcungban-org/X-Scanner/blob/867ce13f2265c4e376115ef67c35d894a906c612/scripts/requirements-ci.txt "X-Scanner requirements CI"
[R55]: https://github.com/www-donghanhcungban-org/x-shop/pull/41 "x-shop PR 41"
[R56]: https://github.com/www-donghanhcungban-org/x-shop/pull/55 "x-shop PR 55"
[R57]: https://github.com/www-donghanhcungban-org/x-shop/pull/44 "x-shop PR 44"
[R58]: https://github.com/www-donghanhcungban-org/X-Scanner/pull/86 "X-Scanner PR 86"
[R59]: https://github.com/www-donghanhcungban-org/X-Scanner/pull/87 "X-Scanner PR 87"
[R60]: https://github.com/www-donghanhcungban-org/X-Scanner/pull/88 "X-Scanner PR 88"
[R61]: https://github.com/www-donghanhcungban-org/X-Scanner/actions/runs/45339074399/job/138258070591 "Log OSV ngày 2026-11-24"
[R62]: https://github.com/www-donghanhcungban-org/X-Scanner/actions/runs/45339223206/job/138258551803 "Log Gradle ngày 2026-11-24"
[R63]: https://github.com/www-donghanhcungban-org/X-Templates/pull/953 "X-Templates PR 953"
[R64]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/framework/templates/packs/web-api-ts/starter/tests_e2e/requirements.txt "Requirements E2E của starter"
[R65]: https://github.com/www-donghanhcungban-org/X-Templates/blob/4e74f702b463ab280807a94b6b083e672c7c0435/scripts/xt.py "Evaluator merge hiện hữu"
[R66]: https://api.github.com/repos/www-donghanhcungban-org/X-Templates "Repository metadata, đối soát 2026-11-30"
[S46]: https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference "GitHub Dependabot options"
[S47]: https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-security-updates "GitHub Dependabot security updates"
[S48]: https://docs.github.com/en/code-security/reference/supply-chain-security/troubleshoot-dependabot/dependabot-on-actions "GitHub Dependabot token và secrets"
[S49]: https://github.com/dependabot/fetch-metadata "Dependabot metadata và verification"
[S50]: https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks "GitHub required status checks"
[S51]: https://github.com/dependabot/dependabot-core/blob/main/github_actions/lib/dependabot/github_actions/file_fetcher.rb "Source discovery của GitHub Actions updater, đọc 2026-11-30"
[S52]: https://github.com/dependabot/dependabot-core/blob/main/python/lib/dependabot/python/shared_file_fetcher.rb "Source discovery của pip updater, đọc 2026-11-30"
[S53]: https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target "GitHub pull_request_target security và event policy"
