import asyncio

import pytest

from medical_learning_system.deeptutor_adapter import DeepTutorHoc90Adapter
from medical_learning_system.deeptutor_runtime import (
    DeepTutorReadingInput,
    DeepTutorRuntimeExecutor,
)
from medical_learning_system.hoc90.deeptutor_bridge import (
    DeepTutorSubmission,
    Hoc90DeepTutorBridge,
)
from medical_learning_system.hoc90.session import (
    Hoc90Session,
    SessionStage,
    SourceSpineRef,
)
from medical_learning_system.learning.router import (
    AdaptiveAction,
    QualityMode,
    RoutingDecision,
)


class FakeStore:
    def __init__(self, session):
        self.session = session
        self.events = []

    def get_session(self, session_id):
        return self.session if self.session.session_id == session_id else None

    def save_session(self, session):
        self.session = session
        return session

    def get_deeptutor_submission(self, *, session_id, interaction_id):
        return next((event for event in self.events
                     if event.session_id == session_id
                     and event.metadata.get("deeptutor_interaction_id") == interaction_id), None)

    def commit_deeptutor_submission(
        self,
        *,
        event,
        resumed_session,
        interaction_id,
    ):
        existing = next(
            (
                item
                for item in self.events
                if item.metadata.get("deeptutor_interaction_id") == interaction_id
            ),
            None,
        )
        if existing is not None:
            assert existing.event_id == event.event_id
            return existing
        self.events.append(event)
        self.session = resumed_session
        return event


def _session():
    return Hoc90Session(
        session_id="session-1",
        topic="Membrane transport",
        target_outcome="Explain one source-grounded mechanism",
        source_spine=[
            SourceSpineRef(
                logical_source_id="guyton-hall-physiology",
                source_map_node_id="chapter-2",
                source_id="guyton-physical",
                source_anchor={"page_start": 20},
            )
        ],
        stages=[
            SessionStage(name="learn", minutes=60, objective="Reason"),
            SessionStage(name="test", minutes=30, objective="Retrieve"),
        ],
    ).start()


def _decision(action=AdaptiveAction.CONTINUE_SOURCE_SPINE):
    return RoutingDecision(
        action=action,
        quality_mode=QualityMode.DEEP,
        reason="test",
        target_ids=["membrane-transport"],
        return_to_source_spine="guyton-hall-physiology:chapter-2",
    )


def test_prepare_pauses_session_and_submit_appends_event_then_resumes():
    async def scenario():
        async def runner(task, reading, source_text):
            assert "verified passage" in source_text
            return {
                "type": "card",
                "title": "Study guidance",
                "message": "Explain the relationship.",
                "payload": {"steps": ["find evidence", "connect ideas", "explain"]},
            }

        store = FakeStore(_session())
        bridge = Hoc90DeepTutorBridge(
            store=store,
            executor=DeepTutorRuntimeExecutor(runner=runner),
        )

        prepared = await bridge.prepare(
            session_id="session-1",
            decision=_decision(),
            source_context=["verified passage"],
            reading=DeepTutorReadingInput(material_id="guyton"),
        )

        assert store.session.status.value == "paused"
        pending = store.session.checkpoint.pending_deeptutor_interaction
        assert pending["interaction_id"] == prepared.interaction.interaction_id

        event = bridge.submit(
            session_id="session-1",
            submission=DeepTutorSubmission(
                interaction_id=prepared.interaction.interaction_id,
                learner_response="The mechanism depends on the verified relationship.",
            ),
        )

        assert len(store.events) == 1
        assert event.metadata["automatic_mastery_credit"] is False
        assert store.session.status.value == "active"
        assert store.session.checkpoint.pending_deeptutor_interaction is None

    asyncio.run(scenario())


def test_submit_uses_stable_event_identity_for_interaction():
    async def scenario():
        async def runner(task, reading, source_text):
            return {
                "type": "card",
                "title": "Study guidance",
                "message": "Explain.",
                "payload": {"steps": ["one"]},
            }

        store = FakeStore(_session())
        bridge = Hoc90DeepTutorBridge(
            store=store,
            executor=DeepTutorRuntimeExecutor(runner=runner),
        )
        prepared = await bridge.prepare(
            session_id="session-1",
            decision=_decision(),
            source_context=["verified passage"],
            reading=DeepTutorReadingInput(material_id="guyton"),
        )
        event = bridge.submit(
            session_id="session-1",
            submission=DeepTutorSubmission(
                interaction_id=prepared.interaction.interaction_id,
                learner_response="answer",
            ),
        )
        expected = Hoc90DeepTutorBridge._stable_submission_event_id(
            "session-1", prepared.interaction.interaction_id
        )
        assert event.event_id == expected
        assert len(store.events) == 1
        assert store.session.status.value == "active"

    asyncio.run(scenario())


def test_prepare_refuses_to_overwrite_pending_interaction():
    async def scenario():
        async def runner(task, reading, source_text):
            return {
                "type": "card",
                "title": "Study guidance",
                "message": "focus",
                "payload": {"steps": ["one", "two", "three"]},
            }

        store = FakeStore(_session())
        bridge = Hoc90DeepTutorBridge(
            store=store,
            executor=DeepTutorRuntimeExecutor(runner=runner),
        )
        await bridge.prepare(
            session_id="session-1",
            decision=_decision(),
            source_context=["verified passage"],
            reading=DeepTutorReadingInput(material_id="guyton"),
        )

        with pytest.raises(RuntimeError, match="pending DeepTutor"):
            await bridge.prepare(
                session_id="session-1",
                decision=_decision(),
                source_context=["verified passage"],
                reading=DeepTutorReadingInput(material_id="guyton"),
            )

    asyncio.run(scenario())


def test_quiz_answer_key_survives_checkpoint_but_is_not_public():
    async def scenario():
        async def runner(task, reading, source_text):
            return {
                "type": "quiz",
                "title": "Reading quiz",
                "message": "Questions use the passage.",
                "payload": {
                    "questions": [
                        {
                            "id": "q_1",
                            "prompt": "Which statement is supported?",
                            "choices": ["A", "B", "C", "D"],
                            "correct_choice_index": 1,
                        }
                    ]
                },
            }

        store = FakeStore(_session())
        bridge = Hoc90DeepTutorBridge(
            store=store,
            executor=DeepTutorRuntimeExecutor(runner=runner),
            adapter=DeepTutorHoc90Adapter(),
        )
        prepared = await bridge.prepare(
            session_id="session-1",
            decision=_decision(),
            source_context=["verified passage"],
            reading=DeepTutorReadingInput(material_id="guyton"),
            quiz=True,
        )

        public_dump = prepared.model_dump(mode="json")
        assert "correct_choice_index" not in str(public_dump)

        pending = store.session.checkpoint.pending_deeptutor_interaction
        assert pending["private_evaluation"]["answer_key"]["q_1"] == 1
        for invalid in ({"learner_response": "free response"},
                        {"question_id": "q_1", "selected_choice_index": 4}):
            with pytest.raises(ValueError):
                bridge.submit(session_id="session-1", submission=DeepTutorSubmission(
                    interaction_id=prepared.interaction.interaction_id, **invalid,
                ))
            assert store.events == []

        event = bridge.submit(
            session_id="session-1",
            submission=DeepTutorSubmission(
                interaction_id=prepared.interaction.interaction_id,
                question_id="q_1",
                selected_choice_index=1,
            ),
        )
        assert event.outcome == "correct"
        assert event.metadata["evidence_ceiling"] == "M1"

    asyncio.run(scenario())


def test_stale_interaction_id_is_rejected_without_event():
    async def scenario():
        async def runner(task, reading, source_text):
            return {
                "type": "card",
                "title": "Study guidance",
                "message": "focus",
                "payload": {"steps": ["one", "two", "three"]},
            }

        store = FakeStore(_session())
        bridge = Hoc90DeepTutorBridge(
            store=store,
            executor=DeepTutorRuntimeExecutor(runner=runner),
        )
        await bridge.prepare(
            session_id="session-1",
            decision=_decision(),
            source_context=["verified passage"],
            reading=DeepTutorReadingInput(material_id="guyton"),
        )

        with pytest.raises(RuntimeError, match="interaction_id"):
            bridge.submit(
                session_id="session-1",
                submission=DeepTutorSubmission(
                    interaction_id="stale-id",
                    learner_response="answer",
                ),
            )
        assert store.events == []

    asyncio.run(scenario())


@pytest.mark.parametrize("action", [
    AdaptiveAction.START_RETRIEVAL, AdaptiveAction.SOURCE_RECOVERY,
    AdaptiveAction.VERIFY_CURRENT_EVIDENCE, AdaptiveAction.ERROR_REMEDIATION,
    AdaptiveAction.TRANSFER,
])
def test_quiz_override_cannot_bypass_native_routes(action):
    store = FakeStore(_session())
    with pytest.raises(ValueError, match="MLS-native"):
        asyncio.run(Hoc90DeepTutorBridge(store=store).prepare(
            session_id="session-1", decision=_decision(action), quiz=True,
            source_context=["fixture"], reading=DeepTutorReadingInput(material_id="fixture"),
        ))
    assert store.session.checkpoint is None and not store.events


class InterruptedStore(FakeStore):
    def __init__(self, committed):
        super().__init__(_session())
        self.committed = committed
        self.trace = []

    def get_deeptutor_submission(self, **kwargs):
        self.trace.append("read")
        return super().get_deeptutor_submission(**kwargs)

    def commit_deeptutor_submission(self, **kwargs):
        self.trace.append("commit")
        if self.committed:
            super().commit_deeptutor_submission(**kwargs)
        raise TimeoutError("interrupted")


def interrupted_fixture(committed):
    async def runner(*args):
        return {"type": "card", "title": "Fixture", "message": "Explain.",
                "payload": {"steps": ["one"]}}

    store = InterruptedStore(committed)
    bridge = Hoc90DeepTutorBridge(store=store, executor=DeepTutorRuntimeExecutor(runner=runner))
    prepared = asyncio.run(bridge.prepare(
        session_id="session-1", decision=_decision(), source_context=["verified fixture"],
        reading=DeepTutorReadingInput(material_id="fixture"),
    ))
    return store, bridge, DeepTutorSubmission(
        interaction_id=prepared.interaction.interaction_id, learner_response="attempt",
    )


def test_lost_ack_readback_and_replay_are_single_commit():
    store, bridge, submission = interrupted_fixture(True)
    saved = bridge.submit(session_id="session-1", submission=submission)
    assert store.trace == ["read", "commit", "read"]
    assert store.session.checkpoint.pending_deeptutor_interaction is None
    assert bridge.submit(session_id="session-1", submission=submission) == saved
    with pytest.raises(ValueError, match="Conflicting"):
        bridge.submit(session_id="session-1", submission=submission.model_copy(
            update={"learner_response": "different"},
        ))
    assert store.events == [saved] and store.trace.count("commit") == 1
    assert saved.metadata["automatic_mastery_credit"] is False


def test_unknown_write_has_no_automatic_retry_or_lost_checkpoint():
    store, bridge, submission = interrupted_fixture(False)
    before = store.session.model_copy(deep=True)
    with pytest.raises(TimeoutError):
        bridge.submit(session_id="session-1", submission=submission)
    assert store.trace == ["read", "commit", "read"]
    assert store.session == before and not store.events


@pytest.mark.parametrize("drift", [
    "source", "concept", "interaction", "route", "text", "digest", "capability",
    "ceiling", "submission", "authority", "status",
])
def test_changed_pending_binding_blocks_commit(drift):
    store, bridge, submission = interrupted_fixture(True)
    checkpoint = store.session.checkpoint
    pending = checkpoint.pending_deeptutor_interaction
    if drift == "source":
        checkpoint.source_ref.source_anchor["page_start"] += 1
    elif drift == "concept":
        checkpoint.concept_id = "another"
    elif drift == "interaction":
        pending["execution"]["interaction_id"] = "other"
    elif drift == "text":
        pending["task"]["source_context"] = ["other passage"]
    elif drift == "digest":
        pending["execution"]["source_sha256"] = "f" * 64
    elif drift == "capability":
        pending["execution"]["capability"] = "reading_quiz"
    elif drift == "ceiling":
        pending["execution"]["evidence_ceiling"] = "M1"
    elif drift == "submission":
        submission = DeepTutorSubmission(
            interaction_id=submission.interaction_id, question_id="q1", selected_choice_index=1,
        )
    elif drift == "authority":
        pending["task"]["automatic_mastery_credit"] = True
    elif drift == "status":
        store.session = store.session.complete()
    else:
        pending["task"]["routing_action"] = "verify_current_evidence"
    with pytest.raises(ValueError, match="checkpoint"):
        bridge.submit(session_id="session-1", submission=submission)
    assert store.trace == ["read"] and not store.events


@pytest.mark.parametrize("command", ["start", "continue"])
def test_bootstrap_preserves_pending_interaction_until_exact_submission(command):
    from medical_learning_system.hoc90.bootstrap import Hoc90Command
    from medical_learning_system.hoc90.runtime_service import Hoc90RuntimeService

    store, bridge, submission = interrupted_fixture(True)
    store.load_resumable_session = lambda: store.session
    store.get_active_blueprint = lambda: None
    checkpoint = store.session.checkpoint.model_copy(deep=True)
    resumed = Hoc90RuntimeService(store).bootstrap(Hoc90Command(command))
    assert resumed.resumed and resumed.session.checkpoint == checkpoint
    assert resumed.session.status.value == "paused" and store.session.status.value == "paused"
    saved = bridge.submit(session_id="session-1", submission=submission)
    assert store.events == [saved]
    assert store.trace == ["read", "commit", "read"]
    assert store.session.checkpoint.pending_deeptutor_interaction is None


def test_active_with_unresolved_deeptutor_is_a_conflict():
    from medical_learning_system.hoc90.bootstrap import Hoc90Command
    from medical_learning_system.hoc90.runtime_service import Hoc90BootstrapError, Hoc90RuntimeService

    store, bridge, submission = interrupted_fixture(True)
    store.session = store.session.resume()
    store.load_resumable_session = lambda: store.session
    store.get_active_blueprint = lambda: None
    with pytest.raises(Hoc90BootstrapError, match="pending interaction"):
        Hoc90RuntimeService(store).bootstrap(Hoc90Command.CONTINUE)
    with pytest.raises(ValueError, match="checkpoint"):
        bridge.submit(session_id="session-1", submission=submission)
    assert store.trace == ["read"] and not store.events


def test_bootstrap_cli_never_emits_passages_or_private_keys(monkeypatch, capsys):
    import json
    from types import SimpleNamespace

    from medical_learning_system.cli import hoc90_bootstrap as cli

    store, _, submission = interrupted_fixture(True)
    store.load_resumable_session = lambda: store.session
    store.get_active_blueprint = lambda: None
    pending = store.session.checkpoint.pending_deeptutor_interaction
    pending["private_evaluation"]["answer_key"] = {"private": 3}
    args = SimpleNamespace(command="continue", approved_curriculum_position=None)
    monkeypatch.setattr(cli, "_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(cli, "build_supabase_client", lambda: object())
    monkeypatch.setattr(cli, "SupabaseLearningStateStore", lambda client: store)
    cli.main()
    output = capsys.readouterr().out
    assert json.loads(output)["pending_interaction_id"] == submission.interaction_id
    assert "private" not in output and "verified fixture" not in output
    assert "pending_deeptutor_interaction" not in output
    assert pending["private_evaluation"]["answer_key"] == {"private": 3}
