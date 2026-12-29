"""Read only explicitly selected materials. Extracted chunks are candidates, not truth."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

PARSER = "hoc90-v3-materials/2"
MAX_LOCAL_PDF_BYTES = 2 * 1024 * 1024 * 1024
MAX_BYTES = 40 * 1024 * 1024
MAX_BLOCK = 1600
MAX_BLOCKS = 20_000
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"

class SourceGap(ValueError):
    """A source cannot support this retrieval attempt; never invent evidence."""
    def __init__(self, message, *, coverage=None):
        super().__init__(message)
        self.coverage = coverage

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

def _pdf_result(doc, page_start, page_end, *, pdf_ocr=False, ocr_language="eng", pdf_visuals=False):
    from .pdf_native import extract_window
    try:
        return extract_window(doc, _split, page_start, page_end, pdf_ocr=pdf_ocr,
                              ocr_language=ocr_language, pdf_visuals=pdf_visuals)
    except ValueError as e:
        raise SourceGap(str(e)) from e

def _pdf_blocks(doc, page_start, page_end):
    # Compatibility with the original bounded-window helper.
    blocks, warnings, _ = _pdf_result(doc, page_start, page_end)
    return blocks, warnings

def _pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError as e:
        raise SourceGap("Install PyMuPDF or read verified page windows via GPT.") from e

def _parser_id(ext, pdf_ocr, ocr_language, pdf_visuals):
    if ext != ".pdf":
        return PARSER
    pymupdf = _pymupdf()
    ocr = "off"
    if pdf_ocr:
        from .pdf_native import tesseract_data
        paths = tesseract_data(ocr_language)
        signature = "unavailable"
        if paths:
            h = hashlib.sha256()
            for language_file in paths:
                with language_file.open("rb") as file:
                    for chunk in iter(lambda: file.read(1024 * 1024), b""):
                        h.update(chunk)
            signature = h.hexdigest()[:16]
        ocr = f"{ocr_language}-data-{signature}"
    return f"{PARSER}-pdf-{pymupdf.VersionBind}-ocr={ocr}-visual={int(pdf_visuals)}"

def _check_blocks(blocks, coverage=None):
    if not blocks:
        raise SourceGap("No usable extractable evidence; inspect original/OCR or provide a bounded locator packet.",
                        coverage=coverage)
    if len(blocks) > MAX_BLOCKS:
        raise SourceGap("Too many blocks; select a smaller document/window.", coverage=coverage)

def _read_bytes_result(data: bytes, filename: str, *, page_start: int | None = None,
                       page_end: int | None = None, pdf_ocr=False, ocr_language="eng",
                       pdf_visuals=False) -> tuple[list[dict], list[str], dict]:
    if len(data) > MAX_BYTES:
        raise SourceGap("File exceeds bounded parser size; select a smaller verified file/window.")
    ext = Path(filename).suffix.lower()
    blocks: list[dict] = []
    warnings: list[str] = []
    coverage: dict = {"format": ext.lstrip("."), "full_file_attempted": True}
    if ext == ".pdf":
        pymupdf = _pymupdf()
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                blocks, warnings, coverage = _pdf_result(doc, page_start, page_end, pdf_ocr=pdf_ocr,
                                                        ocr_language=ocr_language, pdf_visuals=pdf_visuals)
        except SourceGap:
            raise
        except (RuntimeError, ValueError) as e:
            raise SourceGap("PDF cannot be opened/read; inspect original file.") from e
    elif ext in {".docx", ".pptx", ".xlsx"}:
        from .office import read_ooxml
        try:
            blocks=read_ooxml(data,ext,_split)
        except (ValueError,KeyError,ET.ParseError,zipfile.BadZipFile) as e:
            raise SourceGap("OOXML parse failed; inspect original selected file.") from e
        warnings.append("OOXML candidate text/cells only; inspect original layout, images, tables, units and formulas. No macros or formulas executed.")
    elif ext in {".html", ".htm", ".xhtml", ".epub"}:
        from .markup import html_blocks, epub_blocks
        try:
            blocks = epub_blocks(data, _split) if ext == ".epub" else html_blocks(data, _split)
        except (ValueError, KeyError, ET.ParseError, zipfile.BadZipFile, RuntimeError) as e:
            raise SourceGap(f"Markup parse failed: {type(e).__name__}; inspect original selected file.") from e
        warnings.append("Markup structural text candidates only; no scripts, remote assets, images, rendered layout or printed page numbers evaluated.")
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
    _check_blocks(blocks, coverage)
    return blocks, warnings, coverage

def read_bytes(data: bytes, filename: str, *, page_start: int | None = None,
               page_end: int | None = None, pdf_ocr=False, ocr_language="eng",
               pdf_visuals=False) -> tuple[list[dict], list[str]]:
    """Read a bounded input with backward-compatible blocks/warnings pair."""
    blocks, warnings, _ = _read_bytes_result(data, filename, page_start=page_start,
                                             page_end=page_end, pdf_ocr=pdf_ocr,
                                             ocr_language=ocr_language, pdf_visuals=pdf_visuals)
    return blocks, warnings

def _stat_signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_dev

class LocalMaterial:
    """Read one immutable selected original and hash it once for many PDF windows.

    Context manager retains an open local PDF handle only; it does not copy the
    corpus or expand path scope. Each packet rechecks file identity/stat metadata.
    A change requires a new explicit input revision.
    """
    def __init__(self, path: Path, source_id: str, *, pdf_ocr=False, ocr_language="eng", pdf_visuals=False):
        self.path = Path(path)
        self.source_id = source_id
        self.options = {"pdf_ocr": pdf_ocr, "ocr_language": ocr_language, "pdf_visuals": pdf_visuals}
        self.doc = None
        self.data = None
        self.signature = None
        self.fingerprint = None
        self.md5 = None
        self.page_count = None
        self.parser = None
        self.opened = False

    def _unchanged(self):
        if self.path.is_symlink() or not self.path.is_file() or _stat_signature(self.path) != self.signature:
            raise SourceGap("Local file changed during extraction; retry selected version.")

    def __enter__(self):
        if self.opened:
            raise RuntimeError("Local material already open.")
        if self.path.is_symlink() or not self.path.is_file():
            raise SourceGap("Select an existing non-symlink file.")
        self.signature = _stat_signature(self.path)
        ext = self.path.suffix.lower()
        ceiling = MAX_LOCAL_PDF_BYTES if ext == ".pdf" else MAX_BYTES
        if self.signature[0] > ceiling:
            raise SourceGap("Selected local file exceeds bounded parser size.")
        try:
            if ext == ".pdf":
                pymupdf = _pymupdf()
                h, md5 = hashlib.sha256(), hashlib.md5()
                with self.path.open("rb") as file:
                    for chunk in iter(lambda: file.read(1024 * 1024), b""):
                        h.update(chunk)
                        md5.update(chunk)
                self.fingerprint, self.md5 = h.hexdigest(), md5.hexdigest()
                try:
                    self.doc = pymupdf.open(str(self.path))
                except (RuntimeError, ValueError) as e:
                    raise SourceGap("PDF cannot be opened/read; inspect original file.") from e
                if self.doc.needs_pass:
                    raise SourceGap("Encrypted PDF cannot be read.")
                self.page_count = self.doc.page_count
                if not self.page_count:
                    raise SourceGap("PDF has no pages; inspect original.")
            else:
                self.data = self.path.read_bytes()
                self.fingerprint = digest(self.data)
                self.md5 = hashlib.md5(self.data).hexdigest()
            self._unchanged()
            self.parser = _parser_id(ext, **self.options)
            self.opened = True
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.doc is not None:
            self.doc.close()
            self.doc = None
        self.data = None
        self.opened = False

    def packet(self, *, page_start=None, page_end=None) -> dict:
        if not self.opened:
            raise RuntimeError("Use LocalMaterial inside a context manager.")
        self._unchanged()
        if self.doc is not None:
            blocks, warnings, coverage = _pdf_result(self.doc, page_start, page_end, **self.options)
        else:
            blocks, warnings, coverage = _read_bytes_result(self.data, self.path.name,
                                                           page_start=page_start, page_end=page_end,
                                                           **self.options)
        self._unchanged()
        _check_blocks(blocks, coverage)
        return {"source_id": self.source_id, "title": self.path.name, "origin": "local",
                "original_id": self.source_id, "version": self.fingerprint, "fingerprint": self.fingerprint,
                "original_md5": self.md5,
                "fingerprint_kind": "original_bytes", "parser": self.parser, "blocks": blocks,
                "warnings": warnings, "coverage": coverage}

def local_packet(path: Path, source_id: str, *, page_start=None, page_end=None,
                 pdf_ocr=False, ocr_language="eng", pdf_visuals=False) -> dict:
    with LocalMaterial(path, source_id, pdf_ocr=pdf_ocr, ocr_language=ocr_language, pdf_visuals=pdf_visuals) as reader:
        return reader.packet(page_start=page_start, page_end=page_end)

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

_DRIVE_FIELDS = "id,name,mimeType,size,version,modifiedTime,md5Checksum,sha256Checksum,trashed"
_DRIVE_IDENTITY = ("id", "name", "mimeType", "version", "size", "md5Checksum", "sha256Checksum", "modifiedTime", "trashed")
_DOWNLOAD_CHUNK = 8 * 1024 * 1024

class _BoundedDownload:
    def __init__(self, file, size):
        self.file, self.size, self.count = file, size, 0
        self.md5, self.sha256 = hashlib.md5(), hashlib.sha256()

    def write(self, data):
        if not isinstance(data, bytes) or self.count + len(data) > self.size:
            raise SourceGap("Drive download exceeds declared bounded size.")
        written = self.file.write(data)
        if written != len(data):
            raise SourceGap("Incomplete private download write.")
        self.count += written
        self.md5.update(data)
        self.sha256.update(data)
        return written

def _download_size_bounded(request, target, declared_size, *, downloader_factory=None):
    """Download only the requested original; stream large files without materializing RAM."""
    with target.open("xb") as file:
        sink = _BoundedDownload(file, declared_size)
        if declared_size <= MAX_BYTES and downloader_factory is None:
            sink.write(request.execute())
        else:
            if downloader_factory is None:
                try:
                    from googleapiclient.http import MediaIoBaseDownload
                    downloader_factory = MediaIoBaseDownload
                except ImportError as e:
                    raise SourceGap("Large Drive file requires google-api-python-client streaming or an explicitly authorized materialized original.") from e
            downloader = downloader_factory(sink, request, chunksize=_DOWNLOAD_CHUNK)
            done = False
            # Bound number of requests independently from byte count to stop a
            # mistaken or malicious non-progressing stream. Retries are caller-controlled.
            for _ in range((declared_size + _DOWNLOAD_CHUNK - 1) // _DOWNLOAD_CHUNK + 16):
                before = sink.count
                _, done = downloader.next_chunk(num_retries=0)
                if done:
                    break
                if sink.count == before:
                    raise SourceGap("Drive streaming made no progress.")
            if not done:
                raise SourceGap("Drive streaming exceeded bounded request count.")
        if sink.count != declared_size:
            raise SourceGap("Drive download size mismatch.")
        return sink.md5.hexdigest(), sink.sha256.hexdigest()

class DriveMaterial:
    """Read one selected binary Drive file into a short-lived private temp folder.

    For large PDFs the optional API's media downloader streams bounded chunks.
    A reusable reader avoids repeatedly fetching/hashing the same bytes across
    windows. Metadata is read before/after download and after each packet.
    No native-file export or shortcut follow occurs implicitly.
    """
    def __init__(self, service, file_id, source_id, *, pdf_ocr=False, ocr_language="eng", pdf_visuals=False):
        self.service, self.file_id, self.source_id = service, file_id, source_id
        self.options = {"pdf_ocr": pdf_ocr, "ocr_language": ocr_language, "pdf_visuals": pdf_visuals}
        self.temp = self.reader = self.meta = self.page_count = None

    def _metadata(self):
        return self.service.files().get(fileId=self.file_id, fields=_DRIVE_FIELDS,
                                        supportsAllDrives=True).execute()

    def _unchanged(self):
        after = self._metadata()
        if any(after.get(k) != self.meta.get(k) for k in _DRIVE_IDENTITY):
            raise SourceGap("Drive file changed during read; retry selected revision.")

    def __enter__(self):
        if self.reader is not None:
            raise RuntimeError("Drive material already open.")
        self.meta = self._metadata()
        if self.meta.get("id") != self.file_id or self.meta.get("trashed") or not self.meta.get("version"):
            raise SourceGap("File unavailable or version unknown.")
        mime = self.meta.get("mimeType")
        name = self.meta.get("name")
        if not isinstance(mime, str) or not isinstance(name, str) or not name:
            raise SourceGap("Drive MIME/name unavailable.")
        if mime.startswith("application/vnd.google-apps."):
            raise SourceGap("Native Google files, shortcuts and folders require connector/original-locator packets; no implicit export or follow.")
        ext = Path(name).suffix.lower()
        if mime == "application/pdf" and not ext:
            ext = ".pdf"
        if not ext or len(ext) > 12 or any(not c.isascii() or not c.isalnum() for c in ext[1:]):
            raise SourceGap("Drive extension unavailable/unsupported.")
        ceiling = MAX_LOCAL_PDF_BYTES if ext == ".pdf" else MAX_BYTES
        try:
            declared = int(self.meta["size"])
        except (TypeError, ValueError, KeyError) as e:
            raise SourceGap("Drive file missing bounded size.") from e
        if not 0 <= declared <= ceiling:
            raise SourceGap("Drive file exceeds bounded size.")
        try:
            # TemporaryDirectory creates a private directory, outside the Git
            # working tree by default; never use names supplied by source files.
            temp_root = Path(tempfile.gettempdir()).resolve()
            if any((root / ".git").exists() for root in (temp_root, *temp_root.parents)):
                raise SourceGap("Use a private temporary directory outside Git.")
            self.temp = tempfile.TemporaryDirectory(prefix="h90v3-drive-", dir=temp_root)
            target = Path(self.temp.name) / ("selected" + ext)
            request = self.service.files().get_media(fileId=self.file_id, supportsAllDrives=True)
            md5, sha256 = _download_size_bounded(request, target, declared)
            self._unchanged()
            if self.meta.get("md5Checksum") and md5 != self.meta["md5Checksum"]:
                raise SourceGap("Drive MD5 checksum mismatch.")
            if self.meta.get("sha256Checksum") and sha256 != self.meta["sha256Checksum"]:
                raise SourceGap("Drive SHA-256 checksum mismatch.")
            self.reader = LocalMaterial(target, self.source_id, **self.options)
            self.reader.__enter__()
            if self.reader.fingerprint != sha256:
                raise SourceGap("Private temporary file fingerprint disagrees with downloaded bytes.")
            self.page_count = self.reader.page_count
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.reader is not None:
            self.reader.__exit__(None, None, None)
            self.reader = None
        if self.temp is not None:
            self.temp.cleanup()
            self.temp = None

    def packet(self, *, page_start=None, page_end=None):
        if self.reader is None:
            raise RuntimeError("Use DriveMaterial inside a context manager.")
        self._unchanged()
        try:
            packet = self.reader.packet(page_start=page_start, page_end=page_end)
        except SourceGap:
            self._unchanged()
            raise
        self._unchanged()
        packet.update({"source_id": self.source_id, "title": self.meta["name"], "origin": "drive",
                       "original_id": self.file_id, "version": str(self.meta["version"])})
        return packet


def drive_packet(service, file_id: str, source_id: str, *, page_start=None, page_end=None,
                 pdf_ocr=False, ocr_language="eng", pdf_visuals=False) -> dict:
    # Preserve the original API; repeated PDF windows can reuse DriveMaterial.
    with DriveMaterial(service, file_id, source_id, pdf_ocr=pdf_ocr,
                       ocr_language=ocr_language, pdf_visuals=pdf_visuals) as reader:
        return reader.packet(page_start=page_start, page_end=page_end)
