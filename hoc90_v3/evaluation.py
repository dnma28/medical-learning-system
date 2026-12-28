"""Independent gold relevance evaluation; never counts candidate retrieval as truth."""
from __future__ import annotations

def evaluate(store, cases, k=5):
    if not isinstance(cases,list) or not 1<=len(cases)<=500 or type(k) is not int or not 1<=k<=30:
        raise ValueError("Select 1-500 evaluated cases and k=1-30.")
    seen=set(); rows=[]; recalls=[]; gap_count=0; gap_pass=0
    for item in cases:
        cid=item["id"]
        if not isinstance(cid,str) or not cid or cid in seen:
            raise ValueError("Gold case IDs must be distinct.")
        seen.add(cid)
        expected=item.get("expected_ids",[])
        gap=item.get("expect_gap",False)
        target=item.get("target","source_id")
        if (target not in ("source_id","id") or type(gap) is not bool or not isinstance(expected,list)
            or len(set(expected))!=len(expected) or gap==bool(expected)):
            raise ValueError("Gold case needs expected IDs OR explicit gap, with target id/source_id.")
        if not gap:
            for eid in expected:
                if target=="id":
                    if not store.evidence(eid)["active"] or store.evidence(eid)["source_id"] not in item["scope"]:
                        raise ValueError("Gold evidence stale or outside evaluation scope.")
                elif eid not in item["scope"] or not store.one("SELECT id FROM sources WHERE id=?",(eid,)):
                    raise ValueError("Gold source unknown or outside evaluation scope.")
        found=store.search(item["query"],item["scope"],limit=k)
        got={r[target] for r in found}
        if gap:
            gap_count+=1; passed=not got; gap_pass+=int(passed)
            recall=None
        else:
            recall=len(got&set(expected))/len(expected)
            recalls.append(recall); passed=recall==1
        rows.append({"id":cid,"target":target,"expected_ids":expected,"returned_ids":sorted(got),
                     "recall":recall,"passed":passed})
    return {"k":k,"relevance_cases":len(recalls),"mean_recall":sum(recalls)/len(recalls) if recalls else None,
            "gap_cases":gap_count,"gap_passed":gap_pass,"results":rows,
            "qualification":"Gold labels require independent original-source review; this score is retrieval, not medical correctness or mastery."}
