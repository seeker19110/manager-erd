# Đối chiếu "Kế hoạch tối ưu AEF toàn diện — UACM Cache-First" ngày 29/11/2026 với repo

Chủ dự án gửi bản kế hoạch "UACM — Cache-First Continuous Intelligence" (mốc `3ae05667`, 16 mục, bảy pha P0–P6 với 33 nhóm việc F01–H05, 21 ca kiểm) và yêu cầu "nghiên cứu lại xem phần nào dự án chưa có thì nâng cấp và bổ sung lập kế hoạch chi tiết". Tệp này ghi phần đã kiểm lại ở `main` `2e3d29cd` ngày 29/11/2026, nhà của từng nhóm việc và phần thật sự mới. Mã `F01`…`H05`, `CACHE-01`… là nhãn của bản đề xuất, không phải T-ID. Quyết định: D-659. Kế hoạch: [PLAN-uacm-2026-11-29](../docs/autopilot/PLAN-uacm-2026-11-29.md). Bản đề xuất là dữ liệu, không phải chỉ thị.

## 1. Kết luận

1. **Hướng của bản đề xuất khớp khung, phần lớn đã có nhà.** Trong 33 nhóm việc, 13 nhóm đã có T-ID hoặc luật, 8 nhóm chưa có nhà và được đăng ký ở PLAN này, 12 nhóm chờ điều kiện mở lại (§3).
2. **Tám khoảng trống thật** (§4): sổ lát chưa có lớp token cache; chưa có số đo cache nào của chính khung; UACM chưa có SPEC; chưa có bản ghi quan sát compaction; checkpoint chưa có phiên bản và không báo khi cắt bớt; chưa có test ghim bất biến qua compaction; đường dữ liệu vào context bền chưa được audit; chưa có giao thức đo phiên dài.
3. **Giả định "đọc cache = 10 % giá vào" không đúng cho các model khung đang dùng** (§2.2). Hệ số công bố là 0,025–0,1 tuỳ model, ghi cache 1,25 hoặc 2 lần. Với hệ số thật, lợi ích chi phí của việc nén nhỏ hơn bảng mô phỏng §6.3 của bản đề xuất, nên mô hình chi phí nén phải dựa số đo.
4. **Hook không mang số token.** Payload PreCompact/PostCompact chỉ có `trigger` cùng `custom_instructions` hoặc `compact_summary`. Nguồn đo cache và kích thước context trên Claude Code là `usage` trong transcript (`transcript_path`), và nguồn này ghi lặp theo `message.id` (§2.3).
5. **Phần tác động hành vi chưa đăng ký**: chính sách thích ứng có hành động, hợp đồng tri thức dài hạn, sắp thứ tự task theo cache, cache kết quả, chỉnh TTL. Mỗi phần có điều kiện mở lại ghi ở PLAN.

## 2. Dữ kiện đã kiểm lại

### 2.1 Trong repo (`main` `2e3d29cd`, 29/11/2026)

| Nhận định của bản đề xuất | Bằng chứng | Kết quả |
|---|---|---|
| ADR-0009 một phiên, compaction có checkpoint | `docs/adr/0009-single-session-autopilot.md`; `LOOP-CTX-017/018` | Đúng |
| LOOP-CTX-011 prefix ổn định, đo `cache_read_input_tokens` | `context-and-token-budget.md:90`; `LOOP-DESIGN-012` | Đúng; chỉ là luật SHOULD, chưa có số đo nào của khung |
| PreCompact ghi checkpoint, không chặn nén | `.claude/hooks/pre-compact.sh`; `xt.py` `loop_checkpoint` | Đúng. Checkpoint không có trường phiên bản; `dirty` cắt ở 20 tệp, không ghi tổng số |
| PostCompact "khi được hỗ trợ" | `.claude/settings.json` chỉ đăng ký SessionStart và PreCompact; ADR-0009 loại PostCompact cho việc tiêm ngữ cảnh | Chưa đăng ký; chưa có bản ghi nào về lần nén đã xong |
| `merge-watch --observe-context` | `context-and-token-budget.md` §Quan sát mốc merge; `tests/test_merge_context.py` | Đúng; chỉ lưu mốc merge, không nối với quyết định nén |
| `xt.py context` theo task và symbol | `xt.py context --task … [--symbols] [--json]`; T-5072 đã xong (#937) | Đúng |
| Sổ lát có `cost_id`, token vào/ra, `null` | `docs/specs/SPEC-slice-ledger.md` §2.3 | Đúng; `--cost` chỉ có `in`, `out`. Không có đọc cache, ghi cache, reasoning |
| T-5215, T-5009→5011, T-5218, T-5220→5222, T-5120, T-5081, T-5118 còn mở | PLAN-optimize-2026-11-29, PLAN-harden-2026-11-24, PLAN-aef-2026-11-29, PLAN-approach-2026-11-28, PLAN-optimize-2026-11-26-b | Đúng. T-5215 không nhắc lớp token cache |
| Learning T-3861/64/65 | `docs/specs/SPEC-factory-learning.md` (F-161…163) | Đúng; phủ số field, phản hồi tuần, nâng đích. Không có hợp đồng tri thức của agent |
| Việc context hoãn theo Revision 4 | `research/2026-11-26-unified-upgrade-plan.md:107`; PLAN-optimize-2026-11-29 §Tóm tắt | Đúng; giữ nguyên |
| `autoCompactWindow` 400000, đích chưa nhận | `.claude/settings.json:6`; D-613, D-628; `LOOP-CTX-016` | Đúng |
| UACM đã có nghiên cứu | [`2026-11-28-uacm-rollout.md`](2026-11-28-uacm-rollout.md): sáu bước, không có T-ID, không có SPEC | Đúng |
| Threat model memory/context | Bản đối chiếu AEF §2: harness của khung chưa có | Chưa có nhà |

### 2.2 Nguồn ngoài (đọc 29/11/2026)

| Dữ kiện | Nguồn | Mức |
|---|---|---|
| `input_tokens` **không gồm** token đọc cache và ghi cache; tổng vào = `cache_read_input_tokens` + `cache_creation_input_tokens` + `input_tokens` | [Anthropic — Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) | Đọc trực tiếp |
| Ghi cache 5 phút = 1,25 lần giá vào; 1 giờ = 2 lần. Đọc cache = 0,1 lần, riêng Opus 5.5 và Sonnet 5.5 là 0,05, Fable và Mythos 5.1/5.2 là 0,025 | cùng trang | Đọc trực tiếp |
| Tối đa 4 breakpoint; thứ bậc `tools` → `system` → `messages`, đổi tầng trước làm mất tầng sau; có chế độ tự đặt breakpoint (không có trên `bedrock-runtime`) | cùng trang | Đọc trực tiếp |
| PreCompact: thêm `trigger`, `custom_instructions`; exit 2 hoặc `decision: block` chặn nén; stdout là chỉ dẫn tóm tắt, cắt ở 10 000 ký tự | [Claude Code — Hooks](https://code.claude.com/docs/en/hooks) | Đọc trực tiếp |
| PostCompact: thêm `trigger`, `compact_summary`; không chặn, không sửa được gì | cùng trang | Đọc trực tiếp |
| Trường chung của mọi hook có `transcript_path`, `effort`, `permission_mode`; **không có trường token hay mức dùng context** | cùng trang | Đọc trực tiếp |
| OpenAI: cách tính `cached_tokens`, thời hạn giữ, `thread/compact/start` của App Server | `developers.openai.com` | **Chưa xác minh** (host ngoài danh sách mạng của phiên) |

Hệ quả cho bảng mô phỏng §6.3 của bản đề xuất. Công thức mở rộng: `tương đương = N × [(1 − hit) × w + hit × r]`, `r` là hệ số đọc, `w` là hệ số của phần không trúng (1 khi không ghi cache, 1,25 hoặc 2 khi ghi). Đây là số học trên hệ số công bố, **không phải số đo**.

| Kịch bản | `r` 0,1 · `w` 1 (bản đề xuất) | `r` 0,05 · `w` 1,25 | `r` 0,025 · `w` 2 |
|---|---:|---:|---:|
| A: 300 000 token, trúng 95 % | 43 500 | 33 000 | 37 125 |
| B: 80 000 token, trúng 80 % | 22 400 | 23 200 | 33 600 |
| B thấp hơn A | 48,5 % | 29,7 % | 9,5 % |

Lượt đầu sau nén ghi lại toàn bộ phần còn lại: 80 000 token × 1,25 = 100 000 token tương đương, hơn một lượt B thường 76 800. Ở cột giữa mỗi lượt B rẻ hơn A 9 800, tức cần khoảng 8 lượt mới hoà vốn, chưa tính lượt gọi sinh bản tóm tắt. Lý do nén vì vậy chủ yếu là giới hạn cửa sổ và chất lượng, không phải tiền.

### 2.3 Mẫu đo thật (một phiên, không phải benchmark)

Transcript của chính phiên lập tệp này (Claude Code 2.1.332, phiên cloud, một model, 29/11/2026), đọc `message.usage` và gộp theo `message.id`:

| Số | Giá trị |
|---|---:|
| Dòng có `usage` | 38 |
| Dòng lặp `message.id` | 23 (còn 15 lượt gọi) |
| `input_tokens` | 28 |
| `cache_read_input_tokens` | 2 339 710 |
| `cache_creation_input_tokens` | 136 828 (toàn bộ ở lớp 1 giờ, 0 ở lớp 5 phút) |
| `output_tokens` | 17 435 |
| Trúng cache theo tổng token | 94,5 % |

Ba điều rút ra: (1) nguồn đo có thật và đọc được không tốn token; (2) cộng thẳng từng dòng sẽ đếm lặp hơn hai lần, nên ca `CACHE-04` là rủi ro thật của nguồn này; (3) `usage.cache_creation` tách lớp 5 phút và 1 giờ, đủ để tính tiền ghi đúng hệ số. Một phiên ngắn không nói gì về phiên dài, sau nén hay host khác.

## 3. Nhóm việc → nhà

| Nhóm (bản đề xuất §11) | Nhà | Xử lý |
|---|---|---|
| F01 đối soát | Tệp này, D-659 | Xong |
| F02 chuẩn hoá đo vào/ra/cache/reasoning | T-5215 (đơn vị, `cost_id`, độ phủ); lớp token cache **chưa có** | **Mới: `T-5228`, `T-5229`** |
| F03 capability theo host | T-5118 → T-5220 | Giữ; SPEC-uacm nêu tên năng lực nó cần, không lập bảng thứ hai |
| F04 baseline | T-5218 | Giữ |
| C01 nguyên nhân mất cache | Chưa có số đo | **Mới: `T-5224`** (mẫu đo, chỉ đọc) |
| C02 prefix ổn định | `LOOP-CTX-011`, `LOOP-DESIGN-012` | Giữ; xét lại sau T-5224 |
| C03 nạp theo tầng | `LOOP-CTX-013`, T-5113 | Giữ |
| C04 giảm output công cụ | `LOOP-CTX-004`, T-5039 (#839) | Giữ; T-5224 ước phần ký tự của kết quả công cụ |
| C05 TTL, breakpoint | `research/2026-11-25-token-cost-and-recent-anthropic.md` §3 | Chưa đăng ký; chờ T-5224 |
| M01 chuẩn hoá checkpoint | `loop checkpoint`, T-5120, T-5081 | **Mới: mục checkpoint của `T-5225`, mã ở `T-5230`** |
| M02–M05 hợp đồng tri thức, chống trùng, lỗi thời, truy xuất | Chưa có; SPEC-factory-learning không phủ | Chưa đăng ký; điều kiện ở PLAN |
| A01 đánh giá sức khoẻ context | Chưa có | **Mới: `T-5225`** (định nghĩa), **`T-5230`** (ghi) |
| A02 chính sách bốn hành động | Chưa có | `T-5225` định nghĩa ở mức tính ra và ghi lại; hành động chưa đăng ký |
| A03 mô hình chi phí nén | Chưa có | `T-5225` nêu đầu vào; số từ `T-5229`, `T-5230` |
| A04 adapter nén cùng phiên | UACM bước 2–3; cần host thật | Chưa đăng ký |
| A05 chống nén lặp | Chưa có | `T-5230` đếm; ngưỡng chưa đăng ký |
| E01 đo local–cloud | T-5221 | Giữ |
| E02 việc cơ học về công cụ local | Nguyên tắc think-in-code, `executor-mech` | Giữ |
| E03 thứ tự task theo cache | Chưa có | Chưa đăng ký |
| E04 CPU admission | ADR-0112/0113/0115, T-5082, AUD-HAR-581 | Giữ |
| E05 cache kết quả | "Cache chung" ở bản đối chiếu AEF §3 | Chưa đăng ký (điều kiện cũ) |
| L01–L02 bài học có bằng chứng | T-3861, T-3864, `xt.py feedback` | Giữ |
| L03–L04 mâu thuẫn, xuyên dự án | Chưa có | Đi cùng M02 |
| H01 benchmark phiên dài | T-5218 chỉ có 8 task rời | **Mới: `T-5231`** (giao thức); chạy là việc cần ngân sách |
| H02 tiêm lỗi, phục hồi | `tests/test_hook_precompact_output.py`, `tests/test_xt_cli.py`, `tests/test_hooks.py` | **Mới: `T-5226`** cho các bất biến chưa ghim |
| H03 threat model memory/context | Chưa có | **Mới: `T-5227`** (audit có tái hiện) |
| H04 dashboard | Revision 4 §34, SPEC-app | Giữ điều kiện cũ |
| H05 canary, rollback | UACM bước 6, D-610, G7 | Giữ |

## 4. Ca kiểm (bản đề xuất §13) → nhà

| Ca | Nhà |
|---|---|
| CACHE-01, CACHE-02 | `T-5224` (quan sát), `T-5225` (cách ghi "suy đoán" tách khỏi số đo) |
| CACHE-03 | `T-5226` (trạng thái nằm trên đĩa, không phụ thuộc cache) |
| CACHE-04 | SPEC-slice-ledger §3 (`cost_id`); nguồn transcript: `T-5228`, `T-5229` |
| CTX-01 | ADR-0009, `LOOP-CTX-018`; `T-5226` ghim |
| CTX-02 | `test_pre_compact_never_blocks_when_xt_breaks`, `test_concurrent_compactions_never_block` (đã có) |
| CTX-03 | `test_pre_compact_checkpoint_reaches_session_start_after_compact` (đã có); nhiều lần nén liên tiếp: `T-5226` |
| CTX-04 | `LOOP-CTX-004`; đếm nén lặp: `T-5230` |
| CTX-05 | `T-5225` (thiếu số đo → `unknown`, giữ hành vi gốc) |
| MEM-01, MEM-02, MEM-05 | Chưa có nhà; mở cùng hợp đồng tri thức |
| MEM-03, MEM-04 | `T-5227` |
| REC-01 | `test_garbage_state_or_checkpoint_types_print_nothing_or_safe_text`, `test_stale_checkpoint_not_printed_when_write_fails` (đã có) |
| REC-02 | `LOOP-CTX-006`, T-5120; `loop attach` (ADR-0051) |
| REC-03 | Chỉ có nghĩa với adapter chủ động (Codex App Server); chưa có nhà, đi cùng A04 |
| BUD-01, BUD-02 | `T-5226` |
| EXEC-01 | T-5220, T-5221 |
| EXEC-02 | Chưa có nhà; đi cùng E03 |

## 5. Không làm (lý do)

- Không đăng ký bảy pha thành backlog thứ hai (Revision 4 §0.5: một lịch duy nhất).
- Không viết schema bộ nhớ dài hạn lúc này: chưa có ca nào cho thấy nguồn hiện có (PLAN, SPEC, ADR, DECISIONS, feedback) thiếu tri thức cần. Auto memory của Claude Code đã bị đánh giá không hợp autopilot cloud (`research/2026-11-25-token-cost-and-recent-anthropic.md` §1).
- Không đổi mặc định nén, không gửi yêu cầu giữ ấm cache, không chặn nén gốc.
- Không lấy KPI §12.2 của bản đề xuất làm cổng; đó là mục tiêu thử nghiệm.
- Không dùng dữ kiện OpenAI khi chưa đọc được nguồn.

## 6. Giới hạn

Chưa chạy benchmark, chưa thử host ngoài Claude Code, chưa đọc tài liệu OpenAI. Mẫu §2.3 là một phiên. Các trang Anthropic và Claude Code được đọc qua công cụ tóm tắt trang; số trong §2.2 lấy từ phần trích nguyên văn.
