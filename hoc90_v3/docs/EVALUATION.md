# Đánh giá v3 (không nhầm kiểm thử với năng lực học)

## Kiểm thử local

```bash
python -m unittest discover -s hoc90_v3/tests -v
python -m compileall -q hoc90_v3
```

Tests chỉ dùng fixture tổng hợp, metadata/API giả, DB :memory: hoặc temp.
Các gate: truy xuất Việt–Anh và scope; revision stale, collision, immutable
evidence/events; PDF/OOXML/CSV locators, Drive inventory pagination/shortcuts;
clinical freshness; pause/resume, nhánh quay về, snapshot tamper; rubric,
không tăng điểm từ exposure/hint, M5 trì hoãn, lỗi thật và retest; legacy DB guard.

## Benchmark tìm nguồn

`python -m hoc90_v3 --db /private/v3.sqlite evaluate /private/gold.json --k 5`

Gold JSON là list case với `id`, `query`, `scope`, `target` (source_id hoặc id
evidence), `expected_ids` hoặc `expect_gap: true`. Người thẩm định phải đối chiếu
đoạn đúng và metadata phiên bản, tách dev/holdout, không dùng tên sách làm nhãn
đúng thay cho đoạn đúng. CLI báo mean recall, denominator, gap passes, từng case
thất bại. Không gọi Recall@k là precision hoặc độ chính xác y khoa.

Bộ đánh giá thật tối thiểu: 20 truy vấn một chủ đề ở cấp độ Việt–Anh; 10 truy vấn
đa nguồn liên môn; 5 ảnh/bảng/công thức; 5 ca thiếu nguồn/phiên bản; thêm casos
hỗn hợp nguồn mâu thuẫn. Thử các loại file thực tế có quyền. Baseline trước
vector/rerank, giữ tập kiểm tra độc lập và ghi nhận cả ca giảm chất lượng.
Mục tiêu nội bộ đề xuất (không phải kết quả đã đạt): Recall@5 ≥0.90 trên gold
đoạn đã duyệt; zero gate bypass, tất cả missing/gap cases xử lý rõ, đo độ trễ, số
trang mở và tỷ lệ khẳng định có locator đúng. Đo riêng nhãn chưa thẩm định.

## Nghiệm thu học thật

Thử với người học mới: chủ đề cầu thận hoặc chủ đề thật họ chọn, không dùng
fixture giả làm kiến thức. Đo:
- thời gian đến câu hỏi đầu tiên có nguồn;
- khả năng tự mô tả, tự giải cơ chế; hint level;
- định vị lỗi tiên quyết và quay về đúng câu;
- giải một biến thể chưa từng gặp, không hỗ trợ;
- kiểm tra trì hoãn thực (D+1/D+7 khi người học quay lại); không mô phỏng thành công;
- đo khả năng liên kết môn và nhận ra giới hạn;
- khôi phục phiên sau chuyển GPT với exact question/hint, không mất tiến độ.

Không nâng M vì số trang, thời lượng, lượt giảng hay số events. Tách
IMPLEMENTED (có code), TESTED (kết quả test), VERIFIED_LIVE (readback môi trường
thật), LEARNER_VALIDATED (bằng chứng học thật), BLOCKED và UNKNOWN.

## Regression / release

Khi lỗi, mô tả tình huống tổng hợp không lộ dữ liệu người học, test nhỏ tái hiện,
sửa nguyên nhân, chạy lại tests. CI và duyệt độc lập phải gắn chính xác commit
trước merge. V3 alpha không được gộp vào main hay ghi DB/Drive/KG cũ chỉ vì tests
pass. Kiểm từng bước production bằng sandbox riêng và readback.
