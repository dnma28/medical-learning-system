"""Conservative, page-grounded PDF text/visual candidates.

The original document has the final word.  Native order, bookmark association,
OCR, nearby captions and detected table structure are all extraction candidates.
No remote model, image interpretation or cloud OCR is invoked here.
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import re
from pathlib import Path
from bisect import bisect_right

MAX_PAGES = 100
MAX_CHUNKS = 20_000
MAX_OCR_PAGES = 20
MAX_VISUAL_PAGES = 20
MAX_OCR_PIXELS = 12_000_000
OCR_DPI = 200
MAX_OUTLINE = 10_000
MAX_VISUAL_REGIONS = 20
MAX_TABLE_ROWS = 80
MAX_TABLE_COLS = 30
CAPTION = re.compile(r"^\s*(?:fig(?:ure)?\.?|hình|hinh|abb\.?|figura)\s*[\dIVX]", re.IGNORECASE)


def valid_bbox(coords):
    if len(coords) != 4 or any(not math.isfinite(float(v)) for v in coords):
        return None
    b = [round(float(v), 2) for v in coords]
    if b[0] < b[2] and b[1] < b[3]:
        return b
    return None


def _native_rows(page, textpage=None):
    kwargs = {"sort": False}
    if textpage is not None:
        kwargs["textpage"] = textpage
    rows = []
    for item in page.get_text("blocks", **kwargs):
        if len(item) < 7 or item[6] != 0 or not isinstance(item[4], str) or not item[4].strip():
            continue
        bbox = valid_bbox(item[:4])
        if bbox is None:
            continue
        rows.append({"bbox": bbox, "text": item[4], "block": int(item[5])})
    return rows


def ordered_rows(rows, width):
    """Conservative left-to-right two-column heuristic; not verified reading order.

    Full-width blocks act as horizontal separators only when they do not overlap
    column text.  Ambiguous layouts fall back to geometric top-to-bottom sorting.
    The original block IDs and bboxes never change.
    """
    geometric = sorted(rows, key=lambda r: (r["bbox"][1], r["bbox"][0], r["block"]))
    mid = width / 2
    left = [r for r in rows if r["bbox"][2] <= mid + 3 and r["bbox"][0] < mid - width * .12]
    right = [r for r in rows if r["bbox"][0] >= mid - 3 and r["bbox"][2] > mid + width * .12]
    if not left or not right:
        return geometric, "geometric_candidate"

    def substantial(seq):
        return sum(len(r["text"].strip()) for r in seq) >= 45

    def yspan(seq):
        return min(r["bbox"][1] for r in seq), max(r["bbox"][3] for r in seq)

    ly, ry = yspan(left), yspan(right)
    if not substantial(left) or not substantial(right) or min(ly[1], ry[1]) - max(ly[0], ry[0]) < 12:
        return geometric, "geometric_candidate"
    if max(r["bbox"][2] for r in left) > min(r["bbox"][0] for r in right) + 3:
        return geometric, "ambiguous_geometric_candidate"
    assigned = {id(r) for r in left + right}
    separators = sorted((r for r in rows if id(r) not in assigned), key=lambda r: (r["bbox"][1], r["bbox"][0]))
    # An overlapping separator may be an inset, caption or table. Avoid
    # inventing column order when that association is unclear.
    for separator in separators:
        y0, y1 = separator["bbox"][1], separator["bbox"][3]
        if any(min(y1, r["bbox"][3]) - max(y0, r["bbox"][1]) > 3 for r in left + right):
            return geometric, "ambiguous_geometric_candidate"
    out = []
    ll, rr = sorted(left, key=lambda r: (r["bbox"][1], r["bbox"][0])), sorted(right, key=lambda r: (r["bbox"][1], r["bbox"][0]))
    li = ri = 0
    for separator in separators:
        y = separator["bbox"][1]
        while li < len(ll) and ll[li]["bbox"][1] < y:
            out.append(ll[li])
            li += 1
        while ri < len(rr) and rr[ri]["bbox"][1] < y:
            out.append(rr[ri])
            ri += 1
        out.append(separator)
    out.extend(ll[li:])
    out.extend(rr[ri:])
    return out, "two_column_ltr_candidate"


def outline_pages(doc):
    """Return native bookmarks as physical-page hints, never printed page guesses."""
    try:
        raw = doc.get_toc(simple=True)
    except Exception:
        return {}, ["PDF bookmark extraction unavailable; no outline inferred."]
    if len(raw) > MAX_OUTLINE:
        return {}, ["PDF outline exceeds bound; no bookmark association emitted."]
    by_page = {}
    stack = []
    warnings = []
    for entry in raw:
        if len(entry) < 3:
            continue
        level, title, page = entry[:3]
        if not isinstance(level, int) or level < 1 or level > 20 or not isinstance(title, str):
            continue
        # Broken embedded UTF-16 can surface as lone surrogate code points.
        # Omit the optional outline hint rather than invent a repaired heading.
        try:
            title.encode("utf-8")
        except UnicodeEncodeError:
            if not warnings:
                warnings.append("Malformed PDF bookmark omitted. Use physical page locators.")
            stack.clear()
            if isinstance(page, int) and 1 <= page <= doc.page_count:
                by_page[page] = []
            continue
        title = " ".join(title.split())[:100]
        if not title:
            continue
        while stack and stack[-1][0] >= level:
            stack.pop()
        # An unresolvable destination may still be a containing heading.
        stack.append((level, title))
        if isinstance(page, int) and 1 <= page <= doc.page_count:
            by_page[page] = [t for _, t in stack[-4:]]
    return by_page, warnings


def _page_base(page, page_number, bookmarks, bookmark_keys):
    try:
        printed = page.get_label() or None
        if printed:
            printed.encode("utf-8")
    except Exception:
        printed = None
    base = {
        "page": page_number,
        "printed_label": printed[:80] if isinstance(printed, str) else None,
        "coordinate_space": "pymupdf_unrotated_page_points",
        "rotation": int(page.rotation),
    }
    idx = bisect_right(bookmark_keys, page_number) - 1
    if idx >= 0 and bookmarks[bookmark_keys[idx]]:
        dest = bookmark_keys[idx]
        base["outline_hint"] = bookmarks[dest]
        base["outline_destination_page"] = dest
    return base


def _page_size(page):
    rect = page.rect * page.derotation_matrix
    return float(rect.width), float(rect.height)


def _image_regions(page):
    # This is metadata, not pixel interpretation. Do not request image bytes
    # or decode entire source images just to find their original locations.
    results = []
    try:
        for index, item in enumerate(page.get_image_info(), 1):
            bbox = valid_bbox(item["bbox"])
            if bbox is None:
                continue
            results.append((index, bbox))
            if len(results) > MAX_VISUAL_REGIONS:
                break
    except Exception:
        return None, False
    return results[:MAX_VISUAL_REGIONS], len(results) > MAX_VISUAL_REGIONS


def tesseract_data(language):
    """Resolve installed language data explicitly. Never fetch or guess a language."""
    if not isinstance(language, str) or not re.fullmatch(r"[A-Za-z0-9_]{2,16}(?:\+[A-Za-z0-9_]{2,16}){0,3}", language):
        return None
    try:
        import pymupdf
        root = Path(pymupdf.get_tessdata())
        paths = [root / (name + ".traineddata") for name in language.split("+")]
        if all(p.is_file() and 0 < p.stat().st_size <= 64 * 1024 * 1024 for p in paths):
            return paths
    except (AttributeError, RuntimeError, OSError, TypeError, ValueError):
        pass
    return None


def _needs_ocr(rows, image_regions, width, height):
    chars = sum(len("".join(r["text"].split())) for r in rows)
    if chars == 0:
        return True
    if chars >= 40 or not image_regions or width <= 0 or height <= 0:
        return False
    # Recognize a near-full-page image with a tiny native header/footer.
    return any((b[2] - b[0]) * (b[3] - b[1]) > width * height * .40 for _, b in image_regions)


def _candidate_caption(image, rows):
    x0, y0, x1, y1 = image
    candidates = []
    for row in rows:
        if not CAPTION.match(row["text"]):
            continue
        a, b, c, d = row["bbox"]
        overlap = min(x1, c) - max(x0, a)
        if overlap < .30 * min(x1 - x0, c - a):
            continue
        below, above = b - y1, y0 - d
        distances = [v for v in (below, above) if -2 <= v <= 45]
        if distances:
            candidates.append((abs(min(distances, key=abs)), row))
    candidates.sort(key=lambda x: x[0])
    if not candidates or len(candidates) > 1 and candidates[1][0] - candidates[0][0] <= 10:
        return None
    return candidates[0][1]


def visual_candidates(page, base, rows, regions, split):
    """Associate actual nearby caption text with image rectangles; detect table rows.

    Uncaptioned images have a region only, never invented evidence text. Tables
    preserve the parser's actual cells (including nulls) and page/bbox/row
    location; they are not verified measurements or visual semantics.
    """
    blocks, count, warnings = [], 0, []
    # Do not assert which visual a caption describes if it is equally close to
    # more than one image. Compute unique associations before emitting.
    matches = [(idx, bbox, _candidate_caption(bbox, rows)) for idx, bbox in regions or []]
    for index, bbox, caption in matches:
        if not caption or sum(m[2] is caption for m in matches) > 1:
            continue
        location = {"type": "pdf_page", **base, "bbox": bbox, "image_index": index,
                    "caption_block": caption["block"], "caption_bbox": caption["bbox"],
                    "extraction": "native_caption_near_image_candidate", "visual_read_required": True}
        for block in split(caption["text"], location):
            block["kind"] = "image"
            blocks.append(block)
    try:
        # Some PyMuPDF builds announce table-finder diagnostics on stdout.
        # The CLI emits structured data; do not let library messages corrupt it.
        if hasattr(page, "find_tables") and rows:
            with contextlib.redirect_stdout(io.StringIO()):
                tables = page.find_tables().tables
            for index, table in enumerate(tables, 1):
                if index > MAX_VISUAL_REGIONS:
                    warnings.append("Table count exceeds per-page visual bound.")
                    break
                table_bbox = valid_bbox(table.bbox)
                if table_bbox is None or table.row_count > MAX_TABLE_ROWS or table.col_count > MAX_TABLE_COLS:
                    warnings.append("Table geometry/dimensions exceed bound; inspect original.")
                    continue
                extracted = table.extract()
                if len(extracted) != table.row_count or len(extracted) > MAX_TABLE_ROWS:
                    warnings.append("Table row geometry disagrees with extraction; inspect original.")
                    continue
                count += 1
                for ri, row in enumerate(extracted):
                    if len(row) != table.col_count:
                        warnings.append("Table row width disagrees with geometry; inspect original.")
                        continue
                    if not any(v is not None and str(v).strip() for v in row):
                        continue
                    # Refuse overlong cells rather than silently clipping a dose/unit.
                    if any(v is not None and (not isinstance(v, str) or len(v) > 5000) for v in row):
                        warnings.append("Table row contains oversized/nontext cells; inspect original.")
                        continue
                    text = json.dumps(row, ensure_ascii=False)
                    row_bbox = valid_bbox(table.rows[ri].bbox)
                    if row_bbox is None:
                        warnings.append("Table row bounding box unavailable; inspect original.")
                        continue
                    # Include per-cell bboxes where PyMuPDF supplies them, bounded
                    # to preserve the catalog locator length limit.
                    location = {"type": "pdf_page", **base, "bbox": row_bbox, "table_bbox": table_bbox,
                                "table_index": index, "row": ri + 1, "columns": table.col_count,
                                "extraction": "detected_table_row_candidate", "visual_read_required": True}
                    for block in split(text, location):
                        block["kind"] = "table"
                        blocks.append(block)
        elif rows:
            warnings.append("Installed PDF parser lacks table extraction capability.")
    except Exception:
        warnings.append("Table detection unavailable/failed; inspect original.")
    return blocks, count, warnings


def extract_window(doc, split, page_start=None, page_end=None, *, pdf_ocr=False, ocr_language="eng", pdf_visuals=False):
    """Extract a bounded physical PDF window and exact attempt coverage."""
    if doc.needs_pass:
        raise ValueError("Encrypted PDF cannot be read.")
    if not isinstance(pdf_ocr, bool) or not isinstance(pdf_visuals, bool):
        raise ValueError("PDF OCR and visual options must be boolean.")
    if not isinstance(ocr_language, str) or not re.fullmatch(r"[A-Za-z0-9_]{2,16}(?:\+[A-Za-z0-9_]{2,16}){0,3}", ocr_language):
        raise ValueError("Specify a bounded installed OCR language such as eng or eng+vie.")
    start = 1 if page_start is None else page_start
    end = min(doc.page_count, start + 19) if page_end is None else page_end
    if type(start) is not int or type(end) is not int or not 1 <= start <= end <= doc.page_count or end-start >= MAX_PAGES:
        raise ValueError("Choose a valid PDF window of at most 100 physical pages.")
    bookmarks, warnings = outline_pages(doc)
    bookmark_keys = sorted(bookmarks)
    if start != 1 or end != doc.page_count:
        warnings.append(f"PARTIAL: physical pages {start}-{end} of {doc.page_count}")
    blocks = []
    with_evidence, gap_pages, native_pages, ocr_pages, visual_pages = [], [], [], [], []
    ocr_attempts, visuals_attempted = 0, 0
    ocr_data = tesseract_data(ocr_language) if pdf_ocr else None
    visual_regions = []
    for p in range(start - 1, end):
        physical = p + 1
        try:
            page = doc[p]
            width, height = _page_size(page)
            base = _page_base(page, physical, bookmarks, bookmark_keys)
            native = _native_rows(page)
        except (ValueError, RuntimeError):
            gap_pages.append(physical)
            warnings.append(f"SOURCE_GAP: original PDF page {physical} cannot be read by parser.")
            continue
        if native:
            native_pages.append(physical)
        rows = native
        mode = "native_text"
        regions = []
        if pdf_visuals or pdf_ocr and sum(len(r["text"].strip()) for r in native) < 40:
            regions, capped = _image_regions(page)
            if regions is None:
                warnings.append(f"Page {physical}: image rectangle inspection unavailable.")
                regions = []
            if capped:
                warnings.append(f"Page {physical}: image regions truncated at inspection bound.")
        if pdf_ocr and _needs_ocr(native, regions, width, height):
            if ocr_attempts >= MAX_OCR_PAGES or width * height * (OCR_DPI / 72) ** 2 > MAX_OCR_PIXELS:
                warnings.append(f"Page {physical}: OCR deferred by bounded page/pixel budget.")
            elif not hasattr(page, "get_textpage_ocr") or ocr_data is None:
                warnings.append(f"Page {physical}: OCR capability/language data unavailable for {ocr_language}; inspect original.")
            else:
                ocr_attempts += 1
                try:
                    ocr_textpage = page.get_textpage_ocr(language=ocr_language, dpi=OCR_DPI, full=True,
                                                         tessdata=str(ocr_data[0].parent))
                    candidate = _native_rows(page, ocr_textpage)
                    if candidate:
                        rows, mode = candidate, "ocr_full_page_candidate"
                        ocr_pages.append(physical)
                    else:
                        warnings.append(f"Page {physical}: OCR produced no usable text.")
                except Exception:
                    warnings.append(f"Page {physical}: OCR failed/unavailable for {ocr_language}; inspect original.")
        ordered, order = ordered_rows(rows, width)
        if order == "ambiguous_geometric_candidate":
            warnings.append(f"Page {physical}: ambiguous reading order; inspect original layout.")
        # Keep candidate order but do not encode it as a claimed printed order.
        before = len(blocks)
        for row in ordered:
            locator = {"type": "pdf_block", **base, "bbox": row["bbox"], "block": row["block"],
                       "extraction": mode, "reading_order": order}
            if mode != "native_text":
                locator.update({"ocr_engine": "tesseract_via_pymupdf", "ocr_language": ocr_language, "ocr_dpi": OCR_DPI,
                                "visual_read_required": True})
            blocks.extend(split(row["text"], locator))
        if pdf_visuals:
            if visuals_attempted < MAX_VISUAL_PAGES:
                visuals_attempted += 1
                # Match only native caption text, not unverified OCR.
                visual, _, visual_warnings = visual_candidates(page, base, native, regions, split)
                blocks.extend(visual)
                if visual:
                    visual_pages.append(physical)
                for _, bbox in regions:
                    visual_regions.append({"page": physical, "bbox": bbox, "visual_read_required": True})
                warnings.extend(f"Page {physical}: {warn}" for warn in sorted(set(visual_warnings)))
            else:
                warnings.append(f"Page {physical}: visual extraction deferred by bounded page budget.")
        if len(blocks) == before:
            gap_pages.append(physical)
            warnings.append(f"SOURCE_GAP: no extractable evidence on physical page {physical}")
        else:
            with_evidence.append(physical)
        if len(blocks) > MAX_CHUNKS:
            raise ValueError("PDF chunk budget exceeded; use a smaller physical page window.")
    warnings.append("Figures, tables, equations, OCR, bookmark hints and reading order are candidates; inspect the original page/region.")
    coverage = {
        "format": "pdf", "page_count": doc.page_count, "page_start": start, "page_end": end,
        "pages_with_extractable_evidence": with_evidence, "pages_without_extractable_evidence": gap_pages,
        "native_text_pages": native_pages, "ocr_text_pages": ocr_pages, "visual_candidate_pages": visual_pages,
        "uninterpreted_visual_regions": visual_regions,
    }
    return blocks, warnings, coverage
