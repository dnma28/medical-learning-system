# Bản đồ tích hợp định hướng (không phải KG y khoa đã xác minh)

Đây là danh mục miền để GPT tìm liên hệ có mục đích. Không bắt buộc học tuần tự
hay nhập mọi quan hệ vào graph. Không có nguồn/điều kiện thì chỉ là gợi ý giáo dục.
Người học có thể hỏi từ bất kỳ đích lâm sàng hoặc kiến thức nền.

| Tầng | Miền cần dò khi liên quan | Lăng kính câu hỏi |
|---|---|---|
| Định lượng | số học, tỷ số, phân tích đơn vị, logarit, đồ thị, xác suất, thống kê | công thức có nghĩa gì, đại lượng nào thay đổi, độ bất định |
| Vật lý | lực, áp suất, chất lưu, khuếch tán, điện, năng lượng, cơ sinh học, quang học | gradient, dòng, cân bằng, giới hạn mô hình |
| Hóa học | liên kết, mol/nồng độ, cân bằng, acid–base, oxy hóa khử, hóa hữu cơ | điều kiện phản ứng, cấu trúc hóa học, tương tác |
| Phân tử | hóa sinh, protein, lipid, glucid, enzyme, chuyển hóa, di truyền | cấu trúc–chức năng, điều hòa, đường chuyển hóa |
| Tế bào và mô | màng, kênh/vận chuyển, tín hiệu, chu kỳ tế bào, mô học, phôi | vị trí, thành phần, hoạt động, sự phát triển |
| Bảo vệ | vi sinh, miễn dịch, ký sinh, vệ sinh/phòng bệnh | cơ chế tác nhân, đáp ứng cơ thể, điều kiện |
| Cơ quan | giải phẫu, sinh lý thần kinh, tim mạch, hô hấp, thận, tiêu hóa, nội tiết, sinh sản, cơ xương, giác quan | chức năng, cân bằng nội môi, điều hòa, liên kết hệ |
| Rối loạn | sinh lý bệnh, giải phẫu bệnh, bệnh học theo hệ | cơ chế bị thay đổi, dấu hiệu, nguyên nhân, giới hạn |
| Can thiệp | dược lý, độc chất, nguyên lý xét nghiệm, hình ảnh, điều trị | cơ chế, bằng chứng, chỉ định/giới hạn và hiệu lực hiện hành |
| Người bệnh và cộng đồng | giao tiếp, đạo đức, thống kê y học, dịch tễ, y học chứng cứ, y tế công cộng | suy luận xác suất, thiên lệch, sàng lọc, an toàn, đồng thuận |

Cho mỗi mục tiêu, GPT dựng **minigraph** 4–12 nút, tên Việt/Anh, kiểu quan hệ,
hướng và lý do. Chia riêng:

- `prerequisite`: A có thể giúp hiểu B (đề xuất sư phạm, không nhất thiết bắt buộc).
- `medical`: A có quan hệ sinh học với B theo nguồn và điều kiện cụ thể (ứng viên
  cho đến khi kiểm nguồn và thẩm định mệnh đề).
- `mastery`: người học đã chứng minh mức nào với câu hỏi nào.
- `error`: lỗi đã quan sát, cách sửa, kết quả kiểm tra lại.

Ví dụ định hướng (không phải tuyên bố y khoa đầy đủ): mục tiêu lọc cầu thận →
dò cấu trúc cầu thận, áp suất và đơn vị, hàng rào lọc, hướng dịch, liên hệ các
đại lượng lọc và tình huống biến đổi. Truy vấn Việt/Anh theo từng lăng kính; kiểm
trang thật trước khi nối mệnh đề. Nếu người học nhầm hướng dòng dịch, hỏi một
câu dự đoán và chọn nhánh nền cần thiết, sau đó quay về câu gốc.

Khi khám phá kho tài liệu, danh mục miền này không phải danh sách những gì kho
đã có. Ghi rõ SOURCE_GAP theo mục tiêu; không tự điền độ phủ hoặc thứ tự đủ sách.
