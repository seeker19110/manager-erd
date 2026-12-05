# ADR-0132: Reviewer là model bậc ngay dưới frontier của mọi nhà cung cấp, effort `high` hoặc `xhigh`

- **Trạng thái:** Đã chấp nhận ngày 2026-12-05 (D-733).
- **Thay một phần:** [ADR-0131](0131-reviewer-at-ceiling-valid.md) — §Quyết định 1 và 4 (miễn trừ chỉ họ `opus` ở
  `high`; Codex chưa được miễn). [ADR-0110](0110-reviewer-effort-ceiling-and-routing.md) — trần effort `high` (D-623) nâng
  thành `xhigh`, và effort cố định của `reviewer-alt`. Phần còn lại của hai ADR (bậc frontier không làm reviewer, `max`
  bị từ chối, luật năng lực cho reviewer dưới trần, `--inconclusive`) giữ nguyên.
- **Liên quan:** [ADR-0098](0098-model-tiers-and-role-mapping.md), [ADR-0114](0114-codex-model-tiers.md) (bảng bậc),
  `LOOP-ORCH-005`.
- **Trạng thái triển khai:** Đã triển khai — `scripts/xt_review_ceiling.py` (`at_ceiling`, `EFFORT_CEILING`,
  `REVIEW_EFFORTS`); `.claude/agents/reviewer-alt.md` (`effort: xhigh`) và bản Codex sinh lại bằng
  `install.py --sync-codex`; test `tests/test_model_tiers.py`, `tests/test_merge.py`, `tests/test_codex_harness.py`.

## Bối cảnh

ADR-0131 cho reviewer ở đúng trần nhận review sạch với mọi người viết, nhưng khoá cứng vào họ `opus` ở effort `high`:
reviewer Codex `gpt-6.2-sol` (bậc `top-1` của Codex) vẫn phải cao hơn người viết, nên diff do Astra hay Sol viết không có
review sạch. Chủ dự án chốt lại ngày 2026-12-05 (D-733): reviewer là model mới nhất dưới frontier một bậc của **tất cả**
nhà cung cấp (Claude: Fable là frontier nên Opus là reviewer; Codex: Astra là frontier nên Sol là reviewer), effort
`high` hoặc `xhigh` là cao nhất; `reviewer` chạy `high`, `reviewer-alt` chạy `xhigh`. Ở trần thì hợp lệ, không cần biết
người viết là ai.

## Quyết định

1. **Reviewer ở trần** = tên model có bậc đúng bằng *bậc cao nhất của bảng trừ một* (`top-1`; hiện là `opus` và
   `gpt-6.2-sol`), không bị nhận là bậc cao nhất (`is_top_model`), khai effort `high` hoặc `xhigh` (chữ thường). Review
   sạch của reviewer ở trần hợp lệ với mọi người viết (`review_capability_error` gọi `at_ceiling` trước luật năng lực).
   Trần được suy từ `MODEL_TIER`, không khoá cứng tên họ: nhà cung cấp mới có bậc cùng thang tự vào.
2. **Trần effort** của reviewer là `xhigh` (`EFFORT_CEILING`): `max` bị `reviewer_ceiling_error` từ chối như cũ, cả ở
   `pr reviewed --clean` và `reviewer_effort` trong `xt.yaml` (`ci-check`); `doctor` cảnh báo `CLAUDE_CODE_EFFORT_LEVEL`
   chỉ khi vượt `xhigh`.
3. **Effort theo vai:** `reviewer` giữ `effort: high`; `reviewer-alt` chuyển sang `effort: xhigh` (người viết là
   `executor-deep` hoặc phiên chính). Cả hai vẫn `model: opus`, `maxTurns: 120`; bản Codex sinh từ `.claude/agents/`
   (`reviewer-alt` → `model_reasoning_effort = "xhigh"`).
4. **Giữ nguyên:** reviewer ở bậc frontier (`fable`, `gpt-6.2-astra`, `tier:top`) bị từ chối; reviewer dưới trần (bậc
   thấp hơn `top-1`, hay `top-1` ở effort thấp hơn `high`, hay không khai effort) theo luật năng lực cũ (ADR-0044);
   `dependabot[bot]`, `--inconclusive`, bậc khai báo, lời khai tác giả phải đúng thực tế.

## Phương án đã xét

- **Có — mọi nhà cung cấp ở `top-1`, `high`/`xhigh` (chọn, D-733).** Bỏ nợ review không trả được cho diff do bậc cao viết
  ở cả Claude lẫn Codex; vẫn cấm frontier và `max`.
- **Không — giữ ADR-0131 (chỉ Opus/`high`).** Reviewer Codex tiếp tục `--inconclusive` với người viết ngang hay cao hơn.
- **Cho cả `max` và frontier làm reviewer.** Trái D-623 và D-733 (chủ dự án giữ trần); loại.

## Hệ quả

- Diff của Astra/Sol hay Opus ở effort cao có review sạch hợp lệ từ Sol hoặc Opus; nợ review của nhóm này giảm.
- `reviewer-alt` tốn nhiều token hơn (`xhigh`) trên diff của `executor-deep` và phiên chính.

## Rủi ro

- Người chấm có thể yếu hơn người viết (Opus/Sol chấm diff của Fable/Astra): dễ bỏ sót lỗi mà người viết mạnh hơn gây ra.
  Chủ dự án chấp nhận (D-732, D-733); review độc lập ở trần (context sạch, phát hiện phải tái hiện được), CI và luật
  review một lần (ADR-0062) không đổi.
- Máy không đo được effort thật: `--reviewer-effort` vẫn là lời khai (như ADR-0044/0131).
- Bậc `top-1` suy từ thang số của `MODEL_TIER`; nhà cung cấp thêm sau phải dùng cùng thang (đỉnh = 4) hoặc bảng cần đổi.

## Đường lùi

ADR mới thay ADR này: trả `at_ceiling` về họ `opus` ở `high`, `EFFORT_CEILING` về `high`, đặt `effort: high` cho
`reviewer-alt` rồi `python3 scripts/install.py . --sync-codex`. Dấu review đã ghi giữ nguyên lịch sử.
