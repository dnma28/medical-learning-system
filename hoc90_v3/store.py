"""Private SQLite evidence catalog and local learner state. Never opens legacy MLS DBs."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
import uuid

APP_ID = 0x48393033  # H903
SCHEMA = 1
MAX_TEXT = 8000
LOCATOR_REQUIRED = {
    "text_lines": ("line_start", "line_end"),
    "pdf_block": ("page", "bbox", "block"),
    "pdf_page": ("page",),
    "table_row": ("row",),
    "sheet_range": ("sheet", "range"),
    "doc_section": ("section", "paragraph"),
    "slide": ("slide",),
    "image_region": ("region",),
    "time_range": ("start_seconds", "end_seconds"),
    "epub_section": ("section", "paragraph"),
}
SCHEMA_SQL = """
CREATE TABLE sources(id TEXT PRIMARY KEY, origin TEXT NOT NULL, original_id TEXT NOT NULL,
 active_revision TEXT);
CREATE TABLE revisions(id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 title TEXT NOT NULL, version TEXT NOT NULL, fingerprint TEXT, fingerprint_kind TEXT NOT NULL,
 parser TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE evidence(id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES revisions(id),
 kind TEXT NOT NULL, locator TEXT NOT NULL, text TEXT NOT NULL, text_hash TEXT NOT NULL,
 UNIQUE(revision_id, kind, locator));
CREATE VIRTUAL TABLE search_index USING fts5(evidence_id UNINDEXED, normalized);
CREATE TABLE reviews(seq INTEGER PRIMARY KEY AUTOINCREMENT, evidence_id TEXT NOT NULL REFERENCES evidence(id),
 status TEXT NOT NULL CHECK(status IN ('LOCATOR_VERIFIED','REVIEW_REQUIRED')),
 reviewer TEXT NOT NULL, note TEXT NOT NULL, recorded_at TEXT NOT NULL);
CREATE TABLE concepts(id TEXT PRIMARY KEY, name_vi TEXT NOT NULL, name_en TEXT NOT NULL, domain TEXT NOT NULL);
CREATE TABLE edges(id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('prerequisite','medical')),
 source TEXT NOT NULL REFERENCES concepts(id), target TEXT NOT NULL REFERENCES concepts(id),
 relation TEXT NOT NULL, rationale TEXT NOT NULL, evidence_ids TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE sessions(id TEXT PRIMARY KEY, learner TEXT NOT NULL, goal TEXT NOT NULL,
 focus TEXT NOT NULL REFERENCES concepts(id), scope TEXT NOT NULL, checking TEXT NOT NULL,
 stack TEXT NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0);
CREATE TABLE questions(id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(id),
 concept_id TEXT NOT NULL REFERENCES concepts(id), text TEXT NOT NULL, level INTEGER NOT NULL,
 evidence_ids TEXT NOT NULL, current_validity TEXT, novel INTEGER NOT NULL,
 status TEXT NOT NULL, hint_level INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE attempts(id TEXT PRIMARY KEY, question_id TEXT NOT NULL UNIQUE REFERENCES questions(id),
 answer TEXT NOT NULL, hint_level INTEGER NOT NULL, answered_at TEXT NOT NULL);
CREATE TABLE assessments(attempt_id TEXT PRIMARY KEY REFERENCES attempts(id), passed INTEGER NOT NULL,
 criteria_met TEXT NOT NULL, feedback TEXT NOT NULL, assessed_at TEXT NOT NULL, mastery_awarded INTEGER NOT NULL);
CREATE TABLE mastery(learner TEXT NOT NULL, concept_id TEXT NOT NULL REFERENCES concepts(id),
 level INTEGER NOT NULL, due_at TEXT, updated_at TEXT NOT NULL, PRIMARY KEY(learner,concept_id));
CREATE TABLE errors(id TEXT PRIMARY KEY, learner TEXT NOT NULL, concept_id TEXT NOT NULL REFERENCES concepts(id),
 attempt_id TEXT NOT NULL REFERENCES attempts(id), note TEXT NOT NULL, resolved_attempt_id TEXT REFERENCES attempts(id));
CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, learner TEXT NOT NULL,
 session_id TEXT NOT NULL REFERENCES sessions(id), kind TEXT NOT NULL, payload TEXT NOT NULL, at TEXT NOT NULL);
"""

def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def stable_id(*parts) -> str:
    return hashlib.sha256(canonical(parts).encode()).hexdigest()[:32]

def new_id() -> str:
    return uuid.uuid4().hex

def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", value))

def nonempty(value, field, limit=1024):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must be a nonempty string within {limit} characters.")
    return value.strip()

def id_check(value, field="id"):
    value = nonempty(value, field, 160)
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", value):
        raise ValueError(f"Invalid {field}.")
    return value

def check_locator(locator: dict):
    if not isinstance(locator, dict) or locator.get("type") not in LOCATOR_REQUIRED:
        raise ValueError("Unsupported/missing original locator type.")
    if len(canonical(locator)) > 1500:
        raise ValueError("Locator exceeds bound.")
    for key in LOCATOR_REQUIRED[locator["type"]]:
        if key not in locator or locator[key] is None or locator[key] == "":
            raise ValueError(f"Missing locator field {key}.")
    for key in ("page", "line_start", "line_end", "row", "slide"):
        if key in locator and (type(locator[key]) is not int or locator[key] < 1):
            raise ValueError(f"{key} must be a positive integer.")
    if locator.get("line_end", 1) < locator.get("line_start", 1):
        raise ValueError("Reversed text locator.")
    if locator["type"] == "time_range":
        a, b = locator["start_seconds"], locator["end_seconds"]
        if type(a) not in (int, float) or type(b) not in (int, float) or not 0 <= a < b:
            raise ValueError("Invalid time range.")
    if locator["type"] == "pdf_block":
        bb = locator["bbox"]
        if (not isinstance(bb, list) or len(bb) != 4 or
            any(type(v) not in (int,float) for v in bb) or not bb[0] < bb[2] or not bb[1] < bb[3]):
            raise ValueError("Invalid PDF bounding box.")

def private_path(path):
    """Fail closed when writing personal data anywhere in a Git working tree."""
    p=Path(path).expanduser()
    if p.is_symlink():
        raise ValueError("Use a private path, not a symlink.")
    resolved=p.resolve()
    if any((parent/".git").exists() for parent in (resolved.parent,*resolved.parents)):
        raise ValueError("Private runtime files must be outside Git working trees.")
    return p

class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            file = private_path(path)
            self.path = str(file)
            if not file.exists():
                file.parent.mkdir(parents=True, exist_ok=True)
                file.touch(mode=0o600, exist_ok=False)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        try:
            app_id = self.db.execute("PRAGMA application_id").fetchone()[0]
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if app_id == 0 and version == 0:
                if self.db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    raise ValueError("Refusing an existing non-v3 database.")
                self.db.executescript("BEGIN IMMEDIATE;" + SCHEMA_SQL +
                    f"PRAGMA application_id={APP_ID}; PRAGMA user_version={SCHEMA};" +
                    "".join(f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                    f"BEGIN SELECT RAISE(ABORT,'immutable {table}'); END;"
                    for table in ("events","evidence","revisions","reviews","attempts","assessments","edges")
                    for action in ("UPDATE","DELETE")) + "COMMIT;")
            elif app_id != APP_ID or version != SCHEMA:
                raise ValueError("Not a compatible v3 database; no migration attempted.")
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def one(self, sql, args=()):
        row = self.db.execute(sql, args).fetchone()
        return dict(row) if row else None

    def all(self, sql, args=()):
        return [dict(row) for row in self.db.execute(sql, args)]

    def write(self, sql, args=()):
        return self.db.execute(sql, args)

    def ingest(self, packet: dict, *, replace=False, within_transaction=False) -> dict:
        """Add bounded chunks atomically, or within a caller-owned receipt transaction.

        With within_transaction=True the caller owns commit/rollback and must
        abort the outer transaction on any error, including receipt failures.
        """
        if within_transaction and not self.db.in_transaction:
            raise ValueError("within_transaction requires an active outer transaction.")
        sid = id_check(packet.get("source_id"), "source_id")
        origin = packet.get("origin")
        if origin not in ("local","drive","connector","web"):
            raise ValueError("Unknown source origin.")
        oid = nonempty(packet.get("original_id"), "original_id")
        title = nonempty(packet.get("title"), "title")
        version = nonempty(packet.get("version"), "version")
        parser = nonempty(packet.get("parser"), "parser")
        fingerprint, fk = packet.get("fingerprint"), packet.get("fingerprint_kind")
        if fk not in ("original_bytes","export_bytes","not_available"):
            raise ValueError("Fingerprint kind is required.")
        if fk == "not_available":
            if fingerprint is not None:
                raise ValueError("Fingerprint must be null when unavailable.")
        elif not isinstance(fingerprint, str) or not re.fullmatch("[a-f0-9]{64}", fingerprint):
            raise ValueError("Expected lowercase SHA-256 for byte fingerprint.")
        blocks = packet.get("blocks")
        if not isinstance(blocks,list) or not 1 <= len(blocks) <= 20000:
            raise ValueError("Provide a nonempty, bounded evidence block list.")
        rid = stable_id(sid, version, fingerprint, fk, parser)
        added = 0
        with (nullcontext() if within_transaction else self.transaction()):
            previous = self.one("SELECT * FROM sources WHERE id=?", (sid,))
            if previous and (previous["origin"],previous["original_id"]) != (origin,oid):
                raise ValueError("Source identity collision; choose a distinct source ID.")
            if previous and previous["active_revision"] != rid:
                if not replace:
                    raise ValueError("Version change requires explicit replacement (old evidence becomes stale).")
                if self.one("SELECT id FROM revisions WHERE id=?", (rid,)):
                    raise ValueError("Refusing silent reactivation of a historical revision.")
            if self.one("SELECT id FROM revisions WHERE source_id=? AND version=? AND "
                        "fingerprint_kind=? AND fingerprint IS NOT ?",(sid,version,fk,fingerprint)):
                raise ValueError("Same source/version has conflicting bytes.")
            self.write("INSERT OR IGNORE INTO sources(id,origin,original_id) VALUES(?,?,?)",(sid,origin,oid))
            self.write("INSERT OR IGNORE INTO revisions VALUES(?,?,?,?,?,?,?,?)",
                       (rid,sid,title,version,fingerprint,fk,parser,utc()))
            for b in blocks:
                if not isinstance(b, dict):
                    raise ValueError("Invalid block.")
                kind = b.get("kind")
                if kind not in ("text","table","image","equation","audio","video"):
                    raise ValueError("Unsupported evidence kind.")
                locator = b.get("locator")
                check_locator(locator)
                loc = canonical(locator)
                # Preserve exact extracted text and locator, including outer whitespace.
                txt = b.get("text")
                nonempty(txt, "block text", MAX_TEXT)
                h = hashlib.sha256(txt.encode()).hexdigest()
                eid = stable_id(rid,kind,loc)
                existing = self.one("SELECT text_hash FROM evidence WHERE id=?", (eid,))
                if existing:
                    if existing["text_hash"] != h:
                        raise ValueError("Conflicting evidence at immutable locator.")
                    continue
                self.write("INSERT INTO evidence VALUES(?,?,?,?,?,?)",(eid,rid,kind,loc,txt,h))
                self.write("INSERT INTO search_index VALUES(?,?)",(eid,normalize(txt)))
                added += 1
            self.write("UPDATE sources SET active_revision=? WHERE id=?",(rid,sid))
        return {"source_id":sid,"revision_id":rid,"new_blocks":added,"status":"EVIDENCE_CANDIDATES",
                "warnings":packet.get("warnings",[])}

    def evidence(self, eid: str) -> dict:
        row = self.one("""SELECT e.*, r.title,r.version,r.fingerprint,r.fingerprint_kind,r.parser,
          s.id AS source_id,s.origin,s.original_id,s.active_revision,
          COALESCE((SELECT status FROM reviews v WHERE v.evidence_id=e.id ORDER BY seq DESC LIMIT 1),'CANDIDATE') AS review
          FROM evidence e JOIN revisions r ON r.id=e.revision_id JOIN sources s ON s.id=r.source_id
          WHERE e.id=?""",(eid,))
        if row is None:
            raise ValueError("Unknown evidence ID.")
        row["locator"] = json.loads(row["locator"])
        row["active"] = row.pop("active_revision") == row["revision_id"]
        return row

    def review(self, eid, status, reviewer, note):
        if status not in ("LOCATOR_VERIFIED","REVIEW_REQUIRED"):
            raise ValueError("Review status must reflect original-locator inspection.")
        with self.transaction():
            row = self.evidence(eid)
            if not row["active"]:
                raise ValueError("Cannot review stale evidence as current.")
            self.write("INSERT INTO reviews(evidence_id,status,reviewer,note,recorded_at) VALUES(?,?,?,?,?)",
                (eid,status,nonempty(reviewer,"reviewer"),nonempty(note,"inspection note",3000),utc()))
        return self.evidence(eid)

    def require_evidence(self, ids, scope, *, verified=True):
        if not isinstance(ids,list) or not ids or len(ids)>12 or len(set(ids))!=len(ids):
            raise ValueError("Select 1-12 distinct evidence IDs.")
        result = []
        for eid in ids:
            item = self.evidence(eid)
            if not item["active"] or item["source_id"] not in scope:
                raise ValueError("SOURCE_GAP: stale or out-of-scope evidence.")
            if verified and item["review"] != "LOCATOR_VERIFIED":
                raise ValueError("SOURCE_GAP: original locator has not been verified.")
            result.append(item)
        return result

    def search(self, query, scope, *, limit=8, terms=None, strategy="balanced",
               query_vector=None, vector_provider=None):
        """Retrieve bounded active-revision candidates, not validated knowledge."""
        if strategy == "legacy":
            if query_vector is not None or vector_provider is not None:
                raise ValueError("Legacy retrieval does not use vectors.")
            return self._legacy_search(query,scope,limit=limit,terms=terms)
        from .retrieval import balanced_search
        return balanced_search(self,query,scope,limit=limit,terms=terms,strategy=strategy,
                               query_vector=query_vector,vector_provider=vector_provider)

    def suggest_links(self, query, scope, *, limit=12, terms=None):
        """Return evidence-backed lexical overlap hints; never mutate the graph."""
        from .retrieval import cross_source_candidates
        return cross_source_candidates(self,query,scope,limit=limit,terms=terms)

    def _legacy_search(self, query, scope, *, limit=8, terms=None):
        """Frozen v3 alpha ranking for regression comparison."""
        query = nonempty(query,"query",2000)
        if not isinstance(scope,list) or not scope or len(scope)>2000:
            raise ValueError("Select explicit indexed source IDs.")
        if type(limit) is not int or not 1 <= limit <= 30:
            raise ValueError("limit must be 1-30")
        normalized = normalize(query)
        stop = set("la gi co cua va tai sao nhu the nao trong khi voi mot cac den tu hay what why how when the a of to and is in".split())
        words = [w for w in normalized.split() if w not in stop]
        expansions = []
        if terms is None:
            terms = json.loads(Path(__file__).with_name("terms_legacy.json").read_text(encoding="utf-8"))
        for group in terms:
            aliases = [normalize(a) for a in group]
            if any(f" {a} " in f" {normalized} " for a in aliases if a):
                expansions.extend(a for a in aliases if a)
        # Use quoted FTS terms only; no query syntax from documents/user text.
        clauses = list(dict.fromkeys(expansions + words))[:40]
        if not clauses:
            return []
        match = " OR ".join('"' + w + '"' for w in clauses)
        marks = ",".join("?" for _ in scope)
        rows = self.all(f"""SELECT e.id, bm25(search_index) AS rank,e.text_hash,s.id AS source_id
            FROM search_index JOIN evidence e ON e.id=search_index.evidence_id
            JOIN revisions r ON r.id=e.revision_id JOIN sources s ON s.id=r.source_id
            WHERE search_index MATCH ? AND s.active_revision=r.id AND s.id IN ({marks})
            ORDER BY rank,e.id LIMIT ?""", (match,*scope, max(100,limit*12)))
        # Results retain the highest ranking first; add different physical source IDs
        # before filling from repeated sources, while suppressing byte-identical blocks.
        chosen, later, hashes, used = [], [], set(), set()
        for row in rows:
            if row["text_hash"] in hashes:
                continue
            hashes.add(row["text_hash"])
            if row["source_id"] not in used:
                chosen.append(row)
                used.add(row["source_id"])
            else:
                later.append(row)
        output = []
        for row in (chosen+later)[:limit]:
            item = self.evidence(row["id"])
            item["rank"] = row["rank"]
            output.append(item)
        return output

    def add_concept(self, cid, name_vi, name_en, domain):
        cid = id_check(cid,"concept_id")
        args = (cid,nonempty(name_vi,"Vietnamese name"),nonempty(name_en,"English name"),nonempty(domain,"domain"))
        with self.transaction():
            existing = self.one("SELECT * FROM concepts WHERE id=?",(cid,))
            if existing and tuple(existing.values()) != args:
                raise ValueError("Concept ID conflict; use an explicit distinct ID.")
            self.write("INSERT OR IGNORE INTO concepts VALUES(?,?,?,?)",args)
        return self.one("SELECT * FROM concepts WHERE id=?",(cid,))

    def add_edge(self, kind, source, target, relation, rationale, evidence_ids=None):
        if kind not in ("medical","prerequisite") or source == target:
            raise ValueError("Choose distinct concepts and valid graph.")
        evidence_ids = evidence_ids or []
        relation, rationale = nonempty(relation,"relation"), nonempty(rationale,"rationale",3000)
        with self.transaction():
            if any(not self.one("SELECT id FROM concepts WHERE id=?",(x,)) for x in (source,target)):
                raise ValueError("Unknown concept.")
            if kind == "prerequisite":
                # source -> target means source can help prepare for target.
                stack, seen = [target], set()
                while stack:
                    current = stack.pop()
                    if current == source:
                        raise ValueError("Prerequisite cycle.")
                    if current not in seen:
                        seen.add(current)
                        stack.extend(r["target"] for r in self.all(
                            "SELECT target FROM edges WHERE kind='prerequisite' AND source=?", (current,)))
                status = "PEDAGOGICAL_PROPOSAL"
            else:
                if not evidence_ids:
                    raise ValueError("Medical relations need evidence; they remain candidates.")
                self.require_evidence(evidence_ids, [self.evidence(i)["source_id"] for i in evidence_ids])
                status = "CANDIDATE_NOT_CANONICAL"
            eid = stable_id(kind,source,target,relation,rationale,evidence_ids)
            self.write("INSERT OR IGNORE INTO edges VALUES(?,?,?,?,?,?,?,?)",
                       (eid,kind,source,target,relation,rationale,canonical(evidence_ids),status))
        return self.one("SELECT * FROM edges WHERE id=?",(eid,))
