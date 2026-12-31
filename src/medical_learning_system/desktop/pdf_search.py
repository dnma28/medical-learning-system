"""Rank pages in one learner-selected PDF by literal topic phrases."""

from __future__ import annotations

import re
import unicodedata

from medical_learning_system.hoc90.source_context import SourceContextUnavailable

SEARCH_PAGES = 120


def words(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
    plain = "".join(c for c in normalized if not unicodedata.combining(c))
    return " " + " ".join(re.findall(r"[^\W_]+", plain)) + " "


def rank_pdf_pages(pdf, first: int, last: int | None, query: str, *, portable: bool):
    phrases = tuple(dict.fromkeys(words(part) for part in query.split("|") if part.strip()))
    if not phrases or len(phrases) > 16 or any(not phrase.strip() for phrase in phrases):
        raise ValueError("Nhập từ khóa, cách nhau bằng dấu | nếu có nhiều cụm.")

    def rank(total, get_text):
        end = min(last or first + SEARCH_PAGES - 1, total)
        if not 1 <= first <= end:
            raise ValueError("Trang bắt đầu nằm ngoài PDF.")
        scored = []
        for page in range(first, end + 1):
            text = words(get_text(page - 1))
            matched = [phrase for phrase in phrases if phrase in text]
            if matched:
                scored.append((sum(len(phrase.split()) for phrase in matched), page))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [page for _, page in scored[:3]], end, total

    if portable:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(pdf)
            if reader.is_encrypted:
                raise SourceContextUnavailable("PDF này cần mật khẩu.")
            return rank(len(reader.pages), lambda index: reader.pages[index].extract_text())
        except PdfReadError as exc:
            raise SourceContextUnavailable("Không đọc được cấu trúc PDF.") from exc

    import fitz

    with fitz.open(pdf) as document:
        if not document.is_pdf or document.needs_pass:
            raise SourceContextUnavailable("Chọn PDF có thể mở và đọc văn bản.")
        return rank(len(document), lambda index: document[index].get_text())
