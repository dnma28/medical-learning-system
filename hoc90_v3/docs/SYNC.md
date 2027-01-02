# Đồng bộ thư mục học từ Drive vào SQLite v3

Tác vụ này dùng tài khoản Drive **chỉ đọc** và chạy trên máy riêng. Đích là cơ sở dữ liệu v3 cho `gpt-context`. Tác vụ không ghi lên Drive, không gửi sách cho GPT, không đẩy dữ liệu lên GitHub, không cập nhật bản JSON tĩnh và không mở dịch vụ mạng.

## Thiết lập

Dùng Python 3.10 trở lên có SQLite FTS5. Cài các gói tùy chọn sau từ thư mục gốc kho mã.

```bash
python -m pip install google-api-python-client google-auth "pymupdf>=1.26,<2"
```

Cấu hình Application Default Credentials trên máy riêng cho Drive API với quyền `https://www.googleapis.com/auth/drive.readonly`. Chỉ cấp khả năng đọc nguồn học tập cần thiết. Kết nối Drive trong ChatGPT không tự cấp thông tin đăng nhập cho máy này. Đặt thư mục DB, tệp xác thực và vùng tạm bên ngoài Git. Chọn ID thư mục học tập trong URL Drive, không dùng ID của toàn bộ Drive.

```bash
DB="$HOME/h90-private/v3.sqlite"
ROOT_ID="YOUR_SELECTED_FOLDER_ID"
python -m hoc90_v3.sync --db "$DB" --roots "$ROOT_ID" --once --dry-run
python -m hoc90_v3.sync --db "$DB" --roots "$ROOT_ID" --once
python -m hoc90_v3 --db "$DB" corpus-status --roots "$ROOT_ID"
```

Chạy thử vẫn đọc metadata trên Drive. Khi đã có DB, cần đủ dung lượng tạm cho bản sao SQLite riêng, tự dọn sau khi lập kế hoạch. Chạy thử không tải nội dung tệp và không ghi kết quả vào DB thật.

## Tự động

```bash
python -m hoc90_v3.sync --db "$DB" --roots "$ROOT_ID" --every-minutes 60
```

Chạy ngay rồi nghỉ 60 phút sau mỗi lượt. Giữ tiến trình và máy hoạt động. Dừng bằng Ctrl+C. Sau khi khởi động lại máy, có thể dùng bộ lập lịch của hệ điều hành chạy lệnh `--once` theo giờ, đặt thư mục làm việc tại gốc kho mã và tránh hai tiến trình đồng thời trên cùng DB. Cần chọn cùng phạm vi và cấu hình bộ đọc ở các lượt.

Mặc định mỗi lượt kiểm kê đệ quy tối đa 10.000 mục thuộc các thư mục chỉ định, bỏ qua lối tắt. Tác vụ ưu tiên nguồn chưa xử lý hoặc chờ lâu, chỉ tải tệp còn thiếu dữ liệu, tối đa 4 tệp và 20 cửa sổ tổng cộng. Mỗi cửa sổ có tối đa 20 trang PDF hoặc một tệp định dạng khác. Để tăng tốc lần đầu trên máy đủ dung lượng, dùng `--max-files 10 --max-windows 100 --width 50`. Tệp PDF tối đa 2 GiB, tệp khác tối đa 40 MiB. Drive vẫn phải chuyển trọn tệp gốc khi cần trang mới. Nhiều cửa sổ của cùng tệp trong một lượt dùng chung một lần tải.

Chọn `--pdf-visuals` để lấy gợi ý vùng hình, chú thích và bảng. Chọn `--pdf-ocr --ocr-language eng+vie` khi đã có dữ liệu Tesseract tương ứng. Với các tùy chọn này giữ `--width` từ 1 đến 20. Chọn ngay từ đầu vì thay bộ đọc trên một bản đang hoạt động cần xem xét lập chỉ mục lại. Dùng [công cụ xem hình](VISUAL.md) để mở trực tiếp trang cần kiểm chứng.

## Đọc kết quả

- `SCAN_OK` xác nhận quét metadata thành công. Xem `pending_files` đầu lượt và `coverage` cuối lượt để đánh giá phần đã lập chỉ mục. Tên sách, nội dung và ID được loại khỏi báo cáo tổng.
- `unavailable_files` gồm lối tắt, quyền tải chưa xác nhận, định dạng chưa hỗ trợ và tệp vượt giới hạn. Google Docs, Sheets và Slides cần quy trình đọc bản gốc riêng.
- `empty_windows` cần xem hình gốc. Trang trắng có biên nhận đã thử vẫn được ghi là thiếu chữ. Tác vụ không tự cấp trạng thái đã kiểm chứng.
- `review_files` cần xem lại cấu hình bộ đọc, dữ liệu ảnh hoặc khôi phục nguồn đã mất hiệu lực theo [quy trình kho tài liệu](DRIVE_CORPUS.md). Không tự kích hoạt lại một phiên bản lịch sử.
- `PARTIAL` có lỗi theo từng tệp. Kiểm tra `error_types`, quyền Drive và môi trường đọc. Lượt sau sẽ thử tiếp. `--once` trả mã 1 khi gặp lỗi tệp hoặc lỗi quét.
- `SCAN_FAILED` khóa các thư mục được chọn với `gpt-context` và `eligible_scope` tới khi quét đầy đủ thành công. Lịch sử và tiến độ học vẫn được giữ. Không dùng truy vấn SQLite trực tiếp hoặc lệnh tìm theo ID cũ để thay cho kiểm tra phạm vi.
- Phiên bản thay đổi sẽ vô hiệu hóa nguồn cũ. Kiểm tra lại quyền và vị trí gốc khi sử dụng vì Drive có thể thay đổi giữa các lần quét.

Kiểm thử ngoại tuyến bằng `python -m unittest hoc90_v3.tests.test_sync -v`. Các bài thử dùng Drive giả lập, dữ liệu tổng hợp và bộ đọc PDF cục bộ nếu có.

## Đồng bộ chỉ mục dùng trực tiếp trong chat

Với PDF cùng một thư mục, đọc metadata đầy đủ rồi dùng
`python -m hoc90_v3.refresh <index.json> <manifest.json> --out <plan.json>`.
Kế hoạch có ID cần tải, tái sử dụng, bị chặn và đã rời phạm vi. Chọn bản gốc
và metadata sau tải theo tên riêng `<id>.pdf` và `<id>.pdf.meta` trong thư mục
ngoài Git. Gọi thêm `--originals <private-folder> --as-of YYYY-MM-DD` để tạo
index mới vào một đường dẫn chưa tồn tại. Chỉ mục giữ mã học ổn định, remap khóa
mảng, giữ OCR và gợi ý đã kiểm tra của nguồn không đổi, bỏ định vị cũ của tệp đổi.
Nguồn thiếu bản gốc xuất hiện trong danh sách chưa đọc. Thư mục lồng nhau hoặc
tệp ngoài PDF cần quy trình riêng ở trên. Chỉ thay thế bản index riêng có kiểm
phiên bản sau khi rà soát guide Markdown và quyền. Không gửi nội dung lên Git.
