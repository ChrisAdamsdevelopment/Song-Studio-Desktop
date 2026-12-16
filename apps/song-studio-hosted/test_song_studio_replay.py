import copy
import tempfile
import unittest
from pathlib import Path
from music_kb import Store, FIELDS
from song_studio import sha
from song_studio_host_store import export_workspace
from song_studio_replay import plan_replay, rehearse
from test_song_studio_migration_reconcile import _make_source, _make_knowledge

def promote(store, record, expected=0):
    p=store.propose(record,expected,"test","fixture")
    return store.promote(p["proposal_id"],"test","fixture")

class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/"source")
        self.t=Store(Path(self.tmp.name)/"target")
        base=_make_source("src-base","Common source content")
        promote(self.s,base)
        promote(self.t,base)
        revised=dict(base,content="Updated source content")
        promote(self.s,revised,1)
        promote(self.s,_make_knowledge("kb-method",content="Method from revised source"))
        promote(self.t,_make_source("src-hosted-only","Only target content"))
        self.t.propose(_make_source("src-pending","Target pending"),0,"test","pending")
    def bundles(self):
        return export_workspace(self.s.root),export_workspace(self.t.root)
    def plan(self,s,t):
        return plan_replay(s,t,check_guidance_pins=False)
    def test_additive_replay_preserves_hosted(self):
        s,t=self.bundles()
        hs,ht=sha(s),sha(t)
        p=self.plan(s,t)
        self.assertFalse(p["blockers"],p["blockers"])
        self.assertIn("src-base",p["envelope_divergences"])
        self.assertEqual([x["id"] for x in p["actions"]],["src-base","kb-method"])
        r=rehearse(s,t,p,check_guidance_pins=False)
        self.assertEqual(len(r["receipts"]),2)
        self.assertEqual(r["target_revisions_preserved"],2)
        self.assertEqual(r["target_inbox_preserved"],3)
        self.assertFalse(r["production_mutated"])
        self.assertEqual((sha(s),sha(t)),(hs,ht))
    def test_conflict_blocked(self):
        r={k:self.t.get("src-base")[k] for k in FIELDS}
        promote(self.t,dict(r,content="Conflicting source revision"),1)
        s,t=self.bundles()
        p=self.plan(s,t)
        self.assertTrue(any(x["category"]=="content_conflict" for x in p["blockers"]))
        with self.assertRaisesRegex(ValueError,"Unresolved"):
            rehearse(s,t,p,check_guidance_pins=False)
    def test_pending_blocked(self):
        self.t.propose(_make_knowledge("kb-method",content="Competing pending method"),0,"test","pending")
        s,t=self.bundles()
        p=self.plan(s,t)
        self.assertTrue(any(x["category"]=="target_pending_review_required" for x in p["blockers"]))
        with self.assertRaisesRegex(ValueError,"Unresolved"):
            rehearse(s,t,p,check_guidance_pins=False)
    def test_source_pin_drift_is_reported(self):
        r={k:self.s.get("src-base")[k] for k in FIELDS}
        promote(self.s,dict(r,content="Further revised source content"),2)
        s,t=self.bundles()
        p=self.plan(s,t)
        result=rehearse(s,t,p,check_guidance_pins=False)
        self.assertEqual(result["source_pin_review_required"],["kb-method"])
    def test_plan_tampering_and_staleness(self):
        s,t=self.bundles()
        p=self.plan(s,t)
        before=sha(s)
        p["actions"][0]["record"]["details"]["creator"]="altered"
        self.assertEqual(sha(s),before)
        with self.assertRaisesRegex(ValueError,"changed"):
            rehearse(s,t,p,check_guidance_pins=False)
        p=self.plan(s,t)
        bad=copy.deepcopy(p);bad["actions"][0]["record"]["content"]="altered"
        with self.assertRaisesRegex(ValueError,"changed"):
            rehearse(s,t,bad,check_guidance_pins=False)
        promote(self.t,_make_source("src-new-target","Target changed"))
        _,t2=self.bundles()
        with self.assertRaisesRegex(ValueError,"changed"):
            rehearse(s,t2,p,check_guidance_pins=False)

if __name__=="__main__":
    unittest.main()
