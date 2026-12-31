# Tiếp tục học sau khi đóng phiên

Học với một tệp SQLite v3 duy nhất trên ổ riêng, ngoài Git và ngoài thư mục đồng bộ đám mây. Các lệnh [ghi phiên học](INTEGRATION.md) như `start`, `question`, `hint`, `answer`, `assess` và `pause` lưu từng thao tác khi giao dịch thành công. Gia sư cần quyền chạy các lệnh này hoặc kết nối được với môi trường có DB. Tin nhắn tự nó không ghi vào SQLite. Dùng một bí danh cố định cho người học. Bí danh là bộ lọc dữ liệu, không xác thực người dùng.

## Mở lại

Trong ví dụ bên dưới, thay đường dẫn và bí danh bằng giá trị thật. Lệnh chỉ đọc không tạo DB hoặc phiên học. Đọc từ máy riêng vì kết quả có thể chứa câu trả lời và lỗi cá nhân.

```bash
P="$HOME/h90-private"
python -m hoc90_v3.progress --db "$P/v3.sqlite" --learner demo
python -m hoc90_v3.progress --db "$P/v3.sqlite" --learner demo --out "$P/next-001.json"
```

Chọn tên tệp mới mỗi lần xuất. Nếu GPT dùng riêng bản JSON, yêu cầu GPT đối chiếu `learner`, `session.id`, `session.revision` và `event_cursor` với DB trước khi ghi tiếp. Khi chưa kiểm tra được, chỉ coi đây là bản ghi tại thời điểm xuất. Quyền đọc nguồn hoặc bản gốc có thể thay đổi ngay cả khi số phiên bản phiên học giữ nguyên.

1. Nếu `resume_required` là true, dùng `python -m hoc90_v3 --db "$P/v3.sqlite" resume "$SESSION_ID"` với ID đọc được, rồi đọc lại tiến độ.
2. Nếu `pending.gate` báo thiếu nguồn hoặc hết hiệu lực, đối chiếu lại hoặc hoãn câu hỏi, kể cả khi đã nhận câu trả lời. Chưa chấm điểm. Nếu còn chờ trả lời và nguồn hợp lệ, tiếp tục nguyên câu hỏi và mức gợi ý. Mỗi câu có tối đa ba nấc. Để đọc cả lịch sử cũ, `last_hints` vẫn giữ tối đa năm gợi ý gần nhất theo đúng thứ tự. `earlier_hints` đếm các gợi ý cũ hơn trong nhật ký.
3. Nếu đã ghi `pending.attempt`, dùng đúng ID lần trả lời khi đánh giá. Đừng bắt người học trả lời lại hoặc lưu câu trả lời thứ hai. Sau khi học nhánh, kiểm tra `session.stack` và `suspended` trước khi quay về.
4. Khi chưa có phiên đang học, xem các lỗi quan sát được và lịch ôn theo UTC. `due` và `upcoming` dùng chung một giới hạn sắp theo hạn sớm nhất. `--limit` nhận 1–50, mặc định 10. `counts` báo tổng. Một khái niệm chưa chấm có `focus_assessment` trống. Không suy ra điểm từ số trang đã đọc.
5. Nếu `NO_RECORDED_PROGRESS`, kiểm tra đúng bí danh và DB trước khi khởi tạo bài học. Đọc lại sau mỗi thay đổi và kiểm tra tiến độ đã ghi.

Trong `packet`, đọc `resume_required` trước `next_action`. Sau khi mở lại phiên,
đọc lại `packet` và kiểm bản gốc. Với câu đang dở, `next_action` dùng chung giá trị
với `progress`. Mã `RECHECK_THEN_CONTINUE_EXACT_QUESTION` thay `RESUME_EXACT_QUESTION`
cho câu chưa trả lời. Khi gặp `RECHECK_THEN_ASSESS_RECORDED_ANSWER`, khớp
`pending_attempt_id` với `pending.attempt.id` trong tiến độ riêng. Gói `packet`
chỉ chuyển ID lần trả lời. Nếu `DEFER_OR_REVERIFY_PENDING`, hoãn hoặc xác minh lại
trước khi tiếp tục. `CHECK_BRANCH_OR_RETURN` nhắc kiểm tra nhánh trước khi quay về.
`SESSION_FINISHED` kết thúc xử lý phiên đó.

## Sao lưu và thử khôi phục

```bash
python -m hoc90_v3.progress --db "$P/v3.sqlite" --backup-all "$P/backup-001.sqlite"
python -m hoc90_v3.progress --db "$P/restored-001.sqlite" --restore-from "$P/backup-001.sqlite"
python -m hoc90_v3.progress --db "$P/restored-001.sqlite" --learner demo
```

Bản sao SQLite chứa **mọi người học và các đoạn tài liệu** trong DB. Lưu trên ổ riêng được bảo vệ. Không tải toàn bộ DB lên GPT, GitHub hoặc thư mục tài liệu học tập. Lệnh dùng SQLite Backup để lấy bản nhất quán gồm giao dịch đã ghi trong WAL, kiểm tra cấu trúc và khóa ngoại, rồi tạo tệp đích mới bằng liên kết cứng. Ổ đích cần hỗ trợ liên kết cứng. Nếu có tệp đích hoặc các tệp phụ SQLite liên quan, hãy chọn đường dẫn khác. Chỉ phục hồi từ bản sao tin cậy. SHA-256 dùng đối chiếu byte, không chứng thực tác giả. Kiểm tra phiên, lịch ôn và quyền nguồn trong DB khôi phục trước khi quyết định chuyển sang DB đó. Không tự ghép hai lịch sử.
