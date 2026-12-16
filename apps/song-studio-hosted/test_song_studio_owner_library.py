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
    def test_native_knowledge_result_schema_and_owner_only_access(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def headers(sub=None):
            h={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
            if sub:
                n=int(time.time())
                h["Authorization"]="Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})
            return h
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            def rpc(method,params,sub):
                return c.post("/mcp",headers=headers(sub),json={"jsonrpc":"2.0","id":1,"method":method,"params":params})
            listing=rpc("tools/list",{},"fixture-owner").json()["result"]["tools"]
            tool=next(x for x in listing if x["name"]=="get_knowledge")
            schema=tool["outputSchema"]
            self.assertIn("result",schema["properties"])
            self.assertIn("result",schema["required"])
            args={"name":"get_knowledge","arguments":{"id":"edm-fixture-1","revision":1}}
            for sub in (None,"other"):
                r=rpc("tools/call",args,sub)
                self.assertEqual(r.status_code,401)
                self.assertNotIn("PRIVATE CANARY",r.text)
            r=rpc("tools/call",args,"fixture-owner")
            self.assertEqual(r.status_code,200,r.text)
            result=r.json()["result"]
            self.assertFalse(result.get("isError"),result)
            record=result["structuredContent"]["result"]
            self.assertEqual(record["id"],"edm-fixture-1")
            self.assertEqual(record["revision"],1)
            self.assertIn("PRIVATE CANARY",record["content"])
            bad=rpc("tools/call",{"name":"get_knowledge","arguments":{"id":"edm-fixture-1","revision":99}},"fixture-owner").json()["result"]
            self.assertTrue(bad.get("isError"),bad)
    def test_no_research_browsing_for_any_identity(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def token(sub="fixture-owner"):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})}
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            for path in ("/api/knowledge","/api/knowledge/edm-fixture-1","/api/shared-knowledge"):
                for headers in ({},token("wrong"),token()):
                    r=c.get(path,headers=headers)
                    self.assertEqual(r.status_code,404)
                    self.assertNotIn("PRIVATE CANARY",r.text)
            html=c.get("/").text
            js=c.get("/studio.js").text
            self.assertNotIn('href="#library"',html)
            self.assertNotIn('Knowledge library',html)
            self.assertNotIn('/api/shared-knowledge',js)
            self.assertNotIn('/api/knowledge',js)
            self.assertIn('requested==="#library"?"#songs"',js)
            self.assertNotIn('function researchDetail(',js)
if __name__=="__main__":unittest.main()
