import json
from pathlib import Path

import pytest

from medical_learning_system.cli.hoc90_direct import main, read_pdf_window
from medical_learning_system.hoc90.source_context import SourceContextUnavailable
from medical_learning_system.sources import sha256_file

fitz = pytest.importorskip("fitz")


@pytest.fixture()
def pdf(tmp_path: Path) -> Path:
    path = tmp_path / "outside-catalog.pdf"
    with fitz.open() as document:
        first = document.new_page()
        first.insert_text((72, 72), "Outside the requested window.")
        second = document.new_page()
        second.insert_text((72, 72), "Specific, readable evidence.")
        document.new_page()
        document.set_page_labels([
            {"startpage": 0, "prefix": "x", "style": "D", "firstpagenum": 10},
        ])
        document.save(path)
    return path


def test_anchor_is_exact_and_stable_across_windows(pdf: Path):
    result = read_pdf_window(pdf, 2, 2, expected_sha256=sha256_file(pdf))
    [block] = result["evidence"]
    assert result["sha256"] == sha256_file(pdf)
    assert block["pdf_page"] == 2
    assert block["page_label"] == "x11"
    assert block["text"] == "Specific, readable evidence."
    assert block["bbox"]
    assert read_pdf_window(pdf, 1, 2)["evidence"][1] == block


@pytest.mark.parametrize(
    ("first", "last", "hash_value", "code"),
    [
        (0, 2, None, "INVALID_REFERENCE"),
        (1, 13, None, "INVALID_REFERENCE"),
        (2, 4, None, "INVALID_REFERENCE"),
        (2, 3, None, "SOURCE_GAP"),
        (2, 2, "a" * 64, "REVIEW_REQUIRED"),
    ],
)
def test_gap_blocks_the_whole_window(pdf: Path, first, last, hash_value, code):
    with pytest.raises(SourceContextUnavailable) as exc:
        read_pdf_window(pdf, first, last, expected_sha256=hash_value)
    assert exc.value.code.value == code


def test_cli_reuses_drive_fetcher_without_registry(pdf: Path, monkeypatch, capsys):
    from contextlib import nullcontext

    from medical_learning_system.cli import hoc90_direct

    class Fetcher:
        def materialize_pdf(self, file_id):
            assert file_id == "unit_test_id"
            return nullcontext(pdf)

    monkeypatch.setattr(hoc90_direct.drive_source, "build_google_drive_service", lambda: None)
    monkeypatch.setattr(hoc90_direct.drive_source, "GoogleDriveSourceFetcher", lambda _: Fetcher())
    monkeypatch.setattr("sys.argv", ["direct", "--drive-file-id", "unit_test_id", "--pages", "2", "2"])
    assert main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["drive_file_id"] == "unit_test_id"
    assert output["status"] == "EVIDENCE_CANDIDATES"
    assert output["evidence"][0]["pdf_page"] == 2


def test_cli_drive_failure_does_not_leak_request_details(monkeypatch, capsys):
    from medical_learning_system.cli import hoc90_direct

    def inaccessible():
        raise RuntimeError("private provider request details")

    monkeypatch.setattr(hoc90_direct.drive_source, "build_google_drive_service", inaccessible)
    monkeypatch.setattr("sys.argv", ["direct", "--drive-file-id", "unit_test_id", "--pages", "1", "1"])
    assert main() == 1
    output = capsys.readouterr()
    assert not output.out
    assert json.loads(output.err)["status"] == "SOURCE_GAP"
    assert "private provider request" not in output.err
