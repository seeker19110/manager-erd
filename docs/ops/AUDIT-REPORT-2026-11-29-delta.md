# Audit delta 2026-11-29 — `78ad81d..4e2b07a9` (trước cắt 3.37.0)

> Phạm vi: diff tích luỹ từ mốc quét `78ad81dd` tới `main` `4e2b07a9` (156 commit kể từ v3.36.0; 174 tệp ngoài tài liệu, khoảng 28,8K dòng đổi). Chia sáu lô, mỗi lô một lượt `reviewer-alt` chỉ đọc (Opus, độc lập với người viết); mọi phát hiện có lệnh tái hiện trên bản `git archive` riêng, không sửa repo. Kết quả: **1 🔴 đã sửa (AUD-CODE-070, #926)**; 11 🟠 chấp nhận có hạn (D-654); 27 🟢 mở. Sổ: [AUDIT-STATUS](AUDIT-STATUS.md).

| Lô | Phạm vi | 🔴 | 🟠 | 🟢 | Đột biến (bắt/tổng) | Kết luận |
|---|---|---|---|---|---|---|
| A | `.claude/` (guard, hook, settings), `.codex/`, `.agents/` | 0 | 4 | 0 | — (chạy dở) | chưa rà hết (xem dưới) |
| B | `xt.py` phần merge/pr, `xt_merge_intent.py`, `xt_merge_queue.py` | 0 | 1 | 5 | 48/59 | rà hết phần merge |
| B2 | `xt.py` phần design/loop, static-check, `.pyz`, doctor, `_review_debt_since`, `rehearsal` | 0 | 0 | 2 (+1 trùng C) | 9/9 | rà hết phạm vi giao |
| C | `scripts/xt_checks/` (18 tệp, mới hoàn toàn), `check-links.py` | 1 | 4 | 8 | 71/81 | rà hết mã |
| D | các script còn lại (`xt_cpu_share`, `install`, `xt_design`, `xt_acceptance`, `dev-task.sh`…) | 0 | 1 | 6 | 54/67 | rà hết hunk |
| E | `framework/templates/` (mã/cấu hình), `.github/`, `tests_e2e/`, phụ thuộc | 0 | 1 | 5 | — | rà hết, trừ bộ test verify-render đầy đủ |

## 🔴 đã sửa
- **AUD-CODE-070** (lô C): `static-check pii-vn` không nhận tiêu đề/khoá tiếng Việt có dấu hay có khoảng trắng, tên tiếng Anh thông dụng và SĐT tách nhóm — cổng quyền riêng tư cho qua dữ liệu cá nhân. Sửa ở #926; test mới đỏ trên mã cũ.

## 🟠 chấp nhận có hạn (D-654)
| ID | Lô | Điều tìm thấy | Hạn |
|---|---|---|---|
| AUD-HAR-595 | A | `.pyc` không nguồn trong `scripts/` được nạp trước stdlib, làm `merge-check` giả → guard cho merge; rào AUD-HAR-573 chỉ phủ `__pycache__` | 2026-12-15 |
| AUD-HAR-596 | A | Hook `PreSkillShellCommand` đọc PowerShell như bash; `Remove-Item -Recurse -Force ~` lọt, tài liệu ghi là chặn | 2026-12-15 |
| AUD-HAR-600 | A | Có từ trước: `find .. … \| xargs rm` (điểm bắt đầu là tổ tiên gốc) không tính tệp hàng rào | 2026-12-31 |
| AUD-HAR-601 | A | Có từ trước: `git tag $V` tạo tag phiên bản qua biến lọt (update-ref đã chặn) | 2026-12-31 |
| AUD-CODE-071 | B | Hàng merge: PR chờ review mà BEHIND giữ đầu hàng vô hạn (verdict `update` che `review`) | 2026-12-31 |
| AUD-HAR-597 | C | `static-check` quét thư mục bỏ im lặng symlink và thư mục không đọc được | 2026-12-31 |
| AUD-A11Y-012 | C | MOT003 bỏ sót hoạt ảnh chớp < 0,34 s khi thời lượng đứng sau `infinite` | 2026-12-31 |
| AUD-CODE-072 | C | i18n không kiểm ICU của catalog nguồn; nguồn hỏng tắt LOC004 | 2026-12-31 |
| AUD-TEST-159 | C | Sáu luật eval-report sống sót đột biến (các luật che nhau) | 2026-12-31 |
| AUD-CODE-073 | D | Hồi quy #914: JUnit có `record_property` bị từ chối → `acceptance_lock` FAIL oan | 2026-12-31 |
| AUD-A11Y-013 | E | verify-render reflow bỏ qua chữ của `::before`/`::after` bị cắt | 2026-12-31 |

Hai mục guard (595, 596) làm ngay sau phát hành. Nhóm SEC đã hết dải ba chữ số (AUD-SEC-999): các phát hiện bảo mật mới ghi ở HAR (guard) hoặc CODE (bộ kiểm), mức giữ nguyên.

## 🟢 mở
27 mục AUD-CODE-074…084, AUD-HAR-598/599, AUD-DOC-339/340, AUD-TEST-160…170, AUD-A11Y-014 (chi tiết từng dòng trong sổ). Gồm cả 1 🟢 từ review #924.

## Đã kiểm và bác
Lô A 11, B 10, B2 13, C 11, D 11, E 12 ca. Đáng chú ý: không có injection biểu thức trong workflow, mọi action ghim SHA đủ 40 ký tự, `npm audit` 0 lỗ hổng; merge ghim head, verdict `pr next`/`merge-check`, dấu review và khoá state không có lỗi chặn; `_review_debt_since` chạy thật trên repo (3 SHA quét, 239 tệp) và 5 đột biến bị bắt.

## Chưa rà (không khai đã rà hết)
- Lô A: `guard.py` phần pflag (`_short_cluster`/`_parse_opts`) mới rà một phần; chưa thử `_xt_inproc_*`, `_restore_*`/`_extract_*`/`_interp_literal_ask` sau khi đổi sang `_fence_why`, `_unknown_where`; chưa đọc diff `test_guard_fuzz`, `test_guard_default_deny`, `test_guard_signoff4…6`, `test_guard_feedback1023`, `test_guard_audit1019`; đột biến M6–M28 chưa có kết quả. Nghi ngờ chưa xác nhận: sáu đột biến của kiểm đích merge (host, `--input`, `env -i`) sống trên bảy mô-đun test merge.
- Lô B/B2: các hunk `xt.py` deploy/dev-preview, ci-triage, compose, release-sign/merge-watch, model vendor/`review_config`, steward chỉ đọc lướt.
- Lô C/D: test mới đánh giá bằng đột biến, không đọc từng dòng; chưa chạy trên Windows/macOS.
- Lô E: bộ `verify_render.test.mjs` đầy đủ bị cắt sau ~27 ca vì quá giờ (phần reflow 25 ca chạy hết); `pr-review`/`tag-app` chỉ rà tĩnh. Nghi ngờ chưa tái hiện: `pr-review.yml` lấy `head.sha` rồi mới lấy diff bằng lời gọi riêng (push xen giữa → kết luận gắn SHA cũ).
