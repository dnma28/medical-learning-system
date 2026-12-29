from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hoc90_v3.corpus import Corpus, PDF, NATIVE_PREFIX
from hoc90_v3.materials import FOLDER, SHORTCUT, SourceGap
from hoc90_v3.store import Store

STAMP = "2025-01-01T00:00:00Z"
STAMP2 = "2025-01-02T00:00:00Z"


def item(fid, title=None, mime="text/plain", parents=None, version=None, data=b"abc", modified=STAMP, **extra):
    return {"id": fid, "title": title or fid, "mime_type": mime, "parent_ids": parents or ["root"],
            "modified_time": modified, "size": len(data) if data is not None else None,
            "version": version, **extra}


def manifest(items, root="root"):
    return {"roots":[{"id":root,"title":"synthetic learning root","complete":True}], "items":items}


def candidate_packet(source_id, file_id, version, data, title="candidate.pdf"):
    return {
        "source_id":source_id,"title":title,"origin":"drive","original_id":file_id,
        "version":version,"fingerprint":hashlib.sha256(data).hexdigest(),
        "fingerprint_kind":"original_bytes","parser":"test-synthetic",
        "blocks":[{"kind":"text","text":"glomerular filtration barrier",
                   "locator":{"type":"pdf_page","page":1}}],
        "coverage":{"format":"pdf","page_start":1,"page_end":2,"page_count":40,
                    "pages_with_extractable_evidence":[1],"pages_without_extractable_evidence":[2]},
    }


def raw(meta):
    return {"id":meta["id"],"name":meta["title"],"mimeType":meta["mime_type"],
            "parents":meta.get("parent_ids",[]),"size":str(meta["size"]) if meta["size"] is not None else None,
            "version":meta["version"],"modifiedTime":meta["modified_time"],
            "md5Checksum":meta.get("md5_checksum"),
            "capabilities":{"canDownload": meta.get("can_download", True)}}


class Request:
    def __init__(self, result): self.result = result
    def execute(self):
        if isinstance(self.result, Exception): raise self.result
        return self.result


class FakeService:
    def __init__(self, items):
        self.rows = {r["id"]:raw(r) for r in items}
        self.rows["root"] = {"id":"root","name":"Root","mimeType":FOLDER}
        self.calls = []
    def files(self): return self
    def get(self, *, fileId, **kwargs):
        self.calls.append(("get",fileId))
        return Request(self.rows.get(fileId, ValueError("missing")))
    def list(self, *, q, pageToken, **kwargs):
        parent = q.split("'")[1]
        self.calls.append(("list",parent,pageToken))
        rows = [r for r in self.rows.values() if parent in r.get("parents",[])]
        offset = int(pageToken or 0)
        next_ = offset+1 if offset+1 < len(rows) else None
        return Request({"files": rows[offset:offset+1], "nextPageToken":str(next_) if next_ is not None else None})


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")
        self.c = Corpus(self.s)
    def tearDown(self):
        self.s.close()

    def _seed_pdf(self, data=b"test", provider_version="12", **kwargs):
        m = item("pdf","Renal physiology.pdf",PDF,version=provider_version,data=data,**kwargs)
        self.c.import_inventory(manifest([m]))
        return m, self.c._file("pdf")["source_id"]

    def test_complete_inventory_and_safe_nested_scope(self):
        m = [
            item("folder",mime=FOLDER),
            item("a","Renal physiology.pdf",PDF,parents=["folder"]),
            item("shortcut",mime=SHORTCUT),
            item("b","Blood pressure.pdf",PDF),
        ]
        result = self.c.import_inventory(manifest(m))
        self.assertEqual(result["counts"]["inventoried_files"],3)
        self.assertEqual(result["counts"]["metadata_only"],3)
        self.assertEqual(result["counts"]["indexed_candidate_files"],0)
        self.assertEqual(result["counts"]["shortcut_files"],1)
        self.assertEqual(self.c.eligible_scope(["root"]),[])
        with self.assertRaises(SourceGap):
            self.c.import_inventory(manifest(m+[item("outside",parents=["other"])]))
        with self.assertRaises(SourceGap):
            self.c.import_inventory(manifest(m+[item("shortcut-child",parents=["shortcut"])]))
        self.assertEqual(self.c.status(["root"])["counts"]["inventoried_files"],3)
        with self.assertRaises(SourceGap):
            self.c.import_inventory({"roots":[{"id":"root","complete":False}],"items":[]})

    def test_dedup_and_split_candidates_no_merge(self):
        h = hashlib.md5(b"abc").hexdigest()
        m = [item("one","Clinical Book 1.pdf",PDF,md5_checksum=h),
             item("two","Clinical Book 2.pdf",PDF,md5_checksum=h),
             item("three","Unrelated.pdf",PDF)]
        self.c.import_inventory(manifest(m))
        rows = self.c.links(["root"])["groups"]
        self.assertTrue(any(x["kind"] == "SPLIT_NAME_PATTERN" for x in rows))
        self.assertTrue(any(x["kind"] == "MD5_SIZE_MATCH" for x in rows))
        self.assertEqual(len({self.c._file(k)["source_id"] for k in ("one","two","three")}),3)

    def test_metadata_plan_and_hint_requires_separate_file(self):
        self.c.import_inventory(manifest([item("pdf","Renal physiology.pdf",PDF),item("map","Source map.md")]))
        hint = self.c.add_hint(file_id="pdf",label="Glomerular filtration",page_start=31,page_end=80,
                               map_id="map",map_locator="heading 2")
        self.assertEqual(hint["status"],"NAVIGATION_HINT_ONLY")
        plan = self.c.plan("glomerular filtration",["root"])
        self.assertEqual(plan["candidates"][0]["file_id"],"pdf")
        self.assertEqual(plan["candidates"][0]["window"]["page_start"],31)
        self.assertEqual(plan["candidates"][0]["window"]["page_end"],50)
        self.assertEqual(plan["candidates"][0]["certainty"],"METADATA_OR_HINT_ONLY")
        self.c.import_inventory(manifest([item("pdf","Renal physiology.pdf",PDF),item("map","Source map.md",modified=STAMP2)]))
        self.assertFalse(self.c.plan("glomerular filtration",["root"])["candidates"])

    def test_drive_window_idempotent_receipt_and_coverage(self):
        data = b"test"
        m,sid = self._seed_pdf(data)
        service = FakeService([m])
        with patch("hoc90_v3.corpus.drive_packet", return_value=candidate_packet(sid,"pdf","12",data)) as run:
            out = self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
            self.assertEqual(out["coverage"]["physical_page_count"],40)
            self.assertEqual(out["coverage"]["pages_with_extracted_blocks"],[1])
            self.assertFalse(out["coverage"]["full_document"])
            receipt = self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
            self.assertEqual(receipt["status"],"WINDOW_ALREADY_INDEXED")
            self.assertEqual(run.call_count,1)
        self.assertEqual(self.c.eligible_scope(["root"]),[sid])
        totals = self.c.status(["root"])["counts"]
        self.assertEqual(totals["indexed_candidate_files"],1)
        self.assertEqual(totals["active_evidence_blocks"],1)
        self.assertEqual(totals["locator_reviewed_blocks"],0)
        eid = self.s.search("glomerular",[sid])[0]["id"]
        self.s.review(eid,"LOCATOR_VERIFIED","teacher","Synthetic locator inspection")
        self.assertEqual(self.c.status(["root"])["counts"]["locator_reviewed_blocks"],1)

    def test_change_stales_source_and_existing_questions_fail_closed(self):
        data=b"test"
        m,sid=self._seed_pdf(data)
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",data)):
            self.c.ingest_window(FakeService([m]),"pdf",page_start=1,page_end=2)
        eid=self.s.search("glomerular",[sid])[0]["id"]
        self.s.review(eid,"LOCATOR_VERIFIED","teacher","Synthetic")
        service=FakeService([{**m,"version":"13","modified_time":STAMP2}])
        result=self.c.verify_sources(service,[sid])
        self.assertEqual(result[0]["status"],"LIVE_METADATA_CHANGED")
        self.assertFalse(self.s.evidence(eid)["active"])
        self.assertEqual(self.c.eligible_scope(["root"]),[])
        self.assertEqual(self.s.search("glomerular",[sid]),[])
        with self.assertRaises(ValueError):
            self.s.require_evidence([eid],[sid])

    def test_disappearance_invalidates_and_scope_overlaps(self):
        data=b"test"
        m,sid=self._seed_pdf(data)
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",data)):
            self.c.ingest_window(FakeService([m]),"pdf",page_start=1,page_end=2)
        self.c.import_inventory(manifest([{**m,"parent_ids":["other"]}],root="other"))
        self.c.import_inventory(manifest([]))
        self.assertEqual(self.c.eligible_scope(["other"]),[sid])
        self.assertEqual(self.c.eligible_scope(["root"]),[])
        self.c.import_inventory(manifest([],root="other"))
        self.assertIsNone(self.s.one("SELECT active_revision FROM sources WHERE id=?",(sid,))["active_revision"])

    def test_retry_after_parse_error_bounded_no_false_success(self):
        data=b"test"; m,sid=self._seed_pdf(data)
        service=FakeService([m])
        with patch("hoc90_v3.corpus.drive_packet",side_effect=SourceGap("synthetic parser failed")):
            with self.assertRaises(SourceGap):
                self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        self.assertEqual(self.c.status(["root"])["counts"]["failed_windows"],1)
        with self.assertRaises(SourceGap):
            self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",data)):
            self.c.ingest_window(service,"pdf",page_start=1,page_end=2,retry=True)
        self.assertEqual(self.c.status(["root"])["counts"]["successful_windows"],1)
        with self.assertRaises(ValueError):
            self.c.ingest_window(service,"pdf",page_start=1,page_end=101)

    def test_connector_materialized_snapshot_sha_and_timestamp(self):
        data=b"synthetic connector text"
        m=item("doc","Study notes.txt",data=data,sha256_checksum=hashlib.sha256(data).hexdigest())
        self.c.import_inventory(manifest([m]))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"Study notes.txt"; path.write_bytes(data)
            out=self.c.import_materialized("doc",path,reviewed_metadata=m)
            self.assertEqual(out["version_kind"],"connector_snapshot")
            self.assertTrue(out["provider_checksum_matched"])
            self.assertEqual(self.c.status(["root"])["counts"]["indexed_candidate_files"],1)
            out2=self.c.import_materialized("doc",path,reviewed_metadata=m)
            self.assertEqual(out2["status"],"WINDOW_ALREADY_INDEXED")
            path.write_bytes(b"x"*len(data))
            with self.assertRaises(SourceGap):
                self.c.import_materialized("doc",path,reviewed_metadata=m)

    def test_materialized_batch_retains_blank_page_gap_and_reuses_reader(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("optional PyMuPDF not installed")
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"Test.pdf"
            doc=pymupdf.open()
            doc.new_page().insert_text((40,40),"glomerular filtration barrier")
            doc.new_page()  # explicit unextractable blank page
            doc.new_page().insert_text((40,40),"hydrostatic pressure")
            doc.save(str(path)); doc.close()
            data=path.read_bytes()
            m=item("pdf","Test.pdf",PDF,data=data,sha256_checksum=hashlib.sha256(data).hexdigest(),
                   md5_checksum=hashlib.md5(data).hexdigest())
            self.c.import_inventory(manifest([m]))
            outcome=self.c.import_materialized_windows("pdf",path,reviewed_metadata=m,
                windows=[(1,1),(2,2),(3,3)])
            self.assertEqual(outcome["window_count"],3)
            self.assertEqual(outcome["physical_page_count"],3)
            self.assertEqual(outcome["successful_windows"],2)
            self.assertEqual(outcome["gap_windows"],1)
            self.assertEqual(outcome["results"][1]["coverage"]["pages_without_extracted_blocks"],[2])
            self.assertEqual(self.c.status(["root"])["counts"]["failed_windows"],1)
            out2=self.c.import_materialized_windows("pdf",path,reviewed_metadata=m,windows=[(1,1),(2,2),(3,3)])
            self.assertEqual(out2["successful_windows"],2)
            self.assertEqual(out2["results"][1]["error_code"],"RETRY_REQUIRED")
            self.assertEqual(self.c.status(["root"])["counts"]["pdf_pages_with_extracted_blocks"],2)

    def test_sync_inventory_paginates_and_never_follows_shortcuts(self):
        items=[item("dir",mime=FOLDER),
               item("pdf","Renal physiology.pdf",PDF,parents=["dir"],version="1"),
               item("shortcut",mime=SHORTCUT)]
        service=FakeService(items)
        summary=self.c.sync_inventory(service,["root"])
        self.assertEqual(summary["counts"]["inventoried_files"],2)
        self.assertTrue(any(x[0]=="list" and x[1]=="root" and x[2] is not None for x in service.calls))
        self.assertFalse(any(x[0]=="list" and x[1]=="shortcut" for x in service.calls))
        with self.assertRaises(SourceGap):
            self.c.sync_inventory(service,["root"],max_items=1)
        self.assertEqual(self.c.status(["root"])["counts"]["inventoried_files"],2)

    def test_live_file_moved_outside_root_same_version_fails_closed(self):
        m,sid=self._seed_pdf()
        service=FakeService([m])
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",b"test")):
            self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        service.rows["pdf"]["parents"]=["outside"]
        rechecked=self.c.verify_sources(service,[sid])
        self.assertFalse(rechecked[0]["active_candidates"])
        self.assertEqual(self.c.eligible_scope(["root"]),[])
        self.assertNotIn(("get","outside"),service.calls)

    def test_nested_folder_moved_outside_root_same_version_fails_closed(self):
        folder=item("dir",mime=FOLDER)
        m=item("pdf","Test.pdf",PDF,parents=["dir"],version="12",data=b"test")
        self.c.import_inventory(manifest([folder,m]))
        sid=self.c._file("pdf")["source_id"]
        service=FakeService([folder,m])
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",b"test")):
            self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        service.rows["dir"]["parents"]=["outside"]
        self.assertFalse(self.c.verify_sources(service,[sid])[0]["active_candidates"])
        self.assertNotIn(("get","outside"),service.calls)

    def test_packet_mismatched_pdf_range_and_coverage_cannot_be_receipted(self):
        m,sid=self._seed_pdf()
        service=FakeService([m])
        wrong=candidate_packet(sid,"pdf","12",b"test")
        with patch("hoc90_v3.corpus.drive_packet",return_value=wrong):
            with self.assertRaises(SourceGap):
                self.c.ingest_window(service,"pdf",page_start=7,page_end=8)
            wrong["coverage"]["pages_with_extractable_evidence"]=[2]
            wrong["coverage"]["pages_without_extractable_evidence"]=[1]
            with self.assertRaises(SourceGap):
                self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM evidence")["n"],0)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM corpus_jobs WHERE status='FAILED'")["n"],2)

    def test_saved_catalog_sha_applies_if_live_get_omits_sha(self):
        m,sid=self._seed_pdf(sha256_checksum=hashlib.sha256(b"test").hexdigest())
        service=FakeService([m])  # fixture live GET intentionally omits SHA
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",b"fail")):
            with self.assertRaises(SourceGap):
                self.c.ingest_window(service,"pdf",page_start=1,page_end=2)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM evidence")["n"],0)
        self.assertEqual(self.c._file("pdf")["state"],"STALE")

    def test_pre_corpus_active_revision_needs_matching_successful_receipt(self):
        self.s.ingest(candidate_packet("legacy-v3","pdf","11",b"test"))
        m=item("pdf","Renal physiology.pdf",PDF,version="12",data=b"test")
        self.c.import_inventory(manifest([m]))
        self.assertEqual(self.c.eligible_scope(["root"]),[])
        self.assertIsNone(self.s.one("SELECT active_revision FROM sources WHERE id='legacy-v3'")["active_revision"])
        self.assertFalse(self.c.plan("renal physiology",["root"])["candidates"][0]["indexed_candidates"])
        self.assertFalse(self.c.verify_sources(FakeService([m]),["legacy-v3"])[0]["active_candidates"])

    def test_receipt_failure_rolls_back_all_store_ingestion(self):
        m,sid=self._seed_pdf()
        orig_write=self.s.write
        def write(sql,args=()):
            if "UPDATE corpus_jobs SET status='SUCCEEDED'" in sql:
                raise RuntimeError("synthetic receipt failure")
            return orig_write(sql,args)
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",b"test")):
            with patch.object(self.s,"write",side_effect=write):
                with self.assertRaises(RuntimeError):
                    self.c.ingest_window(FakeService([m]),"pdf",page_start=1,page_end=2)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM evidence")["n"],0)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM revisions")["n"],0)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM sources")["n"],0)
        self.assertEqual(self.s.one("SELECT count(*) AS n FROM corpus_jobs WHERE status='FAILED'")["n"],1)

    def test_retry_fences_expired_worker_and_its_failure(self):
        m,sid=self._seed_pdf()
        f=self.c._file("pdf")
        jid,attempt,_=self.c._job(f,mode="drive_api",page_start=1,page_end=2,options={},retry=False)
        self.s.write("UPDATE corpus_jobs SET started_at='2024-01-01T00:00:00+00:00' WHERE id=?",(jid,))
        again,new,_=self.c._job(f,mode="drive_api",page_start=1,page_end=2,options={},retry=True)
        self.assertEqual(again,jid)
        self.assertGreater(new,attempt)
        packet=candidate_packet(sid,"pdf","12",b"test")
        with self.assertRaises(SourceGap):
            self.c._finish(jid,attempt,f,packet,1,2,replace=False)
        self.c._fail(jid,attempt,"old_attempt")
        self.assertEqual(self.s.one("SELECT status FROM corpus_jobs WHERE id=?",(jid,))["status"],"RUNNING")
        self.c._finish(jid,new,f,packet,1,2,replace=False)
        self.assertEqual(self.s.one("SELECT status FROM corpus_jobs WHERE id=?",(jid,))["status"],"SUCCEEDED")

    def test_explicit_reviewed_same_byte_recovery_after_transient_failure(self):
        data=b"synthetic study notes"
        m=item("doc","Study notes.txt",version=None,data=data,sha256_checksum=hashlib.sha256(data).hexdigest())
        self.c.import_inventory(manifest([m]))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"Study notes.txt";path.write_bytes(data)
            first=self.c.import_materialized("doc",path,reviewed_metadata=m)
            sid=first["source_id"]
            self.assertFalse(self.c.verify_sources(FakeService([]),[sid])[0]["active_candidates"])
            self.c.import_inventory(manifest([m]))
            with self.assertRaisesRegex(SourceGap,"RECOVERY_REQUIRED"):
                self.c.import_materialized("doc",path,reviewed_metadata=m,replace=True,retry=True)
            recovered=self.c.restore_materialized_snapshot("doc",path,reviewed_metadata=m,reviewer="synthetic reviewer",note="Fresh authorized same-byte source.")
            self.assertEqual(recovered["status"],"SAME_BYTE_RECEIPT_RESTORED")
            self.assertEqual(recovered["revision_id"],first["revision_id"])
            self.assertEqual(self.c.eligible_scope(["root"]),[sid])
            self.assertEqual(self.s.one("SELECT count(*) AS n FROM corpus_restorations")["n"],1)
            self.assertEqual(self.c.import_materialized("doc",path,reviewed_metadata=m)["status"],"WINDOW_ALREADY_INDEXED")

    def test_native_does_not_get_implicitly_exported(self):
        m=item("doc","Native document",NATIVE_PREFIX+"document",version="1")
        self.c.import_inventory(manifest([m]))
        with self.assertRaises(SourceGap):
            self.c.ingest_window(FakeService([m]),"doc")

    def _index_synthetic(self, m, sid):
        with patch("hoc90_v3.corpus.drive_packet",return_value=candidate_packet(sid,"pdf","12",b"test")):
            self.c.ingest_window(FakeService([m]),"pdf",page_start=1,page_end=2)
        self.assertEqual(self.c.eligible_scope(["root"]),[sid])

    def test_inventory_revocation_during_parse_blocks_commit(self):
        m,sid=self._seed_pdf()
        def revoke(*args,**kwargs):
            self.c.import_inventory(manifest([{**m,"can_download":False}]))
            return candidate_packet(sid,"pdf","12",b"test")
        with patch("hoc90_v3.corpus.drive_packet",side_effect=revoke), self.assertRaises(SourceGap):
            self.c.ingest_window(FakeService([m]),"pdf",page_start=1,page_end=2)
        self.c.import_inventory(manifest([m]))
        self.assertEqual(self.c._file("pdf")["can_download"],0)
        self.assertFalse(self.c.eligible_scope(["root"]))
        self.assertFalse(self.s.all("SELECT * FROM evidence"))

    def test_new_digest_disproves_active_bytes(self):
        m,sid=self._seed_pdf()
        self._index_synthetic(m,sid)
        self.c.import_inventory(manifest([{**m,"sha256_checksum":"a"*64}]))
        self.assertFalse(self.c.eligible_scope(["root"]))
        self.assertIsNone(self.c._raw_revision(self.c._file("pdf")))

    def test_direct_move_invalidates_old_root_without_rescanning_it(self):
        from hoc90_v3.gpt_context import build_context
        m,sid=self._seed_pdf()
        self._index_synthetic(m,sid)
        self.c.import_inventory(manifest([{**m,"parent_ids":["other"]}],root="other"))
        self.assertFalse(build_context(self.s,{"roots":["root"],"goal":"glomerular"})["evidence"])
        self.assertEqual(self.c.eligible_scope(["other"]),[sid])

    def test_folder_move_and_nested_root_disappearance(self):
        folder=item("nested",mime=FOLDER)
        sub=item("sub",mime=FOLDER,parents=["nested"])
        leaf=item("leaf",parents=["sub"])
        self.c.import_inventory(manifest([folder,sub,leaf]))
        self.c.import_inventory(manifest([{**folder,"parent_ids":["other"]},sub,leaf],root="other"))
        self.assertFalse(self.c._member_rows(["root"]))
        self.assertEqual(len(self.c._member_rows(["other"])),1)
        self.c.import_inventory(manifest([],root="nested"))
        self.assertFalse(self.c._member_rows(["other"]))

    def test_revoked_during_explicit_restoration(self):
        data=b"synthetic"
        m=item("doc","notes.txt",data=data)
        self.c.import_inventory(manifest([m]))
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"notes.txt"
            path.write_bytes(data)
            first=self.c.import_materialized("doc",path,reviewed_metadata=m)
            self.c.verify_sources(FakeService([]),[first["source_id"]])
            original=self.c._check_materialized_reader
            def revoke(*args):
                fingerprint=original(*args)
                self.c.import_inventory(manifest([{**m,"can_download":False}]))
                return fingerprint
            with patch.object(self.c,"_check_materialized_reader",side_effect=revoke), self.assertRaises(SourceGap):
                self.c.restore_materialized_snapshot("doc",path,reviewed_metadata=m,reviewer="test",note="test")
            self.assertFalse(self.c.eligible_scope(["root"]))
