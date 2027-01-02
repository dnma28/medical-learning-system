"""Synthetic durable tutor state across separate connections and backups."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from hoc90_v3.learning import Learning
from hoc90_v3.progress import copy_database, main, summary
from hoc90_v3.store import Store


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "demo.sqlite"
        self.s = Store(self.path)
        self.addCleanup(self.s.close)
        self.t = Learning(self.s)
        self.s.ingest({"source_id":"one","origin":"local","original_id":"demo",
            "title":"Synthetic","version":"1","parser":"test","fingerprint":None,
            "fingerprint_kind":"not_available","blocks":[{"kind":"text","text":"just fixture",
                "locator":{"type":"pdf_page","page":2}}]})
        self.eid = self.s.search("fixture", ["one"])[0]["id"]
        self.s.review(self.eid, "LOCATOR_VERIFIED", "synthetic", "test")
        self.s.add_concept("goal", "Mục tiêu", "Goal", "demo")
        self.sid = self.t.start("a", "test", "goal", ["one"])["id"]
        self.q = self.t.open_question(self.sid, "Ý kiến?", 1, [self.eid], classification="foundational")["id"]

    def call(self, *args, path=None):
        f = io.StringIO()
        with contextlib.redirect_stdout(f):
            main(["--db", str(path or self.path), *args])
        return json.loads(f.getvalue())

    def test_no_history_no_creation(self):
        result = self.call("--learner","unknown")
        self.assertEqual(result["next_action"], "NO_RECORDED_PROGRESS")
        self.assertIsNone(result["focus_assessment"])
        self.assertIsNone(result["event_cursor"])
        self.assertEqual(result["counts"]["sessions"], 0)
        with self.assertRaises(FileNotFoundError):
            self.call("--learner", "a", path=self.folder/"missing")
        self.assertFalse((self.folder/"missing").exists())

    def test_exact_hints_reopen_and_answered_checkpoint(self):
        self.t.hint(self.sid,self.q,"Xem lại!")
        self.t.hint(self.sid,self.q,"Xem lại lần 2")
        rev = self.t.pause(self.sid)["revision"]
        self.s.close()
        a = self.call("--learner","a")
        self.assertTrue(a["resume_required"])
        self.assertEqual(a["session"]["revision"], rev)
        self.assertEqual(a["pending"]["last_hints"], ["Xem lại!", "Xem lại lần 2"])
        self.assertEqual(a["pending"]["question"]["text"], "Ý kiến?")
        self.assertNotIn("just fixture", str(a))
        with contextlib.closing(Store(self.path)) as s:
            t = Learning(s)
            t.resume(self.sid)
            t.answer(self.sid, self.q, "Câu trả lời")
        b = self.call("--learner", "a")
        self.assertGreater(b["event_cursor"], a["event_cursor"])
        self.assertEqual(b["pending"]["attempt"]["answer"], "Câu trả lời")
        self.assertEqual(b["next_action"], "RECHECK_THEN_ASSESS_RECORDED_ANSWER")

    def test_packet_and_progress_resume_at_the_same_step(self):
        self.t.hint(self.sid, self.q, "synthetic hint")
        self.t.pause(self.sid)
        def check(action, paused, attempt_id=None):
            progress = summary(self.s, "a")
            packet = self.t.packet(self.sid)
            self.assertEqual(packet["next_action"], action)
            self.assertEqual(packet["next_action"], progress["next_action"])
            self.assertEqual(packet["resume_required"], paused)
            self.assertEqual(packet["resume_required"], progress["resume_required"])
            self.assertEqual(packet["pending_question"], progress["pending"]["question"])
            self.assertEqual(packet["pending_attempt_id"], attempt_id)
            self.assertNotIn("private synthetic answer", json.dumps(packet))
            self.assertEqual(summary(self.s, "a")["event_cursor"], progress["event_cursor"])

        check("RECHECK_THEN_CONTINUE_EXACT_QUESTION", True)
        self.t.resume(self.sid)
        aid = self.t.answer(self.sid, self.q, "private synthetic answer")["id"]
        check("RECHECK_THEN_ASSESS_RECORDED_ANSWER", False, aid)
        self.t.pause(self.sid)
        check("RECHECK_THEN_ASSESS_RECORDED_ANSWER", True, aid)
        self.s.review(self.eid, "REVIEW_REQUIRED", "demo", "recheck")
        check("DEFER_OR_REVERIFY_PENDING", True, aid)
        self.assertIsNone(summary(self.s, "a")["focus_assessment"])
        self.assertEqual(summary(self.s, "a")["open_errors"], [])

    def test_learner_isolation_due_and_finished(self):
        att = self.t.answer(self.sid,self.q,"demo")
        self.t.assess(self.sid,att["id"],passed=False,criteria_met=[],feedback="test",observed_error="only-a")
        self.t.finish(self.sid)
        self.assertEqual(self.t.packet(self.sid)["next_action"], "SESSION_FINISHED")
        self.t.start("b","private-b","goal",["one"])
        with patch("hoc90_v3.progress.utc", return_value="2999-01-01T00:00:00+00:00"):
            a = self.call("--learner","a")
            b = self.call("--learner","b")
        self.assertEqual(a["due"][0]["level"], 0)
        self.assertEqual(a["open_errors"][0]["note"],"only-a")
        self.assertIsNone(a["session"])
        self.assertNotIn("private-b", str(a))
        self.assertNotIn("only-a", str(b))
        self.assertEqual(b["due"], [])

    def test_suspended_stale_question(self):
        self.s.add_concept("sub", "Nhánh", "Branch", "demo")
        self.s.add_edge("prerequisite","sub","goal","prepares","demo")
        self.t.hint(self.sid,self.q,"demo hint")
        self.t.branch(self.sid,"sub","gap")
        self.assertEqual(self.t.packet(self.sid)["next_action"], "CHECK_BRANCH_OR_RETURN")
        self.s.review(self.eid,"REVIEW_REQUIRED","demo","changed")
        result = summary(self.s,"a")
        self.assertEqual(result["suspended"][0]["last_hints"], ["demo hint"])
        self.assertFalse(result["suspended"][0]["references"])
        self.t.return_branch(self.sid)
        self.assertEqual(summary(self.s,"a")["next_action"], "DEFER_OR_REVERIFY_PENDING")

    def test_copy_includes_committed_wal_snapshot_without_overwrite(self):
        self.s.db.execute("PRAGMA journal_mode=WAL")
        self.t.hint(self.sid,self.q,"in WAL")
        bak = self.folder/"bak.sqlite"
        new = self.folder/"new.sqlite"
        self.assertEqual(self.call("--backup-all", str(bak))["scope"],"ALL_LEARNERS_AND_SOURCES")
        self.t.hint(self.sid,self.q,"after backup")
        self.call("--restore-from", str(bak), path=new)
        self.assertEqual(self.call("--learner","a",path=new)["pending"]["last_hints"], ["in WAL"])
        with self.assertRaises(FileExistsError):
            self.call("--restore-from", str(bak), path=self.path)
        self.assertEqual(self.call("--learner","a")["pending"]["last_hints"][-1],"after backup")
        with self.assertRaises(FileExistsError):
            copy_database(self.path, bak)
        empty = self.folder/"empty"
        empty.touch()
        with self.assertRaises(ValueError):
            copy_database(empty, self.folder/"unused")

    def test_private_export_and_git_block(self):
        out = self.folder/"progress.json"
        receipt = self.call("--learner","a","--out",str(out))
        self.assertNotIn("pending", receipt)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["pending"]["question"]["id"],self.q)
        with self.assertRaises(FileExistsError):
            self.call("--learner","a","--out",str(out))
        git = self.folder/"project"
        (git/".git").mkdir(parents=True)
        with self.assertRaises(ValueError):
            copy_database(self.path,git/"backup")
