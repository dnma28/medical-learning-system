from unittest import TestCase
from hoc90_v3.lesson import lesson_plan
from hoc90_v3.navigation import SCHEMA

class LessonTests(TestCase):
    def test_lens_roles_and_missing_source(self):
        sources=[dict(source_id=s,sha256=str(i),url=None,title=s,modified_time=None,
                      sparse_pages=[]) for i,s in enumerate(("a","b","c"))]
        index={"schema":SCHEMA,"sources":sources,"concepts":[
            {"aliases":["pressure"],"pages":[[0,1,9],[1,2,2],[2,3,3]]}]}
        catalog={"a":{"family":"a","domains":["foundation"]},
                 "b":{"family":"b","domains":["organs"]},
                 "c":{"family":"b","domains":["organs"]}}
        lenses=[dict(role="foundation",query="pressure",domains=["foundation"]),
                dict(role="mechanism",query="pressure",domains=["organs"]),
                dict(role="transfer",query="missing",domains=["clinical"])]
        out=lesson_plan(index,dict(goal="demo",lenses=lenses),catalog)
        self.assertEqual(out["distinct_source_families"],2)
        self.assertEqual(out["lenses"][0]["candidates"][0]["source_id"],"a")
        self.assertEqual(len(out["lenses"][1]["candidates"]),1)
        self.assertFalse(out["lenses"][2]["candidates"])
