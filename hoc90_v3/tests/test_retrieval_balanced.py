"""Regression and integrity tests for the new retrieval layer; no personal data."""
from __future__ import annotations

import unittest
from hoc90_v3.store import Store
from hoc90_v3.retrieval import LocalVectorIndex, query_plan, load_terms
from hoc90_v3.evaluation import compare
from hoc90_v3.retrieval_benchmark import make_store, cases


def packet(sid,texts,*,version="1",original=None):
    return {"source_id":sid,"origin":"connector","original_id":original or "synthetic-"+sid,
            "title":"Synthetic "+sid,"version":version,"fingerprint":None,"fingerprint_kind":"not_available",
            "parser":"synthetic","blocks":[{"kind":"text","locator":{"type":"doc_section",
                 "section":"Synthetic","paragraph":i+1},"text":t} for i,t in enumerate(texts)]}


class RetrievalBalancedTests(unittest.TestCase):
    def setUp(self):
        self.s=Store(":memory:")

    def tearDown(self):
        self.s.close()

    def ingest(self,sid,texts,**kw):
        self.s.ingest(packet(sid,texts,**kw))
        rows=self.s.all("""SELECT e.id FROM evidence e JOIN revisions r ON r.id=e.revision_id
                         WHERE r.source_id=?""",(sid,))
        return [self.s.evidence(r["id"]) for r in rows]

    def test_bilingual_results_and_query_synonym(self):
        self.ingest("vi",["Ví dụ kiểm tra nhịp tim ở lượt thử số "+str(i) for i in range(12)])
        self.ingest("en",["Synthetic exercise for comparing heart rate across examples."])
        for query in ("nhịp tim","tần số tim"):
            results=self.s.search(query,["vi","en"],limit=3)
            self.assertEqual({r["source_id"] for r in results},{"vi","en"})

    def test_longest_phrase_and_no_recursive_nested_expansion(self):
        q=query_plan("ÁP SUẤT THỦY TĨNH")
        self.assertEqual(len(q.units),1)
        self.assertEqual(q.units[0].aliases,("ap suat thuy tinh","hydrostatic pressure"))
        self.assertNotIn("pressure",q.clauses)
        self.assertEqual(len(query_plan("lọc cầu thận glomerular filtration").units),1)
        self.assertEqual(query_plan('" OR *').units,())

    def test_phrase_recall_and_noise_not_promoted_by_source_diversity(self):
        self.ingest("renal",["Glomerular filtration: hydrostatic pressure and GFR.",
                             "Glomerular filtration and GFR; pressure exercise."])
        self.ingest("noise",["glomerular outline only; generic pressure index."])
        self.ingest("general",["pressure pressure pressure."])
        result=self.s.search("lọc cầu thận áp suất",["renal","noise","general"],limit=2)
        self.assertEqual([r["source_id"] for r in result],["renal","renal"])
        self.assertTrue(all(r["retrieval"]["status"]=="CANDIDATE_ONLY" for r in result))
        result=self.s.search("lọc cầu thận",["renal","noise"],limit=5)
        self.assertEqual({r["source_id"] for r in result},{"renal"})

    def test_duplicate_whitespace_preserves_locators_and_medical_symbols(self):
        a=self.ingest("a",["Synthetic marker Na+ alpha"])[0]
        b=self.ingest("b",["Synthetic   marker Na+ alpha"])[0]
        c=self.ingest("c",["Synthetic marker Na- alpha"])[0]
        result=self.s.search("marker",["a","b","c"],limit=10)
        self.assertEqual(len(result),2)
        dup=[r for r in result if r["retrieval"]["duplicate_refs"]][0]
        self.assertEqual({dup["id"],dup["retrieval"]["duplicate_refs"][0]["id"]},{a["id"],b["id"]})
        self.assertIn(c["id"],{x["id"] for x in result})
        self.assertIn("locator",dup["retrieval"]["duplicate_refs"][0])
        self.assertEqual(len(self.s.search("marker",["a"],limit=10)[0]["retrieval"]["duplicate_refs"]),0)

    def test_scope_stale_and_link_candidates_no_graph_write(self):
        self.ingest("a",["Synthetic hydrostatic pressure and glomerular filtration"])
        self.ingest("b",["Synthetic hydrostatic pressure and laminar flow"])
        self.ingest("c",["Synthetic hydrostatic pressure and forbidden outsider"])
        result=self.s.suggest_links("áp suất thủy tĩnh",["a","b"])
        self.assertEqual({r["source_id"] for r in result["evidence"]},{"a","b"})
        self.assertTrue(result["overlap_candidates"])
        for link in result["overlap_candidates"]:
            self.assertEqual(link["status"],"OVERLAP_CANDIDATE_NOT_A_RELATION")
            self.assertNotIn("c",{r["source_id"] for r in link["references"]})
        self.assertEqual(self.s.all("SELECT * FROM edges"),[])
        self.s.ingest(packet("b",["Synthetic replacement unrelated label"],version="2"),replace=True)
        result=self.s.suggest_links("áp suất thủy tĩnh",["a","b"])
        self.assertEqual({r["source_id"] for r in result["evidence"]},{"a"})
        self.assertEqual(result["overlap_candidates"],[])

    def test_physical_source_aliases_are_not_independent_links(self):
        self.ingest("a",["Synthetic pressure and alpha"],original="same-item")
        self.ingest("alias",["Another locator pressure beta"],original="same-item")
        result=self.s.suggest_links("áp suất",["a","alias"])
        self.assertEqual(result["overlap_candidates"],[])

    def test_local_vector_hybrid_respects_revision_scope_and_hash(self):
        a=self.ingest("a",["Synthetic alpha"])[0]
        b=self.ingest("b",["Synthetic beta"])[0]
        c=self.ingest("c",["Synthetic gamma"])[0]
        d=self.ingest("d",["Synthetic delta"])[0]
        def entry(row, vector, bad=False):
            return {"evidence_id":row["id"],"source_id":row["source_id"],"revision_id":row["revision_id"],
                    "text_hash":"wrong-hash" if bad else row["text_hash"],"vector":vector}
        index=LocalVectorIndex({"model":"fixture-not-an-embedding-model","dimension":2,
                               "entries":[entry(a,[1.,0.]),entry(b,[1.,0.]),entry(c,[1.,0.]),entry(d,[1.,0.],True)]})
        self.s.ingest(packet("b",["Synthetic replaced beta"],version="2"),replace=True)
        query={"model":"fixture-not-an-embedding-model","vector":[1.,0.]}
        got=self.s.search("unmatchedquery",["a","b","d"],strategy="hybrid",query_vector=query,vector_provider=index)
        self.assertEqual([r["id"] for r in got],[a["id"]])
        self.assertEqual(got[0]["retrieval"]["vector_status"],"LOCAL_COSINE")
        self.assertEqual(got[0]["retrieval"]["vector_rows_skipped"],2)
        self.assertEqual(got[0]["retrieval"]["match_strength"],"VECTOR_ONLY_CANDIDATE")
        self.assertEqual(self.s.search("alpha",["a"],strategy="hybrid")[0]["retrieval"]["vector_status"],"UNAVAILABLE_LEXICAL_FALLBACK")
        with self.assertRaisesRegex(ValueError,"model"):
            self.s.search("alpha",["a"],strategy="hybrid",query_vector={"model":"wrong","vector":[1,0]},vector_provider=index)
        with self.assertRaises(ValueError):
            self.s.search("alpha",["a"],query_vector=query,vector_provider=index)

    def test_vectors_bounded_and_invalid_input(self):
        with self.assertRaises(ValueError): LocalVectorIndex({"model":"fixture","dimension":2,"entries":[{"evidence_id":"x","source_id":"a","revision_id":"r","text_hash":"h","vector":[0,0]}]})
        with self.assertRaises(ValueError): LocalVectorIndex({"model":"fixture","dimension":2,"entries":[{"evidence_id":"x","source_id":"a","revision_id":"r","text_hash":"h","vector":[float("nan"),1]}]})
        with self.assertRaises(ValueError): self.s.search("alpha",[],limit=5)
        with self.assertRaises(ValueError): self.s.search("alpha",["a"],limit=100)
        self.assertEqual(self.s.search('" OR *',["a"]),[])

    def test_large_explicit_scope_chunked_and_no_scope_escape(self):
        self.ingest("inside",["Synthetic narrow marker"])
        self.ingest("outside",["Synthetic narrow marker stronger narrow marker"])
        scope=["unused-"+str(i) for i in range(1200)]+["inside"]
        result=self.s.search("narrow marker",scope,limit=5)
        self.assertEqual({r["source_id"] for r in result},{"inside"})

    def test_benchmark_holdout_improves_over_baseline_and_reports_failure(self):
        store,eids=make_store()
        try:
            _,holdout=cases(eids)
            result=compare(store,holdout,3)
            self.assertEqual(result["balanced"]["relevance_cases"],20)
            self.assertEqual(result["balanced"]["gap_cases"],4)
            self.assertGreater(result["delta"]["mean_recall"],0)
            self.assertGreater(result["delta"]["mean_ndcg"],0)
            same=compare(store,holdout,3,shared_terms=load_terms())
            self.assertGreater(same["delta"]["mean_returned_precision"],0)
            # The 'detector' case can return a *current* lexical partial match.
            # Must not suppress that limitation or mistake it for stale leakage.
            gap=next(r for r in result["balanced"]["results"] if r["id"]=="h-gap-revision")
            self.assertEqual(gap["ranked_ids"],["stale"])
            self.assertTrue(all(r["active"] for r in store.search("imaginary vertebral detector",gap_scope(holdout))))
        finally:
            store.close()


def gap_scope(holdout):
    return next(r["scope"] for r in holdout if r["id"]=="h-gap-revision")
