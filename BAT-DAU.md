# HỌC 90 trên Windows

## Mở phần mềm

1. Giải nén ZIP hoàn toàn. Mở thư mục vừa giải nén.
2. Bấm đúp **HOC90-Windows.cmd**. Lần đầu cần Python 3.11 và Internet để tự thiết lập môi trường. Các lần học từ PDF đã tải có thể chạy ngoại tuyến.
3. Trình duyệt sẽ mở HỌC 90. Nếu tab chưa mở, truy cập http://127.0.0.1:8765. Giữ cửa sổ chạy HỌC 90 trong khi học. Bạn có thể đóng nó sau khi thoát buổi học hoặc tạm dừng đồng hồ.

## Học từ giáo trình

- Vào **Thư viện**. Chọn file PDF từ máy hoặc nhập link dạng `https://drive.google.com/file/d/…/view` nếu máy đã cấu hình quyền đọc Drive từ backend dự án.
- Nhập **số trang theo vị trí trong PDF** (trang bìa cũng là một trang), rồi bấm **Đọc trang PDF**. Đối chiếu ảnh trang và đoạn trích. Điền tên sách, ấn bản, chương/mục và chủ đề rồi lưu.
- Với PDF ảnh chưa có lớp văn bản, đọc trang gốc và nhập đoạn đã đối chiếu cùng link và trang. HỌC 90 sẽ giữ theo cách nhập thủ công.
- Trong một buổi, thử trả lời trước khi xem nguồn. Bạn có thể tạm dừng đồng hồ, dùng gợi ý theo mức, ghi lỗ hổng và đặt lịch kiểm tra lại.

## Tùy chọn và lưu dữ liệu

- **AI cục bộ.** Nếu máy đã có Ollama và đã tải model cục bộ, nhập tên xuất hiện trong `ollama list` ở bước tự giải thích sau khi đã đối chiếu PDF. Gợi ý do model tạo cần được kiểm tra với trích dẫn trong đoạn sách.
- **Drive.** Đọc trực tiếp bằng quyền đọc có sẵn của repo, qua Google Application Default Credentials hoặc `MLS_GOOGLE_DRIVE_OAUTH_JSON`. Nếu chưa cấu hình, bạn có thể tải đúng file gốc bằng tài khoản Drive rồi chọn PDF từ máy. Đường dẫn tự điền kèm PDF tải thủ công do người dùng xác nhận; chỉ lượt tải trực tiếp mới được đánh dấu là đã đọc từ Drive.
- **Checkpoint.** Dùng cùng một trình duyệt và cùng địa chỉ 127.0.0.1:8765. Dữ liệu tiến độ nằm trong trình duyệt. Chọn **Sao lưu** để xuất JSON. JSON chứa câu trả lời và đoạn sách, không chứa file PDF. Bản PDF được lưu riêng tại `%LOCALAPPDATA%\HOC90\sources`.
- Đây là hồ sơ cá nhân trên một máy. Backend Supabase và đồng bộ trực tiếp giữa thiết bị cần được thiết lập và kiểm tra riêng. Lịch ôn cục bộ là 1/3/7 ngày theo tự đánh giá và không tự gán M0–M7.

## Chạy trong repo đang phát triển

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[pdf-native,google-drive]'
.\.venv\Scripts\python.exe -m medical_learning_system.desktop.server
```
