from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import hashlib
import json

from hoc90_v3.navigation import assemble, index_pdf, Lexicon, lookup
from hoc90_v3.refresh import plan, refresh
from hoc90_v3.visual_search import label_regions


class RefreshTests(TestCase):
    def setUp(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("Optional PDF dependency")
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        items=[]
        records=[]
        for n in ["a","b"]:
            p=self.path/(n+".pdf")
            with pymupdf.open() as d:
                d.new_page().insert_text((30,40),"pressure synthetic "+n)
                d.set_toc([[1,"Experimental",1]])
                d.save(p)
            m=dict(id=n,parent_ids=["root"],mime_type="application/pdf",display_url="https://example.org/"+n,
                   title="test"+n,modified_time="2026-01-01T00:00:00Z",size=p.stat().st_size,
                   sha256_checksum=hashlib.sha256(p.read_bytes()).hexdigest())
            items.append(m)
            records.append(index_pdf(p,m,m,"root",Lexicon()))
        self.manifest={"roots":[{"id":"root","complete":True}],"items":items}
        self.a,self.b=items
        self.idx=assemble(self.manifest,records)
        self.idx["visual_ocr"]={"stats":{"1":{"pages":1}},"concepts":[
            {"aliases":["synthetic"],"pages":[[0,1,1,90,0,0,1,1],[1,1,1,93,0,0,1,1]]}]}
        self.idx["visual_checks"]=[{"source_key":1,"page":1,"aliases":["synthetic"],
                                    "region":[0,0,1,1],"focus":"synthetic"}]

    def run_refresh(self,items):
        return refresh(self.idx,{**self.manifest,"items":items},self.path,as_of="2026-01-02")

    def test_reorder_move_and_ocr_rekey(self):
        current=self.run_refresh([self.b,self.a])
        self.assertEqual(current["concepts"],self.idx["concepts"])
        result=self.run_refresh([self.b])
        self.assertEqual(result["sources"][0]["study_code"],"D02")
        self.assertEqual(result["outline_token_pages"]["experimental"],[[0,1]])
        aux=lookup(result,"synthetic")["auxiliary_hints"]
        self.assertEqual([(x["source_id"],x["kind"]) for x in aux],[("b","VISUAL_CHECK")])
        self.assertNotIn("testa",str(result))
        self.assertEqual(result["visual_ocr"]["concepts"][0]["pages"][0][0],0)

    def test_revocation_change_and_empty(self):
        result=self.run_refresh([{**self.a,"can_download":False},{**self.b,"sha256_checksum":"a"*64}])
        self.assertFalse(result["sources"])
        self.assertFalse(lookup(result,"pressure")["references"])
        self.assertFalse(result["visual_checks"])
        self.assertEqual(len(result["unavailable_files"]),2)
        self.assertFalse(self.run_refresh([])["sources"])

    def test_new_file_and_changed_bytes(self):
        c={**self.b,"id":"new"}
        (self.path/"new.pdf").write_bytes((self.path/"b.pdf").read_bytes())
        (self.path/"new.pdf.meta").write_text(json.dumps(c))
        out=self.run_refresh([self.a,c])
        self.assertEqual(out["sources"][1]["study_code"],"D03")
        (self.path/"new.pdf").write_bytes((self.path/"a.pdf").read_bytes())
        with self.assertRaises(ValueError):
            self.run_refresh([self.a,c])

    def test_reject_scope_and_traversal(self):
        for patch in [{"id":"../x"},{"parent_ids":["unknown"]},{"mime_type":"text/plain"}]:
            with self.assertRaises(ValueError):
                self.run_refresh([{**self.a,**patch}])
        with self.assertRaises(ValueError):
            plan(self.idx,{"roots":[{"id":"root","complete":False}],"items":[]})

    def test_label_confidence_and_blocks(self):
        w={"confidence":90,"bbox_px":[2,2,8,6],"block":1,"text":"upper"}
        v={**w,"text":"limb","bbox_px":[10,2,14,6]}
        def match(second):
            return label_regions([w,second],20,10,[["upper limb"]])
        self.assertFalse(match({**v,"block":2}))
        self.assertFalse(match({**v,"confidence":40}))
        self.assertEqual(match(v),{0:[1,90,.1,.2,.7,.6]})
