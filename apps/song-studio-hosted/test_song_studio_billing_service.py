"""Full sandbox-shaped flow using signed fixtures and disposable PostgreSQL."""
import copy,hashlib,os,time,unittest,uuid,threading
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from song_studio_customer_policy import Principal,BillingConfig
from song_studio_billing_service import BillingService,Offer,StripeSandbox
from song_studio_billing_http import billing_routes
from song_studio_stripe_credits import PaymentReview
from test_song_studio_stripe_credits import pack_evidence,monthly_evidence,refund_evidence,event,signed,NOW,SECRET,digest,obj,collection

class FixtureStripe:
    def __init__(self,p):
        self.p=p;self.suffix=uuid.uuid4().hex
        self.pack=pack_evidence(p,self.suffix);self.month=monthly_evidence(p,self.suffix)
        self.cus=self.pack["account"].stripe_customer
        self.objects={};self.idempotent={};self.creates=0;self.break_once=False
        self.objects["prices/price_pack"]=dict(self.pack["session"]["line_items"]["data"][0]["price"],active=True)
        self.objects["prices/price_monthly"]=dict(self.month["subscription"]["items"]["data"][0]["price"],active=True)
        for e in (self.pack,self.month):
            self.objects["payment_intents/"+e["payment_intent"]["id"]]=e["payment_intent"]
            self.objects["charges/"+e["charge"]["id"]]=e["charge"]
        self.objects["subscriptions/"+self.month["subscription"]["id"]]=self.month["subscription"]
        self.objects["invoices/"+self.month["invoice"]["id"]]=self.month["invoice"]
        self.objects["invoice_payments/"+self.month["invoice_payment"]["id"]]=self.month["invoice_payment"]
    def request(self,method,path,params=(),idempotency=None):
        path=path.removeprefix("/v1/");params=dict(params)
        if method=="GET":return copy.deepcopy(self.objects[path])
        if idempotency in self.idempotent:return copy.deepcopy(self.idempotent[idempotency])
        if path=="customers":
            result=obj("customer",self.cus,metadata={"account_id":self.p.account_id})
        elif path=="checkout/sessions":
            self.creates+=1
            if params["mode"]=="payment":
                result=copy.deepcopy(self.pack["session"])
            else:
                result=obj("checkout.session","cs_test_month"+self.suffix,customer=self.cus,client_reference_id=self.p.account_id,mode="subscription",subscription=self.month["subscription"]["id"],payment_status="no_payment_required")
            result.update(status="open",url="https://checkout.stripe.com/c/pay/"+result["id"],metadata={"account_id":self.p.account_id,"request_id":params["metadata[request_id]"]})
            self.objects["checkout/sessions/"+result["id"]]=result
            self.last_session=result["id"];self.last_params=params
        elif path=="billing_portal/sessions":
            result=obj("billing_portal.session","bps_fixture",customer=self.cus,url="https://billing.stripe.com/p/session/test")
        else:raise AssertionError(path)
        self.idempotent[idempotency]=copy.deepcopy(result)
        if path=="checkout/sessions" and self.break_once:
            self.break_once=False;raise PaymentReview("Synthetic lost response")
        return copy.deepcopy(result)
    def complete(self):
        s=self.objects["checkout/sessions/"+self.last_session];s["status"]="complete"
        return event("checkout.session.completed",s["id"],uuid.uuid4().hex)
    def notice(self,e):
        self.objects["events/"+e["id"]]=e
        return signed(e)

DSN=os.environ.get("SWE_CREDIT_TEST_DSN","")
@unittest.skipUnless(DSN,"Disposable PostgreSQL required")
class BillingFlowTests(unittest.TestCase):
    def setUp(self):
        u=urlsplit(DSN)
        if u.hostname!="127.0.0.1" or u.path!="/swe_credit_fixture":raise RuntimeError("Refuse non-fixture DB")
        self.p=Principal(digest(uuid.uuid4().hex),digest(uuid.uuid4().hex))
        self.owner=digest("owner");self.stripe=FixtureStripe(self.p)
        self.cfg=BillingConfig("https://songwriterengine.com","price_monthly","bpc_fixture")
        self.offers=[Offer("starter","price_pack",500,15,"purchased"),Offer("member","price_monthly",999,50,"monthly",3)]
        self.service=self.build()
    def build(self):
        return BillingService(DSN,self.owner,self.stripe,SECRET,self.cfg,self.offers,clock=lambda:NOW)
    def checkout(self,code="starter",request_id=None):
        return self.service.start_checkout(self.p,code,request_id or uuid.uuid4().hex)
    def deliver(self,e):return self.service.receive(*self.stripe.notice(e))
    def available(self):return self.service.balance(self.p)["credits"]["available"]
    def test_checkout_restart_concurrency_and_duplicate_fulfillment(self):
        req=uuid.uuid4().hex;self.stripe.break_once=True
        with self.assertRaises(PaymentReview):self.checkout(request_id=req)
        self.service=self.build()
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(lambda _:self.checkout(request_id=req),range(4)))
        self.assertEqual(self.stripe.creates,1)
        self.assertEqual(len({r["url"] for r in result}),1)
        ev=self.stripe.complete()
        self.assertEqual(self.deliver(ev)["state"],"granted")
        self.service=self.build()
        self.assertEqual(self.deliver(ev)["state"],"granted")
        other=event("checkout.session.async_payment_succeeded",self.stripe.last_session,"evt2"+self.stripe.suffix)
        self.assertEqual(self.deliver(other)["state"],"already_granted")
        self.assertEqual(self.available(),15)
        self.assertEqual(self.checkout(request_id=req)["state"],"complete")
        self.assertEqual(self.service.portal(self.p,uuid.uuid4().hex)["url"],"https://billing.stripe.com/p/session/test")
    def test_trial_grant_once_and_block_duplicate_subscription(self):
        self.checkout("member")
        sub=self.stripe.month["subscription"];sub.update(status="trialing",trial_start=NOW-60,trial_end=NOW-60+86400)
        self.assertEqual(self.stripe.last_params["subscription_data[trial_period_days]"],"1")
        ev=self.stripe.complete()
        self.assertEqual(self.deliver(ev)["state"],"membership_bound")
        self.assertEqual(self.available(),3)
        self.assertEqual(self.deliver(ev)["state"],"membership_bound")
        self.assertEqual(self.available(),3)
        with self.assertRaises(PaymentReview):self.checkout("member")
    def test_out_of_order_event_retained_and_retried(self):
        self.checkout("member")
        ev=event("invoice.paid",self.stripe.month["invoice"]["id"],uuid.uuid4().hex)
        with self.assertRaises(PaymentReview):self.deliver(ev)
        self.assertEqual(self.deliver(self.stripe.complete())["state"],"membership_bound")
        self.assertEqual(self.service.retry(ev["id"])["state"],"granted")
        self.assertEqual(self.available(),50)
    def test_unused_refund_and_hold_for_partial(self):
        self.checkout();self.deliver(self.stripe.complete())
        e=refund_evidence(self.stripe.pack);ch=e["charge"]
        self.stripe.objects["charges/"+ch["id"]]=ch
        self.stripe.objects["refunds"]=collection(e["refund"])
        self.assertEqual(self.deliver(event("charge.refunded",ch["id"],uuid.uuid4().hex))["state"],"reversed")
        self.assertEqual(self.available(),0)
    def test_partial_refund_holds_credit_reservation(self):
        self.checkout();self.deliver(self.stripe.complete())
        ch=self.stripe.pack["charge"];ch["amount_refunded"]=100
        with self.assertRaises(PaymentReview):self.deliver(event("charge.refunded",ch["id"],uuid.uuid4().hex))
        self.assertTrue(self.service.balance(self.p)["review_required"])
        with self.assertRaises(PermissionError):self.service.store.ledger.reserve(self.p,"new-work",digest("payload"),1)
    def test_http_customer_boundary_and_signed_webhook(self):
        from starlette.applications import Starlette
        from starlette.testclient import TestClient
        p=self.p
        class Verifier:
            def verify(self,token):
                if token!="fixture":raise PermissionError()
                return p
        routes=billing_routes(self.service,Verifier(),lambda r:r)
        with TestClient(Starlette(routes=routes)) as client:
            url="/api/customer/billing";h={"Authorization":"Bearer fixture"}
            self.assertEqual(client.get(url).status_code,401)
            self.assertEqual(client.get(url,headers={"Authorization":"Bearer owner"}).status_code,401)
            self.assertEqual(client.get(url,headers=h).json()["credits"]["available"],0)
            self.assertEqual(client.post(url+"/checkout",headers=h,json={"offer":"starter","request_id":uuid.uuid4().hex,"credits":5000}).status_code,409)
            self.assertEqual(client.post(url+"/checkout",headers=h,json={"offer":"starter","request_id":uuid.uuid4().hex}).status_code,200)
            raw,sig=self.stripe.notice(self.stripe.complete())
            w="/api/stripe/sandbox-webhook"
            self.assertEqual(client.post(w,content=raw,headers={"stripe-signature":"forged"}).status_code,400)
            self.assertEqual(client.post(w,content=raw,headers={"stripe-signature":sig}).status_code,200)
            r=client.get(url,headers=h)
            self.assertEqual(r.json()["credits"]["available"],15);self.assertEqual(r.headers["Cache-Control"],"no-store")

    def test_actual_host_mount_with_separate_customer_jwt(self):
        import jwt
        from types import SimpleNamespace
        from cryptography.hazmat.primitives.asymmetric import rsa
        from starlette.testclient import TestClient
        from song_studio_host import Settings,OwnerVerifier,create_app
        from song_studio_customer_policy import CustomerAuth,CustomerVerifier
        from test_song_creation import Snapshot
        from test_song_studio_customer_registration import FakeAccounts
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        settings=Settings("https://auth.example.net","https://songwriterengine.com",self.owner,"postgresql://fixture","owner-app")
        auth=CustomerAuth(settings.issuer,settings.origin+"/customer-api","customer-app",settings.resource,settings.owner)
        keys=SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key()))
        owner=OwnerVerifier(settings,keys);customer=CustomerVerifier(auth,keys)
        token=jwt.encode(dict(sub="google-oauth2|"+uuid.uuid4().hex,iss=settings.issuer,aud=auth.audience,iat=int(time.time())-1,exp=int(time.time())+120,scope="song:customer",azp="customer-app"),key,algorithm="RS256",headers={"kid":"fixture"})
        self.p=customer.verify(token);self.stripe=FixtureStripe(self.p);self.service=self.build()
        headers={"Authorization":"Bearer "+token}
        kwargs=dict(customer_auth=auth,customer_accounts=FakeAccounts(),customer_verifier=customer)
        with TestClient(create_app(settings,Snapshot(),owner,**kwargs),base_url=settings.origin) as c:
            self.assertEqual(c.get("/api/customer/billing",headers=headers).status_code,404)
        with TestClient(create_app(settings,Snapshot(),owner,customer_billing=self.service,**kwargs),base_url=settings.origin) as c:
            self.assertTrue(c.post("/api/customer/register",headers=headers).json()["billing_enabled"])
            self.assertEqual(c.get("/api/customer/billing").status_code,401)
            self.assertEqual(c.get("/api/account",headers=headers).status_code,401)
            self.assertEqual(c.get("/api/customer/billing",headers=headers).json()["credits"]["available"],0)
            self.assertEqual(c.post("/api/customer/billing/checkout",headers=headers,json={"offer":"starter","request_id":uuid.uuid4().hex}).status_code,200)
            raw,sig=self.stripe.notice(self.stripe.complete())
            self.assertEqual(c.post("/api/stripe/sandbox-webhook",content=raw,headers={"stripe-signature":sig}).status_code,200)
            self.assertEqual(c.get("/api/customer/billing",headers=headers).json()["credits"]["available"],15)
            self.assertIn('id="customer-billing"',c.get("/customer").text)

class BoundaryTests(unittest.TestCase):
    def test_live_key_rejected(self):
        with self.assertRaises(PaymentReview):StripeSandbox("sk_live_fixture")
if __name__=="__main__":unittest.main()
