"""Authenticated MCP surface regression; synthetic workspace and provider transport."""
import hashlib,time,unittest,json
from types import SimpleNamespace
from unittest.mock import patch
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from test_song_studio_assistant import Workspace,Transport,MODEL,CONFIRM

class AssistantHTTP(unittest.TestCase):
    def test_actual_mcp_tool_and_owner_guard(self):
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture","fixture")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def headers(sub=None):
            h={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
            if sub:
                n=int(time.time());h["Authorization"]="Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})
            return h
        def body(name,args):return {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}}
        args=dict(run_id="fixture",expected_revision=3,field="lyrics",start=10,end=24,selected="A line to test",goal="Keep the rhythm",confirmation=CONFIRM)
        t=Transport();w=Workspace()
        with patch.dict("os.environ",{"SONG_STUDIO_ASSISTANT_ENABLED":"1","SONG_STUDIO_ASSISTANT_MODEL":MODEL,"NVIDIA_API_KEY":"fixture-token"}),patch("song_studio_provider.urllib.request.build_opener",return_value=t):
            with TestClient(create_app(s,w,v),base_url=s.origin) as c:
                for sub in (None,"other"):
                    self.assertEqual(c.post("/mcp",json=body("suggest_song_edit",args),headers=headers(sub)).status_code,401)
                self.assertEqual(t.calls,[])
                catalog=c.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}},headers=headers())
                self.assertEqual(catalog.status_code,200)
                names={x["name"] for x in catalog.json()["result"]["tools"]}
                self.assertTrue({"suggest_song_edit","check_song_edit_context","creative_assistant_status","reference_provider_status","search_lyric_references","analyze_lrclib_reference"}<=names)
                r=c.post("/mcp",json=body("suggest_song_edit",args),headers=headers("fixture-owner"))
                self.assertEqual(r.status_code,200,r.text)
                self.assertFalse(r.json()["result"].get("isError"),r.text)
                self.assertIn("A line to bend",r.text);self.assertNotIn("fixture-token",r.text)
                self.assertEqual(len(t.calls),1)
                self.assertEqual(w.run["working_copy"]["revision"],3)
if __name__=="__main__":unittest.main()
