# Kiến trúc và roadmap v3

## Ranh giới

```mermaid
flowchart TD
  U[Người học] <--> G[GPT tutor]
  D[Drive / tệp do người học chọn] --> E[Evidence candidates + locator review]
  E --> R[FTS / multi-lens retrieval]
  R --> G
  G --> Q[Question / hint / answer / rubric]
  Q --> L[Append-only learner events]
  L --> M[Mastery + observed errors + due]
  P[Prerequisite proposals] --> G
  K[Medical relation candidates] --> G
  M --> G
  L --> H[Private handoff]
```

- GitHub: code, contracts, tests, tài liệu vận hành; không dữ liệu tự học.
- Google Drive: nguồn gốc có quyền đọc; native Google file đi qua connector
  packet với locator thật. Source Map cũ có thể là công cụ hỗ trợ, không bắt buộc.
- SQLite riêng: runtime local; ứng dụng marker + schema guard chống mở DB legacy.
  Tất cả nguồn hiện hành theo active revision; phiên bản trước vẫn bất biến.
- GPT: trực tiếp dạy, xác nhận rubric và chọn phạm vi, không tự phát hành medical
  truth. Locator review chỉ là attestation kiểm vị trí; medical graph chỉ ứng viên.
- Supabase trong thiết kế đích: dịch vụ trạng thái riêng v3, chưa triển khai.
  Không dùng chung bảng, credential, migration hay quyền ghi legacy.

## Luồng alpha đã triển khai

1. Chọn file/folder → inventory metadata, đọc file/window có giới hạn → packet.
2. Source identity + version + fingerprint (kiểu fingerprint rõ ràng) → revision
   bất biến → chunk có locator/candidate → review lưu nối tiếp.
3. Chọn scope → FTS tiếng Việt có/không dấu + alias Anh–Việt, dedupe đoạn trùng
   và đa dạng nguồn → explore nhiều lăng kính (tối đa 24 kết quả trước dedupe).
4. Tutor kiểm nguồn/hiệu lực → mở câu hỏi duy nhất → hint thực → answer thực →
   đánh giá rubric từng mức. Không tự động chấm. Nếu stale, defer không cấp mastery.
5. Nhánh tiên quyết có lý do và stack quay về exact question/hint; pause/resume
   giữ nguyên state. Event/attempt/assessment bất biến; không cấp M từ exposure.
6. Handoff local JSON private, checksum và revision, không import ngược tự động.

## Lộ trình có cổng nghiệm thu

| Giai đoạn | Deliverable/tiêu chí | Trạng thái |
|---|---|---|
| 1 Tutor chat-first | Test một bài có kiểm nguồn, dừng/tiếp tục đúng câu, người học tự giải thích | implemented; learner validation pending |
| 2 Corpus | Inventory scoped Drive; PDF/OOXML và packet; Việt–Anh/multi-lens; benchmark relevance | Inventory, receipts, private page navigation, bounded GPT packets and reproducible synthetic benchmark implemented. Independent relevance assessment pending |
| 3 Learner | SQLite riêng, rubric, error, due, private handoff | local implementation; learner validation pending |
| 4 Graph | Pedagogical DAG + medical candidate graph; các liên kết dựa trên nguồn | local implementation; no canonical promotion |
| 5 Clinical education | Workflow ca giả lập; stale/current validity gates; rubric transfer | protocol and basic gate; no clinical validation |
| 6 GPT↔backend | Read-only retrieval API và ghi event có auth, idempotency, optimistic revisions | planned; require safe deployment |
| 7 Production | v3-only Supabase schema, RLS, least privilege, versioned migrations, backups, retention | planned; no legacy/prod writes |
| 8 Optimization | FSRS, OCR, vector/hybrid, ranking rerank, graph traversal | Local OCR, reranking and optional supplied vectors implemented. FSRS, embedding models and graph traversal pending |

Điều kiện production: độc lập review đúng commit, unit and integration CI, sandbox
DB v3 mới, no learner data real trong thử nghiệm, security test scope, readback
sau deploy. Không đưa secret, corpus hay dữ liệu cá nhân vào public GitHub/CI.
Sau kiểm thử mới xin duyệt chuyển dữ liệu; làm bản sao read-only, mapping
concept IDs/candidate evidence, báo xung đột, không tái tính mastery không có
event đã xác minh, không overwrite v2 hoặc hợp nhất tự động.

## Khi mở rộng

Không cài đồng thời mọi dependency. Đầu tiên đo truy xuất bằng bộ relevance độc
lập; nếu lỗi không giải được bằng thuật ngữ/ranking, thử pgvector/embedding
ở index riêng có version model, đối chiếu benchmark trước/sau và chi phí, không
dùng embedding làm chân lý. FSRS thay lịch baseline sau khi có đủ dữ liệu đánh
giá thật và validate thời điểm/review rating, không thêm quyền cấp M.
