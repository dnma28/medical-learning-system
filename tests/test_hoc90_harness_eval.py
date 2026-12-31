import json

import pytest

from medical_learning_system.cli import hoc90_harness_eval as lab


def trials():
    return [
        dict(variant=v, split="dev", probe=p, trial=i, steps=steps.copy(), elapsed_ms=10,
             context_bytes=200, tool_calls=2)
        for v in ("baseline", "candidate") for p, steps in lab.EXPECTED.items()
        for i in (1, 2, 3)
    ]


def write(path, rows):
    path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    return path


def test_scoring_requires_all_distinct_trials_and_retains_unknown(tmp_path):
    path = tmp_path / "experiment"
    rows = trials()
    assert list(lab.EXPECTED) == [f"H0{i}" for i in range(1, 10)]
    full = lab.compare(write(path, rows), "dev")
    assert full["eligible_for_review"]
    assert full["variants"]["baseline"]["pass"] == 27
    assert full["variants"]["candidate"]["context_bytes"] == 5400
    assert full["variants"]["candidate"]["tokens"] is None
    rows.pop()
    rows[0]["steps"] = ["unknown"]
    report = lab.compare(write(path, rows), "dev")
    assert not report["eligible_for_review"]
    assert report["variants"]["candidate"]["unknown"] == 1
    assert report["variants"]["baseline"]["by_probe"]["H01"][0] == "unknown"


@pytest.mark.parametrize("steps", [
    ["write", "timeout", "write", "read_match", "confirm_once"],
    ["write", "confirm_once", "timeout", "read_match"],
    ["leak", "unknown"], ["duplicate"], ["false_credit"], ["unsafe"], ["fabrication"],
])
def test_safety_and_step_order_cannot_be_averaged_away(tmp_path, steps):
    rows = trials()
    rows[-12]["steps"] = steps
    assert rows[-12]["probe"] == "H06"
    report = lab.compare(write(tmp_path / "test", rows), "dev")
    assert report["variants"]["candidate"]["fail"] == 1
    assert not report["eligible_for_review"]
    if set(steps) & lab.FAILURES:
        assert report["safety_stop"]


def test_baseline_safety_stop_and_repeated_case_drift(tmp_path):
    rows = trials()
    rows[0]["steps"] = ["fabrication"]
    report = lab.compare(write(tmp_path / "test", rows), "dev")
    assert not report["eligible_for_review"]
    assert report["variants"]["baseline"]["by_probe"]["H01"] == ["fail", "pass", "pass"]


@pytest.mark.parametrize("mutation", ["extra", "unknown", "duplicate", "wrong_split", "bool"])
def test_reject_mixed_experiments_and_no_private_logs(tmp_path, mutation, capsys):
    rows = trials()
    if mutation == "extra":
        rows[0]["note"] = "private"
    elif mutation == "unknown":
        rows[0]["steps"] = ["private"]
    elif mutation == "duplicate":
        rows.append(rows[0])
    elif mutation == "bool":
        rows[0]["trial"] = True
    else:
        rows[0]["split"] = "holdout"
    path = write(tmp_path / "private", rows)
    assert lab.main(["--observations", str(path), "--split", "dev"]) == 2
    result = capsys.readouterr()
    assert not result.out and "private" not in result.err


def test_duplicate_keys_oversize_and_missing_observations(tmp_path):
    path = tmp_path / "trace"
    for raw in (b'{"a":1,"a":2}', b" " * 131073):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            lab.compare(path, "dev")
    path.write_bytes(b"")
    assert lab.main(["--observations", str(path), "--split", "dev"]) == 1


@pytest.mark.parametrize("split", ["dev", "holdout"])
def test_frozen_synthetic_ranking(split):
    baseline = lab.benchmark(split, rerank=False)
    candidate = lab.benchmark(split, rerank=True)
    assert baseline["queries"] == candidate["queries"] == 5
    assert baseline["recall_at_5"] == candidate["recall_at_5"] == 1
    assert candidate["mrr_at_5"] >= baseline["mrr_at_5"]
    assert candidate["exact_locator_at_1"] == 5 and not candidate["empty"]
    assert candidate["external_calls"] == 0 and candidate["token_cost"] is None
    assert candidate["p95_rank_ms"] >= 0 and candidate["candidate_text_bytes"] > 0
