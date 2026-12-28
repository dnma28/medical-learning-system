"""Read only explicitly selected materials. Extracted chunks are candidates, not truth."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

PARSER = "hoc90-v3-materials/1"
MAX_BYTES = 40 * 1024 * 1024
MAX_BLOCK = 1600
MAX_BLOCKS = 20_000
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"

class SourceGap(ValueError):
    pass

def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def _split(text: str, location: dict[str, Any]) -> list[dict]:
    """Bound blocks at word boundaries; preserve character offsets within the locator."""
    rows = []
    start = 0
    while start < len(text):
        end = min(start + MAX_BLOCK, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + MAX_BLOCK // 2, end)
            if cut > start:
                end = cut + 1
        fragment = text[start:end]
        if fragment.strip():
            rows.append({"locator": {**location, "char_start": start, "char_end": end},
                         "kind": "text", "text": fragment})
        start = end
    return rows

def _pdf_blocks(doc, page_start, page_end):
    blocks=[]
    warnings=[]
    if doc.needs_pass:
        raise SourceGap("Encrypted PDF cannot be read.")
    start = 1 if page_start is None else page_start
    end = min(doc.page_count, start + 19) if page_end is None else page_end
    if not 1 <= start <= end <= doc.page_count or end - start >= 100:
        raise SourceGap("Choose a valid PDF window of at most 100 physical pages.")
    if start != 1 or end != doc.page_count:
        warnings.append(f"PARTIAL: physical pages {start}-{end} of {doc.page_count}")
    for p in range(start - 1, end):
        page = doc[p]
        paragraphs = page.get_text("blocks", sort=True)
        found = False
        for item in paragraphs:
            if len(item) > 6 and item[6] == 0 and item[4].strip():
                found = True
                blocks.extend(_split(item[4], {"type": "pdf_block", "page": p + 1,
                   "printed_label": page.get_label() or None,
                   "bbox": [round(float(x), 2) for x in item[:4]],
                   "block": int(item[5])}))
        if not found:
            warnings.append(f"SOURCE_GAP: no extractable text on physical page {p + 1}")
    warnings.append("Figures/tables/equations require original-page inspection; extracted text alone is not visual verification.")
    return blocks, warnings

def read_bytes(data: bytes, filename: str, *, page_start: int | None = None,
               page_end: int | None = None) -> tuple[list[dict], list[str]]:
    if len(data) > MAX_BYTES:
        raise SourceGap("File exceeds bounded parser size; select a smaller verified file/window.")
    ext = Path(filename).suffix.lower()
    blocks: list[dict] = []
    warnings: list[str] = []
    if ext == ".pdf":
        try:
            import pymupdf
        except ImportError as e:
            raise SourceGap("Install PyMuPDF or read verified page windows via GPT.") from e
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            blocks, warnings = _pdf_blocks(doc, page_start, page_end)
    elif ext in {".docx", ".pptx", ".xlsx"}:
        from .office import read_ooxml
        try:
            blocks=read_ooxml(data,ext,_split)
        except (ValueError,KeyError,ET.ParseError,zipfile.BadZipFile) as e:
            raise SourceGap("OOXML parse failed; inspect original selected file.") from e
        warnings.append("OOXML candidate text/cells only; inspect original layout, images, tables, units and formulas. No macros or formulas executed.")
    elif ext in {".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".jsonl"}:
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise SourceGap("Unsupported text encoding; convert a copy and preserve original identity.") from e
        if ext in {".csv", ".tsv"}:
            reader = csv.reader(io.StringIO(source, newline=""), delimiter="\t" if ext == ".tsv" else ",")
            row_no = 0
            for row in reader:
                row_no += 1
                text = json.dumps(row, ensure_ascii=False)
                for b in _split(text, {"type": "table_row", "row": row_no}):
                    b["kind"] = "table"
                    blocks.append(b)
            warnings.append("Confirm headers, units and original table cells before teaching.")
        else:
            lines = source.splitlines(keepends=True)
            # Keep paragraph boundaries, line ranges, and bounded blocks.
            start = 0
            while start < len(lines):
                end = start + 1
                size = len(lines[start])
                while end < len(lines) and lines[end].strip() and size + len(lines[end]) <= MAX_BLOCK:
                    size += len(lines[end])
                    end += 1
                blocks.extend(_split("".join(lines[start:end]), {"type": "text_lines", "line_start": start + 1, "line_end": end}))
                start = end
    else:
        raise SourceGap(f"No native parser for {ext or 'this format'}; use a verified original locator packet, not a guessed conversion.")
    if not blocks:
        raise SourceGap("No usable extractable evidence; inspect original/OCR or provide a bounded locator packet.")
    if len(blocks) > MAX_BLOCKS:
        raise SourceGap("Too many blocks; select a smaller document/window.")
    return blocks, warnings

def local_packet(path: Path, source_id: str, *, page_start=None, page_end=None) -> dict:
    if path.is_symlink() or not path.is_file():
        raise SourceGap("Select an existing non-symlink file.")
    before=path.stat()
    if path.suffix.lower()==".pdf" and before.st_size>MAX_BYTES:
        if before.st_size>2*1024*1024*1024:
            raise SourceGap("PDF exceeds 2 GiB local safety bound.")
        try:
            import pymupdf
        except ImportError as e:
            raise SourceGap("Install PyMuPDF for local PDF windows.") from e
        h=hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda:file.read(1024*1024),b""):
                h.update(chunk)
        fingerprint=h.hexdigest()
        with pymupdf.open(str(path)) as doc:
            blocks,warnings=_pdf_blocks(doc,page_start,page_end)
        if not blocks or len(blocks)>MAX_BLOCKS:
            raise SourceGap("Selected PDF window has no usable bounded text.")
    else:
        if before.st_size>MAX_BYTES:
            raise SourceGap("File exceeds bounded parser size.")
        data=path.read_bytes()
        fingerprint=digest(data)
        blocks,warnings=read_bytes(data,path.name,page_start=page_start,page_end=page_end)
    after=path.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):
        raise SourceGap("Local file changed during extraction; retry selected version.")
    return {"source_id": source_id, "title": path.name, "origin": "local",
            "original_id": source_id, "version": fingerprint, "fingerprint": fingerprint,
            "fingerprint_kind": "original_bytes", "parser": PARSER,
            "blocks": blocks, "warnings": warnings}

def inventory_local(folder: Path, max_items: int = 2000) -> list[dict]:
    if folder.is_symlink() or not folder.is_dir() or max_items < 1:
        raise ValueError("Select a real folder and positive bound.")
    result = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        if len(result) >= max_items:
            raise SourceGap("Inventory exceeds limit; narrow the selected folder.")
        result.append({"path": str(path.relative_to(folder)), "size": path.stat().st_size,
                       "extension": path.suffix.lower()})
    return result

def drive_inventory(service, folder_id: str, max_items: int = 2000) -> list[dict]:
    """Metadata-only, read-only, bounded. Never follow shortcuts or broaden scope."""
    if not folder_id or max_items < 1:
        raise ValueError("Explicit folder ID and positive bound required.")
    root = service.files().get(fileId=folder_id, fields="id,mimeType,trashed",
                               supportsAllDrives=True).execute()
    if root.get("mimeType") != FOLDER or root.get("trashed"):
        raise SourceGap("Selected root is not an available folder.")
    queue = [folder_id]
    seen = {folder_id}
    result = []
    while queue:
        parent = queue.pop(0)
        token = None
        tokens = set()
        # Drive IDs are opaque; reject query delimiters rather than interpolating them.
        if any(ch in parent for ch in "'\\"):
            raise SourceGap("Invalid folder ID.")
        while True:
            page = service.files().list(q=f"'{parent}' in parents and trashed = false",
                fields="nextPageToken,incompleteSearch,files(id,name,mimeType,size,version,modifiedTime,md5Checksum)",
                pageSize=100, pageToken=token, supportsAllDrives=True,
                includeItemsFromAllDrives=True).execute()
            if page.get("incompleteSearch"):
                raise SourceGap("Drive reported incomplete search; inventory not certified complete.")
            for item in page.get("files", []):
                fid = item["id"]
                if fid in seen:
                    continue
                if len(result) >= max_items:
                    raise SourceGap("Inventory limit reached; narrow folder (no partial success).")
                seen.add(fid)
                result.append(item)
                if item["mimeType"] == FOLDER:
                    queue.append(fid)
            token = page.get("nextPageToken")
            if not token:
                break
            if token in tokens:
                raise SourceGap("Drive pagination loop; incomplete inventory.")
            tokens.add(token)
    return result

def drive_service():
    """Only a user-configured read-only OAuth/ADC credential; no secrets in Git."""
    try:
        import google.auth
        from googleapiclient.discovery import build
    except ImportError as e:
        raise SourceGap("Install google-api-python-client and google-auth or use the ChatGPT Drive connector.") from e
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=creds, cache_discovery=False)

def drive_packet(service, file_id: str, source_id: str, *, page_start=None, page_end=None) -> dict:
    # Explicit file selection is authorization to read only that file.
    fields = "id,name,mimeType,size,version,modifiedTime,md5Checksum,trashed"
    meta = service.files().get(fileId=file_id, fields=fields, supportsAllDrives=True).execute()
    if meta.get("id") != file_id or meta.get("trashed") or not meta.get("version"):
        raise SourceGap("File unavailable or version unknown.")
    mime = meta["mimeType"]
    if mime.startswith("application/vnd.google-apps."):
        raise SourceGap("Native Google files, shortcuts and folders require connector/original-locator packets; no implicit export or follow.")
    if int(meta.get("size", MAX_BYTES + 1)) > MAX_BYTES:
        raise SourceGap("Drive file missing bounded size or too large.")
    data = service.files().get_media(fileId=file_id, supportsAllDrives=True).execute()
    if not isinstance(data, bytes) or len(data) != int(meta["size"]) or len(data) > MAX_BYTES:
        raise SourceGap("Drive download size mismatch or limit reached.")
    after = service.files().get(fileId=file_id, fields=fields, supportsAllDrives=True).execute()
    if any(after.get(k) != meta.get(k) for k in ("id", "version", "size", "md5Checksum", "modifiedTime", "trashed")):
        raise SourceGap("Drive file changed during read; retry selected revision.")
    if meta.get("md5Checksum") and hashlib.md5(data).hexdigest() != meta["md5Checksum"]:
        raise SourceGap("Drive checksum mismatch.")
    blocks, warnings = read_bytes(data, meta["name"], page_start=page_start, page_end=page_end)
    return {"source_id": source_id, "title": meta["name"], "origin": "drive",
            "original_id": file_id, "version": str(meta["version"]), "fingerprint": digest(data),
            "fingerprint_kind": "original_bytes", "parser": PARSER, "blocks": blocks,
            "warnings": warnings}
