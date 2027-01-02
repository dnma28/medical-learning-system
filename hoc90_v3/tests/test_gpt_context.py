"""Only synthetic local fixtures. No Drive permission or live DB is needed."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hoc90_v3.corpus import Corpus
from hoc90_v3.gpt_context import build_context, catalog_for_gpt
from hoc90_v3.navigation import Lexicon, assemble, index_pdf, lookup
from hoc90_v3.pdf_native import outline_pages, _page_base
from hoc90_v3.store import Store
from hoc90_v3.__main__ import run, parser


def entry(fid,raw,root="root",mime="text/plain"):
    return dict(id=fid, title="Synthetic " + fid, parent_ids=[root], size=str(len(raw)),
                mime_type=mime,modified_time="2026-01-01T00:00:00Z",
                display_url="https://example.org/"+fid,sha256_checksum=hashlib.sha256(raw).hexdigest())


def manifest(files,root="root"):
    return {"roots":[{"id":root,"complete":True}],"items":files}


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.db=self.folder/"demo.sqlite"
        self.store=Store(self.db)
        self.addCleanup(self.store.close)
        c=Corpus(self.store)
        for root in ("root","other"):
            items=[]
            for i in range(13 if root=="root" else 1):
                raw=(("Pressure marker "+root+" ")*36).encode()
                item=entry(root+str(i),raw,root)
                item["title"]="Pressure " + "T"*880 + str(i) + ".txt"
                items.append(item)
            c.import_inventory(manifest(items,root))
            for item in items:
                f=self.folder/(item["id"]+".txt")
                f.write_bytes(raw)
                c.import_materialized(item["id"],f,reviewed_metadata=item)

    def test_compact_only_selected_no_auto_review(self):
        opts={"goal":"áp suất","roots":["root"],"per_lens":5,"packet_char_budget":10000,
              "evidence_char_budget":1000,"lenses":[{"lens":"synthetic","query":"pressure"}]*6}
        out=build_context(self.store,opts)
        self.assertTrue(out["evidence"])
        self.assertLessEqual(len(json.dumps(out,ensure_ascii=False,separators=(",",":"))),10000)
        self.assertLessEqual(out["evidence_chars"],1000)
        self.assertNotIn("marker other",str(out))
        self.assertTrue(all(x["review"]=="CANDIDATE" for x in out["evidence"]))
        self.assertEqual(self.store.all("SELECT * FROM reviews"),[])
        self.assertEqual(self.store.all("SELECT * FROM events"),[])

    def test_invalid_lenses_and_length(self):
        for extra in ({"lenses":[None]}, {"goal":"X"*1001},{"lenses":[{"lens":"X","query":"X"*1001}]}):
            with self.assertRaises(ValueError):
                build_context(self.store,{"goal":"pressure","roots":["root"],**extra})

    def test_stale_membership_fails_closed(self):
        with patch.object(Corpus,"eligible_scope",side_effect=[["anything"],[]]):
            with self.assertRaisesRegex(ValueError,"Scope changed"):
                build_context(self.store,{"goal":"pressure","roots":["root"]})

    def test_catalog_pagination_private_cli(self):
        data=catalog_for_gpt(self.store,["root"],limit=2)
        self.assertEqual((len(data["files"]),data["next_offset"],data["total_files"]),(2,2,13))
        self.assertNotIn("attempted_pdf_pages",data["files"][0])
        out=self.folder/"context.json"
        req=self.folder/"request.json"
        req.write_text(json.dumps({"goal":"pressure","roots":["root"]}))
        args=parser().parse_args(["--db",str(self.db),"gpt-context",str(req),"--out",str(out)])
        reply=run(args)
        self.assertEqual(reply["status"],"PRIVATE_PACKET_SAVED")
        self.assertNotIn("evidence",reply)
        self.assertTrue(json.loads(out.read_text(encoding="utf8"))["evidence"])
        with self.assertRaises(FileExistsError):
            run(args)


class NavigationTests(unittest.TestCase):
    def test_bibliography_is_demoted_not_erased(self):
        from hoc90_v3.navigation import likely_references, SCHEMA
        self.assertTrue(likely_references("\n".join(f"{i}. Author {2000+i}" for i in range(10))))
        self.assertFalse(likely_references("2018, 2019, 2020"))
        src=dict(sha256="test",source_id="test",url=None,title="Demo",modified_time=None,
                 sparse_pages=[],likely_reference_pages=[1])
        index={"schema":SCHEMA,"sources":[src],"concepts":[
            {"aliases":["knee"],"pages":[[0,1,24],[0,2,1]]}]}
        hits=lookup(index,"knee")["references"]
        self.assertEqual([h["physical_page"] for h in hits],[2,1])
        self.assertTrue(hits[1]["likely_references"])

    def test_malformed_bookmark_and_printed_label(self):
        class Doc:
            page_count=3
            def get_toc(self,simple=True):
                return [[1,"A",1],[2,chr(0xdcf0),2],[2,"Third",3]]
            def get_label(self):
                return chr(0xdcf1)
            rotation=0
        marks,warnings=outline_pages(Doc())
        self.assertTrue(warnings)
        self.assertEqual(marks[3],["Third"])
        loc=_page_base(Doc(),2,marks,sorted(marks))
        self.assertNotIn("outline_hint",loc)
        self.assertIsNone(loc["printed_label"])
        json.dumps(loc,ensure_ascii=False).encode()

    def test_real_pdf_closed_scope_no_text_export(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("Optional PDF library")
        lex=Lexicon([["áp suất","pressure"],["nồng độ","concentration"]])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"demo.pdf"
            with pymupdf.open() as doc:
                doc.new_page().insert_text((70,80),"synthetic hidden passage pressure")
                doc.new_page().insert_text((70,80),"pressure concentration")
                doc.new_page()
                doc.set_toc([[1,"Experimental",1]])
                doc.save(p)
            a=entry("one",p.read_bytes(),mime="application/pdf")
            row=index_pdf(p,a,a,"root",lex)
            self.assertEqual(row["empty_pages"],[3])
            data=assemble(manifest([a]),[row],lexicon=lex)
            self.assertNotIn("hidden passage",str(data))
            self.assertEqual(lookup(data,"áp suất nồng độ")["references"][0]["physical_page"],2)
            self.assertFalse(lookup(data,"unmapped")["references"])
            with self.assertRaises(ValueError):
                index_pdf(p,a,{**a,"parent_ids":["other"]},"root",lex)
            with self.assertRaises(ValueError):
                assemble(manifest([{**a,"sha256_checksum":"f"*64}]),[row],lexicon=lex)
            with self.assertRaises(ValueError):
                assemble(manifest([a]),[],lexicon=lex)

            b=entry("two",p.read_bytes(),mime="application/pdf")
            with self.assertRaises(ValueError):
                assemble(manifest([a,b]),[row],lexicon=lex)
            data=assemble(manifest([a,b]),[row],lexicon=lex,allow_partial=True)
            self.assertEqual(data["coverage"],"PARTIAL")
            self.assertEqual(data["unavailable_files"][0]["id"],"two")
            with self.assertRaises(ValueError):
                assemble(manifest([a,{**b,"parent_ids":["other"]}]),[row],lexicon=lex,allow_partial=True)
            hint=lookup(data,"experimental")
            self.assertFalse(hint["references"])
            self.assertEqual(hint["auxiliary_hints"][0]["physical_page"],1)
            data["atlas_header_ocr"]={"concepts":[{"aliases":["knee"],"pages":[[0,3,1]]}]}
            self.assertEqual(lookup(data,"knee")["auxiliary_hints"][0]["kind"],"OCR_HEADER")
            data=assemble(manifest([a,b]),[row,{**row,"source_id":"two","title":b["title"]}],lexicon=lex)
            self.assertEqual(len(lookup(data,"pressure")["references"]),2)
