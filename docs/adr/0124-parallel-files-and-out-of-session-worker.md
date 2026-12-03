# ADR-0124: Song song theo file và worker ngoài phiên — kết quả thử thật năm điểm chặn và W-1…W-4

- **Trạng thái:** Đã duyệt một phần ngày 2026-12-02 (T-3850): phiên chính duyệt P-1…P-6 và Q-1…Q-4 (**D-696**,
  ADR-0008). Phần kết quả thử là dữ kiện. **F-131 và F-133 CHƯA Approved:** điểm 2 và 3 cho kết quả "không" nên phải có
  task guard P-3 (T-5247) trước, sau đó sửa [SPEC-factory-parallel](../specs/SPEC-factory-parallel.md) §2.3 và S-410
  (§Hệ quả).
- **Cập nhật 2026-12-03:** T-5247 đã có mã; F-131, F-133 Approved ở SPEC-factory-parallel (#1019). Dòng trạng thái trên
  ghi "điểm 2 và 3" cho kết quả "không"; đúng theo bảng dưới là điểm 2 và 4.
- **Thay một phần:** D-142, chỉ mục "song song worktree nhiều lát" (ADR-0075 đã thay khi có mã; ADR này nêu điều kiện kỹ
  thuật để thay). Các mục còn lại của D-142 giữ nguyên.
- **Đối chiếu:**
  - **Giữ** `LOOP-STOP-014`: worker headless chỉ mở PR nháp và không merge.
  - **Giữ** ADR-0009 §4: chế độ quyền do người hoặc launcher đặt bằng cờ CLI; worker không tự đổi.
  - **Giữ** `LOOP-ORCH-006`. Máy kiểm `files:` trên diff thật, thay cho lời khai.
  - **Giữ** `LOOP-ORCH-007`: hợp đồng giao diện phải commit trước nhánh song song.
  - **Thay một phần** `LOOP-ORCH-020` và `LOOP-ORCH-024`: `parallel` thành mặc định khi `files:` không giao (ADR-0075).
    Số đo F-134 thay điều kiện "có số trước"; trần 4 mỗi đợt và trần cứng 5 (`LOOP-ORCH-008`) giữ nguyên.
- **Ngày:** 2026-12-02. Thử trên repo sandbox riêng tư `xt-sandbox-t3850` (nhánh `main` không bị đổi), git 2.x và gh với
  token có scope `repo`/`workflow` (không có `delete_repo`). Guard là `.claude/hooks/guard.py` ở `a34bcde2`.

## Bối cảnh
Hai lượt review đặc tả thấy lỗ ở phần phân việc và state dùng chung (D-424), nên F-131 và F-133 vẫn ở Draft. Muốn
chuyển Approved thì phải thử trên git/GitHub thật năm điểm [chặn] ở §10 của đặc tả. T-5222 thêm bốn câu hỏi vòng đời
worker, W-1…W-4. Trong đặc tả, nhận việc dùng **ref khác tên** (`r<N>-<UTC>`) rồi liệt kê lại, bên có thời điểm sớm hơn
thắng.

## Kết quả thử
Kịch bản và đầu ra thô nằm ở scratchpad của phiên thử, không đẩy lên repo. Bảng ghi lệnh và kết quả chính.

| # | Giả thuyết | Đã chạy | Kết quả (bằng chứng) | Kết luận |
|---|---|---|---|---|
| 1 | Guard cho gọi API tạo và liệt kê ref | Lệnh thật: `gh api …/git/matching-refs/heads` và `gh api -X POST …/git/refs -f ref=refs/heads/xt/… -f sha=…`. Thêm payload giả gửi guard ở hai chính sách | Liệt kê: exit 0, guard `NONE`. Tạo: exit 0 (ref được tạo), guard `OTHER_ASK`, mặc định cho chạy, `strict` hỏi. Tạo `heads/main`: deny `PUSH_MAIN`. `PATCH … force=true`: deny. **Xoá ref** (`gh api -X DELETE …/git/refs/…` và `git push --delete`) khi đó không phải nhánh hiện tại: deny `REMOTE_DELETE` (D-407). Lần chạy thật bị chặn y như vậy | **Có** cho tạo và liệt kê. **Không** cho xoá ref nhận việc của bên thua hoặc của lượt cũ |
| 2 | Guard coi `.autopilot/` dùng chung, nằm ngoài thư mục worktree, là vùng bằng chứng | `guard.py` thật nhận payload giả, trên worktree git thật: (a) bố cục thật, phiên ở worktree agent, đích là `.autopilot/` của worktree chính. (b) repo cục bộ có worktree lồng `.xt-worktrees/lat-a` và worktree anh em. Không ghi thật | Ghi `.autopilot/` của **chính** worktree: deny `EVIDENCE_HANDWRITE`. Ghi `.autopilot/state.json` hoặc `evidence/T-1.json` của **cây chính** từ worktree (Write, `echo >`, `cp`): **cho qua** (`NONE`, cả `strict`). Từ cây chính ghi `.autopilot/` của worktree lồng hay anh em: **cho qua**. Chỉ `rm -rf` bị chặn, theo luật chung `WIPE_OUTSIDE`. Nguyên nhân: `classify_path` chỉ xét đường dẫn tương đối bắt đầu bằng `.autopilot/` so với `CLAUDE_PROJECT_DIR` | **Không**. Theo thiết kế §2.1, vùng bằng chứng dùng chung đang không được bảo vệ |
| 3 | Worktree thường chạy vòng riêng (`loop_root`, T-2521) bị coi nhầm là worktree song song | Repo cục bộ có worktree "song song" và worktree thường. Chạy `git worktree list --porcelain`, `git rev-parse --git-dir --git-common-dir`, `xt.loop_root()` | Hai loại worktree không khác nhau ở tín hiệu nào: cùng dạng porcelain, `git-dir` đều là `.git/worktrees/<tên>`, `common` như nhau, `loop_root` đều trả gốc worktree. Worktree do công cụ agent tạo (`.claude/worktrees/agent-*`, nơi chạy chính lần thử này) cũng như vậy | **Có, nếu giữ câu §2.1** "worktree không có `assigned` → `loop record` đỏ": vòng riêng ở worktree thường và worktree agent sẽ đỏ. Git không cho dấu phân biệt, phải đăng ký chủ động |
| 4 | Hai lời gọi tạo ref **khác tên**, liệt kê lại xong, luôn cho đúng một bên thắng | Lệnh thật trên sandbox. B (`r1-…0102`) tạo và liệt kê trước, A (`r1-…0101`, lấy giờ sớm hơn nhưng gọi API chậm hơn) tạo và liệt kê sau | B thấy mình sớm nhất nên tiếp tục. A thấy `…0101` sớm nhất nên cũng tiếp tục. **Hai bên cùng thắng**, mọi lệnh exit 0 | **Không**. Liệt kê lại không thay được phép so-và-đặt |
| 4b | (W-4) Tạo ref **cùng tên** có nguyên tử | 5 vòng, mỗi vòng 8 lời gọi `POST …/git/refs` đồng thời cùng một tên | Mỗi vòng đúng một `201 Created` và bảy `422 "Reference already exists"` (5/5 vòng) | **Có**. Phép nguyên tử GitHub cho sẵn là "tạo ref cùng tên" |
| 5 | Trailer chi phí sống qua rebase | Hai commit có `Xt-Cost-Usd` (1.25, rồi 2.50) và `Xt-Epoch: 1`. Rebase lên nhánh đích đã tiến, đẩy sang tên mới (không force), đọc lại commit qua `gh api …/commits/<sha>` | Còn nguyên sau rebase (đọc lại từ GitHub: `Xt-Cost-Usd: 2.50`). GitHub "Update branch" (`PUT …/pulls/2/update-branch`) thêm **commit merge không có trailer ở đầu nhánh**. `git log --first-parent` vẫn thấy 2.50 ở commit trước đó. Squash cục bộ không chép thân thì mất trailer | **Có** qua rebase. Phải đọc "trailer cuối" là commit gần nhất trên first-parent **có** khoá, không đọc HEAD. Squash-merge trên GitHub: chưa thử (đặc tả nói không cần) |
| W-1 | GitHub chặn công bố của epoch cũ | Sau khi tạo `r2` từ đầu `r1`, worker lượt 1 đẩy thêm vào `r1`. Lượt 2 mở PR | Đẩy lên `r1`: exit 0, PR #1 của lượt cũ nhận commit mới. `r2` không đổi. Lượt 2 mở PR #2 được, nên **hai PR mở cùng lúc** cho một lát. Ngay sau khi đẩy, `gh pr view` báo 2 commit. Đọc lại sau đó: 3 commit | **Không** chặn. Rào epoch phải đặt ở phía nhận (P-4). Dữ liệu PR trễ so với ref, nên phải kiểm trên ref |
| W-2 | GitHub chặn PR trùng | `gh pr create` lần hai cùng head/base, rồi `POST …/pulls` qua REST | gh: exit 1 "already exists". REST: `422 "A pull request already exists"` từ máy chủ | **Có** khi cùng head. Khác epoch (head khác) thì **không** (xem W-1). Đối soát theo tiền tố nhánh của lát |
| W-3 | SIGTERM dừng được nhóm tiến trình | Chạy cục bộ: nhóm tiến trình mới, tiến trình con bỏ qua TERM | Sau `killpg(TERM)` con vẫn sống. Sau `killpg(KILL)` cả nhóm chết và `killpg(0)` trả ESRCH | Đúng như W-3. Chỉ trên cùng máy mới chứng minh được nhóm đã dừng. Worker ở clone hoặc máy khác thì trạng thái là `unknown` |

Dọn sandbox: đã đóng PR #1 và #2. **Chưa xoá được 13 nhánh `xt/t3850/*`** vì guard chặn xoá ref không phải nhánh hiện
tại (`REMOTE_DELETE`). Bị chặn là kết luận (`LOOP-STOP-025`): người xoá tay.

## Quyết định (D-696: duyệt P-1…P-6 như đề xuất)
- **P-1 (điểm 4, W-4): nhận việc bằng ref tên cố định.** Đặt `refs/heads/xt/<plan>/<lát>/r<N>`, không có thời điểm
  trong tên. Nhận `201` là có chủ, nhận `422` là lát đã có chủ, chuyển lát kế. Lỗi mạng hay mã khác thì coi như chưa
  nhận. Bỏ bước "liệt kê lại, sớm hơn thắng". Thời điểm nhận cho `worker_stale_hours` lấy theo Q-1.
- **P-2 (W-4): chưa cần coordinator phát lease cho phần nhận việc**, vì P-1 đã nguyên tử phía máy chủ. Coordinator
  (phiên điều phối) vẫn là nơi duy nhất `reassign` (D-424) và nơi đặt rào ở P-4.
- **P-3 (điểm 2): guard xếp `.autopilot/` của mọi worktree cùng `git-common-dir` vào lớp `evidence`.** Áp cho cả hai
  chiều, worktree tới cây chính và cây chính tới worktree. Đây là lỗ toàn vẹn **của harness hiện tại**: agent ở
  worktree ghi được `.autopilot/` của cây chính, không riêng chuyện song song. Làm thành task guard T-5247, bắt buộc
  xong trước T-3851.
- **P-4 (W-1): rào epoch đặt ở phía nhận.** `loop record` ghi vào `.autopilot/` dùng chung, dưới khoá file, so epoch của
  worktree với epoch hiện hành trong state. Epoch cũ thì exit ≠ 0 và không nhận bằng chứng. Phiên điều phối chỉ nhận PR
  có head là ref của epoch cao nhất (đọc qua `matching-refs`, không qua dữ liệu PR vì dữ liệu PR trễ) và đóng PR của
  lượt cũ.
- **P-5 (điểm 3): đăng ký chủ động.** Một worktree là "song song" chỉ khi state của cây chính có mục cho nó (khoá theo
  `git-dir`, có `assigned`, `base`, `epoch`). Worktree không đăng ký là cây tuần tự với sổ riêng (T-2521): chỉ cảnh báo
  `scope_outside`, không đỏ. Worktree do công cụ agent tạo xử lý theo Q-2.
- **P-6 (điểm 5): "trailer cuối" là commit gần nhất trên `--first-parent` của nhánh lượt có `Xt-Cost-Usd`.** Thấy
  commit merge thì bỏ qua và đọc tiếp. Không có commit nào mang trailer thì chi phí là `null`.

## Câu hỏi đã duyệt (D-696)
Các phương án không được chọn giữ lại để biết đường lùi.
- **Q-1, thời điểm nhận (P-1):** chọn **(a)**, trailer `Xt-Claimed-At` trên commit đầu tiên worker đẩy. Kiểm lại được từ
  GitHub, còn ref thì không mang dấu thời gian. Loại (b) ref đánh dấu riêng, vì thêm một ref mà guard không cho xoá. Loại
  (c) API Events, vì dữ liệu trễ và có thể mất (chưa xác minh).
- **Q-2, worktree do công cụ agent tạo (`.claude/worktrees/agent-*`):** chỉ chạy tuần tự (sổ riêng T-2521, chỉ cảnh báo
  `scope_outside`), **trừ khi đăng ký chủ động** theo P-5. SPEC §2.1 đổi từ cấm tuyệt đối sang "chỉ song song khi đã
  đăng ký". Câu cũ mâu thuẫn với cách harness đang chạy subagent trong worktree agent.
- **Q-3, dọn ref:** chọn **(a)**, giữ ref lượt cũ và ref thua làm lịch sử, `worker status` lọc theo epoch. Đảo ngược
  được và đơn giản. Guard chặn xoá ref nên việc dọn là của người. Loại (b) vì phải nới guard.
- **Q-4:** task guard P-3 (T-5247) đứng **trước** T-3851, ghi ở `sau:` của T-3851.

## Hệ quả
- Đặc tả bản 3 ghi kết quả vào §10 và sửa §2.1 theo Q-2. F-131 chỉ chuyển Approved khi T-5247 (P-3) đã có mã và P-5 đã
  vào §2.1. F-133 chỉ chuyển khi §2.3 và S-410 đã sửa theo P-1, P-4, Q-1 (bỏ "liệt kê lại").
- Đường lùi: ADR này chưa đổi mã. Bỏ đề xuất nào thì đặc tả giữ Draft ở phần đó.
- Còn mở: squash-merge trên GitHub với trailer (đặc tả nói không cần), và worker chạy ở máy khác (W-3 `unknown`). Hai
  điểm này chưa thử, không suy đoán thêm.
