# Trình khởi động HỌC 90 cho Windows x64

Bản phát hành nhúng Python 3.14.11 cho Windows, thư viện đọc PDF và mã ứng dụng vào một tệp thực thi. Trình chạy giải nén thành phần vào thư mục dữ liệu của người dùng, khởi động dịch vụ loopback và mở giao diện trong cửa sổ app của Edge hoặc Chrome. Trình chạy mở trình duyệt mặc định khi không tìm được hai ứng dụng đó. Nhật ký ở `%LOCALAPPDATA%\HOC90\launcher.log`.

Xem `.github/workflows/hoc90-windows-app.yml` để biết cách tải các bản phụ thuộc đúng phiên bản, tạo `runtime.zip`, dựng tệp EXE và chạy thử trên Windows. Chế độ PDF trong gói dùng pypdf để đọc và trích riêng trang xem trước. Bản phát triển có PyMuPDF dùng trình kết xuất ảnh hiện có.

Các phiên bản và SHA-256 được ghi trong `wheels-win-x64.json` và `build_runtime.py`. Bản Python gốc có tệp giấy phép của PSF. Các wheel giữ metadata và giấy phép đi kèm.
