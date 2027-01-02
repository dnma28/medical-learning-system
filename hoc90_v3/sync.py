"""Read-only Drive to private SQLite worker. Never prints IDs or source content."""
from __future__ import annotations

import argparse
import json
import time
import tempfile
from pathlib import Path
from contextlib import closing

from .corpus import (Corpus, PDF, NATIVE_FORMATS, FIELDS, MAX_ROOTS, _metadata,
                     _same_snapshot, _options)
from .materials import (DriveMaterial, SourceGap, drive_service, _parser_id,
                        MAX_LOCAL_PDF_BYTES, MAX_BYTES)
from .store import Store, id_check, private_path, utc


def _check_live(c, service, f, reader=None):
    """Recheck current ancestry, permission, revision and observed bytes."""
    try:
        m = _metadata(service.files().get(fileId=f["id"], fields=FIELDS,
                                          supportsAllDrives=True).execute())
        if (not _same_snapshot(f, m) or m["can_download"] is not True
                or c._hash_conflict(f, m) or not c._live_ancestry(service, f, m)):
            raise SourceGap("Refresh Drive inventory.")
        if reader:
            for observed in (m, f):
                if (observed["sha256"] not in (None, reader.fingerprint)
                        or observed["md5"] not in (None, reader.md5)):
                    raise SourceGap("Refresh Drive checksums.")
    except Exception:
        with c.s.transaction():
            current = c._require_current(f)
            c._invalidate(current, "Sync could not confirm the selected Drive original.")
        raise


def _window(c, service, f, material, start, end, options):
    jid, attempt, receipt = c._job(f, mode="drive_api", page_start=start, page_end=end,
                                  options=options, retry=True)
    if receipt:
        return "cached_windows"
    try:
        try:
            packet = material.packet(page_start=start, page_end=end)
        except SourceGap as gap:
            # An empty, actually scanned window needs visual review. It must not
            # monopolize a worker forever or count as a successful extraction.
            info = gap.coverage or {}
            if (start and info.get("page_start") == start and info.get("page_end") == end
                    and info.get("page_count") == material.page_count
                    and info.get("pages_with_extractable_evidence") == []):
                _check_live(c, service, f, material.reader)
                coverage = c._coverage({"blocks": [], "coverage": info}, f, start, end)
                c._fail(jid, attempt, "VISUAL_REVIEW", coverage)
                return "empty_windows"
            raise
        _check_live(c, service, f, material.reader)
        # The selected provider revision has already been reconciled by the
        # inventory. Do not replace a live revision with a different parser.
        active = c._raw_revision(f)
        if active and active["parser"] != packet["parser"]:
            raise SourceGap("Parser change requires an explicit rebuild.")
        c._finish(jid, attempt, f, packet, start, end, replace=not active)
        return "indexed_windows"
    except Exception as err:
        c._fail(jid, attempt, type(err).__name__)
        raise


def _missing(total, attempted, width):
    """Yield only contiguous unattempted physical pages within each window."""
    start = 1
    while start <= total:
        if start in attempted:
            start += 1
            continue
        end = start
        while end < total and end-start+1 < width and end+1 not in attempted:
            end += 1
        yield start, end
        start = end + 1


def _plan(c, file, options):
    if (file["mime"] not in NATIVE_FORMATS or file["can_download"] != 1
            or not file["drive_version"] or not file["size"]
            or file["size"] > (MAX_LOCAL_PDF_BYTES if file["mime"] == PDF else MAX_BYTES)):
        return "unavailable_files", set()
    active = c._source_revision(file)
    jobs = c.s.all("""SELECT * FROM corpus_jobs WHERE file_id=? AND snapshot_key=?
                    AND (status='SUCCEEDED' OR error_code='VISUAL_REVIEW')""",
                   (file["id"], file["snapshot_key"]))
    if not active and any(j["status"] == "SUCCEEDED" for j in jobs):
        return "review_files", set()
    pdf = file["mime"] == PDF
    if active and not pdf:
        return "current_files", set()
    if active and active["parser"] != _parser_id(".pdf", **options):
        return "review_files", set()
    pages, counts = set(), set()
    for job in jobs:
        if job["status"] == "SUCCEEDED":
            if not active or active["id"] != job["revision_id"]:
                continue
        elif json.loads(job["options"]) != options:
            continue
        info = json.loads(job["coverage"])
        counts.add(info["physical_page_count"])
        pages.update(range(info["processed_page_start"], info["processed_page_end"]+1))
    if len(counts) > 1:
        return "review_files", set()
    if counts and len(pages) == next(iter(counts)):
        return ("current_files" if active else "review_files"), pages
    return "pending_files", pages


def _cycle(store, roots, service, dry_run, max_files, max_windows, width, options):
    c = Corpus(store)
    # No partially enumerated root may feed gpt-context. Preserve the last
    # inventory and all immutable receipts so a clean scan can resume.
    with store.transaction():
        for rid in roots:
            store.write("UPDATE corpus_roots SET complete=0 WHERE id=?", (rid,))
    try:
        if service is None:
            service = drive_service()
        inventory = c.sync_inventory(service, roots)
    except Exception as exc:
        return {"status": "SCAN_FAILED", "at": utc(), "error": type(exc).__name__,
                "dry_run": dry_run}
    result = dict.fromkeys(("unavailable_files", "current_files", "review_files",
                            "pending_files", "failed_files", "downloads", "indexed_windows",
                            "cached_windows", "empty_windows", "attempted_windows"), 0)
    result.update(at=utc(), dry_run=dry_run, stale_events=inventory["stale_events"])
    # Fair rotation across periodic runs, including repeated download failures.
    store.write("""CREATE TABLE IF NOT EXISTS sync_turns (
        file_id TEXT PRIMARY KEY, turn INTEGER NOT NULL)""")
    turns = {r["file_id"]: r["turn"] for r in store.all("SELECT * FROM sync_turns")}
    rows = sorted(c._member_rows(roots), key=lambda f: (turns.get(f["id"], 0), f["id"]))
    for file in rows:
        try:
            if file["can_download"] is None and c._raw_revision(file):
                with store.transaction():
                    c._invalidate(file, "Sync requires a confirmed download capability.")
                result["stale_events"] += 1
            kind, attempted = _plan(c, file, options)
            result[kind] += 1
            if (kind != "pending_files" or dry_run or result["downloads"] >= max_files
                    or result["attempted_windows"] >= max_windows):
                continue
            store.write("""INSERT INTO sync_turns VALUES(?,(SELECT COALESCE(MAX(turn),0)+1
                FROM sync_turns)) ON CONFLICT(file_id) DO UPDATE SET turn=excluded.turn""",
                        (file["id"],))
            f = c._file(file["id"])
            if (not _same_snapshot(f, file) or not any(path["root_id"] in roots for path in f["_paths"])
                    or f["can_download"] != 1):
                raise SourceGap("Inventory changed during sync.")
            _check_live(c, service, f)
            result["downloads"] += 1
            with DriveMaterial(service, f["id"], f["source_id"], **options) as material:
                if (material.page_count is not None) != (f["mime"] == PDF):
                    raise SourceGap("Parser and MIME disagree.")
                _check_live(c, service, f, material.reader)
                windows = (_missing(material.page_count, attempted, width)
                           if material.page_count else [(None, None)])
                for start, end in windows:
                    if result["attempted_windows"] >= max_windows:
                        break
                    result["attempted_windows"] += 1
                    result[_window(c, service, f, material, start, end, options)] += 1
        except Exception as exc:
            result["failed_files"] += 1
            errors = result.setdefault("error_types", {})
            errors[type(exc).__name__] = errors.get(type(exc).__name__, 0) + 1
            if not dry_run:
                c.verify_sources(service, [file["source_id"]])
    result["coverage"] = c.status(roots)["counts"]
    result["status"] = "DRY_RUN" if dry_run else ("PARTIAL" if result["failed_files"] else "SCAN_OK")
    return result


def sync_once(store, roots, service=None, *, dry_run=False, max_files=4,
              max_windows=20, width=20, pdf_ocr=False, ocr_language="eng", pdf_visuals=False):
    """One complete metadata scan plus a bounded number of missing content windows."""
    if not isinstance(roots, list) or not 1 <= len(roots) <= MAX_ROOTS:
        raise ValueError("Provide explicit root IDs.")
    roots = list(dict.fromkeys(id_check(x) for x in roots))
    for n, high in ((max_files, 100), (max_windows, 500), (width, 20 if pdf_ocr or pdf_visuals else 100)):
        if type(n) is not int or not 1 <= n <= high:
            raise ValueError("Invalid sync budget.")
    options = _options(dict(pdf_ocr=pdf_ocr, ocr_language=ocr_language, pdf_visuals=pdf_visuals))
    if dry_run:
        # Avoid loading large FTS indexes into RAM or changing the source DB.
        with tempfile.TemporaryDirectory(prefix="h90-dry-") as tmp:
            with closing(Store(Path(tmp)/"plan.sqlite")) as copy:
                store.db.backup(copy.db)
                return _cycle(copy, roots, service, True, max_files, max_windows, width, options)
    return _cycle(store, roots, service, False, max_files, max_windows, width, options)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--roots", nargs="+", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--every-minutes", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-files", type=int, default=4)
    parser.add_argument("--max-windows", type=int, default=20)
    parser.add_argument("--width", type=int, default=20)
    parser.add_argument("--pdf-ocr", action="store_true")
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--pdf-visuals", action="store_true")
    args = vars(parser.parse_args(argv))
    once, minutes = args.pop("once"), args.pop("every_minutes")
    if not once and (args["dry_run"] or not 1 <= minutes <= 10080):
        parser.error("Use --once with --dry-run or a repeat interval of 1 to 10080 minutes.")
    path = private_path(args.pop("db"))
    if args["dry_run"] and (not path.exists() or path.stat().st_size == 0):
        path = ":memory:"
    with closing(Store(path)) as store:
        while True:
            result = sync_once(store, **args)
            print(json.dumps(result, separators=(",", ":")), flush=True)
            if once:
                return 0 if result["status"] in ("SCAN_OK", "DRY_RUN") else 1
            time.sleep(minutes * 60)


if __name__ == "__main__":
    raise SystemExit(main())
