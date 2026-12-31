"""The console may return an interaction ID but never its private payload."""

import json
from types import SimpleNamespace

import pytest

from medical_learning_system.cli import hoc90_bootstrap as cli
from medical_learning_system.hoc90.session import Hoc90Session, SessionCheckpoint, SessionStage


@pytest.mark.parametrize("command", ["start", "continue"])
@pytest.mark.parametrize("interaction_id", ["test-id", {"answer_key": "private"}, ["private"], None, ""])
def test_redact_pending_data_without_mutating_checkpoint(command, interaction_id, monkeypatch, capsys):
    pending = {
        "interaction_id": interaction_id, "task": {"source_context": ["private source"]},
        "private_evaluation": {"answer_key": {"q1": 1}},
    }
    existing = Hoc90Session(
        topic="Example", target_outcome="Explain a mechanism",
        stages=[SessionStage(name="whole", minutes=90, objective="Practice")],
    ).start().pause(SessionCheckpoint(hint_level=1, pending_deeptutor_interaction=pending))
    store = SimpleNamespace(
        load_resumable_session=lambda: existing,
        get_active_blueprint=lambda: None,
        save_session=lambda session: session,
    )
    args = SimpleNamespace(command=command, approved_curriculum_position=None)
    monkeypatch.setattr(cli, "_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(cli, "build_supabase_client", lambda: object())
    monkeypatch.setattr(cli, "SupabaseLearningStateStore", lambda client: store)
    cli.main()
    text = capsys.readouterr().out
    output = json.loads(text)
    if interaction_id == "test-id":
        assert output["pending_interaction_id"] == interaction_id
    else:
        assert "pending_interaction_id" not in output
    assert output["session"]["checkpoint"]["hint_level"] == 1
    assert "private" not in text and "answer_key" not in text
    assert "pending_deeptutor_interaction" not in text
    assert existing.checkpoint.pending_deeptutor_interaction == pending
