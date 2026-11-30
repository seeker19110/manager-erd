# Nghiên cứu tối ưu review và reviewer-alt — 2026-11-30

> Trạng thái: đề xuất nghiên cứu, chưa triển khai các thay đổi điều phối hoặc chính sách review.
> Các mô tả “hiện tại” trong báo cáo nói về snapshot khảo sát; đối chiếu với base đóng gói được ghi riêng bên dưới.

- Ngày khảo sát: **2026-11-30**, giờ Việt Nam (UTC+7).
- Snapshot phân tích: [`64ed03c924a0e3172a49d642bbbe7077c3f4db9e`](https://github.com/www-donghanhcungban-org/X-Templates/commit/64ed03c924a0e3172a49d642bbbe7077c3f4db9e).
- Base đóng gói tài liệu: [`69698a2a247cae1b416bc2f566134305fea7f796`](https://github.com/www-donghanhcungban-org/X-Templates/commit/69698a2a247cae1b416bc2f566134305fea7f796).
- Bằng chứng kèm theo: [mẫu 30 PR](evidence/2026-11-30-review-optimization/pr-census-30.json), [probe hành vi chỉ đọc](evidence/2026-11-30-review-optimization/runtime-probe.py), [kết quả probe tại snapshot](evidence/2026-11-30-review-optimization/runtime-probe-baseline.json).

X-Templates có thể giảm thêm chi phí review chủ yếu bằng cách **ngăn gọi trùng, chỉ rà phần nghĩa vụ còn thiếu và dùng kiểm máy cho thay đổi cơ học**. Cấu hình hiện tại đã cho phép phần lớn PR đi qua khi các cổng phù hợp đạt; việc tắt thêm review trên diện rộng không phải hướng có lợi nhất.

Phạm vi đối chiếu là repository **www-donghanhcungban-org/X-Templates**, commit **64ed03c924a0e3172a49d642bbbe7077c3f4db9e**. Khảo sát gồm mã quyết định merge và review, skill điều phối, workflow, các ADR liên quan, 30 PR đã merge từ #937 đến #966 và 103 test hồi quy có sẵn. Các mục triển khai bên dưới là thiết kế đề xuất từ kết quả này.

## Đối chiếu với base đóng gói

Sau snapshot nghiên cứu, [PR #967](https://github.com/www-donghanhcungban-org/X-Templates/pull/967) đã merge thành `69698a2a247cae1b416bc2f566134305fea7f796`. Commit này bổ sung sổ phiên tài nguyên, epoch và giữ lease CPU tới khi hết tiến trình hậu duệ trong T-5239; cập nhật runtime CPU, phần đóng gói và test tương ứng. Danh sách typecheck trong `xt.yaml` thêm `scripts/xt_resource_registry.py`. [Diff hai mốc](https://github.com/www-donghanhcungban-org/X-Templates/compare/64ed03c924a0e3172a49d642bbbe7077c3f4db9e...69698a2a247cae1b416bc2f566134305fea7f796), [registry tại base đóng gói](https://github.com/www-donghanhcungban-org/X-Templates/blob/69698a2a247cae1b416bc2f566134305fea7f796/scripts/xt_resource_registry.py).

Các file quyết định review (`scripts/xt.py`), skill reviewer, workflow review và ADR được viện dẫn ở đây không đổi giữa hai mốc. Vì vậy, các điểm gọi dư và ranh giới bằng chứng được phân tích vẫn áp dụng ở base đóng gói. Phần CPU/RAM phải được đọc cùng tiến độ T-5239 mới này: triển khai sau cần dùng lại registry hiện hữu; lease CPU cục bộ chưa thay thế hợp đồng chống gọi review trùng giữa local và workflow.

Mẫu 30 PR và số đo test vẫn thuộc snapshot `64ed03c`; PR #967 là đối chiếu bổ sung, không được cộng vào mẫu cũ. Các permalink trong phần nghiên cứu giữ nguyên SHA nguồn để có thể tái kiểm tra. Kết quả cổng của PR tài liệu được ghi tại PR và CI riêng, không dùng thay cho số đo nghiên cứu.

## Kết luận và thứ tự ưu tiên

Nên triển khai theo thứ tự sau:

1. Đồng bộ hướng dẫn với quyết định máy và kiểm tuyến reviewer trước khi gọi.
2. Hợp nhất kế hoạch audit cuối pha và trả nợ review, trừ phần đã có bằng chứng hợp lệ.
3. Chia việc theo module hoặc hành vi để một reviewer đọc một vùng mã và áp nhiều tiêu chí; gom xác minh finding theo nguyên nhân.
4. Thu hẹp trigger sai và kiểm bằng máy những thay đổi chỉ mở rộng phạm vi kiểm, trước hết là thêm target mypy vào xt.yaml.
5. Chống hai phiên khởi chạy cùng một nghĩa vụ review, rồi mới mở rộng khả năng dùng lại bằng chứng qua thay đổi cơ học.
6. Bổ sung số đo toàn chuỗi để xác nhận lợi ích và chất lượng trước khi mở rộng.

Reviewer-alt là tuyến reviewer phù hợp với tác giả, không phải lượt thứ hai mặc định. Hai vai trong harness Claude Code hiện dùng cùng bậc, effort high, trần 120 lượt và cùng checklist; bản sinh Codex chưa có ánh xạ trần lượt tương đương đã được xác nhận. Việc đổi tên vai không tự giảm chi phí; lợi ích đến từ việc chọn đúng một vai cho đúng nghĩa vụ. [Nguồn cấu hình reviewer](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/agents/reviewer.md#L1-L20), [reviewer-alt](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/agents/reviewer-alt.md#L1-L14), [ADR-0110](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/adr/0110-reviewer-effort-ceiling-and-routing.md).

## Hiện trạng đã tối ưu sẵn

| Cơ chế | Hành vi hiện tại | Hệ quả cho đợt tối ưu |
|---|---|---|
| merge_review optional | Không đặt cổng review cho PR ngoài các phạm vi được bảo vệ riêng | Không ghi việc bật optional thành cải tiến mới |
| delivery_phase harden | Repo khung được vận hành như production | Giữ nhịp này khi tối ưu |
| REVIEW_ROUNDS bằng 1 | Một review có kết luận cho PR thông thường; đỏ sửa kèm test, cam và xanh ghi nợ theo máy | Không đề xuất giảm từ hai vòng xuống một |
| Review delta | pr next đã hướng dẫn rà từ head đã review đến head mới | Làm rõ và thực thi phạm vi này, không xây lại |
| Đăng kết quả có khử trùng | Cùng head, kết luận và cấu hình cuối không ghi hoặc đăng lại | Khoảng trống là chống khởi chạy trùng trước khi có kết quả |
| Mang review qua cập nhật base sạch | Đã kiểm chuỗi merge cập nhật nhánh, tập file và blob; có giới hạn | Không thay bằng kiểm hash đơn giản |
| Review PR đã merge phủ nợ release | reviewed_debt đã trừ phạm vi được các review hợp lệ phủ | Nối planner và skill tới kết quả hiện hữu |
| Workflow review theo yêu cầu | pr-review chỉ có workflow_dispatch, bỏ draft và fork, có concurrency theo PR | Không tính lợi ích giả từ việc tắt synchronize |
| Trần reviewer high | Đã có kiểm cấu hình và từ chối clean vượt trần | Ưu tiên giảm công việc trước khi cân nhắc hạ năng lực |

Nguồn: [xt.yaml](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/xt.yaml#L44-L69), [review một lần](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L17271-L17278), [delta và scope](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L17437-L17481), [khử trùng khi ghi](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L18416-L18460), [review trả nợ](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L14580-L14633), [workflow](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.github/workflows/pr-review.yml#L18-L37).

Có một giới hạn cần hiểu đúng: optional hiện cho phép cả auth, payment hoặc migration đi qua nếu không chạm lớp immediate hoặc acceptance được bảo vệ và các điều kiện merge khác đạt. Hàm optional_review_decision còn bỏ ảnh hưởng của reviewDecision trong nhánh này. Vì vậy, nếu bổ sung luật “mọi lỗi đỏ đã biết đều chặn merge” hoặc “mọi thay đổi auth đều phải review”, đó là **siết chính sách**, không phải mô tả hành vi hiện tại. Việc thống nhất nội dung hướng dẫn phải thể hiện rõ sự khác biệt này. [Mã quyết định](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L13014-L13069), [ADR-0079](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/adr/0079-green-check-merge.md).

## Khảo sát 30 PR đã merge

Mẫu cố định gồm PR #937 đến #966, chọn 30 PR đã merge từ 50 PR đóng gần nhất được API sắp theo thời điểm cập nhật, rồi sắp theo thời điểm merge. [Dữ liệu khảo sát](evidence/2026-11-30-review-optimization/pr-census-30.json) giữ truy vấn nguồn, mốc thu thập, file đổi, marker đã lược bỏ nội dung comment và các giới hạn diễn giải. Đọc danh sách file, comment cuộc thảo luận và native reviews của từng PR, tổng cộng 90 endpoint; các danh sách đều dưới giới hạn 100 phần tử của trang đã đọc. Thời điểm kết thúc thu thập là 23 giờ 01 phút 43 giây ngày 30 tháng 11 năm 2026 theo giờ Việt Nam.

| Chỉ số quan sát | Kết quả |
|---|---|
| PR trong mẫu | 30 |
| PR có marker xt-review | 3 |
| Tổng marker | 3, đều mang verdict clean |
| PR có marker | #952, #956, #964 |
| PR không có marker | 27 |
| PR có nhiều marker hoặc nhiều head được đánh dấu | 0 |
| Native review submissions | 0 |
| PR chạm immediate paths theo classifier đường dẫn hiện tại | #952, #956, #964 |
| PR chỉ có file được classifier coi là tài liệu | 13 |
| PR có danh sách file rỗng | #961 |

Marker là bằng chứng quan sát được trên GitHub, **không phải số lần gọi mô hình**. Một marker có thể gộp nhiều reviewer; một phiên không kết luận hoặc audit local có thể không tạo marker. Phân loại đường dẫn dùng mã ở commit khảo sát, không phải phát lại toàn bộ quyền, CI và chính sách lịch sử tại thời điểm từng PR merge.

Mẫu này chưa cho thấy review lặp trên GitHub là chi phí lớn đang diễn ra ở mọi PR. Nó hướng điều tra tiếp theo vào audit cuối pha, lời gọi local và những lần đọc lại cùng ngữ cảnh.

### Hai trigger cụ thể từ xt.yaml

Trong phần thay đổi `xt.yaml`, [PR #956](https://github.com/www-donghanhcungban-org/X-Templates/pull/956/files) chỉ thêm `scripts/xt_slice.py` vào dòng typecheck; [PR #964](https://github.com/www-donghanhcungban-org/X-Templates/pull/964/files) chỉ thêm `scripts/xt_resource_policy.py`. Hai PR còn chứa mã triển khai và test, nên không thể gọi toàn PR là thay đổi cơ học.

Hai trong ba PR có marker trong mẫu có tín hiệu immediate từ việc mở rộng danh sách kiểm kiểu này. Đó là cơ hội giảm phạm vi rà cấu hình hoặc nghiên cứu miễn review riêng cho phép biến đổi đã được chứng minh. Không được suy ra hai review đó vô ích hoặc dự án có thể giảm hai phần ba tổng chi phí.

PR #964 có marker clean nhưng sau đó xuất hiện AUD-HAR-630 đến 633, được sửa ở [PR #966](https://github.com/www-donghanhcungban-org/X-Templates/pull/966). Điều này cho thấy cần đo cả lỗi lọt và công sửa sau merge. [Sổ audit](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/ops/AUDIT-STATUS.md#L1337-L1340).

## Các điểm gọi review có thể cắt

### Thống nhất quyết định trong skill

Skill complete hiện vừa nói “không gọi reviewer ở nhịp này, trừ khi pr next yêu cầu” vừa yêu cầu rà diff của bản sửa trước merge và giới hạn một lượt rà lại mỗi PR sửa. Câu sau có thể được hiểu như một trigger bổ sung cho mọi PR sửa. Bảng topology còn mô tả phiên chính viết rồi reviewer-alt rà trước PR, trong khi harden lại dồn về signoff. [Complete bước 4](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/skills/complete/SKILL.md#L24-L30), [bảng topology](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/framework/11-autonomous-loop/orchestration-and-subagents.md#L44-L73).

Bảng quyết định của code-review.md vẫn có câu luôn cần người review ở vùng nhạy cảm, trong khi phần checklist giải thích optional và auto. Nên đặt các yêu cầu nâng cao vào đúng điều kiện quy mô hoặc policy của dự án; các lời gọi agent phải theo một kết quả máy duy nhất. [Code review](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/framework/10-workflow/code-review.md#L28-L57).

Cách sửa đề xuất:

- Mỗi trigger ghi rõ nghĩa vụ mà nó phục vụ: review PR, audit nhóm, trả nợ release hay xác minh finding.
- Khi pr next không đòi review PR, không tự sinh thêm một lượt từ câu văn phụ.
- Khi người dùng chủ động yêu cầu review, vẫn thực hiện; ghi đó là yêu cầu riêng thay vì giả thành nghĩa vụ merge.
- Một kết quả hợp lệ ở cùng phạm vi được gắn với các nghĩa vụ mà nó thực sự đáp ứng, tránh gọi lại chỉ vì đổi tên bước.
- Gương .agents và .codex sinh từ nguồn chuẩn, có kiểm parity; không sửa mỗi bản theo một cách.

### Kiểm tuyến trước khi gọi

Theo ADR-0110, tác giả ở tầng thấp hơn có thể được reviewer hiện tại xác nhận clean; executor-deep ở medium dùng reviewer-alt ở high. Khi người viết cùng họ ở high trở lên hoặc bậc cao nhất, reviewer hiện tại không đủ điều kiện nhận clean theo chính sách đã chốt. Chạy thêm cùng tuyến chỉ tạo INCONCLUSIVE. INCONCLUSIVE không tiêu thụ trần một review có kết luận nên có thể tạo chu kỳ tốn kém. [ADR-0110](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/adr/0110-reviewer-effort-ceiling-and-routing.md#L13-L35), [trần review](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L17271-L17278).

Trước khi viết mã bắt buộc review, kiểm tuyến tác giả và reviewer thực tế. Trước khi gọi, kiểm lại provenance, effort bị ghi đè, diff đầy đủ, SPEC, phạm vi và bằng chứng. Nếu cấu hình không thể mở cổng, dừng tuyến tự động đó và đổi kế hoạch phù hợp. Giữ nguyên danh tính tác giả; không chuyển lời khai sang agent khác hoặc viết lại hình thức để vượt kiểm.

Một lượt chỉ để tìm lỗi vẫn có thể hữu ích dù không thể clean, nhưng phải có mục đích và ngân sách riêng. Không đưa nó vào vòng retry mở cổng. Trần 120 là mức tối đa của một lần chạy, không phải số lượt chắc chắn tiêu thụ; hạ trần mù quáng có thể tăng đọc lại và INCONCLUSIVE.

## Giảm đọc trùng ở audit cuối pha

### Một kế hoạch cho audit và nợ review

Complete bước 5 hiện gọi audit delta rồi reviewer-alt rà review debt trên diff tích lũy. Trong khi đó reviewed_debt đã biết dùng review hợp lệ của PR đã merge để phủ nợ. Nên tính phạm vi còn thiếu trước khi giao việc và tính lại sau audit, thay vì luôn gọi bước thứ hai. [Complete](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/skills/complete/SKILL.md#L27-L31), [ADR-0057](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/adr/0057-merged-review-covers-release-debt.md#L23-L42).

Mỗi lần rà có một bảng phạm vi: module hoặc hành vi, revision, tiêu chí audit, nghĩa vụ review, bằng chứng và phần chưa kiểm. Một lượt độc lập được ghi nhận cho cả audit và review debt khi nó đáp ứng đủ hai hợp đồng. Một review diff sạch không tự thay được audit hệ thống, vận hành, blueprint, quyền và tích hợp giữa nhiều PR.

Các module mới cùng được ghép có thể tạo lỗi dù từng PR đã được review. Planner phải giữ một lượt kiểm hẹp cho đường nối giữa chúng, thay vì bỏ hết tích hợp hoặc cho mọi reviewer đọc lại toàn bộ.

### Chia audit theo vùng mã

Skill audit gợi ý ba cụm nhóm SEC/CFG/DEP/CI, ARCH/CODE/TEST/PERF và DOC/HAR/XFEAT. Một file nguồn lại có thể đồng thời thuộc ARCH, SEC, CODE và XFEAT. Cách chia theo tên nhóm dễ khiến nhiều agent đọc cùng file. [Audit skill](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/skills/audit/SKILL.md#L26-L42), [ánh xạ nhóm](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/framework/00-method/audit.md#L70-L94).

Nên giao một owner cho một module hoặc hành vi. Owner áp các tiêu chí phù hợp trong một lần đọc. Bảng coverage vẫn thể hiện đủ các nhóm áp dụng; phần thiếu hoặc N/A có lý do kiểm được. Chỉ thêm chuyên gia khi có câu hỏi rủi ro cụ thể hoặc thiếu năng lực.

Ví dụ một thay đổi quản lý lease có thể được một reviewer kiểm đồng thời logic cấp phát, race, cleanup, test và cấu hình. Một lượt tích hợp riêng chỉ cần xét việc runner sử dụng lease, thay vì lặp toàn bộ nội dung module.

### Gộp xác minh finding

Nhánh Workflow của audit ghi mỗi finding đỏ hoặc cam một agent xác minh; nhánh subagent thường đã cho gửi danh sách tới một reviewer khác. Chuẩn hóa theo cách gửi danh sách có kiểm soát giúp giảm số phiên nạp cùng ngữ cảnh. [Hai nhánh hiện tại](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.claude/skills/audit/SKILL.md#L35-L42).

Gộp theo nguyên nhân và môi trường tái hiện, không chỉ theo mức độ hoặc số dòng. Mỗi finding vẫn có kết luận riêng, input, kết quả, revision và bằng chứng. Verifier phải khác finder; chỉ nhận claim và dữ liệu cần kiểm, không nhận lập luận tự bảo vệ.

Nếu có 12 finding thuộc ba nguyên nhân độc lập và mỗi nhóm đủ gọn, ba phiên verifier có thể thay 12 phiên. Đây là ví dụ về số phiên, không phải dự báo giảm 75 phần trăm token: cả 12 finding vẫn phải được kiểm đầy đủ.

## Thay review cơ học bằng kiểm máy

### Sửa cách khớp đường dẫn

immediate_effect_paths hiện dùng startswith cho cả tên file chính xác và thư mục. Probe chỉ đọc xác nhận xt.yaml.backup và .claude/settings.json.example vẫn bị tính vào immediate; .github/workflows/readme.md cũng bị tính vì thuộc toàn bộ cây workflow. [Mã hiện tại](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L7237-L7267).

Sửa tên file bằng so khớp chính xác, thư mục bằng ranh giới dấu gạch chéo. Giữ kiểm tên cũ khi rename, chữ hoa thường, prefix dự án con và chính sách ở nhánh đích. Việc lọc file trong thư mục workflow chỉ được làm sau khi xác định nó không phải đầu vào được workflow sử dụng. Không miễn mọi file Markdown hoặc mọi thay đổi comment bằng biểu thức đơn giản.

Mẫu 30 PR không cho thấy các tên gần giống này đang tạo chi phí. Đây là sửa classifier có phạm vi nhỏ, còn lợi ích thực tế cần đo.

### Phép biến đổi chỉ thêm target typecheck

Một classifier hẹp có thể chứng minh dòng typecheck chỉ thêm file Python vào lệnh kiểm đã chốt:

- Lệnh, công cụ, phiên bản Python, cờ strict và mọi target cũ giữ nguyên.
- Chỉ thêm đường dẫn tương đối hợp lệ trong phạm vi cho phép; không option, shell expansion, symlink thoát phạm vi hoặc ký tự điều khiển.
- Không sửa khóa khác, không giảm assertion, không bỏ test và không thay cấu hình công cụ theo cách làm yếu kết quả.
- Classifier và grammar lấy từ nhánh đích, không dùng bản trong PR để tự miễn.
- Phân loại toàn bộ PR riêng; phần mã mới vẫn có nghĩa vụ kiểm và nợ audit tương ứng.
- Không phân tích chắc được thì giữ review hiện tại.

Bước đầu nên **thu hẹp review cấu hình** bằng bằng chứng này. Chỉ chuyển thành không cần LLM ở nghĩa vụ cấu hình sau khi ADR và test đối kháng đã chốt. Trong mẫu, phép biến đổi này liên quan hai trong ba PR có tín hiệu immediate; đó là cơ hội cụ thể, chưa phải mức tiết kiệm toàn hệ thống.

Không chuyển lệnh từ xt.yaml sang script không được bảo vệ để làm biến mất trigger. Nếu ổn định entrypoint, wrapper, manifest và tính đầy đủ của target vẫn phải thuộc contract bảo vệ.

### Gương sinh tự động và Dependabot

Với file gương, reviewer đọc nguồn có ý nghĩa; runner sinh lại và so toàn bộ đầu ra để chứng minh parity. Thay đổi gương không khớp nguồn vẫn phải được xét. Không dùng hash của riêng đầu ra để bỏ qua mã generator.

Với action được Dependabot nâng, ADR-0095 đã cho phép review hẹp để đối chiếu SHA ghim với tag phát hành. Giữ loại kiểm này; không tự suy rằng mọi dependency patch hoặc minor đều an toàn. Công cụ build, parser, auth, mã thực thi lúc cài và thay đổi lockfile bất thường vẫn cần đánh giá theo phạm vi thực. [ADR-0095](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/adr/0095-immediate-effect-early-review.md#L29-L47).

Các lỗi lặp được chuyển thành rule hoặc regression test khi có ca dương và ca âm. WF-REVIEW-016 đã yêu cầu bài học lặp từ hai lần thành hàng rào mới; cần dùng kết quả đó để giảm checklist mà reviewer phải lặp, thay vì tiếp tục cộng thêm mục văn xuôi. [Quy tắc hiện có](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/framework/10-workflow/code-review.md#L52-L58).

## Dùng lại bằng chứng và chống hai phiên rà cùng việc

### Phân biệt điều đã có với phần cần bổ sung

Runtime đã khử trùng khi đăng kết quả, đã có scope v2 và đã mang review qua chuỗi cập nhật base sạch. Phần còn thiếu là dự trữ một nghĩa vụ **trước khi** hai phiên cùng tiêu token, cùng với khả năng giải thích vì sao bằng chứng cũ còn hiệu lực. [Ghi review](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L18416-L18460), [chuỗi base](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L7731-L7757), [review gate](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L17671-L17689).

Khóa công việc cần ít nhất danh tính repository, PR hoặc pha, nhánh đích, base và head, phạm vi và phụ thuộc bị ảnh hưởng, phiên bản policy và rubric, contract nghiệm thu, cấu hình kiểm và loại nghĩa vụ. Khi thật sự cần hai ý kiến độc lập, hai nghĩa vụ có danh tính riêng; khử trùng không được gộp chúng thành một clean.

Cùng khóa đang chạy thì tái sử dụng trạng thái của công việc đó; hoàn tất hợp lệ thì dùng bằng chứng; head hoặc đầu vào thay đổi thì tính lại vùng ảnh hưởng. TTL chỉ thu hồi lease bị bỏ dở, không chứng minh review còn mới.

Bước đầu dùng khóa nguyên tử trong miền chạy đã có quyền điều phối: các phiên local dùng chung nơi giữ lease; workflow dùng concurrency và quyết định preflight. Muốn chống trùng xuyên local và cloud phải có nơi giữ lease nguyên tử chung. Kiểm comment rồi khởi chạy chưa đủ vì hai bên có thể cùng thấy chưa có comment.

### Không mở rộng scope v2 thành cache tổng quát

Scope v2 hiện băm đường dẫn, tên cũ, trạng thái và blob SHA. Nó chưa biểu diễn đầy đủ mode file, phụ thuộc ngoài diff, policy, rubric hoặc quyền tin cậy. Cùng head hiện được review_gate chấp nhận mà không so scope; test hiện hữu có chủ đích giữ hành vi này. Vì thế không dùng “hash giống nhau” làm điều kiện duy nhất cho reuse mới. [Scope](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/scripts/xt.py#L17454-L17481), [test phạm vi](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/tests/test_review_scope.py).

Khi thêm khả năng dùng lại qua sửa tài liệu hoặc gương cơ học, cần kiểm cả rename, deletion, mode, target/base, caller, cấu hình test, policy và trust identity. Bằng chứng chỉ còn hiệu lực cho phần máy chứng minh được. Ghi rõ reused thay vì giả một review clean mới.

### Chia sẻ dữ kiện thô

Đây là thiết kế cần nối với điều kiện mở phần context dùng chung: các lịch 11 và 12 của Revision 4 đã merge và có số chi phí thật từ T-5010/T-5011. Trước mốc đó chỉ đặc tả hoặc quan sát; không thay cơ chế context hay dispatch hiện hành.

Gói cung cấp cho reviewer nên chứa diff đầy đủ, blob được ghim, SPEC, đường caller cần đọc, manifest test và nguồn log. Reviewer vẫn được mở rộng đọc khi phát hiện tác động mới. Giữ context độc lập với lời biện hộ của tác giả; một bản tóm tắt nói “đã kiểm” không thay bằng chứng.

Kết quả lint hoặc full suite đã có có thể giúp reviewer khỏi tự chạy lại vì thói quen. Bỏ một Gate bắt buộc hoặc dùng lại test giữa các revision là thay đổi khác, cần receipt ràng buộc đúng snapshot, lệnh, môi trường và cấu hình. Đợt tối ưu này không được coi summary của executor là receipt.

Đối với API GitHub, có thể khử đọc lặp trong cùng một lần đánh giá và tính lười những dữ kiện bất biến. Repo đã có cache chuỗi base và quyền collaborator; không thêm cache khác cùng chức năng hoặc giữ CI và quyền cũ vô thời hạn. Lợi ích này tính riêng với token reviewer.

## Các cải tiến của workflow review

Workflow hiện chỉ chạy khi dispatch, có cờ bật, chặn draft, fork và PR đã đóng, concurrency theo PR, trần 40 turns và ngân sách 2 USD mỗi lần. Trong mẫu 100 Actions runs đã đọc không có pr-review; những thay đổi dưới đây chuẩn bị cho đường workflow, chưa được chứng minh là nút nghẽn hiện tại. [Workflow](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/.github/workflows/pr-review.yml#L18-L168).

| Khoảng hở | Cải tiến |
|---|---|
| Đi từ metadata và diff tới LLM mà chưa hỏi engine cần review hay không | Preflight dùng cùng quyết định với pr next, đọc review hợp lệ và ngân sách trước khi gọi |
| Dispatch lặp cùng head vẫn có thể tiêu tiền | Khử trùng theo nghĩa vụ và phạm vi trước khi spawn |
| cancel-in-progress có thể hủy lượt hữu ích do dispatch lại cùng head | Phân biệt yêu cầu trùng với head mới thay thế phạm vi cũ |
| Schema chỉ có clean và blocking | Thêm INCONCLUSIVE, phần đã rà, phần thiếu, lý do và chi phí |
| Workflow không truyền effort tường minh trong tuyến ghi kết quả | Kiểm cấu hình thực tế và tương thích tác giả trước khi gọi |
| Review hoàn tất nhưng không thể ghi clean do policy | Phát hiện ngay ở preflight, không đợi sau khi đã tiêu ngân sách |

GitHub concurrency điều phối các run cùng nhóm; nó không phải cache kết quả hoàn tất. Những required checks hiện có cần kết quả đúng commit và nguồn. Bỏ cả workflow bằng path filter có thể để check ở Pending, còn một job skipped có thể được coi là success; vì vậy đường tối ưu phải giữ một kết luận máy rõ ràng, không tạo cổng xanh do bỏ chạy. [GitHub concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [GitHub required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).

## Kiến trúc điều phối được đề xuất

Bổ sung một hàm lập kế hoạch thuần trong engine hiện hữu. Tên pr review-plan dưới đây là tên giao diện đề xuất, **chưa phải lệnh có sẵn**. pr next và merge eligibility vẫn là nơi quyết định điều kiện mở cổng.

| Trường đầu ra | Mục đích |
|---|---|
| policy_version, repository, target, base, head | Ghim bối cảnh quyết định |
| obligation, reason | Giải thích cần chứng minh điều gì và vì sao |
| disposition | not_needed, deferred, covered, run hoặc blocked |
| reviewer_route | reviewer hoặc reviewer-alt theo tác giả thực tế |
| scope_required, scope_covered, scope_missing | Chỉ giao phần cần đọc |
| evidence_ids, invalidation_reasons | Truy vết dùng lại hoặc lý do không dùng lại |
| eligibility | Chứng minh tuyến reviewer có thể được chấp nhận |
| budget, attempts, lease | Chống lặp và khởi chạy trùng |
| missing_inputs | Giải thích chưa thể kết luận |

Các skill review, autopilot, complete, audit và workflow đọc kế hoạch này. Planner không có quyền chuyển một nghĩa vụ bắt buộc thành không cần chỉ vì hết ngân sách hoặc không tìm được reviewer.

### Ma trận vận hành

| Tình huống | Lời gọi AI ở cửa PR | Phần cần giữ |
|---|---|---|
| PR ngoài phạm vi bảo vệ với optional | Không phát sinh reviewer tự động chỉ vì hoàn tất task | CI và các điều kiện hiện tại; nợ cuối pha theo contract |
| Phạm vi bắt buộc đã có bằng chứng hợp lệ | Không gọi lại | Kiểm hiệu lực bằng chứng và merge đúng head |
| Hook, workflow, ruleset, policy thay đổi hành vi | Một reviewer phù hợp khi máy yêu cầu | Độc lập, phạm vi thật và kết quả hợp lệ |
| Gói acceptance hoặc phạm vi đã khóa bị đổi | Theo nghĩa vụ bảo vệ của engine | Không tự xóa khóa trong PR để được miễn |
| Chỉ thêm target mypy theo phép biến đổi đã chứng minh | Bắt đầu bằng review hẹp; có thể bỏ riêng nghĩa vụ LLM cấu hình sau ADR | Mã mới và nghĩa vụ audit được phân loại riêng |
| Sau audit, review debt thực sự rỗng | Không gọi reviewer-alt thêm | Coverage đủ và đọc lại debt từ engine |
| Finding cùng nguyên nhân | Một verifier độc lập cho nhóm vừa đủ gọn | Kết luận riêng cho từng finding |
| Sai tuyến reviewer hoặc thiếu diff | Không gọi lặp cùng đầu vào | Ghi blocked hoặc INCONCLUSIVE đúng nghĩa, bổ sung đầu vào hoặc đổi chiến lược |
| Người dùng chủ động yêu cầu ý kiến thứ hai | Một nghĩa vụ độc lập mới | Không khử trùng nhầm thành cùng review |

Giữ PR nhỏ và gắn kết; gom lịch gọi và bằng chứng không có nghĩa gom toàn pha thành một PR lớn. Google Engineering Practices cũng coi một thay đổi tự chứa là đơn vị phù hợp; dòng thay đổi chỉ là tín hiệu, không thay phạm vi khái niệm. [Google Small CLs](https://google.github.io/eng-practices/review/developer/small-cls.html).

## Kế hoạch triển khai theo tám gói

Các gói dưới đây là đơn vị đề xuất của nghiên cứu, chưa phải T-ID đã đăng ký. Khi triển khai cần bổ sung vào kế hoạch có thẩm quyền, tạo ADR nối tiếp cho phần đổi hành vi và giữ các gate hiện hữu.

| Gói | Phạm vi chính | Kết quả nghiệm thu |
|---|---|---|
| 1 Đồng bộ chính sách | Complete, autopilot, review, code-review và bảng topology | Không còn câu tự tạo review ngoài nghĩa vụ; phân biệt optional, immediate, acceptance và yêu cầu riêng của người dùng |
| 2 Kế hoạch review chung | Module thuần và adapter vào pr next, review, complete | Cùng input tạo cùng nghĩa vụ, route và scope; không gọi reviewer khi already covered hoặc cấu hình chắc chắn không thể clean |
| 3 Audit và debt chung phạm vi | Coverage theo module và tiêu chí; batch xác minh | Audit đáp ứng đủ contract được dùng để trả debt; phần thiếu vẫn mở; mỗi finding có kết luận riêng |
| 4 Classifier cơ học | Exact file matching, chứng minh chỉ thêm target mypy, parity gương | Mọi ca không hiểu đều quay về review hiện hành; không tự miễn bằng policy trong PR |
| 5 Workflow | Preflight, INCONCLUSIVE, effort thực, dedup trước action | Dispatch trùng không gọi mô hình lại; thiếu bằng chứng không thành clean; vẫn ghi chi phí lượt không kết luận |
| 6 Lease và reuse có ràng buộc | Khóa trước spawn, provenance, invalidation, reuse delta | Hai worker cùng nghĩa vụ chỉ một công việc; head hoặc policy đổi không dùng nhầm kết quả; timeout không mở cổng |
| 7 Số đo và thử nghiệm | Mở rộng sổ lát, phân nhóm task, replay và quan sát | Đủ độ phủ chi phí, đếm được lỗi lọt, so cùng phạm vi và cùng cấu hình |
| 8 Phân phối | Nguồn skill, gương, installer, tài liệu, CHANGELOG và cắt bản | Các host nhận cùng semantics; rollback giữ findings và debt; đích thật theo điều kiện rollout đã có |

Gói 1 và phần quan sát của gói 7 có thể làm sớm. Gói 2 là nền cho 3, 5 và 6. Ngoại lệ giảm yêu cầu của gói 4 chỉ mở sau test và ADR. Gói 8 phụ thuộc kết quả đánh giá; không dùng một lần test xanh để đổi toàn bộ mặc định.

### Dùng lại các task đã có

- T-5009 đã nối thêm nguồn sự kiện; T-5010 và T-5011 là nền chi phí và tổng hợp, T-5215 đã định nghĩa đo theo cohort. Không xây một ledger cạnh tranh.
- T-5218 là baseline A đã chốt tám ca, gồm review khi base đổi; giữ nguyên tám ca và mẫu số. Nhóm 20 đến 30 thay đổi dành cho tối ưu review là mẫu bổ sung, dùng lại schema và sổ đo, không sửa ngầm baseline A.
- T-5072 đã có symbols và closure cho hằng, bí danh trong xt_guard_profile cùng context symbols. Dùng lại ở nơi phù hợp; đó chưa phải đồ thị phụ thuộc đầy đủ của toàn repo và không tự chứng minh mọi ảnh hưởng ngoài diff.
- T-5220 và T-5223 liên quan năng lực host và quan sát payload để cưỡng chế effort; không tự thêm khóa host chưa được hỗ trợ.
- T-5228 và T-5229 quản lý chi phí token cache, tránh cộng đúp input và cache.
- PLAN-resource đã có manager CPU/RAM và các task thực thi. Review subprocess dùng nền đó.
- D-610 hoãn mọi PR nâng repository đích, kể cả canary, tới khi quyết định này được thay đổi tường minh. Pilot trước ở repo khung hoặc fixture.

Schema và fingerprint của context cùng gói bàn giao dùng chung vẫn đang được hoãn theo Revision 4 cho đến khi các lịch 11 và 12 đã merge và T-5010/T-5011 có số đo chi phí thật. Có thể làm planner nghĩa vụ review và đồng bộ lời gọi trước; phần đóng gói ngữ cảnh dùng chung chỉ triển khai sau khi các điều kiện này đạt hoặc có quyết định mới thay điều kiện cũ.

Nguồn: [PLAN tối ưu có bằng chứng](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/autopilot/PLAN-optimize-2026-11-29.md), [PLAN UACM](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/autopilot/PLAN-uacm-2026-11-29.md), [PLAN tài nguyên](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/autopilot/PLAN-resource-2026-11-30.md).

Kế hoạch phase-gated ngày 27 tháng 10 đã nêu coverage manifest, fingerprint và chống lặp, nhưng chỉ mục 11 được duyệt; các phần hoãn không thể coi là tính năng đang chạy. Đợt này nên cập nhật đối chiếu vào nguồn đó, không sao chép toàn bộ backlog cũ thành “cải tiến mới”. [Trạng thái duyệt](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/specs/PLAN-phase-gated-review.md#L1-L6), [phạm vi đã triển khai và hoãn](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/specs/PLAN-phase-gated-review.md#L137-L156).

## Ma trận nghiệm thu

| Ca kiểm | Kết quả cần chứng minh |
|---|---|
| PR optional ngoài vùng bảo vệ | Không sinh review PR theo thói quen; các cổng và debt còn đúng |
| Hook hoặc policy thực sự đổi hành vi | Nghĩa vụ review vẫn tồn tại và route hợp lệ |
| Evidence hợp lệ tại đúng scope | Không gọi lại chỉ vì đổi bước điều phối |
| Complete chạy audit rồi trả debt | Tính lại phần thiếu; không rà toàn diff lần hai nếu đã được phủ đủ |
| Một audit thiếu một tiêu chí áp dụng | Không đánh dấu cả module hoặc cả pha đã xong |
| Findings cùng nguyên nhân | Batch nhưng mỗi finding vẫn có kết luận và bằng chứng |
| Finder và verifier trùng danh tính | Không coi là xác minh độc lập |
| Reviewer không thể clean theo luật hiện tại | Preflight phát hiện trước lời gọi mô hình |
| Diff bị cắt hoặc thiếu file | INCONCLUSIVE, không clean phần chưa đọc |
| Dispatch lặp cùng đầu vào | Không hủy rồi khởi động lại vô ích, không gọi hai model |
| Hai worker đua lấy lease | Chỉ một chủ hoạt động; ghi và thu hồi nguyên tử |
| Lease hết hạn | Chỉ thu hồi việc; không chuyển thành approved |
| Head, base hoặc nhánh đích đổi | Đánh giá lại phạm vi và bằng chứng bị ảnh hưởng |
| Trust identity hoặc policy đổi | Không dùng lại approval theo gốc tin cậy cũ |
| Rename, deletion, mode, symlink hoặc caller đổi | Không có cache hit giả vì diff text hoặc blob subset giống nhau |
| xt.yaml.backup | Không bị coi là xt.yaml chỉ do trùng tiền tố |
| Rename từ xt.yaml sang tên khác | Vẫn nhận ra đã thay file chính sách |
| Chỉ thêm target mypy hợp lệ | Chứng minh tập kiểm không giảm, phạm vi ngoài YAML xét riêng |
| Xóa target, đổi strict, thêm shell expansion | Không được miễn review cơ học |
| Gương khác kết quả generator | Không được miễn; nguồn và đầu ra phải khớp |
| Hết ngân sách còn blocker | Giữ trạng thái chưa đạt, không auto approve |
| Lỗi có từ trước ngoài diff | Ghi sổ đúng mức, không kéo toàn bộ vào PR hiện tại |
| Thiếu cost một lần chạy | Tổng đầy đủ là null kèm độ phủ, không gọi partial là total |
| Dấu v1 hoặc v2 cũ | Tương thích theo contract hiện hữu; không tự nâng mức tin cậy của dữ liệu cũ |

Các test cần đánh vào ranh giới nghĩa vụ, race và bằng chứng, không chỉ mô phỏng lại cấu trúc hàm mới. Các lượt thay đổi classifier, lease và reuse phải có fixture đối kháng trước khi chuyển từ quan sát sang thực thi.

## Đo mức tiết kiệm và chất lượng

Đơn vị so sánh là một task đã nghiệm thu, tính toàn bộ công để đạt kết quả đó. Công thức vận hành là tổng chi phí viết mã, gate, review PR, audit và verifier, cộng sửa lỗi và retry. Giảm riêng số reviewer nhưng làm tăng sửa lại hoặc thời gian chờ không được tính là tối ưu thành công.

| Nhóm số đo | Trường cần có |
|---|---|
| Lời gọi | reviewer, reviewer-alt, verifier; full, delta, focused, reused; lý do và scope |
| Thời gian | Chờ trong hàng, thời gian mô hình, test, CPU và thời gian hoàn tất task |
| Token | Input, output và cache theo semantics nhà cung cấp; bao gồm hủy và retry |
| Chi phí | Actual và estimated riêng, cost_id chống đúp, missing và unpriced rõ |
| Chất lượng | Finding xác minh được, trùng, bị bác, mở lại; lỗi sau merge gắn PR nguồn |
| Bằng chứng | Coverage từng nghĩa vụ, cache hit sai, stale verdict, invalidation reason |
| Năng lực | Route, cấu hình thực tế, nguyên nhân INCONCLUSIVE và số lần thử |

SPEC-slice-ledger đã quy định tính cả lượt đỏ, hủy, retry và review; thiếu cost một lượt thì tổng đầy đủ phải là null kèm độ phủ. Cần mở rộng nguồn đó thay vì ước tính từ số comment. [Hợp đồng cohort](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/specs/SPEC-slice-ledger.md#L74-L89).

Chỉ số escaped_after_merge hiện có khoảng hở đã ghi nhận: incident chưa có introduced_by và có sự kiện không được ghi ngoài vòng hoặc qua merge-watch. Cần sửa hoặc nối nguồn truy vết này trước khi dùng “0 lỗi lọt” để kết luận an toàn. [Giới hạn số đo](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/specs/SPEC-slice-ledger.md#L55-L73), [AUD-HAR-624 đến 628](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/ops/AUDIT-STATUS.md#L1331-L1335).

### Cách thử

1. Chạy planner ở chế độ chỉ quan sát trên lịch sử và fixture; chưa thay quyết định merge.
2. Đóng băng nhóm 20 đến 30 thay đổi có tài liệu thuần, CLI, hook, cấu hình, nhiều module, đổi base và review thiếu đầu vào. Đây là mẫu thăm dò, không đủ chứng minh tương đương thống kê về lỗi hiếm.
3. So các task tương đương, cùng source revision, toolchain và cấu hình review. Tách hiệu quả giảm số lần gọi với hiệu quả thay cách chia phạm vi.
4. Tính toàn bộ chi phí đến nghiệm thu và cửa sổ theo dõi lỗi theo contract hiện hữu. Không bỏ lượt hủy hoặc chi phí verifier khỏi mẫu.
5. Chỉ mở phần giảm review khi không có stale approval, mất nghĩa vụ, bỏ sót finding đã biết hoặc giảm gate. Một bypass thật phải dừng rollout phần đó và khôi phục hành vi cũ; giữ nguyên findings và bằng chứng.

### Có thể định lượng đến đâu

Đã biết: 3 trong 30 PR mẫu có marker review, không có marker lặp ở nhiều head trong mẫu. Chưa biết: tổng lượt reviewer local, tỷ trọng audit cuối pha, token, chi phí và thời gian thực của chúng.

Với một scope thực sự đang được đọc toàn bộ hai lần, hợp nhất đúng có thể bỏ một lần đọc. Với một cặp reviewer và alt chạy trùng cùng nghĩa vụ, chọn đúng một vai có thể giảm hai lời gọi thành một. Với hai PR thêm target mypy, classifier hẹp có thể giảm riêng tín hiệu review sớm từ cấu hình. Các kết quả điều kiện này không cộng thành phần trăm tiết kiệm toàn dự án.

Mục tiêu đo được nên là không còn lời gọi trùng cùng nghĩa vụ và revision, giảm tổng token cùng thời gian đến nghiệm thu, đồng thời giữ đầy đủ phạm vi kiểm và không tăng lỗi đã xác minh. Mốc giảm 50 phần trăm trong kế hoạch cũ chỉ là mục tiêu thử nghiệm, chưa phải kết quả của X-Templates. [Kế hoạch cũ](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/specs/PLAN-phase-gated-review.md#L114-L131).

## Kết nối với kế hoạch CPU và RAM

Snapshot khảo sát đã có lấy mẫu CPU ngoài khóa và đánh thức hàng chờ từ #962, hàm policy CPU/RAM thuần ở #964 và các sửa lỗi ở #966. Phần nối cấp phát động vào runtime và benchmark vẫn nằm trong các task sau của PLAN-resource. Không nên mô tả chúng như tất cả còn chưa làm hoặc tất cả đã hoạt động. [PLAN-resource](https://github.com/www-donghanhcungban-org/X-Templates/blob/64ed03c924a0e3172a49d642bbbe7077c3f4db9e/docs/autopilot/PLAN-resource-2026-11-30.md#L18-L33).

Reviewer chờ mô hình từ xa không cần giữ suất CPU dành cho build hoặc test. Khi chạy tái hiện, unit test, coverage hoặc benchmark, subprocess của reviewer cần đi qua manager hiện hữu và khai đúng chuỗi công việc. Với máy tối đa bốn CPU, tuần tự hóa phần nặng tại máy không đồng nghĩa bắt mọi thao tác chờ mạng chạy tuần tự. Với nhiều phiên trên máy lớn, mục tiêu là công bằng và thời gian hoàn tất tổng thể; giảm token review là một trục khác với cấp thêm CPU.

Ưu tiên thực tế là tránh hai reviewer cùng chạy một full gate ở cùng revision chỉ để đọc lại kết quả. Việc loại bỏ một lượt chạy bắt buộc chỉ được thực hiện khi có contract receipt chứng minh cùng snapshot, lệnh, môi trường và kết quả; không dùng lời khai “đã chạy” làm bằng chứng.

## Bằng chứng kiểm chứng trên snapshot khảo sát

Đã chạy trên Python 3.13 tại commit khảo sát:

- test_review_scope và test_immediate_effect_review: **30 test**, **0,952 giây**, **exit 0**.
- test_review_tiers, test_merge_review_source, test_reviewed_acceptance_scope và test_merge_target_binding: **73 test**, **6,644 giây**, **exit 0**.
- [Probe chỉ đọc](evidence/2026-11-30-review-optimization/runtime-probe.py) cho tám assertion về false positive đường dẫn, optional và ranh giới scope: **exit 0**.
- git status và git diff: cây mã nguồn sạch ở commit 64ed03c924a0e3172a49d642bbbe7077c3f4db9e trước khi đóng gói tài liệu nghiên cứu.

103 test xác nhận hành vi ở snapshot khảo sát được dùng làm cơ sở nghiên cứu. Chúng chưa xác nhận thiết kế planner, lease hoặc mức tiết kiệm đề xuất; các thay đổi đó có ma trận nghiệm thu riêng ở trên.

Lệnh tái hiện ở checkout của snapshot khảo sát (CPython từ 3.13):

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests:scripts python3.13 -m unittest test_review_scope test_immediate_effect_review
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests:scripts python3.13 -m unittest test_review_tiers test_merge_review_source test_reviewed_acceptance_scope test_merge_target_binding
python3.13 /path/to/runtime-probe.py /path/to/X-Templates-at-64ed03c
```

Hai dòng unittest chạy từ gốc checkout; dòng cuối dùng bản probe đính kèm và đường dẫn checkout tương ứng. [Kết quả probe đã lưu](evidence/2026-11-30-review-optimization/runtime-probe-baseline.json) ghi cả SHA thực tế và SHA nguồn kỳ vọng. Probe gọi hàm quyết định với đầu vào giả lập và thay thế đọc trong bộ nhớ; không gọi mạng, đăng review hay ghi trạng thái vận hành.

## Quyết định đề xuất

Giữ nền review optional, một vòng có kết luận, early review cho lớp cần bảo vệ và các cổng phát hành hiện có. Chọn **một nghĩa vụ rõ ràng, một phạm vi đủ, một reviewer phù hợp**, dùng lại phần đã chứng minh và gộp xác minh cùng nguyên nhân. Trọng tâm triển khai đầu tiên là điều phối và coverage cuối pha; classifier cơ học là bước tiếp theo có phạm vi hẹp.

Phương án này tạo cơ hội giảm nhiều công việc thừa mà vẫn cho phép nhìn rõ phần chưa kiểm, lỗi còn mở và lý do cần review. Nó không dựa vào việc hạ cấu hình reviewer, gộp diff vô hạn hoặc lấy hết ngân sách làm lý do tự thông qua.

## Phụ lục mẫu PR

| PR | File đổi | Marker xt-review | Đường dẫn immediate |
|---|---:|---|---|
| [#966](https://github.com/www-donghanhcungban-org/X-Templates/pull/966) | 6 | 0 | Không |
| [#965](https://github.com/www-donghanhcungban-org/X-Templates/pull/965) | 4 | 0 | Không |
| [#964](https://github.com/www-donghanhcungban-org/X-Templates/pull/964) | 6 | [clean](https://github.com/www-donghanhcungban-org/X-Templates/pull/964#issuecomment-7281025184) | xt.yaml |
| [#963](https://github.com/www-donghanhcungban-org/X-Templates/pull/963) | 1 | 0 | Không |
| [#962](https://github.com/www-donghanhcungban-org/X-Templates/pull/962) | 4 | 0 | Không |
| [#961](https://github.com/www-donghanhcungban-org/X-Templates/pull/961) | 0 | 0 | Không |
| [#960](https://github.com/www-donghanhcungban-org/X-Templates/pull/960) | 2 | 0 | Không |
| [#959](https://github.com/www-donghanhcungban-org/X-Templates/pull/959) | 3 | 0 | Không |
| [#958](https://github.com/www-donghanhcungban-org/X-Templates/pull/958) | 1 | 0 | Không |
| [#957](https://github.com/www-donghanhcungban-org/X-Templates/pull/957) | 9 | 0 | Không |
| [#956](https://github.com/www-donghanhcungban-org/X-Templates/pull/956) | 16 | [clean](https://github.com/www-donghanhcungban-org/X-Templates/pull/956#issuecomment-7269746535) | xt.yaml |
| [#955](https://github.com/www-donghanhcungban-org/X-Templates/pull/955) | 2 | 0 | Không |
| [#954](https://github.com/www-donghanhcungban-org/X-Templates/pull/954) | 1 | 0 | Không |
| [#952](https://github.com/www-donghanhcungban-org/X-Templates/pull/952) | 7 | [clean](https://github.com/www-donghanhcungban-org/X-Templates/pull/952#issuecomment-7267926320) | .claude/hooks/pre-bash-guard.sh |
| [#953](https://github.com/www-donghanhcungban-org/X-Templates/pull/953) | 1 | 0 | Không |
| [#951](https://github.com/www-donghanhcungban-org/X-Templates/pull/951) | 4 | 0 | Không |
| [#950](https://github.com/www-donghanhcungban-org/X-Templates/pull/950) | 2 | 0 | Không |
| [#949](https://github.com/www-donghanhcungban-org/X-Templates/pull/949) | 2 | 0 | Không |
| [#948](https://github.com/www-donghanhcungban-org/X-Templates/pull/948) | 4 | 0 | Không |
| [#947](https://github.com/www-donghanhcungban-org/X-Templates/pull/947) | 1 | 0 | Không |
| [#946](https://github.com/www-donghanhcungban-org/X-Templates/pull/946) | 1 | 0 | Không |
| [#945](https://github.com/www-donghanhcungban-org/X-Templates/pull/945) | 1 | 0 | Không |
| [#944](https://github.com/www-donghanhcungban-org/X-Templates/pull/944) | 10 | 0 | Không |
| [#943](https://github.com/www-donghanhcungban-org/X-Templates/pull/943) | 7 | 0 | Không |
| [#942](https://github.com/www-donghanhcungban-org/X-Templates/pull/942) | 8 | 0 | Không |
| [#941](https://github.com/www-donghanhcungban-org/X-Templates/pull/941) | 9 | 0 | Không |
| [#940](https://github.com/www-donghanhcungban-org/X-Templates/pull/940) | 4 | 0 | Không |
| [#939](https://github.com/www-donghanhcungban-org/X-Templates/pull/939) | 2 | 0 | Không |
| [#938](https://github.com/www-donghanhcungban-org/X-Templates/pull/938) | 4 | 0 | Không |
| [#937](https://github.com/www-donghanhcungban-org/X-Templates/pull/937) | 7 | 0 | Không |

PR #961 có danh sách file rỗng được giữ nguyên trong mẫu, không coi là tài liệu thuần. “Không” trong cột đường dẫn immediate chỉ phản ánh phép phân loại path hiện tại; nó không khẳng định PR không có rủi ro hay không từng được review local.
