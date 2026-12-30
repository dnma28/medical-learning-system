"""Offline profile and coordination-reference integrity, not live agent behavior."""
import re
import unittest
from pathlib import Path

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
