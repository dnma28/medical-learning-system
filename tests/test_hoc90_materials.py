import hashlib
import json

import pytest

from medical_learning_system.cli import hoc90_materials as m
from medical_learning_system.hoc90.source_context import SourceContextUnavailable


def item(file_id, mime="application/pdf", **kwargs):
    return {"id": file_id, "name": file_id, "mimeType": mime, **kwargs}


class Request:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class Drive:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def files(self):
        return self

    def get(self, **kwargs):
        assert kwargs["fileId"] == "root_folder"
        return Request(item("root_folder", m.FOLDER))

    def list(self, **kwargs):
        self.calls.append(kwargs)
        folder = kwargs["q"].split("'")[1]
        return Request(self.pages[(folder, kwargs.get("pageToken"))])


def test_inventory_pagination_nested_folder_duplicate_and_shortcut():
    pdf = item("pdf1", version="2", sha256Checksum="a" * 64)
    drive = Drive({
        ("root_folder", None): {
            "files": [pdf, item("nested_folder", m.FOLDER)], "nextPageToken": "next"
        },
        ("root_folder", "next"): {
            "files": [item("shortcut", m.SHORTCUT), item("blocked", capabilities={
                "canDownload": False
            })]
        },
        ("nested_folder", None): {
            "files": [pdf, item("note", "text/plain"), item("slide", "image/png")]
        },
    })
    result = m.inventory_folder(drive, "root_folder")
    assert result["status"] == "INVENTORY_ONLY"
    entries = {i["drive_file_id"]: i for i in result["entries"]}
    assert len(entries) == 6
    assert entries["pdf1"]["route"] == "PDF_WINDOW"
    assert entries["pdf1"]["provider_version"] == "2"
    assert entries["pdf1"]["provider_sha256"] == "a" * 64
    assert entries["note"]["route"] == "TEXT_LINES"
    assert entries["shortcut"]["route"] == "SHORTCUT_REVIEW"
    assert entries["blocked"]["route"] == "ACCESS_REVIEW"
    assert len(drive.calls) == 3
    assert all("trashed = false" in call["q"] for call in drive.calls)


@pytest.mark.parametrize("mime,route", [
    ("application/vnd.google-apps.document", "GOOGLE_DOCS_SECTION"),
    ("application/vnd.google-apps.presentation", "GOOGLE_SLIDES_WINDOW"),
    ("application/vnd.google-apps.spreadsheet", "GOOGLE_SHEETS_RANGE"),
    ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",
     "MARKITDOWN_CANDIDATE"),
    ("application/epub+zip", "MARKITDOWN_CANDIDATE"),
    ("text/csv", "TABLE_RANGE_REVIEW"),
    ("video/mp4", "TRANSCRIPT_REVIEW"),
    ("audio/mpeg", "TRANSCRIPT_REVIEW"),
    ("image/jpeg", "VISUAL_REVIEW"),
    ("application/zip", "FORMAT_REVIEW"),
    ("application/octet-stream", "FORMAT_REVIEW"),
])
def test_material_routes_are_plans(mime, route):
    assert m.material_route(item("file", mime)) == route


@pytest.mark.parametrize("pages,limit", [
    ({("root_folder", None): {"incompleteSearch": True}}, 10),
    ({("root_folder", None): {"files": [item("a"), item("b")]}}, 1),
    ({("root_folder", None): {"files": [item("a", version="1"), item("a", version="2")]}}, 10),
    ({("root_folder", None): {"nextPageToken": "repeat"},
      ("root_folder", "repeat"): {"nextPageToken": "repeat"}}, 10),
])
def test_inventory_does_not_return_partial_success(pages, limit):
    with pytest.raises(SourceContextUnavailable):
        m.inventory_folder(Drive(pages), "root_folder", max_items=limit)


def test_text_windows_preserve_exact_line_and_hash(tmp_path):
    note = tmp_path / "unregistered.md"
    raw = "Tên bài\r\n\r\nCơ chế\r\n".encode("utf-8")
    note.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    result = m.read_text_window(note, 3, 3, expected_sha256=sha)
    assert result["status"] == "EVIDENCE_CANDIDATES"
    assert result["sha256"] == sha
    assert result["evidence"] == [
        {"locator": {"line": 3}, "text": "Cơ chế", "parser": "utf8-lines-v1"}
    ]
    assert m.read_text_window(note, 1, 3)["evidence"][-1] == result["evidence"][0]
    assert "page" not in result["evidence"][0]["locator"]


@pytest.mark.parametrize("first,last,expected", [(0, 1, None), (1, 201, None),
                                               (4, 4, None), (2, 2, None),
                                               (1, 1, "a" * 64)])
def test_text_window_fails_closed(tmp_path, first, last, expected):
    note = tmp_path / "note.txt"
    note.write_text("one\n\nthree\n", encoding="utf-8")
    with pytest.raises(SourceContextUnavailable):
        m.read_text_window(note, first, last, expected_sha256=expected)


def test_text_limits_and_extension(tmp_path, monkeypatch):
    note = tmp_path / "note.txt"
    note.write_bytes(b"abcdefghijk")
    monkeypatch.setattr(m, "MAX_TEXT_BYTES", 10)
    with pytest.raises(SourceContextUnavailable):
        m.read_text_window(note, 1, 1)
    with pytest.raises(SourceContextUnavailable):
        m.read_text_window(tmp_path / "file.pdf", 1, 1)


def test_cli_requires_binding_and_sanitizes_provider_errors(monkeypatch, capsys, tmp_path):
    note = tmp_path / "note.md"
    note.write_text("test", encoding="utf-8")
    monkeypatch.setattr("sys.argv", [
        "materials", "--text-file", str(note), "--lines", "1", "1", "--drive-file-id", "id"
    ])
    with pytest.raises(SystemExit):
        m.main()
    capsys.readouterr()

    def provider_error():
        raise RuntimeError("private provider details")

    monkeypatch.setattr(m, "build_google_drive_service", provider_error)
    monkeypatch.setattr("sys.argv", ["materials", "--folder-id", "root_folder"])
    assert m.main() == 1
    out = capsys.readouterr()
    assert out.out == ""
    assert json.loads(out.err) == {"status": "SOURCE_GAP", "error_type": "RuntimeError"}


def test_shared_drive_scope_and_blocked_nested_folder():
    class SharedDrive(Drive):
        def get(self, **kwargs):
            return Request(item("root_folder", m.FOLDER, driveId="shared"))

    drive = SharedDrive({
        ("root_folder", None): {"files": [
            item("blocked_folder", m.FOLDER, driveId="shared",
                 capabilities={"canListChildren": False})
        ]},
    })
    result = m.inventory_folder(drive, "root_folder")
    assert result["entries"][0]["route"] == "ACCESS_REVIEW"
    assert len(drive.calls) == 1
    assert drive.calls[0]["corpora"] == "drive"
    assert drive.calls[0]["driveId"] == "shared"


def test_invalid_folder_id_not_queried():
    with pytest.raises(ValueError):
        m.inventory_folder(Drive({}), "invalid' or trashed = false")


def test_text_cli_success_pinned_local_copy(tmp_path, monkeypatch, capsys):
    note = tmp_path / "lesson.md"
    note.write_bytes("cơ chế".encode("utf-8"))
    digest = hashlib.sha256(note.read_bytes()).hexdigest()
    monkeypatch.setattr("sys.argv", [
        "materials", "--text-file", str(note), "--lines", "1", "1",
        "--drive-file-id", "selected_id", "--expected-sha256", digest,
    ])
    assert m.main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["drive_file_id"] == "selected_id"
    assert output["sha256"] == digest
    assert output["evidence"][0]["text"] == "cơ chế"
