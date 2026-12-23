"""Synthetic retrieval gates. No database or learner data."""
import pytest
from pydantic import ValidationError

from medical_learning_system.learning import (
    AdaptiveAction as Action, LearningRouter, LearningValue, QualityMode,
    RetrievalEligibility, RoutingContext,
)


def verified(**updates):
    return RetrievalEligibility(**{
        "source_spine": "book:node", "evidence_id": "block",
        "freshness_required": False, **updates,
    })


def route(**changes):
    return LearningRouter().route_next(RoutingContext(**{
        "session_start": True, "source_spine": "book:node",
        "verified_evidence_ids": ["block"],
        "due_retrieval_concept_ids": ["A"], "due_eligibility": {"A": verified()},
        **changes,
    }))


@pytest.mark.parametrize("overrides", [
    {"source_gap": True}, {"source_anchor_available": False},
    {"source_spine": None}, {"verified_evidence_ids": []}, {"due_eligibility": {}},
    {"due_eligibility": {"A": verified(source_spine="old:node")}},
    {"due_eligibility": {"A": verified(evidence_id="stale")}},
    {"due_eligibility": {"A": verified(learning_value=LearningValue.REFERENCE_ONLY)}},
])
def test_due_without_approved_evidence_is_not_asked(overrides):
    result = route(**overrides)
    assert result.action == Action.SOURCE_RECOVERY
    assert result.target_ids == []
    assert result.deferred_retrievals == {"A": Action.SOURCE_RECOVERY}


@pytest.mark.parametrize("flags", [
    {"current_learning_value": LearningValue.CURRENT_CLINICAL_CHECK},
    {"freshness_required": True}, {"current_claim_is_time_sensitive_clinical": True},
])
def test_current_gate_cannot_be_bypassed(flags):
    for due in ([], ["A"]):
        result = route(due_retrieval_concept_ids=due, **flags)
        assert result.action == Action.VERIFY_CURRENT_EVIDENCE
        assert result.quality_mode == QualityMode.CRITICAL


def test_current_verification_does_not_verify_an_unrelated_item():
    stale = verified(learning_value=LearningValue.CURRENT_CLINICAL_CHECK)
    result = route(freshness_verified=True, due_eligibility={"A": stale})
    assert result.action == Action.VERIFY_CURRENT_EVIDENCE
    assert result.deferred_retrievals == {"A": Action.VERIFY_CURRENT_EVIDENCE}


def test_one_eligible_due_item_in_order_with_reasons_and_spine():
    result = route(
        due_retrieval_concept_ids=["unknown", "old", "A", "A", "B"],
        due_eligibility={"old": verified(freshness_required=True),
                         "A": verified(freshness_required=True, freshness_verified=True),
                         "B": verified(), "not-due": verified()},
    )
    assert result.target_ids == ["A"]
    assert result.action == Action.START_RETRIEVAL
    assert result.quality_mode == QualityMode.CRITICAL
    assert result.return_to_source_spine == "book:node"
    assert result.deferred_retrievals == {
        "unknown": Action.SOURCE_RECOVERY, "old": Action.VERIFY_CURRENT_EVIDENCE,
    }


def test_legacy_unverified_queue_and_strict_evidence():
    assert route(due_eligibility={}).action == Action.SOURCE_RECOVERY
    with pytest.raises(ValidationError):
        verified(freshness_verified="true")
    with pytest.raises(ValidationError):
        verified(evidence_id=" ")
    with pytest.raises(ValidationError):
        RetrievalEligibility(source_spine="book:node", evidence_id="block")
    assert route(session_start=False).action == Action.CONTINUE_SOURCE_SPINE


def test_spine_confirmation_does_not_substitute_for_question_confirmation():
    result = route(freshness_required=True, freshness_verified=True)
    assert result.action == Action.VERIFY_CURRENT_EVIDENCE
    approved = route(freshness_required=True, freshness_verified=True,
                     due_eligibility={"A": verified(freshness_verified=True)})
    assert approved.action == Action.START_RETRIEVAL
