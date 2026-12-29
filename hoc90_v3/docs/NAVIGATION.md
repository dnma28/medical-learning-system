# Tra cứu trang PDF và chuẩn bị ngữ cảnh cho gia sư

## Khi chỉ có ChatGPT và Drive

Dùng hướng dẫn gia sư và bảng tra riêng của người học. Từ mục tiêu, chọn hai hoặc
ba cụm chuyên môn, thử cả tiếng Việt và tiếng Anh. Tra một nguồn trục và một
nguồn bổ sung góc nhìn. Mở đúng tệp, kiểm tra phiên bản và đọc trang kèm ngữ
cảnh. Một tiêu đề hoặc trang mục lục thường cần mở tiếp vào thân bài. Nếu chỉ
có chỉ mục, giữ nhãn ứng viên và nói rõ phần chưa kiểm chứng.

## Tạo lại chỉ mục riêng

Chọn một thư mục trực tiếp chứa PDF. Tạo [manifest](DRIVE_CORPUS.md) đầy đủ,
mỗi tệp có thêm `display_url`, SHA-256 và thời gian sửa đổi. Lấy metadata trước
và sau khi tải từng bản gốc. Giữ JSON và PDF trong thư mục riêng ngoài Git.
Lệnh đầu áp dụng cho từng PDF với tên tệp đầu ra riêng. Lệnh thứ hai ghép
các bản ghi khi thông tin còn khớp.

```bash
P="$HOME/h90-private"
python -m hoc90_v3 nav-index "$P/book.pdf" "$P/before.json" "$P/after.json" --root "$ROOT_ID" --out "$P/book.nav"
python -m hoc90_v3 nav-assemble "$P/manifest.json" "$P"/*.nav --out "$P/pages.json"
python -m hoc90_v3 nav-search "$P/pages.json" "lọc cầu thận áp suất thẩm thấu" --limit 4
```

Mặc định dừng khi thiếu bản ghi. Chỉ thêm `--allow-partial` để tạo bản tạm với
`coverage=PARTIAL` và danh sách tệp chưa xử lý. Tệp thay đổi hoặc ngoài phạm vi
vẫn bị từ chối. Giữ metadata và chỉ mục riêng kể cả khi không lưu đoạn văn.
Cập nhật bằng cách lấy lại manifest, tạo lại các bản ghi đã đổi và ghép sang
tên mới. Thay bộ từ khóa cần lập lại chỉ mục. Dùng quy trình corpus nếu có thư
mục lồng nhau hoặc nhiều định dạng.

`concepts[].pages` chứa [khóa nguồn từ 0, trang vật lý từ 1, số lần gặp trong
các khối chữ]. Có thể thiếu cụm từ nằm vắt qua hai khối. `outline_token_pages`
chứa từ rời trong bookmark và trang đích. `auxiliary_hints` tách gợi ý bookmark
và OCR đầu trang nếu bản riêng bổ sung nhóm `atlas_header_ocr.concepts` cùng
định dạng. `nav-index` chỉ đọc chữ có sẵn và bookmark. Với trang quét, dùng
`corpus-ingest-local --pdf-ocr` khi có Tesseract và xem lại hình gốc.
Đây là ảnh chụp tại thời điểm lập chỉ mục. Sự thay đổi quyền trên Drive không
thể tự xóa dữ liệu đã tải xuống. Chỉ mở bản trong môi trường còn được phép.

## Khi có DB v3 đã nhập các đoạn nguồn

Tạo DB theo [Drive corpus](DRIVE_CORPUS.md). Thay `chosen-root` trong ví dụ
bằng ID thư mục đã chọn, lưu vào `$P/request.json`.

```json
{"goal":"Hiểu cơ chế lọc cầu thận","roots":["chosen-root"],"lenses":[{"lens":"Cấu trúc","query":"hàng rào lọc cầu thận"},{"lens":"Vật lý","query":"áp suất thủy tĩnh"},{"lens":"Sinh lý","query":"lọc cầu thận"}],"per_lens":4,"evidence_char_budget":12000,"packet_char_budget":32000}
```

```bash
python -m hoc90_v3 --db "$P/v3.sqlite" gpt-catalog --roots "$ROOT_ID" --out "$P/catalog.json"
python -m hoc90_v3 --db "$P/v3.sqlite" gpt-context "$P/request.json" --out "$P/lesson.json"
```

Gói ngữ cảnh giữ nguyên khối và vị trí trong ngân sách ký tự. Xem phần bỏ qua
do giới hạn, đối chiếu bản gốc và phân biệt thuật ngữ chung với quan hệ nhân quả.
Các lệnh này không cấp điểm, không ghi đánh giá nguồn và không gửi dữ liệu cho GPT.

## Kiểm tra danh mục tài liệu tham khảo

Một số trang trích dẫn có mật độ thuật ngữ cao. Chỉ mục hạ thứ hạng của trang
có ít nhất tám lần xuất hiện năm trong khoảng 1900–2099 và ít nhất sáu dòng
mở đầu bằng số thứ tự kèm dấu chấm. Cờ `likely_references` là ước lượng. Trang
vẫn được giữ để tìm công trình gốc. Kiểm tra nội dung thực tế vì cách đánh số
khác có thể bị bỏ sót, còn bảng dữ liệu lịch sử có thể bị gắn cờ nhầm.
