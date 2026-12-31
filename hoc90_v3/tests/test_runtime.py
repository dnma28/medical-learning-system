import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from hoc90_v3.__main__ import explore
from hoc90_v3.learning import Learning, RUBRICS, validate_handoff
from hoc90_v3.materials import local_packet, read_bytes, drive_inventory, SourceGap
from hoc90_v3.store import Store

def packet(sid, text, version="1", original=None, locator=None):
    return {"source_id":sid,"origin":"connector","original_id":original or "file-"+sid,
            "title":sid,"version":version,"fingerprint":None,"fingerprint_kind":"not_available",
            "parser":"test-original-inspection","blocks":[{"kind":"text","text":text,
            "locator":locator or {"type":"doc_section","section":"Synthetic","paragraph":1}}]}

class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.s=Store(":memory:")
        self.l=Learning(self.s)
        self.s.ingest(packet("one","Glomerular filtration pressure and Bowman's capsule. Synthetic vocabulary fixture."))
        self.s.ingest(packet("two","Hydrostatic pressure and filtrate are retrieval keywords in this synthetic example."))
        self.s.ingest(packet("three","Unrelated synthetic histology word."))
        self.e1=self.s.search("lọc cầu thận",["one"])[0]["id"]
        self.e2=self.s.search("áp suất",["two"])[0]["id"]
        self.s.add_concept("filtration","Lọc cầu thận","Glomerular filtration","physiology")
        self.s.add_concept("pressure","Áp suất","Pressure","physics")
        self.s.add_concept("not_related","Mô học","Histology","histology")

    def tearDown(self):
        self.s.close()

    def verify(self):
        self.s.review(self.e1,"LOCATOR_VERIFIED","synthetic-reviewer","Compared fixture original.")
        self.s.review(self.e2,"LOCATOR_VERIFIED","synthetic-reviewer","Compared fixture original.")

    def start(self,scope=None):
        self.verify()
        return self.l.start("demo","Synthetic study","filtration",scope or ["one","two"])["id"]

    def question(self,sid,level=1,novel=False,text="Synthetic question", evidence=None):
        return self.l.open_question(sid,text,level,evidence or [self.e1],classification="foundational",novel=novel)

    def assess(self,sid,level,text,novel=False,hint=False,passed=True,error=None,resolves=None):
        q=self.question(sid,level,novel,text)
        if hint:
            self.l.hint(sid,q["id"],"Synthetic hint")
        a=self.l.answer(sid,q["id"],"Synthetic respondent answer")
        return self.l.assess(sid,a["id"],passed=passed,criteria_met=list(RUBRICS[level]) if passed else [],
                             feedback="Synthetic test rubric",observed_error=error,resolves=resolves)

    def test_bilingual_scope_and_multilens(self):
        ids={x["source_id"] for x in self.s.search("áp suất lọc cầu thận",["one","two","three"])}
        self.assertEqual(ids,{"one","two"})
        self.assertEqual({x["source_id"] for x in self.s.search("áp suất",["two"])},{"two"})
        result=explore(self.s,{"scope":["one","two"],"lenses":[{"lens":"mechanism","query":"áp suất"},
                   {"lens":"structure","query":"bao Bowman"}]})
        self.assertEqual(len(result["routes"]),2)
        self.assertTrue(result["evidence"])
        self.assertEqual(self.s.search('" OR *',["one"]),[])

    def test_versions_stale_and_atomic(self):
        self.verify()
        with self.assertRaisesRegex(ValueError,"explicit replacement"):
            self.s.ingest(packet("one","New synthetic text",version="2"))
        with self.assertRaisesRegex(ValueError,"Conflicting evidence"):
            self.s.ingest(packet("one","Changed excerpt at same locator"))
        self.assertTrue(self.s.evidence(self.e1)["active"])
        self.s.ingest(packet("one","New synthetic text",version="2"),replace=True)
        self.assertFalse(self.s.evidence(self.e1)["active"])
        self.assertEqual(self.s.search("glomerular",["one"]),[])
        with self.assertRaisesRegex(ValueError,"historical revision"):
            self.s.ingest(packet("one","Glomerular filtration pressure and Bowman's capsule. Synthetic vocabulary fixture."),replace=True)

    def test_packet_conflict_rolls_back(self):
        p=packet("new","valid")
        p["blocks"].append({"kind":"text","text":"bad","locator":{"type":"pdf_page","page":0}})
        with self.assertRaises(ValueError):
            self.s.ingest(p)
        self.assertIsNone(self.s.one("SELECT id FROM sources WHERE id='new'"))

    def test_duplicate_ingest_and_exact_locator(self):
        p=packet("four","  exact characters  ")
        a=self.s.ingest(p); b=self.s.ingest(p)
        self.assertEqual((a["new_blocks"],b["new_blocks"]),(1,0))
        self.assertEqual(self.s.search("characters",["four"])[0]["text"],"  exact characters  ")
        with self.assertRaises(ValueError):
            self.s.ingest(packet("four","valid",original="different"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.write("DELETE FROM evidence")

    def test_candidate_or_out_of_scope_not_eligible(self):
        sid=self.l.start("demo","Synthetic study","filtration",["one"])["id"]
        with self.assertRaisesRegex(ValueError,"not been verified"):
            self.question(sid)
        self.verify()
        with self.assertRaisesRegex(ValueError,"out-of-scope"):
            self.question(sid,evidence=[self.e2])
        self.question(sid)
        self.assertEqual(self.l.level("demo","filtration"),0)
        self.assertIsNone(self.s.one("SELECT * FROM mastery"))

    def test_stale_pending_no_assessment_no_fake_error(self):
        sid=self.start()
        q=self.question(sid)
        self.s.ingest(packet("one","new text","2"),replace=True)
        self.assertEqual(self.l.packet(sid)["next_action"],"DEFER_OR_REVERIFY_PENDING")
        with self.assertRaisesRegex(ValueError,"stale"):
            self.l.answer(sid,q["id"],"Actual synthetic answer")
        self.l.defer(sid,"SOURCE_GAP")
        self.assertEqual(self.l.level("demo","filtration"),0)
        self.assertEqual(self.s.all("SELECT * FROM errors"),[])

    def test_hint_ladder_stops_after_three_even_after_pause(self):
        sid=self.start()
        qid=self.question(sid)["id"]
        for step in range(1,4):
            self.assertEqual(self.l.hint(sid,qid,f"hint {step}")["hint_level"],step)
        self.l.pause(sid)
        self.l.resume(sid)
        before=self.l.handoff(sid)["payload"]
        with self.assertRaisesRegex(ValueError,"hint limit"):
            self.l.hint(sid,qid,"extra")
        self.assertEqual(self.l.handoff(sid)["payload"],before)
        aid=self.l.answer(sid,qid,"synthetic response")["id"]
        result=self.l.assess(sid,aid,passed=True,criteria_met=list(RUBRICS[1]),feedback="ok")
        self.assertFalse(result["independent"])
        self.assertEqual(result["level"],0)

    def test_clinical_gate_and_expiry(self):
        sid=self.start()
        with self.assertRaisesRegex(ValueError,"CURRENT_CLINICAL_CHECK"):
            self.l.open_question(sid,"Synthetic current guideline question",1,[self.e1],classification="current_clinical")
        now=datetime.now(timezone.utc)
        record={"evidence_id":self.e1,"authority":"synthetic source, not real clinical guideline",
                "claim_scope":"synthetic policy test","reviewer":"test","checked_at":(now-timedelta(days=2)).isoformat(),
                "expires_at":(now-timedelta(days=1)).isoformat()}
        with self.assertRaisesRegex(ValueError,"expired"):
            self.l.open_question(sid,"Synthetic",1,[self.e1],classification="current_clinical",validity=record)
        record["expires_at"]=(now+timedelta(days=1)).isoformat()
        q=self.l.open_question(sid,"Synthetic",1,[self.e1],classification="current_clinical",validity=record)
        self.l.answer(sid,q["id"],"synthetic response")
        with patch("hoc90_v3.learning.datetime", wraps=datetime) as clock:
            clock.now.return_value=now+timedelta(days=2)
            self.assertEqual(self.l.packet(sid)["next_action"],"DEFER_OR_REVERIFY_PENDING")

    def test_pause_resume_exact_branch_and_handoff(self):
        sid=self.start()
        self.s.add_edge("prerequisite","pressure","filtration","prepares","Synthetic rationale.")
        q=self.question(sid,text="Exact pending question?")
        self.l.hint(sid,q["id"],"A real test hint")
        self.l.branch(sid,"pressure","Learner requested prerequisite repair.")
        child=self.question(sid,text="Child question",evidence=[self.e2])
        self.l.pause(sid)
        handoff=self.l.handoff(sid)
        self.assertEqual(handoff["payload"]["pending_question"]["id"],child["id"])
        self.assertEqual(handoff["payload"]["suspended_questions"][0]["id"],q["id"])
        self.assertEqual(validate_handoff(handoff)["status"],"CHECKSUM_VALID_NOT_AUTHENTICATED")
        handoff["payload"]["session"]["focus"]="tampered"
        with self.assertRaisesRegex(ValueError,"checksum"):
            validate_handoff(handoff)
        self.l.resume(sid)
        self.l.defer(sid,"Return to original")
        restored=self.l.return_branch(sid)
        self.assertEqual(restored["checking"],q["id"])
        self.assertEqual(self.l.question(q["id"])["hint_level"],1)
        self.assertEqual(self.l.packet(sid)["pending_question"]["text"],"Exact pending question?")
        with self.assertRaisesRegex(ValueError,"Existing active"):
            self.l.start("demo","Other goal","pressure",["two"])

    def test_prerequisite_cycle_medical_candidate(self):
        self.verify()
        self.s.add_edge("prerequisite","pressure","filtration","prepares","Synthetic rationale")
        with self.assertRaisesRegex(ValueError,"cycle"):
            self.s.add_edge("prerequisite","filtration","pressure","prepares","Synthetic rationale")
        with self.assertRaisesRegex(ValueError,"need evidence"):
            self.s.add_edge("medical","pressure","filtration","relates","Synthetic rationale")
        e=self.s.add_edge("medical","pressure","filtration","relates","Synthetic rationale",[self.e1])
        self.assertEqual(e["status"],"CANDIDATE_NOT_CANONICAL")

    def test_no_exposure_hints_or_ladder_skip(self):
        sid=self.start()
        self.assertEqual(self.assess(sid,3,"Try advanced")["level"],0)
        self.assertEqual(self.assess(sid,1,"Hinted",hint=True)["level"],0)
        self.assertEqual(self.assess(sid,1,"Independent")["level"],1)
        self.assertEqual(self.assess(sid,2,"Describe independently")["level"],2)
        # Explicit rubric incomplete must not grant mastery.
        q=self.question(sid,3,text="Explain")
        a=self.l.answer(sid,q["id"],"Synthetic answer")
        with self.assertRaisesRegex(ValueError,"every target"):
            self.l.assess(sid,a["id"],passed=True,criteria_met=["mechanism"],feedback="Incomplete")
        self.assertEqual(self.l.level("demo","filtration"),2)

    def test_mastery_delayed_and_novel_gate(self):
        sid=self.start()
        old=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(timespec="seconds")
        with patch("hoc90_v3.learning.utc",return_value=old):
            for n in range(1,5):
                self.assertEqual(self.assess(sid,n,f"Synthetic distinct level {n}",novel=(n>=4))["level"],n)
        self.assertEqual(self.assess(sid,5,"No novelty",novel=False)["level"],4)
        with self.assertRaisesRegex(ValueError,"Identical prior"):
            self.question(sid,5,True,"No novelty")
        self.assertEqual(self.assess(sid,5,"New delayed situation",novel=True)["level"],5)
        self.assertEqual(self.assess(sid,6,"New integration",novel=True)["level"],6)
        self.assertEqual(self.assess(sid,7,"New critical transfer",novel=True)["level"],7)

    def test_same_day_m5_does_not_award(self):
        sid=self.start()
        for n in range(1,5):
            self.assess(sid,n,f"Same day distinct {n}",novel=(n>=4))
        self.assertEqual(self.assess(sid,5,"Same-day new variant",novel=True)["level"],4)

    def test_errors_recorded_only_after_actual_answer(self):
        sid=self.start()
        q=self.question(sid)
        self.assertEqual(self.s.all("SELECT * FROM errors"),[])
        a=self.l.answer(sid,q["id"],"I confuse labels")
        r=self.l.assess(sid,a["id"],passed=False,criteria_met=[],feedback="Check labels",observed_error="Mixed alpha and beta")
        error=r["observed_error"]; self.assertTrue(error)
        with self.assertRaisesRegex(ValueError,"already assessed"):
            self.l.assess(sid,a["id"],passed=False,criteria_met=[],feedback="Duplicate")
        with self.assertRaisesRegex(ValueError,"Error closure"):
            self.assess(sid,1,"Not novel",resolves=error)
        # Failed assessment transaction retains the answer. Defer and retry with new probe.
        self.l.defer(sid,"Use a genuinely distinct probe")
        self.assertEqual(self.assess(sid,1,"Distinct retest",novel=True,resolves=error)["resolved_error"],error)
        self.assertIsNotNone(self.s.one("SELECT resolved_attempt_id FROM errors WHERE id=?",(error,))["resolved_attempt_id"])

    def test_due_review_selected_item_and_exact_return(self):
        sid=self.start()
        self.s.add_edge("prerequisite","pressure","filtration","prepares","Synthetic rationale.")
        self.l.branch(sid,"pressure","Study pressure")
        q=self.question(sid,evidence=[self.e2],text="Pressure check")
        a=self.l.answer(sid,q["id"],"Synthetic answer")
        self.l.assess(sid,a["id"],passed=True,criteria_met=["recognition"],feedback="synthetic")
        self.l.return_branch(sid)
        with self.assertRaisesRegex(ValueError,"No due review"):
            self.l.revisit_due(sid,"pressure","Too early")
        # Synthetic fixture only; never manipulate learner time in runtime.
        self.s.write("UPDATE mastery SET due_at=? WHERE concept_id='pressure'",(
            (datetime.now(timezone.utc)-timedelta(days=1)).isoformat(),))
        parent=self.question(sid,text="Parent exact question")
        self.s.review(self.e2,"REVIEW_REQUIRED","synthetic-reviewer","Fixture invalidation")
        # Current focus evidence has pressure keywords, so narrow to source two
        # via a second scoped fixture for missing reviewed-locator test below.
        self.s.review(self.e1,"REVIEW_REQUIRED","synthetic-reviewer","Fixture invalidation")
        with self.assertRaisesRegex(ValueError,"SOURCE_GAP"):
            self.l.revisit_due(sid,"pressure","Due but unverified")
        self.s.review(self.e2,"LOCATOR_VERIFIED","synthetic-reviewer","Reviewed fixture")
        self.l.revisit_due(sid,"pressure","One eligible review")
        self.assertEqual(self.l.session(sid)["focus"],"pressure")
        self.assertEqual(self.l.return_branch(sid)["checking"],parent["id"])

    def test_private_db_refuses_git_tree(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root)/".git").mkdir()
            with self.assertRaisesRegex(ValueError,"outside Git"):
                Store(Path(root)/"private.sqlite")
            self.assertFalse((Path(root)/"private.sqlite").exists())

    def test_events_append_only(self):
        self.start()
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.write("UPDATE events SET payload='{}'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.write("DELETE FROM events")

    def test_existing_database_never_adopted(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"legacy.db"
            with sqlite3.connect(p) as db:
                db.execute("CREATE TABLE old_state (secret TEXT)")
            with self.assertRaisesRegex(ValueError,"non-v3"):
                Store(p)
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()[0],"old_state")

class MaterialTest(unittest.TestCase):
    def test_local_text_csv_pdf_and_unsupported(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/"a.md"
            f.write_text("Alpha\nBeta\n\nGamma",encoding="utf-8")
            p=local_packet(f,"a")
            self.assertEqual(p["blocks"][0]["locator"]["line_start"],1)
            self.assertEqual(p["blocks"][0]["locator"]["line_end"],2)
        blocks,_=read_bytes(b'a,b\n"multi\nline",c\n',"table.csv")
        self.assertEqual(len(blocks),2)
        self.assertEqual(blocks[1]["locator"]["row"],2)
        with self.assertRaises(SourceGap):
            read_bytes(b"other","unknown.bin")
        try:
            import pymupdf
        except ImportError:
            self.skipTest("optional PDF parser unavailable")
        with pymupdf.open() as doc:
            page=doc.new_page(); page.insert_text((72,72),"Synthetic PDF text")
            doc.new_page()
            data=doc.tobytes()
        blocks,warnings=read_bytes(data,"fixture.pdf",page_start=1,page_end=2)
        self.assertEqual(blocks[0]["locator"]["page"],1)
        self.assertTrue(any("SOURCE_GAP" in w for w in warnings))

    def test_drive_inventory_paged_no_shortcut_follow(self):
        class Request:
            def __init__(self,value): self.value=value
            def execute(self): return self.value
        class Files:
            def __init__(self): self.queries=[]
            def get(self,**kw): return Request({"id":"root","mimeType":"application/vnd.google-apps.folder"})
            def list(self,**kw):
                self.queries.append(kw["q"])
                if "'root'" in kw["q"] and not kw["pageToken"]:
                    return Request({"files":[{"id":"sub","name":"sub","mimeType":"application/vnd.google-apps.folder"},
                        {"id":"shortcut","name":"shortcut","mimeType":"application/vnd.google-apps.shortcut"}],
                        "nextPageToken":"next"})
                if "'root'" in kw["q"]:
                    return Request({"files":[{"id":"doc","name":"doc","mimeType":"text/plain"}]})
                return Request({"files":[{"id":"nested","name":"nested","mimeType":"application/pdf"}]})
        class Service:
            def __init__(self): self.f=Files()
            def files(self): return self.f
        service=Service()
        files=drive_inventory(service,"root")
        self.assertEqual({x["id"] for x in files},{"sub","shortcut","doc","nested"})
        self.assertFalse(any("'shortcut'" in q for q in service.f.queries))
        with self.assertRaises(SourceGap):
            drive_inventory(Service(),"root",max_items=2)

if __name__=="__main__":
    unittest.main()
