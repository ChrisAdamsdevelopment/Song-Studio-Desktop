"""Regression gate: research is backstage, relevant, and bound to managed song delivery."""
import tempfile,unittest
from pathlib import Path
from song_studio import Studio,sha
from song_studio_background import retrieve
from song_studio_workflow import TOPICS
class Records:
 def __init__(self):
  self.rows={}
  for rid,title,content in [
   ("suno-sty-producer-brief","Producer brief","Describe roles and audible relationships"),
   ("suno-sty-field-allocation","Field allocation","Separate Style from Lyrics and Exclude"),
   ("songwriting-performed-language","Performed language","Stress and breath"),
   ("edm-v-drop-architecture-20261209","EDM dubstep drops","Skrillex dubstep pre-drop silence and bass call response"),
   ("edm-v-sound-design-20261209","EDM bass synthesis","Clean sub beneath FM growls"),
   ("research-20261209-metal-i-deftones","Deftones metal style","Shoegaze alternative metal guitar"),
   ("src-private-canary","EDM secret","PRIVATE CANARY"),
   ("edm-v-artist-profiles-20261209","EDM plan","UNFINISHED CANARY")]:
   self.rows[rid]=dict(id=rid,title=title,content=content,revision=1,status="reviewed",type="source" if rid.startswith("src-") else "knowledge",tags=["music"],evidence_type="hypothesis",details={"artifact_status":"plan"} if "UNFINISHED" in content else {})
 def current(self):return self.rows
STAGES={
 "intent":{"objective":"Make dubstep with a huge bass drop","audience":"Festival listeners","emotional_posture":"Aggressive","keep":[],"avoid":[],"assumptions":[]},
 "identity":{"voice":"Instrumental","diction":"No words","perspective":"Instrumental","time":"Compact","imagery":"Mechanical","rhythm":"Half-time","influences":[]},
 "plan":{"sections":[{"label":"Drop","purpose":"Release tension","energy":"High","delivery":"Bass response"}],"hook_strategy":"Bass motif","rhyme_strategy":"Not applicable","performance":"Instrumental","contrast":"Short silence before impact","branches":[{"name":"Main","direction":"Clean sub and metallic growls"}],"single_branch_reason":"One requested direction"}
}
STYLE=dict(genre="Dark dubstep",pulse="140 BPM halftime",players="Clean sub under metallic growls",performance="Instrumental",arc="Short silence before impact",mix="Dry kick and centered sub")
class BackgroundTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.store=Records()
  self.studio=Studio(Path(self.tmp.name)/"test.sqlite",lambda:[{"id":"core","revision":1,"sha256":"a"*64}],lambda q,s:retrieve(self.store,q,s))
 def test_relevant_and_filtered(self):
  a=retrieve(self.store,"Skrillex dubstep drop FM bass","pre_draft")
  b=retrieve(self.store,"Deftones alternative metal shoegaze","pre_draft")
  ids=lambda p:{r["id"] for r in p["records"]}
  self.assertIn("edm-v-drop-architecture-20261209",ids(a))
  self.assertIn("research-20261209-metal-i-deftones",ids(b))
  self.assertNotIn("research-20261209-metal-i-deftones",ids(a))
  self.assertNotIn("edm-v-drop-architecture-20261209",ids(b))
  self.assertNotIn("CANARY",str(a))
 def plan(self):
  a=self.studio.start("Skrillex dubstep, huge festival drop",mode="style");rid=a["run_id"]
  self.assertTrue(a["background_methods"]["records"])
  for stage,payload in STAGES.items():r=self.studio.record_stage(rid,stage,payload)
  self.assertEqual(r["background_methods"]["stage"],"pre_draft")
  return rid,r["background_methods"]
 def test_anchored_review_and_package(self):
  rid,packet=self.plan()
  a=self.studio.submit(rid,"Fixture","",STYLE)
  cid=a["candidate_id"];ph=a["package_sha256"]
  self.assertEqual(a["draft"]["background_receipt"],packet["receipt_sha256"])
  def findings(d,action):
   return [{"topic":t,"quote":"Clean sub under metallic growls","observation":"Original fixture sound relationship","action":action} for t in TOPICS[d]]
  self.studio.record_review(rid,cid,ph,"originality",findings("originality","Retain fixture"),"retain")
  with self.assertRaises(ValueError):self.studio.record_review(rid,cid,ph,"cross_field",findings("cross_field","No knowledge trace"),"retain")
  with self.assertRaises(ValueError):self.studio.record_review(rid,cid,ph,"cross_field",findings("cross_field","Knowledge fabricated: bogus rationale for this song"),"retain")
  self.studio.record_review(rid,cid,ph,"cross_field",findings("cross_field","Knowledge "+packet["records"][0]["id"]+": separate clean low end from distorted timbre"),"retain")
  self.assertEqual(self.studio.package(rid,cid)["package_sha256"],ph)
 def test_stale_receipt(self):
  rid,packet=self.plan()
  self.studio.save_working_copy(rid,0,"Fixture","","New metal direction")
  with self.assertRaisesRegex(ValueError,"Refresh the song plan"):self.studio.submit(rid,"Fixture","",STYLE)
 def test_missing_receipt(self):
  rid,packet=self.plan()
  import sqlite3
  from contextlib import closing
  with closing(sqlite3.connect(self.studio.db)) as c:
   c.execute("delete from events where kind='background_retrieved'");c.commit()
  with self.assertRaisesRegex(ValueError,"Refresh the song plan"):self.studio.submit(rid,"Fixture","",STYLE)
 def test_changed_research(self):
  rid,packet=self.plan()
  self.store.rows[packet["records"][0]["id"]]["revision"]+=1
  with self.assertRaisesRegex(ValueError,"Refresh the song plan"):self.studio.submit(rid,"Fixture","",STYLE)
if __name__=="__main__":unittest.main()
