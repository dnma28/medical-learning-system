"""Find candidate passages for consecutive concepts in caller-selected local windows.

Inputs are private operator selections. Never build options or paths from document text.
Co-occurrence supplies neither a causal direction nor teaching or grading authority.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

from ..hoc90.source_context import SourceContextErrorCode, SourceContextUnavailable
from .hoc90_context import pinned_window
from .hoc90_pilot_eval import normalized


def _patterns(concepts):
    if not 2 <= len(concepts) <= 12:
        raise ValueError("Supply 2–12 concepts")
    groups = []
    used = set()
    for concept in concepts:
        aliases = {normalized(alias) for alias in concept.split("|")}
        if "" in aliases or len(concept) > 256 or aliases & used:
            raise ValueError("Use distinct nonempty concept aliases")
        used.update(aliases)
        terms = "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
        groups.append(re.compile(r"(?<!\w)(?:" + terms + r")(?!\w)"))
    return groups


def _separate(a, b):
    # The shorter term inside a longer term is not a second occurrence.
    return a and b and (a[0].end() <= b[-1].start() or b[0].end() <= a[-1].start())


def collect(concepts, windows):
    patterns = _patterns(concepts)
    if not 1 <= len(windows) <= 24:
        raise ValueError("Supply 1–24 windows")
    links = [{"pair": [a, b], "candidates": []} for a, b in zip(concepts, concepts[1:])]
    sources, ids, passages = {}, {}, []
    for source, revision, family, path, digest, first, last in windows:
        if any(not field.strip() or len(field) > 256 for field in (source, revision, family)):
            raise ValueError("Missing or oversized source metadata")
        binding = (revision, family, digest, Path(path).suffix.lower())
        if sources.setdefault(source, binding) != binding:
            raise SourceContextUnavailable(
                "Conflicting source", code=SourceContextErrorCode.REVIEW_REQUIRED
            )
        packet = pinned_window(Path(path), int(first), int(last), digest)
        for row in packet["evidence"]:
            text = row["text"]
            if text not in ids:
                clean = normalized(text)
                hits = [list(pattern.finditer(clean)) for pattern in patterns]
                pairs = [i for i in range(len(links)) if _separate(hits[i], hits[i + 1])]
                if not pairs:
                    continue
                ids[text] = len(passages)
                passages.append({"text": text, "origins": []})
                for i in pairs:
                    links[i]["candidates"].append(ids[text])
            origins = passages[ids[text]]["origins"]
            origin = {k: v for k, v in row.items() if k != "text"}
            origin.update(source=source, revision=revision, family=family, sha256=digest)
            if origin not in origins:
                origins.append(origin)
    for link in links:
        link["status"] = "REVIEW_REQUIRED" if link["candidates"] else "SOURCE_GAP"
    complete = all(link["candidates"] for link in links)
    return {"status": "EVIDENCE_CANDIDATES" if complete else "SOURCE_GAP",
            "links": links, "passages": passages}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concept", action="append", required=True, help="Term or vi|en aliases")
    parser.add_argument("--window", action="append", required=True, nargs=7,
                        metavar=("KEY", "REVISION", "FAMILY", "PATH", "SHA256", "FIRST", "LAST"))
    args = parser.parse_args(argv)
    try:
        packet = collect(args.concept, args.window)
    except (OSError, ValueError, RuntimeError, csv.Error, ImportError) as exc:
        status = exc.code.value if isinstance(exc, SourceContextUnavailable) else "SOURCE_GAP"
        print(json.dumps({"status": status}), file=sys.stderr)
        return 1
    print(json.dumps(packet, ensure_ascii=False))
    return int(packet["status"] != "EVIDENCE_CANDIDATES")


if __name__ == "__main__":
    raise SystemExit(main())
