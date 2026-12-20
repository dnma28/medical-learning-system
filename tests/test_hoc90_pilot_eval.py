"""Local Y19 evaluation with synthetic text only."""

import hashlib
import json
import unicodedata

import pytest

from medical_learning_system.cli import hoc90_pilot_eval as pilot
from medical_learning_system.hoc90.source_context import SourceContextErrorCode

A = "ev-" + "a" * 24
B = "ev-" + "b" * 24


def test_versioned_suite_has_disjoint_targets_and_separate_manual_denominators():
    cases = pilot.load_probes(pilot.SUITE)
    assert len(cases) == 36
    for split in ("dev", "holdout"):
        rows = [p for p in cases if p.split == split]
        assert len(rows) == 18
        assert sum(bool(p.manual_check) for p in rows) == 6
    assert len({p.evidence_id for p in cases if p.evidence_id}) == 24
    assert len({(p.pdf_page, p.block) for p in cases if p.evidence_id}) == 24


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"id": "D01"}, "duplicate"),
        ({"question": "  TẢI  LỌC "}, "duplicate"),
        ({"evidence_id": A}, "duplicate"),
        ({"pdf_page": None}, "incomplete"),
        ({"manual_check": "review"}, "manual probes"),
        ({"split": "dev"}, "split"),
        ({}, "benchmark changed"),
    ],
)
def test_refuse_leakage_partial_locators_and_silent_version_changes(tmp_path, change, reason):
    dev = {
        "id": "D01",
        "split": "dev",
        "question": "Tải lọc",
        "pdf_page": 265,
        "block": 0,
        "evidence_id": A,
    }
    hold = {
        **dev,
        "id": "H01",
        "split": "holdout",
        "question": "Thử",
        "block": 1,
        "evidence_id": B,
        **change,
    }
    path = tmp_path / "test.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in (dev, hold)), encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        pilot.load_probes(path)


def test_aliases_match_whole_terms_and_keep_the_original():
    q = unicodedata.normalize("NFD", "MỨC  LỌC CẦU THẬN?!")
    assert pilot.expand(q) == q + " glomerular filtration rate GFR"
    assert pilot.expand("xxtải lọczzz") == "xxtải lọczzz"
    assert pilot.expand("XYZ inulin") == "XYZ inulin"
    assert pilot.expand("Tải lọc, tải lọc").count("filtered load") == 1


@pytest.fixture
def sample(monkeypatch):
    blocks = [
        {
            "evidence_id": eid,
            "pdf_page": 265,
            "block_index": idx,
            "source_id": "private-path",
            "text": text,
            "parser": "pymupdf-native",
            "parser_version": "1.26.6",
        }
        for idx, (eid, text) in enumerate(
            [(A, "private text filtered load"), (B, "unrelated words")]
        )
    ]
    monkeypatch.setattr(pilot, "WINDOW", hashlib.sha256(f"{A}\n{B}".encode()).hexdigest())
    probes = [
        pilot.Probe(
            id="D01", split="dev", question="Tải lọc", pdf_page=265, block=0, evidence_id=A
        ),
        pilot.Probe(
            id="H01", split="holdout", question="zzyy", pdf_page=265, block=1, evidence_id=B
        ),
        pilot.Probe(
            id="M01", split="dev", question="private rubric", manual_check="check manually"
        ),
    ]
    return probes, blocks


def test_real_hit_and_missing_hit_never_include_pending_cases_or_private_text(sample):
    dev = pilot.evaluate(*sample, "dev")
    assert dev["status"] == "CANDIDATE_ONLY" and dev["scored"] == 1
    assert dev["manual_pending"] == ["M01"] and dev["regressions"] == []
    assert dev["scores"][pilot.KeywordBaselineRetriever.name]["empty"] == ["D01"]
    assert "private" not in json.dumps(dev) and A not in json.dumps(dev)
    for name in (pilot.BilingualCandidate.name, pilot.BilingualBM25.name):
        assert dev["scores"][name]["hits"] == 1
        assert dev["scores"][name]["recall_at_5"] == 1.0
    hold = pilot.evaluate(*sample, "holdout")
    assert hold["manual_pending"] == [] and hold["scored"] == 1
    assert all(s["hits"] == 0 and s["empty"] == ["H01"] for s in hold["scores"].values())


def test_fail_on_wrong_page_missing_duplicate_or_reordered_block(sample):
    probes, blocks = sample
    for changed in (
        blocks[:1],
        blocks * 2,
        blocks[::-1],
        [blocks[0], {**blocks[1], "pdf_page": 266}],
    ):
        with pytest.raises(ValueError):
            pilot.evaluate(probes, changed, "dev")
    with pytest.raises(ValueError, match="empty split"):
        pilot.evaluate(probes[:1], blocks, "holdout")


def test_ties_stable_and_no_filler_hits():
    docs = [
        pilot.GroundedEvidence(
            evidence_id=eid, source_id="synthetic", text="same", structure_node_ids=set()
        )
        for eid in (B, A)
    ]
    candidate = pilot.BilingualBM25(docs)
    assert [h.evidence_id for h in candidate.retrieve("same", 1).hits] == [A]
    assert candidate.retrieve("missing", 5).hits == []


@pytest.mark.parametrize(
    "failure,status",
    [
        ("fingerprint", "REVIEW_REQUIRED"),
        ("parser", "REVIEW_REQUIRED"),
        ("unreadable", "SOURCE_GAP"),
        (None, "CANDIDATE_ONLY"),
    ],
)
def test_cli_is_local_and_reports_only_safe_results(failure, status, sample, monkeypatch, capsys):
    probes, blocks = sample

    def read(path, first, last, *, expected_sha256):
        assert (first, last) == (265, 273) and expected_sha256 == "a" * 64
        if failure == "fingerprint":
            raise pilot.SourceContextUnavailable(
                "private bytes", code=SourceContextErrorCode.REVIEW_REQUIRED
            )
        if failure == "unreadable":
            raise OSError("private file")
        if failure == "parser":
            blocks[0]["parser_version"] = "changed"
        return {"evidence": blocks}

    monkeypatch.setattr(pilot, "load_probes", lambda _: probes)
    monkeypatch.setattr(pilot, "read_pdf_window", read)
    result = pilot.main(["--pdf", "private-path", "--expected-sha256", "a" * 64])
    out, err = capsys.readouterr()
    assert result == int(failure is not None)
    assert json.loads(err if failure else out)["status"] == status
    assert "private" not in out + err
    assert not (out if failure else err)
