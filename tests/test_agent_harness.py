"""Offline integrity checks for the tutor's on-demand context and regression map.

These assert references remain valid, not that a model obeys instructions.
"""
import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".codex/skills/hoc90-tutor-harness/SKILL.md"
PLAYBOOK = ROOT / "docs/HARNESS_EVALUATION.md"


REQUIRED_NODES = {
    "tests/test_hoc90_runtime_service.py::test_start_resumes_existing_paused_session_before_creating_anything",
    "tests/test_hoc90_runtime_service.py::test_continue_without_resumable_session_does_not_create_one",
    "tests/test_hoc90_runtime_service.py::test_resolve_turn_routes_source_gap_to_source_recovery_fail_closed",
    "tests/test_hoc90_source_context.py::test_partial_migration_missing_node_link_never_silently_falls_back",
    "tests/test_hoc90_runtime_service.py::test_resolve_turn_enforces_freshness_gate_for_current_clinical_check",
    "tests/test_hoc90_handoff.py::test_nested_resume_round_trip_is_lossless_and_answer_free",
    "tests/test_hoc90_handoff.py::test_feedback_is_never_reasked_and_cannot_be_recorded_twice",
    "tests/test_hoc90_handoff.py::test_missing_source_does_not_close_error_or_mark_new_mistake",
    "tests/test_adaptive_runtime.py::test_learning_events_are_append_only",
    "tests/test_adaptive_runtime.py::test_derived_state_writes_require_explicit_event_provenance",
}


def test_manual_probe_inventory_is_complete():
    rows = re.findall(r"^\| (H\d+) \| [^|\n]+ \| [^|\n]+ \|$", PLAYBOOK.read_text(encoding="utf-8"), re.M)
    assert Counter(rows) == Counter(f"H{i:02}" for i in range(1, 10))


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
    assert REQUIRED_NODES <= {f"{path}::{name}" for path, name in targets}
    assert len(targets) == len(set(targets)), "Duplicate regression nodes"
    for filename, test_name in targets:
        module = ast.parse((ROOT / filename).read_text(encoding="utf-8"), filename=filename)
        names = {node.name for node in module.body if isinstance(node, ast.FunctionDef)}
        assert test_name in names, f"Stale regression node: {filename}::{test_name}"
