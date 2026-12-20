"""Read-only inventory and direct text evidence for learner-selected Drive materials."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import deque
from pathlib import Path
from typing import Any

from medical_learning_system.drive_source import build_google_drive_service
from medical_learning_system.hoc90.source_context import (
    SourceContextErrorCode,
    SourceContextUnavailable,
)
from medical_learning_system.sources import sha256_file

FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
FIELDS = (
    "id,name,mimeType,modifiedTime,version,size,sha256Checksum,driveId,trashed,"
    "capabilities(canDownload,canListChildren)"
)
GOOGLE_ROUTES = {
    "application/vnd.google-apps.document": "GOOGLE_DOCS_SECTION",
    "application/vnd.google-apps.presentation": "GOOGLE_SLIDES_WINDOW",
    "application/vnd.google-apps.spreadsheet": "GOOGLE_SHEETS_RANGE",
}
OFFICE_TYPES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "application/epub+zip",
    "text/html",
}
TEXT_TYPES = {"text/plain", "text/markdown", "text/x-markdown"}
MAX_TEXT_BYTES = 10 * 1024 * 1024
MAX_LINES = 200
MAX_CHARS = 60_000


def valid_id(value: str) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]+", value) is not None


def material_route(item: dict) -> str:
    """Plan an acquisition method, never assert parsing or teaching readiness."""
    mime = item.get("mimeType", "")
    if item.get("trashed") is True:
        return "ACCESS_REVIEW"
    if mime == FOLDER:
        return "FOLDER"
    if mime == SHORTCUT:
        return "SHORTCUT_REVIEW"
    if (item.get("capabilities") or {}).get("canDownload") is False:
        return "ACCESS_REVIEW"
    if mime in GOOGLE_ROUTES:
        return GOOGLE_ROUTES[mime]
    if mime == "application/pdf":
        return "PDF_WINDOW"
    if mime in TEXT_TYPES:
        return "TEXT_LINES"
    if mime in {"text/csv", "text/tab-separated-values"}:
        return "TABLE_RANGE_REVIEW"
    if mime in OFFICE_TYPES:
        return "MARKITDOWN_CANDIDATE"
    if mime.startswith("image/"):
        return "VISUAL_REVIEW"
    if mime.startswith(("audio/", "video/")):
        return "TRANSCRIPT_REVIEW"
    return "FORMAT_REVIEW"


def inventory_folder(service: Any, folder_id: str, *, max_items: int = 2000) -> dict:
    """Enumerate accessible descendants without reading content or following shortcuts."""
    if not valid_id(folder_id) or not 1 <= max_items <= 20_000:
        raise ValueError("Provide an exact folder ID and a finite inventory limit.")
    files = service.files()
    root = files.get(fileId=folder_id, fields=FIELDS, supportsAllDrives=True).execute()
    if (
        root.get("id") != folder_id
        or root.get("mimeType") != FOLDER
        or root.get("trashed") is True
        or (root.get("capabilities") or {}).get("canListChildren") is False
    ):
        raise SourceContextUnavailable("Select an accessible, non-trashed Drive folder.")
    pending = deque([root])
    seen = {folder_id: root}
    entries = []
    while pending:
        folder = pending.popleft()
        token = None
        tokens = set()
        while True:
            params = {
                "q": f"'{folder['id']}' in parents and trashed = false",
                "fields": f"nextPageToken,incompleteSearch,files({FIELDS})",
                "pageSize": 100,
                "supportsAllDrives": True,
                "includeItemsFromAllDrives": True,
            }
            if drive_id := folder.get("driveId"):
                params.update(corpora="drive", driveId=drive_id)
            if token:
                params["pageToken"] = token
            page = files.list(**params).execute()
            if page.get("incompleteSearch"):
                raise SourceContextUnavailable("Drive returned incomplete search results.")
            for item in page.get("files", []):
                item_id = item.get("id")
                if not valid_id(item_id) or not item.get("mimeType"):
                    raise SourceContextUnavailable("Invalid Drive metadata; retry inventory.")
                if item_id in seen:
                    if seen[item_id] != item:
                        raise SourceContextUnavailable(
                            "Conflicting metadata during inventory; refresh the selection.",
                            code=SourceContextErrorCode.REVIEW_REQUIRED,
                        )
                    continue
                if len(entries) >= max_items:
                    raise SourceContextUnavailable("Inventory limit reached; select a smaller folder.")
                seen[item_id] = item
                route = material_route(item)
                if route == "FOLDER":
                    if (item.get("capabilities") or {}).get("canListChildren") is False:
                        route = "ACCESS_REVIEW"
                    else:
                        pending.append(item)
                entries.append({
                    "drive_file_id": item_id,
                    "title": item.get("name"),
                    "mime_type": item["mimeType"],
                    "modified_time": item.get("modifiedTime"),
                    "provider_version": item.get("version"),
                    "size_bytes": item.get("size"),
                    "provider_sha256": item.get("sha256Checksum"),
                    "route": route,
                })
            token = page.get("nextPageToken")
            if not token:
                break
            if token in tokens:
                raise SourceContextUnavailable("Repeated Drive pagination token.")
            tokens.add(token)
    return {
        "status": "INVENTORY_ONLY",
        "folder_id": folder_id,
        "entries": sorted(entries, key=lambda item: item["drive_file_id"]),
    }


def read_text_window(
    path: Path, first: int, last: int, *, expected_sha256: str | None = None
) -> dict:
    if path.suffix.lower() not in {".txt", ".md", ".markdown"}:
        raise SourceContextUnavailable("Only local UTF-8 text/Markdown is supported here.")
    if not 1 <= first <= last < first + MAX_LINES:
        raise SourceContextUnavailable(
            f"Select 1–{MAX_LINES} physical lines.",
            code=SourceContextErrorCode.INVALID_REFERENCE,
        )
    with path.open("rb") as handle:
        raw = handle.read(MAX_TEXT_BYTES + 1)
    if len(raw) > MAX_TEXT_BYTES:
        raise SourceContextUnavailable("Text file exceeds the local read limit.")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise SourceContextUnavailable(
            "Text fingerprint changed; select and anchor the new version.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )
    text = raw.decode("utf-8-sig")
    if any(ord(char) < 32 and char not in "\t\r\n" for char in text):
        raise SourceContextUnavailable("Unsupported control characters in text.")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and not lines[-1]:
        lines.pop()
    if last > len(lines):
        raise SourceContextUnavailable(
            "Requested line window exceeds the file.",
            code=SourceContextErrorCode.INVALID_REFERENCE,
        )
    window = "\n".join(lines[first - 1:last])
    if not window.strip() or len(window) > MAX_CHARS:
        raise SourceContextUnavailable("Empty or oversized text window; select other lines.")
    if sha256_file(path) != digest:
        raise SourceContextUnavailable(
            "Text changed while being read; retry a fixed copy.",
            code=SourceContextErrorCode.REVIEW_REQUIRED,
        )
    return {
        "status": "EVIDENCE_CANDIDATES",
        "sha256": digest,
        "evidence": [
            {
                "locator": {"line": i},
                "text": line,
                "parser": "utf8-lines-v1",
            }
            for i, line in enumerate(lines[first - 1:last], first)
            if line.strip()
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--folder-id", help="Read-only inventory of an explicitly selected folder")
    group.add_argument("--text-file", type=Path, help="Private local .txt or .md copy")
    parser.add_argument("--max-items", type=int, default=2000)
    parser.add_argument("--lines", type=int, nargs=2, metavar=("FIRST", "LAST"))
    parser.add_argument("--drive-file-id", help="Exact original ID for a pinned local copy")
    parser.add_argument("--expected-sha256", help="Trusted acquisition hash for the local copy")
    args = parser.parse_args()
    if args.folder_id:
        if args.lines or args.drive_file_id or args.expected_sha256:
            parser.error("text-window options require --text-file")
    elif not args.lines:
        parser.error("--text-file requires --lines")
    if args.drive_file_id and (not valid_id(args.drive_file_id) or not args.expected_sha256):
        parser.error("Drive binding requires an exact ID and trusted --expected-sha256")
    if args.expected_sha256 and not re.fullmatch(r"[a-f0-9]{64}", args.expected_sha256):
        parser.error("--expected-sha256 requires 64 lowercase hex characters")
    try:
        if args.folder_id:
            result = inventory_folder(
                build_google_drive_service(), args.folder_id, max_items=args.max_items
            )
        else:
            result = read_text_window(
                args.text_file, *args.lines, expected_sha256=args.expected_sha256
            )
            result["drive_file_id"] = args.drive_file_id
    except SourceContextUnavailable as exc:
        print(json.dumps({"status": exc.code.value, "reason": str(exc)}), file=sys.stderr)
        return 1
    except Exception as exc:
        # Provider and filesystem errors can carry private metadata.
        print(json.dumps({"status": "SOURCE_GAP", "error_type": type(exc).__name__}),
              file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
