"""The guided source finder skips a scan-only page and returns physical page numbers."""

import pytest

from medical_learning_system.desktop.pdf_search import rank_pdf_pages


def test_finds_topic_after_blank_page_and_prefers_more_specific_match(tmp_path):
    fitz = pytest.importorskip("fitz")
    source = tmp_path / "chapter.pdf"
    with fitz.open() as document:
        document.new_page()
        document.new_page().insert_text((72, 72), "Force changes motion.")
        document.new_page().insert_text((72, 72), "Torque and moment arm.")
        document.new_page().insert_text((72, 72), "Torque without a worked example.")
        document.save(source)
    assert rank_pdf_pages(source, 1, 120, "torque|moment arm", portable=False) == ([3, 4], 4, 4)
    assert rank_pdf_pages(source, 1, 2, "torque", portable=False) == ([], 2, 4)
