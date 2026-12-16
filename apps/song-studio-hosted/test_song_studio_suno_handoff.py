"""Real local MCP dispatch and SQLite acceptance; no provider or artistic claims."""
import hashlib,tempfile,time,unittest,json
from pathlib import Path
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio import Studio,sha
from song_studio_host import Settings,OwnerVerifier,create_app
from song_studio_background import retrieve
from song_studio_workflow import TOPICS
from test_song_studio_background import Records,STYLE,STAGES

class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"songs.sqlite"
        self.store=Records();self.pins=[{"id":"core","revision":1,"sha256":"a"*64}]
        self.studio=Studio(self.db,lambda:self.pins,lambda q,s:retrieve(self.store,q,s))
        self.s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        self.v=OwnerVerifier(self.s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=self.key.public_key())))
        self.client=TestClient(create_app(self.s,self.studio,self.v),base_url=self.s.origin)
        self.client.__enter__();self.addCleanup(self.client.__exit__,None,None,None)
        self.source="[Verse]\nKeep the light\nI waited through the night"
        self.revision="[Verse]\nKeep the light\nI waited alone"
    def headers(self,sub):
        h={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
        if sub:
            n=int(time.time());h["Authorization"]="Bearer "+jwt.encode(dict(sub=sub,iss=self.s.issuer,aud=self.s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),self.key,algorithm="RS256",headers={"kid":"fixture"})
        return h
    def raw(self,name,args,sub="owner"):
        return self.client.post("/mcp",headers=self.headers(sub),json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}})
    def call(self,name,args,fail=False):
        response=self.raw(name,args);self.assertEqual(response.status_code,200,response.text)
        r=response.json()["result"]
        if fail:
            self.assertTrue(r.get("isError"),r);return r
        self.assertFalse(r.get("isError"),r)
        v=r.get("structuredContent");return v.get("result",v) if v is not None else json.loads(next(x["text"] for x in r["content"] if x["type"]=="text"))
    def planned(self):
        r=self.call("start_song",dict(brief="Compress the verse and keep the first line",mode="compress",source=self.source,protected=["Keep the light"],editable_lines=[3],ratio=.75,tolerance=0))
        rid=r["run_id"]
        intent=dict(STAGES["intent"],objective="Compress this verse",keep=["Keep the light"])
        concept=dict(premise="Waiting alone",narrator="First person",belief="A light offers hope",evidence=["Waited through the night"],contradiction="Hope and isolation",stakes="Connection",turn="Alone",subtext="Longing",resolution="Unresolved")
        identity=dict(STAGES["identity"],voice="Restrained",diction="Plainspoken",perspective="First person")
        plan=dict(STAGES["plan"],hook_strategy="Keep the light",rhyme_strategy="Preserve phrase rhythm",performance="Intimate vocal")
        for stage,payload in (("intent",intent),("concept",concept),("identity",identity),("plan",plan)):
            record=self.call("record_song_stage",dict(run_id=rid,stage=stage,payload=payload))
        return rid,record["background_methods"],plan
    def submit(self,rid,lyrics=None):
        return self.call("submit_song_candidate",dict(run_id=rid,title="Fixture song",lyrics=self.revision if lyrics is None else lyrics,exclude="Bright pop",**dict(STYLE,performance="Restrained vocal")))
    def review(self,rid,c,packet,revise=False):
        for dimension,topics in TOPICS.items():
            action="Retain this fixture"
            if dimension=="cross_field":action="Knowledge "+packet["records"][0]["id"]+": keep the vocal separate from instrumental direction"
            self.call("record_song_review",dict(run_id=rid,candidate_id=c["candidate_id"],package_sha256=c["package_sha256"],dimension=dimension,findings=[dict(topic=t,quote="Keep the light",observation="Fixture quote",action=action) for t in topics],recommendation="revise" if revise and dimension=="semantic" else "retain"))
    def args(self,rid,c):return dict(run_id=rid,candidate_id=c["candidate_id"],package_sha256=c["package_sha256"])
    def receipts(self,rid):return [e for e in self.studio.get_run(rid)["events"] if e["kind"]=="suno_handoff_prepared"]
    def test_complete_local_protocol_workflow_and_replay(self):
        rid,packet,plan=self.planned();c=self.submit(rid)
        self.assertTrue(c["validation"]["pass"],c)
        args=self.args(rid,c)
        self.call("prepare_suno_handoff",args,fail=True)
        self.review(rid,c,packet)
        self.call("prepare_suno_handoff",args,fail=True)
        self.assertEqual(self.receipts(rid),[])
        self.call("record_creator_selection",dict(args,confirmation="I approve this exact package"))
        self.call("prepare_suno_handoff",dict(args,package_sha256="0"*64),fail=True)
        for sub in (None,"other"):
            self.assertEqual(self.raw("prepare_suno_handoff",args,sub).status_code,401)
        r=self.call("prepare_suno_handoff",args)
        self.assertEqual(r["status"],"prepared_not_sent")
        self.assertEqual(r["fields"],{k:c["draft"][k] for k in ("title","lyrics","style","exclude")})
        self.assertEqual(set(r["fields"]),{"title","lyrics","style","exclude"})
        self.assertEqual(self.call("prepare_suno_handoff",args),r)
        self.assertEqual(len(self.receipts(rid)),1)
        self.assertEqual(self.receipts(rid)[0]["data"]["fields_sha256"],sha(r["fields"]))
        reopened=Studio(self.db,lambda:self.pins,lambda q,s:retrieve(self.store,q,s))
        self.assertEqual(reopened.prepare_suno_handoff(rid,c["candidate_id"],c["package_sha256"]),r)
        self.call("record_song_stage",dict(run_id=rid,stage="plan",payload=dict(plan,contrast="Changed direction")))
        self.call("prepare_suno_handoff",args,fail=True)
        self.assertEqual(len(self.receipts(rid)),1)
    def test_failed_revision_or_negative_review_never_hands_off(self):
        rid,packet,_=self.planned()
        bad=self.submit(rid,"[Verse]\nLose the light\nI waited alone")
        self.assertFalse(bad["validation"]["pass"])
        self.call("prepare_suno_handoff",self.args(rid,bad),fail=True)
        self.call("record_creator_selection",dict(self.args(rid,bad),confirmation="I approve this exact package"),fail=True)
        c=self.submit(rid);self.review(rid,c,packet,revise=True)
        self.call("record_creator_selection",dict(self.args(rid,c),confirmation="I approve this exact package"),fail=True)
        self.call("prepare_suno_handoff",self.args(rid,c),fail=True)
        self.assertEqual(self.receipts(rid),[])
if __name__=="__main__":unittest.main()
