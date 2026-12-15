"""Pilot: explicit story coverage and evidence freshness, not reviewer authentication."""
import tempfile, unittest, hashlib
from pathlib import Path
from mission_gate import evaluate_dependencies,digest

IDS=frozenset({"SWE-102","SWE-104A","SWE-107A"})
class StoryGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.criteria={"SWE-102":"Managed suggestion, explicit apply and stale rejection",
                       "SWE-104A":"Website and MCP share canonical operation",
                       "SWE-107A":"Independent acceptance evidence"}
        self.scope=dict(mission_id="synthetic-swe-pilot",objective="bounded creative operation",
                        criteria=self.criteria.copy(),dependencies={k:["source.txt"] for k in IDS})
        self.mission=dict(mission_id=self.scope["mission_id"],objective=self.scope["objective"],
                          deliverables=[dict(id=k,acceptance=self.criteria[k]) for k in sorted(IDS)])
        (self.root/"source.txt").write_text("source-v1")
        (self.root/"result.txt").write_text("synthetic-test-receipt")
        self.reviews={k:dict(decision="accept",mission_id=self.scope["mission_id"],deliverable=k,
                        criterion_sha256=digest(self.criteria[k]),reviewer="synthetic-reviewer",
                        artifacts=[self.ref("result.txt")],dependencies=[self.ref("source.txt")]) for k in IDS}
    def ref(self,name):
        return dict(path=name,sha256=hashlib.sha256((self.root/name).read_bytes()).hexdigest())
    def check(self):
        return evaluate_dependencies(self.root,self.mission,self.scope,self.reviews,required=IDS)
    def test_complete_fixture(self):
        self.assertTrue(self.check()["complete"])
    def test_no_reviews(self):
        self.reviews={}
        self.assertEqual(set(self.check()["pending"]),IDS)
        self.assertFalse(self.check()["complete"])
    def test_omit_story_even_with_accepted_others(self):
        self.mission["deliverables"].pop()
        self.assertFalse(self.check()["complete"])
    def test_stale_source(self):
        (self.root/"source.txt").write_text("source-v2")
        self.assertFalse(self.check()["complete"])
        self.assertEqual(set(self.check()["pending"]),IDS)
    def test_changed_criterion(self):
        self.mission["deliverables"][0]["acceptance"]="UI only"
        self.assertFalse(self.check()["complete"])
    def test_missing_artifact(self):
        (self.root/"result.txt").unlink()
        self.assertFalse(self.check()["complete"])
    def test_wrong_story_receipt(self):
        self.reviews["SWE-102"]["deliverable"]="SWE-104A"
        self.assertIn("SWE-102",self.check()["pending"])
    def test_invalid_required(self):
        self.assertFalse(evaluate_dependencies(self.root,self.mission,self.scope,self.reviews,required=[] )["complete"])

if __name__=="__main__":unittest.main()
