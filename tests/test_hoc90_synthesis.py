"""Synthetic local windows only. No model, network, store, or learner."""
import contextlib
import hashlib
import io
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from medical_learning_system.cli import hoc90_synthesis as links


class SynthesisTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.a = self.window("first.txt", "light drives a pump\n", "physics")
        self.b = self.window("second.csv", '"máy bơm","tạo\náp suất"\n', "lab")

    def window(self, name, data, family, source=None, revision="v1"):
        path = self.root / name
        content = data.encode()
        path.write_bytes(content)
        return ["--window", source or name, revision, family, str(path),
                hashlib.sha256(content).hexdigest(), "1", "1"]

    def run_case(self, *windows, concepts=("light", "pump|máy bơm", "áp suất|pressure")):
        args = [v for term in concepts for v in ("--concept", term)]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = links.main(args + sum(windows, []))
        self.assertFalse(out.getvalue() and err.getvalue())
        return code, json.loads(err.getvalue() if err.getvalue() else out.getvalue())

    def test_cross_language_chain_preserves_table_and_line_locators(self):
        code, result = self.run_case(self.a, self.b)
        self.assertEqual((code, result["status"]), (0, "EVIDENCE_CANDIDATES"))
        self.assertEqual(len(result["links"]), 2)
        a, b = result["passages"]
        self.assertEqual(a["origins"][0]["locator"], {"line": 1})
        self.assertEqual(b["origins"][0]["locator"], {"record": 1, "line_start": 1, "line_end": 2})
        self.assertEqual(b["origins"][0]["cells"], ["máy bơm", "tạo\náp suất"])
        self.assertEqual(b["origins"][0]["revision"], "v1")
        self.assertEqual(b["origins"][0]["sha256"], self.b[-3])
        self.assertEqual([x["candidates"] for x in result["links"]], [[0], [1]])

    def test_group_copy_preserve_opposite_and_distinct_locations(self):
        copy = self.window("copy.md", "light drives a pump\n", "physics")
        other = self.window("other.md", "light never drives a pump\n", "other")
        _, result = self.run_case(self.a, self.a, copy, other, self.b)
        self.assertEqual(len(result["passages"]), 3)
        self.assertEqual(len(result["passages"][0]["origins"]), 2)
        self.assertEqual(result["links"][0]["candidates"], [0, 1])
        self.assertEqual(result["links"][0]["status"], "REVIEW_REQUIRED")

    def test_no_bridge_from_substring_or_different_lines(self):
        partial = self.window("split.md", "spotlight pump\nlight\n", "lab")
        partial[-1] = "2"
        code, result = self.run_case(partial, self.b)
        self.assertEqual((code, result["status"]), (1, "SOURCE_GAP"))
        self.assertEqual(result["links"][0]["candidates"], [])
        self.assertEqual(len(result["links"][1]["candidates"]), 1)

    def test_changed_source_gives_no_partial_output(self):
        (self.root / "second.csv").write_text("changed")
        code, result = self.run_case(self.a, self.b)
        self.assertEqual((code, result), (1, {"status": "REVIEW_REQUIRED"}))

    def test_mixed_revisions_and_conflicting_hashes_rejected(self):
        for revision in ("v1", "v2"):
            changed = self.window("other.txt", "new", "physics", "first.txt", revision)
            self.assertEqual(self.run_case(self.a, changed), (1, {"status": "REVIEW_REQUIRED"}))

    def test_alias_overlap_and_bad_digest_are_rejected(self):
        for terms in (("light", "light|lamp"), ("", "pump"), ("one",)):
            self.assertEqual(self.run_case(self.a, concepts=terms)[0], 1)
        self.a[-3] = ""
        self.assertEqual(self.run_case(self.a)[0], 1)

    def test_single_occurrence_cannot_supply_both_ends(self):
        self.assertEqual(self.run_case(self.a, concepts=("light", "light drives"))[0], 1)

    @unittest.skipUnless(importlib.util.find_spec("fitz"), "requires pdf-native")
    def test_physical_pdf_and_overlapping_windows(self):
        import fitz

        path = self.root / "lab.pdf"
        with fitz.open() as doc:
            doc.new_page().insert_text((50, 70), "unrelated text on the first page")
            doc.new_page().insert_text((50, 70), "a water pump changes pressure")
            doc.save(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        pdf = ["--window", "lab", "r2", "experiment", str(path), digest, "1", "2"]
        code, packet = self.run_case(self.a, pdf, pdf[:-2] + ["2", "2"])
        self.assertEqual(code, 0)
        origins = packet["passages"][1]["origins"]
        self.assertEqual(len(origins), 1)
        self.assertEqual(origins[0]["pdf_page"], 2)
        self.assertEqual(origins[0]["sha256"], digest)

    def test_same_source_revision_drift_without_byte_change(self):
        other = self.a.copy()
        other[2] = "v2"
        self.assertEqual(self.run_case(self.a, other), (1, {"status": "REVIEW_REQUIRED"}))

    def test_original_single_window_lookup_still_ranks(self):
        from medical_learning_system.cli.hoc90_context import lookup

        result = lookup(Path(self.a[4]), 1, 1, self.a[5], "pump")
        self.assertEqual(result["status"], "EVIDENCE_CANDIDATES")
        self.assertEqual(result["evidence"][0]["locator"], {"line": 1})

    def test_no_path_or_text_in_error(self):
        self.b[4] = str(self.root / "absent.csv")
        self.assertEqual(self.run_case(self.a, self.b), (1, {"status": "SOURCE_GAP"}))
