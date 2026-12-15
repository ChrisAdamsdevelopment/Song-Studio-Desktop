import copy,hashlib,time,unittest
from dataclasses import replace
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from song_studio_customer_policy import *

class CustomerPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    def setUp(self):
        self.auth=CustomerAuth("https://auth.example.net/","https://studio.example.net/customer","customer-app","https://studio.example.net/mcp",hashlib.sha256(b"google-oauth2|owner").hexdigest())
        self.verifier=CustomerVerifier(self.auth,SimpleNamespace(get_signing_key_from_jwt=lambda token:SimpleNamespace(key=self.key.public_key())))
        self.a=self.verifier.verify(self.token())
        self.b=self.verifier.verify(self.token(sub="google-oauth2|second"))
        self.account=BillingAccount(self.a.account_id,"cus_fixture")
        self.cfg=BillingConfig("https://studio.example.net","price_fixture","bpc_fixture")
        self.price={"id":"price_fixture","livemode":False,"currency":"usd","unit_amount":799,"recurring":{"interval":"month","interval_count":1}}
    def token(self,**changes):
        now=int(time.time())
        claims={"sub":"google-oauth2|first","iss":self.auth.issuer,"aud":self.auth.audience,"azp":self.auth.client_id,"scope":CUSTOMER_SCOPE,"iat":now,"exp":now+300,"email":"same@example.net"}
        claims.update(changes)
        return jwt.encode(claims,self.key,algorithm="RS256",headers={"kid":"fixture"})
    def test_separate_subject_and_namespace(self):
        self.assertNotEqual(self.a,self.b)
        self.assertNotEqual(self.a.workspace_key,self.auth.owner_hash)
        self.assertEqual(self.a,self.verifier.verify(self.token(email="changed@example.net")))
    def test_owner_wrong_client_audience_provider_scope_expiry(self):
        for changes in ({"sub":"google-oauth2|owner"},{"sub":"auth0|first"},{"azp":"owner-app"},{"aud":self.auth.owner_audience},{"iss":"https://other.example.net/"},{"scope":"song:studio"},{"exp":1},{"resource":"other"}):
            with self.subTest(changes=changes),self.assertRaises(PermissionError):self.verifier.verify(self.token(**changes))
    def test_distinct_audience_required(self):
        with self.assertRaises(ValueError):replace(self.auth,audience=self.auth.owner_audience)
    def test_checkout_terms_and_binding(self):
        p=checkout_parameters(self.a,self.account,self.cfg)
        self.assertEqual(p["mode"],"subscription")
        self.assertEqual(p["line_items"],[{"price":"price_fixture","quantity":1}])
        self.assertEqual(p["subscription_data"]["trial_period_days"],5)
        self.assertTrue(p["allow_promotion_codes"])
        self.assertEqual(p["customer"],"cus_fixture")
        self.assertNotIn("trial_period_days",checkout_parameters(self.a,replace(self.account,trial_used=True),self.cfg)["subscription_data"])
        for a in (replace(self.account,checkout_pending=True),replace(self.account,subscription="sub_old")):
            with self.assertRaises(ValueError):checkout_parameters(self.a,a,self.cfg)
        with self.assertRaises(PermissionError):checkout_parameters(self.b,self.account,self.cfg)
    def test_portal_is_account_bound(self):
        self.assertEqual(portal_parameters(self.a,self.account,self.cfg)["customer"],"cus_fixture")
        with self.assertRaises(PermissionError):portal_parameters(self.b,self.account,self.cfg)
    def test_trial_and_active_entitlements(self):
        a=replace(self.account,subscription="sub_fixture")
        s={"id":"sub_fixture","customer":"cus_fixture","livemode":False,"metadata":{"account_id":self.a.account_id},"items":{"data":[{"quantity":1,"price":self.price,"current_period_end":200}]},"status":"trialing","trial_end":100}
        self.assertTrue(entitlement(self.a,a,self.cfg,s,99,test_mode=True))
        self.assertFalse(entitlement(self.a,a,self.cfg,s,100,test_mode=True))
        s["status"]="active";s["cancel_at_period_end"]=True
        self.assertTrue(entitlement(self.a,a,self.cfg,s,199,test_mode=True))
        self.assertFalse(entitlement(self.a,a,self.cfg,s,200,test_mode=True))
        for status in ("past_due","unpaid","canceled","incomplete","paused"):
            s["status"]=status;self.assertFalse(entitlement(self.a,a,self.cfg,s,50,test_mode=True))
    def test_entitlement_fails_closed(self):
        a=replace(self.account,subscription="sub_fixture")
        s={"id":"sub_fixture","customer":"cus_fixture","livemode":False,"metadata":{"account_id":self.a.account_id},"items":{"data":[{"quantity":1,"price":self.price}]},"status":"trialing","trial_end":100}
        for k,v in (("customer","cus_other"),("id","sub_other"),("livemode",True),("metadata",None),("items",{}),("trial_end","100")):
            x=copy.deepcopy(s);x[k]=v;self.assertFalse(entitlement(self.a,a,self.cfg,x,50,test_mode=True))
        for k,v in (("unit_amount",1),("currency","eur"),("id","price_other"),("recurring",None),("livemode",True)):
            x=copy.deepcopy(s);x["items"]["data"][0]["price"][k]=v
            self.assertFalse(entitlement(self.a,a,self.cfg,x,50,test_mode=True))
        with self.assertRaises(PermissionError):entitlement(self.b,a,self.cfg,s,50,test_mode=True)
    def test_invalid_redirect(self):
        with self.assertRaises(ValueError):replace(self.cfg,origin="https://example.net/redirect")
if __name__=="__main__":unittest.main()
