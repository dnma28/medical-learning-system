"""Offline profile, routing and handoff checks with synthetic data only."""
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import yaml

try:
    import tomllib
except ImportError:
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / ".codex" / "agents"
SKILL = ROOT / ".codex/skills/hoc90-agent-team/SKILL.md"
CONTRACT = ROOT / "docs/HOC90_AGENT_TEAM.md"
LEARNER = {
    "hoc90_source_scholar", "hoc90_mechanism_tutor", "hoc90_socratic_examiner",
    "hoc90_curriculum_planner", "hoc90_clinical_reasoner", "hoc90_medical_reviewer",
}
ENGINEERING = {"system_architect", "quality_engineer"}
EXISTING = {"source_evidence_worker", "implementation_engineer", "independent_reviewer"}


def _profiles():
    profiles = {}
    for path in AGENTS.glob("*.toml"):
        profile = tomllib.loads(path.read_text(encoding="utf-8"))
        name = profile["name"]
        assert name not in profiles, f"Duplicate profile: {name}"
        profiles[name] = profile
    return profiles


@unittest.skipIf(tomllib is None, "stdlib TOML parser requires Python 3.11+")
class TestHoc90AgentTeam(unittest.TestCase):
    def test_expected_profiles_are_unique_and_preserve_existing_roles(self):
        self.assertTrue(LEARNER | ENGINEERING | EXISTING <= _profiles().keys())

    def test_new_profiles_are_read_only_with_explicit_scope_and_handoff(self):
        profiles = _profiles()
        for name in sorted(LEARNER | ENGINEERING):
            with self.subTest(profile=name):
                profile = profiles[name]
                instructions = profile["developer_instructions"].lower()
                self.assertEqual(profile["sandbox_mode"], "read-only")
                self.assertTrue(profile["description"].strip())
                self.assertIn("agents.md", instructions)
                self.assertIn("do not spawn agents", instructions)
                self.assertTrue("learner state" in instructions or "learner-state" in instructions)
                self.assertIn("scope", instructions)
                self.assertIn("parent", instructions)
                if name in LEARNER:
                    self.assertIn("advise the parent tutor.", instructions)

    def test_agent_team_links_and_existing_concurrency_limit(self):
        for source in (SKILL, CONTRACT):
            links = re.findall(r"\]\(([^)]+)\)", source.read_text(encoding="utf-8"))
            self.assertTrue(links)
            for link in links:
                with self.subTest(source=source.name, link=link):
                    target = (source.parent / link).resolve()
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file(), link)
        contract = CONTRACT.read_text(encoding="utf-8")
        for name in LEARNER | ENGINEERING | EXISTING:
            self.assertIn(f"`{name}`", contract)
        config = tomllib.loads((ROOT / ".codex/config.toml").read_text(encoding="utf-8"))
        self.assertIs(config["agents"]["enabled"], True)
        self.assertEqual(config["agents"]["max_concurrent_threads_per_session"], 3)
        self.assertIn(
            "hoc90-agent-team/SKILL.md",
            (ROOT / "docs/AGENT_STACK.md").read_text(encoding="utf-8"),
        )


class TestTeamHandoff(unittest.TestCase):
    """Exercise the existing contracts on synthetic inputs, with no live store."""

    def test_entry_points_and_cross_client_fallback(self):
        entry = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(SKILL.relative_to(ROOT).as_posix(), entry)
        skill = yaml.safe_load(SKILL.read_text(encoding="utf-8").split("---", 2)[1])["description"]
        blocks = re.findall(r"```text\n(.*?)\n```", CONTRACT.read_text(encoding="utf-8"), re.S)
        self.assertEqual(len(blocks), 1)
        shared = blocks[0]
        for prompt in (skill, shared):
            for command in ("“HỌC 90”", "HỌC 90: bắt đầu", "HỌC 90: tiếp tục"):
                self.assertIn(command, prompt)
        for term in ("H90/3-chat", "SOURCE_GAP", "REVIEW_REQUIRED", "M0", "M7"):
            self.assertIn(term, shared)
        # The copyable instructions fit the documented 5,000-character
        # ChatGPT custom-instructions limit for Plus and eligible higher plans.
        self.assertLessEqual(len(shared), 5000)
        for invariant in (
            "không tự mở buổi học", "Mặc định học ngay trong chat hiện tại",
            "Chỉ dùng dot khi người học chủ động chọn",
            "đúng người học, phiên, phạm vi", "Khi mâu thuẫn",
            "chờ trả lời hay chờ nhận xét", "Nếu đã trả lời, kiểm lại nguồn",
            "Không dùng ghi nhớ chung như bằng chứng mastery",
            "Nếu thiếu quyền thì đưa phiếu trong chat",
        ):
            self.assertIn(invariant, shared)
        contract = CONTRACT.read_text(encoding="utf-8")
        for probe in ("Bare HỌC 90 in ordinary chat", "other unrelated task",
                      "Move between ordinary chats", "Conflicting checkpoints across clients"):
            self.assertIn(probe, contract)

    def test_role_table_covers_actual_router_actions_once(self):
        from medical_learning_system.learning.router import AdaptiveAction

        rows = re.findall(
            r"^\| `([A-Z_]+)` \| `([a-z0-9_]+)` \|", CONTRACT.read_text(encoding="utf-8"), re.M
        )
        self.assertCountEqual([key for key, _ in rows], [action.name for action in AdaptiveAction])
        self.assertEqual({role for _, role in rows}, LEARNER | {"active_tutor"})
        self.assertEqual(dict(rows)["VERIFY_CURRENT_EVIDENCE"], "hoc90_medical_reviewer")
        self.assertEqual(dict(rows)["REFERENCE_COVERAGE"], "active_tutor")

    def test_commands_and_interruption_use_one_session(self):
        from medical_learning_system.hoc90 import (
            BlueprintStatus, BootstrapMode, Hoc90Blueprint, Hoc90Command,
            Hoc90RuntimeService, SessionCheckpoint, SourceSpineRef,
        )

        store = Mock()
        store.load_resumable_session.return_value = None
        store.get_active_blueprint.return_value = Hoc90Blueprint(
            lesson_id="demo", status=BlueprintStatus.ACTIVE, curriculum_position="unit",
            source_spine=[SourceSpineRef(logical_source_id="demo")],
            learning_objectives=["Compare A and B"], completion_gate=["Explain independently"],
        )
        runtime = Hoc90RuntimeService(store)
        resume = runtime.bootstrap(Hoc90Command.CONTINUE)
        self.assertEqual(resume.plan.mode, BootstrapMode.NEEDS_BLUEPRINT)
        store.save_session.assert_not_called()
        start = runtime.bootstrap(Hoc90Command.START)
        self.assertTrue(start.created)
        checkpoint = SessionCheckpoint(
            question_id="q1", hint_level=2, current_branch="repair", return_to_source="demo",
            pending_deeptutor_interaction={"question": "How does A change B?"},
        )
        store.load_resumable_session.return_value = start.session.pause(checkpoint)
        for command in (Hoc90Command.START, Hoc90Command.CONTINUE):
            resumed = runtime.bootstrap(command)
            self.assertEqual(resumed.plan.mode, BootstrapMode.RESUME)
            self.assertEqual(resumed.session.session_id, start.session.session_id)
            self.assertEqual(resumed.session.checkpoint, checkpoint)

    def test_recovery_preserves_conflict_and_blocks_lower_priority_actions(self):
        from medical_learning_system.hoc90 import Hoc90RuntimeService, Hoc90Session, SourceSpineRef
        from medical_learning_system.hoc90.source_context import (
            ResolvedSourceContext, SourceContextErrorCode, SourceContextUnavailable,
        )
        from medical_learning_system.learning.router import AdaptiveAction, RetrievalEligibility

        ref = SourceSpineRef(logical_source_id="demo", source_id="A", source_map_node_id="n")
        session = Hoc90Session(topic="demo", target_outcome="explain", stages=[], source_spine=[ref])
        runtime = Hoc90RuntimeService(object())
        resolver = Mock()

        def turn(**options):
            return runtime.resolve_turn(session=session, source_context_resolver=resolver, **options)

        for code in (SourceContextErrorCode.SOURCE_GAP, SourceContextErrorCode.REVIEW_REQUIRED):
            resolver.resolve.side_effect = SourceContextUnavailable("A vs B", code=code)
            result = turn(ready_for_transfer=True)
            self.assertEqual(result.source_error_code, code)
            self.assertEqual(result.decision.action, AdaptiveAction.SOURCE_RECOVERY)
            self.assertIsNone(result.source_context)
        resolver.resolve.side_effect = None
        resolver.resolve.return_value = ResolvedSourceContext(
            source_ref=ref, evidence_ids=["demo:1"], passages=["A raises B"],
        )
        due = turn(
            session_start=True, due_retrieval_concept_ids=["unbound", "B"],
            due_eligibility={"B": RetrievalEligibility(
                source_spine=ref.routing_key, evidence_id="demo:1", freshness_required=False,
            )},
        ).decision
        self.assertEqual(due.action, AdaptiveAction.START_RETRIEVAL)
        self.assertEqual(due.target_ids, ["B"])
        self.assertEqual(due.deferred_retrievals, {"unbound": AdaptiveAction.SOURCE_RECOVERY})
        ref.freshness_required = True
        gate = turn(ready_for_transfer=True).decision
        self.assertEqual(gate.action, AdaptiveAction.VERIFY_CURRENT_EVIDENCE)
        ref.freshness_required = False
        repair = turn(weak_required_prerequisite_ids=["A"], ready_for_transfer=True).decision
        self.assertEqual(repair.action, AdaptiveAction.PREREQUISITE_REPAIR)
        self.assertEqual(repair.return_to_source_spine, ref.routing_key)
        remediation = turn(open_error_ids=["e"]).decision
        self.assertEqual(remediation.action, AdaptiveAction.ERROR_REMEDIATION)
        self.assertEqual(turn(ready_for_transfer=True).decision.action, AdaptiveAction.TRANSFER)

    def test_assistance_and_retest_cannot_manufacture_mastery(self):
        from medical_learning_system.hoc90.handoff import Assessment, blank

        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        first = blank().ask(now, "Y01", "A increases. What happens to B?")
        evidence = dict(
            reasoning="Synthetic answer", source_ref=["demo:1"], source_verified=True,
            source_seen_by_learner=False, solution_seen=False, novel=True,
            mechanism=True, conditions=True, same_concept=True,
        )
        with self.assertRaises(ValueError):
            Assessment(attempt_id=first.pending.attempt_id, result="wrong", **evidence)
        wrong = first.record(now, Assessment(
            attempt_id=first.pending.attempt_id, result="wrong",
            observed="Reversed A and B", **evidence,
        ))
        self.assertTrue(wrong.events[-1].error_open)
        probe = wrong.ask(now, "Y01", "What changes if A halves?")
        self.assertNotEqual(probe.pending.question_id, first.pending.question_id)
        hinted = probe.hint(now, "Compare the direction.")
        self.assertEqual(hinted.events, wrong.events)
        assisted = hinted.record(now, Assessment(
            attempt_id=hinted.pending.attempt_id, result="explain", **evidence,
        ))
        self.assertEqual(assisted.events[-1].result, "assisted")
        self.assertTrue(assisted.events[-1].error_open)
        self.assertTrue(all(event.level is None for event in assisted.events))
