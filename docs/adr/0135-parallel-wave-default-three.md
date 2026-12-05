# ADR-0135: Mặc định đợt song song là 3 việc, mỗi việc một nhánh/worktree

- **Trạng thái:** Đã chấp nhận ngày 2026-12-05 (D-736, chủ dự án yêu cầu).
- **Thay một phần:** [ADR-0061](0061-adaptive-agent-topology.md) — con số "mặc định 4" của `plan waves`; phần còn lại giữ nguyên.
- **Liên quan:** `LOOP-ORCH-008` (trần cứng 5), `LOOP-DESIGN-029` (chờ CI/merge là lúc làm tiếp), `LOOP-STOP-031` (hàng merge theo
  số PR), [ADR-0075](0075-end-to-end-factory.md) (worktree song song), [ADR-0126](0126-remove-cpu-coordination.md) (gỡ điều phối CPU).
- **Trạng thái triển khai:** Đã triển khai — `scripts/xt.py` (`WAVE_MAX_DEFAULT`); `AGENTS.md` và `framework/templates/AGENTS.md`;
  `orchestration-and-subagents.md`; test `tests/test_plan_waves.py`, `tests/test_parallel_scope.py`.

## Bối cảnh

Chủ dự án yêu cầu (2026-12-05): một lúc làm tối đa 3 việc, mỗi việc một nhánh riêng, vẫn theo quy trình merge như thường; mở PR
xong thì làm việc khác trong lúc chờ rồi mới tiếp quy trình sau khi PR merge; tránh tranh nhau tài nguyên. Khung đã có đủ cơ chế
(worktree đăng ký, `plan waves` chọn task có `files:` đôi một không giao, hàng merge theo số PR, `merge-watch` nền), chỉ lệch ở
con số mặc định (4).

## Quyết định

1. `WAVE_MAX_DEFAULT` = 3. `plan waves --max` vẫn nâng được tới trần cứng 5 (`LOOP-ORCH-008`); `loop status` chọn đợt theo cùng số.
2. Quy trình không đổi: mỗi việc một nhánh/worktree, `files:` đôi một không giao, mỗi lát một PR nháp, chỉ PR số nhỏ nhất
   `gh pr ready`, lát kế chỉ mở PR sau khi PR đáy merge (`LOOP-STOP-031`). Chờ CI/merge thì làm việc độc lập kế (`LOOP-DESIGN-029`).
3. "Tránh tranh tài nguyên" được hiểu là tranh **file** (chặn bằng `files:` không giao) và tranh **thứ tự merge** (hàng theo số
   PR). Không khôi phục điều phối CPU: ADR-0126 gỡ nó theo yêu cầu chủ dự án, và hệ điều hành chia CPU giữa các gate chạy cùng lúc.

## Phương án đã xét

- **Hạ mặc định xuống 3, giữ cơ chế (chọn, D-736).** Một hằng số, không thêm bề mặt tin cậy.
- **Khoá `flock` xếp hàng gate giữa các worktree.** Loại khi chưa có số đo: gate chạy trong hook commit có thể chờ quá hạn của hook.
- **Khôi phục khay CPU/lease.** Loại: trái ADR-0126.

## Hệ quả và rủi ro

- Dự án đích nhận mặc định mới khi cài lại; ai cần 4 truyền `--max 4`.
- Ba gate cùng chạy trên một máy có thể chậm đi vì cạnh tranh CPU (`test_fast` mỗi gate dùng `ceil(nproc/2)` tiến trình). Nếu
  thấy triệu chứng thật, mở lại bằng số đo (`xt_history.py`, T-5251): xét giảm `XT_JOBS` mỗi worktree hay xếp hàng gate.

## Đường lùi

Đặt lại `WAVE_MAX_DEFAULT = 4` cùng các chữ "mặc định 3" và test; ADR mới thay ADR này.
