"""Synthetic workbook/chat interoperability only. No learner data or cloud calls."""

import io
import json
from datetime import datetime, timedelta, timezone

import pytest

from medical_learning_system.cli.hoc90_handoff import main, save_new
from medical_learning_system.hoc90.handoff import Assessment, blank, load_snapshot

START = datetime(2026, 2, 1, 16, 55, tzinfo=timezone.utc)
NEXT = START + timedelta(days=1)
QUESTION = "Dự đoán chiều dòng và giải thích vì sao?"


def ask():
    return blank().ask(START, "Y19", QUESTION)


def response(s, **changes):
    return Assessment.model_validate(
        {
            "attempt_id": s.pending.attempt_id,
            "reasoning": "Private first attempt",
            "source_ref": ["K19"],
            "source_verified": True,
            "source_seen_by_learner": False,
            "solution_seen": False,
            "novel": True,
            "mechanism": True,
            "conditions": True,
            "result": "explain",
            **changes,
        }
    )


def test_nested_resume_round_trip_is_lossless_and_answer_free(tmp_path):
    raw = ask().hint(START, "xét hai phía").snapshot()
    raw["pending"].update(draft="private", flip=True, private_evaluation={"answer": "private"})
    raw["vendor"] = {"feature": [1, "unparsed"]}
    study = load_snapshot(json.dumps(raw))
    nested = study.ask(START, "Y11", "Branch").ask(START, "Y01", "Nested")
    paused = nested.change(START, status="PAUSED")
    path = tmp_path / "checkpoint.json"
    save_new(path, paused)
    assert json.loads(path.read_text())["vendor"] == raw["vendor"]
    resumed = load_snapshot(path.read_text()).change(START, status="ACTIVE")
    assert not resumed.events
    assert resumed.summary(START.date())["return_to"] == ["Y11", "Y19"]
    for expected in ("Y11", "Y19"):
        resumed = resumed.record(START, response(resumed))
        assert resumed.pending.lesson_id == expected
    assert resumed.pending == study.pending
    view = resumed.summary(START.date(), show_question=True)
    assert view["pending_question"] == QUESTION and view["hint_level"] == 1
    assert "private" not in json.dumps(view).lower()
    assert not any(e.level is not None for e in resumed.events)
    with pytest.raises(FileExistsError):
        save_new(path, resumed)
    assert load_snapshot(path.read_text()) == paused


@pytest.mark.parametrize(
    "key,value",
    [
        ("minutes", 17),
        ("format", "H90/3"),
        ("release", "3.0"),
        ("revision", True),
        ("focus", "Y43"),
        ("updated_at", "2026-01-01T00:00:00"),
        ("updated_at", None),
    ],
)
def test_rejects_invalid_shape(key, value):
    with pytest.raises(ValueError):
        load_snapshot(json.dumps({**ask().snapshot(), key: value}))
    with pytest.raises(ValueError):
        load_snapshot('{"events": [], "events": []}')


def test_conflicts_replays_and_history_rewrite_do_not_mutate_prior_snapshot():
    s = ask()
    a = response(s)
    done = s.record(START, a)
    done.check_against(s)
    done.check_against(load_snapshot(json.dumps(done.snapshot())))
    with pytest.raises(ValueError):
        done.record(START, a)
    other = s.record(START, response(s, result="wrong", observed="reversed direction"))
    with pytest.raises(ValueError):
        other.check_against(done)
    with pytest.raises(ValueError):
        other.change(NEXT, status="PAUSED").check_against(done)
    with pytest.raises(ValueError):
        s.check_against(done)
    with pytest.raises(ValueError):
        done.check_against(ask())
    with pytest.raises(ValueError):
        done.change(NEXT, events=done.events * 2)
    with pytest.raises(ValueError):
        done.change(NEXT, pending=s.pending)
    assert s.events == [] and len(done.events) == 1


@pytest.mark.parametrize(
    ("fields", "result"),
    [
        ({"solution_seen": True}, "assisted"),
        ({"source_seen_by_learner": True}, "assisted"),
        ({"source_ref": []}, "unverified"),
        ({"novel": False}, "unverified"),
        ({"mechanism": False}, "unverified"),
        ({"conditions": False}, "unverified"),
        ({"source_verified": False, "result": "wrong"}, "unverified"),
    ],
)
def test_no_delayed_credit_or_false_error(fields, result):
    s = ask()
    later = s.record(START, response(s)).ask(NEXT, "Y19", "different question")
    event = later.record(NEXT, response(later, same_concept=True, **fields)).events[-1]
    assert event.result == result
    assert not event.delayed and not event.error_open and event.level is None


def test_day_boundary_and_review_order_only_no_mastery():
    s = ask()
    study = s.record(START, response(s))
    assert study.events[0].due == "2026-02-02"
    attempt = study.ask(START, "Y19", "second")
    same_day = attempt.record(START, response(attempt, same_concept=True))
    assert not same_day.events[-1].delayed
    assert same_day.events[-1].streak == 1
    # Local midnight crossed, still the same UTC date.
    t = START + timedelta(minutes=10)
    different = same_day.ask(t, "Y19", "new context")
    assert not different.record(t, response(different)).events[-1].delayed
    later = different.record(t, response(different, same_concept=True))
    event = later.events[-1]
    assert event.delayed and event.due == "2026-02-05" and event.level is None
    branch = later.ask(t, "Y01", "check")
    done = branch.record(t, response(branch, result="wrong", observed="units"))
    assert done.summary(NEXT.date())["due_requires_source_check"] == []
    assert done.summary((NEXT + timedelta(days=4)).date())["due_requires_source_check"] == [
        "Y01",
        "Y19",
    ]
    retest = done.ask(NEXT, "Y01", "retest")
    assert retest.record(NEXT, response(retest)).events[-1].error_open


def test_feedback_is_never_reasked_and_cannot_be_recorded_twice():
    s = ask()
    done = s.record(START, response(s))
    raw = done.snapshot()
    raw["events"][0].update(kind="choice", result="recognition")
    raw["pending"] = dict(s.pending.model_dump(), stage="feedback", solution_seen=True)
    raw["status"] = "PAUSED"
    restored = load_snapshot(json.dumps(raw))
    assert "pending_question" not in restored.summary(START.date(), show_question=True)
    with pytest.raises(ValueError):
        restored.record(START, response(restored))
    assert restored.finish_feedback(START).events == restored.events
    raw["pending"]["question_id"] = "mismatch"
    with pytest.raises(ValueError):
        load_snapshot(json.dumps(raw))


def test_unknown_support_cannot_become_independent():
    s = ask()
    for i in range(3):
        s = s.hint(START, f"step {i}")
    assert s.pending.solution_seen
    with pytest.raises(ValueError):
        s.hint(START, "too much")
    assert s.record(START, response(s)).events[-1].result == "assisted"
    raw = s.snapshot()
    del raw["pending"]["solution_seen"]
    with pytest.raises(ValueError):
        load_snapshot(json.dumps(raw))


def test_cli_pause_resume_retry_and_bad_inputs(tmp_path, monkeypatch, capsys):
    def run(args, content=""):
        monkeypatch.setattr("sys.stdin", io.StringIO(content))
        return main([str(x) for x in args])

    a, b, c, d, e = [tmp_path / f"{i}.json" for i in range(5)]
    assert run(["start", "--lesson", "Y19", "--out", a], QUESTION) == 0
    assert run(["hint", a, "--out", b], "hint") == 0
    assert run(["pause", b, "--out", c]) == 0
    assert run(["inspect", c, "--previous", b]) == 0
    assert QUESTION not in capsys.readouterr().out
    assert run(["resume", c, "--out", d, "--previous", c]) == 0
    assert json.loads(capsys.readouterr().out)["pending_question"] == QUESTION
    answer = response(load_snapshot(d.read_text())).model_dump_json()
    assert run(["record", d, "--out", e], answer) == 0
    assert run(["record", d, "--out", e], answer) == 1
    assert run(["record", e, "--out", a], answer) == 1
    assert run(["inspect", a, "--previous", e]) == 1
    assert run(["record", d, "--out", a], '{"id":"PRIVATE INPUT"}') == 1
    captured = capsys.readouterr()
    assert "PRIVATE INPUT" not in captured.err and "Private first" not in captured.out
    assert len(load_snapshot(e.read_text()).events) == 1


def test_pending_identity_and_hint_history_cannot_be_erased_on_import():
    s = ask().hint(START, "clue")
    for changes in (
        {"pending_question": "different"},
        {"hints_given": ["new clue"]},
        {"hint_level": 0, "hints_given": []},
        {"attempt_id": "new"},
    ):
        with pytest.raises(ValueError):
            s.change(NEXT, pending={**s.pending.model_dump(), **changes})
    with pytest.raises(ValueError):
        s.change(NEXT, pending=None, status="IDLE")


def test_repeated_question_has_distinct_attempt_and_no_delayed_credit():
    s = ask()
    later = s.record(START, response(s)).ask(NEXT, "Y19", "  " + QUESTION.upper() + "  ")
    assert later.pending.question_id == s.pending.question_id
    assert later.pending.attempt_id != s.pending.attempt_id
    event = later.record(NEXT, response(later, same_concept=True)).events[-1]
    assert event.result == "unverified" and not event.delayed and event.level is None


def test_missing_source_does_not_close_error_or_mark_new_mistake():
    s = ask()
    wrong = s.record(START, response(s, result="wrong", observed="first gap"))
    branch = wrong.ask(NEXT, "Y19", "fresh")
    event = branch.record(NEXT, response(branch, result="wrong", source_verified=False)).events[-1]
    assert event.error_open and event.result == "unverified"
    assert event.observed == "" and event.level is None


def test_private_event_keeps_the_original_prompt_and_review_context():
    s = ask().hint(START, "hint text")
    saved = s.record(START, response(s, next_probe="check dimensions"))
    event = load_snapshot(json.dumps(saved.snapshot())).snapshot()["events"][0]
    assert event["question"] == QUESTION and event["hints_given"] == ["hint text"]
    assert event["recorded_at"] == START.isoformat() and event["source_verified"]
    assert event["reasoning"] == "Private first attempt"
    assert event["next_probe"] == "check dimensions"
    assert event["result"] == "assisted" and "question" not in saved.summary(NEXT.date())


def test_retained_feedback_cannot_be_rewritten_even_at_a_new_revision():
    s = ask()
    done = s.record(START, response(s))
    raw = done.snapshot()
    raw["events"][0].update(kind="choice", result="recognition")
    raw["pending"] = dict(
        s.pending.model_dump(), stage="feedback", solution_seen=True, selection="original"
    )
    raw["status"] = "PAUSED"
    feedback = load_snapshot(json.dumps(raw))
    for patch in ({"pending_question": "changed"}, {"selection": "changed"}, {"draft": "new"}):
        with pytest.raises(ValueError, match="feedback changed"):
            feedback.change(NEXT, pending={**raw["pending"], **patch})
    closed = feedback.finish_feedback(NEXT)
    closed.check_against(feedback)
    assert closed.pending is None and closed.events == feedback.events


def test_answered_attempt_must_bind_to_the_previous_prompt_hint_and_draft():
    s = ask().hint(START, "clue")
    s = s.change(START, pending={**s.snapshot()["pending"], "draft": "draft before submit"})
    done = s.record(NEXT, response(s))
    event = done.snapshot()["events"][0]
    assert event["pending_draft"] == "draft before submit"
    assert event["reasoning"] == "Private first attempt"
    for patch in (
        {"question": "other prompt"},
        {"hints_given": ["different clue"]},
        {"hints_given": None},
        {"pending_draft": "lost draft"},
        {"reasoning": None},
    ):
        altered = load_snapshot(json.dumps({**done.snapshot(), "events": [{**event, **patch}]}))
        with pytest.raises(ValueError, match="recorded question"):
            altered.check_against(s)
    # The first submitted reasoning is immutable after it enters event history.
    altered = load_snapshot(
        json.dumps(
            {
                **done.snapshot(),
                "revision": done.revision + 1,
                "events": [{**event, "reasoning": "rewritten answer"}],
            }
        )
    )
    with pytest.raises(ValueError, match="event history diverged"):
        altered.check_against(done)


@pytest.mark.parametrize("marker", [None, False])
def test_prior_free_event_must_explicitly_verify_source_for_delayed_credit(marker):
    s = ask()
    raw = s.record(START, response(s)).snapshot()
    if marker is None:
        raw["events"][0].pop("source_verified")
    else:
        raw["events"][0]["source_verified"] = marker
    raw["events"][0]["streak"] = 4
    imported = load_snapshot(json.dumps(raw))
    later = imported.ask(NEXT, "Y19", "different question")
    event = later.record(NEXT, response(later, same_concept=True)).events[-1]
    assert not event.delayed and event.streak == 1 and event.level is None


def test_workbook_bank_question_requires_workbook_feedback():
    raw = ask().snapshot()
    raw["pending"]["question_id"] = "Y19-R1"
    s = load_snapshot(json.dumps(raw))
    with pytest.raises(ValueError, match="workbook"):
        s.record(START, response(s))
    # A legacy choice event can be checked against an ask snapshot only if
    # the intermediate original feedback context is present.
    regular = ask()
    scored = regular.record(START, response(regular)).snapshot()
    scored["events"][0].update(
        kind="choice", result="recognition", question_id="Y19-R1", id=s.pending.attempt_id
    )
    scored.update(session_id=s.session_id, revision=s.revision + 1)
    scored["pending"] = dict(s.pending.model_dump(), stage="feedback", solution_seen=True)
    scored["status"] = "FEEDBACK"
    feedback = load_snapshot(json.dumps(scored))
    feedback.check_against(s)
    closed = feedback.finish_feedback(NEXT)
    closed.check_against(feedback)
    with pytest.raises(ValueError, match="intermediate workbook feedback"):
        closed.check_against(s)
