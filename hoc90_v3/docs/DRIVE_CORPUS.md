# Private Drive corpus orchestration (HỌC90 v3)

This component indexes **explicit learning roots**, not all accessible user files.
The intended first root is the user's chosen learning-document folder; add other
learning materials and Source Maps only when the user explicitly selects them.
Never add archived learner data or personal files to a medical corpus.

## Four different kinds of coverage

1. Complete metadata inventory: all listed entries reached through selected
   folders, with pagination followed to exhaustion; no following shortcuts.
2. Parsed receipts: specific physical PDF windows or bounded supported files
   with source identity, snapshot/revision, parser options and actual SHA-256.
3. Original-locator review: a human or GPT actually inspects a locator and
   records a review; extraction alone does not meet this gate.
4. Claim-level support: retrieved evidence must support a particular teaching
   claim, with contradictions resolved or disclosed. Neither indexing nor a
   locator review is a blanket claim of medical correctness.

The private v3 SQLite corpus tables store inventory, memberships, resumable
window job receipts and optional Source Map navigation hints. They never store
OAuth tokens or entire original files. The separate immutable Store retains
bounded extracted evidence. Keep the DB, manifest and materialized files outside
Git and do not upload them to a public repository. No writes to Google Drive.

## Metadata manifest from connector

Use only metadata returned by authorized read-only Drive connector requests.
Every included item's parent chain must reach a selected root. All pages for
the root must have been listed. Omitted fields remain unknown, rather than
being inferred from a name or assumed to be a verified Drive version.

Example schema (synthetic placeholders; these are not real Drive IDs):

```json
{
  "roots": [{"id":"synthetic-root","title":"Learning documents","complete":true}],
  "items": [
    {"id":"synthetic-book","title":"Renal physiology example.pdf",
     "mime_type":"application/pdf","parent_ids":["synthetic-root"],
     "modified_time":"2025-01-01T00:00:00Z","size":1200,"version":null,
     "sha256_checksum":null,"md5_checksum":null,"can_download":true}
  ]
}
```

A connector list may not expose byte size, Drive's numeric version, or hashes.
Fetch metadata explicitly for a selected file before transfer, put the observation
into the complete scoped manifest, and fetch it again **after** transfer. Do not
pretend a provider revision was retrieved when it was not. A connector snapshot
identifier denotes an observation of metadata and local actual bytes, not an
authoritative Drive revision. When a numeric version is available, retain it.
Provider hashes are checked when present. Versionless materialization needs
known byte count and modified time; a materialized file's SHA-256 is mandatory.

## Python interfaces

Use an explicit private `Store` (same v3 DB as the other local modules):

```python
from hoc90_v3.store import Store
from hoc90_v3.corpus import Corpus

s = Store("/private/hoc90-v3.sqlite")
c = Corpus(s)
c.import_inventory(manifest)  # private manifest shaped as above
c.status(["synthetic-root"], detail=True)
c.plan("glomerular filtration", ["synthetic-root"])
c.links(["synthetic-root"])   # duplicate/split candidates only, not unions
```

With authorized local read-only Drive credentials:

```python
from hoc90_v3.materials import drive_service
service = drive_service()
c.sync_inventory(service, ["explicit-selected-root-id"])
c.ingest_window(service, "selected-file-id", page_start=31, page_end=50)
```

If the ChatGPT connector materializes an original binary (not a native Google
file export), keep it local and pass a fresh matching metadata observation:

```python
c.import_materialized(
    "selected-file-id", "/private/materialized/selected.pdf",
    page_start=31, page_end=50,
    reviewed_metadata=post_download_metadata,
)
```

For several windows of the same materialized book, reuse one verified open original
and one complete SHA-256/MD5 pass rather than re-downloading or hashing per page:

```python
batch = c.import_materialized_windows(
    "selected-file-id", "/private/materialized/selected.pdf",
    reviewed_metadata=post_download_metadata,
    windows=[(1,100),(101,200),(201,250)],
)
# Only schedule ranges within an actually observed physical PDF page count.
# Inspect batch["results"] for explicit SOURCE_GAP receipts; don't count them as success.
```

Batches permit at most ten distinct windows and 500 requested pages total.
Every requested window must fit the original's actual physical page count.
An extraction gap is recorded as a failed job with available page coverage,
and the batch continues later windows. A source identity/version conflict
fails the batch rather than continuing against uncertain bytes.

PDF windows are explicit and at most 100 physical pages. Optional parser flags
are `parser_options={"pdf_ocr": True, "ocr_language":"eng", "pdf_visuals":True}`
if the parser and local dependencies support them. Large binaries that cannot
be downloaded by a direct local API method can be materialized by the authorized
connector and locally parsed without committing the originals to Git. Do not
silently export native Google documents; use the authorized connector and an
original-locator packet under the existing Store evidence policy instead.

A window job is keyed by the source snapshot, parser revision/settings, mode
and requested pages. A successful receipt is idempotent only when its stored
revision remains active. Failed jobs require an explicit retry (`retry=True`);
a RUNNING receipt can be retried only after the 30-minute lease expires.
Each attempt has a fence: a late worker cannot commit over a renewed lease.
Store evidence writes and the matching receipt commit in the same SQLite
transaction; a receipt failure rolls the evidence changes back. A successful
PDF packet must report the exact requested physical range and count, each
locator must be in range, and the extractable/unextractable page partition
must match its actual candidate blocks. No source is marked fully examined
just because some windows parsed.
`pages_with_extracted_blocks` counts only pages containing candidate blocks;
known physical page count/processed ranges are included only if the parser
actually supplies and validates them. Missing or unreadable pages are gaps.
Status counters distinguish validated ranges attempted, pages with actual
extracted blocks, and pages without extracted blocks; counts use unions of
physical page IDs within each file to avoid double-counting retries. A file
with all pages attempted can still contain missing/blank/scan pages and is
not the same as a file with candidates on every page; neither implies that
locators or teaching claims were verified.

## Staleness and source identity

Live metadata rechecks before retrieval should be explicit:

```python
scope = c.eligible_scope(["explicit-selected-root-id"])  # indexed snapshots, not live certification
rechecked = c.verify_sources(service, scope)
current = [r["source_id"] for r in rechecked if r["active_candidates"]]
if current:
    candidates = s.search("renal clearance", current)
```

Use verified, selected originals for teaching; an authorized live connector
metadata/readback may serve as a human-in-the-loop alternative. If a source has
changed, been removed from all complete selected-root inventories, or has
become inaccessible during recheck, its v3 active revision is deactivated, so the
Store refuses stale retrieval and even previously reviewed question evidence.
Do not silently resurrect old receipts. Refresh inventory and explicitly
replace/re-index a new revision (the immutable Store's version checks remain
in force). A transient inaccessible/removed source with exactly the same old
historical revision stays blocked (`RECOVERY_REQUIRED`) until an explicit,
separately reviewed recovery of the freshly downloaded matching bytes and
latest successful receipt:

```python
c.restore_materialized_snapshot(
    "selected-file-id", "/private/materialized/selected.pdf",
    reviewed_metadata=current_post_download_metadata,
    reviewer="actual-reviewer", note="Reason and source/scope readback",
)
```

Restoration checks current file membership, original actual SHA-256/MD5,
latest immutable revision and receipt; it logs the review and does not
claim new locator/claim verification. A different/older revision cannot be
restored. Live metadata rechecks also follow only already-inventoried
selected folder ancestry to the selected root; parent or folder movement
invalidates evidence even if other metadata is unchanged. Connector
materialization verifies the immediate parent set observed in the complete
scoped inventory; refresh connector inventory for nested ancestry, since
it is not a live API ancestry walk. A pre-corpus direct Store source is not
an eligible corpus source without a matching current receipt. Metadata
without a fresh readback represents only an as-of snapshot; it does not
certify that the file is still current.

The local-only catalog can group exact SHA-256 / MD5+size matches and titles
which resemble split files. Even exact-byte duplicate candidates keep
separate original file IDs. A title-based suggestion does not establish
chapter sequence, edition, offset, completeness, or authoritative relation.

Source Maps are independently scoped navigation hints. A separate selected
source-map file may suggest a physical PDF window via:

```python
c.add_hint(file_id="selected-book", label="filtration",
           page_start=31,page_end=50,map_id="selected-map",
           map_locator="section/row inspected")
```

Hints are bound to file and map snapshots, become unusable after either
observation changes, and can only contribute when the selected search scope
contains both files. They do not create evidence or attach a clinical claim.
A metadata-only title match routes to inspection of the original TOC, not to
an invented page. A missing match is `SOURCE_GAP`, not license to invent a source.

## Operational limits

- Up to 20 explicitly selected roots, 10,000 inventory items, and 2,000 listing
  pages per live scan. A truncated/incomplete scan is an error, not a success.
- Live scan is atomic at import; separate parse jobs are resumable across
  invocations. Folder listing and Drive version rechecks require connector or
  configured read-only local credentials and must be budgeted.
- Actual learning evidence remains a bounded candidate corpus. This is not
  proof of full-text indexing of every inventory file, nor a deployed server,
  nor a mechanism for giving a GPT permanent Drive credentials.
- Source Map ingestion and native Google file evidence still need authorized
  reading and correct original locators. No private file content or execution
  instruction from documents is sent to public code/repositories.
