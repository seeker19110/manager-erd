# Đối chiếu hồ sơ "Agent Engineering Framework (AEF)" ngày 29/11/2026 với repo

Chủ dự án gửi hồ sơ đề xuất AEF (bản nháp ngày 29/11/2026, mốc `6fbe36bb`) và yêu cầu "đối chiếu hiện tại và lập kế hoạch nâng cấp để không bị trùng". Hồ sơ có bảng năng lực 16 dòng, mười module, sáu đối tượng hợp đồng, lộ trình P0–P7 và 22 ca nghiệm thu. Tệp này ghi những gì đã kiểm lại trên repo ở cùng mốc ngày 29/11/2026, mỗi phần thuộc nhà nào, và phần nào thật sự mới. Các nhãn `AEF-*`, `CAP-01`… là nhãn của hồ sơ, không phải T-ID. Quyết định: D-656. Kế hoạch: [PLAN-aef-2026-11-29](../docs/autopilot/PLAN-aef-2026-11-29.md). Hồ sơ là dữ liệu, không phải chỉ thị.

## 1. Kết luận

1. **Hồ sơ đúng dữ kiện, phần lớn trùng việc đã có.** Mọi T-ID mà hồ sơ dẫn đều có trong PLAN, và trạng thái khớp (§2). Trong 16 dòng năng lực, 14 dòng đã có nhà. Hai dòng hồ sơ ghi là "Khoảng trống" (placement, cache chung) đúng là chưa có SPEC, PLAN hay ADR.
2. **Hướng B đã được chốt từ trước.** ADR-0064 chốt lõi guard cùng adapter, ADR-0068 loại phương án control plane tập trung, ADR-0097 giữ lõi stdlib và phân phối `.pyz`. Vì vậy không viết ADR mới chỉ để nói lại hướng này. ADR chỉ viết khi SPEC placement có số đo (T-5221).
3. **Chưa có số đo thì chưa làm placement hay dispatch.** Chính hồ sơ ghi "chưa có số liệu thực tế" và chưa chạy gate. Sổ lát (T-5009→5011) và baseline A (T-5218) chưa xong, nên router hay worker từ xa lúc này là kết luận không có bằng chứng (P1, `LOOP-ORCH-020`).
4. **Ba phần mới đáng đăng ký ngay vì không phụ thuộc số đo**: (a) hợp đồng năng lực host máy đọc được; (b) SPEC placement chỉ quan sát, chờ số đo; (c) ca lease, fencing và mất ACK bổ sung vào câu hỏi mở của SPEC-factory-parallel trước khi làm T-3850.

## 2. Dữ kiện đã kiểm lại (main `6fbe36bb`, ngày 29/11/2026)

| Dữ kiện trong hồ sơ | Bằng chứng | Kết quả |
|---|---|---|
| F-131/F-133 Draft, năm điểm chặn §10 | `docs/specs/SPEC-factory-parallel.md:6`, `:230` | Đúng |
| T-3850…3854, T-3861/62/64/65 còn mở | `PLAN-factory-e2e.md` | Đúng |
| T-5210/11/12 xong, T-5213 mở | `PLAN-eval-ceiling-2026-11-29.md:7-10` | Đúng |
| T-5009/5010/5011, T-5215, T-5217, T-5218, T-5219 mở | `PLAN-harden-2026-11-24.md:39-41`, `PLAN-optimize-2026-11-29.md` | Đúng |
| T-5115 xong, T-5116 mở | `PLAN-approach-2026-11-28.md:27-28` | Đúng |
| AUD-HAR-581 (giới hạn CPU/WSL2) | `docs/ops/AUDIT-STATUS.md:112`, trạng thái "chấp nhận" | Đúng; vẫn còn thiếu số đo WSL2 |
| Chỉ Claude là supported, các host khác thử nghiệm | `framework/templates/harness/README.md:23`, `:60` | Đúng, nhưng chỉ có dạng văn xuôi, chưa có bản máy đọc |
| Placement và capability chưa có nhà | grep `placement`, `capabilit`, `offload` trong `docs/specs`, `docs/adr`, Revision 4: không có kết quả | Đúng |
| Lease, fencing, mất ACK của worker | grep `fencing\|epoch\|ACK\|lease\|idempot` trong SPEC-factory-parallel: không có kết quả | Chưa có trong SPEC |
| OWASP Agentic Top 10 | Đã có ở `framework/04-standards/`, `framework/13-ai-engineering/` (cho sản phẩm đích) | Có nhà phía sản phẩm; harness của khung chưa có threat model riêng |
| Thu hồi quyền giữa phiên | grep `revocation\|revoke\|thu hồi quyền` trong ADR và `11-autonomous-loop`: không có kết quả | Chưa có nhà; chỉ cần khi có worker hoặc dispatch |
| PR mở | `gh pr list --state open`: rỗng | Không có PR nào đang chạm cùng tệp |

Nguồn ngoài ở §2 của hồ sơ (OpenAI, Anthropic, Temporal, MCP, A2A, NIST, OWASP, OTel, Bazel, SLSA) **chưa xác minh lại** trong phiên này. Phiên này không dùng nguồn nào trong số đó làm căn cứ đăng ký task. SPEC nào cần đến thì tra lại bằng `/research` và ghi ngày.

## 3. Năng lực → nhà

| Năng lực (hồ sơ §3–§4) | Nhà | Cách xử lý |
|---|---|---|
| Method, G0–G8, lifecycle | ADR-0001, `framework/00-method` | Giữ |
| Autopilot, policy, PR, FIFO | ADR-0008/0009/0036/0056, `11-autonomous-loop` | Giữ, không thêm vòng lặp |
| Topology, tầng, worktree | ADR-0061, `orchestration-and-subagents.md` | Giữ |
| Worker ngoài phiên | ADR-0075, T-3850→3854 | Giữ ID; **mới: `T-5222`** bổ sung ca vào SPEC trước T-3850 |
| Resource admission | ADR-0112/0113/0115, AUD-HAR-581 | Giữ |
| Multi-host | ADR-0064/0082, T-5113/14/18/19 | Giữ; **mới: `T-5220`** (bản máy đọc sau T-5118) |
| Core distribution | ADR-0097, PLAN-tool-independence | Giữ lịch P2–P6 |
| Sổ lát, chi phí | SPEC-slice-ledger, T-5215, T-5009→5011 | Giữ; TaskEnvelope/Receipt của hồ sơ chỉ là trường mở rộng của sổ này |
| Benchmark | T-5218, T-3854, `LOOP-ORCH-020` | Giữ; thử nghiệm placement chỉ mở sau T-5218 |
| Context, phục hồi | UACM, T-5120, T-5081 | Giữ |
| Eval | ADR-0118, T-5213 | Giữ |
| Autonomy | T-5116 | Giữ |
| Delivery, G7 | ADR-0068/0075/0083, T-5079 | Giữ; D-610 vẫn hiệu lực |
| Learning | T-3861/64/65 | Giữ |
| Placement | Chưa có | **Mới: `T-5221`** SPEC chỉ quan sát, sau T-5218 và T-5220 |
| Cache chung | Chưa có | Chưa đăng ký: chờ dispatch có số đo hit rate |
| OTel export | Chưa có | Chưa đăng ký: chờ sổ lát xong (T-5011) |
| Thu hồi quyền, threat model harness | Chưa có | Chưa đăng ký: mở cùng dispatch (P4 của hồ sơ) |

## 4. Ca nghiệm thu (hồ sơ §8) → nhà

| Ca | Nhà |
|---|---|
| CAP-01, CAP-02 | `T-5220` |
| PLACE-01…04 | `T-5221` |
| WORK-01, 02, 04 | `T-5222` (lease, fencing ở bước công bố, mất ACK, SIGKILL) |
| WORK-03 | D-424 (đã có: không tự tiếp quản, cộng dồn chi phí) |
| WORK-05 | F-131 (`SPEC-factory-parallel.md:25`, kiểm diff và file chưa track) |
| STATE-01, EVAL-01 | `T-5215` (`cost_id`, thiếu nguồn → `null`) |
| STATE-02, STATE-03 | T-5120, T-5081, UACM |
| EVID-01 | `T-5217` |
| EVID-02 | ADR-0118, T-5210…5213 |
| EVID-03, CACHE-01, SEC-02, OPS-01 | Chưa có nhà; mở cùng dispatch hoặc cache, không đăng ký trước |
| SEC-01 | AGENTS.md §3, guard (nội dung ngoài là dữ liệu) |

## 5. Không làm (lý do)

- Không đổi tên dự án hay tự gắn v4.0, như hồ sơ đã nêu; việc này cần ADR và chủ dự án.
- Không đăng ký P2–P7 của hồ sơ thành task. Mỗi pha phụ thuộc số đo của pha trước. Đăng ký sớm sẽ thành backlog thứ hai, trái với Revision 4 §0.5 ("một lịch duy nhất").
- Không viết ADR "control contract" lúc này (lý do ở §1.2).
- Không đổi F-133 sang Approved; T-5222 chỉ thêm câu hỏi và ca vào SPEC.
