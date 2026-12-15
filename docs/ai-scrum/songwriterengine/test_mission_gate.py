import unittest,tempfile,hashlib,copy
from pathlib import Path
from mission_gate import evaluate,digest,REQUIRED
class MissionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)
  (self.root/"proof.txt").write_text("fixture only",encoding="utf-8")
  self.criteria={k:"criterion "+k for k in sorted(REQUIRED)}
  self.scope={"mission_id":"fixture","objective":"parent objective","criteria":self.criteria}
  self.m={"mission_id":"fixture","objective":"parent objective","state":"open","deliverables":[{"id":k,"acceptance":v,"status":"baseline"} for k,v in self.criteria.items()]}
  self.ref={"path":"proof.txt","sha256":hashlib.sha256((self.root/"proof.txt").read_bytes()).hexdigest()}
  self.reviews={k:{"mission_id":"fixture","deliverable":k,"decision":"accept","reviewer":"synthetic reviewer","criterion_sha256":digest(v),"artifacts":[self.ref.copy()]} for k,v in self.criteria.items()}
 def result(self):return evaluate(self.root,self.m,self.scope,self.reviews)
 def test_all_accepted(self):self.assertTrue(self.result()["complete"])
 def test_side_task_does_not_close(self):
  self.m["side_tasks"]=[{"status":"complete"}];self.reviews={}
  self.assertEqual(len(self.result()["pending"]),14)
 def test_self_attested_completion(self):
  self.m["state"]="complete";self.reviews={}
  for r in self.m["deliverables"]:r["status"]="complete"
  self.assertFalse(self.result()["complete"])
 def test_missing_deliverable(self):
  self.m["deliverables"].pop();self.assertFalse(self.result()["complete"])
 def test_duplicate_deliverable(self):
  self.m["deliverables"].append(self.m["deliverables"][0]);self.assertFalse(self.result()["complete"])
 def test_changed_scope(self):
  self.m["objective"]="narrowed";self.assertFalse(self.result()["complete"])
 def test_changed_criterion(self):
  self.m["deliverables"][0]["acceptance"]="easy";self.assertFalse(self.result()["complete"])
 def test_wrong_parent_review(self):
  self.reviews["A"]["mission_id"]="other";self.assertFalse(self.result()["complete"])
 def test_changed_evidence(self):
  (self.root/"proof.txt").write_text("changed");self.assertFalse(self.result()["complete"])
 def test_missing_evidence(self):
  self.reviews["A"]["artifacts"]=[];self.assertFalse(self.result()["complete"])
 def test_path_traversal(self):
  self.reviews["A"]["artifacts"][0]["path"]="../proof.txt";self.assertFalse(self.result()["complete"])
 def test_rejected_review(self):
  self.reviews["A"]["decision"]="reject";self.assertFalse(self.result()["complete"])

class DependencyTests(MissionTests):
 def setUp(self):
  super().setUp()
  self.scope["dependencies"]={k:[] for k in REQUIRED}
  self.scope["dependencies"]["C"]=["input.txt"]
  (self.root/"input.txt").write_text("source v1",encoding="utf-8")
  for r in self.reviews.values():r["dependencies"]=[]
  self.reviews["C"]["dependencies"]=[{"path":"input.txt","sha256":hashlib.sha256((self.root/"input.txt").read_bytes()).hexdigest()}]
 def result(self):
  from mission_gate import evaluate_dependencies
  return evaluate_dependencies(self.root,self.m,self.scope,self.reviews)
 def test_dependency_changed_but_report_same(self):
  (self.root/"input.txt").write_text("source v2",encoding="utf-8")
  self.assertIn("C",self.result()["pending"]);self.assertFalse(self.result()["complete"])
 def test_dependency_missing(self):
  self.reviews["C"]["dependencies"]=[];self.assertFalse(self.result()["complete"])
 def test_unapproved_dependency_policy(self):
  del self.scope["dependencies"];self.assertFalse(self.result()["complete"])
 def test_dependency_wrong_path(self):
  self.reviews["C"]["dependencies"]=[self.ref.copy()];self.assertFalse(self.result()["complete"])
 def test_nested_side_task_mimics_closeout(self):
  self.m["side_tasks"]=[{"state":"complete","text":"close out entire mission"}]
  del self.reviews["G"]
  self.assertEqual(self.result()["pending"],["G"])

if __name__=="__main__":unittest.main()
