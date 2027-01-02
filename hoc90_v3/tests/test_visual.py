"""Synthetic fixtures only. No live services or learning data."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hoc90_v3.materials import SourceGap, digest
from hoc90_v3.visual import export_visual, main, _ocr


class VisualTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.out = self.base/"result"
        self.path = self.base/"sample.pdf"

    def pdf(self, rotation=0, side=360):
        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF optional")
        with pymupdf.open() as doc:
            doc.new_page()
            page = doc.new_page(width=side,height=180)
            page.insert_text((35,70),"SAMPLE LABEL",fontsize=32)
            page.set_rotation(rotation)
            doc.save(self.path)
        return pymupdf

    def test_rotated_crop_hash_and_permissions(self):
        mu = self.pdf(90)
        expected = digest(self.path.read_bytes())
        result = export_visual(self.path,self.out,page=2,dpi=144,crop=[0,0,1,.5],
                               sha256=expected,source_id="synthetic")
        self.assertEqual(result,json.loads((self.out/"visual.json").read_text()))
        self.assertEqual(result["source_sha256"],expected)
        self.assertEqual(result["locator"]["page"],2)
        self.assertEqual(result["locator"]["rotation"],90)
        png = (self.out/"image.png").read_bytes()
        self.assertEqual(result["image_sha256"],digest(png))
        pix = mu.Pixmap(png)
        self.assertEqual((pix.width,pix.height),(360,360))
        self.assertIsNone(result["ocr"])
        if os.name=="posix":
            self.assertFalse(self.out.stat().st_mode & 0o077)
            for p in self.out.iterdir():
                self.assertFalse(p.stat().st_mode & 0o077)
        with self.assertRaises(FileExistsError):
            export_visual(self.path,self.out)

    def test_fails_closed(self):
        self.pdf(side=15000)
        for options in ({"page":3},{"page":2},{"sha256":"0"*64},{"crop":[0,0,1,float("nan")]},
                        {"crop":[0,0,2,1]},{"ocr":"--help"},{"dpi":701},{"page":True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                export_visual(self.path,self.out,**options)
        self.assertFalse(self.out.exists())

    def test_output_scope(self):
        (self.base/".git").mkdir()
        with self.assertRaisesRegex(ValueError,"Git"):
            export_visual(self.path,self.out)
        if os.name=="posix":
            link = self.base/"link"
            link.symlink_to(self.base,target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"symlink"):
                export_visual(self.path,link/"out")

    def test_standalone_private_png_no_metadata(self):
        try:
            from PIL import Image, PngImagePlugin
        except ImportError:
            self.skipTest("Pillow optional")
        path = self.base/"synthetic.png"
        info = PngImagePlugin.PngInfo()
        info.add_text("comment","private test metadata")
        Image.new("RGBA",(300,120),(255,0,0,255)).save(path,pnginfo=info)
        with patch("sys.stdout",new_callable=io.StringIO) as logs:
            main([str(path),"--out",str(self.out),"--crop","0.5","0","1","1"])
            self.assertNotIn("synthetic",logs.getvalue())
        with Image.open(self.out/"image.png") as out:
            self.assertEqual(out.size,(150,120))
            self.assertEqual(out.getpixel((0,0)),(255,0,0))
            self.assertNotIn("comment",out.info)
        with self.assertRaises(SourceGap):
            export_visual(path,self.base/"wrong",page=2)

    def test_missing_ocr_language_and_invalid_box(self):
        langs = subprocess.CompletedProcess([],0,b"eng\n")
        bad = subprocess.CompletedProcess([],0,b"level\tpage_num\tother\n5\t1\t1\t1\t1\t1\t0\t0\t200\t20\t95\tTEST")
        with patch("subprocess.run",side_effect=[langs,langs,bad]):
            with self.assertRaisesRegex(SourceGap,"language"):
                _ocr(b"","eng+vie",100,100)
            with self.assertRaisesRegex(SourceGap,"geometry"):
                _ocr(b"","eng",100,100)

    def test_actual_local_ocr_when_available(self):
        self.pdf()
        if (not shutil.which("tesseract") or
            b"eng" not in subprocess.check_output(["tesseract","--list-langs"]).splitlines()):
            self.skipTest("Local English OCR optional")
        meta = export_visual(self.path,self.out,page=2,ocr="eng")
        words = meta["ocr"]["words"]
        self.assertIn("SAMPLE",[w["text"] for w in words])
        self.assertTrue(all(len(w["bbox_px"])==4 and 0<=w["confidence"]<=100 for w in words))
        self.assertEqual(meta["ocr"]["status"],"UNVERIFIED_WORDS")
