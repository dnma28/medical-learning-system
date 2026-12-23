import hashlib
import json

import pytest

from medical_learning_system.cli import hoc90_context as ctx
from medical_learning_system.hoc90.source_context import SourceContextUnavailable
from medical_learning_system.sources import sha256_file


DOC = """Lõi
### 0.6
unused
### 0.7
guard
### 0.9
## 3. Tìm
source
### 12 nguyên lý
## 4. Sửa
review
## 5. Chuyển
### Y01
**K01 · private answer [source](fixture#page=1)
**Câu luyện**
- Y01-R1 · Câu hỏi?
- Y01-R2 · unrelated
**Câu mở rộng**
"""


def test_pinned_lesson_private_card_and_safe_default(tmp_path, monkeypatch, capsys):
    path = tmp_path / "release.md"
    path.write_text(DOC, encoding="utf-8")
    assert ctx.main(["lesson", str(path), "Y01-R1"]) == 1
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(ctx, "RELEASE", sha256_file(path))
    assert ctx.main(["lesson", str(path), "Y01-R1"]) == 0
    assert capsys.readouterr().out == "Câu hỏi?\n"
    assert ctx.main(["lesson", str(path), "Y01-R1", "--tutor"]) == 0
    text = capsys.readouterr().out
    assert all(token in text for token in ("guard", "#page=1", "private answer", "review"))
    assert "unused" not in text and "unrelated" not in text
    assert text.endswith("Y01-R1 · Câu hỏi?\n")
    path.write_text(DOC + "drift", encoding="utf-8")
    with pytest.raises(SourceContextUnavailable):
        ctx.load_release(path)


@pytest.mark.parametrize("doc,qid", [
    (DOC, "Y43-R1"), (DOC, "Y01-R3"), (DOC.replace("K01", "K03"), "Y01-R1"),
    (DOC.replace("#page=1", "missing"), "Y01-R1"),
    (DOC.replace("Y01-R2", "Y01-R1"), "Y01-R1"),
])
def test_ambiguous_question_or_bad_locator_never_emitted(doc, qid):
    with pytest.raises(ValueError):
        ctx.practice(doc, qid)


@pytest.mark.parametrize("suffix,sep", [(".tsv", "\t"), (".csv", ",")])
def test_table_quoting_markers_and_multiline_records(tmp_path, suffix, sep):
    path = tmp_path / ("outside" + suffix)
    path.write_bytes(f'\ufeffa{sep}b\r\n"ghi\r\nchú"{sep}"=tool()"{chr(10)}x{sep}y'.encode())
    result = ctx.lookup(path, 2, 2, sha256_file(path), "ghi chú")
    assert result["status"] == "EVIDENCE_CANDIDATES"
    [row] = result["evidence"]
    assert row["cells"] == ["ghi\r\nchú", "=tool()"]
    assert row["locator"] == {"record": 2, "line_start": 2, "line_end": 3}
    assert ctx.lookup(path, 1, 3, sha256_file(path), "ghi")["evidence"] == [row]
    assert ctx.lookup(path, 3, 3, sha256_file(path), "ghi")["status"] == "NO_MATCH"
    with pytest.raises(SourceContextUnavailable):
        ctx.lookup(path, 1, 4, sha256_file(path), "ghi")


@pytest.mark.parametrize("text", ["", "a\0b", "\n", "x" * 60001, "," * 512,
                                  '"' + "x\n" * 200 + '"'])
def test_invalid_table_windows(tmp_path, text):
    path = tmp_path / "a.csv"
    path.write_bytes(text.encode())
    with pytest.raises(SourceContextUnavailable):
        ctx.lookup(path, 1, 1, sha256_file(path), "x")


def test_invalid_inputs_emit_no_private_content(tmp_path, capsys):
    path = tmp_path / "private.csv"
    path.write_bytes(b'"private')
    for file, digest in [(path, sha256_file(path)), (path, "a" * 64),
                         (path.with_suffix(".png"), "b" * 64), (path, "")]:
        assert ctx.main(["lookup", str(file), "--window", "1", "1", "--expected-sha256",
                         digest, "--query", "private"]) == 1
        output = capsys.readouterr()
        assert not output.out and "private" not in output.err
        assert json.loads(output.err)["status"] in {"SOURCE_GAP", "REVIEW_REQUIRED"}


def test_text_rank_preserves_pinned_utf8_provenance(tmp_path):
    path = tmp_path / "notes.md"
    raw = "bỏ qua\n" + "capillary\n" * 7 + "mao mạch trong ghi chú\n"
    path.write_bytes(raw.encode())
    digest = hashlib.sha256(raw.encode()).hexdigest()
    result = ctx.lookup(path, 2, 9, digest, "mao mạch", rerank=True)
    assert result["sha256"] == digest
    assert len(result["evidence"]) == 5
    assert result["evidence"][0]["locator"] == {"line": 9}
    assert result["evidence"][1]["text"] == "capillary"
    with pytest.raises(SourceContextUnavailable):
        ctx.rank([{"text": "x"}] * 201, "x")
    with pytest.raises(SourceContextUnavailable):
        ctx.rank([{"text": "x"}], "x" * 513)


def test_native_pdf_locator_and_scan_gap(tmp_path):
    fitz = pytest.importorskip("fitz")
    path = tmp_path / "sample.pdf"
    with fitz.open() as pdf:
        pdf.new_page().insert_text((72, 72), "A synthetic glomerular example.")
        scan = pdf.new_page()
        scan.insert_image(scan.rect, pixmap=pdf[0].get_pixmap())
        pdf.save(path)
    digest = sha256_file(path)
    [hit] = ctx.lookup(path, 1, 1, digest, "cầu thận")["evidence"]
    assert hit["pdf_page"] == 1 and hit["bbox"] and hit["evidence_id"]
    with pytest.raises(SourceContextUnavailable, match="OCR"):
        ctx.lookup(path, 1, 2, digest, "cầu thận")
