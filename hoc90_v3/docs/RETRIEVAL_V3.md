# HỌC 90 v3 — retrieval, provenance và benchmark

## Cách truy xuất

1. Chọn `scope` gồm source IDs đã được phép, rồi chọn truy vấn theo từng lăng kính (What–Why–How–When).
2. Giữ nguyên phrase tiếng Việt/Anh quan trọng. Bộ từ đồng nghĩa nhỏ (279 nhóm thuật ngữ, không phải ontology chuẩn y khoa) chọn phrase dài nhất trước, không mở rộng đệ quy từ cụm con. Ví dụ `áp suất thủy tĩnh` là một anchor, không biến thành ba từ OR độc lập. Các cụm chưa biết vẫn tìm theo từ khóa. Có thể bổ sung từ đồng nghĩa riêng sau khi đối chiếu giáo trình.
3. SQLite FTS5 tạo ứng viên từ hai kênh literal và alias; chỉ revision đang hoạt động, không lấy tài liệu ngoài scope. Ứng viên được xếp lại theo độ phủ anchor/literal, không diễn giải điểm thành xác suất đúng. `match_strength` nói rõ full/partial/vector-only; **ngay full match cũng phải kiểm tra nội dung và vị trí gốc**. Kết quả được khử trùng lặp khoảng trắng/Unicode nhưng không bỏ dấu cộng/trừ hay ký hiệu hóa học. Giữ tham chiếu bản sao, không coi bản sao là nguồn độc lập.
4. Ưu tiên độ liên quan; đa dạng nguồn chỉ tái sắp xếp các ứng viên nằm trong dải 10% điểm gần nhau. Source cùng ID gốc hoặc hash bytes giống nhau không được tính như nguồn độc lập.
5. `Store.suggest_links` gợi ý cặp nguồn có chung nhóm thuật ngữ, với source/revision/locator/review và các alias khớp trong từng đoạn. Đây là **OVERLAP_CANDIDATE_NOT_A_RELATION**, không phải suy luận quan hệ nhân quả, không xác nhận hai nguồn đồng thuận, không tự thêm cạnh KG.
6. Tất cả điểm chỉ là retrieval scores; gói câu hỏi lâm sàng, thẩm định locator, hiện hành của khuyến cáo và năng lực người học vẫn qua các cổng độc lập.

## Giao diện Python

```python
from hoc90_v3.store import Store
from hoc90_v3.evaluation import compare

s = Store('/private/h90-v3.sqlite')  # ngoài repo Git
results = s.search('áp suất thủy tĩnh', ['nguon-a', 'nguon-b'], limit=8)
links = s.suggest_links('áp suất thủy tĩnh', ['nguon-a', 'nguon-b'])
# Không lưu text sách hoặc kết quả truy xuất lên GitHub.
s.close()
```

`strategy='legacy'` là baseline alpha đã đóng băng, chỉ phục vụ regression.

### Tùy chọn hybrid đã có adapter cục bộ; chưa có embedding model đi kèm

`LocalVectorIndex` nhận packet JSON riêng tư do **mô hình embedding cục bộ** tạo từ đúng evidence; không tự gọi API, không tự tải model và không gửi text giáo trình ra mạng. Mẫu schema (tất cả giá trị sau là placeholder, không phải embedding thực):

```text
index = { model: actual_model_identifier, dimension: actual_dimension,
          entries: [{evidence_id, source_id, revision_id, text_hash, vector}] }
query = { model: same_model_identifier, vector: actual_query_embedding }
```

```python
from hoc90_v3.retrieval import LocalVectorIndex
# vector_packet and query_packet must be generated locally by the same actual model
hits = s.search(user_query, approved_scope, strategy='hybrid',
                vector_provider=LocalVectorIndex(vector_packet),
                query_vector=query_packet)
```

Adapter exact-cosine có giới hạn 40.000 rows / 4 triệu phần tử số; không thay thế ANN cho corpus lớn. Bất kỳ vector cũ, khác revision/text hash, hay ngoài scope bị loại trước khi trộn rank; thiếu cả hai đầu vào thì trả lexical fallback có cờ rõ; model khác hoặc thiếu một đầu vào gây lỗi thay vì dùng vector sai. Không dùng chat GPT để tự bịa vector. Chưa đánh giá mô hình embedding thực, không tuyên bố tăng độ chính xác ngữ nghĩa.

## Nghiên cứu GitHub trước khi chọn thiết kế

Đã đọc README và metadata giấy phép các fork mà người dùng có, sau đó tham chiếu **ý tưởng kiến trúc**, không sao chép mã:

- [Neo4j GraphRAG](https://github.com/dnma28/neo4j-graphrag-python): retrieval nhiều phương thức và tùy chọn graph traversal. Metadata license `NOASSERTION`; không bundle hoặc copy mã. Không thêm DB server/LLM provider khi chưa cần.
- [RAG-Anything](https://github.com/dnma28/RAG-Anything) (MIT): phối hợp context từ text/table/image; evidence vẫn bảo toàn từng locator và kind.
- [Graphiti](https://github.com/dnma28/graphiti) (Apache-2.0): version/provenance và kết hợp keyword, vector, graph. Dùng revision có sẵn, không tạo canonical graph tự động.
- [scispaCy](https://github.com/dnma28/scispacy) (Apache-2.0): thuật ngữ y sinh, acronym/alias và liên kết entity. V3 dùng lexicon gọn thay vì tải NER/ontology nặng hoặc nhận diện entity chưa kiểm chứng.
- [Ragas](https://github.com/dnma28/ragas) (Apache-2.0): đánh giá theo test set và metrics. V3 chạy gold-ID metrics tất định không cần LLM/telemetry.

## Regression có thể tái lập

`python -m hoc90_v3.retrieval_benchmark`

27 nguồn **giả lập từ khóa**, 6 development cases, holdout 20 truy vấn có nhãn nguồn/đoạn + 4 ca không có bằng chứng. Nhãn được gán thủ công theo fixture; các ca holdout riêng biệt, không là gold độc lập từ giáo trình thật. Kết quả k=3 trong workspace:

| Holdout metric | Alpha baseline | Balanced | Cùng lexicon: baseline | Cùng lexicon: balanced |
|---|---:|---:|---:|---:|
| Mean Recall@3 | .2000 | 1.0000 | 1.0000 | 1.0000 |
| Mean Precision@3 (denominator cố định 3) | .0833 | .3833 | .3833 | .3833 |
| Returned precision | .1500 | 1.0000 | .7083 | 1.0000 |
| MRR | .2167 | 1.0000 | .9250 | 1.0000 |
| nDCG@3 | .1863 | 1.0000 | .9446 | 1.0000 |
| Gap đúng | 2/4 | 3/4 | 2/4 | 3/4 |

Ablation dùng chung lexicon để tách mức tăng do lexicon khỏi reranker. Case còn sai được giữ trong kết quả: `h-gap-revision` tìm từ `detector` trong đoạn hiện hành chỉ nhắc phủ định từ đó; không phát hiện ngữ nghĩa phủ định. **Không leak revision cũ**, nhưng là false-positive retrieval. Cần GPT đọc lại ngữ cảnh, và cần đánh giá độc lập trên các truy vấn y khoa do người học/giảng viên chọn.

`evaluation.evaluate` trả Recall, Precision@k, precision theo số kết quả trả về, MRR, nDCG, misses/unexpected IDs và gap outcomes; `evaluation.compare` trả chênh lệch và các ca thay đổi. Không dùng con số giả lập này để khẳng định truy xuất Drive đạt 100%, độ đúng y khoa hoặc hiệu quả học. Cần một gold set từ kho thật (chọn độc lập theo nhiều môn và loại parser), đo latency/coverage và RAG grounding theo câu trả lời sau khi index tập thật, trước khi production.

## Điều chưa giải quyết

- Không có embedding model hay ANN mặc định; candidate generation dùng FTS5 phụ thuộc corpus và giới hạn depth. FTS IDF nội bộ vẫn có thể chịu ảnh hưởng thống kê từ các tài liệu ngoài scope/cũ ở giai đoạn lấy ứng viên; rerank không xem IDF thành confidence, đầu ra vẫn phải active/in-scope.
- Lexicon thủ công không bao hết ngôn ngữ/chuyên khoa/đa nghĩa và không phải mã hóa MeSH/UMLS. Match phrase không hiểu phủ định, nguyên nhân, quan hệ thời gian, đối tượng người bệnh hay độ tin cậy của khuyến cáo.
- Gợi ý nguồn liên quan không xác nhận tri thức; cần bằng chứng + người kiểm tra, không tự tạo learner state.
