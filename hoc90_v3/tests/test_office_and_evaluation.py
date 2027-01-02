import io
import unittest
import zipfile
from hoc90_v3.materials import read_bytes, SourceGap
from hoc90_v3.evaluation import evaluate
from hoc90_v3.store import Store

def zip_data(parts):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        for name,value in parts.items():
            z.writestr(name,value)
    return b.getvalue()

REL='http://schemas.openxmlformats.org/package/2006/relationships'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
P='http://schemas.openxmlformats.org/presentationml/2006/main'
A='http://schemas.openxmlformats.org/drawingml/2006/main'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'

class OfficeTests(unittest.TestCase):
    def test_docx_paragraph_locator(self):
        data=zip_data({"word/document.xml":f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>Alpha </w:t></w:r><w:r><w:t>beta</w:t></w:r></w:p><w:p><w:r><w:t>Gamma</w:t></w:r></w:p></w:body></w:document>'})
        blocks,warnings=read_bytes(data,"sample.docx")
        self.assertEqual(blocks[0]["text"],"Alpha beta")
        self.assertEqual(blocks[1]["locator"]["paragraph"],2)
        self.assertTrue(warnings)

    def test_pptx_actual_presentation_order(self):
        data=zip_data({
            "ppt/presentation.xml":f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst><p:sldId r:id="r2"/><p:sldId r:id="r1"/></p:sldIdLst></p:presentation>',
            "ppt/_rels/presentation.xml.rels":f'<Relationships xmlns="{REL}"><Relationship Id="r1" Target="slides/slide1.xml"/><Relationship Id="r2" Target="slides/slide2.xml"/></Relationships>',
            "ppt/slides/slide1.xml":f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><a:p><a:r><a:t>Second</a:t></a:r></a:p></p:sld>',
            "ppt/slides/slide2.xml":f'<p:sld xmlns:p="{P}" xmlns:a="{A}"><a:p><a:r><a:t>First</a:t></a:r></a:p></p:sld>'})
        blocks,_=read_bytes(data,"sample.pptx")
        self.assertEqual(blocks[0]["text"],"First")
        self.assertEqual(blocks[0]["locator"]["slide"],1)

    def test_xlsx_cell_formula_inert(self):
        data=zip_data({
            "xl/workbook.xml":f'<workbook xmlns="{S}" xmlns:r="{R}"><sheets><sheet name="Data" r:id="r1"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels":f'<Relationships xmlns="{REL}"><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>',
            "xl/sharedStrings.xml":f'<sst xmlns="{S}"><si><t>Alpha</t></si></sst>',
            "xl/worksheets/sheet1.xml":f'<worksheet xmlns="{S}"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><f>1+2</f><v>3</v></c></row></sheetData></worksheet>'})
        blocks,_=read_bytes(data,"sample.xlsx")
        self.assertIn("Alpha",blocks[0]["text"])
        self.assertEqual(blocks[1]["locator"]["range"],"B1")
        self.assertIn("formula_text_not_executed",blocks[1]["text"])
        self.assertEqual(blocks[1]["kind"],"table")

    def test_reject_macro_format_and_bad_archive(self):
        with self.assertRaises(SourceGap): read_bytes(b"not zip","sample.docx")
        with self.assertRaises(SourceGap): read_bytes(b"data","sample.docm")

class EvalTests(unittest.TestCase):
    def test_recall_and_gap_are_separate(self):
        s=Store(":memory:")
        try:
            s.ingest({"source_id":"a","original_id":"a","origin":"local","title":"synthetic","version":"1",
                 "fingerprint_kind":"not_available","fingerprint":None,"parser":"synthetic",
                 "blocks":[{"kind":"text","locator":{"type":"text_lines","line_start":1,"line_end":1},"text":"pressure marker"}]})
            r=evaluate(s,[{"id":"found","query":"áp suất","scope":["a"],"expected_ids":["a"]},
                          {"id":"missing","query":"unicorn","scope":["a"],"expect_gap":True}],k=5)
            self.assertEqual((r["mean_recall"],r["gap_passed"]),(1.0,1))
            self.assertEqual(r["relevance_cases"],1)
            with self.assertRaises(ValueError): evaluate(s,[{"id":"invalid","query":"x","scope":["a"],"expected_ids":["b"]}])
        finally:
            s.close()
