"""Plan multi-source lessons from scoped page hints; no medical relationship is asserted."""
from __future__ import annotations

import argparse
import json

from .navigation import lookup
from .__main__ import load, private_save
from .store import nonempty

ROLES=("foundation","structure","mechanism","regulation","transfer","clinical","quantitative")


def lesson_plan(index, request, domains):
    goal=nonempty(request.get("goal"),"lesson goal",1000)
    lenses=request.get("lenses")
    if not isinstance(lenses,list) or not 2<=len(lenses)<=7:
        raise ValueError("Choose 2–7 complementary lenses.")
    known={s["source_id"]:s for s in index["sources"]}
    # Roles are privately maintained routing hints. They do not validate source contents.
    if not isinstance(domains,dict) or set(domains)-set(known):
        raise ValueError("Domain catalog must describe current indexed originals only.")
    sources=[]
    used_hashes=set()
    used_families=set()
    for lens in lenses:
        role=lens["role"]
        query=nonempty(lens.get("query"),"lens query",1000)
        if role not in ROLES:
            raise ValueError("Unknown teaching role.")
        prefer=set(lens.get("domains",[]))
        # Limit each lookup to the sources serving the requested pedagogical role.
        eligible={i for i,s in enumerate(index["sources"])
                  if not prefer or prefer.intersection(domains.get(s["source_id"],{}).get("domains",[]))}
        subset=dict(index)
        subset["concepts"]=[{**c,"pages":[p for p in c["pages"] if p[0] in eligible]}
                            for c in index["concepts"]]
        subset["outline_token_pages"]={k:[p for p in v if p[0] in eligible] for k,v in index.get("outline_token_pages",{}).items()}
        for name in ("atlas_header_ocr","visual_ocr"):
            if name in index:
                subset[name]={**index[name],"concepts":[{**c,"pages":[p for p in c["pages"] if p[0] in eligible]}
                                                        for c in index[name]["concepts"]]}
        subset["visual_checks"]=[x for x in index.get("visual_checks",[]) if x["source_key"] in eligible]
        result=lookup(subset,query,limit=12)
        hints=result["references"]+result["auxiliary_hints"]
        def rank(ref):
            s=known[ref["source_id"]]
            family=domains.get(s["source_id"],{}).get("family",s["sha256"])
            return (ref.get("likely_references",False),-len(ref.get("matches",{})),
                    family in used_families,s["sha256"] in used_hashes)
        selected=[]
        for ref in sorted(hints,key=rank):
            s=known[ref["source_id"]]
            family=domains.get(s["source_id"],{}).get("family",s["sha256"])
            if any(x["family"]==family for x in selected):
                continue
            selected.append({"family":family,"source_id":s["source_id"],"title":s["title"],
                             "url":s["url"],"sha256":s["sha256"],"physical_page":ref["physical_page"],
                             "kind":ref.get("kind","TEXT_TERM"),"matches":ref.get("matches",{}),
                             "region":ref.get("region"),"status":"OPEN_AND_VERIFY"})
            used_hashes.add(s["sha256"]);used_families.add(family)
            if len(selected)==2:break
        sources.append({"role":role,"query":query,"domains":sorted(prefer),"candidates":selected,
                        "status":"OPEN_ORIGINALS" if selected else "SOURCE_GAP_EXPAND_QUERY"})
    return {"schema":"H90/3-lesson-plan-1","goal":goal,"lenses":sources,
            "distinct_source_families":len(used_families),
            "instruction":"Read original passages/images. State each source contribution and bridge. Candidate matches cannot establish relationships. Explain, elicit retrieval, correct, test transfer, schedule later review; do not grade before learner answers."}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("index");p.add_argument("request");p.add_argument("domains")
    p.add_argument("--out",required=True)
    a=p.parse_args()
    index=load(a.index)
    domains=index.get("source_domains",{}) if a.domains=="embedded" else load(a.domains)
    private_save(a.out,lesson_plan(index,load(a.request),domains))
    print("CANDIDATE_LESSON_PLAN_SAVED")


if __name__=="__main__":
    main()
