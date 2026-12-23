from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from ..source_map import LearningValue


class LearningRoute(str, Enum):
    SOURCE_RETRIEVAL = "source_retrieval"
    CONCEPT_EXPLANATION = "concept_explanation"
    ACTIVE_RECALL = "active_recall"
    ERROR_REMEDIATION = "error_remediation"


class AdaptiveAction(str, Enum):
    START_RETRIEVAL = "start_retrieval"
    VERIFY_CURRENT_EVIDENCE = "verify_current_evidence"
    PREREQUISITE_REPAIR = "prerequisite_repair"
    ERROR_REMEDIATION = "error_remediation"
    SOURCE_RECOVERY = "source_recovery"
    REFERENCE_COVERAGE = "reference_coverage"
    CONTINUE_SOURCE_SPINE = "continue_source_spine"
    CROSS_BOOK_EXPANSION = "cross_book_expansion"
    TRANSFER = "transfer"


class QualityMode(str, Enum):
    FAST = "fast"
    DEEP = "deep"
    CRITICAL = "critical"


class LearningRequest(BaseModel):
    query: str
    wants_quiz: bool = False
    known_error_id: str | None = None
    needs_source_lookup: bool = True


class RetrievalEligibility(BaseModel):
    """One concept-to-evidence binding supplied by a trusted verifier for this turn."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    source_spine: str = Field(pattern=r"\S")
    evidence_id: str = Field(pattern=r"\S")
    learning_value: LearningValue | None = None
    freshness_required: StrictBool
    freshness_verified: StrictBool = False

    @property
    def clinical(self) -> bool:
        return self.freshness_required or self.learning_value == LearningValue.CURRENT_CLINICAL_CHECK


class RoutingContext(BaseModel):
    session_start: bool = False
    source_spine: str | None = None
    current_toc_item: str | None = None
    # None means the Source Map is still curriculum-neutral.
    current_learning_value: LearningValue | None = None

    due_retrieval_concept_ids: list[str] = Field(default_factory=list)
    due_eligibility: dict[str, RetrievalEligibility] = Field(default_factory=dict)
    verified_evidence_ids: list[str] = Field(default_factory=list)
    weak_required_prerequisite_ids: list[str] = Field(default_factory=list)
    open_error_ids: list[str] = Field(default_factory=list)

    source_gap: bool = False
    source_anchor_available: bool = True
    learner_requested_reference_detail: bool = False
    learner_requested_integration: bool = False

    freshness_required: bool = False
    freshness_verified: StrictBool = False
    # Legacy v0.9 signal retained for compatibility. In v0.10.1 it is treated
    # as an implicit freshness requirement.
    current_claim_is_time_sensitive_clinical: bool = False

    concept_is_complex: bool = False
    source_is_insufficient_for_explanation: bool = False
    ready_for_transfer: bool = False

    @property
    def requires_current_check(self) -> bool:
        return (
            self.freshness_required
            or self.current_learning_value == LearningValue.CURRENT_CLINICAL_CHECK
            or self.current_claim_is_time_sensitive_clinical
        )


class RoutingDecision(BaseModel):
    action: AdaptiveAction
    quality_mode: QualityMode
    reason: str
    target_ids: list[str] = Field(default_factory=list)
    return_to_source_spine: str | None = None
    deferred_retrievals: dict[str, AdaptiveAction] = Field(default_factory=dict)
    requires_user_approval: bool = False


class DueRetrievalProvider(Protocol):
    def list_due_retrieval_concept_ids(
        self,
        *,
        as_of: datetime | None = None,
        limit: int = 20,
    ) -> list[str]: ...


class LearningRouter:
    """Deterministic source-aware HỌC90 routing rules.

    The router may adapt bounded within-session paths. Large curriculum changes
    remain learner-approved.
    """

    def route(self, request: LearningRequest) -> LearningRoute:
        """Legacy coarse router retained for compatibility."""
        if request.known_error_id:
            return LearningRoute.ERROR_REMEDIATION
        if request.wants_quiz:
            return LearningRoute.ACTIVE_RECALL
        if request.needs_source_lookup:
            return LearningRoute.SOURCE_RETRIEVAL
        return LearningRoute.CONCEPT_EXPLANATION

    def route_next_from_state(
        self, context: RoutingContext, *, due_retrieval_provider: DueRetrievalProvider,
        as_of: datetime | None = None, due_limit: int = 20,
    ) -> RoutingDecision:
        return self.route_next(self.with_due_items(
            context, due_retrieval_provider=due_retrieval_provider, as_of=as_of, due_limit=due_limit,
        ))

    def with_due_items(
        self,
        context: RoutingContext,
        *,
        due_retrieval_provider: DueRetrievalProvider,
        as_of: datetime | None = None,
        due_limit: int = 20,
    ) -> RoutingContext:
        """Hydrate due retrievals from learner state before deterministic routing."""
        if context.session_start and not context.due_retrieval_concept_ids:
            context = context.model_copy(
                update={
                    "due_retrieval_concept_ids": (
                        due_retrieval_provider.list_due_retrieval_concept_ids(
                            as_of=as_of,
                            limit=due_limit,
                        )
                    )
                }
            )
        return context

    def route_next(self, context: RoutingContext) -> RoutingDecision:
        quality = self._quality_mode(context)

        if context.session_start and context.due_retrieval_concept_ids:
            return self._select_due(context, quality)

        if context.source_gap or not context.source_anchor_available:
            return RoutingDecision(
                action=AdaptiveAction.SOURCE_RECOVERY,
                quality_mode=QualityMode.DEEP,
                reason=(
                    "The source target is missing or unresolved; recover the "
                    "original source before teaching the claim."
                ),
                return_to_source_spine=context.source_spine,
            )

        if context.requires_current_check and not context.freshness_verified:
            return RoutingDecision(
                action=AdaptiveAction.VERIFY_CURRENT_EVIDENCE,
                quality_mode=QualityMode.CRITICAL,
                reason=(
                    "The current source item is time-sensitive and requires "
                    "current-validity verification before being taught as standard."
                ),
                return_to_source_spine=context.source_spine,
            )

        if context.weak_required_prerequisite_ids:
            return RoutingDecision(
                action=AdaptiveAction.PREREQUISITE_REPAIR,
                quality_mode=quality,
                reason="A required prerequisite is too weak for the current mechanism.",
                target_ids=context.weak_required_prerequisite_ids,
                return_to_source_spine=context.source_spine,
            )

        if context.open_error_ids:
            return RoutingDecision(
                action=AdaptiveAction.ERROR_REMEDIATION,
                quality_mode=quality,
                reason="An observed learner error remains open and should be retested.",
                target_ids=context.open_error_ids,
                return_to_source_spine=context.source_spine,
            )

        if context.learner_requested_integration:
            return RoutingDecision(
                action=AdaptiveAction.CROSS_BOOK_EXPANSION,
                quality_mode=QualityMode.DEEP,
                reason=(
                    "The learner explicitly requested a bounded integrated "
                    "cross-book study branch."
                ),
                return_to_source_spine=context.source_spine,
            )

        if (
            context.current_learning_value == LearningValue.REFERENCE_ONLY
            and not context.learner_requested_reference_detail
        ):
            return RoutingDecision(
                action=AdaptiveAction.REFERENCE_COVERAGE,
                quality_mode=QualityMode.FAST,
                reason=(
                    "Map and briefly cover the reference-only source item without "
                    "turning it into an active mastery target."
                ),
                return_to_source_spine=context.source_spine,
            )

        if context.source_is_insufficient_for_explanation:
            return RoutingDecision(
                action=AdaptiveAction.CROSS_BOOK_EXPANSION,
                quality_mode=quality,
                reason="The source spine needs a bounded supporting-source expansion.",
                return_to_source_spine=context.source_spine,
            )

        if context.ready_for_transfer:
            return RoutingDecision(
                action=AdaptiveAction.TRANSFER,
                quality_mode=quality,
                reason="Mechanistic understanding is sufficient for transfer testing.",
                return_to_source_spine=context.source_spine,
            )

        return RoutingDecision(
            action=AdaptiveAction.CONTINUE_SOURCE_SPINE,
            quality_mode=quality,
            reason="Continue the approved logical-book Source Map position.",
            return_to_source_spine=context.source_spine,
        )

    @staticmethod
    def _select_due(context: RoutingContext, quality: QualityMode) -> RoutingDecision:
        # All bindings are scoped to the resolved node. Never infer a binding from
        # the queue itself, an unrelated passage, or a different question's check.
        deferred = {}
        selected = None
        verified = set(context.verified_evidence_ids)
        for key in dict.fromkeys(context.due_retrieval_concept_ids):
            item = context.due_eligibility.get(key)
            if (
                not key.strip() or context.source_gap or not context.source_anchor_available
                or not context.source_spine
                or context.current_learning_value == LearningValue.REFERENCE_ONLY
            ):
                deferred[key] = AdaptiveAction.SOURCE_RECOVERY
            elif context.requires_current_check and not context.freshness_verified:
                deferred[key] = AdaptiveAction.VERIFY_CURRENT_EVIDENCE
            elif (
                item is None or item.source_spine != context.source_spine
                or item.evidence_id not in verified
                or item.learning_value == LearningValue.REFERENCE_ONLY
            ):
                deferred[key] = AdaptiveAction.SOURCE_RECOVERY
            elif (item.clinical or context.requires_current_check) and not item.freshness_verified:
                deferred[key] = AdaptiveAction.VERIFY_CURRENT_EVIDENCE
            elif selected is None:
                selected = key

        if selected is not None:
            action = AdaptiveAction.START_RETRIEVAL
            if context.due_eligibility[selected].clinical:
                quality = QualityMode.CRITICAL
        else:
            action = next(iter(deferred.values()))
            quality = (QualityMode.CRITICAL if action == AdaptiveAction.VERIFY_CURRENT_EVIDENCE
                       else QualityMode.DEEP)
        return RoutingDecision(
            action=action,
            quality_mode=quality,
            reason=("Ask one eligible due question." if selected is not None
                    else "No eligible due question. Resolve the first deferred item."),
            target_ids=[selected] if selected is not None else [],
            return_to_source_spine=context.source_spine,
            deferred_retrievals=deferred,
        )

    @staticmethod
    def _quality_mode(context: RoutingContext) -> QualityMode:
        if context.requires_current_check:
            return QualityMode.CRITICAL
        if context.learner_requested_integration or context.concept_is_complex:
            return QualityMode.DEEP
        return QualityMode.FAST
