"""Run from repo root: python -m hoc90_v3 --db <private path> <command>."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .learning import Learning, validate_handoff
from .materials import drive_inventory, drive_packet, drive_service, inventory_local, local_packet
from .store import Store, private_path
from .corpus import Corpus
from .gpt_context import build_context, catalog_for_gpt

def load(path):
    p=Path(path)
    if not p.is_file() or p.stat().st_size>50*1024*1024:
        raise ValueError("Select an existing bounded JSON packet.")
    return json.loads(p.read_text(encoding="utf-8"))

def private_save(path, data):
    import os
    p=private_path(path)
    p.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(p, os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        f.write(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n")

def parser():
    p=argparse.ArgumentParser(description="HỌC90 v3 private local learning engine (alpha)")
    p.add_argument("--db",help="Explicit private v3-only SQLite path (outside Git)")
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("nav-index"); a.add_argument("file",type=Path); a.add_argument("before"); a.add_argument("after"); a.add_argument("--root",required=True); a.add_argument("--out",required=True)
    a=sub.add_parser("nav-assemble"); a.add_argument("manifest"); a.add_argument("shards",nargs="+"); a.add_argument("--out",required=True)
    a.add_argument("--allow-partial",action="store_true",help="Report missing PDFs explicitly")
    a=sub.add_parser("nav-search"); a.add_argument("index"); a.add_argument("query"); a.add_argument("--limit",type=int,default=8)
    a=sub.add_parser("inventory-local"); a.add_argument("folder",type=Path); a.add_argument("--max-items",type=int,default=2000)
    a=sub.add_parser("inventory-drive"); a.add_argument("folder_id"); a.add_argument("--max-items",type=int,default=2000)
    for command in ("ingest-local","ingest-drive"):
        a=sub.add_parser(command)
        a.add_argument("file",type=Path if command=="ingest-local" else str)
        a.add_argument("--source-id",required=True); a.add_argument("--page-start",type=int); a.add_argument("--page-end",type=int)
        a.add_argument("--replace",action="store_true")
        a.add_argument("--pdf-ocr",action="store_true")
        a.add_argument("--ocr-language",default="eng")
        a.add_argument("--pdf-visuals",action="store_true")
    a=sub.add_parser("ingest-packet"); a.add_argument("packet"); a.add_argument("--replace",action="store_true")
    a=sub.add_parser("catalog")
    a=sub.add_parser("search"); a.add_argument("query"); a.add_argument("--scope",nargs="+",required=True); a.add_argument("--limit",type=int,default=8)
    a.add_argument("--strategy",choices=["legacy","balanced","hybrid"],default="balanced")
    a.add_argument("--vector-index"); a.add_argument("--query-vector")
    a=sub.add_parser("suggest-links"); a.add_argument("query"); a.add_argument("--scope",nargs="+",required=True); a.add_argument("--limit",type=int,default=12)
    a=sub.add_parser("explore"); a.add_argument("request",help="JSON with scope and 1-6 named lens/query pairs")
    a=sub.add_parser("evaluate"); a.add_argument("gold"); a.add_argument("--k",type=int,default=5); a.add_argument("--strategy",choices=["legacy","balanced"],default="balanced"); a.add_argument("--compare",action="store_true")
    a=sub.add_parser("corpus-import"); a.add_argument("manifest")
    a=sub.add_parser("corpus-sync"); a.add_argument("--roots",nargs="+",required=True); a.add_argument("--max-items",type=int,default=10000)
    for command in ("corpus-status","corpus-links","gpt-catalog"):
        a=sub.add_parser(command); a.add_argument("--roots",nargs="+",required=True)
        if command=="corpus-status": a.add_argument("--detail",action="store_true")
        if command=="gpt-catalog": a.add_argument("--out"); a.add_argument("--offset",type=int,default=0); a.add_argument("--limit",type=int,default=100)
    a=sub.add_parser("corpus-plan"); a.add_argument("query"); a.add_argument("--roots",nargs="+",required=True); a.add_argument("--limit",type=int,default=8)
    a=sub.add_parser("corpus-ingest-drive"); a.add_argument("file_id"); a.add_argument("--page-start",type=int); a.add_argument("--page-end",type=int); a.add_argument("--retry",action="store_true"); a.add_argument("--replace",action="store_true"); a.add_argument("--pdf-ocr",action="store_true"); a.add_argument("--ocr-language",default="eng"); a.add_argument("--pdf-visuals",action="store_true")
    a=sub.add_parser("corpus-ingest-local"); a.add_argument("file_id"); a.add_argument("path",type=Path); a.add_argument("metadata",help="Fresh exact post-download connector metadata JSON"); a.add_argument("--page-start",type=int); a.add_argument("--page-end",type=int); a.add_argument("--windows",help="Private JSON list of <=100-page windows"); a.add_argument("--retry",action="store_true"); a.add_argument("--replace",action="store_true"); a.add_argument("--pdf-ocr",action="store_true"); a.add_argument("--ocr-language",default="eng"); a.add_argument("--pdf-visuals",action="store_true")
    a=sub.add_parser("corpus-verify"); a.add_argument("--scope",nargs="+",required=True)
    a=sub.add_parser("corpus-hint"); a.add_argument("request",help="JSON with file_id, label, page_start/end, map_id, map_locator")
    a=sub.add_parser("gpt-context"); a.add_argument("request",help="Private JSON: goal, roots, lenses, evidence_char_budget"); a.add_argument("--out")
    a=sub.add_parser("evidence"); a.add_argument("evidence_id")
    a=sub.add_parser("review"); a.add_argument("evidence_id"); a.add_argument("--status",choices=["LOCATOR_VERIFIED","REVIEW_REQUIRED"],required=True)
    a.add_argument("--reviewer",required=True); a.add_argument("--note",required=True)
    a=sub.add_parser("concept"); a.add_argument("id"); a.add_argument("--vi",required=True); a.add_argument("--en",required=True); a.add_argument("--domain",required=True)
    a=sub.add_parser("edge"); a.add_argument("kind",choices=["medical","prerequisite"]); a.add_argument("source"); a.add_argument("target"); a.add_argument("--relation",required=True); a.add_argument("--rationale",required=True); a.add_argument("--evidence",nargs="*",default=[])
    a=sub.add_parser("graph")
    a=sub.add_parser("start"); a.add_argument("--learner",required=True); a.add_argument("--goal",required=True); a.add_argument("--concept",required=True); a.add_argument("--scope",nargs="+",required=True)
    a=sub.add_parser("sessions"); a.add_argument("--learner",required=True)
    for c in ["pause","resume","finish","return"]:
        a=sub.add_parser(c); a.add_argument("session")
    a=sub.add_parser("packet"); a.add_argument("session"); a.add_argument("--query"); a.add_argument("--limit",type=int,default=8)
    a=sub.add_parser("question"); a.add_argument("session"); a.add_argument("request",help="Private JSON: text, level, evidence_ids, classification, novel, validity")
    a=sub.add_parser("hint"); a.add_argument("session"); a.add_argument("question"); a.add_argument("request",help="Private JSON: text")
    a=sub.add_parser("answer"); a.add_argument("session"); a.add_argument("question"); a.add_argument("request",help="Private JSON: answer (learner's actual words)")
    a=sub.add_parser("assess"); a.add_argument("session"); a.add_argument("attempt"); a.add_argument("request",help="Private JSON: passed, criteria_met, feedback, observed_error?, resolves?")
    a=sub.add_parser("defer"); a.add_argument("session"); a.add_argument("--reason",required=True)
    a=sub.add_parser("branch"); a.add_argument("session"); a.add_argument("prerequisite"); a.add_argument("--reason",required=True)
    a=sub.add_parser("revisit-due"); a.add_argument("session"); a.add_argument("concept"); a.add_argument("--reason",required=True)
    a=sub.add_parser("handoff"); a.add_argument("session"); a.add_argument("--out",required=True)
    a=sub.add_parser("handoff-check"); a.add_argument("path")
    return p

def explore(store, request):
    """A GPT can request several complementary searches, with a shared budget."""
    lenses=request.get("lenses")
    scope=request.get("scope")
    if not isinstance(lenses,list) or not 1<=len(lenses)<=6:
        raise ValueError("Choose one to six specific lens queries.")
    result={}
    routes=[]
    for lens in lenses:
        name=lens.get("lens")
        if not isinstance(name,str) or not name.strip() or len(name)>100:
            raise ValueError("Each lens needs a concise name.")
        ids=[]
        for item in store.search(lens["query"],scope,limit=4):
            eid=item["id"]
            if eid not in result:
                result[eid]=item
            ids.append(eid)
        routes.append({"lens":name,"query":lens["query"],"evidence_ids":ids,
                       "status":"CANDIDATES" if ids else "SOURCE_GAP"})
    return {"status":"CANDIDATES_ONLY","routes":routes,"evidence":list(result.values()),
            "instruction":"Verify original locators, relevance and claim-level support; do not fill gaps with invented sources."}

def run(a):
    c=a.command
    if c.startswith("nav-"):
        from .navigation import Lexicon, assemble, index_pdf, lookup
        if c=="nav-search": return lookup(load(a.index),a.query,limit=a.limit)
        if c=="nav-index":
            data=index_pdf(a.file,load(a.before),load(a.after),a.root,Lexicon())
        else:
            data=assemble(load(a.manifest),[load(f) for f in a.shards],allow_partial=a.allow_partial)
        private_save(a.out,data)
        return {"status":"PRIVATE_NAVIGATION_SAVED","path":a.out,"schema":data["schema"]}
    if c=="inventory-local":
        return {"status":"INVENTORY_ONLY","files":inventory_local(a.folder,a.max_items)}
    if c=="inventory-drive":
        return {"status":"INVENTORY_ONLY","files":drive_inventory(drive_service(),a.folder_id,a.max_items)}
    if c=="handoff-check":
        return validate_handoff(load(a.path))
    if not a.db:
        raise ValueError("--db must designate a private v3-only database.")
    s=Store(a.db)
    l=Learning(s)
    try:
        if c=="ingest-local":
            return s.ingest(local_packet(a.file,a.source_id,page_start=a.page_start,page_end=a.page_end,pdf_ocr=a.pdf_ocr,ocr_language=a.ocr_language,pdf_visuals=a.pdf_visuals),replace=a.replace)
        if c=="ingest-drive":
            return s.ingest(drive_packet(drive_service(),a.file,a.source_id,page_start=a.page_start,page_end=a.page_end,pdf_ocr=a.pdf_ocr,ocr_language=a.ocr_language,pdf_visuals=a.pdf_visuals),replace=a.replace)
        if c=="ingest-packet": return s.ingest(load(a.packet),replace=a.replace)
        if c=="catalog":
            return s.all("SELECT s.id,s.origin,s.original_id,r.id AS revision_id,r.title,r.version,r.fingerprint_kind,r.fingerprint FROM sources s JOIN revisions r ON r.id=s.active_revision ORDER BY s.id")
        if c=="search":
            from .retrieval import LocalVectorIndex
            if bool(a.vector_index)!=bool(a.query_vector):
                raise ValueError("Provide both local vector index and query vector, or neither.")
            provider=LocalVectorIndex(load(a.vector_index)) if a.vector_index else None
            vector=load(a.query_vector) if a.query_vector else None
            return s.search(a.query,a.scope,limit=a.limit,strategy=a.strategy,query_vector=vector,vector_provider=provider)
        if c=="suggest-links": return s.suggest_links(a.query,a.scope,limit=a.limit)
        if c=="explore": return explore(s,load(a.request))
        if c=="evaluate":
            from .evaluation import evaluate,compare
            return compare(s,load(a.gold),a.k) if a.compare else evaluate(s,load(a.gold),a.k,strategy=a.strategy)
        if c.startswith("corpus-") or c in ("gpt-context","gpt-catalog"):
            corpus=Corpus(s)
            if c=="corpus-import": return corpus.import_inventory(load(a.manifest))
            if c=="corpus-sync": return corpus.sync_inventory(drive_service(),a.roots,max_items=a.max_items)
            if c=="corpus-status": return corpus.status(a.roots,detail=a.detail)
            if c=="corpus-links": return corpus.links(a.roots)
            if c=="corpus-plan": return corpus.plan(a.query,a.roots,limit=a.limit)
            if c=="corpus-verify": return corpus.verify_sources(drive_service(),a.scope)
            if c=="corpus-hint": return corpus.add_hint(**load(a.request))
            if c in ("corpus-ingest-local","corpus-ingest-drive"):
                options={"pdf_ocr":a.pdf_ocr,"ocr_language":a.ocr_language,"pdf_visuals":a.pdf_visuals}
                if c=="corpus-ingest-drive":
                    return corpus.ingest_window(drive_service(),a.file_id,page_start=a.page_start,page_end=a.page_end,retry=a.retry,replace=a.replace,parser_options=options)
                if a.windows:
                    if a.page_start is not None or a.page_end is not None:
                        raise ValueError("Choose one page range or a window-list, not both.")
                    return corpus.import_materialized_windows(a.file_id,a.path,windows=load(a.windows),reviewed_metadata=load(a.metadata),retry=a.retry,replace=a.replace,parser_options=options)
                return corpus.import_materialized(a.file_id,a.path,page_start=a.page_start,page_end=a.page_end,reviewed_metadata=load(a.metadata),retry=a.retry,replace=a.replace,parser_options=options)
            data=build_context(s,load(a.request)) if c=="gpt-context" else catalog_for_gpt(s,a.roots,offset=a.offset,limit=a.limit)
            if a.out:
                private_save(a.out,data)
                return {"status":"PRIVATE_PACKET_SAVED","path":a.out,"schema":data["schema"]}
            return data
        if c=="evidence": return s.evidence(a.evidence_id)
        if c=="review": return s.review(a.evidence_id,a.status,a.reviewer,a.note)
        if c=="concept": return s.add_concept(a.id,a.vi,a.en,a.domain)
        if c=="edge": return s.add_edge(a.kind,a.source,a.target,a.relation,a.rationale,a.evidence)
        if c=="graph": return {"concepts":s.all("SELECT * FROM concepts ORDER BY id"),"edges":s.all("SELECT * FROM edges ORDER BY id"),"medical_status":"CANDIDATES_ONLY"}
        if c=="start": return l.start(a.learner,a.goal,a.concept,a.scope)
        if c=="sessions": return s.all("SELECT id,goal,focus,status,revision FROM sessions WHERE learner=? ORDER BY rowid DESC",(a.learner,))
        if c=="pause": return l.pause(a.session)
        if c=="resume": return l.resume(a.session)
        if c=="finish": return l.finish(a.session)
        if c=="packet": return l.packet(a.session,a.query,a.limit)
        if c=="question": return l.open_question(a.session,**load(a.request))
        if c=="hint": return l.hint(a.session,a.question,load(a.request)["text"])
        if c=="answer": return l.answer(a.session,a.question,load(a.request)["answer"])
        if c=="assess": return l.assess(a.session,a.attempt,**load(a.request))
        if c=="defer": return l.defer(a.session,a.reason)
        if c=="branch": return l.branch(a.session,a.prerequisite,a.reason)
        if c=="revisit-due": return l.revisit_due(a.session,a.concept,a.reason)
        if c=="return": return l.return_branch(a.session)
        if c=="handoff":
            data=l.handoff(a.session)
            private_save(a.out,data)
            return {"status":"PRIVATE_SNAPSHOT_SAVED","session_id":a.session,"sha256":data["sha256"],"path":a.out}
        raise ValueError("Unknown command.")
    finally:
        s.close()

def main():
    try:
        print(json.dumps(run(parser().parse_args()),ensure_ascii=False,separators=(",",":")))
    except (ValueError,KeyError,TypeError,OSError) as e:
        print(json.dumps({"status":"BLOCKED","reason":str(e)},ensure_ascii=False),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":
    raise SystemExit(main())
