"""Private H90/2 (workbook release 2.1) snapshots for a single chat writer.

No network, backend writes, clinical decisions or mastery projections. Keep the
original JSON, including workbook fields which this adapter does not interpret.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VIETNAM = timezone(timedelta(hours=7))
LESSON = r"^Y(0[1-9]|[1-3][0-9]|4[0-2])$"
TARGET = r"^(Y(0[1-9]|[1-3][0-9]|4[0-2])|C0[1-9])$"


class _Record(BaseModel):
    model_config = ConfigDict(strict=True, extra="allow")


class Pending(_Record):
    lesson_id: str = Field(pattern=TARGET)
    question_id: str = Field(pattern=r"\S")
    attempt_id: str = Field(pattern=r"\S")
    pending_question: str = Field(pattern=r"\S")
    stage: Literal["ask", "feedback"]
    hint_level: int = Field(ge=0, le=3)
    hints_given: list[str]
    solution_seen: bool
    source_seen_by_learner: bool
    depth: int = Field(ge=1, le=5)
    draft: str = ""
    seen_before: bool = False

    @model_validator(mode="after")
    def match_hints(self):
        if len(self.hints_given) != self.hint_level:
            raise ValueError("inconsistent hint history")
        return self


class Event(_Record):
    id: str = Field(pattern=r"\S")
    lesson_id: str = Field(pattern=TARGET)
    question_id: str = Field(pattern=r"\S")
    date: str
    due: str
    kind: Literal["choice", "free"]
    result: Literal["wrong", "assisted", "recognition", "explain", "repeat", "unverified"]
    hint_level: int = Field(ge=0, le=3)
    source_seen_by_learner: bool
    solution_seen: bool
    delayed: bool
    error_open: bool
    streak: int = Field(ge=0, le=5)
    source_ref: list[str] | str | None = None
    source_verified: bool | None = None
    question: str | None = None
    hints_given: list[str] | None = None
    pending_draft: str | None = None
    reasoning: str | None = None
    level: int | None = Field(default=None, ge=0, le=7)

    @field_validator("date", "due")
    @classmethod
    def check_day(cls, value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("expected ISO calendar date")
        return value

    @model_validator(mode="after")
    def check_kind(self):
        if self.due < self.date:
            raise ValueError("review date predates attempt")
        if (self.kind == "choice" and self.result == "explain") or (
            self.kind == "free" and self.result in {"recognition", "repeat"}
        ):
            raise ValueError("inconsistent attempt type")
        return self


class Connection(_Record):
    a: str = Field(pattern=LESSON)
    b: str = Field(pattern=LESSON)
    note: str


class Handoff(_Record):
    format: Literal["H90/2"]
    release: Literal["2.1"]
    session_id: str = Field(pattern=r"\S")
    revision: int = Field(ge=0, le=2**53 - 1)
    updated_at: str | None
    timezone: Literal["Asia/Ho_Chi_Minh"]
    storage: str
    status: Literal["NEW", "ACTIVE", "FEEDBACK", "PAUSED", "IDLE"]
    minutes: Literal[10, 25, 45, 90]
    focus: str = Field(pattern=LESSON)
    pending: Pending | None
    stack: list[Pending]
    events: list[Event]
    connections: list[Connection]

    @model_validator(mode="after")
    def check_history(self):
        if self.updated_at is None:
            if self.revision or self.events or self.pending or self.stack or self.connections:
                raise ValueError("only a blank snapshot may omit its timestamp")
        elif datetime.fromisoformat(self.updated_at.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("timestamp must include a timezone")
        if self.events and self.events[-1].date > _day(_instant(self.updated_at)).isoformat():
            raise ValueError("event newer than snapshot")
        history = {e.id: e for e in self.events}
        if len(history) != len(self.events):
            raise ValueError("duplicate event ID")
        if any(a.date > b.date for a, b in zip(self.events, self.events[1:])):
            raise ValueError("events out of order")
        if self.stack and not self.pending:
            raise ValueError("orphaned return stack")
        active = self.stack + ([self.pending] if self.pending else [])
        if len({p.lesson_id for p in active}) != len(active) or len(
            {p.attempt_id for p in active}
        ) != len(active):
            raise ValueError("duplicate branch or attempt")
        for p in active:
            event = history.get(p.attempt_id)
            if p.stage == "ask" and event:
                raise ValueError("answered attempt cannot be asked again")
            if p.stage == "feedback" and (
                not p.solution_seen
                or not event
                or event.kind != "choice"
                or (event.lesson_id, event.question_id) != (p.lesson_id, p.question_id)
            ):
                raise ValueError("unbound workbook feedback")
        return self

    def snapshot(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude_unset=True)

    def check_against(self, previous: Handoff) -> None:
        """Reject conflicting or older snapshots. Never merge or replace a file."""
        if self.session_id != previous.session_id or self.revision < previous.revision:
            raise ValueError("different session or stale revision")
        if self.revision == previous.revision and self.snapshot() != previous.snapshot():
            raise ValueError("conflicting snapshots at the same revision")
        if self.snapshot()["events"][: len(previous.events)] != previous.snapshot()["events"]:
            raise ValueError("event history diverged")
        if (
            self.snapshot()["connections"][: len(previous.connections)]
            != previous.snapshot()["connections"]
        ):
            raise ValueError("connections diverged")
        active = self.stack + ([self.pending] if self.pending else [])
        by_id = {p.attempt_id: p for p in active}
        recorded = {e.id: e for e in self.events}
        for p in previous.stack + ([previous.pending] if previous.pending else []):
            active_item = by_id.get(p.attempt_id)
            if p.stage == "feedback":
                # Finishing feedback may remove the item, but a retained item
                # must still carry the exact previously reviewed selection.
                if active_item and active_item.model_dump(exclude_unset=True) != p.model_dump(
                    exclude_unset=True
                ):
                    raise ValueError("workbook feedback changed")
                continue
            new = active_item or recorded.get(p.attempt_id)
            if not new or (new.lesson_id, new.question_id) != (p.lesson_id, p.question_id):
                raise ValueError("unanswered attempt disappeared or changed identity")
            if isinstance(new, Pending) and (
                new.pending_question != p.pending_question
                or new.hints_given[: p.hint_level] != p.hints_given
            ):
                raise ValueError("question or hint history changed")
            if isinstance(new, Event):
                if new.kind == "choice":
                    # The workbook choice event omits the original prompt and
                    # hints. Verify its intermediate feedback snapshot first.
                    raise ValueError("intermediate workbook feedback required")
                if (
                    new.question != p.pending_question
                    or new.hints_given is None
                    or len(new.hints_given) != new.hint_level
                    or new.hints_given[: p.hint_level] != p.hints_given
                    or new.pending_draft != p.draft
                    or not new.reasoning
                    or not new.reasoning.strip()
                ):
                    raise ValueError("recorded question, draft or hints changed")
            if isinstance(new, Pending) and new.stage == "feedback":
                choice = recorded[p.attempt_id]
                if (
                    choice.hint_level < p.hint_level
                    or (p.solution_seen and not choice.solution_seen)
                    or (p.source_seen_by_learner and not choice.source_seen_by_learner)
                ):
                    raise ValueError("choice event lost assistance history")
            if (
                new.hint_level < p.hint_level
                or (p.solution_seen and not new.solution_seen)
                or (p.source_seen_by_learner and not new.source_seen_by_learner)
            ):
                raise ValueError("assistance history lost")
        if previous.updated_at and (
            not self.updated_at or _instant(self.updated_at) < _instant(previous.updated_at)
        ):
            raise ValueError("timestamp moved backwards")

    def summary(self, today: date, *, show_question: bool = False) -> dict:
        """Small allowlist for the tutor. Private evaluator data stays out of the view."""
        latest = {e.lesson_id: e for e in self.events}
        due = sorted(
            (e for e in latest.values() if e.due <= today.isoformat()),
            key=lambda e: (not e.error_open, e.due, e.lesson_id),
        )
        p = self.pending
        result = {
            "session_id": self.session_id,
            "revision": self.revision,
            "lesson_id": p.lesson_id if p else self.focus,
            "next": p.stage if p else ("review" if due else "choose"),
            "last_event": self.events[-1].id if self.events else None,
            "due_requires_source_check": [e.lesson_id for e in due],
            "open_errors": sorted(e.lesson_id for e in latest.values() if e.error_open),
            "return_to": [item.lesson_id for item in reversed(self.stack)],
        }
        if p:
            result.update(
                question_id=p.question_id,
                attempt_id=p.attempt_id,
                hint_level=p.hint_level,
                depth=p.depth,
                source_seen_by_learner=p.source_seen_by_learner,
                solution_seen=p.solution_seen,
            )
            if show_question and p.stage == "ask":
                result["pending_question"] = p.pending_question
        return result

    def change(self, now: datetime, **values) -> Handoff:
        if now.tzinfo is None:
            raise ValueError("timezone required")
        updated = Handoff.model_validate(
            {
                **self.snapshot(),
                **values,
                "updated_at": now.isoformat(),
                "revision": self.revision + 1,
                "storage": "chat_only",
            }
        )
        updated.check_against(self)
        return updated

    def ask(self, now: datetime, lesson: str, question: str) -> Handoff:
        """Push a GPT-authored question. Reserve workbook R identifiers for its own bank."""
        if self.pending and self.pending.lesson_id == lesson:
            raise ValueError("resume the pending question first")
        attempt = uuid4().hex
        # Stable across attempts, including case/whitespace changes. A reviewer
        # still has to judge whether a paraphrase actually tests a new variant.
        qid = _gpt_question_id(lesson, question)
        pending = {
            "lesson_id": lesson,
            "question_id": qid,
            "pending_question": question,
            "attempt_id": attempt,
            "stage": "ask",
            "depth": 1,
            "hint_level": 0,
            "hints_given": [],
            "draft": "",
            "started_on": _day(now).isoformat(),
            "solution_seen": False,
            "source_seen_by_learner": False,
            "seen_before": any(e.question_id == qid for e in self.events),
        }
        stack = self.stack + ([self.pending] if self.pending else [])
        focus = lesson if not stack and lesson.startswith("Y") else self.focus
        return self.change(now, pending=pending, stack=stack, status="ACTIVE", focus=focus)

    def hint(self, now: datetime, text: str, *, reveals_solution: bool = False) -> Handoff:
        p = self.pending
        if not p or p.stage != "ask" or p.hint_level == 3 or not text.strip():
            raise ValueError("hint unavailable")
        updated = p.model_dump(exclude_unset=True)
        updated.update(
            hint_level=p.hint_level + 1,
            hints_given=[*p.hints_given, text],
            solution_seen=p.solution_seen or reveals_solution or p.hint_level == 2,
        )
        return self.change(now, pending=updated)

    def record(self, now: datetime, assessment: Assessment) -> Handoff:
        """Append an explicitly reviewed free response. The workbook owns choice feedback."""
        p = self.pending
        if not p or p.stage != "ask" or assessment.attempt_id != p.attempt_id:
            raise ValueError("no matching open attempt")
        if p.question_id != _gpt_question_id(p.lesson_id, p.pending_question):
            raise ValueError("use the workbook to answer a bank question")
        day = _day(now)
        history = [e for e in self.events if e.lesson_id == p.lesson_id]
        prior = history[-1] if history else None
        prior_verified = bool(prior and prior.source_ref and prior.source_verified is True)
        seen = p.solution_seen or assessment.solution_seen
        opened = p.source_seen_by_learner or assessment.source_seen_by_learner
        aided = seen or opened or p.hint_level > 0
        result = assessment.result
        if not assessment.source_verified or not assessment.source_ref:
            result = "unverified"
        elif result == "explain" and aided:
            result = "assisted"
        elif result == "explain" and (
            p.seen_before
            or not assessment.novel
            or not assessment.mechanism
            or not assessment.conditions
            or any(e.question_id == p.question_id for e in history)
        ):
            result = "unverified"
        delayed = bool(
            result == "explain"
            and assessment.same_concept
            and prior
            and prior.date < day.isoformat()
            and prior.result != "unverified"
            and prior.kind == "free"
            and prior_verified
        )
        streak = 0
        if result == "explain":
            streak = 1
            if (
                assessment.same_concept
                and prior
                and prior_verified
                and prior.kind == "free"
                and prior.result == "explain"
            ):
                streak = min(5, max(1, prior.streak) + int(delayed))
        due = day + timedelta(days=(1, 3, 7, 14, 30)[max(0, streak - 1)])
        if result == "unverified" and prior:
            streak = prior.streak
            due = max(day, date.fromisoformat(prior.due))
        event = {
            "id": p.attempt_id,
            "lesson_id": p.lesson_id,
            "question_id": p.question_id,
            "date": day.isoformat(),
            "recorded_at": now.isoformat(),
            "question": p.pending_question,
            "hints_given": p.hints_given,
            "pending_draft": p.draft,
            "next_probe": assessment.next_probe,
            "source_verified": bool(assessment.source_verified and assessment.source_ref),
            "same_concept": assessment.same_concept,
            "novel": assessment.novel,
            "mechanism": assessment.mechanism,
            "conditions": assessment.conditions,
            "kind": "free",
            "result": result,
            "hint_level": p.hint_level,
            "solution_seen": seen,
            "source_seen_by_learner": opened,
            "delayed": delayed,
            "streak": streak,
            "due": due.isoformat(),
            "error_open": bool(result == "wrong" or (prior and prior.error_open)),
            "repaired": False,
            "correction": assessment.correction,
            "observed": assessment.observed if result == "wrong" else "",
            "reasoning": assessment.reasoning,
            "source_ref": assessment.source_ref,
            "level": None,
        }
        return self._return(now, [*self.events, event])

    def _return(self, now: datetime, events: list) -> Handoff:
        p = self.stack[-1] if self.stack else None
        return self.change(
            now,
            pending=p,
            stack=self.stack[:-1],
            events=events,
            status=("FEEDBACK" if p.stage == "feedback" else "ACTIVE") if p else "IDLE",
        )

    def finish_feedback(self, now: datetime) -> Handoff:
        if not self.pending or self.pending.stage != "feedback":
            raise ValueError("no workbook feedback to finish")
        return self._return(now, self.events)


class Assessment(BaseModel):
    """The caller checks actual evidence, source support and clinical currency first."""

    model_config = ConfigDict(strict=True, extra="forbid")
    attempt_id: str = Field(pattern=r"\S")
    reasoning: str = Field(pattern=r"\S")
    result: Literal["wrong", "explain", "assisted", "unverified"]
    source_ref: list[str]
    source_verified: bool
    same_concept: bool = False
    source_seen_by_learner: bool
    solution_seen: bool
    novel: bool = False
    mechanism: bool = False
    conditions: bool = False
    observed: str = ""
    correction: str = ""
    next_probe: str = ""

    @model_validator(mode="after")
    def check_refs(self):
        if any(not s.strip() for s in self.source_ref):
            raise ValueError("source references must be non-empty")
        if (
            self.source_verified
            and self.source_ref
            and self.result == "wrong"
            and not self.observed.strip()
        ):
            raise ValueError("a recorded error needs an observation")
        return self


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _gpt_question_id(lesson: str, question: str) -> str:
    normalized = " ".join(unicodedata.normalize("NFKC", question).casefold().split())
    return f"{lesson}-G-{sha256(normalized.encode()).hexdigest()[:20]}"


def _day(now: datetime) -> date:
    if now.tzinfo is None:
        raise ValueError("timezone required")
    return now.astimezone(VIETNAM).date()


def blank(minutes: int = 25) -> Handoff:
    return Handoff(
        format="H90/2",
        release="2.1",
        session_id=uuid4().hex,
        revision=0,
        updated_at=None,
        timezone="Asia/Ho_Chi_Minh",
        storage="chat_only",
        status="NEW",
        minutes=minutes,
        focus="Y01",
        pending=None,
        stack=[],
        events=[],
        connections=[],
    )


def parse_json(raw: str) -> dict:
    def unique(pairs):
        result = dict(pairs)
        if len(pairs) != len(result):
            raise ValueError("duplicate JSON key")
        return result

    def invalid(value):
        raise ValueError("invalid JSON number")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def load_snapshot(raw: str) -> Handoff:
    return Handoff.model_validate(parse_json(raw))
