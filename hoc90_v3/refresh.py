"""Incremental offline refresh for a private single-folder PDF navigation index."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re

from .navigation import SCHEMA, Lexicon, index_pdf, assemble
from .__main__ import load, private_save


def plan(previous, manifest):
    roots = manifest["roots"]
    if (previous["schema"] != SCHEMA or len(roots)!=1 or roots[0].get("complete") is not True
            or not previous["root"] or previous["root"]!=roots[0]["id"]):
        raise ValueError("Refresh requires a complete inventory of the same explicit folder.")
    lex = Lexicon()
    if (lex.version!=previous["lexicon_hash"] or
            lex.terms!=[g["aliases"] for g in previous["concepts"]]):
        raise ValueError("Lexicon changed. Rebuild the page index.")
    current = {}
    for item in manifest["items"]:
        fid = item["id"]
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,200}",fid) or fid in current
                or previous["root"] not in (item.get("parent_ids") or [])
                or item.get("trashed") or item.get("mime_type")!="application/pdf"):
            raise ValueError("Unexpected, duplicate or out-of-scope entry. Select direct PDFs only.")
        current[fid]=item
    known={s["source_id"]:s for s in previous["sources"]}
    old_missing={s["id"]:s for s in previous.get("unavailable_files",[])}
    order=list(known)+list(old_missing)
    if len(set(order))!=len(previous["sources"])+len(previous.get("unavailable_files",[])):
        raise ValueError("Conflicting previous identities.")
    result={"reuse":[], "fetch":[], "blocked":[], "removed":sorted(set(order)-current.keys())}
    for fid in [x for x in order if x in current]+sorted(current.keys()-set(order)):
        item=current[fid]
        prior=known.get(fid)
        if (item.get("can_download") is False or not item.get("modified_time") or
                not re.fullmatch(r"[0-9a-f]{64}",item.get("sha256_checksum") or "")):
            result["blocked"].append(fid)
        elif (prior and prior["sha256"]==item["sha256_checksum"] and
                prior["modified_time"]==item["modified_time"]):
            result["reuse"].append(fid)
        else:
            result["fetch"].append(fid)
    return result


def refresh(previous,manifest,folder,*,as_of):
    """Drop old postings before reattaching only fresh, verified, scoped records."""
    changes=plan(previous,manifest)
    current={f["id"]:f for f in manifest["items"]}
    lex=Lexicon()
    old=previous["sources"]
    allowed=set(changes["reuse"])
    keys={i for i,s in enumerate(old) if s["source_id"] in allowed}
    records={}
    codes={s["source_id"]:s.get("study_code",f"D{i+1:02d}") for i,s in enumerate(old)}
    for i,s in enumerate(previous.get("unavailable_files",[])):
        codes[s["id"]]=s.get("study_code",f"D{len(old)+i+1:02d}")
    serial=max(previous.get("last_code",0),max([int(code[1:]) for code in codes.values()]+[0]))
    for i in sorted(keys):
        s=old[i]
        fid=s["source_id"]
        records[fid]={**s,"schema":SCHEMA,"root":previous["root"],"title":current[fid]["title"],
                      "lexicon_hash":lex.version,"hits":defaultdict(dict),"outline_tokens":defaultdict(list)}
    for n,g in enumerate(previous["concepts"]):
        for i,p,k in g["pages"]:
            if i in keys:
                records[old[i]["source_id"]]["hits"][str(p)][str(n)]=k
    for word,hits in previous.get("outline_token_pages",{}).items():
        for i,p in hits:
            if i in keys:
                records[old[i]["source_id"]]["outline_tokens"][str(p)].append(word)
    for fid in changes["fetch"]:
        path=Path(folder)/(fid+".pdf")
        meta=path.with_suffix(".pdf.meta")
        if path.is_symlink() or meta.is_symlink():
            raise ValueError("Symlinks are not original files.")
        if path.is_file() and meta.is_file():
            records[fid]=index_pdf(path,current[fid],load(meta),previous["root"],lex)
    for fid in sorted(current.keys()-codes.keys()):
        serial+=1
        codes[fid]=f"D{serial:02d}"
    ordered=sorted(current.values(),key=lambda x:int(codes[x["id"]][1:]))
    if records:
        out=assemble({**manifest,"items":ordered},list(records.values()),allow_partial=True)
    else:
        out={"schema":SCHEMA,"root":previous["root"],"lexicon_hash":lex.version,
             "coverage":"NO_READABLE_FILES","scope_total_files":len(current),
             "sources":[],"concepts":[{"aliases":g,"pages":[]} for g in lex.terms],
             "status":"NO_CANDIDATES","unavailable_files":[{k:m.get(k) for k in
                 ("id","title","display_url","size","sha256_checksum","modified_time")} for m in ordered]}
    out["last_code"]=serial
    out["snapshot_local_date"]=date.fromisoformat(as_of).isoformat()
    new={}
    for s in out["sources"]:
        s["study_code"]=codes[s["source_id"]]
        new[s["source_id"]]=s["key"]
    for s in out["unavailable_files"]:
        s["study_code"]=codes[s["id"]]
        s["reason"]="PERMISSION_OR_IDENTITY_GAP" if s["id"] in changes["blocked"] else "NEEDS_ORIGINAL"
    mapping={i:new[old[i]["source_id"]] for i in keys}
    out["source_domains"]={fid:record for fid,record in previous.get("source_domains",{}).items()
                           if fid in allowed}
    out["query_synonyms"]=previous.get("query_synonyms",{})
    out["visual_snapshot_local_date"]=previous.get("visual_snapshot_local_date")
    out["reference_page_rule"]=previous.get("reference_page_rule")
    out["metadata_rechecked_local_date"]=out["snapshot_local_date"]
    for name in ("atlas_header_ocr","visual_ocr"):
        if name not in previous:
            continue
        data=previous[name]
        refreshed={k:data[k] for k in ("method","status","geometry") if k in data}
        refreshed["stats"]={str(mapping[int(i)]):v for i,v in data.get("stats",{}).items() if int(i) in keys}
        refreshed["concepts"]=[]
        for concept in data["concepts"]:
            pages=[[mapping[i],*v] for i,*v in concept["pages"] if i in keys]
            if pages:
                refreshed["concepts"].append({"aliases":concept["aliases"],"pages":pages})
        out[name]=refreshed
    for name in ("source_maps","visual_checks"):
        out[name]=[{**r,"source_key":mapping[r["source_key"]]} for r in previous.get(name,[])
                   if r["source_key"] in keys]
    return out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("manifest")
    parser.add_argument("--out",required=True)
    parser.add_argument("--originals",type=Path)
    parser.add_argument("--as-of")
    args=parser.parse_args()
    previous,manifest=load(args.previous),load(args.manifest)
    if args.originals is None:
        result=plan(previous,manifest)
        summary={k:len(v) for k,v in result.items()}
    else:
        if not args.as_of or not args.originals.is_dir() or args.originals.is_symlink():
            parser.error("Supply an existing private folder and --as-of YYYY-MM-DD.")
        result=refresh(previous,manifest,args.originals,as_of=args.as_of)
        summary={"coverage":result["coverage"],"scanned":len(result["sources"]),
                 "missing":len(result["unavailable_files"])}
    private_save(args.out,result)
    print(json.dumps(summary))


if __name__=="__main__":
    main()
