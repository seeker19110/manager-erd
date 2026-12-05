# ADR-0131: Reviewer ở đúng trần opus/high nhận review sạch với mọi người viết

- **Trạng thái:** Đã chấp nhận ngày 2026-12-05 (D-732; T-5278). Mở rộng bởi [ADR-0132](0132-reviewer-top-minus-one-all-vendors.md)
  (D-733): trần là `top-1` của mọi nhà cung cấp ở `high`/`xhigh`, không chỉ `opus`/`high`.
- **Thay một phần:** [ADR-0110](0110-reviewer-effort-ceiling-and-routing.md) — hàng thứ ba của bảng tuyến (§Quyết định 2)
  và phương án "Nới luật reviewer cao hơn người viết cho cùng họ: loại" (§Phương án đã xét). [ADR-0044](0044-reviewer-higher-capability.md)
  — luật "reviewer cao hơn người viết" không còn áp khi reviewer ở trần. Phần còn lại của hai ADR giữ nguyên.
- **Liên quan:** [ADR-0098](0098-model-tiers-and-role-mapping.md) (bảng bậc model, vai), `LOOP-ORCH-005`.
- **Trạng thái triển khai:** Đã triển khai — `scripts/xt_review_ceiling.py` (`at_ceiling`), `scripts/xt.py`
  (`review_capability_error` gọi `at_ceiling` trước luật năng lực); test `tests/test_model_tiers.py`,
  `tests/test_merge.py`, `tests/test_merge_review_source.py`.

## Bối cảnh

ADR-0110 cố định `reviewer`/`reviewer-alt` ở opus effort `high` và không cho dùng bậc cao nhất hay effort trên `high`.
Luật `LOOP-ORCH-005` (ADR-0044) vẫn đòi reviewer cao hơn người viết. Hai luật cộng lại làm mọi diff do phiên chính opus
effort ≥ `high`, do `executor-deep` bị đè effort ≥ `high` hoặc do bậc cao nhất viết không bao giờ có review sạch: không có
reviewer hợp lệ nào cao hơn. Các diff đó chỉ được ghi `--inconclusive` và nợ review tăng. Chủ dự án chốt ngày 2026-12-05
(D-732): reviewer đã ở bậc cao nhất được phép thì review của nó hợp lệ, không cần biết ai viết.

## Quyết định

1. `pr reviewed --clean` (và cấu hình `reviewer_model_family`/`reviewer_effort` khi `ci-check`) nhận mọi người viết khi
   reviewer ở **đúng trần**: tên model thuộc họ `opus`, `--reviewer-effort high` (khai đúng chữ thường), và tên không bị
   nhận là bậc cao nhất (`is_top_model`). Hàm `at_ceiling` ở `scripts/xt_review_ceiling.py` là nơi duy nhất định nghĩa.
2. Mọi kiểm khác giữ nguyên:
   - Reviewer khai effort trên `high` hoặc khai bậc cao nhất: `reviewer_ceiling_error` từ chối như cũ (ADR-0110).
   - Reviewer dưới trần (effort thấp hơn `high`, không khai effort, họ khác `opus`): theo luật năng lực cũ (ADR-0044) —
     cùng họ mà không cao hơn người viết thì bị từ chối.
   - `dependabot[bot]` (AUD-XFEAT-039), `--inconclusive`, bậc khai báo `author_tier`/`reviewer_tier` không đổi.
3. Bảng tuyến của ADR-0110, hàng thứ ba, đổi thành: phiên chính opus effort ≥ `high` hoặc bậc cao nhất tự viết, hay
   `executor-deep` bị đè effort ≥ `high` → `reviewer-alt` opus/`high` rà, **nhận clean** khi không còn 🔴. Lời khai tác
   giả vẫn phải đúng thực tế (`--author-model`, `--author-effort`); không sửa lời khai.
4. Miễn trừ chỉ dành cho tên họ Claude `opus`. Reviewer Codex ở bậc `top-1` vẫn theo luật năng lực cũ cho tới khi có
   quyết định riêng.

## Phương án đã xét

- **Có — reviewer ở trần nhận mọi người viết (chọn, D-732).** Bỏ được nợ review không trả được của diff bậc cao; máy
  vẫn đối chiếu lời khai reviewer với trần nên không khai gian thêm được.
- **Không — giữ `LOOP-ORCH-005` nguyên vẹn.** Diff của phiên chính opus ≥ `high` chỉ ghi `--inconclusive`; giữ ràng
  buộc "người chấm mạnh hơn người viết" nhưng các PR đó không bao giờ có review sạch.
- **Nâng trần reviewer lên effort `max` hoặc bậc cao nhất.** Trái D-623 (trần chủ dự án đặt); loại.

## Hệ quả

- Diff của phiên chính và `executor-deep` ở effort cao có thể có review sạch; nợ review của nhóm này giảm.
- Mỗi lần review ở trần là kiểm tra độc lập duy nhất cho diff do người viết mạnh hơn reviewer tạo ra.

## Rủi ro

- Bỏ ràng buộc reviewer cao hơn người viết với nhóm diff trên: người chấm có thể yếu hơn người viết (opus/high chấm diff
  của opus/xhigh hoặc bậc cao nhất), dễ bỏ sót lỗi mà người viết mạnh hơn gây ra. Rủi ro được chủ dự án chấp nhận (D-732).
- Review độc lập ở trần (context sạch, chỉ nhận diff + SPEC, phát hiện phải tái hiện được) là lớp kiểm duy nhất; CI và
  luật review một lần (ADR-0062) không đổi.
- Máy không đo được effort thật; lời khai `--reviewer-effort high` vẫn là lời khai như ADR-0044 đã ghi.

## Đường lùi

ADR mới thay ADR này; bỏ lời gọi `at_ceiling` trong `review_capability_error` (khôi phục luật cũ) và đổi lại test. Dấu
review đã ghi giữ nguyên lịch sử; `_ledger_clean_valid` theo luật hiện hành nên sau khi lùi, dấu sạch chưa đăng của cặp
cùng họ sẽ không được đề nghị đăng lại.
