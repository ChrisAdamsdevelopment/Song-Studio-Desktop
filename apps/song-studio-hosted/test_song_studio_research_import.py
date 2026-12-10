"""Regression tests for the owner-private additive research import."""
import copy,contextlib,unittest
from song_studio_research_import import merge_research
from song_studio import sha
from music_kb import FIELDS
class Fixture:
    def __init__(self):
        self.b={"format":"triple7-workspace/2","records":[],"inbox":{},"documents":{},"songs":{"runs":[],"candidates":[],"events":[]},"journal":{"prior.md":"untouched"}}
    @contextlib.contextmanager
    def transaction(self):yield None
    def _load(self,c):return copy.deepcopy(self.b)
    def _save(self,c,b):self.b=b
def record():
    return dict(id="src-research-fixture",type="source",title="Synthetic test",content="Synthetic research source for test",status="reviewed",evidence_type="hypothesis",source_ids=[],tags=["test"],platform="suno",model_version="unknown",confidence_rationale="Test only",visibility="local",rights="Synthetic",details={"creator":"test","locator":"test","accessed_at":"2026-12-09"},supersedes=[])
def batch():return {"format":"triple7-research/1","records":[record()],"journal":{"research-import/test.md":"synthetic"}}
class ResearchImportTests(unittest.TestCase):
    def test_additive_idempotence(self):
        ws=Fixture(); original=copy.deepcopy(ws.b)
        a=merge_research(ws,batch())
        self.assertEqual(a["added"],1)
        self.assertEqual(ws.b["songs"],original["songs"])
        self.assertEqual(ws.b["journal"]["prior.md"],"untouched")
        self.assertEqual(merge_research(ws,batch())["identical"],1)
        self.assertEqual(sha(ws.b),a["sha256"])
    def test_conflict_rollback(self):
        ws=Fixture(); merge_research(ws,batch()); before=sha(ws.b)
        b=batch();b["records"][0]["content"]="conflicting"
        with self.assertRaises(ValueError):merge_research(ws,b)
        self.assertEqual(sha(ws.b),before)
    def test_private_only(self):
        ws=Fixture();b=batch();b["records"][0]["visibility"]="shared";before=sha(ws.b)
        with self.assertRaises(ValueError):merge_research(ws,b)
        self.assertEqual(sha(ws.b),before)
    def test_archive_path(self):
        ws=Fixture();b=batch();b["journal"]["research-import/../x.md"]="bad";before=sha(ws.b)
        with self.assertRaises(ValueError):merge_research(ws,b)
        self.assertEqual(sha(ws.b),before)
if __name__=="__main__":unittest.main()
