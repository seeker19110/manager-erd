# SPEC-slice-ledger — Sổ lát: một định danh nối yêu cầu tới sự cố, số đo đọc từ sổ

| Trường | Giá trị |
|---|---|
| ID tính năng | Mục 12 của đề xuất 2026-11-23 — `T-4008` (SPEC này), `T-4009` (ghi và đọc), `T-4010` (baseline) |
| Trạng thái | Approved for implementation (phiên chính tự duyệt, ADR-0008; PLAN đã duyệt ở D-544) |
| Phiên bản | 1.6 (T-5229: §2.6 đã có mã; 1.5, T-5121: nguồn ghi `introduced_by` bằng `--introduced-by` §2.4; 1.4, T-5011: lịch sử xuất §2.7, kết cục lượt `cost` §2.3, mã `partial` §2.4 — schema duyệt ở D-698; 1.3, T-5010: độ phủ loại sự kiện mỗi lát §2.4, `loop record --cost` ghi cả lượt đỏ §2.3; 1.2, T-5228: lớp token cache §2.6; 1.1, T-5215: hợp đồng đo cohort §2.5) |
| Luật sẵn có (không chép lại) | `LOOP-ORCH-020` (chỉ tăng agent khi có số), sổ triển khai `docs/ops/DEPLOYS.json`, `xt_flow.report()` |
| Kế hoạch | [`PLAN-improve-2026-11-23.md`](../autopilot/PLAN-improve-2026-11-23.md) lát 1E |

## 1. User story
Là chủ dự án, tôi muốn biết một lát nghiệp vụ tốn bao nhiêu tiền, bao lâu từ yêu cầu tới production, PR có hay bị xung
đột không và có lỗi nào lọt sau merge không, để quyết tăng agent, đổi cách điều phối hay dừng một hướng **bằng số**, không
bằng cảm giác. Hôm nay `xt_flow.report()` trả `null` cho cả ba số `cost_usd_per_slice`, `ever_conflicted_pr_rate`,
`escaped_after_merge` vì không có nguồn.

## 2. Giao ước

### 2.1 Định danh lát
- `slice` = `<tên PLAN không đuôi>/<ID task đầu của lát>`, ví dụ `PLAN-improve-2026-11-23/T-4003`. Task đầu lấy theo thứ tự
  trong PLAN của tiêu đề lát (`### Lát …`); PLAN không chia lát thì mỗi task là một lát.
- Định danh không đổi khi tick, đổi tên lát hay thêm task sau; task thêm vào lát mang `slice` của lát đó.
- Yêu cầu gốc (`requirement`) là chuỗi tự do do PLAN khai (mục, issue, câu của chủ dự án) — sổ không diễn giải nó.

### 2.2 Nơi lưu
- **Mỗi lát một tệp** `.autopilot/slices/<slice với "/" thay bằng "__">.jsonl`, chỉ nối thêm, một sự kiện một dòng. Không
  có tệp chung nên hai lát song song không ghi đè nhau.
- Sổ là **trạng thái máy theo checkout**, như `.autopilot/runs.jsonl` (D-549): không theo git, nên không làm bẩn cây,
  không sinh nợ review và không đổi vân tay gói ký; guard chặn ghi tay; ghi không xuyên liên kết. Hệ quả: số đo chỉ phản
  ánh các lệnh đã chạy trên checkout đó — `coverage.slices` của báo cáo nói rõ. Sổ không ghi bí mật; giá trị đi qua
  `redact()`.

### 2.3 Sự kiện
Mỗi dòng: `{"schema": 1, "slice", "kind", "at" (UTC ISO 8601, độ lệch `+00:00` hoặc `Z`), "source" (lệnh sinh ra), "ref", "data"}`. Chỉ
ghi từ lệnh đã có — không thêm bước tay cho agent:

| `kind` | Lệnh ghi | `ref` | `data` bắt buộc |
|---|---|---|---|
| `requirement` | `loop init` (mỗi lát còn task mở của PLAN) | ID lát | `text` |
| `task_green` | `loop record` exit 0 | ID task | `head`, `cmd_sha256` |
| `pr` | `pr next` lần đầu thấy PR, rồi mỗi lần verdict hoặc `mergeable` đổi | số PR | `verdict`, `head`, `mergeable` |
| `review` | `pr reviewed` | số PR | `why` (lý do gọi: `required`, `immediate`, `suspect`), `confirmed`, `rejected` |
| `merged` | `pr next` thấy PR đã merge | số PR | `merge_sha` |
| `artefact` | receipt `deploy` | digest | `name` |
| `deployed` | receipt `deploy` thành công | môi trường | `digest`, `receipt` |
| `incident` | `incident check` | tệp post-mortem | `severity` (`sev1`…`sev4`), `introduced_by` (số PR hoặc `null`) |
| `cost` | `loop record --cost`, `pr reviewed --cost` | `cost_id` duy nhất | `usd` hoặc `tokens` + `price`; từ `loop record` thêm `outcome`, `exit_code` (T-5011); tuỳ chọn `partial` |

Cú pháp `--cost` (một chuỗi, khoá cách nhau dấu phẩy): `id=<cost_id>,usd=<số>` hoặc
`id=<cost_id>,in=<token vào>,out=<token ra>[,price_in=<USD/MTok>,price_out=<USD/MTok>,source=<nguồn giá>,as_of=<YYYY-MM-DD>]`.
Đối số sai (khoá lạ/lặp, số âm hay không hữu hạn, `usd` đi cùng token, ngày sai dạng) → mã thoát 2 trước khi chạy gì; thiếu
một phần giá vẫn ghi (số đo báo `unpriced`, không đoán giá). `loop record` ghi vào lát của task với mọi kết quả của Gate,
kể cả đỏ (T-5010: lượt đỏ vẫn tiêu token, §2.5; thử lại cùng `cost_id` tính một lần); `pr reviewed`
ghi vào lát của `--slice` (mặc định lát của task có bằng chứng mới nhất). Không có lát hay lỗi ghi → cảnh báo stderr, không chặn.
Kết cục lượt (T-5011, D-694): `loop record` ghi `outcome` = `green` (Gate chạy, exit 0), `red` (Gate chạy, exit khác 0),
`refused` (từ chối trước khi chạy Gate, không có bằng chứng mới — vd. phụ thuộc chưa xong, `XT_RECORD_TIMEOUT` sai) hoặc
`cancelled` (lượt bị ngắt, vd. Ctrl-C; ngắt vẫn lan ra) và `exit_code` (null khi `cancelled`). Khoá `partial=1` của `--cost`
ghi `partial: true`: số khai chỉ là một phần chi phí của lượt; `partial=0` hay bỏ khoá = đủ; giá trị khác → mã thoát 2.

### 2.4 Số đo (`xt_flow.report()` đọc từ sổ)
Mỗi số là giá trị **hoặc** `null` kèm mã lý do máy đọc trong `coverage.<số>`: `no_source` (chưa có lệnh nào ghi kind cần),
`no_events` (có nguồn, lát chưa có sự kiện), `window_open` (cửa sổ quan sát chưa đóng), `unpriced` (có token, thiếu giá),
`partial` (có giá trị nhưng gồm khoản chỉ đủ một phần, T-5011).
- **Độ phủ dữ liệu mỗi lát** (T-5010) ở `coverage.slices.per_slice` = `{<slice>: {present, missing, ratio}}`: loại sự kiện
  lát đã có và còn thiếu, đủ 9 loại theo thứ tự bảng §2.3. `ratio` = số loại **bắt buộc** đã có / 7 (làm tròn 4 chữ số);
  hai loại tuỳ chọn `review` và `incident` không vào mẫu số vì lát ổn có thể không có chúng (không có sự cố là tin tốt,
  D-694; tập loại tuỳ chọn ở `xt_flow.OPTIONAL_SLICE_KINDS`). Chỉ lát có ít nhất một dòng hợp lệ mới hiện.
- **`cost_usd_per_slice`** = tổng `usd` của các sự kiện `cost` trong lát, mỗi `cost_id` tính **một lần** (ghi lặp không
  đếm trùng). Sự kiện chỉ có `tokens` thì quy đổi bằng `price` = `{usd_per_mtok_in, usd_per_mtok_out, source, as_of}`;
  thiếu `source` hoặc `as_of` → cả số là `null` + `unpriced`, không đoán giá. Có khoản `partial` → giá trị vẫn báo kèm mã
  `partial` (tổng thấp hơn thật, T-5011). `coverage.slices.cost_turns` = `{total, by_outcome, partial}` đếm lượt (mỗi
  `cost_id` một lần) theo `outcome`; sự kiện không mang `outcome` (`pr reviewed`, dòng trước T-5011) đếm là `unrecorded`.
- **Lead time** = `deployed` production đầu tiên − `requirement`, theo đồng hồ. Thời gian các task chạy song song **không
  cộng** thành lead time; tổng thời gian máy (nếu cần) là số riêng.
- **`ever_conflicted_pr_rate`** = số PR của các lát từng có sự kiện `pr` với `mergeable` = `CONFLICTING` / số PR có ít
  nhất một sự kiện `pr`. Không PR nào → `null` + `no_events`.
- **`escaped_after_merge`** = số `incident` có `introduced_by` trỏ PR của lát, trong **14 ngày** sau `merged`, nhóm theo
  `severity`. Còn PR chưa đủ 14 ngày → giá trị phần đã đóng kèm `window_open` cho phần còn mở; chưa PR nào đóng cửa sổ →
  `null` + `window_open`. Nguồn PR gây lỗi (T-5121, D-700): `incident check --introduced-by <số PR>` ghi `introduced_by`
  (chuỗi số, cùng dạng `ref` của `merged`); không khai → `null`, không suy từ văn bản post-mortem (D-665, AUD-HAR-624:
  mẫu POST-MORTEM không có trường PR gây lỗi). Mỗi post-mortem một sự kiện: khai PR sau lần ghi đầu chỉ được cảnh báo.
- **Gán lát** (D-665, AUD-HAR-625, AUD-HAR-626): `pr next` theo lát đã có sự kiện của PR, không thì lát của task có bằng
  chứng mới nhất; `deploy` theo lát có `merged` trùng HEAD, không thì như trên; `incident` theo lát của bằng chứng mới
  nhất. Ngoài vòng autopilot không có lát nên không ghi: lead time và sự cố ghi sau khi vòng tắt bị thiếu. `pr next
  --pr-json` cũng ghi sổ.

### 2.5 Hợp đồng đo theo cohort (T-5215, cho T-5010)
Bổ sung cho §2.4 khi đo baseline hoặc so cohort; không đổi cách ghi sổ ở §2.3.
- **Đơn vị đo** là *task nghiệm thu* (task có Gate máy đã đóng khi `loop record` exit 0), không phải lát; số của lát là tổng
  các task nghiệm thu của nó. Cohort là danh sách task nghiệm thu khai trước khi chạy.
- **Chi phí cohort** gồm mọi lượt tiêu token để đạt task: lượt đỏ, lượt bị huỷ, retry và lượt review (kể cả review sau khi
  đổi base). Lượt không tới được kết quả vẫn tính; bỏ chúng làm số đẹp giả.
- **`cost_id` chống đếm trùng khi phát lại**: một `cost_id` tính một lần dù sự kiện bị phát lại, dù đọc từ sổ lát hay từ
  transcript; hai nguồn trùng `cost_id` thì lấy một.
- **Thiếu cost một lượt**: tổng đầy đủ của cohort là `null`, kèm độ phủ `coverage.cost_cohort` = `{turns_total, turns_costed}`;
  số đã biết ghi riêng là `partial_usd`, không gọi là tổng.
- **`actual` và `estimated` là hai tổng riêng** (số đo thật so với ước tính trước khi chạy); không cộng nhau, và không cộng
  hai khoản khác tiền tệ hay khác đơn vị (USD với token) — khác đơn vị thì giữ hai khoản, không quy đổi ngầm.
- **Phạm vi main/subagent** ghi trên từng sự kiện `cost` (`scope`: `main` hoặc `subagent`); chi phí của subagent đã gộp trong
  lượt gọi của phiên chính thì chỉ tính ở một phạm vi, không cộng hai lần.
- **Episode `ci-triage`** (xử lý CI đỏ ngoài task) là một khoản riêng `ci_triage`; không cộng chồng vào cost của task nghiệm
  thu mà episode đó chạm tới.

### 2.6 Lớp token cache (T-5228, cho T-5229)
Bổ sung cho §2.3 và §2.4; sự kiện `cost` cũ vẫn hợp lệ. Hợp đồng ghi và đọc; T-5229 đã triển khai (`xt_slice.parse_cost`, `xt_slice.normalize_usage`, `xt_flow.cache_hit_rate`). Khoá `--cost` thêm `provider`, `plan`, `price_cr`, `price_cw5`, `price_cw1h`, `price_rs`; số đo mới `cache_tokens`, `cache_hit_rate`.
- **Bốn lớp loại trừ nhau** trong `data` của `cost`, mỗi lớp đếm token một lần: `cache_read` (đọc cache), `cache_write_5m`
  (ghi cache 5 phút), `cache_write_1h` (ghi cache 1 giờ), `reasoning`; cùng `in` (token vào thường) và `out` (token ra) ở §2.3.
  Sổ lưu đúng các số **đã chuẩn hoá** ở bảng dưới, không lưu số thô của nhà cung cấp. Khoá `--cost` mới: `cr`, `cw5`, `cw1h`,
  `rs` (cùng quy tắc đối số của §2.3: lạ/lặp, âm, không hữu hạn → mã thoát 2). Sự kiện nhận `provider` để chọn dòng của bảng.
- **Bảng chuẩn hoá** (trường nào đã gồm trường nào). Nguồn: tra bằng `curl` tới trang tài liệu của nhà cung cấp ngày 2026-12-02
  (`developers.openai.com/api/docs/guides/prompt-caching`, `…/guides/reasoning`;
  `platform.claude.com/docs/en/build-with-claude/prompt-caching`):

| Nhà cung cấp | Trường thô | Đã gồm | Chuẩn hoá về lớp loại trừ |
|---|---|---|---|
| Anthropic | `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens` (`cache_creation.ephemeral_5m_input_tokens`, `…_1h_…`) | token vào **không** gồm cache; tổng vào = ba trường cộng lại | `in` = `input_tokens`; `cr` = `cache_read_input_tokens`; `cw5`/`cw1h` = hai trường `ephemeral_*` |
| OpenAI | `input_tokens`, `input_tokens_details.cached_tokens`, `input_tokens_details.cache_write_tokens_details` (`ttl_30m_tokens`, `ttl_12h_tokens`), `output_tokens`, `output_tokens_details.reasoning_tokens` | `input_tokens` **gồm** đọc và ghi cache (token thường = vào − đọc − ghi); `cached_tokens` không gồm token tính như ghi; `output_tokens` **gồm** reasoning | `in` = vào − `cached_tokens` − tổng ghi; `cr` = `cached_tokens`; `out` = `output_tokens` − `reasoning_tokens`; `rs` = `reasoning_tokens` |
| Nhà khác | — | chưa xác minh | sổ trả `unknown` cho nhà đó, không đoán |

  OpenAI ghi cache theo TTL 30 phút và 12 giờ, **không** trùng 5 phút và 1 giờ của Anthropic: bản này không ánh xạ hai TTL
  OpenAI vào `cw5`/`cw1h` (chưa có quyết định khớp), nên sự kiện OpenAI có phần ghi cache thì sổ trả `unknown` cho phần đó
  tới khi mở rộng khoá. Phần thinking của Anthropic: trang tài liệu thinking chưa tra, nên chưa xác nhận token suy luận nằm
  trong `output_tokens` — `rs` của Anthropic để trống (chưa xác minh), không tách khỏi `out`.
- **Reasoning không cộng lại**: `reasoning` đã nằm trong token ra thì sổ lưu `out` đã trừ `rs`; tổng token của sự kiện =
  `in` + `cr` + `cw5` + `cw1h` + `out` + `rs`, trong đó `out` là phần đã trừ.
- **Giá theo lớp**: mỗi lớp có giá riêng (`usd_per_mtok_in`, `_cache_read`, `_cache_write_5m`, `_cache_write_1h`, `_out`,
  `_reasoning`), cả bộ giá có `source` và `as_of`. Lớp có token > 0 mà thiếu giá của chính lớp đó → số tiền của sự kiện
  `null` + mã `unpriced` (không mượn giá lớp khác, không đoán); lớp 0 token không cần giá. `reasoning` không có giá riêng
  thì tính theo giá `out` và `source` phải khai điều đó.
- **Tỉ lệ trúng cache** = `sum(cr)` / `sum(in + cr + cw5 + cw1h)` trên **tổng token vào của cohort**; mẫu số này ghi nguyên
  văn trong `coverage.cache_hit_denominator`. Cộng token rồi chia một lần, không lấy trung bình tỉ lệ từng sự kiện. Mẫu số 0
  → `null` + `no_events`.
- **Gói thuê bao chỉ báo usage**: nguồn là gói thuê bao (không phải API tính theo token) thì sổ ghi token và `plan`, `usd` là
  `null`; không quy ra tiền bằng bảng giá API và không cộng vào `cost_usd_per_slice`.
- **Nguồn transcript gộp theo `message.id` rồi mới sinh `cost_id`**: transcript ghi một lượt thành nhiều dòng cùng
  `message.id` với `usage` tích luỹ; lấy bản lớn nhất của mỗi `message.id` rồi sinh `cost_id` từ `message.id` đã gộp. Không
  sinh `cost_id` từ từng dòng (đếm lặp token cache); phát lại cùng `message.id` vẫn một `cost_id` (§2.5).
- **Dòng cũ tương thích**: sự kiện `cost` không có lớp cache vẫn đọc được; các lớp bị coi là *thiếu*, không phải 0.
  `coverage.cache_layers` = `{events_total, events_with_layers}`; tỉ lệ trúng chỉ tính trên các sự kiện có lớp.

### 2.7 Lịch sử xuất qua worktree và phiên (T-5011)
Sổ ở §2.2 mất khi xoá worktree hay đổi máy; lịch sử xuất là bản bền, đọc lại được ở checkout khác.
- **Xuất**: `xt_flow.py --project <checkout> --export-slices <tệp>` gộp mọi sự kiện hợp lệ của sổ checkout vào tệp JSONL
  (tạo 0600 nếu chưa có, chỉ nối thêm, không theo liên kết). Mỗi dòng `{"schema": 1, "event": <sự kiện §2.3 nguyên văn>,
  "origin": {"commit": <HEAD của checkout>, "exported_at"}}`. Sự kiện đã có trong tệp không ghi lại; không đọc được HEAD
  → mã thoát 2, không ghi gì. Stdout là JSON `{out, commit, written, skipped, invalid}`.
- **Định danh sự kiện** = SHA-256 của JSON chuẩn hoá (khoá sắp xếp) của sự kiện: cùng sự kiện từ sổ cục bộ, từ nhiều lần
  xuất hay nhiều tệp lịch sử là một. `cost_id` vẫn chống đếm trùng khoản chi ở §2.4 (hai worktree khai cùng lượt).
- **Đọc**: `--slice-history <tệp>` (lặp được) đọc cùng sổ cục bộ; dòng hỏng (JSON sai, sự kiện không hợp lệ, thiếu commit
  dạng SHA) đếm vào `coverage.invalid_lines`; tệp nêu mà không đọc được → mã thoát 2. `coverage.slices.history` =
  `{files, records, duplicates, commits}`.
- **Đồng thời**: mỗi dòng ghi bằng một lệnh `write` trên tệp mở `O_APPEND`, nên hai checkout xuất cùng lúc không xen dòng;
  xuất trùng do chạy đua vẫn tính một lần khi đọc.
- **CI**: job `checks` xuất sổ của checkout CI thành artefact `slice-history` (tệp rỗng khi không có sự kiện).

## 3. Ca biên (Given/When/Then)
- Given hai lát chạy song song, When cả hai ghi sự kiện, Then mỗi lát một tệp, không merge conflict ở sổ.
- Given cùng `cost_id` ghi hai lần (thử lại), Then `cost_usd_per_slice` tính một lần.
- Given sự kiện `cost` chỉ có `tokens` và `price` thiếu `as_of`, Then số là `null` và `coverage.cost_usd_per_slice` =
  `unpriced`.
- Given hai task song song, mỗi task 3 giờ, lát xong sau 3 giờ, Then lead time là 3 giờ, không phải 6.
- Given sự cố `sev2` 20 ngày sau merge, Then không tính vào `escaped_after_merge` của lát đó.
- Given PR merge 3 ngày trước, chưa có sự cố, Then `escaped_after_merge` là `null` + `window_open`, không phải 0.
- Given dòng sổ hỏng (JSON sai, thiếu khoá, `at` không có múi giờ), Then bỏ dòng đó, đếm vào `coverage.invalid_lines`,
  không làm hỏng các số khác.
- (T-5215) Given task nghiệm thu đỏ hai lần rồi xanh, mỗi lượt có cost, Then chi phí task gồm cả ba lượt.
- (T-5215) Given sự kiện `cost` cùng `cost_id` phát lại từ hai nguồn, Then chi phí tính một lần.
- (T-5215) Given một trong bốn lượt của cohort không có cost, Then tổng đầy đủ là `null`, `coverage.cost_cohort` =
  `{turns_total: 4, turns_costed: 3}` và `partial_usd` là tổng ba lượt có số.
- (T-5215) Given cohort có khoản `estimated` 2,0 USD và `actual` 1,5 USD, Then báo hai tổng riêng, không có tổng 3,5.
- (T-5215) Given khoản USD và khoản chỉ có token không giá, Then giữ hai khoản, không cộng.
- (T-5215) Given cost của subagent đã gộp trong lượt gọi của phiên chính, Then chỉ tính ở một phạm vi.
- (T-5215) Given episode `ci-triage` chạm task nghiệm thu T, Then cost episode nằm ở `ci_triage`, không cộng vào cost của T.
- (T-5228, CACHE-04) Given một lượt Anthropic `input_tokens`=100, `cache_read`=900, ghi cache 5 phút=50, Then sổ ghi `in`=100,
  `cr`=900, `cw5`=50 và tổng vào là 1050, không phải 100.
- (T-5228) Given một lượt OpenAI `input_tokens`=12000, `cached_tokens`=4000, ghi cache 7000, Then `in`=1000 (12000 − 4000 −
  7000), không coi 12000 là token thường.
- (T-5228) Given OpenAI `output_tokens`=1186 gồm `reasoning_tokens`=1024, Then `out`=162, `rs`=1024 và tổng ra 1186, không phải 2210.
- (T-5228, `unknown`) Given nhà cung cấp chưa tra, hoặc phần ghi cache OpenAI theo TTL 30 phút/12 giờ, Then sổ trả `unknown`
  cho nhà/phần đó, không ánh xạ vào `cw5`/`cw1h`, không đoán.
- (T-5228, `unpriced`) Given lớp `cr` có 900 token nhưng bộ giá thiếu giá đọc cache, Then số tiền của sự kiện là `null` +
  `unpriced`; Given bộ giá thiếu `as_of`, Then cũng `null` + `unpriced`.
- (T-5228) Given lớp `cw1h` = 0 và bộ giá không có giá `cw1h`, Then không `unpriced`.
- (T-5228, `no_events`) Given cohort chưa có token vào nào (mẫu số 0), Then tỉ lệ trúng là `null` + `no_events`, không phải 0.
- (T-5228) Given hai sự kiện: 900 đọc trên 1000 vào, và 0 đọc trên 9000 vào, Then tỉ lệ trúng là 900/10000 = 0,09 (theo tổng
  token), không phải trung bình 0,45, và `coverage.cache_hit_denominator` nêu mẫu số.
- (T-5228) Given nguồn là gói thuê bao, Then ghi token và `plan`, `usd` là `null`, không cộng vào `cost_usd_per_slice`.
- (T-5228) Given transcript có ba dòng cùng `message.id` với `usage` tích luỹ, Then một `cost_id` từ `message.id` với usage lớn
  nhất; phát lại cả ba dòng vẫn một `cost_id`.
- (T-5228) Given sự kiện `cost` cũ chỉ có `in`/`out` cạnh một sự kiện có lớp cache, Then đọc được cả hai,
  `coverage.cache_layers` = `{events_total: 2, events_with_layers: 1}` và tỉ lệ trúng chỉ tính trên sự kiện có lớp.

- (T-5011) Given hai worktree cùng xuất vào một tệp lịch sử, một trong hai xuất lại, và cả hai khai cùng `cost_id`, When
  checkout mới đọc `--slice-history`, Then mỗi sự kiện và mỗi `cost_id` tính một lần, `history.commits` là HEAD của hai worktree.
- (T-5011) Given worktree đọc sổ của nó cùng lịch sử đã chứa sổ đó, Then không đếm trùng (`history.duplicates` = số dòng đó).
- (T-5011) Given lượt `loop record --cost` bị từ chối trước Gate, Then `cost` có `outcome` `refused`, `exit_code` 2; bị ngắt
  giữa lượt, Then `cancelled`, `exit_code` null.
- (T-5011) Given một khoản `partial=1`, Then `cost_usd_per_slice` vẫn có giá trị, `null_or_partial` = `partial`.

## 4. Không làm
- Không đo năng suất từng agent hay xếp hạng người; không gửi số ra ngoài repo.
- Không thêm bước ghi tay cho agent; không đọc lại API GitHub để dựng lịch sử cũ (baseline là việc của `T-4010`).
- Không dùng số trong sổ làm cổng merge hay cổng ký ở bản này.

## 5. Kiểm
- `T-4009`: `python3 -m unittest tests.test_slice_ledger tests.test_factory_metrics` phủ mọi ca ở §3 và mỗi mã `null`.
- `T-4010`: baseline 20 PR theo cùng định nghĩa §2.4, mỗi số kèm lệnh và ngày.
