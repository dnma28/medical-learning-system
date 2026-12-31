# HỌC 90 trên Windows

## Mở phần mềm

1. Giải nén bản **HOC90-App-Windows-x64.zip** trên Windows 10 hoặc 11, 64-bit.
2. Bấm đúp **HOC90.exe**. Lần đầu, ứng dụng tự giải nén Python và các thành phần đi kèm vào thư mục dữ liệu người dùng.
3. HỌC 90 mở trong cửa sổ riêng của Edge hoặc Chrome nếu có. Nếu trình chạy báo lỗi, mở `%LOCALAPPDATA%\HOC90\launcher.log` để lấy nhật ký. Nếu app báo bản cũ vẫn chạy, khởi động lại Windows rồi mở `HOC90.exe` trong thư mục vừa giải nén.

Bản ZIP dùng cho phát triển có `HOC90-Windows.cmd`. Cách chạy đó cần Python 3.11 và Internet khi cài phụ thuộc lần đầu.

## Học ngay từ cây tri thức

- Chọn **Cây tri thức** ở thanh trên hoặc vào từ **Thư viện**. Tám bài có sẵn nối Toán, Vật lý và Hóa học với cơ thể người và vận động.
- Chọn **Học với gia sư**. App ghép khối của buổi từ bài hiện tại, kiến thức hỗ trợ và các bài nối tiếp. Bạn có thể mở từng ý nền để xem lại.
- Tự trả lời, thử gợi ý theo mức rồi bấm **Mở phần giảng**. Gia sư mở lần lượt bản chất, ví dụ và điều kiện áp dụng. Tự giải thích lại trước khi làm câu chuyển giao.
- Các bài soạn nền kèm liên kết đến đúng mục giáo trình mở OpenStax. Chọn **Dùng sách của mình** ở các bài hỗ trợ nhập nguồn nếu muốn đối chiếu giáo trình riêng. Tính năng **Hỏi thêm bằng Ollama** xuất hiện sau phần giảng nếu bạn muốn dùng model đã cài cục bộ.

## Bắt đầu, tìm nguồn và sửa lỗ hổng

- **Bắt đầu buổi học** mở bài đề xuất, checkpoint hoặc lượt ôn. Vào **Cây tri thức → Lực, cánh tay đòn và mômen** để thử kiểm tra kiến thức nền và mô hình lực 2D.
- Để tìm nguồn, chọn PDF hoặc nhập link PDF Drive đã có quyền đọc. Bấm **Tìm trong PDF** để dò từ khóa trong tối đa 120 trang. Các trang được xếp theo cụm từ trùng khớp. Chọn trang, xem bản gốc, chọn đoạn muốn giữ và xác nhận trước khi mở bài. PDF ảnh có thể cần chuẩn bị lớp văn bản trước.
- Khi ghi lỗ hổng, chọn điểm muốn kiểm tra ở lượt sau. Bài mômen dùng các tình huống khác nhau để kiểm tra trục quay, cánh tay đòn, độ lớn lực hoặc điều kiện áp dụng. Kết quả tự kiểm tra và lịch ôn được giữ theo chủ đề của lộ trình.
- Gói Windows có thể học và tìm trong PDF cục bộ. Đọc Drive trực tiếp cần quyền đọc tài liệu thông qua cấu hình Drive của dự án.

## Tiếp tục ở app khác

Từ màn hình hoàn thành một buổi hoặc trong **Ôn lỗ hổng**, chọn **Tiếp tục ở app khác**.

- **ChatGPT, Gemini hoặc NotebookLM.** Xem nội dung trước khi sao chép. Mở đúng sách trong công cụ bạn dùng, rồi dán câu hỏi vào khung chat. Nội dung có tên sách, ấn bản, vị trí trang và điểm bạn đã ghi.
- **Google Docs.** Tải tệp ghi chú Markdown. Trên máy tính chọn **Tệp → Mở → Tải lên** trong Google Docs rồi chọn tệp. Ghi chú giữ vị trí nguồn và tách câu trả lời của bạn khỏi sách gốc.
- **Anki.** Tạo một thẻ bằng câu hỏi và đáp án bạn đã đối chiếu. Nhập tệp văn bản bằng kiểu thẻ **Cơ bản (Basic)**, dùng cột **Front** và **Back**.
- **Trở về HỌC 90.** Ghi điểm còn muốn thử bằng **Mở lượt thử lại**. Ứng dụng dùng lượt tự kiểm tra đó để cập nhật kết quả và lịch ôn cục bộ. Bạn chủ động sao chép hoặc nhập tệp ở từng app.

## Học từ giáo trình

- Vào **Thư viện**. Chọn file PDF từ máy hoặc nhập link dạng `https://drive.google.com/file/d/…/view` nếu máy đã cấu hình quyền đọc Drive từ backend dự án.
- Nhập **số trang theo vị trí trong PDF** (trang bìa cũng là một trang), rồi bấm **Đọc trang PDF**. Đối chiếu ảnh trang và đoạn trích. Điền tên sách, ấn bản, chương/mục và chủ đề rồi lưu.
- Với PDF ảnh chưa có lớp văn bản, đọc trang gốc và nhập đoạn đã đối chiếu cùng link và trang. HỌC 90 sẽ giữ theo cách nhập thủ công.
- Trong một buổi, thử trả lời trước khi xem nguồn. Bạn có thể tạm dừng đồng hồ, dùng gợi ý theo mức, ghi lỗ hổng và đặt lịch kiểm tra lại.

## Học rút gọn 45 phút

Trong **Thư viện**, chọn **Học 45 phút** ở chủ đề bạn muốn học. Năm chặng lần lượt có mốc **5 phút định hướng, 7 phút tự nhớ, 8 phút liên tưởng, 15 phút đối chiếu sách và 10 phút kiểm tra chuyển giao**. Ghi ví dụ quen thuộc, quan hệ chung và điểm liên tưởng bắt đầu sai. Bạn có thể chuyển thẳng sang đối chiếu nếu chưa tìm được ví dụ phù hợp.

Ở cuối buổi, giải thích cơ chế, nêu điều kiện áp dụng và ngoại lệ, rồi dự đoán điều xảy ra khi đổi một điều kiện trong tình huống mới. Sau khi đối chiếu, tự đánh giá cả ba tiêu chí hoặc ghi điểm còn vướng. Ứng dụng hiện thời gian đã học nếu bạn dùng đồng hồ. Lượt ôn 5 phút đầu được hẹn sau 24 giờ; khi đạt ở lượt đến hạn, lượt kế tiếp nhắm mốc ngày 7 tính từ buổi đầu. Nếu còn vướng, ứng dụng hẹn ôn lại vào hôm sau.

Checkpoint gắn với hồ sơ trình duyệt và địa chỉ `http://127.0.0.1:8765`. Khi mở bằng hồ sơ khác, dùng tệp JSON trong mục **Sao lưu** để chuyển dữ liệu.

## Tùy chọn và lưu dữ liệu

- **AI cục bộ.** Nếu máy đã có Ollama và đã tải model cục bộ, nhập tên xuất hiện trong `ollama list` ở bước tự giải thích sau khi đã đối chiếu PDF. Gợi ý do model tạo cần được kiểm tra với trích dẫn trong đoạn sách.
- **Drive.** Đọc trực tiếp bằng quyền đọc có sẵn của repo, qua Google Application Default Credentials hoặc `MLS_GOOGLE_DRIVE_OAUTH_JSON`. Nếu chưa cấu hình, bạn có thể tải đúng file gốc bằng tài khoản Drive rồi chọn PDF từ máy. Đường dẫn tự điền kèm PDF tải thủ công do người dùng xác nhận; chỉ lượt tải trực tiếp mới được đánh dấu là đã đọc từ Drive.
- **Checkpoint.** Dùng cùng một trình duyệt và cùng địa chỉ 127.0.0.1:8765. Dữ liệu tiến độ nằm trong trình duyệt. Chọn **Sao lưu** để xuất JSON. JSON chứa câu trả lời và đoạn sách, không chứa file PDF. Bản PDF được lưu riêng tại `%LOCALAPPDATA%\HOC90\sources`.
- Đây là hồ sơ cá nhân trên một máy. Backend Supabase và đồng bộ trực tiếp giữa thiết bị cần được thiết lập và kiểm tra riêng. Lịch ôn cục bộ của chế độ 90 phút là 1/3/7 ngày. Cả hai chế độ lưu kết quả tự đánh giá riêng với M0–M7.

## Chạy trong repo đang phát triển

```powershell
.\.venv\Scripts\python.exe -m pip install -e '.[pdf-native,google-drive]'
.\.venv\Scripts\python.exe -m medical_learning_system.desktop.server
```
