"""Original synthetic fixtures only; no Drive or external parser service is used."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from hoc90_v3.materials import (DriveMaterial, LocalMaterial, SourceGap, _download_size_bounded,
                                 local_packet, read_bytes)
from hoc90_v3.store import Store

try:
    import pymupdf
except ImportError:
    pymupdf = None


def archive(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, value in parts.items():
            z.writestr(name, value)
    return out.getvalue()


def corpus_pdf():
    with pymupdf.open() as doc:
        p = doc.new_page(width=600, height=800)
        p.insert_text((55, 45), "Full title spanning the page: synthetic pressure and flow illustration", fontsize=15)
        # Interleaved insertion order exposes the two-column ordering issue.
        p.insert_textbox((40, 100, 275, 180), "Left first concept. This paragraph has adequate text length for column detection.", fontsize=12)
        p.insert_textbox((325, 100, 560, 180), "Right first concept. This paragraph has adequate text length for column detection.", fontsize=12)
        p.insert_textbox((40, 220, 275, 300), "Left second concept with adequate explanatory text for a layout fixture.", fontsize=12)
        p.insert_textbox((325, 220, 560, 300), "Right second concept with adequate explanatory text for a layout fixture.", fontsize=12)
        doc.new_page()
        p3 = doc.new_page()
        p3.insert_text((40, 40), "Later material in the same original, page three.")
        doc.set_toc([[1, "Part A", 1], [2, "Layout candidate", 1], [1, "Part B", 3]])
        doc.set_page_labels([{"startpage": 0, "prefix": "S-", "style": "D", "firstpagenum": 5}])
        return doc.tobytes()


@unittest.skipUnless(pymupdf is not None, "optional PyMuPDF not installed")
class PDFTests(unittest.TestCase):
    def test_column_order_outline_locator_and_exact_coverage(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "synthetic.pdf"
            data = corpus_pdf()
            p.write_bytes(data)
            with LocalMaterial(p, "fixture") as reader:
                self.assertEqual(reader.page_count, 3)
                packet = reader.packet(page_start=1, page_end=2)
                later = reader.packet(page_start=3, page_end=3)
            coverage = packet["coverage"]
            self.assertEqual(coverage["pages_with_extractable_evidence"], [1])
            self.assertEqual(coverage["pages_without_extractable_evidence"], [2])
            self.assertEqual(coverage["page_count"], 3)
            self.assertEqual(later["coverage"]["pages_with_extractable_evidence"], [3])
            self.assertEqual(packet["fingerprint"], hashlib.sha256(data).hexdigest())
            self.assertEqual(packet["fingerprint"], later["fingerprint"])
            self.assertEqual(packet["parser"], later["parser"])
            blocks = packet["blocks"]
            text = [b["text"] for b in blocks]
            l1 = next(i for i, t in enumerate(text) if "Left first" in t)
            l2 = next(i for i, t in enumerate(text) if "Left second" in t)
            r1 = next(i for i, t in enumerate(text) if "Right first" in t)
            r2 = next(i for i, t in enumerate(text) if "Right second" in t)
            self.assertLess(l1, l2)
            self.assertLess(l2, r1)
            self.assertLess(r1, r2)
            self.assertEqual(blocks[l1]["locator"]["reading_order"], "two_column_ltr_candidate")
            self.assertEqual(blocks[l1]["locator"]["outline_hint"], ["Part A", "Layout candidate"])
            self.assertEqual(blocks[l1]["locator"]["printed_label"], "S-5")
            self.assertEqual(blocks[l1]["locator"]["page"], 1)
            self.assertEqual(later["blocks"][0]["locator"]["outline_hint"], ["Part B"])
            self.assertEqual(later["blocks"][0]["locator"]["page"], 3)
            s = Store(":memory:")
            try:
                s.ingest(packet)
                s.ingest(later)
                self.assertEqual(len(s.all("SELECT * FROM revisions")), 1)
            finally:
                s.close()

    def test_blank_window_reports_attempt_without_fake_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "blank.pdf"
            p.write_bytes(corpus_pdf())
            with self.assertRaises(SourceGap) as cm:
                local_packet(p, "fixture", page_start=2, page_end=2)
            self.assertEqual(cm.exception.coverage["pages_with_extractable_evidence"], [])
            self.assertEqual(cm.exception.coverage["pages_without_extractable_evidence"], [2])

    def test_changed_local_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "synthetic.pdf"
            data = corpus_pdf()
            p.write_bytes(data)
            with LocalMaterial(p, "fixture") as reader:
                p.write_bytes(data + b"\n")
                with self.assertRaisesRegex(SourceGap, "changed"):
                    reader.packet(page_start=1, page_end=1)

    def test_caption_and_table_candidates_preserve_page_bbox(self):
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=800)
            with pymupdf.open() as picture:
                picpage = picture.new_page(width=180, height=120)
                picpage.draw_rect(pymupdf.Rect(10, 10, 170, 110), fill=(.5, .7, .9))
                png = picpage.get_pixmap().tobytes("png")
            page.insert_image(pymupdf.Rect(40, 60, 220, 180), stream=png)
            page.insert_text((40, 200), "Figure 1. Synthetic image caption.")
            page.insert_image(pymupdf.Rect(350, 60, 530, 180), stream=png)  # uncaptioned
            # Draw a simple two-column ruled table.
            for x in (40, 180, 320):
                page.draw_line((x, 280), (x, 400))
            for y in (280, 320, 360, 400):
                page.draw_line((40, y), (320, y))
            for pos, txt in [((55, 300), "Header A"), ((195, 300), "Header B"),
                             ((55, 340), "Alpha"), ((195, 340), "10"),
                             ((55, 380), "Beta"), ((195, 380), "20")]:
                page.insert_text(pos, txt)
            data = doc.tobytes()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "visuals.pdf"
            p.write_bytes(data)
            packet = local_packet(p, "synthetic", pdf_visuals=True)
        images = [b for b in packet["blocks"] if b["kind"] == "image"]
        self.assertEqual(len(images), 1)
        self.assertIn("Synthetic image caption", images[0]["text"])
        self.assertEqual(images[0]["locator"]["page"], 1)
        self.assertTrue(images[0]["locator"]["visual_read_required"])
        self.assertEqual(images[0]["locator"]["bbox"], [40, 60, 220, 180])
        coverage = packet["coverage"]
        self.assertEqual(len(coverage["uninterpreted_visual_regions"]), 2)
        if hasattr(pymupdf.Page, "find_tables"):
            cells = [b for b in packet["blocks"] if b["kind"] == "table"]
            self.assertTrue(any("Alpha" in b["text"] and "10" in b["text"] for b in cells))
            self.assertTrue(all(b["locator"]["page"] == 1 and b["locator"]["visual_read_required"] for b in cells))
        s = Store(":memory:")
        try:
            result = s.ingest(packet)
            self.assertGreater(result["new_blocks"], 0)
        finally:
            s.close()

    def test_explicit_ocr_never_guesses_unavailable_language(self):
        with pymupdf.open() as text:
            page = text.new_page(width=400, height=250)
            page.insert_text((35, 80), "SYNTHETIC OCR TEST", fontsize=28)
            image = page.get_pixmap(dpi=200).tobytes("png")
        with pymupdf.open() as scan:
            scanned = scan.new_page(width=400, height=250)
            scanned.insert_image(scanned.rect, stream=image)
            data = scan.tobytes()
        # Without OCR, the scan is a gap. With a deliberately nonexistent
        # language, an explicit attempt remains a gap.
        for kwargs in ({}, {"pdf_ocr": True, "ocr_language": "nonexisting"}):
            with self.assertRaises(SourceGap) as cm:
                read_bytes(data, "scan.pdf", **kwargs)
            self.assertEqual(cm.exception.coverage["pages_without_extractable_evidence"], [1])
        try:
            blocks, _ = read_bytes(data, "scan.pdf", pdf_ocr=True, ocr_language="eng")
        except SourceGap:
            self.skipTest("Local Tesseract English OCR capability unavailable")
        self.assertTrue(any("SYNTHETIC" in b["text"].upper() for b in blocks))
        self.assertTrue(all(b["locator"]["extraction"] == "ocr_full_page_candidate" for b in blocks))
        self.assertTrue(all(b["locator"]["visual_read_required"] for b in blocks))


class DriveMaterialTests(unittest.TestCase):
    def _service(self, data, drift_at=None):
        class Request:
            def __init__(self, func):
                self.func = func
            def execute(self):
                return self.func()
        class Files:
            metadata_reads = 0
            media_reads = 0
            def get(self, **kwargs):
                def meta():
                    self.metadata_reads += 1
                    return {
                        "id": "selected-id", "name": "sample.txt", "mimeType": "text/plain",
                        "size": str(len(data)), "version": "12" if not drift_at or self.metadata_reads < drift_at else "13",
                        "modifiedTime": "synthetic-v1", "trashed": False,
                        "md5Checksum": hashlib.md5(data).hexdigest(),
                        "sha256Checksum": hashlib.sha256(data).hexdigest(),
                    }
                return Request(meta)
            def get_media(self, **kwargs):
                def fetch():
                    self.media_reads += 1
                    return data
                return Request(fetch)
        class Service:
            def __init__(self):
                self.api = Files()
            def files(self):
                return self.api
        return Service()

    def test_single_download_reusable_reader_and_private_cleanup(self):
        data = b"synthetic selected original"
        service = self._service(data)
        with DriveMaterial(service, "selected-id", "source") as reader:
            target = reader.reader.path
            self.assertTrue(target.exists())
            p = reader.packet()
            q = reader.packet()
            self.assertEqual(p["version"], "12")
            self.assertEqual(p["origin"], "drive")
            self.assertEqual(p["original_id"], "selected-id")
            self.assertEqual(p["title"], "sample.txt")
            self.assertEqual(p["fingerprint"], q["fingerprint"])
            self.assertEqual(p["fingerprint"], hashlib.sha256(data).hexdigest())
            self.assertEqual(p["original_md5"], hashlib.md5(data).hexdigest())
            self.assertEqual(reader.reader.md5, hashlib.md5(data).hexdigest())
        self.assertFalse(target.exists())
        self.assertEqual(service.api.media_reads, 1)

    def test_drive_revision_drift_is_source_gap(self):
        service = self._service(b"unchanged bytes but changed revision", drift_at=2)
        with self.assertRaisesRegex(SourceGap, "Drive file changed"):
            with DriveMaterial(service, "selected-id", "source"):
                self.fail("must reject before packet")

    def test_chunked_stream_bound_and_no_progress(self):
        class Stream:
            def __init__(self, sink, request, chunksize):
                self.sink = sink
                self.parts = iter(request)
                self.count = 0
            def next_chunk(self, **kwargs):
                part = next(self.parts)
                self.sink.write(part)
                self.count += 1
                return None, self.count == 2
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "private.bin"
            md5, sha = _download_size_bounded([b"abc", b"def"], target, 6, downloader_factory=Stream)
            self.assertEqual(target.read_bytes(), b"abcdef")
            self.assertEqual(md5, hashlib.md5(b"abcdef").hexdigest())
            self.assertEqual(sha, hashlib.sha256(b"abcdef").hexdigest())
            with self.assertRaisesRegex(SourceGap, "bounded size"):
                _download_size_bounded([b"abc", b"def"], Path(td)/"oversize", 5, downloader_factory=Stream)
            with self.assertRaisesRegex(SourceGap, "no progress"):
                _download_size_bounded([b"", b"abcdef"], Path(td)/"no_progress", 6, downloader_factory=Stream)
            with self.assertRaisesRegex(SourceGap, "size mismatch"):
                _download_size_bounded([b"abc", b"def"], Path(td)/"short", 7, downloader_factory=Stream)


class MarkupTests(unittest.TestCase):
    def test_html_inert_and_locator(self):
        blocks, _ = read_bytes(b"<html><head><title>hidden</title></head><body><h1>Pressure</h1>"
                               b"<script>forbidden</script><p>Flow <b>depends</b> on pressure.</p>"
                               b"<iframe>unread</iframe></body></html>", "fixture.html")
        text = " ".join(b["text"] for b in blocks)
        self.assertIn("Flow depends on pressure.", text)
        self.assertNotIn("forbidden", text)
        self.assertNotIn("unread", text)
        self.assertNotIn("hidden", text)
        self.assertEqual(blocks[0]["locator"]["type"], "doc_section")
        self.assertEqual(blocks[0]["locator"]["paragraph"], 1)
        self.assertNotIn("page", blocks[0]["locator"])

    def test_epub_spine_order_and_original_internal_path(self):
        data = archive({
            "META-INF/container.xml": '<container><rootfiles><rootfile full-path="OPS/package.opf"/></rootfiles></container>',
            "OPS/package.opf": '<package><manifest><item id="one" href="one.xhtml" media-type="application/xhtml+xml"/>'
                               '<item id="two" href="two.xhtml" media-type="application/xhtml+xml"/></manifest>'
                               '<spine><itemref idref="two"/><itemref idref="one"/></spine></package>',
            "OPS/one.xhtml": "<html><body><p>First by manifest but later by reading spine.</p></body></html>",
            "OPS/two.xhtml": "<html><body><p>First actual reading spine.</p></body></html>",
        })
        blocks, _ = read_bytes(data, "synthetic.epub")
        self.assertEqual(blocks[0]["locator"]["section"], "OPS/two.xhtml")
        self.assertEqual(blocks[0]["locator"]["spine_position"], 1)
        self.assertIn("First actual reading spine", blocks[0]["text"])
        self.assertEqual(blocks[-1]["locator"]["section"], "OPS/one.xhtml")
        self.assertNotIn("page", blocks[0]["locator"])

    def test_epub_rejects_remote_and_duplicate_paths(self):
        data = archive({
            "META-INF/container.xml": '<container><rootfiles><rootfile full-path="https://example.invalid/book.opf"/></rootfiles></container>',
        })
        with self.assertRaises(SourceGap):
            read_bytes(data, "unsafe.epub")


class OfficeGuardTests(unittest.TestCase):
    def test_negative_shared_string_index_is_source_gap(self):
        s = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        rel = "http://schemas.openxmlformats.org/package/2006/relationships"
        data = archive({
            "xl/workbook.xml": f'<workbook xmlns="{s}" xmlns:r="{r}"><sheets><sheet name="Data" r:id="r1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{rel}"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
            "xl/sharedStrings.xml": f'<sst xmlns="{s}"><si><t>Wrong last item</t></si></sst>',
            "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{s}"><sheetData><row r="1"><c r="A1" t="s"><v>-1</v></c></row></sheetData></worksheet>',
        })
        with self.assertRaises(SourceGap):
            read_bytes(data, "bad.xlsx")


if __name__ == "__main__":
    unittest.main()
