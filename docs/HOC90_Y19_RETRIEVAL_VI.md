# Tìm đúng đoạn sách khi hỏi bằng tiếng Việt

Thử nghiệm [#232](https://github.com/dnma28/medical-learning-system/issues/232) phục vụ buổi Y19. Câu hỏi cần trả lời là khi sinh viên hỏi bằng tiếng Việt, một trong năm kết quả đầu có trỏ đúng đoạn cuối cùng gia sư cần đọc không? Mục tiêu này hẹp hơn kiểm chứng câu trả lời y khoa. Việc tìm được một đoạn chưa đủ để dạy hay thay đổi hồ sơ người học.

## Kết quả ngày 20/12/2026

[36 tình huống ứng viên](../benchmarks/hoc90_y19_v1.jsonl) gồm 12 câu phát triển, 12 câu kiểm tra giữ riêng và 12 tình huống cần người duyệt. Mỗi câu tự động có đúng một đoạn đích. Recall@5 là số câu tìm được đoạn đó trong năm vị trí đầu chia cho số câu đã chấm. MRR@5 là trung bình nghịch đảo thứ hạng, tính 0 khi không tìm thấy trong năm vị trí. “Rỗng” là số câu không có kết quả nào.

| Tập | Phương pháp | Đúng đoạn | Recall@5 | MRR@5 | Rỗng | p95 mỗi câu |
|---|---|---:|---:|---:|---:|---:|
| Phát triển | Từ khóa gốc | 1/12 | 8,3% | 0,083 | 8 | 3,64 ms |
| Phát triển | Từ khóa và thuật ngữ Việt–Anh | 4/12 | 33,3% | 0,188 | 0 | 2,18 ms |
| Phát triển | Thuật ngữ Việt–Anh và BM25 | 12/12 | 100% | 0,833 | 0 | 0,54 ms |
| Kiểm tra | Từ khóa gốc | 3/12 | 25,0% | 0,090 | 2 | 2,43 ms |
| Kiểm tra | Từ khóa và thuật ngữ Việt–Anh | 1/12 | 8,3% | 0,042 | 0 | 4,18 ms |
| Kiểm tra | Thuật ngữ Việt–Anh và BM25 | 11/12 | 91,7% | 0,597 | 0 | 2,19 ms |

Đo cục bộ trên Python 3.12 với 261 khối, mỗi tập chạy một lần sau khi cố định mã. Độ trễ chỉ tính khâu truy vấn, loại thời gian tải, đọc PDF và lập chỉ mục. Các lần đo ngắn có thể dao động. Chi phí API ước tính 0 USD vì không gọi dịch vụ. Chi phí máy và công kiểm định chưa tính.

- D01 hỏi đường đi của dịch lọc. D02 hỏi cách tính tải lọc. Từ khóa gốc không trả kết quả. Với BM25 và thuật ngữ song ngữ, đoạn đích ở hạng 1 và 4 tương ứng.
- Chỉ thêm thuật ngữ làm giảm chất lượng trên tập kiểm tra. Nhiều nhãn ngắn chứa đúng từ nhưng thiếu giải thích. Bản BM25 không làm mất câu nào mà cách gốc đã tìm đúng trong năm vị trí đầu.
- H10 hỏi vì sao lượng inulin lọc và bài xuất bằng nhau trong mô hình. Đích là trang PDF 269, khối 32. Với BM25, đích xếp thứ 12, sau nhiều khối công thức ngắn. Giữ nguyên thất bại. Khi thiếu đoạn giải thích, gia sư phải đọc thêm ngữ cảnh có kiểm soát hoặc báo chưa xác minh. Không dùng câu này để chỉnh tham số rồi báo lại như kết quả kiểm tra mới.

## Cách kiểm tra lại

Dùng bản riêng *Physiology*, Linda S. Costanzo, ấn bản 6, chương 6. Chạy từ thư mục gốc của dự án. Đặt `PDF` là đường dẫn bản đã chọn và `TRUSTED_SHA256` là mã băm đã đối chiếu khi nhận tệp. Không dùng mã tự tính từ tệp lạ làm bằng chứng nhận diện.

```bash
python -m pip install -e '.[dev,pdf-native]' 'pymupdf==1.26.6'
python -m pytest -q tests/test_hoc90_pilot_eval.py tests/test_retrieval_benchmark.py tests/test_hoc90_direct.py
python -m medical_learning_system.cli.hoc90_pilot_eval --pdf "$PDF" --expected-sha256 "$TRUSTED_SHA256"
python -m medical_learning_system.cli.hoc90_pilot_eval --pdf "$PDF" --expected-sha256 "$TRUSTED_SHA256" --split holdout
```

[Trình đánh giá](../src/medical_learning_system/cli/hoc90_pilot_eval.py) gọi [Direct Source](HOC90_DIRECT_SOURCE.md) tại trang PDF 265–273. Số trang vật lý bắt đầu từ 1, số khối trên trang bắt đầu từ 0. Phiên bản v1 kiểm tra cả bộ câu, bộ đọc và danh sách mã bằng chứng theo thứ tự. Mỗi mã gắn với dấu vân tay tệp, trang, vị trí, loại khối và nội dung chuẩn hóa. Khi lệch bản, ngừng chấm và đối chiếu lại. Tệp quét cần quy trình xem hình riêng. Đầu ra chỉ chứa số đo, mã câu và trạng thái. Không lưu nội dung sách vào Git.

Đã đọc các khối đích và mở ảnh trang PDF 269 (trang in 265, bảng 6.6) và 272 (trang in 268, hình 6.12 và công thức). Kiểm tra hướng mũi tên, cột RPF/GFR và thừa số phần tự do trước khi chọn tình huống. D02 chỉ đo tìm vị trí công thức. Thứ tự ký hiệu, đơn vị và điều kiện phải được xác minh trực tiếp trước khi dùng.

## Điều kiện trước khi áp dụng

- Từ điển thuật ngữ dựa trên chương đã đọc. Cả hai tập cùng một sách, do cùng người xây dựng. Các câu không trùng đích. Tập kiểm tra chưa được thẩm định mù. Tham số BM25 `k1=0.7` và `b=0.55` được chọn trên tập phát triển rồi giữ nguyên. Mọi thay đổi sau khi xem kết quả cần bộ kiểm tra mới, tách nguồn độc lập khi có thể.
- M01–M12 đều chờ người duyệt, chia đều giữa hai tập. Kiểm tra riêng nhiều nguồn, công thức, hình, bảng, đồ thị, trang mờ, sai ấn bản, xung đột, lệnh nhúng, thiếu bằng chứng và hiệu lực lâm sàng. Với từng câu, ghi bản nguồn và vị trí, điều kiện, phản hồi thực tế, nhận xét và quyết định. Không tính mục chưa kiểm là đạt.
- Ngưỡng đề xuất là Recall@5 ≥ 90% trên tập đã thẩm định, mọi nhận định trọng yếu có căn cứ hoặc bị giữ lại, mọi tình huống thiếu nguồn hay hiệu lực được xử lý đúng và không bỏ lọt lỗi nghiêm trọng. **Chưa đủ điều kiện bật mặc định.** Tỷ lệ 11/12 chỉ áp dụng cho câu tìm vị trí trong chín trang. Chưa đo chất lượng giải thích, cả thư viện hay trí nhớ dài hạn.
- Muốn ngừng thử nghiệm, dừng lệnh hoặc hoàn tác riêng commit của #232. Không có thay đổi bộ định tuyến, truy vấn mặc định, cơ sở dữ liệu, KG, bản đồ nguồn hay chương trình học.
