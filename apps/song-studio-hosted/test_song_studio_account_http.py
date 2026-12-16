import hashlib,time,unittest
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from test_song_studio_owner_library import Memory
from song_studio_customer_policy import CustomerAuth,CustomerVerifier
class AccountHTTP(unittest.TestCase):
    def test_public_terms_and_owner_account_boundary(self):
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"google-oauth2|owner").hexdigest(),"postgresql://fixture","owner-app")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        keys=SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key()))
        v=OwnerVerifier(s,keys)
        auth=CustomerAuth(s.issuer,s.origin+"/customer","customer-app",s.resource,s.owner)
        def token(sub,aud,azp,scope):
            n=int(time.time())
            return jwt.encode(dict(sub=sub,iss=s.issuer,aud=aud,iat=n-1,exp=n+120,scope=scope,azp=azp),key,algorithm="RS256",headers={"kid":"fixture"})
        customer=token("google-oauth2|other",auth.audience,auth.client_id,"song:customer")
        CustomerVerifier(auth,keys).verify(customer)
        owner=token("google-oauth2|owner",s.resource,s.client_id,"song:studio")
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            conf=c.get("/api/config")
            self.assertEqual(conf.json()["membership"],{"price_cents":999,"currency":"usd","interval":"month","trial_days":1,"available":False})
            self.assertEqual(conf.headers["Cache-Control"],"no-store")
            self.assertEqual(c.get("/api/account").status_code,401)
            h={"Authorization":"Bearer "+customer,"X-Workspace":s.owner}
            for path in ("/api/account","/api/export"):
                self.assertEqual(c.get(path,headers=h).status_code,401)
            h.update({"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"})
            self.assertEqual(c.post("/mcp",headers=h,json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_song_runs","arguments":{}}}).status_code,401)
            r=c.get("/api/account",headers={"Authorization":"Bearer "+owner})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            self.assertEqual(r.json()["membership_label"],"Complimentary access")
            self.assertFalse(r.json()["billing_enabled"])
            self.assertNotIn(s.owner,r.text)
            self.assertNotIn(owner,r.text)
if __name__=="__main__":unittest.main()
