"""Inspect sparse OCR label candidates without storing book text in the index."""
from collections import defaultdict
from .store import normalize


def label_regions(words, width, height, terms, *, min_confidence=65):
    """Input words in displayed reading order, pixel xyxy. No matching across OCR blocks."""
    if min(width,height)<=0 or not 0<=min_confidence<=100:
        raise ValueError("Invalid dimensions or confidence threshold.")
    first=defaultdict(list)
    for n,aliases in enumerate(terms):
        for phrase in {normalize(a) for a in aliases}:
            if phrase:
                first[phrase.split()[0]].append((n,phrase.split()))
    tokens=[]
    for w in words:
        x,y,r,b=w["bbox_px"]
        if not (0<=x<r<=width and 0<=y<b<=height and 0<=w["confidence"]<=100):
            raise ValueError("Invalid OCR region.")
        for token in normalize(w["text"]).split():
            tokens.append((token,w.get("block",0),w["confidence"],x,y,r,b))
    results=defaultdict(list)
    for i,(token,block,*_) in enumerate(tokens):
        seen=set()
        for n,alias in sorted(first[token],key=lambda x:-len(x[1])):
            group=tokens[i:i+len(alias)]
            if n in seen or [x[0] for x in group]!=alias or any(x[1]!=block for x in group):
                continue
            score=min(x[2] for x in group)
            if score<min_confidence:
                continue
            box=[min(x[3] for x in group)/width,min(x[4] for x in group)/height,
                 max(x[5] for x in group)/width,max(x[6] for x in group)/height]
            results[n].append([int(score),*[round(v,5) for v in box]])
            seen.add(n)
    return {n:[len(boxes),*max(boxes)] for n,boxes in results.items()}


def search_visual(index, query, limit):
    """Prefer manually inspected regions. Always reopen the current original."""
    text=" "+normalize(query)+" "
    found=defaultdict(dict)
    for group in index.get("visual_ocr",{}).get("concepts",[]):
        labels=[normalize(a) for a in group["aliases"] if normalize(a)]
        if not any(" "+term+" " in text for term in labels):
            continue
        for doc,page,count,score,*box in group["pages"]:
            found[doc,page][labels[0]]=(count,score,box)
    reviewed={}
    for item in index.get("visual_checks",[]):
        if any(" "+normalize(t)+" " in text for t in item["aliases"]):
            reviewed[item["source_key"],item["page"]]=item
    def priority(pair):
        matches=found.get(pair,{})
        return (pair not in reviewed,-len(matches),-sum(min(5,h[0]) for h in matches.values()),
                -sum(h[1] for h in matches.values()),pair)
    out=[]
    for doc,page in sorted(found.keys() | reviewed.keys(),key=priority):
        source=index["sources"][doc]
        check=reviewed.get((doc,page))
        d={"kind":"VISUAL_CHECK" if check else "OCR_LABEL",
           "source_id":source["source_id"],"sha256":source["sha256"],"url":source["url"],
           "title":source["title"],"physical_page":page,"instruction":"Reopen the full image before interpreting a label."}
        if check:
            d.update(region=check["region"],focus=check["focus"])
        d["labels"]=[{"term":name,"count":n,"ocr_confidence":score,"label_region":bbox}
                     for name,(n,score,bbox) in sorted(found.get((doc,page),{}).items())]
        out.append(d)
        if len(out)>=limit:
            break
    return out
