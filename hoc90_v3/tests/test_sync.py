"""Offline end-to-end tests with in-memory Drive originals."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from hoc90_v3.corpus import Corpus, PDF
from hoc90_v3.materials import SourceGap, SHORTCUT
from hoc90_v3.store import Store
from hoc90_v3.sync import sync_once, main
from hoc90_v3.tests.test_corpus import FakeService, Request, item


class Drive(FakeService):
    def __init__(self, files):
        self.data = files
        super().__init__([item(k, k, PDF if k.endswith(".pdf") else "text/plain",
                              data=v, version="1") for k, v in files.items()])
        self.downloads = []

    def get_media(self, *, fileId, **kwargs):
        self.downloads.append(fileId)
        return Request(self.data[fileId])


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.s = Store(":memory:")
        self.addCleanup(self.s.close)
        self.c = Corpus(self.s)
        self.service = Drive({"study.txt": b"synthetic evidence"})
        self.roots = ["root"]

    def cycle(self, **kwargs):
        return sync_once(self.s, self.roots, self.service, **kwargs)

    def test_dry_run_and_idempotency(self):
        self.assertEqual(self.cycle(dry_run=True)["pending_files"], 1)
        self.assertEqual(self.s.all("SELECT * FROM corpus_roots"), [])
        self.assertEqual(self.service.downloads, [])
        self.assertEqual(self.cycle()["indexed_windows"], 1)
        self.assertEqual(self.cycle()["current_files"], 1)
        self.assertEqual(len(self.service.downloads), 1)
        self.assertEqual(len(self.c.eligible_scope(self.roots)), 1)
        self.assertEqual(self.s.all("SELECT * FROM events"), [])

    def test_revision_and_removal(self):
        self.cycle()
        sid = self.c.eligible_scope(self.roots)[0]
        self.service.rows["study.txt"]["version"] = "2"
        self.service.data["study.txt"] = b"synthetic resource"
        self.assertEqual(self.cycle()["indexed_windows"], 1)
        self.assertEqual(self.s.search("evidence", [sid]), [])
        self.assertTrue(self.s.search("resource", [sid]))
        del self.service.rows["study.txt"]
        self.assertEqual(self.cycle()["stale_events"], 1)
        self.assertFalse(self.c.eligible_scope(self.roots))
        self.assertEqual(len(self.s.all("SELECT * FROM evidence")), 2)

    def test_failed_scan_stops_gpt_until_clean_rescan(self):
        self.cycle()
        with patch.object(self.service, "list", return_value=Request({"incompleteSearch": True})):
            self.assertEqual(self.cycle()["status"], "SCAN_FAILED")
            with self.assertRaises(SourceGap):
                self.c.eligible_scope(self.roots)
        self.assertEqual(self.cycle()["current_files"], 1)
        self.assertEqual(len(self.service.downloads), 1)

    def test_missing_access_observation_deactivates_previous_revision(self):
        self.cycle()
        del self.service.rows["study.txt"]["capabilities"]
        self.assertEqual(self.cycle()["unavailable_files"], 1)
        self.assertFalse(self.c.eligible_scope(self.roots))

    def test_access_denied_and_shortcuts(self):
        self.cycle()
        self.service.rows["study.txt"]["capabilities"]["canDownload"] = False
        self.service.rows["alias"] = dict(self.service.rows["study.txt"], id="alias",mimeType=SHORTCUT)
        self.assertEqual(self.cycle()["unavailable_files"], 2)
        self.assertFalse(self.c.eligible_scope(self.roots))
        self.assertEqual(len(self.service.downloads), 1)

    def test_fair_rotation_and_retry(self):
        self.service = Drive({"a.txt": b"test", "b.txt": b"study"})
        self.service.data["a.txt"] = IOError("secret")
        report = self.cycle(max_files=1)
        self.assertEqual(report["failed_files"], 1)
        self.assertNotIn("secret", json.dumps(report))
        self.assertEqual(self.cycle(max_files=1)["indexed_windows"], 1)
        self.service.data["a.txt"] = b"test"
        self.assertEqual(self.cycle(max_files=1)["indexed_windows"], 1)
        self.assertEqual(self.service.downloads, ["a.txt", "b.txt", "a.txt"])

    def test_incremental_pdf_and_blank_window(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("Optional PDF parser")
        with pymupdf.open() as doc:
            doc.new_page()
            for _ in range(4):
                doc.new_page().insert_text((50, 50), "Synthetic image marker")
            self.service = Drive({"book.pdf": doc.tobytes()})
        report = self.cycle(max_windows=2, width=1)
        self.assertEqual(report["empty_windows"], 1)
        self.assertEqual(report["indexed_windows"], 1)
        self.assertEqual(self.cycle(max_windows=2,width=2)["indexed_windows"], 2)
        final = self.cycle()
        self.assertEqual(final["downloads"], 0)
        self.assertEqual(final["coverage"]["pdf_pages_attempted"], 5)
        self.assertEqual(final["coverage"]["pdf_pages_with_extracted_blocks"], 4)
        self.assertEqual(len(self.service.downloads), 2)

    def test_cli_no_db_creation_in_dry_run(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"notes.sqlite"
            with patch("hoc90_v3.sync.drive_service", return_value=self.service), redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--once", "--db", str(path), "--roots","root","--dry-run"]), 0)
            self.assertFalse(path.exists())

    def test_repeating_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"notes.sqlite"
            with patch("hoc90_v3.sync.drive_service", return_value=self.service), redirect_stdout(io.StringIO()):
                with patch("hoc90_v3.sync.time.sleep", side_effect=[None, KeyboardInterrupt]) as sleep:
                    with self.assertRaises(KeyboardInterrupt):
                        main(["--every-minutes", "30", "--db", str(path), "--roots", "root"])
                    sleep.assert_called_with(1800)
            self.assertEqual(len(self.service.downloads), 1)
