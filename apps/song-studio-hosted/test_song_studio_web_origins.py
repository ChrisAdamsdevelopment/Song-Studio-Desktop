"""Custom web hosts must not change the canonical OAuth resource or owner gate."""
import hashlib,time,unittest
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from test_song_studio_owner_library import Memory

class WebOriginTests(unittest.TestCase):
    def test_aliases_preserve_oauth_and_owner_boundary(self):
        old="https://studio.example.net"
        alias="https://songwriterengine.com"
        www="https://www.songwriterengine.com"
        s=Settings("https://auth.example.net",old,hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture","fixture",(alias,www))
        self.assertEqual(s.resource,old+"/mcp")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def bearer(sub="fixture-owner",aud=s.resource):
            n=int(time.time())
            return "Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=aud,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})
        body={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"knowledge_state","arguments":{}}}
        headers={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
        with TestClient(create_app(s,Memory(),v),base_url=old) as c:
            for host in (old,alias,www):
                self.assertEqual(c.get(host+"/api/config").json()["resource"],old+"/mcp")
                self.assertEqual(c.get(host+"/.well-known/oauth-protected-resource").json()["resource"],old+"/mcp")
                r=c.post(host+"/mcp",json=body,headers={**headers,"Origin":host,"Authorization":bearer()})
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn("result",r.json())
                self.assertFalse(r.json()["result"].get("isError",False),r.text)
                for auth in (None,bearer("wrong"),bearer(aud=alias+"/mcp")):
                    h={**headers,"Origin":host}
                    if auth:h["Authorization"]=auth
                    self.assertEqual(c.post(host+"/mcp",json=body,headers=h).status_code,401)
            for host,origin in ((alias,"https://untrusted.example.net"),("https://untrusted.example.net",alias)):
                r=c.post(host+"/mcp",json=body,headers={**headers,"Origin":origin,"Authorization":bearer()})
                self.assertIn(r.status_code,(403,421),r.text)
    def test_reject_non_https_and_paths(self):
        for url in ("http://songwriterengine.com","https://songwriterengine.com/path","https://user@songwriterengine.com"):
            with self.assertRaises(ValueError):
                Settings("https://auth.example.net","https://studio.example.net","a"*64,"postgresql://fixture","",(url,))
if __name__=="__main__":unittest.main()
