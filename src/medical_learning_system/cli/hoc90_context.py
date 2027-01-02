"""Select a private practice prompt or find unverified candidates in a pinned local file."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import statistics
import sys
from pathlib import Path

from ..hoc90.source_context import SourceContextErrorCode, SourceContextUnavailable
from ..retrieval.evaluation_gate import GroundedEvidence, _tokens
from ..sources import sha256_file
from .hoc90_direct import read_pdf_window
from .hoc90_materials import MAX_CHARS, MAX_LINES, MAX_TEXT_BYTES, read_text_window
from .hoc90_pilot_eval import BilingualBM25, normalized

# The release is trusted as instructions only via this reviewed pin. Never
# interpolate arbitrary learner files into the tutor control sections.
RELEASE = "86d9d0722d36badac51d5786d6905d44867f3b40b1750d76c007f0188c5dd9eb"


def load_release(path: Path) -> str:
    with path.open("rb") as stream:
        raw = stream.read(256 * 1024 + 1)
    if hashlib.sha256(raw).hexdigest() != RELEASE:
        raise SourceContextUnavailable(
            "Unknown v3 release. Review layout and sources before updating the pin.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )
    return raw.decode("utf-8")


def practice(doc: str, qid: str, *, tutor: bool = False) -> str:
    """Extract only from load_release output. For new practice, never a pending turn."""
    if not re.fullmatch(r"Y(0[1-9]|[1-3][0-9]|4[0-2])-R[123]", qid):
        raise ValueError("Invalid question ID.")
    lesson = qid[:3]
    start = doc.index("### " + lesson + "\n")
    section = doc[start:doc.index("**Câu mở rộng", start)]
    card, questions = section.split("**Câu luyện", 1)
    matches = re.findall(r"^- " + qid + r" · (.+)$", questions, re.M)
    if (len(matches) != 1 or not matches[0].strip()
            or re.findall(r"\*\*K[0-9]{2} ·", card) != ["**K" + lesson[1:] + " ·"]
            or not re.search(r"#page=[1-9][0-9]*", card)):
        raise ValueError("Missing or ambiguous question or source card.")
    if not tutor:
        return matches[0]
    packet = "\n\n".join([
        doc[:doc.index("### 0.6")].strip(),
        doc[doc.index("### 0.7"):doc.index("### 0.9")].strip(),
        doc[doc.index("## 3. Tìm"):doc.index("### 12 nguyên lý")].strip(),
        doc[doc.index("## 4. Sửa"):doc.index("## 5. Chuyển")].strip(),
        "LƯỢT LUYỆN RIÊNG. Dùng khi không có phiên dở. Hỏi đúng câu dưới rồi chờ. "
        "Không hiển thị thẻ hay nguồn chứa lời giải trước khi người học thử. "
        "Không ghi trạng thái. Khi cần bàn giao, mở nguyên mục 5 của bản 00. "
        "Nếu nguồn chưa đủ hoặc cần kiểm tra tính hiện hành, dừng câu đó để xác minh.",
        card.strip(), qid + " · " + matches[0],
    ])
    if len(packet.encode()) > 24_000 or re.findall(r"Y[0-9]{2}-R[123]", packet) != [qid]:
        raise ValueError("Invalid practice packet scope.")
    return packet


def audit_release(doc: str) -> dict:
    sizes = []
    for lesson in range(1, 43):
        for question in range(1, 4):
            qid = f"Y{lesson:02}-R{question}"
            packet = practice(doc, qid, tutor=True)
            if not packet.endswith(practice(doc, qid)):
                raise ValueError("Question mismatch.")
            sizes.append(len(packet.encode()))
    return {"questions": len(sizes), "full_bytes": len(doc.encode()),
            "median_tutor_bytes": statistics.median(sizes), "max_tutor_bytes": max(sizes)}


def read_table_window(path: Path, first: int, last: int, *, expected_sha256: str) -> dict:
    """Count records including headers and blank rows. Never interpret formulas."""
    if path.suffix.lower() not in {".csv", ".tsv"} or not 1 <= first <= last < first + MAX_LINES:
        raise SourceContextUnavailable("Select 1–200 CSV/TSV records.")
    with path.open("rb") as stream:
        raw = stream.read(MAX_TEXT_BYTES + 1)
    if len(raw) > MAX_TEXT_BYTES or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise SourceContextUnavailable("Oversized or changed table.",
                                       code=SourceContextErrorCode.REVIEW_REQUIRED)
    text = raw.decode("utf-8-sig")
    if any(ord(c) < 32 and c not in "\r\n\t" for c in text):
        raise SourceContextUnavailable("Invalid control character.")
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    evidence = []
    previous = 0
    start = 1
    size = 0
    for record, cells in enumerate(reader, 1):
        if record == first:
            start = previous + 1
        if record >= first:
            size += sum(map(len, cells)) + len(cells)
            if size > MAX_CHARS or reader.line_num - start >= MAX_LINES or len(cells) > 512:
                raise SourceContextUnavailable("Table window too large.")
            if any(c.strip() for c in cells):
                evidence.append({
                    "locator": {"record": record, "line_start": previous + 1, "line_end": reader.line_num},
                    "text": "\t".join(cells), "cells": cells, "parser": "utf8-delimited-v1",
                })
        if record == last:
            break
        previous = reader.line_num
    else:
        raise SourceContextUnavailable("Record beyond end of table.")
    if not evidence or sha256_file(path) != expected_sha256:
        raise SourceContextUnavailable("Empty or changed table.")
    return {"status": "EVIDENCE_CANDIDATES", "sha256": expected_sha256, "evidence": evidence}


def rank(blocks: list[dict], query: str, *, rerank: bool = False) -> list[dict]:
    """Rank only the nominated window. Keep all original locators and parser metadata."""
    if not query.strip() or len(query) > 512 or not 1 <= len(blocks) <= MAX_LINES:
        raise SourceContextUnavailable("Provide a short query and 1–200 candidates.")
    corpus = [
        GroundedEvidence(evidence_id=f"{i:03}", source_id="window", text=row["text"],
                         structure_node_ids=set())
        for i, row in enumerate(blocks)
    ]
    if not any(_tokens(doc.text) for doc in corpus):
        return []
    hits = BilingualBM25(corpus).retrieve(query, k=20).hits
    candidates = [blocks[int(hit.evidence_id)] for hit in hits]
    if rerank:
        # Stable phrase boost within the top 20 only. No per-query exceptions.
        phrase = normalized(query)
        candidates.sort(key=lambda row: phrase not in normalized(row["text"]))
    return candidates[:5]


def pinned_window(path: Path, first: int, last: int, digest: str) -> dict:
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("Missing trusted SHA-256.")
    reader = {
        ".md": read_text_window, ".txt": read_text_window, ".markdown": read_text_window,
        ".csv": read_table_window, ".tsv": read_table_window, ".pdf": read_pdf_window,
    }.get(path.suffix.lower())
    if reader is None:
        raise SourceContextUnavailable("Unsupported local format. Use the format-specific review route.")
    return reader(path, first, last, expected_sha256=digest)


def lookup(path: Path, first: int, last: int, digest: str, query: str, *, rerank=False) -> dict:
    window = pinned_window(path, first, last, digest)
    results = rank(window["evidence"], query, rerank=rerank)
    return {"status": "EVIDENCE_CANDIDATES" if results else "NO_MATCH",
            "sha256": window["sha256"], "window": [first, last],
            "method": "bm25+phrase" if rerank else "bm25", "evidence": results}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    lesson = commands.add_parser("lesson")
    lesson.add_argument("file", type=Path)
    lesson.add_argument("qid")
    lesson.add_argument("--tutor", action="store_true", help="Private answer-bearing material")
    commands.add_parser("audit").add_argument("file", type=Path)
    search = commands.add_parser("lookup")
    search.add_argument("file", type=Path)
    search.add_argument("--window", nargs=2, type=int, required=True)
    search.add_argument("--expected-sha256", required=True)
    search.add_argument("--query", required=True)
    search.add_argument("--rerank", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "lesson":
            print(practice(load_release(args.file), args.qid, tutor=args.tutor))
            return 0
        if args.command == "audit":
            result = audit_release(load_release(args.file))
        else:
            result = lookup(args.file, *args.window, args.expected_sha256, args.query,
                            rerank=args.rerank)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except SourceContextUnavailable as exc:
        print(json.dumps({"status": exc.code.value, "reason": str(exc)}), file=sys.stderr)
    except Exception as exc:
        print(json.dumps({"status": "SOURCE_GAP", "error_type": type(exc).__name__}),
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
