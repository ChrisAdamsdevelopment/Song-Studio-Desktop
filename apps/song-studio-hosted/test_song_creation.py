"""Actual SQLite and HTTP creation/recovery regressions; no external services."""
import copy, hashlib, tempfile, threading, time, unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import contextmanager
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio import Studio, transaction
from song_studio_host import Settings, OwnerVerifier, create_app
from song_studio_host_store import Workspace, materialize, export_workspace

KEY = "a"*32
PINS = [{"id":"fixture","revision":1,"sha256":"a"*64}]

class StudioCreation(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"runs.sqlite"
        self.studio=Studio(self.path,lambda:PINS)
    def counts(self):
        with transaction(self.path) as c:
            return tuple(c.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in ("runs","events"))
    def test_first_revision_and_replay(self):
        r=self.studio.create_song(KEY,"First title","An idea")
        self.assertFalse(r["replayed"])
        run=self.studio.get_run(r["run_id"])
        self.assertEqual(run["manifest"]["brief"],"An idea")
        self.assertEqual(run["working_copy"]["revision"],1)
        self.assertEqual(run["working_copy"]["title"],"First title")
        self.assertEqual(self.counts(),(1,3))
        self.studio.save_working_copy(r["run_id"],1,"Edited title","My words","Folk")
        # A restarted process and changed knowledge cannot erase the saved revision.
        reopened=Studio(self.path,lambda:[])
        self.assertEqual(reopened.create_song(KEY,"First title","An idea"),{"run_id":r["run_id"],"replayed":True})
        self.assertEqual(reopened.get_run(r["run_id"])["working_copy"]["revision"],2)
        self.assertEqual(reopened.get_run(r["run_id"])["working_copy"]["lyrics"],"My words")
        self.assertEqual(self.counts(),(1,4))
    def test_conflicting_request(self):
        self.studio.create_song(KEY,"First","Idea")
        for title,brief in [("Other","Idea"),("First","Other idea")]:
            with self.assertRaisesRegex(ValueError,"conflict"):
                self.studio.create_song(KEY,title,brief)
        self.assertEqual(self.counts(),(1,3))
    def test_rollback_initial_write(self):
        event=self.studio.event
        def fail(c,r,kind,data):
            event(c,r,kind,data)
            if kind=="working_copy_saved":raise RuntimeError("interruption")
        with patch.object(self.studio,"event",side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,"interruption"):
                self.studio.create_song(KEY,"First","Idea")
        self.assertEqual(self.counts(),(0,0))
        self.assertFalse(self.studio.create_song(KEY,"First","Idea")["replayed"])
        self.assertEqual(self.counts(),(1,3))
    def test_concurrent_duplicate(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:self.studio.create_song(KEY,"First","Idea"),range(8)))
        self.assertEqual(len({r["run_id"] for r in results}),1)
        self.assertEqual(sum(not r["replayed"] for r in results),1)
        self.assertEqual(self.counts(),(1,3))
    def test_bad_input_and_separate_requests(self):
        for key,title,brief in [(None,"First","Idea"),("z"*32,"First","Idea"),(KEY," ","Idea"),(KEY,"First",""),(KEY,"x"*201,"Idea")]:
            with self.assertRaises(ValueError):self.studio.create_song(key,title,brief)
        self.assertEqual(self.counts(),(0,0))
        self.studio.create_song(KEY,"First","Idea")
        self.studio.create_song("b"*32,"First","Idea")
        self.assertEqual(self.counts(),(2,6))

class Snapshot(Workspace):
    """In-memory substitute for PostgreSQL; actual materialize/export and Studio calls."""
    def __init__(self):
        self.bundle={"format":"triple7-workspace/2","records":[],"inbox":{},"documents":{},"songs":{"runs":[],"candidates":[],"events":[]},"journal":{}}
        self.lock=threading.RLock()
    @contextmanager
    def transaction(self):
        with self.lock:
            previous=copy.deepcopy(self.bundle)
            try:yield None
            except BaseException:self.bundle=previous;raise
    def _load(self,c):return copy.deepcopy(self.bundle)
    def _save(self,c,b):self.bundle=copy.deepcopy(b)

class CreationHTTP(unittest.TestCase):
    def test_owner_boundary_replay_and_snapshot_recovery(self):
        ws=Snapshot()
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def headers(sub):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})}
        payload={"request_id":KEY,"title":"Fixture song","brief":"An idea"}
        with patch("song_studio_host_store.knowledge_pins",return_value=PINS),patch("song_studio_background.retrieve",return_value={"records":[{"id":"fixture"}]}):
            with TestClient(create_app(s,ws,v),base_url=s.origin) as c:
                path="/api/songs/create"
                self.assertEqual(c.post(path,json=payload).status_code,401)
                self.assertEqual(c.post(path,json=payload,headers=headers("other")).status_code,401)
                self.assertEqual(len(ws.bundle["songs"]["runs"]),0)
                self.assertEqual(c.post(path,json=dict(payload,tenant="other"),headers=headers("owner")).status_code,400)
                r=c.post(path,json=payload,headers=headers("owner"))
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.headers["Cache-Control"],"no-store")
                rid=r.json()["run_id"]
                self.assertEqual(len(ws.bundle["songs"]["runs"]),1)
                self.assertEqual(c.post(path,json=dict(payload,title="Changed"),headers=headers("owner")).status_code,400)
                self.assertEqual(c.post(path,json=payload,headers=headers("owner")).json(),{"run_id":rid,"replayed":True})
                self.assertEqual(ws.call("get_run",rid)["working_copy"]["revision"],1)
                # Snapshot receipt survives rematerialization; no extra private research is returned.
                restored=Snapshot()
                restored.bundle=copy.deepcopy(ws.bundle)
                self.assertEqual(restored.call("create_song",KEY,"Fixture song","An idea"),{"run_id":rid,"replayed":True})
                separate=Snapshot()
                self.assertNotEqual(separate.call("create_song",KEY,"Fixture song","An idea")["run_id"],rid)
                self.assertEqual(len(ws.bundle["songs"]["runs"]),1)

if __name__=="__main__":unittest.main()
