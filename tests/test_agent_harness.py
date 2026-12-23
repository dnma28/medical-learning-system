"""Offline integrity checks for the tutor's on-demand context and regression map.

These assert references remain valid, not that a model obeys instructions.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".codex/skills/hoc90-tutor-harness/SKILL.md"
PLAYBOOK = ROOT / "docs/HARNESS_EVALUATION.md"


def test_tutor_context_links_resolve_in_repo():
    entry = ROOT / "AGENTS.md"
    assert ".codex/skills/hoc90-tutor-harness/SKILL.md" in entry.read_text(encoding="utf-8")
    assert "docs/HARNESS_EVALUATION.md" in entry.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]+)\)", SKILL.read_text(encoding="utf-8"))
    assert links, "Tutor skill must link its bounded context contracts"
    for link in links:
        target = (SKILL.parent / link).resolve()
        assert target.is_relative_to(ROOT) and target.is_file(), link


def test_harness_regression_map_points_to_existing_test_functions():
    targets = re.findall(
        r"`(tests/test_\w+\.py)::(test_\w+)`", PLAYBOOK.read_text(encoding="utf-8")
    )
    assert targets, "Evaluation map must reference concrete pytest nodes"
    assert len(targets) == len(set(targets)), "Duplicate regression nodes"
    for filename, test_name in targets:
        module = ast.parse((ROOT / filename).read_text(encoding="utf-8"), filename=filename)
        names = {node.name for node in module.body if isinstance(node, ast.FunctionDef)}
        assert test_name in names, f"Stale regression node: {filename}::{test_name}"
