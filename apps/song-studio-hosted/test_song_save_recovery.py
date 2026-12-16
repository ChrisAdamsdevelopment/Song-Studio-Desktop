"""SWE-111 real SQLite, synthetic workspace HTTP and rollback tests."""
import unittest, tempfile, hashlib, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio import Studio, transaction
from song_studio_host import Settings, OwnerVerifier, create_app
from test_song_creation import Snapshot, PINS, KEY

class SaveRecovery(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.studio=Studio(Path(temp.name)/"runs.sqlite",lambda:PINS)
        self.rid=self.studio.create_song(KEY,"First","Idea")["run_id"]
    def save(self,**overrides):
        args=dict(expected_revision=1,title="First",lyrics="My words",style="Folk",request_id="b"*32)
        args.update(overrides)
        return self.studio.save_working_copy(self.rid,**args)
    def test_duplicate_and_conflicting_request(self):
        first=self.save()
        self.assertEqual(first,self.save())
        with self.assertRaisesRegex(ValueError,"save request conflict"):
            self.save(lyrics="Different")
        events=self.studio.get_run(self.rid)["events"]
        self.assertEqual(sum(e["kind"]=="working_copy_saved" for e in events),2)
        self.assertEqual(sum(e["kind"]=="working_copy_save_receipt" for e in events),1)
    def test_later_revision_never_overwritten(self):
        self.save()
        self.studio.save_working_copy(self.rid,2,"First","Newer","Folk")
        with self.assertRaisesRegex(ValueError,"Song changed elsewhere"):
            self.save()
        self.assertEqual(self.studio.get_run(self.rid)["working_copy"]["lyrics"],"Newer")
        with self.assertRaisesRegex(ValueError,"Song changed elsewhere"):
            self.save(request_id="c"*32)
    def test_atomic_rollback(self):
        event=self.studio.event
        def fail(c,r,kind,data):
            event(c,r,kind,data)
            if kind=="working_copy_save_receipt":raise RuntimeError("interrupted")
        with patch.object(self.studio,"event",side_effect=fail):
            with self.assertRaises(RuntimeError):self.save()
        self.assertEqual(self.studio.get_run(self.rid)["working_copy"]["revision"],1)
        self.assertEqual(self.save()["revision"],2)
    def test_concurrent_replay(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.save(),range(8)))
        self.assertTrue(all(r==results[0] for r in results))
        self.assertEqual(self.studio.get_run(self.rid)["working_copy"]["revision"],2)
    def test_arrangement_persistence_and_old_client_compatibility(self):
        note="Arrangement plan: 160 BPM, 4/4, target 0:30, manual sections, Build 4 bars > Breakdown 12 bars > Outro 4 bars"
        first=self.save(style="Deathcore; 160 BPM, 4/4",arrangement_note=note)
        self.assertEqual(first["arrangement_note"],note)
        self.assertEqual(first,self.save(style=first["style"],arrangement_note=note))
        with self.assertRaisesRegex(ValueError,"save request conflict"):
            self.save(style=first["style"],arrangement_note="")
        # Older client may save other fields without knowing arrangement exists.
        second=self.studio.save_working_copy(self.rid,2,"First","My words","Deathcore")
        self.assertEqual(second["arrangement_note"],note)
        reopened=Studio(self.studio.db,lambda:PINS)
        self.assertEqual(reopened.get_run(self.rid)["working_copy"]["arrangement_note"],note)
        with self.assertRaisesRegex(ValueError,"invalid arrangement"):
            reopened.save_working_copy(self.rid,3,"First","My words","Deathcore",arrangement_note="not a plan")
        self.assertEqual(reopened.get_run(self.rid)["working_copy"]["revision"],3)
        cleared=reopened.save_working_copy(self.rid,3,"First","My words","Deathcore",arrangement_note="")
        self.assertEqual(cleared["arrangement_note"],"")
        self.assertEqual([e["data"].get("arrangement_note") for e in reopened.get_run(self.rid)["events"] if e["kind"]=="working_copy_saved"],[None,note,note,""])
    def test_invalid_id(self):
        for invalid in ("bad",42,"z"*32):
            with self.assertRaises(ValueError):self.save(request_id=invalid)
        self.assertEqual(self.studio.get_run(self.rid)["working_copy"]["revision"],1)

class SaveHTTP(unittest.TestCase):
    def test_owner_replay_conflict_and_validation(self):
        ws=Snapshot()
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def headers(sub):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})}
        with patch("song_studio_host_store.knowledge_pins",return_value=PINS),patch("song_studio_background.retrieve",return_value={"records":[{"id":"fixture"}]}):
            rid=ws.call("create_song",KEY,"First","Idea")["run_id"]
            b=dict(run_id=rid,request_id="b"*32,expected_revision=1,title="First",lyrics="My words",style="Folk",exclude="",reference_notes="",source_candidate_id=None,arrangement_note="Arrangement plan: 160 BPM, 4/4, target 0:30, manual sections, Build 4 bars > Breakdown 12 bars > Outro 4 bars")
            with TestClient(create_app(s,ws,v),base_url=s.origin) as c:
                path="/api/songs/save"
                self.assertEqual(c.post(path,json=b).status_code,401)
                self.assertEqual(c.post(path,json=b,headers=headers("other")).status_code,401)
                self.assertEqual(c.post(path,json=dict(b,request_id=None),headers=headers("owner")).status_code,400)
                first=c.post(path,json=b,headers=headers("owner"))
                self.assertEqual(first.status_code,200,first.text)
                self.assertEqual(first.headers["Cache-Control"],"no-store")
                self.assertEqual(first.json()["arrangement_note"],b["arrangement_note"])
                self.assertEqual(c.post(path,json=dict(b,arrangement_note=None),headers=headers("owner")).status_code,400)
                self.assertEqual(c.post(path,json=b,headers=headers("owner")).json(),first.json())
                self.assertEqual(c.post(path,json=dict(b,lyrics="Different"),headers=headers("owner")).status_code,409)
                ws.call("save_working_copy",rid,2,"First","Newer","Folk")
                self.assertEqual(c.post(path,json=b,headers=headers("owner")).status_code,409)
                self.assertEqual(ws.call("get_run",rid)["working_copy"]["lyrics"],"Newer")

if __name__=="__main__":unittest.main()
