"""Synthetic signed Stripe snapshots + disposable real PostgreSQL fulfillment."""
import copy,hashlib,hmac,json,time,unittest,os,uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from song_studio_stripe_credits import API_VERSION,Pack,PaymentReview,fulfill,verify_event
from song_studio_customer_policy import Principal,BillingAccount,BillingConfig
from song_studio_customer_accounts import CustomerAccounts
from song_studio_credit_ledger import CreditLedger

SECRET="whsec_synthetic_local_test_only"
NOW=int(time.time())
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def obj(name,id,**kw):return dict(object=name,id=id,livemode=False,**kw)
def collection(row):return {"has_more":False,"data":[row]}
def event(kind,id,n="1"):
    return obj("event","evt_"+n,api_version=API_VERSION,type=kind,data={"object":{"id":id}})
def signed(e,stamp=NOW):
    raw=json.dumps(e,separators=(",",":")).encode()
    sig=hmac.new(SECRET.encode(),str(stamp).encode()+b"."+raw,hashlib.sha256).hexdigest()
    return raw,f"t={stamp},v1={sig}"
def pack_evidence(p,suffix="fixture"):
    cus="cus_"+suffix;pi="pi_"+suffix;ch="ch_"+suffix;cs="cs_test_"+suffix
    pack=Pack("price_pack",500,15)
    return dict(principal=p,account=BillingAccount(p.account_id,cus),pack=pack,expected_session=cs,
        session=obj("checkout.session",cs,mode="payment",status="complete",payment_status="paid",customer=cus,client_reference_id=p.account_id,metadata={"account_id":p.account_id},currency="usd",amount_total=500,amount_subtotal=500,payment_intent=pi,line_items=collection({"price":obj("price","price_pack",type="one_time",currency="usd",unit_amount=500),"quantity":1,"amount_total":500})),
        payment_intent=obj("payment_intent",pi,customer=cus,currency="usd",status="succeeded",amount=500,amount_received=500,latest_charge=ch),
        charge=obj("charge",ch,customer=cus,payment_intent=pi,currency="usd",status="succeeded",paid=True,captured=True,amount=500,amount_captured=500,disputed=False,refunded=False,amount_refunded=0))
def monthly_evidence(p,suffix="fixture"):
    cus="cus_"+suffix;sub="sub_"+suffix;pi="pi_month"+suffix;ch="ch_month"+suffix;inv="in_"+suffix;ip="inpay_"+suffix;si="si_"+suffix
    start=NOW-86400;end=start+30*86400
    cfg=BillingConfig("https://songwriterengine.com","price_monthly","bpc_fixture")
    price=obj("price",cfg.price_id,currency="usd",unit_amount=999,recurring={"interval":"month","interval_count":1})
    item={"id":si,"quantity":1,"price":price,"current_period_start":start,"current_period_end":end}
    line=obj("line_item","il_"+suffix,currency="usd",amount=999,quantity=1,period={"start":start,"end":end},parent={"type":"subscription_item_details","subscription_item_details":{"subscription":sub,"subscription_item":si,"proration":False}},pricing={"type":"price_details","price_details":{"price":cfg.price_id}})
    return dict(principal=p,account=BillingAccount(p.account_id,cus,sub),config=cfg,monthly_credits=50,
        invoice=obj("invoice",inv,customer=cus,status="paid",currency="usd",collection_method="charge_automatically",billing_reason="subscription_cycle",amount_paid=999,total=999,amount_remaining=0,parent={"type":"subscription_details","subscription_details":{"subscription":sub}},lines=collection(line),payments=collection({"id":ip})),
        subscription=obj("subscription",sub,customer=cus,status="active",metadata={"account_id":p.account_id},items=collection(item)),
        invoice_payment=obj("invoice_payment",ip,invoice=inv,currency="usd",status="paid",amount_paid=999,amount_requested=999,payment={"type":"payment_intent","payment_intent":pi}),
        payment_intent=obj("payment_intent",pi,customer=cus,currency="usd",status="succeeded",amount=999,amount_received=999,latest_charge=ch),
        charge=obj("charge",ch,customer=cus,payment_intent=pi,currency="usd",status="succeeded",paid=True,captured=True,amount=999,amount_captured=999,disputed=False,refunded=False,amount_refunded=0))
def refund_evidence(e):
    e=copy.deepcopy(e);e["charge"].update(refunded=True,amount_refunded=500)
    e["refund"]=obj("refund","re_"+e["charge"]["id"][3:],status="succeeded",charge=e["charge"]["id"],payment_intent=e["payment_intent"]["id"],currency="usd",amount=500)
    return e
def invoke(e,ev,ledger,stamp=NOW):
    raw,sig=signed(ev,stamp)
    return fulfill(raw,sig,SECRET,now=NOW,test_mode=True,load_evidence=lambda _:e,ledger=ledger)

class FakeLedger:
    def __init__(self):self.rows={};self.reversed={}
    def grant(self,p,g,k,n,end):
        row=(p,k,n,end)
        if g in self.rows:
            if self.rows[g]!=row:raise ValueError("Grant conflict")
            return False
        self.rows[g]=row;return True
    def reverse_unused_grant(self,p,g,evidence):
        if g not in self.rows or self.rows[g][0]!=p:raise ValueError("Grant unavailable")
        if g in self.reversed:
            if self.reversed[g]!=evidence:raise ValueError("Reversal conflict")
            return False
        self.reversed[g]=evidence;return True

class StripeContractTests(unittest.TestCase):
    def setUp(self):
        self.p=Principal(digest("account"),digest("workspace"));self.l=FakeLedger();self.e=pack_evidence(self.p)
        self.ev=event("checkout.session.completed",self.e["expected_session"])
    def test_signatures_and_replay_window(self):
        raw,sig=signed(self.ev)
        self.assertEqual(verify_event(raw,sig,SECRET,now=NOW,test_mode=True)["id"],"evt_1")
        for body,header,now,mode in [(raw+b" ",sig,NOW,True),(raw,sig,NOW+301,True),(raw,sig,NOW-301,True),(raw,sig,NOW,False),(raw,sig+",t="+str(NOW),NOW,True)]:
            with self.assertRaises(PaymentReview):verify_event(body,header,SECRET,now=now,test_mode=mode)
        for change in ({"api_version":"unknown"},{"account":"acct_other"},{"context":"ctx_other"}):
            r,s=signed(dict(self.ev,**change))
            with self.assertRaises(PaymentReview):verify_event(r,s,SECRET,now=NOW,test_mode=True)
    def test_pack_and_duplicate_notifications(self):
        a=invoke(self.e,self.ev,self.l)
        self.assertEqual(a["state"],"granted")
        b=invoke(self.e,event("checkout.session.async_payment_succeeded",self.e["expected_session"],"2"),self.l)
        self.assertEqual(b["state"],"already_granted");self.assertEqual(a["grant_id"],b["grant_id"])
        self.assertEqual(len(self.l.rows),1)
    def test_pack_rejects_inconsistent_evidence(self):
        for k,change in [("session",{"payment_status":"unpaid"}),("session",{"client_reference_id":digest("other")}),("session",{"amount_total":1}),("session",{"livemode":True}),("charge",{"disputed":True}),("charge",{"amount_refunded":1}),("charge",{"captured":False}),("payment_intent",{"amount_received":499}),("payment_intent",{"status":"processing"})]:
            with self.subTest(k=k,change=change):
                e=copy.deepcopy(self.e);e[k].update(change)
                with self.assertRaises(PaymentReview):invoke(e,self.ev,self.l)
        self.assertEqual(self.l.rows,{})
    def test_wrong_line_items_and_session(self):
        for mutate in (lambda e:e["session"]["line_items"].update(has_more=True),lambda e:e["session"]["line_items"]["data"][0]["price"].update(id="price_wrong"),lambda e:e["session"]["line_items"]["data"][0].update(quantity=True),lambda e:e.update(expected_session="cs_other")):
            e=copy.deepcopy(self.e);mutate(e)
            with self.assertRaises(PaymentReview):invoke(e,self.ev,self.l)
        self.assertFalse(self.l.rows)
    def test_monthly_period_idempotency(self):
        e=monthly_evidence(self.p);ev=event("invoice.paid",e["invoice"]["id"])
        a=invoke(e,ev,self.l);self.assertEqual(a["state"],"granted")
        e2=copy.deepcopy(e);e2["invoice"]["id"]="in_duplicate";e2["invoice_payment"]["invoice"]="in_duplicate"
        b=invoke(e2,event("invoice.paid","in_duplicate","2"),self.l)
        self.assertEqual(b["state"],"already_granted")
        self.assertEqual(a["grant_id"],b["grant_id"]);self.assertEqual(len(self.l.rows),1)
    def test_monthly_zero_proration_stale_and_wrong_payment(self):
        e=monthly_evidence(self.p);ev=event("invoice.paid",e["invoice"]["id"])
        for mutate in (lambda x:x["invoice"].update(amount_paid=0),lambda x:x["subscription"].update(status="trialing"),lambda x:x["subscription"].update(trial_end=NOW+3600),lambda x:x["invoice"]["lines"]["data"][0]["parent"]["subscription_item_details"].update(proration=True),lambda x:x["invoice"]["lines"]["data"][0]["period"].update(end=NOW-1),lambda x:x["invoice_payment"]["payment"].update(payment_intent="pi_wrong"),lambda x:x["invoice"].update(payments={"has_more":True,"data":[]}),lambda x:x["invoice"]["lines"]["data"][0]["pricing"]["price_details"].update(price="price_wrong")):
            bad=copy.deepcopy(e);mutate(bad)
            with self.assertRaises(PaymentReview):invoke(bad,ev,self.l)
        self.assertFalse(self.l.rows)
    def test_full_settled_refund_only(self):
        invoke(self.e,self.ev,self.l)
        e=refund_evidence(self.e);ev=event("charge.refunded",e["charge"]["id"],"refund")
        for mutate in (lambda x:x["refund"].update(status="pending"),lambda x:x["refund"].update(amount=499),lambda x:x["charge"].update(amount_refunded=100,refunded=False),lambda x:x["refund"].update(payment_intent="pi_other")):
            bad=copy.deepcopy(e);mutate(bad)
            with self.assertRaises(PaymentReview):invoke(bad,ev,self.l)
        self.assertEqual(invoke(e,ev,self.l)["state"],"reversed")
        self.assertEqual(invoke(e,event("charge.refunded",e["charge"]["id"],"refund2"),self.l)["state"],"already_reversed")
        with self.assertRaises(PaymentReview):invoke(e,self.ev,self.l)
    def test_unknown_event_does_not_load_evidence(self):
        raw,sig=signed(event("invoice.payment_failed","in_x"))
        def forbidden(_):raise AssertionError("must not load")
        self.assertEqual(fulfill(raw,sig,SECRET,now=NOW,test_mode=True,load_evidence=forbidden,ledger=self.l)["state"],"not_fulfilled")
        self.assertFalse(self.l.rows)

DSN=os.environ.get("SWE_CREDIT_TEST_DSN","")
@unittest.skipUnless(DSN,"Disposable PostgreSQL fixture required")
class StripeLedgerTests(unittest.TestCase):
    def setUp(self):
        u=urlsplit(DSN)
        if u.hostname!="127.0.0.1" or u.path!="/swe_credit_fixture":raise RuntimeError("Refuse non-fixture database")
        owner=digest("fixture-owner");self.suffix=uuid.uuid4().hex
        self.p=Principal(digest(self.suffix),digest("workspace"+self.suffix))
        CustomerAccounts(DSN,owner).register(self.p);self.l=CreditLedger(DSN,owner);self.l.initialize()
        self.e=pack_evidence(self.p,self.suffix);self.ev=event("checkout.session.completed",self.e["expected_session"])
    def test_concurrent_fulfillment_and_refund(self):
        with ThreadPoolExecutor(max_workers=8) as ex:
            results=list(ex.map(lambda n:invoke(self.e,event("checkout.session.completed",self.e["expected_session"],str(n)),self.l),range(8)))
        self.assertEqual(sum(x["state"]=="granted" for x in results),1)
        self.assertEqual(self.l.balance(self.p)["available"],15)
        e=refund_evidence(self.e);ev=event("charge.refunded",e["charge"]["id"])
        self.assertEqual(invoke(e,ev,self.l)["state"],"reversed")
        self.assertEqual(self.l.balance(self.p)["available"],0)
        self.assertEqual(invoke(e,ev,self.l)["state"],"already_reversed")
    def test_spent_or_held_refund_requires_review(self):
        invoke(self.e,self.ev,self.l)
        self.l.reserve(self.p,"creative1",digest("draft"),1)
        e=refund_evidence(self.e)
        with self.assertRaises(ValueError):invoke(e,event("charge.refunded",e["charge"]["id"]),self.l)
        self.assertEqual(self.l.balance(self.p)["available"],14)
    def test_monthly_grant_and_retry(self):
        e=monthly_evidence(self.p,self.suffix);ev=event("invoice.paid",e["invoice"]["id"])
        self.assertEqual(invoke(e,ev,self.l)["state"],"granted")
        self.assertEqual(invoke(e,ev,self.l)["state"],"already_granted")
        self.assertEqual(self.l.balance(self.p)["by_kind"]["monthly"],50)
if __name__=="__main__":unittest.main()
