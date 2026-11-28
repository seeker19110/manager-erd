# Đối chiếu "Kế hoạch tối ưu X-Templates" ngày 29/11/2026 với repo

Chủ dự án gửi bản kế hoạch tối ưu (bản 1, ngày 29/11/2026, mốc mã `d08f4a40`). Bản đó có 18 gói P01–P18 và sáu khuyến nghị K01–K06. Tệp này ghi những gì đã kiểm lại trên repo ngày 29/11/2026 ở cùng mốc, và mỗi gói thuộc task nào. Mã P và K là nhãn của bản đề xuất, không phải T-ID hay D-NNN. Kế hoạch thực thi: [PLAN-optimize-2026-11-29](../docs/autopilot/PLAN-optimize-2026-11-29.md).

## 1. Dữ kiện đã kiểm lại (main `d08f4a40`, ngày 29/11/2026)

| Dữ kiện | Bằng chứng | Hệ quả |
|---|---|---|
| T-5067 đã merge ở #919 nhưng ô vẫn trống | `PLAN-upgrade-2026-11-27.md` dòng T-5067; `git log --grep=T-5067` → `d08f4a40` | Đối soát Gate rồi mới đánh dấu (T-5214) |
| T-5069, T-5075 đã vào #890 (`7cab50f2`), ô vẫn trống | `scripts/xt_shard.py`, `scripts/xt_merge_queue.py` có trên main | T-5069 còn phải kiểm ADR và trần dòng `xt.py`, nên chưa đóng được ngay |
| T-5040 (#858) và T-3996 (#746) đã merge một phần, ô vẫn trống | Thân commit #858 ghi "T-5040 giữ mở phần này" | Ghi phần còn lại, không đánh dấu xong |
| T-4007: ruleset tag đã có trên GitHub | `gh api …/rulesets`: 28297769 "release tags" và 28298014 "release tags creation", `target: tag`, `active`, tạo ngày 28/11/2026 | Câu "ruleset tag live chưa có" trong PROGRESS đã lỗi thời. T-4007 còn phải kiểm phạm vi, quyền App và diễn tập |
| `loop record` chỉ ghi cost khi rc = 0 | `scripts/xt.py` `_loop_record`: `if cost and rc == 0:` | Đúng phạm vi T-5010 |
| `context_pack` gộp kích thước tệp trong `bytes.files` | `scripts/xt.py` `_tree_bytes` dùng `os.walk` | Đây là byte của phạm vi tệp, không phải token. Việc tách đơn vị chờ C17 (Revision 4 §0.5, dòng 107) |
| CI có thể huỷ chéo PR | `ci.yml:21` đặt `group: ${{ github.workflow }}-${{ github.head_ref \|\| github.run_id }}`. Cùng mẫu còn ở `pack-web-api.yml`, `framework/templates/ci.yml`, `pack-acceptance.yml`, `dev-preview.yml` | Hai PR khác nhau có cùng tên nhánh (thường là từ fork) dùng chung group. Chưa có sự cố thật nào được đo (T-5216) |
| Chưa có ba tệp test `test_slice_ledger_e2e.py`, `test_slice_export_e2e.py`, `test_skills_spec.py` | `ls tests/` | Ba tệp này thuộc đầu ra của T-5009, T-5011 và T-5113 |

## 2. Gói → nhà

| Gói | Nhà | Cách xử lý |
|---|---|---|
| P01 đối soát | mới: `T-5214` | Đăng ký |
| P02 / P03 / P04 | `T-5009` → `T-5010` → `T-5011` ([PLAN-harden](../docs/autopilot/PLAN-harden-2026-11-24.md)) | Giữ ID. Thêm `T-5215` để chốt hợp đồng đo trong SPEC trước T-5010 |
| P05 bytes | C17 (Revision 4) | Chưa đăng ký. Chờ lịch #11, #12 merge và có số đo chi phí thật |
| P06 symbols | `T-5072` | Giữ ID. Phần schema và fingerprint chờ có ca thật về context cũ |
| P07 handoff | Chưa có nhà | Có điều kiện, xét sau P05 và P06 |
| P08 phục hồi | `T-5120`, `T-5081` | Giữ ID |
| P09 skill | `T-5113` | Giữ ID |
| P10 tinh giản lõi | Chưa có nhà | Có điều kiện, xét sau T-5113 và khi có baseline lúc khởi động |
| P11 baseline A | Revision 4 §0.4, chưa có ID | Đăng ký `T-5218`, sau T-5011 |
| P12 concurrency | mới: `T-5216` | Đăng ký |
| P13 danh tính bằng chứng CI | mới: `T-5217` (chỉ audit) | Đăng ký. Chỉ sửa khi tái hiện được |
| P14 shard và chọn test | L02/C16 | Chưa đăng ký, cùng điều kiện với P05 |
| P15 tách guard | [PLAN-guard-split](../docs/autopilot/PLAN-guard-split-2026-11-22.md) | Giữ chuỗi hiện có |
| P16 host | `T-5118` cùng backlog host | Cần môi trường host thật, tức việc của người |
| P17 tự chủ | `T-5116` | Giữ ID |
| P18 phát hành | `T-5213`, `T-5079`, G7 | Giữ ID. D-610 vẫn hiệu lực |

## 3. Khuyến nghị K01–K06

Ghi vào D-653: nhận K01 (hoàn thiện sổ lát), K02 (thêm trường mới, không đổi nghĩa `bytes`), K03 (dùng lại `xt_guard_profile`) và K06 (tái dùng bằng chứng CI khi đủ snapshot). K04 (kiểm nhận diện skill) để T-5113 và P10 xét. K05 (compact) giữ mốc 400K của repo khung, chỉ thử khi đã có số đo phục hồi.

## 4. Giới hạn

Các số lịch sử trong bản đề xuất, gồm 31 415 B, 55,5 %, 96,2 % và 687,5 giây, giữ nhãn đo, mô phỏng hoặc fixture như báo cáo gốc. Tệp này không đo lại các số đó. Ruleset là ảnh chụp lúc đọc và không gắn với SHA mã.
