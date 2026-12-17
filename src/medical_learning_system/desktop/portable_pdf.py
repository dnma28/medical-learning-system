"""Read text and preview a physical page with the portable Windows PDF engine."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pypdf
from pypdf.errors import PdfReadError

from medical_learning_system.cli.hoc90_direct import MAX_CHARS, MAX_PAGES
from medical_learning_system.evidence_store import EvidenceContentType, make_evidence_block
from medical_learning_system.hoc90.source_context import (
    SourceContextErrorCode,
    SourceContextUnavailable,
)
from medical_learning_system.sources import sha256_file


def read_window(pdf: Path, first: int, last: int) -> dict:
    if not 1 <= first <= last < first + MAX_PAGES:
        raise SourceContextUnavailable(
            f"Chọn từ 1 đến {MAX_PAGES} trang PDF.",
            code=SourceContextErrorCode.INVALID_REFERENCE,
        )
    fingerprint = sha256_file(pdf)
    evidence = []
    characters = 0
    try:
        reader = pypdf.PdfReader(pdf)
        if reader.is_encrypted:
            raise SourceContextUnavailable("PDF này cần mật khẩu.")
        if last > len(reader.pages):
            raise SourceContextUnavailable(
                "Khoảng trang vượt quá số trang của PDF.",
                code=SourceContextErrorCode.INVALID_REFERENCE,
            )
        labels = reader.page_labels if "/PageLabels" in reader.root_object else None
        for index in range(first - 1, last):
            text = reader.pages[index].extract_text().strip()
            if not text:
                raise SourceContextUnavailable(
                    f"Trang PDF {index + 1} chưa có lớp văn bản để đọc."
                )
            characters += len(text)
            if characters > MAX_CHARS:
                raise SourceContextUnavailable(
                    "Đoạn bằng chứng quá dài. Hãy chọn ít trang hơn.",
                    code=SourceContextErrorCode.REVIEW_REQUIRED,
                )
            for offset in range(0, len(text), 3900):
                block = make_evidence_block(
                    source_id=f"direct-pdf-{fingerprint}", block_index=offset // 3900,
                    page_index=index, page_label=labels[index] if labels else None,
                    content_type=EvidenceContentType.TEXT, text=text[offset:offset + 3900],
                    parser="pypdf", parser_version=pypdf.__version__,
                )
                evidence.append({
                    "pdf_page": index + 1, **block.model_dump(mode="json", exclude_none=True)
                })
    except PdfReadError as exc:
        raise SourceContextUnavailable("Không đọc được cấu trúc PDF.") from exc
    if sha256_file(pdf) != fingerprint:
        raise SourceContextUnavailable(
            "Tệp PDF đã thay đổi trong lúc đọc.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )
    return {"sha256": fingerprint, "evidence": evidence}


def preview_page(pdf: Path, page: int) -> bytes:
    reader = pypdf.PdfReader(pdf)
    if not 1 <= page <= len(reader.pages):
        raise IndexError(page)
    result = pypdf.PdfWriter()
    result.add_page(reader.pages[page - 1], excluded_keys=("/Annots", "/AA", "/OpenAction"))
    output = BytesIO()
    result.write(output)
    return output.getvalue()
