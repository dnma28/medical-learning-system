"""Independent gold relevance evaluation; never counts candidate retrieval as truth."""
from __future__ import annotations

import math


def evaluate(store, cases, k=5, *, strategy="balanced", terms=None):
    """Score gold source/block IDs and explicit no-evidence cases independently.

    Recall is for coverage, precision@k penalizes empty/unhelpful ranks, returned
    precision measures answer-set selectivity, MRR and nDCG measure early ranking.
    Metrics are retrieval outcomes only, not medical accuracy or learner mastery.
    """
    if not isinstance(cases,list) or not 1<=len(cases)<=500 or type(k) is not int or not 1<=k<=30:
        raise ValueError("Select 1-500 evaluated cases and k=1-30.")
    if strategy not in ("balanced","legacy"):
        raise ValueError("Gold evaluation supports balanced or legacy; hybrid requires fixed operator vectors.")
    seen=set(); rows=[]; recalls=[]; precisions=[]; selective=[]; mrrs=[]; ndcgs=[]; gap_count=0; gap_pass=0
    for item in cases:
        if not isinstance(item,dict):
            raise ValueError("Gold case must be an object.")
        cid=item["id"]
        if not isinstance(cid,str) or not cid or cid in seen:
            raise ValueError("Gold case IDs must be distinct.")
        seen.add(cid)
        expected=item.get("expected_ids",[])
        gap=item.get("expect_gap",False)
        target=item.get("target","source_id")
        if (target not in ("source_id","id") or type(gap) is not bool or not isinstance(expected,list)
            or any(not isinstance(eid,str) or not eid for eid in expected)
            or len(set(expected))!=len(expected) or gap==bool(expected)):
            raise ValueError("Gold case needs expected IDs OR explicit gap, with target id/source_id.")
        if not isinstance(item.get("scope"),list) or not item["scope"]:
            raise ValueError("Gold evaluation requires explicit scope.")
        if not gap:
            for eid in expected:
                if target=="id":
                    evidence=store.evidence(eid)
                    if not evidence["active"] or evidence["source_id"] not in item["scope"]:
                        raise ValueError("Gold evidence stale or outside evaluation scope.")
                elif eid not in item["scope"] or not store.one("SELECT id FROM sources WHERE id=?",(eid,)):
                    raise ValueError("Gold source unknown or outside evaluation scope.")
        found=store.search(item["query"],item["scope"],limit=k,strategy=strategy,terms=terms)
        ranked=[r[target] for r in found]
        # At source level, repeated passages from one source do not add relevant
        # hits; they still occupy result ranks and reduce selectivity at fixed k.
        seen_hit=set(); relevance=[]
        for eid in ranked:
            hit=eid in expected and eid not in seen_hit
            relevance.append(int(hit))
            if hit:
                seen_hit.add(eid)
        if gap:
            gap_count+=1; passed=not ranked; gap_pass+=int(passed)
            recall=precision=returned_precision=mrr=ndcg=None
        else:
            recall=sum(relevance)/len(expected)
            precision=sum(relevance)/k
            returned_precision=sum(relevance)/len(ranked) if ranked else 0.0
            mrr=next((1/(i+1) for i,x in enumerate(relevance) if x),0.0)
            dcg=sum(x/math.log2(i+2) for i,x in enumerate(relevance))
            ideal=sum(1/math.log2(i+2) for i in range(min(k,len(expected))))
            ndcg=dcg/ideal
            recalls.append(recall); precisions.append(precision); selective.append(returned_precision); mrrs.append(mrr); ndcgs.append(ndcg)
            passed=recall==1
        rows.append({"id":cid,"target":target,"expected_ids":expected,"returned_ids":list(dict.fromkeys(ranked)),
                     "ranked_ids":ranked,"recall":recall,"precision_at_k":precision,"returned_precision":returned_precision,
                     "mrr":mrr,"ndcg":ndcg,"passed":passed,
                     "unexpected_ids":list(dict.fromkeys(x for x in ranked if x not in expected)),
                     "missed_ids":[x for x in expected if x not in ranked]})
    mean=lambda x:sum(x)/len(x) if x else None
    return {"k":k,"strategy":strategy,"relevance_cases":len(recalls),"mean_recall":mean(recalls),
            "mean_precision_at_k":mean(precisions),"mean_returned_precision":mean(selective),
            "mean_reciprocal_rank":mean(mrrs),"mean_ndcg":mean(ndcgs),
            "gap_cases":gap_count,"gap_passed":gap_pass,"results":rows,
            "qualification":"Gold labels require independent original-source review; these scores evaluate retrieval only, not medical correctness or mastery."}


def compare(store,cases,k=5,*,shared_terms=None):
    """Run the frozen alpha baseline and candidate reranker with identical cases.

    Pass shared_terms to compare rankings while holding the alias lexicon fixed;
    otherwise compare the original baseline lexicon against the upgraded one.
    """
    old=evaluate(store,cases,k,strategy="legacy",terms=shared_terms)
    new=evaluate(store,cases,k,strategy="balanced",terms=shared_terms)
    metrics=("mean_recall","mean_precision_at_k","mean_returned_precision","mean_reciprocal_rank","mean_ndcg","gap_passed")
    return {"baseline":old,"balanced":new,"shared_lexicon":shared_terms is not None,
            "delta":{m:(new[m]-old[m] if new[m] is not None else None) for m in metrics},
            "changed_cases":[{"id":a["id"],"baseline_ranked_ids":a["ranked_ids"],"balanced_ranked_ids":b["ranked_ids"],
                              "baseline_recall":a["recall"],"balanced_recall":b["recall"],
                              "baseline_ndcg":a["ndcg"],"balanced_ndcg":b["ndcg"],
                              "baseline_passed":a["passed"],"balanced_passed":b["passed"]}
                for a,b in zip(old["results"],new["results"]) if a["ranked_ids"]!=b["ranked_ids"]]}
