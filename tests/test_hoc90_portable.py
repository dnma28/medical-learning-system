"""Offline references for the connector-first entry, not a hosted trigger test."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TestHoc90PortableEntry(unittest.TestCase):
    def test_root_entry_is_discoverable(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        team = (ROOT / "docs/HOC90_AGENT_TEAM.md").read_text(encoding="utf-8")
        self.assertIn("](HOC90.md)", readme)
        self.assertIn("](../HOC90.md)", team)
        entry = (ROOT / "HOC90.md").read_text(encoding="utf-8")
        self.assertIn("HỌC 90", entry)
        self.assertIn("https://github.com/dnma28/medical-learning-system/blob/main/HOC90.md", entry)
        self.assertIn("H90/PORTABLE-1", entry)

    def test_existing_contracts_resolve(self):
        entry = (ROOT / "HOC90.md").read_text(encoding="utf-8")
        links = re.findall(r"\]\(([^)]+)\)", entry)
        required = {
            "AGENTS.md",
            "docs/HOC90_AGENT_TEAM.md",
            ".codex/skills/hoc90-tutor-harness/SKILL.md",
            "docs/HOC90_DRIVE_FIRST.md",
            "docs/HOC90_COMMAND_RUNTIME.md",
            "docs/CHAT_RESPONSE_CONTINUITY.md",
        }
        self.assertTrue(required <= set(links))
        for link in links:
            with self.subTest(link=link):
                target = (ROOT / link).resolve()
                self.assertTrue(target.is_relative_to(ROOT) and target.is_file())

    def test_chat_is_default_across_entry_points(self):
        for path in ("HOC90.md", "docs/HOC90_AGENT_TEAM.md"):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding="utf-8")
                self.assertIn("Mặc định học ngay trong chat hiện tại", text)
                self.assertIn("Chỉ dùng dot khi người học chủ động chọn", text)

    def test_synthetic_probe_matrix_is_complete(self):
        entry = (ROOT / "HOC90.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^\| P(\d+):", entry, re.MULTILINE),
                         [str(n) for n in range(1, 13)])

    def test_teaching_guidance_reaches_portable_and_chat(self):
        entry = (ROOT / "HOC90.md").read_text(encoding="utf-8")
        team = (ROOT / "docs/HOC90_AGENT_TEAM.md").read_text(encoding="utf-8")
        shared = team.split("```text", 1)[1].split("```", 1)[0]
        for instructions in (entry.split("### 3.")[1].split("### 4.")[0], shared):
            for cue in ("Purpose-first", "Feynman", "teach-back", "chỉ giảng"):
                self.assertIn(cue, instructions)
        self.assertIn("chỗ phép so sánh không còn đúng", shared)
