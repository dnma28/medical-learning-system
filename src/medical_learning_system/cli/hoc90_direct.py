"""Read a small, explicit PDF window for a source-grounded HỌC90 turn."""

from __future__ import annotations

import argparse
import json
import re
import sys
from contextlib import ExitStack
from pathlib import Path

from medical_learning_system import drive_source
from medical_learning_system.evidence_store import make_evidence_block
from medical_learning_system.hoc90.source_context import (
    SourceContextErrorCode,
    SourceContextUnavailable,
)
from medical_learning_system.native_pdf_text import parsed_document_from_native_pdf
from medical_learning_system.sources import sha256_file

MAX_PAGES = 12
MAX_CHARS = 60_000


def read_pdf_window(
    pdf: Path, first: int, last: int, *, expected_sha256: str | None = None
) -> dict:
    import fitz

    _check_window(first, last)
    sha256 = sha256_file(pdf)
    if expected_sha256 and expected_sha256 != sha256:
        raise SourceContextUnavailable(
            "PDF fingerprint changed. Recheck the selected edition and anchors.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )
    with fitz.open(pdf) as document:
        if not document.is_pdf or document.needs_pass:
            raise SourceContextUnavailable("The selected file must be a readable PDF.")
        if last > len(document):
            raise SourceContextUnavailable(
                "The selected window extends beyond the PDF.",
                code=SourceContextErrorCode.INVALID_REFERENCE,
            )
        labels = {page: document[page - 1].get_label() or None for page in range(first, last + 1)}
    parsed = parsed_document_from_native_pdf(pdf, start_page=first, end_page=last)
    if sha256_file(pdf) != sha256:
        raise SourceContextUnavailable(
            "PDF changed while being read. Retry with a fixed copy.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )

    readable = {block.page_index + 1 for block in parsed.blocks}
    if missing := sorted(labels.keys() - readable):
        raise SourceContextUnavailable(
            f"No native text on PDF page(s) {missing}. Inspect the original page or use OCR."
        )
    if sum(len(block.text or "") for block in parsed.blocks) > MAX_CHARS:
        raise SourceContextUnavailable(
            "The evidence window is too large. Select fewer pages.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )

    # Page-local block positions keep anchors stable across overlapping windows.
    positions = dict.fromkeys(labels, 0)
    evidence = []
    excluded = {block.block_index for block in parsed.excluded_blocks}
    for block in sorted(parsed.blocks + parsed.excluded_blocks, key=lambda item: item.block_index):
        page = block.page_index + 1
        position = positions[page]
        positions[page] += 1
        if block.block_index in excluded:
            continue
        anchor = make_evidence_block(
            source_id=f"direct-pdf-{sha256}",
            page_index=block.page_index,
            page_label=labels[page],
            block_index=position,
            content_type=block.content_type,
            text=block.text,
            bbox=block.bbox,
            parser=parsed.parser,
            parser_version=parsed.parser_version,
        )
        evidence.append({"pdf_page": page, **anchor.model_dump(mode="json", exclude_none=True)})
    return {"sha256": sha256, "evidence": evidence}


def _check_window(first: int, last: int) -> None:
    if not 1 <= first <= last < first + MAX_PAGES:
        raise SourceContextUnavailable(
            f"Provide a 1-based PDF window of 1–{MAX_PAGES} pages.",
            code=SourceContextErrorCode.INVALID_REFERENCE,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, help="Local PDF, including a Drive connector download")
    parser.add_argument("--drive-file-id", help="Exact Drive ID for a read-only fetch or pinned copy")
    parser.add_argument("--expected-sha256", help="SHA-256 from trusted source acquisition")
    parser.add_argument("--pages", type=int, nargs=2, metavar=("FIRST", "LAST"), required=True)
    args = parser.parse_args()
    if not (args.pdf or args.drive_file_id):
        parser.error("provide --pdf or --drive-file-id")
    if args.drive_file_id and not re.fullmatch(r"[A-Za-z0-9_-]{10,}", args.drive_file_id):
        parser.error("--drive-file-id requires an exact Drive file ID")
    if args.expected_sha256 and not re.fullmatch(r"[a-f0-9]{64}", args.expected_sha256):
        parser.error("--expected-sha256 requires 64 lowercase hex characters")
    if args.pdf and args.drive_file_id and not args.expected_sha256:
        parser.error("binding a local PDF to a Drive ID requires --expected-sha256")

    kwargs = {"expected_sha256": args.expected_sha256}
    try:
        _check_window(*args.pages)
        with ExitStack() as stack:
            pdf = args.pdf
            if pdf is None:
                try:
                    service = drive_source.build_google_drive_service()
                    fetcher = drive_source.GoogleDriveSourceFetcher(service)
                    pdf = stack.enter_context(fetcher.materialize_pdf(args.drive_file_id))
                except Exception as exc:
                    # External client errors can carry request metadata.
                    raise SourceContextUnavailable(
                        f"Drive download failed ({type(exc).__name__})."
                    ) from exc
            window = read_pdf_window(pdf, *args.pages, **kwargs)
    except SourceContextUnavailable as exc:
        print(json.dumps({"status": exc.code.value, "reason": str(exc)}), file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ImportError, ValueError) as exc:
        # Provider exception payloads can include private request metadata.
        print(json.dumps({"status": "SOURCE_GAP", "error_type": type(exc).__name__}), file=sys.stderr)
        return 1
    print(json.dumps({
        "status": "EVIDENCE_CANDIDATES",
        "drive_file_id": args.drive_file_id,
        **window,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
