# Document adapter v3 — evidence candidates, not interpreted truth

## Compared implementations (read-only research)

| Repository | Useful design idea | HỌC 90 v3 decision |
|---|---|---|
| [RAG-Anything user fork](https://github.com/dnma28/RAG-Anything) (MIT) | Separate text, diagrams, tables and equations while preserving source context | Adopt typed, page-grounded candidates rather than flatten every source into prose. Do not install its graph/model pipeline or send documents to a VLM. |
| [Docling](https://github.com/docling-project/docling) (MIT code; model licenses vary) | Layout, reading order, structured tables and OCR | Future optional adapter candidate when a local controlled model is available and its output can be mapped to actual page/region. Not installed or validated here. |
| [MarkItDown](https://github.com/microsoft/markitdown) (MIT) | Lightweight Markdown-oriented document conversion | Safe structural text is useful for GPT. Still require actual original locators; do not substitute derivative Markdown line numbers for original PDF page numbers. Its optional hosted vision/audio routes are not connected. |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL-3.0 or separate commercial terms) | Physical page text/bounding boxes, bookmarks, local OCR and tables | Existing optional PDF dependency retained. Implemented and tested the bounded adapter against installed 1.26.6. No third-party source code copied. Review the dependency's license obligations before wider distribution. |

The implementation is original and deliberately small. Installing all research
projects together increases dependencies, licensing and privacy risks, and does
not by itself improve retrieval. Evaluate each future addition on synthetic and
authorized, held-out original-page checks.

## Current capabilities and defaults

- Native PDF extraction (optional PyMuPDF): physical page indices, actual native
  block IDs and unrotated page-point bounding boxes. Printed labels are emitted
  only from the PDF itself. Native bookmarks are **outline hints** with their
  destination page; they are not checked chapter headings.
- Conservative left-to-right two-column ordering when clear; ambiguous layouts
  remain geometric candidates. Reading order, hyphenation and cross-page paragraph
  continuity still require source review. No guessed pagination for split files.
- `pdf_visuals=True`: local, best-effort table row geometry/text and a nearby
  caption association with an image's actual region. Rows contain extracted
  strings/null cells, not inferred headers, units, formulas, or measurements.
  Caption candidates contain the original caption text only. Ambiguous and
  uncaptioned image regions are reported as metadata, not false evidence.
  Vector diagrams and mathematical expression semantics still require inspection.
- `pdf_ocr=True, ocr_language="eng"`: optional **local** Tesseract OCR only when
  native text is missing or a near-full-page image has only a tiny native header.
  The configured language data must already be installed; no cloud API, automatic
  model download or replacement language. OCR blocks are clearly marked as
  requiring original visual review, even if the text looks convincing.
- DOCX main body XML paragraph ordinals preserve tabs and breaks; PPTX uses actual
  presentation order and paragraph ordinals; XLSX uses sheet names and cell
  addresses, and formulas are never executed (cached values may be stale).
- HTML and EPUB use bounded structural text, skip scripts, embedded media and
  styles, never fetch links, and reject external/unresolved spine paths. EPUB
  follows package reading-spine order and records original internal member path
  plus paragraph ordinal. No invented printed pages.
- Text/Markdown/RST/JSONL use original line ranges; CSV/TSV use parsed row indices.
  Google-native documents, unsupported formats, videos, raw images and audio
  require explicit original-locator packets; no automatic conversion claims.

## Bounded reuse and scope

```python
from pathlib import Path
from hoc90_v3.materials import LocalMaterial, SourceGap

with LocalMaterial(Path("/private/selected-original.pdf"), "selected-source") as reader:
    # Full-file SHA-256 and MD5 are computed once; pages are always physical.
    print(reader.page_count)
    packet = reader.packet(page_start=1, page_end=min(20, reader.page_count))
    print(packet["coverage"])
```

`read_bytes` retains the prior blocks/warnings return contract; `local_packet`
and `drive_packet` retain their original signatures and add optional keyword
arguments above. `DriveMaterial(service, file_id, source_id, **options)` is a
reusable reader for one explicitly selected binary Drive file, not a folder scan.
The direct API's optional `google-api-python-client` media downloader streams
large PDFs in bounded chunks into a private system temporary directory. File
size, identity, version, timestamps and available provider MD5/SHA-256 are
checked before/after download; each extracted packet rechecks metadata.
No native export or shortcut follow; temp material is removed on context exit.

Bounds: in-memory binary inputs 40 MiB; local or streamed Drive PDF 2 GiB;
maximum 100 physical pages per PDF packet (default 20), 20 OCR and 20 visual
attempts per packet and bounded OCR raster size. Markup/OOXML have compressed
input, member-count and uncompressed-size limits. These bounds are **not a
security sandbox** for malicious file formats; use trusted originals.

Packet `coverage` distinguishes attempted window from extractable evidence:

- `page_count`, `page_start`, `page_end`
- `pages_with_extractable_evidence`
- `pages_without_extractable_evidence`
- `native_text_pages`, `ocr_text_pages`, `visual_candidate_pages`
- `uninterpreted_visual_regions` when visuals are enabled (bounded metadata).

A blank or textless-only window raises `SourceGap` with coverage, never a synthetic
text block. A whole-file text/markup attempt is not verified completeness.
The corpus/receipt layer must distinguish full attempted coverage from extraction
gaps and from reviewed medical claims.

Parser revisions include adapter version, PDF engine version and explicit
OCR/visual settings (OCR language-pack bytes signature when available). The /2
adapter emits changed locators, so a previously indexed /1 revision requires
explicit replacement/reindex; it is never silently mixed with old evidence.

## Validation

```bash
python -m unittest discover -s hoc90_v3/tests -p test_document_adapters.py -v
```

Synthetic fixtures verify multi-column order, native TOC and printed labels,
physical page coverage, empty source gaps, actual caption/table regions,
local file changes, explicit OCR behavior, HTML/EPUB inert reading spine,
OOXML negative shared-string rejection, and simulated Drive metadata drift,
bounded streaming, checksum and cleanup. The fixture exercised an English OCR
scan with local Tesseract on this host; Vietnamese Tesseract language data was
not installed/licensed by this work. Direct Google API network access, Docling,
MarkItDown, RAG-Anything and actual medical corpus completeness were not tested.
No real source text is in logs, tests or tracked files. Medical correctness and
source claim coverage still require original inspection and independent
evaluation. 
