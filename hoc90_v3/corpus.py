"""Private Drive corpus orchestration: inventory, provenance, bounded candidate windows.

A catalog entry or source-map hint does not constitute parsed or verified evidence.
No Drive mutations, implicit shortcut traversal, title-based merge, or remote indexing.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

from .materials import (
    FOLDER, SHORTCUT, PARSER, SourceGap, drive_packet,
)
from .store import canonical, id_check, normalize, stable_id, utc

MAX_ITEMS = 10000
MAX_ROOTS = 20
MAX_WINDOW = 100
MAX_HINTS = 2000
MAX_PAGES_PER_SCAN = 2000
RUNNING_LEASE_SECONDS = 1800
NATIVE_PREFIX = "application/vnd.google-apps."
PDF = "application/pdf"
NATIVE_FORMATS = {
    "application/pdf", "text/plain", "text/markdown", "text/csv",
    "text/tab-separated-values", "application/jsonl", "application/x-ndjson",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/epub+zip", "text/html",
}
FIELDS = (
    "id,name,mimeType,parents,size,version,modifiedTime,md5Checksum,sha256Checksum,"
    "trashed,capabilities(canDownload,canListChildren)"
)
SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS corpus_roots (
 id TEXT PRIMARY KEY, title TEXT, url TEXT, method TEXT NOT NULL, complete INTEGER NOT NULL,
 scanned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corpus_files (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, mime TEXT NOT NULL, size INTEGER, modified_time TEXT,
 drive_version TEXT, md5 TEXT, sha256 TEXT, can_download INTEGER, url TEXT,
 snapshot_key TEXT NOT NULL, source_id TEXT UNIQUE NOT NULL, state TEXT NOT NULL,
 observed_at TEXT NOT NULL, last_note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corpus_members (
 root_id TEXT NOT NULL REFERENCES corpus_roots(id), file_id TEXT NOT NULL REFERENCES corpus_files(id),
 parents TEXT NOT NULL, present INTEGER NOT NULL, PRIMARY KEY(root_id,file_id)
);
CREATE INDEX IF NOT EXISTS corpus_members_file ON corpus_members(file_id,present);
CREATE TABLE IF NOT EXISTS corpus_folders (
 root_id TEXT NOT NULL REFERENCES corpus_roots(id), folder_id TEXT NOT NULL,
 parents TEXT NOT NULL, present INTEGER NOT NULL, PRIMARY KEY(root_id,folder_id)
);
CREATE TABLE IF NOT EXISTS corpus_restorations (
 id TEXT PRIMARY KEY, file_id TEXT NOT NULL, snapshot_key TEXT NOT NULL,
 revision_id TEXT NOT NULL, fingerprint TEXT NOT NULL, reviewer TEXT NOT NULL,
 note TEXT NOT NULL, restored_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS corpus_jobs (
 id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES corpus_files(id), snapshot_key TEXT NOT NULL,
 mode TEXT NOT NULL, page_start INTEGER, page_end INTEGER, options TEXT NOT NULL,
 status TEXT NOT NULL, attempts INTEGER NOT NULL, started_at TEXT NOT NULL, ended_at TEXT,
 error_code TEXT, revision_id TEXT, fingerprint TEXT, evidence_count INTEGER, coverage TEXT
);
CREATE INDEX IF NOT EXISTS corpus_jobs_file ON corpus_jobs(file_id,snapshot_key,status);
CREATE TABLE IF NOT EXISTS corpus_hints (
 id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES corpus_files(id), label TEXT NOT NULL,
 page_start INTEGER NOT NULL, page_end INTEGER NOT NULL, map_id TEXT NOT NULL, map_locator TEXT NOT NULL,
 file_snapshot_key TEXT NOT NULL, map_snapshot_key TEXT NOT NULL, status TEXT NOT NULL
);
"""


def _str(value, name, limit=1000):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Invalid {name}.")
    return value.strip()


def _int(value, name):
    if value is None:
        return None
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if type(value) is not int or value < 0 or value > 2**63-1:
        raise ValueError(f"Invalid {name}.")
    return value


def _hash(value, length, label):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{%d}" % length, value):
        raise ValueError(f"Invalid {label}.")
    return value.lower()


def _first(raw, *keys):
    for key in keys:
        if raw.get(key) is not None:
            return raw[key]
    return None


def _metadata(raw):
    """Normalize only recognized provider fields, preserving unknowns."""
    if not isinstance(raw, dict):
        raise ValueError("Metadata must be an object.")
    fid = id_check(_first(raw, "id", "file_id"), "Drive file ID")
    title = _str(_first(raw, "title", "name"), "file name")
    mime = _str(_first(raw, "mime_type", "mimeType", "mime"), "MIME type")
    if title is None or mime is None:
        raise ValueError("File metadata must include title and MIME type.")
    size = _int(raw.get("size"), "size")
    modified = _str(_first(raw, "modified_time", "modifiedTime", "updated_at"), "modified time", 80)
    if modified is not None:
        try:
            parsed = datetime.fromisoformat(modified.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError
            modified = parsed.astimezone(timezone.utc).isoformat(timespec="microseconds")
        except ValueError as exc:
            raise ValueError("Modified time must be a timezone-bearing ISO timestamp.") from exc
    version = _first(raw, "version", "drive_version")
    if version is not None:
        if not isinstance(version, (str, int)) or isinstance(version, bool) or not str(version).isascii() or not str(version).isdigit():
            raise ValueError("Drive version must be a provider integer or unknown.")
        version = str(version)
    capabilities = raw.get("capabilities") or {}
    downloadable = _first(raw, "can_download")
    if downloadable is None:
        downloadable = capabilities.get("canDownload")
    if downloadable is not None and type(downloadable) is not bool:
        raise ValueError("Download capability must be boolean or unknown.")
    parents = _first(raw, "parent_ids", "parents") or []
    if not isinstance(parents, list) or len(parents) > MAX_ITEMS:
        raise ValueError("Invalid metadata parent list.")
    result = {
        "id": fid, "title": title, "mime": mime, "size": size, "modified_time": modified,
        "drive_version": version,
        "md5": _hash(_first(raw, "md5_checksum", "md5Checksum", "md5"), 32, "MD5"),
        "sha256": _hash(_first(raw, "sha256_checksum", "sha256Checksum", "sha256"), 64, "SHA-256"),
        "can_download": downloadable, "parents": sorted(set(id_check(p, "parent ID") for p in parents)),
        "url": _str(_first(raw, "display_url", "url", "webViewLink"), "file URL", 2000),
    }
    result["snapshot_key"] = _key(result)
    if raw.get("trashed") is True:
        raise SourceGap("File is unavailable.")
    return result


def _key(meta):
    # The connector may omit content hashes; preserve separately and never imply
    # the synthetic key is a provider revision or digest of the actual file.
    return stable_id("drive-metadata", meta["id"], meta["mime"], meta["size"],
                     meta["modified_time"], meta["drive_version"])


def _same_snapshot(a, b):
    if any(a.get(k) != b.get(k) for k in ("id", "mime", "size", "modified_time", "drive_version")):
        return False
    return not any(a.get(k) and b.get(k) and a[k] != b[k] for k in ("md5", "sha256"))


def _strong_identity(meta):
    # For a materialized connector snapshot, numeric Drive version is not always
    # exposed; a timestamp and byte count plus local SHA-256 can only attest the
    # read snapshot. The packet explicitly labels that identity as synthetic.
    return bool(meta.get("drive_version") or
                (meta.get("modified_time") is not None and meta.get("size") is not None))


def _options(options):
    if options is None:
        return {}
    if not isinstance(options, dict) or any(k not in {"pdf_ocr", "ocr_language", "pdf_visuals"} for k in options):
        raise ValueError("Unsupported parser option.")
    for k in ("pdf_ocr", "pdf_visuals"):
        if k in options and type(options[k]) is not bool:
            raise ValueError("Parser flag must be boolean.")
    if "ocr_language" in options and (not isinstance(options["ocr_language"], str) or not re.fullmatch(r"[A-Za-z0-9_+]{1,35}", options["ocr_language"])):
        raise ValueError("Invalid OCR language list.")
    return options.copy()


def _window(meta, start, end):
    if meta["mime"] != PDF:
        if start is not None or end is not None:
            raise ValueError("Page windows apply to PDFs.")
        return None, None
    if type(start) is not int or start < 1:
        # Deliberate explicit window; never silently imply all pages indexed.
        raise ValueError("Select an explicit physical PDF page start and end.")
    if type(end) is not int or end < start or end-start+1 > MAX_WINDOW:
        raise ValueError("PDF window must be 1–100 physical pages.")
    return start, end


def _metadata_words(query):
    phrase = normalize(query)
    stop = set("la gi co cua va tai sao nhu the nao trong khi voi mot cac den tu hay what why how when the a of to and is in".split())
    words = [w for w in phrase.split() if w not in stop]
    # Reuse the bilingual alias table, not private documents as query syntax.
    terms = json.loads(Path(__file__).with_name("terms.json").read_text(encoding="utf-8"))
    expansions = []
    for group in terms:
        if isinstance(group, dict):
            group = group.get("aliases", [])
        if not isinstance(group, list):
            continue
        aliases = [normalize(w) for w in group if isinstance(w, str)]
        if any(a and f" {a} " in f" {phrase} " for a in aliases):
            expansions.extend(a for a in aliases if a)
    return phrase, words, list(dict.fromkeys(expansions))[:40]


def _score(title, text, q):
    title, text = normalize(unquote(title)), normalize(unquote(text))
    phrase, words, expansions = q
    if not phrase:
        return 0
    both = f" {title} {text} "
    score = 0
    if phrase in title and len(phrase) > 3:
        score += 20
    for word in words:
        if f" {word} " in f" {title} ":
            score += 5
        elif f" {word} " in both:
            score += 2
    for alias in expansions:
        if f" {alias} " in both:
            score += 4 if len(alias.split()) > 1 else 2
    return score


class Corpus:
    def __init__(self, store):
        self.s = store
        # This namespace is append/additive to v3 only; Store already checked app ID.
        self.s.db.executescript(SCHEMA_SQL)

    def _root_ids(self, roots):
        if not isinstance(roots, list) or not roots or len(roots) > MAX_ROOTS:
            raise ValueError("Select one or more explicit corpus root IDs.")
        roots = list(dict.fromkeys(id_check(r, "root ID") for r in roots))
        for root in roots:
            row = self.s.one("SELECT complete FROM corpus_roots WHERE id=?", (root,))
            if not row or not row["complete"]:
                raise SourceGap("Selected root has no complete recorded inventory.")
        return roots

    def _member_rows(self, roots):
        roots = self._root_ids(roots)
        placeholders = ",".join("?" * len(roots))
        return self.s.all(
            f"""SELECT DISTINCT f.* FROM corpus_files f JOIN corpus_members m ON m.file_id=f.id
                    WHERE m.present=1 AND m.root_id IN ({placeholders}) ORDER BY f.id""", roots)

    def _invalidate(self, file, note):
        existing = self.s.one("SELECT * FROM sources WHERE id=?", (file["source_id"],))
        if existing and existing["origin"] == "drive" and existing["original_id"] == file["id"]:
            self.s.write("UPDATE sources SET active_revision=NULL WHERE id=?", (file["source_id"],))
        self.s.write("UPDATE corpus_files SET state='STALE',last_note=? WHERE id=?",
                     (note, file["id"]))

    def _prune_superseded_paths(self, roots, items):
        """A fresh observation under B can disprove a previous path from A.

        For roots outside this scan only remove unsupported edges. Never grant
        new membership without a complete enumeration of that root. A rescan
        of a nested root can also prove that a former child disappeared.
        """
        scanned=set(roots) | {k for k,m in items.items() if m["mime"]==FOLDER}
        for row in self.s.all("SELECT id FROM corpus_roots WHERE complete=1"):
            root=row["id"]
            if root in roots:
                continue
            edges={}
            for table,column in (("corpus_folders","folder_id"),("corpus_members","file_id")):
                rows=self.s.all(f"SELECT {column} AS id,parents FROM {table} WHERE root_id=? AND present=1",(root,))
                for r in rows:
                    key=r["id"]
                    known=set(json.loads(r["parents"]))
                    fresh=items.get(key)
                    if fresh:
                        if (table=="corpus_folders")!=(fresh["mime"]==FOLDER) or known!=set(fresh["parents"]):
                            known.clear()
                    else:
                        known.difference_update(scanned)
                    edges[key]=(table,column,known)
            children={}
            for key,(_,_,parents) in edges.items():
                for parent in parents:
                    children.setdefault(parent,[]).append(key)
            queue=[root]
            reachable={root}
            for parent in queue:
                for key in children.get(parent,()):
                    if key not in reachable:
                        reachable.add(key)
                        if edges[key][0]=="corpus_folders":
                            queue.append(key)
            for key in edges.keys()-reachable:
                table,column,_=edges[key]
                self.s.write(f"UPDATE {table} SET present=0 WHERE root_id=? AND {column}=?",(root,key))

    def _map_source(self, fid):
        matches = self.s.all("SELECT id,origin FROM sources WHERE original_id=? AND origin='drive'", (fid,))
        if len(matches) > 1:
            raise ValueError("Multiple Drive source IDs for one file; explicit reconciliation is required.")
        if matches:
            return matches[0]["id"]
        return f"drive:{stable_id('drive-file', fid)}"

    def import_inventory(self, manifest, *, method="connector_metadata"):
        """Accept complete, explicitly selected tree snapshots, never inferred scopes."""
        if method not in ("connector_metadata", "drive_api"):
            raise ValueError("Inventory method is unknown.")
        if not isinstance(manifest, dict):
            raise ValueError("Provide an inventory manifest.")
        root_rows, raw_items = manifest.get("roots"), manifest.get("items")
        if not isinstance(root_rows, list) or not 1 <= len(root_rows) <= MAX_ROOTS:
            raise ValueError("Manifest needs explicit complete roots.")
        if not isinstance(raw_items, list) or len(raw_items) > MAX_ITEMS:
            raise ValueError("Manifest needs bounded inventory items.")
        roots = {}
        for raw in root_rows:
            if not isinstance(raw, dict) or raw.get("complete") is not True:
                raise SourceGap("Incomplete inventory cannot certify scope or disappearances.")
            rid = id_check(raw.get("id"), "root ID")
            if rid in roots:
                raise ValueError("Duplicate root ID.")
            roots[rid] = (_str(raw.get("title"), "root title"), _str(raw.get("url"), "root URL", 2000))
        items = {}
        for raw in raw_items:
            meta = _metadata(raw)
            if meta["id"] in items:
                if items[meta["id"]] != meta:
                    raise SourceGap("Conflicting duplicate metadata in inventory.")
                continue
            if meta["id"] in roots:
                if meta["mime"] != FOLDER:
                    raise SourceGap("Selected root is not a folder.")
                # Nested selected roots may appear as folder children. Keep their
                # parent graph for validation without treating root itself as a file.
            items[meta["id"]] = meta
        root_members = {r: set() for r in roots}
        # Validate ancestry by forward breadth-first traversal from selected roots.
        # Only folders can be parents; never traverse shortcuts, and arbitrary
        # orphan entries in a connector manifest are rejected.
        children = {}
        for fid, meta in items.items():
            for parent in meta["parents"]:
                children.setdefault(parent, []).append(fid)
        for rid in roots:
            queue, seen = [rid], {rid}
            for parent in queue:
                for fid in children.get(parent, []):
                    if fid in seen:
                        continue
                    seen.add(fid)
                    root_members[rid].add(fid)
                    if items[fid]["mime"] == FOLDER:
                        queue.append(fid)
        reachable = set().union(*root_members.values()) | set(roots)
        if set(items) - reachable:
            raise SourceGap("Manifest contains items without folder ancestry in selected roots.")
        actual_files = {fid: item for fid, item in items.items() if item["mime"] != FOLDER}
        stale = 0
        with self.s.transaction():
            self._prune_superseded_paths(roots,items)
            for rid, (title, url) in roots.items():
                self.s.write(
                    """INSERT INTO corpus_roots VALUES(?,?,?,?,1,?)
                       ON CONFLICT(id) DO UPDATE SET title=excluded.title,url=excluded.url,
                         method=excluded.method,complete=1,scanned_at=excluded.scanned_at""",
                    (rid, title, url, method, utc()),
                )
                self.s.write("UPDATE corpus_members SET present=0 WHERE root_id=?", (rid,))
                self.s.write("UPDATE corpus_folders SET present=0 WHERE root_id=?", (rid,))
            for fid, meta in actual_files.items():
                old = self.s.one("SELECT * FROM corpus_files WHERE id=?", (fid,))
                source_id = old["source_id"] if old else self._map_source(fid)
                state = old["state"] if old else "INVENTORIED"
                note = old["last_note"] if old else "Metadata only; no evidence parsed."
                # Do not silently adopt a pre-corpus active revision that
                # disagrees with the now-observed Drive identity.
                if not old:
                    prior=self.s.one("""SELECT r.version,r.fingerprint FROM sources s JOIN revisions r
                        ON r.id=s.active_revision WHERE s.id=? AND s.original_id=? AND s.origin='drive'""",
                        (source_id,fid))
                    if prior and (meta["can_download"] is False or (meta["drive_version"] is not None and prior["version"]!=meta["drive_version"]) or
                                  (meta["sha256"] is not None and prior["fingerprint"]!=meta["sha256"])):
                        self.s.write("UPDATE sources SET active_revision=NULL WHERE id=?",(source_id,))
                        stale+=1
                        state,note="STALE","Pre-corpus revision conflicts with selected Drive metadata."
                # Never retain active evidence after a new observed revision.
                if old and old["can_download"]==0 and meta["can_download"] is None:
                    meta["can_download"]=False
                active=self._raw_revision(old) if old and meta["sha256"] else None
                if old and (not _same_snapshot(old, meta) or meta["can_download"] is False
                            or (active and active["fingerprint"]!=meta["sha256"])):
                    self._invalidate(old, "Inventory indicates changed metadata or access.")
                    stale += 1
                    state, note = "STALE", "Inventory indicates changed metadata or access."
                # A new metadata result can omit hash fields. Keep the known hash
                # only when metadata identity still agrees. Never forward-fill on change.
                if old and _same_snapshot(old, meta):
                    for k in ("md5", "sha256"):
                        meta[k] = meta[k] or old[k]
                self.s.write(
                    """INSERT INTO corpus_files VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(id) DO UPDATE SET title=excluded.title,mime=excluded.mime,size=excluded.size,
                       modified_time=excluded.modified_time,drive_version=excluded.drive_version,
                       md5=excluded.md5,sha256=excluded.sha256,can_download=excluded.can_download,
                       url=excluded.url,snapshot_key=excluded.snapshot_key,state=excluded.state,
                       observed_at=excluded.observed_at,last_note=excluded.last_note""",
                    (fid, meta["title"], meta["mime"], meta["size"], meta["modified_time"],
                     meta["drive_version"], meta["md5"], meta["sha256"], meta["can_download"],
                     meta["url"], meta["snapshot_key"], source_id, state, utc(), note),
                )
            for rid, members in root_members.items():
                for folder_id in members:
                    if items[folder_id]["mime"]==FOLDER:
                        self.s.write("""INSERT INTO corpus_folders VALUES(?,?,?,1)
                            ON CONFLICT(root_id,folder_id) DO UPDATE SET parents=excluded.parents,present=1""",
                            (rid,folder_id,canonical(items[folder_id]["parents"])))
                for fid in members & actual_files.keys():
                    self.s.write(
                        """INSERT INTO corpus_members VALUES(?,?,?,1)
                           ON CONFLICT(root_id,file_id) DO UPDATE SET parents=excluded.parents,present=1""",
                        (rid, fid, canonical(items[fid]["parents"])),
                    )
            # A file disappearing from a complete scan is no longer scoped if it
            # has no membership in any other recorded inventory.
            absent = self.s.all("""SELECT * FROM corpus_files f WHERE NOT EXISTS (
                SELECT 1 FROM corpus_members m WHERE m.file_id=f.id AND m.present=1)""")
            for row in absent:
                if row["state"] != "STALE":
                    self._invalidate(row, "No longer present in a complete selected-root inventory.")
                    stale += 1
        result = self.status(list(roots))
        result["status"] = "INVENTORY_METADATA_ONLY"
        result["stale_events"] = stale
        return result

    def sync_inventory(self, service, roots, *, max_items=MAX_ITEMS, page_size=100):
        """Read-only live Drive inventory; atomic import after complete enumeration."""
        if not isinstance(roots, list) or not 1<=len(roots)<=MAX_ROOTS:
            raise ValueError("Select explicit Drive root IDs.")
        roots = list(dict.fromkeys(id_check(r,"root ID") for r in roots))
        if type(max_items) is not int or not 1 <= max_items <= MAX_ITEMS:
            raise ValueError("Invalid discovery item budget.")
        if type(page_size) is not int or not 1 <= page_size <= 1000:
            raise ValueError("Invalid list page size.")
        root_rows, all_items = [], {}
        scanned_pages = 0
        for rid in roots:
            root = service.files().get(fileId=rid, fields=FIELDS, supportsAllDrives=True).execute()
            if root.get("id") != rid or root.get("mimeType") != FOLDER or root.get("trashed"):
                raise SourceGap("Selected folder inaccessible or not a folder.")
            if (root.get("capabilities") or {}).get("canListChildren") is False:
                raise SourceGap("Cannot enumerate selected folder.")
            root_rows.append({"id": rid, "title": root.get("name"), "complete": True})
            queue, seen = [rid], {rid}
            for parent in queue:
                token, tokens = None, set()
                while True:
                    scanned_pages += 1
                    if scanned_pages > MAX_PAGES_PER_SCAN:
                        raise SourceGap("Pagination budget reached; scan incomplete.")
                    page = service.files().list(
                        q=f"'{parent}' in parents and trashed = false",
                        fields=f"nextPageToken,incompleteSearch,files({FIELDS})", pageSize=page_size,
                        pageToken=token, supportsAllDrives=True, includeItemsFromAllDrives=True,
                    ).execute()
                    if page.get("incompleteSearch"):
                        raise SourceGap("Drive returned incomplete search.")
                    for raw in page.get("files") or []:
                        raw = dict(raw)
                        fid = id_check(raw.get("id"), "file ID")
                        if raw.get("trashed"):
                            raise SourceGap("Drive returned trashed item in live inventory.")
                        original_parents = raw.get("parents") or []
                        if parent not in original_parents:
                            raise SourceGap("Provider returned a file outside the selected parent.")
                        if fid in all_items and _metadata(raw) != _metadata(all_items[fid]):
                            raise SourceGap("Drive metadata changed during enumeration; retry inventory.")
                        all_items[fid] = raw
                        if len(all_items) > max_items:
                            raise SourceGap("Item budget reached; scan incomplete.")
                        if fid not in seen:
                            seen.add(fid)
                            if raw.get("mimeType") == FOLDER:
                                id_check(fid, "folder ID")
                                if (raw.get("capabilities") or {}).get("canListChildren") is False:
                                    raise SourceGap("A selected subtree is inaccessible; scan incomplete.")
                                queue.append(fid)
                    token = page.get("nextPageToken")
                    if not token:
                        break
                    if token in tokens:
                        raise SourceGap("Drive pagination loop; scan incomplete.")
                    tokens.add(token)
        return self.import_inventory({"roots": root_rows, "items": list(all_items.values())}, method="drive_api")

    def _file(self, fid):
        fid = id_check(fid, "Drive file ID")
        row = self.s.one("SELECT * FROM corpus_files WHERE id=?", (fid,))
        paths=self.s.all("SELECT root_id,parents FROM corpus_members WHERE file_id=? AND present=1 ORDER BY root_id",(fid,))
        if not row or not paths:
            raise SourceGap("Select an inventoried file in an explicit root.")
        return {**row,"_paths":paths}

    def _require_current(self, observed):
        current=self._file(observed["id"])
        if (current["can_download"]==0 or not _same_snapshot(current,observed)
                or current["snapshot_key"]!=observed["snapshot_key"]
                or current["_paths"]!=observed.get("_paths")
                or current["observed_at"]!=observed["observed_at"]):
            raise SourceGap("Catalog, scope or permission changed during extraction. Refresh inventory.")
        return current

    def _hash_conflict(self, f, meta):
        active=self._raw_revision(f) if meta["sha256"] else None
        return bool(active and active["fingerprint"]!=meta["sha256"])

    def _raw_revision(self, f):
        return self.s.one("SELECT r.* FROM sources s JOIN revisions r ON r.id=s.active_revision WHERE s.id=? AND s.origin='drive' AND s.original_id=?", (f["source_id"], f["id"]))

    def _source_revision(self, f):
        # A raw Store active revision, including a pre-corpus direct ingestion,
        # is not a corpus receipt. Bind eligibility to the observed snapshot.
        active=self._raw_revision(f)
        if (not active or f["state"]!="INDEXED_CANDIDATES" or f["can_download"]==0
                or f["sha256"] not in (None,active["fingerprint"])):
            return None
        rec=self.s.one("""SELECT 1 FROM corpus_jobs WHERE file_id=? AND snapshot_key=?
             AND revision_id=? AND fingerprint=? AND status='SUCCEEDED'""",
             (f["id"],f["snapshot_key"],active["id"],active["fingerprint"]))
        return active if rec else None

    def _recorded_parent_links(self, f, meta):
        """Verify the selected file's current parent IDs against recorded scope."""
        memberships=self.s.all("SELECT root_id,parents FROM corpus_members WHERE file_id=? AND present=1",(f["id"],))
        if not memberships or not meta.get("parents"):
            return False
        current=set(meta["parents"])
        # Every active membership must still be supported by the observed
        # immediate file parent. Full ancestry is separately read in live mode.
        for member in memberships:
            recorded=set(json.loads(member["parents"]))
            candidates=recorded & current
            if not candidates:
                return False
            # A new parent or removed parent means the recorded scope edge is
            # stale; require explicit fresh inventory rather than extrapolate.
            if recorded!=current:
                return False
        return True

    def _live_ancestry(self, service, f, meta):
        """Follow only already-inventoried folder IDs up to selected roots.

        Never fetch new/off-scope parent metadata, even if Drive returns a new
        parent. Incomplete/changed ancestry fails closed and requires inventory.
        """
        if not self._recorded_parent_links(f,meta):
            return False
        memberships=self.s.all("SELECT root_id FROM corpus_members WHERE file_id=? AND present=1",(f["id"],))
        cache={}
        def fetch(fid):
            if fid not in cache:
                raw=service.files().get(fileId=fid,fields="id,mimeType,parents,trashed,capabilities(canListChildren)",supportsAllDrives=True).execute()
                if raw.get("id")!=fid or raw.get("mimeType")!=FOLDER or raw.get("trashed") or (raw.get("capabilities") or {}).get("canListChildren") is False:
                    raise SourceGap("Selected folder ancestry no longer accessible.")
                parents=raw.get("parents") or []
                if not isinstance(parents,list):
                    raise SourceGap("Folder ancestry unavailable.")
                cache[fid]=set(id_check(p,"folder parent ID") for p in parents)
            return cache[fid]
        for membership in memberships:
            root=membership["root_id"]
            if not self.s.one("SELECT 1 FROM corpus_roots WHERE id=? AND complete=1",(root,)):
                return False
            known={r["folder_id"]:set(json.loads(r["parents"])) for r in self.s.all(
                "SELECT folder_id,parents FROM corpus_folders WHERE root_id=? AND present=1",(root,))}
            pending=[p for p in meta["parents"] if p==root or p in known]
            seen=set()
            reached=False
            # Explicit depth/node budget independently bounds live metadata.
            for parent in pending:
                if parent in seen:
                    continue
                seen.add(parent)
                if len(seen)>100:
                    return False
                parents=fetch(parent)
                if parent==root:
                    reached=True
                    break
                if parents!=known[parent]:
                    return False
                pending.extend(p for p in parents if p==root or p in known)
            if not reached:
                return False
        return bool(memberships)

    def _job(self, f, *, mode, page_start, page_end, options, retry):
        jid = stable_id("corpus-job", PARSER, f["id"], f["snapshot_key"], mode, page_start, page_end, options)
        with self.s.transaction():
            f=self._require_current(f)
            row = self.s.one("SELECT * FROM corpus_jobs WHERE id=?", (jid,))
            if row and row["status"] == "SUCCEEDED":
                rev = self._source_revision(f)
                if rev and rev["id"] == row["revision_id"]:
                    return jid, row["attempts"], row
                raise SourceGap("RECOVERY_REQUIRED: Historical receipt is inactive; explicitly restore freshly checked same bytes or ingest a new authorized revision. No automatic reactivation.")
            if row:
                if not retry:
                    raise SourceGap("Previous job exists; explicit retry required.")
                if row["status"] == "RUNNING" and datetime.fromisoformat(row["started_at"]) + timedelta(seconds=RUNNING_LEASE_SECONDS) > datetime.now(timezone.utc):
                    raise SourceGap("Job may still be running; retry after its lease expires.")
                self.s.write("""UPDATE corpus_jobs SET status='RUNNING',attempts=attempts+1,started_at=?,
                    ended_at=NULL,error_code=NULL WHERE id=?""", (utc(), jid))
                attempt=row["attempts"]+1
            else:
                self.s.write("""INSERT INTO corpus_jobs(id,file_id,snapshot_key,mode,page_start,page_end,options,
                   status,attempts,started_at) VALUES(?,?,?,?,?,?,?,'RUNNING',1,?)""",
                   (jid, f["id"], f["snapshot_key"], mode, page_start, page_end, canonical(options), utc()))
                attempt=1
        return jid, attempt, None

    def _fail(self, jid, attempt, code, coverage=None):
        with self.s.transaction():
            # Stale workers must never overwrite a renewed lease or a receipt.
            self.s.write("""UPDATE corpus_jobs SET status='FAILED',ended_at=?,error_code=?,coverage=?
                WHERE id=? AND attempts=? AND status='RUNNING'""",
                (utc(), code, canonical(coverage) if coverage is not None else None, jid, attempt))

    def _coverage(self, packet, f, page_start, page_end):
        pages = sorted({b.get("locator", {}).get("page") for b in packet["blocks"]
                        if type(b.get("locator", {}).get("page")) is int})
        coverage = {
            "requested_page_start": page_start, "requested_page_end": page_end,
            "pages_with_extracted_blocks": pages, "physical_page_count": None,
            "pages_without_extracted_blocks": [],
            "native_text_pages": [], "ocr_text_pages": [], "visual_candidate_pages": [],
            "processed_page_start": None, "processed_page_end": None,
            "full_document": False, "locator_verification": "NOT_PERFORMED",
        }
        supplied = packet.get("coverage")
        if f["mime"] == PDF and isinstance(supplied, dict):
            count = supplied.get("page_count", supplied.get("physical_page_count"))
            start = supplied.get("page_start")
            end = supplied.get("page_end")
            if (type(count) is int and type(start) is int and type(end) is int and
                1 <= start <= end <= count and page_start <= start <= end <= page_end and
                all(start <= page <= end for page in pages)):
                coverage["physical_page_count"] = count
                coverage["processed_page_start"] = start
                coverage["processed_page_end"] = end
                coverage["pages_without_extracted_blocks"] = sorted(set(range(start,end+1))-set(pages))
                for k in ("native_text_pages","ocr_text_pages","visual_candidate_pages"):
                    raw=supplied.get(k,[])
                    if isinstance(raw,list):
                        coverage[k]=sorted({p for p in raw if type(p) is int and start<=p<=end})
                coverage["full_document"] = start == 1 and end == count and len(pages) == count
        return coverage

    def _strict_coverage(self, packet, f, page_start, page_end):
        """Only successful packets with an exact, internally consistent physical range."""
        if not isinstance(packet.get("parser"),str) or not packet["parser"].strip() or len(packet["parser"])>200:
            raise SourceGap("Parser packet lacks a bounded revision identifier.")
        blocks=packet.get("blocks")
        if not isinstance(blocks,list) or not blocks or any(not isinstance(b,dict) or not isinstance(b.get("locator"),dict) for b in blocks):
            raise SourceGap("Parser packet has no valid bounded locator blocks.")
        if f["mime"]==PDF:
            supplied=packet.get("coverage")
            if not isinstance(supplied,dict) or supplied.get("format","pdf")!="pdf":
                raise SourceGap("PDF packet lacks physical range coverage.")
            count=supplied.get("page_count")
            if (type(count) is not int or type(supplied.get("page_start")) is not int
                    or type(supplied.get("page_end")) is not int or
                    supplied["page_start"]!=page_start or supplied["page_end"]!=page_end
                    or not 1<=page_start<=page_end<=count):
                raise SourceGap("PDF packet range disagrees with explicitly requested physical window.")
            pages=set()
            for block in blocks:
                locator=block["locator"]
                page=locator.get("page")
                if locator.get("type") not in ("pdf_page","pdf_block") or type(page) is not int or not page_start<=page<=page_end:
                    raise SourceGap("PDF locator outside requested physical range.")
                pages.add(page)
            for key,expected in (("pages_with_extractable_evidence",pages),
                ("pages_without_extractable_evidence",set(range(page_start,page_end+1))-pages)):
                reported=supplied.get(key)
                if not isinstance(reported,list) or any(type(p) is not int for p in reported) or len(set(reported))!=len(reported) or set(reported)!=expected:
                    raise SourceGap("PDF parser attempt coverage disagrees with actual extracted page locators.")
            for key in ("native_text_pages","ocr_text_pages","visual_candidate_pages"):
                if key in supplied:
                    reported=supplied[key]
                    if not isinstance(reported,list) or any(type(p) is not int or not page_start<=p<=page_end for p in reported) or len(set(reported))!=len(reported):
                        raise SourceGap("PDF parser reported an invalid extraction-mode page.")
        return self._coverage(packet,f,page_start,page_end)

    def _finish(self, jid, attempt, f, packet, page_start, page_end, *, replace):
        if (packet.get("origin"), packet.get("original_id"), packet.get("source_id")) != (
                "drive", f["id"], f["source_id"]):
            raise SourceGap("Parser packet identity differs from selected Drive file.")
        expected_version=f["drive_version"] or f"connector-snapshot:{f['snapshot_key']}"
        if (packet.get("version")!=expected_version or packet.get("fingerprint_kind")!="original_bytes"
                or not isinstance(packet.get("fingerprint"),str)
                or not re.fullmatch(r"[0-9a-f]{64}",packet["fingerprint"])):
            raise SourceGap("Parser packet revision or actual original hash does not match selected identity.")
        coverage = self._strict_coverage(packet, f, page_start, page_end)
        conflict=False
        # Lease, current snapshot, Store ingestion, active revision readback and
        # receipt all commit under one BEGIN IMMEDIATE. Evidence cannot appear
        # active without a corresponding receipt if receipt write fails.
        with self.s.transaction():
            current=self._require_current(f)
            job=self.s.one("SELECT * FROM corpus_jobs WHERE id=?",(jid,))
            if not job or job["status"]!="RUNNING" or job["attempts"]!=attempt:
                raise SourceGap("Corpus job lease lost; results discarded.")
            if (job["file_id"],job["snapshot_key"],job["page_start"],job["page_end"])!=(f["id"],f["snapshot_key"],page_start,page_end):
                raise SourceGap("Job receipt does not match selected physical window.")
            prior=self.s.one("""SELECT 1 FROM corpus_jobs WHERE file_id=? AND snapshot_key=?
                        AND status='SUCCEEDED' AND fingerprint!=? LIMIT 1""",
                        (f["id"],f["snapshot_key"],packet["fingerprint"]))
            hashes_match=(current["sha256"] in (None,packet["fingerprint"]) and
                          current["md5"] in (None,packet.get("original_md5")))
            if prior or not hashes_match:
                self._invalidate(current,"Original bytes conflict with catalog checksum or prior receipt.")
                conflict=True
            else:
                result=self.s.ingest(packet,replace=replace,within_transaction=True)
                active=self._raw_revision(current)
                if not active or active["id"]!=result["revision_id"] or active["fingerprint"]!=packet["fingerprint"]:
                    raise SourceGap("Indexed revision readback disagrees with completed packet.")
                n=self.s.write("""UPDATE corpus_jobs SET status='SUCCEEDED',ended_at=?,revision_id=?,fingerprint=?,
                    evidence_count=?,coverage=?,error_code=NULL WHERE id=? AND attempts=? AND status='RUNNING'""",
                    (utc(),result["revision_id"],packet["fingerprint"],len(packet["blocks"]),canonical(coverage),jid,attempt)).rowcount
                if n!=1:
                    raise SourceGap("Corpus receipt write lost its job lease.")
                self.s.write("UPDATE corpus_files SET state='INDEXED_CANDIDATES',last_note=? WHERE id=?",
                    ("Bounded candidate receipt; original locator/claim review still required.",f["id"]))
        if conflict:
            raise SourceGap("Original bytes conflict with catalog checksum or prior receipt; stale candidate blocked.")
        return {**result,"job_id":jid,"coverage":coverage,"receipt":"PARSED_WINDOWS_NOT_REVIEWED"}

    def _receipt(self, f, row):
        active = self._source_revision(f)
        return {"status": "WINDOW_ALREADY_INDEXED", "job_id": row["id"], "source_id": f["source_id"],
                "revision_id": row["revision_id"], "fingerprint": row["fingerprint"],
                "evidence_count": row["evidence_count"], "coverage": json.loads(row["coverage"]),
                "active": bool(active and active["id"] == row["revision_id"])}

    def ingest_window(self, service, file_id, *, page_start=None, page_end=None, retry=False,
                      replace=False, parser_options=None):
        """Read one explicitly scoped file window using bounded Drive materializer."""
        f = self._file(file_id)
        if f["can_download"] == 0 or f["mime"].startswith(NATIVE_PREFIX):
            raise SourceGap("Use explicit original-locator packets for native/shortcut files; no implicit export.")
        start, end = _window(f, page_start, page_end)
        options = _options(parser_options)
        # Recheck live identity before trusting a previous job receipt, including
        # cached results. An inventory does not grant eternal freshness.
        try:
            meta = _metadata(service.files().get(fileId=file_id, fields=FIELDS, supportsAllDrives=True).execute())
        except Exception as e:
            with self.s.transaction():
                self._invalidate(f, "Live Drive metadata inaccessible; candidate blocked.")
            raise SourceGap("Drive metadata recheck failed; refresh selected scope.") from e
        try:
            in_scope=self._live_ancestry(service,f,meta)
        except Exception:
            in_scope=False
        if meta["id"] != file_id or not _same_snapshot(f, meta) or meta["can_download"] is False or self._hash_conflict(f,meta) or not in_scope:
            with self.s.transaction():
                self._invalidate(f, "Live Drive metadata changed or access blocked.")
            raise SourceGap("Drive revision not part of current inventory; refresh first.")
        if not meta["drive_version"]:
            raise SourceGap("Drive API did not provide a version; use verified connector snapshot materialization.")
        jid, attempt, receipt = self._job(f, mode="drive_api", page_start=start, page_end=end,
                                 options=options, retry=retry)
        if receipt:
            return self._receipt(f, receipt)
        try:
            packet = drive_packet(service, file_id, f["source_id"], page_start=start,
                                  page_end=end, **options)
            fresh=_metadata(service.files().get(fileId=file_id,fields=FIELDS,supportsAllDrives=True).execute())
            if (not _same_snapshot(f,fresh) or not self._live_ancestry(service,f,fresh)
                    or fresh["can_download"] is False or packet.get("version")!=fresh["drive_version"]
                    or any(x["sha256"] is not None and x["sha256"]!=packet.get("fingerprint") for x in (meta,fresh))
                    or any(x["md5"] is not None and x["md5"]!=packet.get("original_md5") for x in (meta,fresh))):
                raise SourceGap("Downloaded packet revision/checksum or ancestry does not match selected metadata.")
            return self._finish(jid, attempt, f, packet, start, end, replace=replace)
        except Exception as e:
            self._fail(jid, attempt, type(e).__name__)
            # A parser failure may merely be an empty or unsupported window.
            # Recheck metadata and invalidate only changed/inaccessible source.
            self.verify_sources(service,[f["source_id"]])
            raise

    def _check_materialized_metadata(self, file_id, path, reviewed_metadata):
        f = self._file(file_id)
        if f["mime"].startswith(NATIVE_PREFIX) or f["can_download"] == 0:
            raise SourceGap("Native or non-downloadable item cannot masquerade as original binary.")
        after = _metadata(reviewed_metadata)
        if after["id"] != file_id or not _same_snapshot(f, after) or after["can_download"] is False or self._hash_conflict(f,after) or not _strong_identity(after) or not self._recorded_parent_links(f,after):
            with self.s.transaction():
                self._invalidate(f, "Post-download metadata differs from inventory or identity uncertain.")
            raise SourceGap("Post-download metadata does not attest the selected snapshot.")
        path = Path(path)
        if path.is_symlink() or not path.is_file() or after["size"] is None or path.stat().st_size != after["size"]:
            raise SourceGap("Materialized original size/identity cannot be confirmed.")
        if f["mime"] == PDF and path.suffix.lower() != ".pdf":
            raise SourceGap("Materialized original does not use selected PDF extension.")
        return f, after, path

    def _check_materialized_reader(self, f, after, reader):
        # LocalMaterial computes both hashes together during its single original
        # fingerprint pass, then checks file stat before/after each parse window.
        sha, md5 = reader.fingerprint, reader.md5
        if (f["sha256"] or after["sha256"]) not in (None,sha) or (f["md5"] or after["md5"]) not in (None,md5):
            raise SourceGap("Materialized original checksum mismatch.")
        prior = self.s.one("""SELECT fingerprint FROM corpus_jobs WHERE file_id=? AND snapshot_key=?
                   AND status='SUCCEEDED' AND fingerprint!=? LIMIT 1""",
                   (f["id"],f["snapshot_key"],sha))
        if prior:
            with self.s.transaction():
                self._invalidate(f,"Materialized bytes conflict with previous successful snapshot receipt.")
            raise SourceGap("Materialized bytes conflict with previously indexed snapshot.")
        return sha

    def _materialized_window(self, f, after, reader, start, end, options, replace, retry):
        jid, attempt, receipt = self._job(f, mode="connector_original", page_start=start, page_end=end,
                                 options=options, retry=retry)
        if receipt:
            if receipt["fingerprint"] != reader.fingerprint:
                with self.s.transaction():
                    self._invalidate(f, "Conflicting bytes for previously materialized snapshot.")
                raise SourceGap("Materialized bytes conflict with previous successful receipt.")
            return self._receipt(f, receipt)
        try:
            packet = reader.packet(page_start=start,page_end=end)
        except SourceGap as e:
            coverage = self._coverage({"blocks":[],"coverage":getattr(e,"coverage",None)},f,start,end)
            self._fail(jid, attempt, type(e).__name__,coverage)
            # A candidate extraction gap is distinct from a file mutation. The
            # reader verifies its stat at every window; do not continue on change.
            reader._unchanged()
            return {"status":"SOURCE_GAP","job_id":jid,"page_start":start,"page_end":end,
                    "error_code":type(e).__name__,"coverage":coverage}
        except Exception as e:
            self._fail(jid,attempt,type(e).__name__)
            # Parser/library exceptions, such as a damaged page, must be recorded
            # and surfaced. A changed file or missing stat is never swallowed.
            reader._unchanged()
            return {"status":"SOURCE_GAP","job_id":jid,"page_start":start,"page_end":end,
                    "error_code":type(e).__name__,"coverage":None}
        try:
            if packet["fingerprint"] != reader.fingerprint:
                raise SourceGap("Materialized file changed during extraction.")
            # If provider version is absent, label connector observation explicitly,
            # not as an authoritative Drive version. SHA binds the actual bytes.
            packet = {**packet, "title": f["title"], "origin": "drive", "original_id": f["id"],
                      "original_md5": reader.md5,
                      "version": after["drive_version"] or f"connector-snapshot:{f['snapshot_key']}"}
            result = self._finish(jid, attempt, f, packet, start, end, replace=replace)
            result["version_kind"] = "drive_version" if after["drive_version"] else "connector_snapshot"
            result["provider_checksum_matched"] = bool(f["sha256"] or after["sha256"] or f["md5"] or after["md5"])
            return result
        except Exception as e:
            self._fail(jid, attempt, type(e).__name__)
            # Store identity/version/locator conflicts are not just empty pages.
            raise

    def import_materialized_windows(self, file_id, path, *, reviewed_metadata, windows,
                                    replace=False, retry=False, parser_options=None):
        """Reuse one read-only materialized original and fingerprint for bounded windows.

        Each window stores its own job/receipt. Empty or unreadable extraction
        windows are surfaced and later windows continue, never counted as success.
        """
        from .materials import LocalMaterial
        f,after,path = self._check_materialized_metadata(file_id,path,reviewed_metadata)
        options = _options(parser_options)
        if not isinstance(windows,list) or not 1<=len(windows)<=10:
            raise ValueError("Select one to ten explicit windows in a batch.")
        ranges = []
        for window in windows:
            if isinstance(window,dict):
                start,end = window.get("page_start"),window.get("page_end")
            elif isinstance(window,(tuple,list)) and len(window)==2:
                start,end = window
            else:
                raise ValueError("Window requires physical page start/end.")
            ranges.append(_window(f,start,end))
        if len(set(ranges)) != len(ranges) or sum((end-start+1) if start is not None else 1 for start,end in ranges)>500:
            raise ValueError("Batch requires distinct windows and at most 500 physical pages.")
        results=[]
        with LocalMaterial(path,f["source_id"],**options) as reader:
            self._check_materialized_reader(f,after,reader)
            # Validate all requested ranges against actual page count before
            # recording any job. Never pretend an overrun or truncated range worked.
            page_count=reader.page_count
            if page_count is not None and any(end>page_count for start,end in ranges if end is not None):
                raise SourceGap("A requested physical window exceeds the original PDF page count.")
            for start,end in ranges:
                try:
                    result=self._materialized_window(f,after,reader,start,end,options,replace,retry)
                except SourceGap as exc:
                    # Known prior failure/lease is visible to operator; distinguish
                    # from stale identity which must always block the batch.
                    if str(exc) not in (
                        "Previous job exists; explicit retry required.",
                        "Job may still be running; retry after its lease expires."):
                        raise
                    result={"status":"SOURCE_GAP","page_start":start,"page_end":end,
                            "error_code":"RETRY_REQUIRED","coverage":None}
                results.append(result)
        return {"status":"MATERIALIZED_BATCH","source_id":f["source_id"],
                "physical_page_count":page_count,"window_count":len(ranges),
                "successful_windows":sum(r.get("status") in ("EVIDENCE_CANDIDATES","WINDOW_ALREADY_INDEXED") for r in results),
                "gap_windows":sum(r.get("status")=="SOURCE_GAP" for r in results),
                "results":results}

    def import_materialized(self, file_id, path, *, page_start=None, page_end=None,
                            reviewed_metadata, replace=False, retry=False, parser_options=None):
        """Ingest one connector-materialized original, not an export or guessed source."""
        batch=self.import_materialized_windows(file_id,path,reviewed_metadata=reviewed_metadata,
            windows=[(page_start,page_end)],replace=replace,retry=retry,parser_options=parser_options)
        result=batch["results"][0]
        if result["status"]=="SOURCE_GAP":
            # Preserve the single-window API's error semantics. The failed job
            # remains visible in corpus counters; batch exposes per-window coverage.
            raise SourceGap("Selected materialized window has no usable evidence or requires retry.")
        return result

    def restore_materialized_snapshot(self,file_id,path,*,reviewed_metadata,reviewer,note):
        """Explicit separately reviewed recovery of the latest same-byte receipt.

        This is never called by inventory, indexing, or live recheck. The caller
        must freshly authorize the original snapshot and its scope; immutable
        history is preserved and no medical or locator review is issued here.
        """
        from .materials import LocalMaterial
        reviewer=_str(reviewer,"recovery reviewer",500)
        note=_str(note,"recovery note",2000)
        if reviewer is None or note is None:
            raise ValueError("Explicit recovery reviewer and note required.")
        f,after,path=self._check_materialized_metadata(file_id,path,reviewed_metadata)
        with LocalMaterial(path,f["source_id"]) as reader:
            fingerprint=self._check_materialized_reader(f,after,reader)
            recovered_at=utc()
            with self.s.transaction():
                current=self._require_current(f)
                reader._unchanged()
                if (not self._recorded_parent_links(current,after) or current["sha256"] not in (None,fingerprint)
                        or current["md5"] not in (None,reader.md5)):
                    raise SourceGap("Recovery catalog/scope changed; refresh original before review.")
                expected=f["drive_version"] or f"connector-snapshot:{f['snapshot_key']}"
                source=self.s.one("SELECT * FROM sources WHERE id=? AND original_id=? AND origin='drive'",(f["source_id"],f["id"]))
                latest=self.s.one("SELECT * FROM revisions WHERE source_id=? ORDER BY rowid DESC LIMIT 1",(f["source_id"],))
                if not source or not latest or latest["version"]!=expected or latest["fingerprint"]!=fingerprint or latest["fingerprint_kind"]!="original_bytes":
                    raise SourceGap("Explicit recovery blocked: latest immutable revision does not match freshly checked original.")
                receipt=self.s.one("""SELECT 1 FROM corpus_jobs WHERE file_id=? AND snapshot_key=? AND status='SUCCEEDED'
                    AND revision_id=? AND fingerprint=? LIMIT 1""",(file_id,f["snapshot_key"],latest["id"],fingerprint))
                if not receipt:
                    raise SourceGap("Explicit recovery blocked: latest revision has no matching successful corpus receipt.")
                if source["active_revision"]==latest["id"] and current["state"]=="INDEXED_CANDIDATES":
                    return {"status":"SNAPSHOT_ALREADY_ACTIVE","source_id":f["source_id"],"revision_id":latest["id"]}
                if source["active_revision"] is not None or current["state"]!="STALE":
                    raise SourceGap("Explicit recovery blocked: active revision/state conflict.")
                restoration_id=stable_id("explicit-restoration",file_id,latest["id"],datetime.now(timezone.utc).isoformat(),reviewer,note)
                self.s.write("INSERT INTO corpus_restorations VALUES(?,?,?,?,?,?,?,?)",
                    (restoration_id,file_id,f["snapshot_key"],latest["id"],fingerprint,reviewer,note,recovered_at))
                self.s.write("UPDATE sources SET active_revision=? WHERE id=? AND active_revision IS NULL",
                    (latest["id"],f["source_id"]))
                self.s.write("UPDATE corpus_files SET state='INDEXED_CANDIDATES',last_note=? WHERE id=?",
                    ("Explicit same-byte receipt recovery; original locator and claim review gate unchanged.",file_id))
                return {"status":"SAME_BYTE_RECEIPT_RESTORED","source_id":f["source_id"],
                    "revision_id":latest["id"],"restoration_id":restoration_id,
                    "instruction":"Recovery attests source snapshot only; no new claim/locator verification."}

    def verify_sources(self, service, source_ids, *, max_items=100):
        """Live pre-search recheck of explicitly selected corpus sources.

        A mismatch/inaccessible source is deactivated immediately; this never
        reactivates old receipts. Call inventory then explicitly ingest fresh bytes.
        """
        if type(max_items) is not int or not 1<=max_items<=500 or not isinstance(source_ids,list) or not source_ids or len(source_ids)>max_items:
            raise ValueError("Choose bounded source IDs to recheck.")
        output = []
        for sid in list(dict.fromkeys(source_ids)):
            f = self.s.one("SELECT * FROM corpus_files WHERE source_id=?", (id_check(sid),))
            if not f:
                raise SourceGap("Unknown corpus source.")
            ok, code = False, "LIVE_METADATA_UNAVAILABLE"
            try:
                selected = self._file(f["id"])
                meta = _metadata(service.files().get(fileId=selected["id"],fields=FIELDS,supportsAllDrives=True).execute())
                # Numeric provider version may not have been in connector snapshot.
                # This intentionally requires exact snapshot identity; no upgrade of
                # unknown revision on a metadata-only recheck.
                ok = (meta["id"] == f["id"] and _same_snapshot(f,meta) and meta["can_download"] is not False
                      and f["can_download"]!=0 and not self._hash_conflict(f,meta) and self._live_ancestry(service,f,meta))
                code = "METADATA_MATCH" if ok else "LIVE_METADATA_CHANGED"
            except Exception:
                pass
            with self.s.transaction():
                if not ok:
                    self._invalidate(f, code)
                else:
                    self.s.write("UPDATE corpus_files SET observed_at=? WHERE id=?",(utc(),f["id"]))
            # Re-read current state; f could still carry INDEXED_CANDIDATES from
            # before invalidation and matching metadata is not a parse receipt.
            current=self.s.one("SELECT * FROM corpus_files WHERE id=?",(f["id"],))
            active = self._source_revision(current)
            output.append({"source_id":sid,"status":code,"active_candidates":bool(ok and active)})
        return output

    def add_hint(self, *, file_id, label, page_start, page_end, map_id, map_locator):
        """Source-map navigation hint, separate from evidence and never a medical claim."""
        f = self._file(file_id)
        source_map = self._file(map_id)
        if f["mime"] != PDF or f["id"] == source_map["id"]:
            raise ValueError("A separately selected source map may suggest PDF navigation only.")
        if type(page_start) is not int or type(page_end) is not int or not 1 <= page_start <= page_end:
            raise ValueError("Invalid proposed physical pages.")
        label = _str(label, "hint label", 500)
        locator = _str(map_locator, "source-map locator", 1000)
        if label is None or locator is None:
            raise ValueError("Hint label/provenance required.")
        hid = stable_id(f["id"], f["snapshot_key"], source_map["id"], source_map["snapshot_key"], label, page_start, page_end, locator)
        row = self.s.one("SELECT count(*) AS n FROM corpus_hints")
        if row["n"] >= MAX_HINTS and not self.s.one("SELECT id FROM corpus_hints WHERE id=?", (hid,)):
            raise SourceGap("Source-map hint budget reached.")
        with self.s.transaction():
            self.s.write("INSERT OR IGNORE INTO corpus_hints VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (hid, f["id"], label, page_start, page_end, source_map["id"], locator,
                          f["snapshot_key"], source_map["snapshot_key"], "NAVIGATION_HINT_ONLY"))
        return {"id": hid, "status": "NAVIGATION_HINT_ONLY"}

    def plan(self, query, roots, *, limit=8):
        if not isinstance(query,str) or not query.strip() or len(query)>1000 or type(limit) is not int or not 1<=limit<=30:
            raise ValueError("Choose a query and bounded plan size.")
        rows = self._member_rows(roots)
        scoped_ids = {r["id"] for r in rows}
        q = _metadata_words(query)
        candidates = []
        for f in rows:
            if f["mime"] == SHORTCUT:
                continue
            hints = self.s.all("""SELECT h.* FROM corpus_hints h JOIN corpus_files m ON m.id=h.map_id
              WHERE h.file_id=? AND h.file_snapshot_key=? AND h.map_snapshot_key=m.snapshot_key
              AND m.state!='STALE' AND EXISTS (SELECT 1 FROM corpus_members x WHERE x.file_id=m.id AND x.present=1)""",
              (f["id"], f["snapshot_key"]))
            ranked = sorted(((_score("", h["label"], q),h) for h in hints if h["map_id"] in scoped_ids), key=lambda x:(-x[0],x[1]["id"]))
            best = ranked[0] if ranked and ranked[0][0]>0 else None
            score = _score(f["title"], "", q) + (best[0] if best else 0)
            if score <= 0:
                continue
            active = bool(self._source_revision(f))
            action = ("RECHECK_SOURCE" if f["state"] == "STALE" else
                      "EXPLICIT_ORIGINAL_LOCATOR_PACKET" if f["mime"].startswith(NATIVE_PREFIX) else
                      "SEARCH_INDEXED_AND_CHECK_COVERAGE" if active else "INSPECT_ORIGINAL_TOC" if f["mime"] == PDF
                      else "READ_BOUNDED_ORIGINAL")
            window = None
            if best and f["state"] != "STALE":
                h = best[1]
                window = {"page_start": h["page_start"],
                          "page_end": min(h["page_end"], h["page_start"]+19),
                          "source_map_id": h["map_id"], "map_locator": h["map_locator"],
                          "status": "NAVIGATION_HINT_ONLY"}
            candidates.append({"file_id": f["id"], "source_id": f["source_id"], "title": f["title"],
                               "action": action, "score": score, "window": window,
                               "indexed_candidates": active, "certainty": "METADATA_OR_HINT_ONLY"})
        candidates.sort(key=lambda x:(-x["score"], x["file_id"]))
        return {"status": "METADATA_PLAN_ONLY" if candidates else "SOURCE_GAP",
                "candidates": candidates[:limit], "instruction": "Metadata/hints select a next source, not evidence. Verify current revision and original locators."}

    def links(self, roots, *, limit=100):
        """Exact checksum and segmented-name candidates; no merging or title-based identity."""
        if type(limit) is not int or not 1<=limit<=500:
            raise ValueError("Choose bounded link count.")
        rows = self._member_rows(roots)
        groups = {}
        for f in rows:
            if f["mime"] == SHORTCUT:
                continue
            for kind,key in (("SHA256_MATCH", f["sha256"]), ("MD5_SIZE_MATCH", f["md5"])):
                if key and (kind != "MD5_SIZE_MATCH" or f["size"] is not None):
                    groups.setdefault((kind,key,f["size"] if kind=="MD5_SIZE_MATCH" else None), []).append(f["id"])
            base = re.sub(r"\.[^.]+$", "", unquote(f["title"])).strip()
            split = re.fullmatch(r"(.+?)[ _-]+(?:part[ _-]*)?(\d{1,3})", base, flags=re.I)
            if split and normalize(split[1]):
                groups.setdefault(("SPLIT_NAME_PATTERN",normalize(split[1]),f["mime"]),[]).append(f["id"])
        proposals = [
            {"kind": key[0], "file_ids": sorted(set(ids)), "status": "CANDIDATE_NOT_MERGED"}
            for key, ids in groups.items() if len(set(ids))>1
        ]
        proposals.sort(key=lambda x:(x["kind"] == "SPLIT_NAME_PATTERN", x["kind"], x["file_ids"]))
        return {"status":"LINK_CANDIDATES_ONLY", "groups":proposals[:limit], "truncated":len(proposals)>limit,
                "instruction":"Checksum matches still preserve separate original IDs; split names alone do not establish order, edition, completeness or page offsets."}

    def eligible_scope(self, roots):
        """Active indexed candidate source IDs only. Freshness recheck still required."""
        return [
            f["source_id"] for f in self._member_rows(roots)
            if f["state"] == "INDEXED_CANDIDATES" and self._source_revision(f)
        ]

    def status(self, roots, *, detail=False):
        rows = self._member_rows(roots)
        counts = {"inventoried_files":len(rows),"pdf_files":0,"metadata_only":0,"indexed_candidate_files":0,
                  "active_evidence_blocks":0,"locator_reviewed_blocks":0,"stale_files":0,
                  "shortcut_files":0,"native_or_unsupported_files":0,"successful_windows":0,
                  "active_unreceipted_files":0,"successful_receipts":0,"failed_windows":0,"pdf_pages_with_extracted_blocks":0,
                  "pdf_pages_attempted":0,"pdf_pages_without_extracted_blocks":0,
                  "pdf_pages_with_native_text":0,"pdf_pages_with_ocr_text":0,
                  "pdf_files_with_known_page_count":0,"pdf_files_all_pages_attempted":0,
                  "pdf_files_all_pages_have_candidates":0}
        files = []
        for f in rows:
            if f["mime"] == PDF:
                counts["pdf_files"] += 1
            if f["mime"] == SHORTCUT:
                counts["shortcut_files"] += 1
            elif f["mime"] not in NATIVE_FORMATS:
                counts["native_or_unsupported_files"] += 1
            if f["state"] == "STALE":
                counts["stale_files"] += 1
            active = self._raw_revision(f)
            jobs = self.s.all("SELECT * FROM corpus_jobs WHERE file_id=? AND snapshot_key=?",
                              (f["id"], f["snapshot_key"]))
            parsed = [j for j in jobs if j["status"]=="SUCCEEDED" and active and j["revision_id"]==active["id"]]
            count, reviewed, pages, page_counts = 0,0,set(),set()
            attempted,gaps,native,ocr=set(),set(),set(),set()
            if active:
                count = self.s.one("SELECT count(*) AS n FROM evidence WHERE revision_id=?", (active["id"],))["n"]
                reviewed = self.s.one("""SELECT count(*) AS n FROM evidence e WHERE revision_id=? AND
                    (SELECT status FROM reviews v WHERE v.evidence_id=e.id ORDER BY seq DESC LIMIT 1)='LOCATOR_VERIFIED'""",
                    (active["id"],))["n"]
            if parsed:
                counts["indexed_candidate_files"] += 1
            elif active:
                counts["active_unreceipted_files"] += 1
            elif f["state"]!="STALE":
                counts["metadata_only"] += 1
            for j in parsed:
                c = json.loads(j["coverage"])
                pages.update(c["pages_with_extracted_blocks"])
                native.update(c.get("native_text_pages",[]))
                ocr.update(c.get("ocr_text_pages",[]))
            for j in parsed + [j for j in jobs if j["status"]=="FAILED" and j["coverage"]]:
                c = json.loads(j["coverage"])
                if c["physical_page_count"] is not None:
                    page_counts.add(c["physical_page_count"])
                if type(c.get("processed_page_start")) is int and type(c.get("processed_page_end")) is int:
                    attempted.update(range(c["processed_page_start"],c["processed_page_end"]+1))
                gaps.update(c.get("pages_without_extracted_blocks",[]))
            gaps-=pages
            counts["successful_receipts"] += len(parsed)
            counts["successful_windows"] += len({(j["page_start"],j["page_end"],j["revision_id"]) for j in parsed})
            counts["failed_windows"] += sum(j["status"]=="FAILED" for j in jobs)
            counts["active_evidence_blocks"] += count
            counts["locator_reviewed_blocks"] += reviewed
            counts["pdf_pages_with_extracted_blocks"] += len(pages)
            counts["pdf_pages_attempted"] += len(attempted)
            counts["pdf_pages_without_extracted_blocks"] += len(gaps)
            counts["pdf_pages_with_native_text"] += len(native)
            counts["pdf_pages_with_ocr_text"] += len(ocr)
            known_count=next(iter(page_counts)) if len(page_counts)==1 else None
            counts["pdf_files_with_known_page_count"] += known_count is not None
            counts["pdf_files_all_pages_attempted"] += known_count is not None and len(attempted)==known_count
            counts["pdf_files_all_pages_have_candidates"] += known_count is not None and len(pages)==known_count
            if detail:
                files.append({"id":f["id"],"source_id":f["source_id"],"title":f["title"],
                              "mime_type":f["mime"],"state":f["state"],"active_revision":active["id"] if active else None,
                              "known_physical_page_count":known_count,
                              "parsed_windows":len(parsed),"pages_with_extracted_blocks":sorted(pages),
                              "attempted_pdf_pages":sorted(attempted),"pages_without_extracted_blocks":sorted(gaps),
                              "active_evidence_blocks":count,"locator_reviewed_blocks":reviewed,
                              "drive_version":f["drive_version"]})
        result = {"status":"CATALOG_COVERAGE_NOT_MEDICAL_TRUTH","counts":counts,
                  "instruction":"Inventory, extracted pages, reviewed locators and verified claims are distinct."}
        if detail:
            result["files"] = files
        return result
