"""Synthetic quote and recovery integration against disposable real databases."""
import unittest,uuid
import test_song_studio_metered_edit as base
from test_song_studio_billing_service import FixtureStripe
from test_song_studio_stripe_credits import SECRET,NOW
from song_studio_customer_policy import BillingConfig
from song_studio_billing_service import BillingService,Offer
from song_studio_metered_http import QuotedEdit,EditUnavailable,metered_routes
from song_studio_metered_edit import EditPolicy

@unittest.skipUnless(base.DSN,"Disposable PostgreSQL fixture required")
class QuoteTests(unittest.TestCase):
    def setUp(self):
        base.MeteredEditTests.setUp(self)
        self.stripe=FixtureStripe(self.p)
        self.billing=BillingService(base.DSN,self.owner,self.stripe,SECRET,
            BillingConfig("https://songwriterengine.com","price_monthly","bpc_fixture"),
            [Offer("member","price_monthly",999,50,"monthly",3)],clock=lambda:NOW)
        self.service=QuotedEdit(self.service,self.billing);self.service.initialize()
    def grant(self):self.ledger.grant(self.p,base.uid(),"purchased",5)
    def quote(self):return self.service.quote(self.p,dict(self.req,confirmed=False))
    def execute(self,q):return self.service.execute(self.p,q["quote_id"],self.req)
    def test_quote_cost_binding_and_replay(self):
        self.grant();q=self.quote()
        self.assertEqual(q["credits"],1);self.assertEqual(self.quote(),q)
        self.assertEqual(self.provider.calls,0);self.assertEqual(self.ledger.balance(self.p)["available"],5)
        with self.assertRaises(EditUnavailable):self.service.execute(self.p,q["quote_id"],dict(self.req,goal="Changed"))
        with self.assertRaises(ValueError):self.service.execute(self.p,q["quote_id"],dict(self.req,confirmed=False))
        self.assertEqual(self.execute(q)["status"],"suggested")
        self.assertEqual(self.service.status(self.p,self.req["request_id"]),self.execute(q))
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.ledger.balance(self.p)["available"],4)
    def test_eligibility_and_expiry(self):
        with self.assertRaises(EditUnavailable):self.quote()
        self.grant();q=self.quote()
        with self.ledger._transaction(self.p) as (c,a):
            c.execute("UPDATE swe_metered_quote SET expires_at=now()-interval '1 second' WHERE account_id=%s",(a,))
        with self.assertRaises(EditUnavailable):self.execute(q)
        self.req=dict(self.req,request_id=base.uid());q=self.quote()
        self.ledger.hold_account(self.p,"payment_review")
        with self.assertRaises(EditUnavailable):self.execute(q)
        self.assertEqual(self.provider.calls,0)
    def test_unknown_recovery_and_account_isolation(self):
        self.grant();q=self.quote();self.provider.mode="transport_unknown"
        self.assertEqual(self.execute(q)["status"],"review_or_pending")
        other=base.principal();self.accounts.register(other)
        self.assertEqual(self.service.status(other,self.req["request_id"])["status"],"not_submitted")
        with self.assertRaises(EditUnavailable):self.service.execute(other,q["quote_id"],self.req)
        with self.assertRaises(EditUnavailable):self.service.release_undelivered(self.p,self.req["request_id"],"operator-review")
        with self.ledger._transaction(self.p) as (c,a):
            c.execute("UPDATE swe_credit_operation SET created_at=now()-interval '11 minutes' WHERE account_id=%s",(a,))
        r=self.service.release_undelivered(self.p,self.req["request_id"],"operator-review")
        self.assertEqual(r["status"],"not_delivered")
        self.assertEqual(self.execute(q),r);self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.ledger.balance(self.p)["available"],5)
    def test_trial_requires_current_membership(self):
        import time
        self.ledger.grant(self.p,base.uid(),"trial",3,int(time.time())+600)
        with self.assertRaises(EditUnavailable):self.quote()
        self.assertEqual(self.provider.calls,0)
    def test_http_boundary(self):
        from starlette.applications import Starlette
        from starlette.testclient import TestClient
        p=self.p
        class Verifier:
            def verify(self,token):
                if token!="customer-fixture":raise PermissionError()
                return p
        self.grant()
        prefix="/api/customer/workspace/assistant/"
        h={"Authorization":"Bearer customer-fixture"}
        with TestClient(Starlette(routes=metered_routes(self.service,Verifier(),lambda r:r))) as c:
            self.assertEqual(c.post(prefix+"quote",json=dict(self.req,confirmed=False)).status_code,401)
            self.assertEqual(c.post(prefix+"quote",headers=h,json=dict(self.req,confirmed=False,credits=0)).status_code,409)
            r=c.post(prefix+"quote",headers=h,json=dict(self.req,confirmed=False));self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers["Cache-Control"],"no-store")
            q=r.json()
            r=c.post(prefix+"execute",headers=h,json={"quote_id":q["quote_id"],"request":self.req});self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["status"],"suggested")
            self.assertEqual(c.post(prefix+"status",headers=h,json={"request_id":self.req["request_id"]}).json(),r.json())
            self.assertEqual(c.post(prefix+"release",headers=h,json={"request_id":self.req["request_id"]}).status_code,404)
    def test_actual_app_mount_disabled_default(self):
        from starlette.testclient import TestClient
        from song_studio_host import create_app,Settings,OwnerVerifier
        from song_studio_customer_policy import CustomerAuth
        from test_song_creation import Snapshot
        from test_song_studio_customer_registration import FakeAccounts
        from types import SimpleNamespace
        settings=Settings("https://auth.example.net","https://songwriterengine.com",self.owner,"postgresql://owner-fixture","owner-client")
        auth=CustomerAuth(settings.issuer,settings.origin+"/customer-api","customer-client",settings.resource,settings.owner)
        p=self.p
        class Verifier:
            def verify(self,token):
                if token!="customer-fixture":raise PermissionError()
                return p
        self.grant();h={"Authorization":"Bearer customer-fixture"};prefix="/api/customer/workspace/assistant/"
        kwargs=dict(customer_auth=auth,customer_accounts=FakeAccounts(),customer_verifier=Verifier(),customer_workspaces=self.ws,customer_billing=self.billing)
        with TestClient(create_app(settings,Snapshot(),OwnerVerifier(settings),**kwargs),base_url=settings.origin) as c:
            self.assertFalse(c.get("/api/customer/workspace/config").json()["ai_assistant_enabled"])
            self.assertEqual(c.post(prefix+"quote",headers=h,json=dict(self.req,confirmed=False)).status_code,404)
        with TestClient(create_app(settings,Snapshot(),OwnerVerifier(settings),customer_metered=self.service,**kwargs),base_url=settings.origin) as c:
            self.assertTrue(c.get("/api/customer/workspace/config").json()["ai_assistant_enabled"])
            r=c.post(prefix+"quote",headers=h,json=dict(self.req,confirmed=False));self.assertEqual(r.status_code,200,r.text)
            result=c.post(prefix+"execute",headers=h,json={"quote_id":r.json()["quote_id"],"request":self.req})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["status"],"suggested")
            self.assertEqual(c.post(prefix+"status",headers=h,json={"request_id":self.req["request_id"]}).json(),result.json())
if __name__=="__main__":unittest.main()
