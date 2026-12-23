from copy import deepcopy
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from medical_learning_system.hoc90.session import (
    Hoc90Session,
    LearningEvent,
    LearningEventType,
    SessionCheckpoint,
    SessionStage,
    SessionStatus,
)
from medical_learning_system.learning.router import (
    AdaptiveAction,
    LearningRouter,
    QualityMode,
    RetrievalEligibility,
    RoutingContext,
)
from medical_learning_system.student.models import (
    ConceptMastery,
    ErrorStatus,
    ErrorType,
    LearnerError,
    MasteryLevel,
)
from medical_learning_system.student.skills import SkillNode, SkillState
from medical_learning_system.supabase_learning_state import (
    SupabaseLearningStateStore,
)


class Response:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, client, table):
        self.client = client
        self.table = table
        self.filters = []
        self.in_filters = []
        self.lte_filters = []
        self.mode = "select"
        self.payload = None
        self.limit_count = None
        self.order_field = None
        self.order_desc = False
        self.conflict = []

    def select(self, _fields):
        self.mode = "select"
        return self

    def eq(self, field, value):
        self.filters.append((field, value))
        return self

    def in_(self, field, values):
        self.in_filters.append((field, set(values)))
        return self

    def lte(self, field, value):
        self.lte_filters.append((field, value))
        return self

    def order(self, field, desc=False):
        self.order_field = field
        self.order_desc = desc
        return self

    def limit(self, count):
        self.limit_count = count
        return self

    def insert(self, payload):
        self.mode = "insert"
        self.payload = payload
        return self

    def upsert(self, payload, on_conflict=""):
        self.mode = "upsert"
        self.payload = payload
        self.conflict = [part for part in on_conflict.split(",") if part]
        return self

    def execute(self):
        rows = self.client.tables.setdefault(self.table, [])

        if self.mode == "insert":
            if any(row.get("event_id") == self.payload.get("event_id") for row in rows):
                raise ValueError("duplicate")
            rows.append(dict(self.payload))
            return Response([dict(self.payload)])

        if self.mode == "upsert":
            existing = next(
                (
                    row
                    for row in rows
                    if self.conflict
                    and all(row.get(key) == self.payload.get(key) for key in self.conflict)
                ),
                None,
            )
            if existing is None:
                rows.append(dict(self.payload))
                stored = rows[-1]
            else:
                existing.update(self.payload)
                stored = existing
            return Response([dict(stored)])

        matched = [
            row
            for row in rows
            if all(row.get(field) == value for field, value in self.filters)
            and all(row.get(field) in values for field, values in self.in_filters)
            and all(
                row.get(field) is not None and row.get(field) <= value
                for field, value in self.lte_filters
            )
        ]
        if self.order_field:
            matched.sort(
                key=lambda row: row.get(self.order_field),
                reverse=self.order_desc,
            )
        if self.limit_count is not None:
            matched = matched[: self.limit_count]
        return Response([dict(row) for row in matched])


class FakeClient:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        return FakeQuery(self, name)

    def rpc(self, name, params):
        assert name == "mls_save_learner_projection"
        table = params["p_table"]
        key = "concept_id" if table == "mls_concept_mastery" else "skill_node_id"
        response = self.table(table).upsert(params["p_row"], on_conflict=key).execute()
        return type("Rpc", (), {"execute": lambda _: Response(response.data[0])})()


def make_session():
    return Hoc90Session(
        topic="Điện thế màng",
        target_outcome="Giải thích từ gradient điện hóa đến điện thế nghỉ",
        curriculum_position="foundation/membrane",
        source_spine=["costanzo-6e/ch1"],
        stages=[
            SessionStage(name="retrieval", minutes=10, objective="Recall"),
            SessionStage(name="reasoning", minutes=55, objective="Mechanism"),
            SessionStage(name="transfer", minutes=25, objective="Apply"),
        ],
    )


def historical_session_row(status="active"):
    row = make_session().start().model_dump(mode="json")
    row["status"] = status
    for stage in row["stages"]:
        stage.pop("objective")
    row["source_spine"] = [{
        "logical_source_id": "synthetic-book",
        "source_id": "synthetic-physical",
        "chapter": "2", "edition": "15e", "language": "vi",
        "provider_file_id": "synthetic-provider-file",
    }]
    row["checkpoint"] = {
        "hint_level": 1,
        "current_branch": "retest-selectivity",
        "open_error_ids": ["observed-error-1"],
    }
    return row


@pytest.mark.parametrize("status", ["active", "paused", "completed", "abandoned"])
def test_persisted_session_load_preserves_unknown_goals_and_provenance(status):
    client = FakeClient()
    store = SupabaseLearningStateStore(client)
    row = historical_session_row(status)
    client.tables[store.SESSIONS] = [row]
    before = deepcopy(client.tables)

    loaded = store.get_session(row["session_id"])

    assert loaded is not None
    assert loaded.is_90_minutes()
    assert all(stage.objective is None for stage in loaded.stages)
    ref = loaded.primary_source_ref().model_dump(mode="json")
    for key, value in row["source_spine"][0].items():
        assert ref[key] == value
    assert ref["source_map_node_id"] is None
    assert ref["source_anchor"] == {}
    assert loaded.checkpoint.open_error_ids == ["observed-error-1"]
    assert loaded.checkpoint.current_branch == "retest-selectivity"
    assert client.tables == before


@pytest.mark.parametrize("status", ["active", "paused"])
def test_resumable_historical_session_roundtrip_retains_checkpoint_and_provenance(status):
    client = FakeClient()
    store = SupabaseLearningStateStore(client)
    row = historical_session_row(status)
    client.tables[store.SESSIONS] = [row]

    loaded = store.load_resumable_session()
    assert loaded is not None
    store.save_session(loaded.resume())
    reloaded = store.get_session(row["session_id"])

    assert reloaded.status == SessionStatus.ACTIVE
    assert all(stage.objective is None for stage in reloaded.stages)
    assert reloaded.primary_source_ref() == loaded.primary_source_ref()
    assert reloaded.checkpoint == loaded.checkpoint
    assert set(client.tables) == {store.SESSIONS}


def test_historical_compatibility_does_not_weaken_new_or_planned_stages():
    with pytest.raises(ValidationError, match="explicit objective"):
        SessionStage(name="retrieval", minutes=15)
    with pytest.raises(ValidationError, match="explicit objective"):
        Hoc90Session.model_validate(historical_session_row())
    with pytest.raises(ValidationError, match="explicit objective"):
        Hoc90Session.from_persisted(historical_session_row("planned"))


@pytest.mark.parametrize("field,value", [("minutes", 0), ("objective", {"invalid": True})])
def test_historical_compatibility_still_validates_stage_fields(field, value):
    row = historical_session_row()
    row["stages"][0][field] = value
    with pytest.raises(ValidationError):
        Hoc90Session.from_persisted(row)


def test_historical_chapter_metadata_does_not_become_an_evidence_anchor():
    from medical_learning_system.hoc90.source_context import (
        SourceContextErrorCode,
        SourceContextUnavailable,
        SupabaseHoc90SourceContextResolver,
    )

    client = FakeClient()
    ref = Hoc90Session.from_persisted(historical_session_row()).primary_source_ref()
    with pytest.raises(SourceContextUnavailable) as raised:
        SupabaseHoc90SourceContextResolver(client).resolve(ref)
    assert raised.value.code == SourceContextErrorCode.INVALID_REFERENCE
    assert client.tables == {}


def test_hoc90_can_pause_and_resume_from_checkpoint():
    session = make_session().start()
    checkpoint = SessionCheckpoint(
        concept_id="nernst-equation",
        question_id="q7",
        hint_level=1,
        toc_position="costanzo-6e/ch1/equilibrium-potential",
        current_branch="logarithm-prerequisite",
        return_to_source="costanzo-6e/ch1/equilibrium-potential",
    )

    paused = session.pause(checkpoint)
    assert paused.status == SessionStatus.PAUSED
    assert paused.checkpoint.question_id == "q7"

    resumed = paused.resume()
    assert resumed.status == SessionStatus.ACTIVE
    assert resumed.checkpoint.question_id == "q7"


def test_router_prioritizes_retrieval_then_required_prerequisite():
    router = LearningRouter()
    first = router.route_next(
        RoutingContext(
            session_start=True,
            source_spine="costanzo-6e/ch1",
            verified_evidence_ids=["ev1"],
            due_eligibility={"electrochemical-gradient": RetrievalEligibility(
                source_spine="costanzo-6e/ch1", evidence_id="ev1", freshness_required=False,
            )},
            due_retrieval_concept_ids=["electrochemical-gradient"],
            weak_required_prerequisite_ids=["logarithm"],
        )
    )
    assert first.action == AdaptiveAction.START_RETRIEVAL

    next_step = router.route_next(
        RoutingContext(
            session_start=False,
            source_spine="costanzo-6e/ch1",
            weak_required_prerequisite_ids=["logarithm"],
        )
    )
    assert next_step.action == AdaptiveAction.PREREQUISITE_REPAIR
    assert next_step.return_to_source_spine == "costanzo-6e/ch1"


def test_router_uses_critical_mode_for_time_sensitive_clinical_claims():
    decision = LearningRouter().route_next(
        RoutingContext(
            source_spine="katzung/chapter",
            current_claim_is_time_sensitive_clinical=True,
        )
    )
    assert decision.quality_mode == QualityMode.CRITICAL


def test_learning_state_is_written_incrementally_and_resumable():
    client = FakeClient()
    store = SupabaseLearningStateStore(client)

    session = make_session().start()
    store.save_session(session)

    event = LearningEvent(
        session_id=session.session_id,
        event_type=LearningEventType.SOCRATIC_RESPONSE,
        concept_id="electrochemical-gradient",
        question_id="q1",
        outcome="correct",
        answer_summary="Phân biệt được gradient nồng độ và lực điện.",
        hint_level=0,
    )
    store.append_event(event)

    mastery = ConceptMastery(
        concept_id="electrochemical-gradient",
        mastery_level=MasteryLevel.M2,
        historical_peak_mastery=MasteryLevel.M2,
        current_strength=0.45,
        retrieval_successes=1,
        evidence_for_mastery=[event.event_id],
    )
    store.upsert_mastery(mastery, evidence_event_id=event.event_id)

    error = LearnerError(
        id="err-electrochemical-1",
        concept_id="electrochemical-gradient",
        statement="Chỉ xét chênh lệch nồng độ.",
        error_type=ErrorType.MISSING_CONDITION,
        status=ErrorStatus.RETEST_REQUIRED,
    )
    store.upsert_error(error, evidence_event_id=event.event_id)

    paused = session.pause(
        SessionCheckpoint(
            concept_id="electrochemical-gradient",
            question_id="q2",
            hint_level=0,
            toc_position="costanzo-6e/ch1",
        )
    )
    store.save_session(paused)

    loaded = store.load_resumable_session()
    assert loaded is not None
    assert loaded.status == SessionStatus.PAUSED
    assert loaded.checkpoint.question_id == "q2"

    stored_mastery = store.get_mastery("electrochemical-gradient")
    assert stored_mastery.mastery_level == MasteryLevel.M2
    assert stored_mastery.current_strength == 0.45

    open_errors = store.list_open_errors(concept_id="electrochemical-gradient")
    assert [item.id for item in open_errors] == ["err-electrochemical-1"]


def test_derived_state_writes_require_explicit_event_provenance():
    store = SupabaseLearningStateStore(FakeClient())
    mastery = ConceptMastery(concept_id="concept-a")
    error = LearnerError(
        id="error-a",
        concept_id="concept-a",
        statement="incorrect",
    )
    state = SkillState(skill_node_id="skill-a")

    import pytest
    with pytest.raises(TypeError):
        store.upsert_mastery(mastery)
    with pytest.raises(TypeError):
        store.upsert_error(error)
    with pytest.raises(TypeError):
        store.upsert_skill_state(state)


def test_learning_events_are_append_only():
    store = SupabaseLearningStateStore(FakeClient())
    session = make_session().start()
    store.save_session(session)

    event = LearningEvent(
        event_id="event-1",
        session_id=session.session_id,
        event_type=LearningEventType.RETRIEVAL,
    )
    store.append_event(event)

    try:
        store.append_event(event)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate event IDs must not overwrite history")


def test_fsrs_due_retrieval_flows_from_event_store_into_router():
    client = FakeClient()
    store = SupabaseLearningStateStore(client)
    session = make_session().start()
    store.save_session(session)

    reviewed_at = datetime(2026, 9, 27, 2, 0, tzinfo=timezone.utc)
    event = LearningEvent(
        event_id="retrieval-fsrs-1",
        session_id=session.session_id,
        event_type=LearningEventType.RETRIEVAL,
        concept_id="electrochemical-gradient",
        outcome="correct",
        hint_level=0,
        metadata={
            "retrieval_independent": True,
            "retrieval_rating": "good",
        },
        created_at=reviewed_at,
    )
    store.append_event(event)
    scheduled = store.apply_spaced_retrieval_event(event)

    assert scheduled.next_review is not None
    assert scheduled.next_review > reviewed_at
    assert scheduled.mastery_level == MasteryLevel.M0

    decision = LearningRouter().route_next_from_state(
        RoutingContext(
            session_start=True,
            verified_evidence_ids=["ev1"],
            due_eligibility={"electrochemical-gradient": RetrievalEligibility(
                source_spine="costanzo-6e/ch1", evidence_id="ev1", freshness_required=False,
            )},
            source_spine="costanzo-6e/ch1",
        ),
        due_retrieval_provider=store,
        as_of=scheduled.next_review,
    )

    assert decision.action == AdaptiveAction.START_RETRIEVAL
    assert decision.target_ids == ["electrochemical-gradient"]


def test_skill_tree_state_roundtrips_without_touching_concept_mastery():
    store = SupabaseLearningStateStore(FakeClient())
    node = SkillNode(
        skill_node_id="clinical-reasoning:hoac-ii",
        vi_name="Suy luận HOAC II",
        english_alias="HOAC II reasoning",
        domain="clinical_reasoning",
        required_prerequisites=["mechanism-explanation"],
        unlock_rule={"requires": ["M3"]},
    )
    state = SkillState(
        skill_node_id=node.skill_node_id,
        mastery_level=MasteryLevel.M2,
        current_strength=0.4,
        forgetting_risk=0.2,
        evidence_summary={"event_ids": ["clinical-event-1"]},
    )

    store.upsert_skill_node(node)
    skill_event = LearningEvent(
        event_id="clinical-event-1",
        session_id="skill-session-1",
        event_type=LearningEventType.CLINICAL_TRANSFER,
        concept_id="clinical-reasoning-case",
        outcome="correct",
        metadata={"skill_node_id": node.skill_node_id},
    )
    # Fake persistence does not enforce the session FK; production Supabase does.
    store.append_event(skill_event)
    store.upsert_skill_state(
        state,
        evidence_event_id=skill_event.event_id,
    )

    loaded_node = store.get_skill_node(node.skill_node_id)
    loaded_state = store.get_skill_state(node.skill_node_id)

    assert loaded_node is not None
    assert loaded_node.domain == "clinical_reasoning"
    assert loaded_state is not None
    assert loaded_state.mastery_level == MasteryLevel.M2
    assert store.get_mastery("clinical-reasoning:hoac-ii") is None
