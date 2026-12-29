"""Bounded, source-scoped candidate retrieval; never a medical validity decision.

Inspired by hybrid retrieval and provenance approaches, implemented here without
external services or third-party dependencies. An optional vector index accepts
operator-computed local embeddings only; it does not compute embeddings or send
source text to a model.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import heapq
import json
import math
from pathlib import Path
import unicodedata

from .store import normalize, nonempty

STOP = frozenset("la gi co cua va tai sao nhu the nao trong khi voi mot cac den tu hay cho biet ve de duoc nay do xin giai thich what why how when the a of to and is in or not for on about explain please does do it this that with".split())
# Generic query scaffolding is still searchable if it is the only content.
CUE = frozenset("mechanism mechanisms role function functions process definition example relationship comparison co che vai tro chuc nang qua trinh dinh nghia vi du quan he so sanh".split())
MAX_UNITS = 32
MAX_CLAUSES = 80
MAX_VECTOR_ROWS = 40_000
MAX_VECTOR_VALUES = 4_000_000


def load_terms(legacy=False):
    return json.loads(Path(__file__).with_name("terms_legacy.json" if legacy else "terms.json").read_text(encoding="utf-8"))


def _whole(text, phrase):
    return f" {phrase} " in f" {text} "


def _groups(terms):
    if not isinstance(terms, list) or len(terms) > 5000:
        raise ValueError("Provide a bounded list of bilingual alias groups.")
    groups = []
    for group in terms:
        if not isinstance(group, list) or not 1 <= len(group) <= 24:
            raise ValueError("Each term group must have 1-24 aliases.")
        aliases = tuple(dict.fromkeys(normalize(nonempty(a, "alias", 150)) for a in group))
        if not all(aliases):
            raise ValueError("Empty normalized alias.")
        groups.append(aliases)
    return groups


@dataclass(frozen=True)
class Unit:
    label: str
    aliases: tuple[str, ...]
    literals: tuple[str, ...]
    weight: float
    controlled: bool


@dataclass(frozen=True)
class QueryPlan:
    normalized: str
    units: tuple[Unit, ...]
    clauses: tuple[str, ...]
    literal_clauses: tuple[str, ...]
    truncated: bool


def query_plan(query, terms=None):
    """Longest non-overlapping controlled aliases, then remaining content words.

    E.g., 'áp suất thủy tĩnh' is expanded as one concept, not three unrelated ORs.
    Nested aliases are not recursively expanded. Every alias is a literal token or
    phrase; no user-provided FTS query syntax reaches SQLite.
    """
    normalized = normalize(nonempty(query, "query", 2000))
    tokens = normalized.split()
    groups = _groups(load_terms() if terms is None else terms)
    alias_map = {}
    longest = 0
    for ix, group in enumerate(groups):
        for alias in group:
            seq = tuple(alias.split())
            alias_map.setdefault(seq, []).append(ix)
            longest = max(longest, len(seq))
    # A query synonym can route to an existing lexicon without changing the
    # occurrence counts of pages already indexed under that lexicon.
    shortcut = ("tan", "so", "tim")
    if shortcut not in alias_map and ("heart","rate") in alias_map:
        alias_map[shortcut] = alias_map[("heart","rate")]
        longest = max(longest, len(shortcut))
    units: list[Unit] = []
    selected = {}
    i = 0
    while i < len(tokens):
        hit = None
        for width in range(min(longest, len(tokens)-i), 0, -1):
            seq = tuple(tokens[i:i+width])
            ids = alias_map.get(seq)
            if ids:
                hit = (width, seq, ids)
                break
        if hit:
            width, seq, ids = hit
            literal = " ".join(seq)
            # A genuinely ambiguous spelling maps to several groups. Use the union
            # only as one unit rather than asserting one entity is the correct one.
            key = tuple(ids)
            alternatives = tuple(dict.fromkeys(a for ix in ids for a in groups[ix]))
            if literal not in alternatives:
                alternatives = (literal, *alternatives)
            if key in selected:
                pos = selected[key]
                old = units[pos]
                units[pos] = Unit(old.label, old.aliases,
                                  tuple(dict.fromkeys((*old.literals, literal))), old.weight, True)
            else:
                selected[key] = len(units)
                # A multiword controlled phrase is one stronger conceptual anchor.
                units.append(Unit(groups[ids[0]][0], alternatives, (literal,),
                                  2.0 + .25 * min(width-1, 4), True))
            i += width
            continue
        word = tokens[i]
        if word not in STOP and (len(word) > 1 or word.isdigit()):
            key = ("word", word)
            if key not in selected:
                selected[key] = len(units)
                units.append(Unit(word, (word,), (word,), .35 if word in CUE else 1.0, False))
        i += 1
    # Keep a known biomedical anchor before generic language when bounded. Retain
    # query order among equal weights so behavior is deterministic.
    limited = sorted(enumerate(units), key=lambda p: (-p[1].weight, p[0]))[:MAX_UNITS]
    truncated = len(limited) != len(units)
    units = [u for _, u in sorted(limited)]
    clauses = list(dict.fromkeys(a for u in units for a in u.literals))
    literal = tuple(clauses[:MAX_CLAUSES])
    for u in units:
        clauses.extend(a for a in u.aliases if a not in clauses)
    truncated |= len(clauses) > MAX_CLAUSES
    return QueryPlan(normalized, tuple(units), tuple(clauses[:MAX_CLAUSES]), literal, truncated)


def _scope(scope, limit):
    if not isinstance(scope, list) or not scope or len(scope) > 2000:
        raise ValueError("Select explicit indexed source IDs.")
    if any(not isinstance(s, str) or not s or len(s) > 160 for s in scope):
        raise ValueError("Scope contains an invalid source ID.")
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError("limit must be 1-30")
    return list(dict.fromkeys(scope))


def _batches(seq, size=400):
    for i in range(0, len(seq), size):
        yield seq[i:i+size]


def _fts_rows(store, clauses, scope, budget):
    """Read candidate blocks, never trusting text syntax or expanding the scope."""
    if not clauses:
        return []
    match = " OR ".join('"' + a + '"' for a in clauses)
    rows = []
    # Avoid low SQLite host-parameter caps on some Python builds.
    for subset in _batches(scope):
        marks = ",".join("?" for _ in subset)
        rows.extend(store.all(f"""SELECT e.id,e.text,e.text_hash, e.revision_id,
          bm25(search_index) AS fts_rank,s.id AS source_id,s.origin,s.original_id,
          r.fingerprint,r.fingerprint_kind,r.title
          FROM search_index JOIN evidence e ON e.id=search_index.evidence_id
          JOIN revisions r ON r.id=e.revision_id JOIN sources s ON s.id=r.source_id
          WHERE search_index MATCH ? AND s.active_revision=r.id AND s.id IN ({marks})
          ORDER BY fts_rank,e.id LIMIT ?""", (match,*subset,budget)))
    # Candidate depth is bounded for the reranker. The globally calculated FTS IDF
    # helps initial selection, but we do not treat its raw rank as a confidence.
    return sorted(rows, key=lambda x: (x["fts_rank"],x["id"]))[:budget]


def _lexical_score(row, plan):
    text = normalize(row["text"])
    matched=[]
    direct=0.0
    covered=0.0
    total=sum(u.weight for u in plan.units) or 1.0
    for u in plan.units:
        actual = [a for a in u.aliases if _whole(text,a)]
        if not actual:
            continue
        exact = any(a in actual for a in u.literals)
        covered += u.weight
        if exact:
            direct += u.weight
        # Keep the exact matching aliases visible. Do not claim a biomedical entity
        # was disambiguated merely because a phrase or acronym matched.
        matched.append({"term":u.label,"aliases":actual[:4],"literal":exact,
                        "controlled":u.controlled,"weight":round(u.weight,3)})
    coverage=covered/total
    direct_fraction=direct/total
    # Complete coverage and exact phrase strength dominate; tiny bonus for a
    # verbatim query with multiple words, no title-only evidence retrieval.
    phrase = bool(len(plan.normalized.split()) > 1 and _whole(text,plan.normalized))
    # An exact translated concept should fit the same relevance band as the
    # literal phrase, so one translation cannot monopolize the first page.
    score= .94*coverage + .04*direct_fraction + (.02 if phrase else 0)
    # Short headings are useful for navigation, less so for teaching a mechanism.
    if len(text)<55 and len(plan.units)==1 and plan.units[0].controlled:
        score*=.92
    return score,coverage,matched


def _source_key(row):
    # Equal original bytes are redundant physical copies, not corroboration.
    if row["fingerprint_kind"] == "original_bytes" and row["fingerprint"]:
        return ("bytes",row["fingerprint"])
    return (row["origin"],row["original_id"])


def _content_key(text):
    # Only whitespace and canonical Unicode equivalence. No accent/case/medical
    # symbol folding here (Na+ and Na- must not be deduplicated).
    value = " ".join(unicodedata.normalize("NFC",text).split())
    return hashlib.sha256(value.encode()).hexdigest()


def _pick(ranked, limit):
    """Prefer near-equivalent distinct sources. Relevance always beats variety."""
    unique=[]
    seen={}
    for row in ranked:
        key=_content_key(row["text"])
        if key in seen:
            holder=seen[key]
            if len(holder["duplicate_refs"]) < 12:
                holder["duplicate_refs"].append({k:row[k] for k in
                    ("id","source_id","revision_id","text_hash")})
            continue
        row["duplicate_refs"]=[]
        seen[key]=row
        unique.append(row)
    selected=[]
    source_keys=set()
    while unique and len(selected)<limit:
        best=unique[0]
        if _source_key(best) in source_keys:
            # Reorder only within a 10% relevance band, not one slot for every
            # source (old behavior could push a very weak match ahead).
            idx=next((i for i,r in enumerate(unique)
                      if r["relevance"] >= .90*best["relevance"] and _source_key(r) not in source_keys),0)
        else:
            idx=0
        item=unique.pop(idx)
        selected.append(item)
        source_keys.add(_source_key(item))
    return selected


def _unit_vector(vector, dimension, name):
    if not isinstance(vector,(tuple,list)) or len(vector)!=dimension:
        raise ValueError(f"{name} has the wrong dimension.")
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in vector):
        raise ValueError(f"{name} must contain finite numeric values.")
    length = math.hypot(*vector)
    if length == 0 or not math.isfinite(length):
        raise ValueError(f"{name} must have a finite nonzero norm.")
    return tuple(float(x/length) for x in vector)


class LocalVectorIndex:
    """Small, explicit local vector adapter; no embedding model/network client.

    Packet: {model, dimension, entries:[{evidence_id,source_id,revision_id,
    text_hash,vector}]}. Model identity, evidence revision and text hash must match
    live metadata. Query vectors are produced by the same offline model and must
    not be fabricated by a chat model. This is exact cosine, not an ANN database.
    """
    def __init__(self, packet):
        if not isinstance(packet,dict):
            raise ValueError("Vector packet must be an object.")
        self.model=nonempty(packet.get("model"),"vector model",200)
        self.dimension=packet.get("dimension")
        entries=packet.get("entries")
        if type(self.dimension) is not int or not 1<=self.dimension<=4096:
            raise ValueError("Vector dimension must be 1-4096.")
        if not isinstance(entries,list) or not entries or len(entries)>MAX_VECTOR_ROWS or len(entries)*self.dimension>MAX_VECTOR_VALUES:
            raise ValueError("Vector packet exceeds bounded local capacity.")
        self.entries={}
        for entry in entries:
            if not isinstance(entry,dict):
                raise ValueError("Invalid vector entry.")
            eid=nonempty(entry.get("evidence_id"),"vector evidence ID",160)
            if eid in self.entries:
                raise ValueError("Duplicate vector evidence ID.")
            self.entries[eid]={"id":eid,"source_id":nonempty(entry.get("source_id"),"vector source",160),
                "revision_id":nonempty(entry.get("revision_id"),"vector revision",160),
                "text_hash":nonempty(entry.get("text_hash"),"vector text hash",100),
                "vector":_unit_vector(entry.get("vector"),self.dimension,"embedding")}

    def hits(self,store,query_vector,scope,budget,minimum=.35):
        if not isinstance(query_vector,dict) or query_vector.get("model")!=self.model:
            raise ValueError("Query vector model does not match the index.")
        vector=_unit_vector(query_vector.get("vector"),self.dimension,"query embedding")
        allowed=set(scope)
        eligible=[eid for eid,x in self.entries.items() if x["source_id"] in allowed]
        ranked=[]
        skipped=0
        for subset in _batches(eligible):
            marks=",".join("?" for _ in subset)
            # Only metadata is needed for eligibility; do not load every text
            # block or retain an unbounded vector-result list in memory.
            rows=store.all(f"""SELECT e.id,e.revision_id,e.text_hash,s.id AS source_id
                 FROM evidence e JOIN revisions r ON r.id=e.revision_id
                 JOIN sources s ON s.id=r.source_id
                 WHERE e.id IN ({marks}) AND s.active_revision=r.id""",tuple(subset))
            live={r["id"]:r for r in rows}
            for eid in subset:
                entry=self.entries[eid]
                row=live.get(eid)
                if (row is None or row["source_id"] not in allowed or
                        any(row[k]!=entry[k] for k in ("source_id","revision_id","text_hash"))):
                    skipped+=1
                    continue
                score=sum(a*b for a,b in zip(entry["vector"],vector))
                if score>=minimum:
                    ranked.append((score,eid))
        top=heapq.nsmallest(budget,ranked,key=lambda p:(-p[0],p[1]))
        # Fetch full text only for top eligible vector candidates, recheck source
        # freshness immediately. The caller checks again at final output.
        result=[]
        for score,eid in top:
            row=store.evidence(eid)
            entry=self.entries[eid]
            if not row["active"] or row["source_id"] not in allowed or any(
                    row[k]!=entry[k] for k in ("source_id","revision_id","text_hash")):
                skipped+=1
                continue
            result.append((score,row))
        return result,skipped



def balanced_search(store,query,scope,*,limit=8,terms=None,strategy="balanced",query_vector=None,vector_provider=None):
    scope=_scope(scope,limit)
    if strategy not in ("balanced","hybrid"):
        raise ValueError("Choose balanced or hybrid retrieval.")
    if strategy == "balanced" and (query_vector is not None or vector_provider is not None):
        raise ValueError("Vector input requires hybrid strategy.")
    plan=query_plan(query,terms)
    budget=max(100,limit*12)
    lexical={}
    # Original/expanded channels ensure long bilingual variants don't crowd out
    # all native phrase hits in the candidate pool. Reranker uses concept matches.
    for row in _fts_rows(store,plan.clauses,scope,budget):
        lexical[row["id"]]=row
    if plan.literal_clauses != plan.clauses:
        for row in _fts_rows(store,plan.literal_clauses,scope,budget):
            lexical.setdefault(row["id"],row)
    expanded_only=tuple(a for a in plan.clauses if a not in plan.literal_clauses)
    if expanded_only:
        for row in _fts_rows(store,expanded_only,scope,budget):
            lexical.setdefault(row["id"],row)
    ranked=[]
    for row in lexical.values():
        score,coverage,matched=_lexical_score(row,plan)
        if coverage <= 0:
            continue
        row.update(lexical_score=score,coverage=coverage,matches=matched,relevance=score,
                   vector_score=None,duplicate_refs=[])
        ranked.append(row)
    ranked.sort(key=lambda r:(-r["relevance"],r["fts_rank"],r["id"]))
    vector_status="NOT_REQUESTED"
    skipped=0
    if strategy=="hybrid":
        if query_vector is None and vector_provider is None:
            vector_status="UNAVAILABLE_LEXICAL_FALLBACK"
        elif query_vector is None or not isinstance(vector_provider,LocalVectorIndex):
            raise ValueError("Hybrid requires a matching local vector index and query vector.")
        else:
            hits,skipped=vector_provider.hits(store,query_vector,scope,budget)
            vector_status="LOCAL_COSINE" if hits else "NO_ELIGIBLE_VECTOR_HITS_LEXICAL_FALLBACK"
            # Rank fusion is only for relevance ranking. Vector scores cannot prove
            # correctness; stale/mismatched entries were already excluded above.
            current={r["id"]:r for r in ranked}
            lex_rank={r["id"]:i+1 for i,r in enumerate(ranked)}
            vector_rank={r["id"]:i+1 for i,(_,r) in enumerate(hits)}
            for cosine,row in hits:
                if row["id"] not in current:
                    score,coverage,matched=_lexical_score(row,plan)
                    row.update(lexical_score=score,coverage=coverage,matches=matched,
                               duplicate_refs=[],fts_rank=0)
                    current[row["id"]]=row
                current[row["id"]]["vector_score"]=cosine
            if hits:
                for eid,row in current.items():
                    # A weighted reciprocal-rank blend avoids comparing BM25
                    # values directly against cosine similarity. Lexical score
                    # remains explicit, as does vector participation.
                    rr_lex=1/(20+lex_rank[eid]) if eid in lex_rank else 0
                    rr_vec=1/(20+vector_rank[eid]) if eid in vector_rank else 0
                    row["relevance"]=(.6*rr_lex+.4*rr_vec)*21
                ranked=sorted(current.values(),key=lambda r:(-r["relevance"],r["id"]))
    output=[]
    for row in _pick(ranked,limit):
        item=store.evidence(row["id"])
        # Recheck after retrieval: another process may have changed the active
        # revision or replaced the scope while the query was being prepared.
        if not item["active"] or item["source_id"] not in scope:
            continue
        duplicates=[]
        for ref in row["duplicate_refs"]:
            other=store.evidence(ref["id"])
            if other["active"] and other["source_id"] in scope:
                duplicates.append({**ref,"locator":other["locator"],"title":other["title"],
                                   "version":other["version"],"review":other["review"]})
        item["rank"]=row["fts_rank"]
        item["retrieval"]={"strategy":strategy,"status":"CANDIDATE_ONLY",
            "relevance":round(row["relevance"],6),"lexical_coverage":round(row["coverage"],6),
            "score_not_confidence":True,"matches":row["matches"],"query_truncated":plan.truncated,
            "match_strength":("FULL_LEXICAL_QUERY_MATCH" if row["coverage"]>=.999 else
                "PARTIAL_LEXICAL_QUERY_MATCH" if row["coverage"]>0 else "VECTOR_ONLY_CANDIDATE"),
            "vector_status":vector_status,"vector_score":row.get("vector_score"),"vector_rows_skipped":skipped,
            "duplicate_refs":duplicates}
        output.append(item)
    return output


def cross_source_candidates(store,query,scope,*,limit=12,terms=None):
    """Suggest cross-source concept overlap; NO medical assertions, learner writes or
    graph promotion. Return original locators so GPT can inspect each support.
    """
    items=balanced_search(store,query,scope,limit=limit,terms=terms)
    groups=_groups(load_terms() if terms is None else terms)
    by_term={}
    for item in items:
        normalized=normalize(item["text"])
        physical=_source_key(item)
        for group in groups:
            found=[a for a in group if _whole(normalized,a)]
            if not found:
                continue
            refs=by_term.setdefault(group[0],{})
            if physical not in refs:
                refs[physical]={k:item[k] for k in ("id","source_id","revision_id","title","version","locator","review")}
                refs[physical]["matched_aliases"]=found[:4]
    links=[{"concept_hint":term,"status":"OVERLAP_CANDIDATE_NOT_A_RELATION",
             "references":list(refs.values())[:6]} for term,refs in by_term.items() if len(refs)>=2]
    links.sort(key=lambda r:(-len(r["references"]),r["concept_hint"]))
    return {"status":"CANDIDATES_ONLY" if items else "SOURCE_GAP","evidence":items,
            "overlap_candidates":links[:20],
            "instruction":"Shared terminology is not proof of agreement or causation. Verify each original locator, context, and claim before linking knowledge."}
