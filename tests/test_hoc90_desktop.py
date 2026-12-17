import hashlib
import json
from contextlib import contextmanager
from io import BytesIO
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from medical_learning_system.desktop import server

fitz = pytest.importorskip("fitz")


@pytest.fixture()
def local_app(tmp_path):
    with server.DesktopServer(0, tmp_path / "state") as app:
        thread = Thread(target=app.serve_forever, daemon=True)
        thread.start()
        try:
            yield app
        finally:
            app.shutdown()
            thread.join()


@pytest.fixture()
def textbook(tmp_path):
    pdf = tmp_path / "book.pdf"
    with fitz.open() as document:
        document.new_page().insert_text((72, 72), "Excluded first page.")
        document.new_page().insert_text((72, 72), "Verified test passage on the second page.")
        document.new_page()
        document.save(pdf)
    return pdf


def post(app, url, data, origin=None):
    return urlopen(Request(app.url + url, data=data, headers={
        "X-HOC90": "desktop", "Origin": origin or app.url,
    }), timeout=12)


def test_upload_extracts_only_selected_page_and_can_render_it(local_app, textbook):
    body = textbook.read_bytes()
    with post(local_app, "/api/pdf?first=2", body) as response:
        source = json.load(response)
    assert source["sha256"] == hashlib.sha256(body).hexdigest()
    assert source["drive_id"] is None
    assert [block["pdf_page"] for block in source["evidence"]] == [2]
    assert source["evidence"][0]["text"] == "Verified test passage on the second page."
    page_url = f"{local_app.url}/api/page/{source['sha256']}/2"
    with urlopen(page_url, timeout=12) as response:
        assert response.headers.get_content_type() == "image/png"
        assert response.read().startswith(b"\x89PNG")


def test_missing_native_text_and_cross_origin_are_rejected(local_app, textbook):
    body = textbook.read_bytes()
    with pytest.raises(HTTPError) as error:
        post(local_app, "/api/pdf?first=3", body)
    assert error.value.code == 422
    with error.value as response:
        assert json.load(response)["code"] == "SOURCE_GAP"
    with pytest.raises(HTTPError) as error:
        post(local_app, "/api/pdf?first=1", body, "https://example.org")
    with error.value as response:
        assert response.code == 403


def test_portable_reader_keeps_original_page_and_serves_one_page(local_app, textbook):
    from pypdf import PdfReader

    local_app.portable_pdf = True
    original = textbook.read_bytes()
    with post(local_app, "/api/pdf?first=2", original) as response:
        source = json.load(response)
    [evidence] = source["evidence"]
    assert source["sha256"] == hashlib.sha256(original).hexdigest()
    assert evidence["pdf_page"] == 2
    assert evidence["parser"] == "pypdf"
    assert evidence["text"] == "Verified test passage on the second page."
    page_url = f"{local_app.url}/api/page/{source['sha256']}/2"
    with urlopen(page_url, timeout=12) as response:
        assert response.headers.get_content_type() == "application/pdf"
        preview = PdfReader(BytesIO(response.read()))
    assert len(preview.pages) == 1
    assert preview.pages[0].extract_text().strip() == evidence["text"]


def test_drive_passes_exact_id_to_existing_fetcher(local_app, textbook, monkeypatch):
    class Fetcher:
        def __init__(self, service):
            assert service == "drive-service"

        @contextmanager
        def materialize_pdf(self, file_id):
            assert file_id == "test-drive-id"
            yield textbook

    monkeypatch.setattr(server.drive_source, "build_google_drive_service", lambda: "drive-service")
    monkeypatch.setattr(server.drive_source, "GoogleDriveSourceFetcher", Fetcher)
    with post(local_app, "/api/pdf?first=2&drive=test-drive-id", b"") as response:
        assert json.load(response)["drive_id"] == "test-drive-id"


def test_ollama_rejects_unverifiable_quote(monkeypatch):
    def ollama(request, timeout):
        if isinstance(request, str):
            return BytesIO(b'{"models":[{"name":"test:latest"}]}')
        assert request.full_url == "http://127.0.0.1:11434/api/chat"
        reply = json.dumps({"answer": "Unverified suggestion", "quote": "Fabricated quote"})
        return BytesIO(json.dumps({"message": {"content": reply}}).encode())

    monkeypatch.setattr(server, "urlopen", ollama)
    result = server.tutor_reply({
        "model": "test", "passage": "Only this phrase is in the passage.", "question": "Why?",
    })
    assert not result["quote"]
    assert "Chưa xác minh" in result["answer"]
