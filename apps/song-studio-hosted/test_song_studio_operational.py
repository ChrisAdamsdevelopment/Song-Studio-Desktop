"""Independent synthetic regression cases for operational routing and managed clips."""
import copy, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from song_studio import Studio, sha, validate, make_manifest
from song_studio_background import retrieve
from song_studio_breakdown import build_breakdown
from song_studio_workflow import TOPICS
from test_song_studio_background import STAGES

def card(rid, mode, genres, stages=("compose","style","package","develop"), models=("model-independent",), pack="pack-2-style-descriptors"):
    return {"id":rid,"revision":2,"type":"knowledge","title":rid,"status":"reviewed","source_ids":["source-a"],"evidence_type":"inference","content":"Procedure: do the requested job.\n\nException: preserve user constraints.\n\nAcceptance test: inspect exact result.","details":{"creative_retrieval":True,"domain":"creative_playbook","playbook_card":{"pack_id":pack,"stages":list(stages),"task_modes":[mode],"genres":genres,"applicable_models":list(models),"activation_condition":"test only","acceptance_test":"inspect result","evidence_status":"untested"}}}
def fixture():
    rows={"source-a":{"id":"source-a","type":"source","revision":1,"status":"reviewed","content":"PRIVATE SOURCE CANARY"}}
    for rid,mode,g,pack in [
        ("short","bar-budget-math",["all-short-form-genres"],"pack-6-short-form-breakdowns"),
        ("metal","genre-blueprint",["metal"],"pack-4-genre-blueprints"),
        ("edm","genre-blueprint",["edm"],"pack-4-genre-blueprints"),
        ("field","field-allocation",["all-genres"],"pack-2-style-descriptors"),
        ("duet","duet",["all-vocal-genres"],"pack-5-duets-vocals"),
        ("solo","vocal-persona",["all-vocal-genres"],"pack-5-duets-vocals"),
        ("satire","satire-subtext",["all-lyric-genres"],"pack-1-lyric-craft"),
        ("prosody","prosody-check",["all-lyric-genres"],"pack-1-lyric-craft"),
        ("genre","genre-routing",["metal","edm","rap"],"pack-4-genre-blueprints"),
        ("model","mcp-transport-validation",["all-genres"],"pack-7-models-refinement"),
    ]:
        rows[rid]=card(rid,mode,g,pack=pack,models=("suno-v6.1",) if rid=="model" else ("model-independent",))
    rows["archived"]=card("archived","bar-budget-math",["metal"]);rows["archived"]["details"]["creative_retrieval"]=False;rows["archived"]["content"]="ARCHIVE CANARY"
    rows["plan"]=card("plan","bar-budget-math",["metal"]);rows["plan"]["details"]["artifact_status"]="plan"
    rows["disputed"]=card("disputed","bar-budget-math",["metal"]);rows["disputed"]["status"]="disputed"
    rows["missing-source"]=card("missing-source","bar-budget-math",["metal"]);rows["missing-source"]["source_ids"]=["nope"]
    return rows
class OperationalRouting(unittest.TestCase):
    def test_negative_controls_and_full_cards(self):
        rows=fixture();store=SimpleNamespace(current=lambda:rows)
        def route(q):
            packet=retrieve(store,q,"pre_draft")
            self.assertLessEqual(len(packet["records"]),7)
            self.assertNotIn("CANARY",str(packet))
            for r in packet["records"]:
                self.assertEqual(r["guidance"],rows[r["id"]]["content"])
                self.assertEqual(r["sha256"],sha(rows[r["id"]]))
                self.assertEqual(r["sources"][0]["sha256"],sha(rows["source-a"]))
            return {r["id"] for r in packet["records"]}
        self.assertTrue({"short","metal","field","model"}<=route("30-second deathcore instrumental v6.1 breakdown"))
        self.assertFalse({"duet","solo","satire","prosody","genre","edm","archived","plan","disputed","missing-source"}&route("30-second deathcore instrumental v6.1 breakdown"))
        self.assertTrue("duet" in route("metal clean harsh duet v6.1"))
        self.assertNotIn("solo",route("metal clean harsh duet v6.1"))
        self.assertNotIn("satire",route("plain anthem without satire"))
        self.assertNotIn("model",route("30 second instrumental v6"))
        self.assertNotIn("model",route("30 second instrumental v5.5"))
        self.assertNotIn("metal",route("dubstep instrumental drop"))
        self.assertNotIn("duet",route("rock no duet"))
        rows["source-a"]["status"]="disputed"
        self.assertEqual(retrieve(store,"30-second deathcore instrumental v6.1","pre_draft")["records"],[])
    def test_classified_store_never_falls_back(self):
        rows=fixture()
        for r in rows.values():
            if r.get("type")=="knowledge":r["details"]["creative_retrieval"]=False
        self.assertEqual(retrieve(SimpleNamespace(current=lambda:rows),"metal","pre_draft")["records"],[])
class ManagedInstrumental(unittest.TestCase):
    def test_cue_only_mode_and_exact_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows=fixture();store=SimpleNamespace(current=lambda:rows)
            pins=[{"id":"fixture","revision":1,"sha256":"a"*64}]
            studio=Studio(Path(tmp)/"songs.sqlite",lambda:pins,lambda q,s:retrieve(store,q,s))
            rid=studio.start("30 second deathcore instrumental v6.1 breakdown",mode="instrumental")["run_id"]
            for stage,payload in STAGES.items():studio.record_stage(rid,stage,payload)
            c=studio.submit_breakdown(rid,"Test clip",30,"deathcore",160,"v6.1")
            self.assertTrue(c["validation"]["pass"])
            self.assertEqual(c["draft"]["breakdown_execution"],build_breakdown())
            self.assertEqual(c["draft"]["lyrics"],build_breakdown()["package"]["lyrics"])
            cid,ph=c["candidate_id"],c["package_sha256"]
            with self.assertRaises(ValueError):studio.prepare_suno_handoff(rid,cid,ph)
            packet=studio.get_run(rid)["events"]
            methods=[e["data"] for e in packet if e["kind"]=="background_retrieved"][-1]
            self.assertIn("short",[r["id"] for r in methods["records"]])
            for dimension in ("originality","cross_field"):
                findings=[dict(topic=t,quote="Immediate full-band impact",observation="Synthetic cue fixture, not artistic review",action="Knowledge short: reserve a compact bar budget") for t in TOPICS[dimension]]
                studio.record_review(rid,cid,ph,dimension,findings,"retain")
            with self.assertRaises(ValueError):studio.prepare_suno_handoff(rid,cid,ph)
            studio.select(rid,cid,ph,"I approve this exact package")
            handoff=studio.prepare_suno_handoff(rid,cid,ph)
            self.assertEqual(handoff["provider_options"],dict(instrumental=True,model="v6.1",duration=30,duration_strict=True))
            self.assertEqual(handoff["fields"]["lyrics"],c["draft"]["lyrics"])
            self.assertEqual(Studio(studio.db,lambda:pins,lambda q,s:retrieve(store,q,s)).prepare_suno_handoff(rid,cid,ph),handoff)
            m=make_manifest("Instrumental","instrumental","",[],None,.03,[])
            p=dict(c["draft"],lyrics="[Breakdown]\nActually sung words")
            self.assertFalse(validate(m,p)["pass"])
            with self.assertRaises(ValueError):studio.submit_breakdown(rid,"Invalid model",model="v5")
class KnowledgeRefresh(unittest.TestCase):
    def test_same_song_refresh_preserves_history_and_requires_new_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=SimpleNamespace(current=fixture)
            pins=[{"id":"fixture","revision":1,"sha256":"a"*64}]
            studio=Studio(Path(tmp)/"songs.sqlite",lambda:pins,lambda q,s:retrieve(store,q,s))
            rid=studio.start("30 second deathcore instrumental v6.1 breakdown",mode="instrumental")["run_id"]
            for stage,payload in STAGES.items():studio.record_stage(rid,stage,payload)
            c=studio.submit_breakdown(rid,"Original clip")
            original=studio.get_run(rid)
            studio.save_working_copy(rid,0,"Saved lyrics","[Breakdown]","Deathcore")
            pins[:]=[{"id":"fixture","revision":2,"sha256":"b"*64}]
            self.assertFalse(studio.get_run(rid)["current"])
            with self.assertRaises(ValueError):studio.refresh_knowledge(rid,"0"*64,"Refresh methods, preserve history")
            r=studio.refresh_knowledge(rid,original["knowledge_sha256"],"Refresh methods, preserve history")
            self.assertEqual(r["status"],"refreshed")
            after=studio.get_run(rid)
            self.assertTrue(after["current"]);self.assertEqual(after["candidates"],original["candidates"])
            self.assertEqual(after["working_copy"]["lyrics"],"[Breakdown]")
            events=[e["data"] for e in after["events"] if e["kind"]=="knowledge_refreshed"]
            self.assertEqual(events[0]["prior_pins"],original["knowledge"])
            with self.assertRaisesRegex(ValueError,"historical candidate"):
                studio.critique_context(rid,c["candidate_id"],"cross_field")
            with self.assertRaisesRegex(ValueError,"Refresh the song plan"):
                studio.submit_breakdown(rid,"New clip")
            studio.record_stage(rid,"plan",STAGES["plan"])
            new=studio.submit_breakdown(rid,"New clip")
            self.assertTrue(new["validation"]["pass"])
            self.assertEqual(len(studio.get_run(rid)["candidates"]),2)
            self.assertEqual(studio.refresh_knowledge(rid,r["knowledge_sha256"],"Refresh methods, preserve history")["status"],"already_current")
if __name__=="__main__":unittest.main()
