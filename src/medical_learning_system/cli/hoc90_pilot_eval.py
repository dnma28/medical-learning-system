"""Run the optional Y19 text experiment locally. Never emit passages or learner data."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..hoc90.source_context import SourceContextUnavailable
from ..retrieval.benchmark import (
    BenchmarkHit,
    BenchmarkQuery,
    RetrievalResponse,
    run_benchmark,
    score_query,
    summarize_run,
)
from ..retrieval.evaluation_gate import GroundedEvidence, KeywordBaselineRetriever, _tokens
from .hoc90_direct import read_pdf_window

VERSION = "hoc90_y19_v1"
SUITE = Path("benchmarks") / f"{VERSION}.jsonl"
SUITE_SHA256 = "247866a105c9799175f47de1508aa90348049d3cb2f8590b9b31de9e8fbc63a3"
# Ordered Direct IDs bind the PDF fingerprint, page, position, type and normalized text.
WINDOW = "8e7dc224240eb44c64381acf9900e9f9382e51da044a96efc39f8f6fb5f58b7d"

# Scope is the chapter vocabulary. No query IDs, evidence IDs, answers or page boosts.
ALIASES = {
    "cầu thận": "glomerular",
    "mao mạch": "capillary capillaries",
    "dịch lọc": "filtrate ultrafiltrate filtered fluid",
    "hàng rào lọc": "filtration barrier",
    "nội mô": "endothelial endothelium",
    "màng đáy": "basement membrane",
    "chân giả": "foot processes",
    "khe lọc": "filtration slits",
    "lỗ": "pores",
    "tế bào máu": "blood cells",
    "điện tích": "charge charges",
    "điện tích âm": "negative charges",
    "bán kính": "radius",
    "kích thước": "size",
    "chất tan": "solutes",
    "nhỏ": "small",
    "lớn": "large",
    "huyết tương": "plasma",
    "lưu lượng máu thận": "renal blood flow RBF",
    "lưu lượng huyết tương thận": "renal plasma flow RPF",
    "mức lọc cầu thận": "glomerular filtration rate GFR",
    "tiểu động mạch đến": "afferent arteriole",
    "tiểu động mạch đi": "efferent arteriole",
    "co mạch": "constriction",
    "niệu quản": "ureter",
    "áp suất thủy tĩnh": "hydrostatic pressure",
    "áp suất keo": "oncotic pressure",
    "áp suất siêu lọc thuần": "net ultrafiltration pressure",
    "tính thấm nước": "water permeability",
    "diện tích": "surface area",
    "cân bằng lọc": "filtration equilibrium",
    "phân suất lọc": "filtration fraction",
    "chất chỉ thị": "marker",
    "độ thanh thải": "clearance",
    "nồng độ": "concentration",
    "tải lọc": "filtered load",
    "tốc độ bài xuất": "excretion rate",
    "tái hấp thu": "reabsorption reabsorbed",
    "bài tiết": "secretion secreted",
    "mao mạch quanh ống": "peritubular capillary",
    "ống lượn gần": "proximal convoluted tubule",
    "dịch ống": "tubular fluid",
}
_TERMS = re.compile(
    r"\b(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")\b"
)


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def expand(query: str) -> str:
    terms = dict.fromkeys(_TERMS.findall(normalized(query)))
    return " ".join([query, *(ALIASES[term] for term in terms)])


class BilingualCandidate(KeywordBaselineRetriever):
    name = "y19-vi-en"

    def retrieve(self, query: str, k: int):
        return super().retrieve(expand(query), k)


class BilingualBM25:
    """Reduce the bias toward short figure labels on this small mixed-length window."""

    name = "y19-vi-en-bm25"

    def __init__(self, corpus: list[GroundedEvidence]):
        if not corpus:
            raise ValueError("empty corpus")
        self.corpus = corpus
        self.docs = [Counter(_tokens(item.text)) for item in corpus]
        frequency = Counter(term for doc in self.docs for term in doc)
        self.idf = {
            t: math.log1p((len(corpus) - n + 0.5) / (n + 0.5)) for t, n in frequency.items()
        }
        mean = sum(d.total() for d in self.docs) / len(corpus)
        if not mean:
            raise ValueError("no usable tokens")
        # k1=0.7, b=0.55 selected on dev. Keep holdout out of tuning.
        self.norms = [0.7 * (0.45 + 0.55 * d.total() / mean) for d in self.docs]

    def retrieve(self, query: str, k: int) -> RetrievalResponse:
        terms = sorted(set(_tokens(expand(query))))
        scored = []
        for item, doc, norm in zip(self.corpus, self.docs, self.norms):
            score = sum(self.idf[t] * doc[t] * 1.7 / (doc[t] + norm) for t in terms if t in doc)
            if score:
                scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], pair[1].evidence_id))
        return RetrievalResponse(
            hits=[
                BenchmarkHit(evidence_id=item.evidence_id, source_id=item.source_id, score=score)
                for score, item in scored[:k]
            ]
        )


class Probe(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(pattern=r"^[DHM][0-9]{2}$")
    split: Literal["dev", "holdout"]
    question: str = Field(pattern=r"\S")
    pdf_page: int | None = Field(default=None, ge=265, le=273)
    block: int | None = Field(default=None, ge=0)
    evidence_id: str | None = Field(default=None, pattern=r"^ev-[0-9a-f]{24}$")
    manual_check: str | None = Field(default=None, pattern=r"\S")


def load_probes(path: Path) -> list[Probe]:
    raw = path.read_text(encoding="utf-8")
    probes = [Probe.model_validate_json(line) for line in raw.splitlines() if line.strip()]
    for values in (
        [p.id for p in probes],
        [normalized(p.question) for p in probes],
        [p.evidence_id for p in probes if p.evidence_id],
    ):
        if len(values) != len(set(values)):
            raise ValueError("duplicate ID, prompt or evidence target")
    for p in probes:
        locator = (p.pdf_page, p.block, p.evidence_id)
        if p.manual_check:
            if not p.id.startswith("M") or any(item is not None for item in locator):
                raise ValueError("manual probes cannot be scored")
        elif None in locator or not p.id.startswith("D" if p.split == "dev" else "H"):
            raise ValueError("incomplete anchor or incorrect split")
    if hashlib.sha256(raw.encode()).hexdigest() != SUITE_SHA256:
        raise ValueError("benchmark changed, version it before scoring")
    return probes


def evaluate(probes: list[Probe], blocks: list[dict], split: str) -> dict:
    anchors = {(b["pdf_page"], b["block_index"]): b["evidence_id"] for b in blocks}
    ids = [b["evidence_id"] for b in blocks]
    if len(anchors) != len(ids) or len(set(ids)) != len(ids):
        raise ValueError("ambiguous window")
    if not ids or hashlib.sha256("\n".join(ids).encode()).hexdigest() != WINDOW:
        raise ValueError("different Direct window")
    queries = []
    pending = []
    for p in probes:
        if p.manual_check:
            if p.split == split:
                pending.append(p.id)
            continue
        if not p.evidence_id or anchors.get((p.pdf_page, p.block)) != p.evidence_id:
            raise ValueError("missing or changed locator")
        if p.split == split:
            queries.append(
                BenchmarkQuery(
                    query_id=p.id,
                    query_text=p.question,
                    language="vi",
                    relevant_evidence={p.evidence_id: 1},
                )
            )
    if not queries:
        raise ValueError("empty split")
    corpus = [
        GroundedEvidence(
            evidence_id=b["evidence_id"],
            source_id=b["source_id"],
            text=b["text"],
            structure_node_ids=set(),
        )
        for b in blocks
    ]
    scores = {}
    for retriever in (
        KeywordBaselineRetriever(corpus),
        BilingualCandidate(corpus),
        BilingualBM25(corpus),
    ):
        runs = run_benchmark(queries, retriever, k=5)
        summary = summarize_run(queries, runs)
        misses = [
            q.query_id for q, r in zip(queries, runs) if not score_query(q, r).evidence_recall_at_k
        ]
        scores[retriever.name] = {
            "hits": len(queries) - len(misses),
            "misses": misses,
            "empty": [r.query_id for r in runs if not r.hits],
            "recall_at_5": summary.evidence_recall_at_k,
            "mrr_at_5": summary.evidence_mrr_at_k,
            "p95_ms": summary.p95_latency_ms,
            "estimated_api_usd": summary.total_estimated_cost_usd,
        }
    baseline, candidate = scores[KeywordBaselineRetriever.name], scores[BilingualBM25.name]
    return {
        "suite": VERSION,
        "split": split,
        "status": "CANDIDATE_ONLY",
        "blocks": len(blocks),
        "scored": len(queries),
        "manual_pending": pending,
        "scores": scores,
        "regressions": sorted(set(candidate["misses"]) - set(baseline["misses"])),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    args = parser.parse_args(argv)
    try:
        if not re.fullmatch("[0-9a-f]{64}", args.expected_sha256):
            raise ValueError("invalid fingerprint")
        probes = load_probes(SUITE)
        window = read_pdf_window(args.pdf, 265, 273, expected_sha256=args.expected_sha256)
        if any(
            b["parser"] != "pymupdf-native" or b["parser_version"] != "1.26.6"
            for b in window["evidence"]
        ):
            raise ValueError("parser version changed")
        print(json.dumps(evaluate(probes, window["evidence"], args.split), indent=2))
        return 0
    except SourceContextUnavailable as exc:
        status = exc.code.value
    except (OSError, ImportError, RuntimeError):
        status = "SOURCE_GAP"
    except (ValueError, KeyError):
        status = "REVIEW_REQUIRED"
    print(json.dumps({"status": status}), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
