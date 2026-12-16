"""Customer registration route, token isolation and explicit staging opt-in."""
import hashlib,time,unittest,threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from song_studio_customer_policy import CustomerAuth,CustomerVerifier
from song_studio_customer_accounts import RegisteredAccount
from test_song_creation import Snapshot

class FakeAccounts:
    def __init__(self):self.rows={};self.lock=threading.Lock()
    def register(self,p):
        with self.lock:
            created=p.account_id not in self.rows
            self.rows.setdefault(p.account_id,p.workspace_key)
            assert self.rows[p.account_id]==p.workspace_key
            return RegisteredAccount(p.account_id,p.workspace_key,created)

class CustomerRegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        self.s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"google-oauth2|owner").hexdigest(),"postgresql://fixture","owner-app")
        self.auth=CustomerAuth(self.s.issuer,self.s.origin+"/customer-api","customer-app",self.s.resource,self.s.owner)
        keys=SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=self.key.public_key()))
        self.owner=OwnerVerifier(self.s,keys);self.customer=CustomerVerifier(self.auth,keys)
        self.accounts=FakeAccounts();self.ws=Snapshot()
    def headers(self,**changes):
        n=int(time.time())
        claims=dict(sub="google-oauth2|first",iss=self.s.issuer,aud=self.auth.audience,iat=n-1,exp=n+120,scope="song:customer",azp="customer-app")
        claims.update(changes)
        return {"Authorization":"Bearer "+jwt.encode(claims,self.key,algorithm="RS256",headers={"kid":"fixture"})}
    def client(self,enabled=True):
        kw=dict(customer_auth=self.auth,customer_accounts=self.accounts,customer_verifier=self.customer) if enabled else {}
        return TestClient(create_app(self.s,self.ws,self.owner,**kw),base_url=self.s.origin)
    def test_disabled_default(self):
        with patch.dict("os.environ",{"SONG_STUDIO_CUSTOMER_REGISTRATION":""}):
            with self.client(False) as c:
                for path in ("/customer","/customer.js","/api/customer/config"):
                    self.assertEqual(c.get(path).status_code,404)
                self.assertEqual(c.post("/api/customer/register",headers=self.headers()).status_code,404)
        self.assertEqual(self.accounts.rows,{})
    def test_first_returning_distinct_accounts(self):
        with self.client() as c:
            path="/api/customer/register"
            self.assertEqual(c.get("/customer").status_code,200)
            self.assertEqual(c.get("/api/customer/config").json()["audience"],self.auth.audience)
            first=c.post(path,headers=self.headers())
            self.assertEqual(first.status_code,200,first.text)
            self.assertEqual(first.json(),{"session":"authenticated","created":True,"billing_enabled":False})
            self.assertEqual(first.headers["Cache-Control"],"no-store")
            self.assertFalse(c.post(path,headers=self.headers(email="changed@example.net")).json()["created"])
            self.assertTrue(c.post(path,headers=self.headers(sub="google-oauth2|second",email="changed@example.net")).json()["created"])
            self.assertEqual(len(self.accounts.rows),2)
            self.assertEqual(len(set(self.accounts.rows.values())),2)
    def test_owner_and_customer_cross_boundary(self):
        with self.client() as c:
            path="/api/customer/register"
            self.assertEqual(c.post(path).status_code,401)
            for change in (dict(sub="google-oauth2|owner",aud=self.s.resource,scope="song:studio",azp="owner-app"),dict(sub="google-oauth2|owner"),dict(aud=[self.auth.audience,self.s.resource]),dict(azp="owner-app"),dict(sub="auth0|first"),dict(scope="song:studio")):
                self.assertEqual(c.post(path,headers=self.headers(**change)).status_code,401)
            self.assertEqual(c.post(path,json={"workspace_key":self.s.owner},headers=self.headers()).status_code,400)
            self.assertEqual(c.post(path+"?account_id=other",headers=self.headers()).status_code,400)
            for endpoint in ("/api/export","/api/account"):
                self.assertEqual(c.get(endpoint,headers=self.headers()).status_code,401)
            self.assertEqual(c.post("/mcp",headers={**self.headers(),"Accept":"application/json, text/event-stream"},json={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"current_context","arguments":{}}}).status_code,401)
            self.assertEqual(c.post("/api/songs/create",headers=self.headers(),json={}).status_code,401)
            self.assertEqual(self.accounts.rows,{})
    def test_no_reuse_of_owner_oauth_client(self):
        from dataclasses import replace
        with self.assertRaises(ValueError):
            create_app(self.s,self.ws,self.owner,customer_auth=replace(self.auth,client_id=self.s.client_id))
if __name__=="__main__":unittest.main()
