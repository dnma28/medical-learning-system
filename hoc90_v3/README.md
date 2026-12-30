# HỌC 90 v3 · Medical Learning OS

**3.0.0-alpha.3 — GPT-first, learner-first, source-grounded.**

Phiên bản thử nghiệm cách ly trong `hoc90_v3/` trên nhánh
`feat/hoc90-v3-gpt-first`. Không sửa MLS v0.10.1, chương trình đã duyệt, KG v5,
Supabase, thư mục Drive hoặc workflow cũ. Triển khai production và chuyển dữ liệu
cũ không thuộc alpha. Không cần chờ 16 giáo trình.

## Bắt đầu bằng GPT (khuyến nghị cho người học)

1. Tạo ChatGPT Project riêng **HỌC 90 v3** (hoặc dùng GPT có quyền đọc repo).
2. Thêm nội dung [PROJECT_INSTRUCTIONS.md](PROJECT_INSTRUCTIONS.md) vào hướng dẫn
   Project hoặc file nguồn và yêu cầu GPT đọc file này đầu tiên.
3. Chỉ định thư mục tài liệu học tập Google Drive bạn có quyền truy cập. Không
   tải textbook, trích đoạn hay phiếu riêng lên repo public.
4. Nói: `HỌC 90: học cơ chế lọc cầu thận từ kho tài liệu mình đã chọn`.
5. Tiếp tục, ôn tập, đào sâu hoặc chuyển GPT bằng phiếu riêng. Không giả định
   ChatGPT có API hoặc DB v3: chat-first và runtime là hai chế độ rõ ràng.

Đọc [bản đồ liên môn](docs/LEARNING_MAP.md) theo nhu cầu, không nạp toàn bộ vào GPT
mỗi lượt. [Architecture/roadmap](docs/ARCHITECTURE.md) mô tả phần đã chạy và phần
chưa triển khai; [Integration](docs/INTEGRATION.md) hướng dẫn backend/nguồn riêng;
[Evaluation](docs/EVALUATION.md) là kế hoạch nghiệm thu.

## Tra cứu theo trang và đối chiếu nhiều nguồn

Nếu có bộ chỉ mục riêng, thêm hướng dẫn gia sư và chỉ mục trang vào Project riêng.
GPT có thể dùng bảng tra Markdown kể cả khi không chạy Python. Khi có môi trường
chạy mã, thử truy vấn nhiều khái niệm sau ở thư mục gốc của repo.

```bash
python -m hoc90_v3 nav-search "$HOME/h90-private/HOC90_v3_Chi_muc_trang.json" "lọc cầu thận áp suất thẩm thấu" --limit 4
```

Đọc [cách tạo chỉ mục và gói GPT](docs/NAVIGATION.md),
[quy trình Drive](docs/DRIVE_CORPUS.md), [bộ đọc](docs/DOCUMENT_PARSING.md)
và [đánh giá truy xuất](docs/RETRIEVAL_V3.md).
Kiểm tra quyền và mở trang gốc trước khi dùng làm dẫn chứng. Chỉ mục tĩnh
không tự cập nhật khi đổi tệp.

## Chạy runtime cục bộ

Python 3.10+ có SQLite FTS5. Không LLM API key hoặc DB cloud. Chạy tại **gốc repo**.

```bash
python -m unittest discover -s hoc90_v3/tests -v
python -m hoc90_v3 --help

# PRIVATE_DB là đường dẫn riêng nằm ngoài Git; ví dụ ở thư mục home.
# Windows PowerShell: chọn đường dẫn tương ứng thay vì `$HOME` của shell POSIX.
python -m hoc90_v3 --db "$HOME/h90-private/v3.sqlite" ingest-local hoc90_v3/examples/synthetic_source.md --source-id sample
python -m hoc90_v3 --db "$HOME/h90-private/v3.sqlite" search "áp suất" --scope sample
python -m hoc90_v3 --db "$HOME/h90-private/v3.sqlite" explore hoc90_v3/examples/explore.json
python -m hoc90_v3 --db "$HOME/h90-private/v3.sqlite" concept fictional-pressure --vi "Áp suất giả định" --en "Fictional pressure" --domain "synthetic"
python -m hoc90_v3 --db "$HOME/h90-private/v3.sqlite" start --learner demo --goal "Thử phần mềm, không học y khoa từ fixture" --concept fictional-pressure --scope sample
```

Tất cả ví dụ là giả lập để thử phần mềm. Không có learner data thật hoặc nội dung
sách trong Git. Lấy session ID và evidence ID từ kết quả thật; không bịa.
Các lệnh tiếp theo và packet JSON được giải thích tại [Integration](docs/INTEGRATION.md).

## Các năng lực alpha

| Khối | Trạng thái |
|---|---|
| GPT tutor | Hướng dẫn vận hành độc lập, điều phối What/Why/How/When, top-down/bottom-up |
| Evidence engine | Metadata/cửa sổ đọc, version fingerprint, định vị, candidate/review/stale |
| Truy xuất | SQLite FTS5, chuẩn hóa dấu Việt, từ đồng nghĩa Việt–Anh mở rộng, 1–6 lăng kính |
| Nguồn | Văn bản, HTML/EPUB, DOCX/PPTX/XLSX, PDF với PyMuPDF, OCR và vùng hình/bảng tùy chọn |
| Drive | API chỉ đọc trên folder/file cụ thể, cần credential người dùng; connector chat là lựa chọn khác |
| Mạng tri thức | Khái niệm, tiên quyết không vòng, quan hệ y khoa ở trạng thái ứng viên; không auto-promote |
| Learner | Câu hỏi chính xác, nhánh/điểm quay về, lời gợi ý, câu trả lời, rubric M0–M7, lỗi thật, lịch ôn |
| Bộ nhớ | SQLite v3 riêng, event bất biến, private snapshot H90/3 và readback |
| Đánh giá | Kiểm thử giả lập + CLI retrieval gold evaluation; không hàm ý hiệu quả học thật |
| Chưa triển khai | Production DB/API/cloud, FSRS, transcript tự động, mô hình embedding tích hợp, xác minh y khoa tự động, sync GPT↔backend, di chuyển dữ liệu cũ |

FTS5 dùng từ khóa có mở rộng thuật ngữ. Chế độ hybrid nhận vector do người vận hành cung cấp riêng. Locator review là xác nhận thủ công đã xem vị trí nguồn, không
chứng minh một mệnh đề đúng. Đánh giá rubric do tutor cung cấp, không phải chấm
AI tự động đã được thẩm định. M0–M7 không tự tăng từ đọc nguồn.

## Nguyên tắc dữ liệu

DB v3 không được mở/đổi tên từ DB cũ. Chỉ tài liệu mẫu tổng hợp và mã ở Git.
Nguồn chọn, metadata, đoạn trích, hiện trạng người học, trả lời, credential và
handoff đều riêng tư. Không dùng output CLI trong issue/CI log. Handoff checksum
không xác thực tác giả; không import đè learner state. Không gộp/triển khai khi
chưa có duyệt độc lập và kiểm thử đúng commit.

## Alpha 3

- [Dạy tích hợp và learning loop](docs/TEACHING.md), với tra cứu theo vai trò
  `python -m hoc90_v3.lesson`.
- [Đọc hình gốc, cắt vùng và OCR](docs/VISUAL.md).
- [Đồng bộ Drive định kỳ vào DB riêng](docs/SYNC.md). `hoc90_v3.refresh` cập nhật
  chỉ mục trang tĩnh khi có manifest đầy đủ và bản gốc đã kiểm tra.
- [Đọc tiến độ và sao lưu](docs/PROGRESS.md). ChatGPT có thể tiếp tục qua checkpoint
  riêng hoặc runtime đã kết nối. Chưa triển khai dịch vụ GPT↔DB/Supabase trực tuyến.
