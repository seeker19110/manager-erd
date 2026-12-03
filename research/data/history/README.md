# Lịch sử chạy gate/test/CI (T-5251, D-710)

Shard tháng `<lớp-máy>-YYYY-MM.jsonl` do `python3 scripts/xt_history.py export` (từ sổ cục bộ `.xt-history/`, gitignore) và `ci-import` (từ `gh run list`) ghi. Lớp máy là `cpu<N>` hoặc `ci`; số các lớp không lẫn. Không hostname, đường dẫn, argv. Xoá shard bằng commit nếu cần.
