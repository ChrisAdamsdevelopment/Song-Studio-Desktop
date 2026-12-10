"""Owner knowledge HTTP regression tests with synthetic private/public records."""
import copy,contextlib,hashlib,time,unittest
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from song_studio_host_store import Workspace,materialize,export_workspace
class Memory(Workspace):
    def __init__(self):
        self.bundle={"format":"triple7-workspace/2","records":[],"inbox":{},"documents":{},"songs":{"runs":[],"candidates":[],"events":[]},"journal":{}}
        with materialize(self.bundle) as (root,store,studio):
            for n in range(5):
                r=dict(id=f"edm-fixture-{n}",type="source",title=f"EDM fixture {n}",content=f"EDM build drop {n} "+("PRIVATE CANARY" if n!=0 else "SHARED"),status="reviewed",evidence_type="hypothesis",source_ids=[],tags=["edm"],platform="suno",model_version="unknown",confidence_rationale="test",visibility="local" if n else "shared",rights="synthetic",details={"creator":"test","locator":"test","accessed_at":"2026-12-09","artifact_status":"plan"},supersedes=[])
                store.promote(store.propose(r,0,"test","test")["proposal_id"],"test","test")
            self.bundle=export_workspace(root,studio.db)
    @contextlib.contextmanager
    def transaction(self):yield None
    def _load(self,c):return copy.deepcopy(self.bundle)
class LibraryTests(unittest.TestCase):
    def test_owner_search_pagination_and_full_record(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def token(sub="fixture-owner"):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})}
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            for path in ("/api/knowledge","/api/knowledge/edm-fixture-1"):
                self.assertEqual(c.get(path).status_code,401)
                self.assertEqual(c.get(path,headers=token("wrong")).status_code,401)
            public=c.get("/api/shared-knowledge").json()["records"]
            self.assertEqual([x["id"] for x in public],["edm-fixture-0"])
            self.assertNotIn("PRIVATE CANARY",str(public))
            h=token()
            first=c.get("/api/knowledge?q=edm&limit=2",headers=h)
            self.assertEqual(first.status_code,200,first.text)
            a=first.json();b=c.get("/api/knowledge?q=edm&limit=2&offset=2",headers=h).json();d=c.get("/api/knowledge?q=edm&limit=2&offset=4",headers=h).json()
            self.assertTrue(a["has_more"]);self.assertTrue(b["has_more"]);self.assertFalse(d["has_more"])
            self.assertEqual(len({x["id"] for x in a["records"]+b["records"]+d["records"]}),5)
            exact=c.get("/api/knowledge/edm-fixture-1?revision=1",headers=h)
            self.assertEqual(exact.status_code,200);self.assertIn("PRIVATE CANARY",exact.json()["content"])
            self.assertEqual(exact.json()["artifact_status"],"plan")
            self.assertIn("no-store",exact.headers["cache-control"])
            self.assertEqual(c.get("/api/knowledge/edm-fixture-1?revision=2",headers=h).status_code,404)
            self.assertEqual(c.get("/api/knowledge?offset=-1",headers=h).status_code,400)
            self.assertEqual(c.get("/api/knowledge?limit=100",headers=h).status_code,400)
            recent=c.get("/api/knowledge?limit=2",headers=h).json()
            self.assertEqual(len(recent["records"]),2)
if __name__=="__main__":unittest.main()
