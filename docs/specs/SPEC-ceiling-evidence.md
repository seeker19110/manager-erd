# SPEC-ceiling-evidence — Hợp đồng bằng chứng tag-drill, pilot, rollout và bộ kiểm máy đọc

| Trường | Giá trị |
|---|---|
| ID tính năng | `T-5024` (phần máy làm được của `T-5020`, `T-5017`, `T-5018`) |
| Trạng thái | Approved for implementation (phiên chính tự duyệt, ADR-0008) |
| Phiên bản | 1.0 |
| Kế hoạch | [`PLAN-harden-2026-11-24.md`](../autopilot/PLAN-harden-2026-11-24.md) |
| Mã | `tests_e2e/verify_ceiling_evidence.py` (chỉ stdlib) · `tests/test_ceiling_evidence.py` |

## 1. User story
Là chủ dự án, tôi muốn ba việc cần quyền hoặc môi trường ngoài (diễn tập ruleset tag, pilot UI, nâng cấp năm dự án đích)
chỉ được tick khi có bằng chứng thật mà máy đọc và đối chiếu được, để không ai đóng việc bằng lời khai.

## 2. Phạm vi
- Có: hợp đồng JSON ba loại bằng chứng, bộ kiểm có ca tốt/xấu, đối chiếu live qua API **chỉ đọc**.
- Không: tạo dữ liệu diễn tập, pilot hay rollout giả (không có tệp bằng chứng nào được thêm cùng SPEC này); không thay
  Gate hoàn tất của `T-5020`/`T-5017`/`T-5018` (chúng vẫn cần chủ mở khoá, rồi chạy bộ kiểm này với tệp thật).

## 3. Giao ước chung
- Lệnh: `python3 tests_e2e/verify_ceiling_evidence.py {tag-drill|pilot|rollout} <tệp.json> [--registry P] [--offline]`.
  Mã thoát 0 = đạt, 1 = chưa đạt (lý do ở stderr).
- Mặc định **đối chiếu live** bằng `gh api --method GET`; không có thao tác ghi nào. `--offline` chỉ kiểm cấu trúc và
  in rõ "CHƯA đối chiếu live"; Gate hoàn tất của task gốc phải chạy không có `--offline`.
- Mọi tệp có `schema: 1`, `kind`, `repo` (`owner/name`), `captured_at` (UTC `YYYY-MM-DDTHH:MM:SSZ`). Chuỗi rỗng, kiểu
  sai, thiếu khoá, SHA không đủ 40 hex, digest không đủ 64 hex đều đỏ.
- Nguồn live lỗi, mất mạng hoặc trả phản hồi không phải object thì đỏ, không bao giờ coi là "không có gì để so".

## 4. `tag-drill`
Trường: `identity {login, permission}`, `ref`, `head` (SHA của tag), `ruleset {id, enforcement: "active"}`,
`operations[]` đúng sáu phần tử, mỗi cặp (`create|update|delete`) x (`tag|asset`) một lần, mỗi phần tử có `ref` trùng
`ref`, `command`, `at`, `exit_code` (số nguyên), `expected` = `observed` = `denied`, và `exit_code` khác 0.
Live: ruleset `active`; `git/ref/<ref>` trả đúng `head`; `GET /user` trả đúng `identity.login`.
Không thao tác nào được nhắm vào bản phát hành đang dùng ngoài việc bị chặn (việc thao tác thuộc người mở khoá).

## 5. `pilot`
Trường: `head`, `digest`, `stages[]` đúng thứ tự `brief, options, prototype, ui_gate, task_trial, production, rollback,
monitoring`; `receipts.production` và `receipts.rollback` cùng `subject.head`/`digest` với pilot; `ci` (repo, head khớp,
`success`); `browser` (`passed`, cùng head/digest); `slice_ledger {head, slice}` cùng head; `testers[]` mã dạng
`tester-<8 hex>` (ẩn danh); `incidents[]`.
- Giai đoạn `ok` cần `at` và `source`; chưa có sự kiện thì `no_events`, cửa sổ chưa đóng thì `window_open`, đều với
  `at: null`. `monitoring` chưa `ok` mà `incidents` không rỗng thì đỏ (không tạo incident giả).
- Live: mọi check-run ở `head` của repo là `success` và có ít nhất một.

## 6. `rollout`
Trường: `release {tag, version, head, artifact_sha256}`; `repos[]` mỗi repo có `pr {number, merged: true, head}`,
`ci {head = pr.head, conclusion: success}`, `manifest {version, hash}` khớp `release.version`/`artifact_sha256`.
Tập `repos[].repo` phải **bằng đúng** tập `products[].repo` của `docs/ops/registry.json` (hoặc `--registry`): thiếu một
repo là chưa đạt, repo thừa hoặc trùng cũng đỏ.
Live: release có tag đã khai; `git/ref/tags/<tag>` trả `release.head`; mỗi PR đã merge với head đúng; check-run ở head
xanh.

## 7. Kiểm thử
`tests/test_ceiling_evidence.py` phủ 100 % dòng và nhánh của bộ kiểm: ca tốt cả ba loại (offline và live), từng khoá
thiếu/sai kiểu, identity/head/digest lệch, thao tác thiếu/trùng/không bị chặn, `no_events`/`window_open` hợp lệ và incident
giả, tập repo lệch registry, từng phản hồi live lệch hoặc lỗi nguồn, CLI (mã thoát, JSON hỏng, tệp thiếu, đường dẫn Unicode)
và nguồn mặc định chỉ gọi `gh api --method GET`.
