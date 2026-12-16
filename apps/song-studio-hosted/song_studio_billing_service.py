"""Explicit sandbox-only billing service. Stripe handles card entry.

No automatic live activation. Configure a dedicated test database, approved test
price IDs and a test secret. The transport is injectable for contract tests.
"""
from dataclasses import dataclass
from urllib.parse import urlsplit
import hashlib,time,re,uuid
from song_studio_customer_policy import (BillingAccount,BillingConfig,Principal,PRICE_CENTS,
    TRIAL_DAYS,valid_price,entitlement)
from song_studio_stripe_credits import (API_VERSION,CHECKOUT_EVENTS,Pack,PaymentReview,
    require,stripe_id,object_check,one_item,verify_event,checkout_grant,monthly_grant,strict_int)
from song_studio_customer_accounts import CustomerAccounts
from song_studio_credit_ledger import units
from song_studio_billing_store import BillingStore

class StripeSandbox:
    """Bounded Stripe HTTPS transport, no redirects or automatic retries."""
    def __init__(self,key):
        require(isinstance(key,str) and key.startswith(("sk_test_","rk_test_")),"Test Stripe credential required")
        self._key=key
    def request(self,method,path,params=(),idempotency=None):
        import httpx
        require(method in ("GET","POST") and re.fullmatch(r"/v1/[a-z_]+(?:/[a-zA-Z0-9_]+){0,3}",path),"Invalid Stripe request")
        headers={"Authorization":"Bearer "+self._key,"Stripe-Version":API_VERSION}
        if idempotency:headers["Idempotency-Key"]=idempotency
        try:
            with httpx.Client(timeout=12,follow_redirects=False,trust_env=False) as c:
                with c.stream(method,"https://api.stripe.com"+path,headers=headers,
                              params=params if method=="GET" else None,data=dict(params) if method=="POST" else None) as r:
                    require(r.status_code==200,"Stripe request requires review")
                    body=bytearray()
                    for chunk in r.iter_bytes():
                        body.extend(chunk)
                        require(len(body)<=1048576,"Stripe response exceeds budget")
            import json
            obj=json.loads(body)
            require(isinstance(obj,dict),"Invalid Stripe response")
            return obj
        except PaymentReview:raise
        except Exception:raise PaymentReview("Stripe connection unavailable; reconcile before retry") from None

@dataclass(frozen=True)
class Offer:
    code:str
    price_id:str
    price_cents:int
    credits:int
    kind:str
    trial_credits:int=0
    def __post_init__(self):
        require(re.fullmatch(r"[a-z0-9_-]{1,32}",self.code) is not None,"Invalid offer")
        Pack(self.price_id,self.price_cents,self.credits)
        require(self.kind in ("monthly","purchased"),"Invalid offer kind")
        require(type(self.trial_credits) is int and 0<=self.trial_credits<=1000,"Invalid trial credits")
        if self.kind=="monthly":require(self.price_cents==PRICE_CENTS,"Membership price mismatch")
        else:require(self.trial_credits==0,"Prepaid offer cannot grant trial")

def safe_url(url,host):
    require(isinstance(url,str) and len(url)<=4096,"Missing hosted URL")
    u=urlsplit(url)
    require(u.scheme=="https" and u.netloc==host and not u.username and not u.password,"Unexpected hosted URL")
    return url

class BillingService:
    def __init__(self,dsn,owner_hash,transport,secret,config,offers,*,clock=time.time):
        # Never silently share the production credit database. Enforce dedicated
        # DB name in this first increment; actual deployment must isolate roles too.
        require(urlsplit(dsn).path in ("/swe_billing_staging","/swe_credit_fixture"),"Dedicated sandbox billing database required")
        require(isinstance(config,BillingConfig),"Billing configuration required")
        require(isinstance(secret,str) and secret.startswith("whsec_") and len(secret)>=20,"Signing secret required")
        self.store=BillingStore(dsn,owner_hash);self.accounts=CustomerAccounts(dsn,owner_hash)
        self.stripe=transport;self.secret=secret;self.config=config;self.clock=clock
        self.offers={o.code:o for o in offers}
        require(len(self.offers)==len(offers) and len({o.price_id for o in offers})==len(offers),"Duplicate offer")
        monthly=[o for o in offers if o.kind=="monthly"]
        require(len(monthly)==1 and monthly[0].price_id==config.price_id,"One configured membership required")
    def initialize(self):
        self.accounts.initialize();self.store.initialize()
    def prepare(self,p):
        self.accounts.register(p);self.store.initialize()
    def get(self,path,params=()):return self.stripe.request("GET","/v1/"+path,params)
    def post(self,path,params,key=None):return self.stripe.request("POST","/v1/"+path,params,idempotency=key)
    def _customer(self,c,p):
        row=self.store.customer(c,p)
        if row["stripe_customer"]:return row
        attempt=c.execute("UPDATE swe_billing_customer SET customer_attempt_at=coalesce(customer_attempt_at,now()) WHERE account_id=%s RETURNING extract(epoch FROM customer_attempt_at)::bigint AS started",(p.account_id,)).fetchone()["started"]
        require(self.clock()-attempt<20*3600,"Customer creation needs reconciliation")
        obj=self.post("customers",[("metadata[account_id]",p.account_id)],"swe-customer-"+p.account_id)
        cid=object_check(obj,"customer","cus_",True)
        require(obj.get("metadata",{}).get("account_id")==p.account_id,"Customer binding mismatch")
        c.execute("UPDATE swe_billing_customer SET stripe_customer=%s WHERE account_id=%s AND stripe_customer IS NULL",(cid,p.account_id))
        return self.store.customer(c,p)
    def balance(self,p):
        self.prepare(p)
        with self.store.lock("billing-account",p.account_id) as c:
            row=self.store.customer(c,p)
            state="none"
            if row["subscription"]:
                s=self.get("subscriptions/"+stripe_id(row["subscription"],"sub_"))
                require(s.get("id")==row["subscription"] and s.get("customer")==row["stripe_customer"] and s.get("livemode") is False,"Subscription mismatch")
                state=s.get("status")
            return {"sandbox":True,"credits":self.store.ledger.balance(p),"subscription":state,
                    "review_required":bool(row["hold_reason"] or row["ledger_hold"]),"has_customer":bool(row["stripe_customer"]),
                    "offers":[{"code":o.code,"kind":o.kind,"price_cents":o.price_cents,"credits":o.credits,"trial_credits":o.trial_credits if not row["trial_used"] else 0,"trial_days":TRIAL_DAYS if o.kind=="monthly" and not row["trial_used"] else 0} for o in self.offers.values()]}
    def start_checkout(self,p,code,request_id):
        require(code in self.offers and isinstance(request_id,str) and re.fullmatch(r"[a-f0-9]{32}",request_id),"Invalid checkout request")
        self.prepare(p);o=self.offers[code]
        with self.store.lock("billing-account",p.account_id) as c:
            row=self.store.customer(c,p)
            require(not (row["hold_reason"] or row["ledger_hold"]),"Account payment review required")
            row=self._customer(c,p)
            prev=c.execute("SELECT * FROM swe_billing_checkout WHERE account_id=%s AND request_id=%s",(p.account_id,request_id)).fetchone()
            if prev:
                require(prev["kind"]==o.kind and prev["price_id"]==o.price_id,"Checkout request conflict")
                if prev["state"] in ("complete","expired"):return {"state":prev["state"]}
            pending=self.store.pending(c,p)
            if pending and pending["session_id"]:
                session=self.get("checkout/sessions/"+pending["session_id"])
                self._check_session(session,row,p,pending)
                if session.get("status")=="expired":
                    c.execute("UPDATE swe_billing_checkout SET state='expired' WHERE session_id=%s",(pending["session_id"],));pending=None
                elif session.get("status")=="complete":return {"state":"processing"}
                else:
                    require(session.get("status")=="open","Checkout state requires review")
                    require(pending["price_id"]==o.price_id,"Finish or let the current checkout expire first")
                    return {"state":"open","url":safe_url(session.get("url"),"checkout.stripe.com")}
            if prev and not pending:return {"state":"complete" if prev["state"]=="complete" else "expired"}
            if o.kind=="monthly" and row["subscription"]:
                s=self.get("subscriptions/"+row["subscription"])
                require(s.get("id")==row["subscription"] and s.get("customer")==row["stripe_customer"] and s.get("livemode") is False,"Subscription mismatch")
                require(s.get("status") in ("canceled","incomplete_expired"),"Manage your existing membership")
                c.execute("UPDATE swe_billing_customer SET subscription=NULL WHERE account_id=%s",(p.account_id,))
            if not pending:
                price=self.get("prices/"+o.price_id)
                if o.kind=="monthly":require(valid_price(self.config,price,test_mode=True),"Membership price not verified")
                else:require(price.get("id")==o.price_id and price.get("livemode") is False and price.get("type")=="one_time" and price.get("currency")=="usd" and strict_int(price.get("unit_amount"),o.price_cents),"Pack price not verified")
                require(price.get("active") is True,"Price unavailable")
                c.execute("""INSERT INTO swe_billing_checkout(account_id,request_id,kind,price_id,price_cents,credits,trial_eligible,trial_credits)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",(p.account_id,request_id,o.kind,o.price_id,o.price_cents,o.credits,o.kind=="monthly" and not row["trial_used"],o.trial_credits))
                pending=self.store.pending(c,p)
            require(pending["price_id"]==o.price_id and pending["kind"]==o.kind,"Pending checkout requires review")
            require(self.clock()-pending["started_epoch"]<20*3600,"Checkout creation needs reconciliation")
            params=[("mode","subscription" if pending["kind"]=="monthly" else "payment"),("customer",row["stripe_customer"]),
                    ("client_reference_id",p.account_id),("metadata[account_id]",p.account_id),("metadata[request_id]",pending["request_id"]),
                    ("line_items[0][price]",pending["price_id"]),("line_items[0][quantity]","1"),("payment_method_types[0]","card"),
                    ("success_url",self.config.origin+"/customer?billing=return"),("cancel_url",self.config.origin+"/customer?billing=cancel")]
            if pending["kind"]=="monthly":
                params += [("payment_method_collection","always"),("subscription_data[metadata][account_id]",p.account_id)]
                if pending["trial_eligible"]:params.append(("subscription_data[trial_period_days]",str(TRIAL_DAYS)))
            else:params.append(("payment_intent_data[metadata][account_id]",p.account_id))
            session=self.post("checkout/sessions",params,"swe-checkout-"+p.account_id+"-"+pending["request_id"])
            sid=object_check(session,"checkout.session","cs_",True)
            self._check_session(session,row,p,pending)
            require(session.get("status")=="open","Unexpected checkout state")
            url=safe_url(session.get("url"),"checkout.stripe.com")
            c.execute("UPDATE swe_billing_checkout SET session_id=%s,state='open' WHERE account_id=%s AND request_id=%s",(sid,p.account_id,pending["request_id"]))
            return {"state":"open","url":url}
    def portal(self,p,request_id):
        require(isinstance(request_id,str) and re.fullmatch(r"[a-f0-9]{32}",request_id),"Invalid request")
        self.prepare(p)
        with self.store.lock("billing-account",p.account_id) as c:
            row=self.store.customer(c,p);require(row["stripe_customer"],"No billing account")
            obj=self.post("billing_portal/sessions",[("customer",row["stripe_customer"]),("configuration",self.config.portal_configuration),("return_url",self.config.origin+"/customer")],"swe-portal-"+p.account_id+"-"+request_id)
            require(obj.get("customer")==row["stripe_customer"] and obj.get("livemode") is False,"Portal binding mismatch")
            return {"url":safe_url(obj.get("url"),"billing.stripe.com")}
    @staticmethod
    def _check_session(s,row,p,checkout):
        object_check(s,"checkout.session","cs_",True)
        require(s.get("customer")==row["stripe_customer"] and s.get("client_reference_id")==p.account_id and
                s.get("metadata",{}).get("account_id")==p.account_id and s.get("metadata",{}).get("request_id")==checkout["request_id"] and
                s.get("mode")==("subscription" if checkout["kind"]=="monthly" else "payment"),"Session binding mismatch")
        if checkout["session_id"]:require(s.get("id")==checkout["session_id"],"Session identity mismatch")
    def _pay(self,pi_id):
        pi=self.get("payment_intents/"+stripe_id(pi_id,"pi_"))
        ch=self.get("charges/"+stripe_id(pi.get("latest_charge"),"ch_"))
        return pi,ch
    def _retrieve(self,e):
        kind=e["type"];oid=e["data"]["object"]["id"]
        if kind in CHECKOUT_EVENTS:
            return self.get("checkout/sessions/"+stripe_id(oid,"cs_"),[("expand[0]","line_items")])
        if kind=="invoice.paid":return self.get("invoices/"+stripe_id(oid,"in_"),[("expand[0]","payments")])
        if kind=="charge.refunded":return self.get("charges/"+stripe_id(oid,"ch_"))
        if kind=="charge.dispute.created":
            dispute=self.get("disputes/"+stripe_id(oid,"dp_"))
            object_check(dispute,"dispute","dp_",True)
            return self.get("charges/"+stripe_id(dispute.get("charge"),"ch_"))
        return None
    def _apply(self,c,p,row,e,obj):
        kind=e["type"];now=int(self.clock())
        if kind in CHECKOUT_EVENTS:
            ck=self.store.checkout(c,obj["id"]);require(ck["account_id"]==p.account_id,"Checkout account mismatch")
            self._check_session(obj,row,p,ck);require(obj.get("status")=="complete","Checkout incomplete")
            if ck["kind"]=="monthly":
                sub=self.get("subscriptions/"+stripe_id(obj.get("subscription"),"sub_"))
                sid=object_check(sub,"subscription","sub_",True)
                require(sid==obj.get("subscription"),"Subscription identity mismatch")
                one_item(sub.get("items"))
                account=BillingAccount(p.account_id,row["stripe_customer"],sid)
                require(ck["price_id"]==self.config.price_id and entitlement(p,account,self.config,sub,now,test_mode=True),"Subscription not verified")
                require(row["subscription"] in (None,sid),"Conflicting membership")
                if sub["status"]=="trialing":
                    start,end=sub.get("trial_start"),sub.get("trial_end")
                    require(ck["trial_eligible"] and type(start) is int and type(end) is int and start<=now<end and end-start==TRIAL_DAYS*86400,"Unexpected trial")
                    if ck["trial_credits"]:self.store.ledger.grant(p,"stripe:trial:"+p.account_id,"trial",ck["trial_credits"],end)
                with c.transaction():
                    c.execute("UPDATE swe_billing_customer SET subscription=%s,trial_used=trial_used OR %s WHERE account_id=%s",(sid,ck["trial_eligible"],p.account_id))
                    c.execute("UPDATE swe_billing_checkout SET subscription=%s,state='complete' WHERE session_id=%s",(sid,obj["id"]))
                return {"state":"membership_bound"}
            pi,ch=self._pay(obj.get("payment_intent"))
            g=checkout_grant(e,p,BillingAccount(p.account_id,row["stripe_customer"]),Pack(ck["price_id"],ck["price_cents"],ck["credits"]),ck["session_id"],obj,pi,ch,test_mode=True)
            self.store.payment(c,p,g.payment_intent,g.grant_id,g.source_id)
            new=self.store.ledger.grant(p,g.grant_id,g.kind,g.credits,g.expires_at)
            c.execute("UPDATE swe_billing_checkout SET payment_intent=%s,state='complete' WHERE session_id=%s",(g.payment_intent,obj["id"]))
            return {"state":"granted" if new else "already_granted","grant_id":g.grant_id}
        if kind=="invoice.paid":
            require(row["subscription"],"Membership checkout must bind first")
            sub=self.get("subscriptions/"+row["subscription"])
            a=BillingAccount(p.account_id,row["stripe_customer"],row["subscription"])
            # Ignore the verified zero-dollar trial invoice; grant occurs at checkout.
            if obj.get("amount_paid")==0 and obj.get("total")==0 and sub.get("status")=="trialing" and entitlement(p,a,self.config,sub,now,test_mode=True):
                require(obj.get("parent",{}).get("subscription_details",{}).get("subscription")==row["subscription"],"Trial invoice mismatch")
                return {"state":"trial_invoice"}
            ck=c.execute("SELECT * FROM swe_billing_checkout WHERE account_id=%s AND subscription=%s AND state='complete'",(p.account_id,row["subscription"])).fetchone()
            require(ck is not None,"Membership checkout not bound")
            ip=self.get("invoice_payments/"+stripe_id(one_item(obj.get("payments")).get("id"),"inpay_"))
            pi,ch=self._pay(ip.get("payment",{}).get("payment_intent"))
            g=monthly_grant(e,p,a,self.config,ck["credits"],obj,sub,ip,pi,ch,now=now,test_mode=True)
            self.store.payment(c,p,g.payment_intent,g.grant_id,g.source_id)
            new=self.store.ledger.grant(p,g.grant_id,g.kind,g.credits,g.expires_at)
            return {"state":"granted" if new else "already_granted","grant_id":g.grant_id}
        # Refund/dispute notifications never trigger money movement.
        object_check(obj,"charge","ch_",True)
        pay=c.execute("SELECT * FROM swe_billing_payment WHERE payment_intent=%s AND account_id=%s",(obj.get("payment_intent"),p.account_id)).fetchone()
        if kind=="charge.dispute.created" or not pay or not pay["grant_id"].startswith("stripe:purchase:") or obj.get("disputed") is not False or obj.get("refunded") is not True:
            self.store.hold(c,p,"payment_review");raise PaymentReview("Refund or dispute requires review")
        ck=c.execute("SELECT * FROM swe_billing_checkout WHERE session_id=%s AND account_id=%s",(pay["source_id"],p.account_id)).fetchone()
        require(ck is not None,"Purchase binding missing")
        session=self.get("checkout/sessions/"+ck["session_id"],[("expand[0]","line_items")])
        pi,ch=self._pay(obj["payment_intent"])
        try:
            g=checkout_grant(e,p,BillingAccount(p.account_id,row["stripe_customer"]),Pack(ck["price_id"],ck["price_cents"],ck["credits"]),ck["session_id"],session,pi,ch,test_mode=True,full_refund=True)
            refund=one_item(self.get("refunds",[("charge",ch["id"]),("limit","2")]))
            rid=object_check(refund,"refund","re_",True)
            require(refund.get("status")=="succeeded" and refund.get("charge")==ch["id"] and refund.get("payment_intent")==g.payment_intent and refund.get("currency")=="usd" and strict_int(refund.get("amount"),ck["price_cents"]),"Refund not fully settled")
            new=self.store.ledger.reverse_unused_grant(p,g.grant_id,"stripe:full-refund:"+rid)
        except Exception:
            self.store.hold(c,p,"payment_review");raise
        return {"state":"reversed" if new else "already_reversed","grant_id":g.grant_id}
    def receive(self,raw,signature):
        e=verify_event(raw,signature,self.secret,now=int(self.clock()),test_mode=True)
        return self._process(e,raw)
    def retry(self,event_id):
        """Operator-only retry of already accepted event; retrieve fresh Stripe event."""
        stripe_id(event_id,"evt_")
        with self.store.connection() as c:
            require(c.execute("SELECT 1 FROM swe_billing_event WHERE event_id=%s",(event_id,)).fetchone(),"Event not previously accepted")
        e=self.get("events/"+event_id)
        require(e.get("id")==event_id and e.get("object")=="event" and e.get("livemode") is False and e.get("api_version")==API_VERSION and not e.get("account") and not e.get("context"),"Retry event mismatch")
        return self._process(e,b"verified-retry")
    def _process(self,e,raw):
        with self.store.lock("billing-event",e["id"]) as c:
            old=self.store.record_event(c,e,raw)
            if old["state"]=="complete":return old["result"]
            try:
                obj=self._retrieve(e)
                if obj is None:result={"state":"ignored"}
                else:
                    require(obj.get("livemode") is False,"Unexpected live evidence")
                    p=self.store.principal(c,obj.get("customer"))
                    with self.store.lock("billing-account",p.account_id) as ac:
                        row=self.store.customer(ac,p)
                        # Re-read under account lock to narrow grant/refund race.
                        fresh=self._retrieve(e)
                        require(fresh.get("customer")==row["stripe_customer"],"Customer changed")
                        if (row["hold_reason"] or row["ledger_hold"]) and e["type"] not in ("charge.refunded","charge.dispute.created"):
                            raise PaymentReview("Account payment review required")
                        result=self._apply(ac,p,row,e,fresh)
                self.store.event_result(c,e["id"],"complete",result)
                return result
            except Exception:
                self.store.event_result(c,e["id"],"review",{"state":"review"})
                raise PaymentReview("Payment event retained for retry or reconciliation") from None


def sandbox_from_env(settings):
    """Explicit staging only. Never enable real billing or reuse the owner DB."""
    import os,json
    dsn=os.environ["SWE_BILLING_SANDBOX_DSN"]
    require(dsn!=settings.dsn and urlsplit(dsn).path=="/swe_billing_staging","Separate sandbox database required")
    cfg=BillingConfig(settings.origin,os.environ["SWE_BILLING_TEST_MONTHLY_PRICE"],os.environ["SWE_BILLING_TEST_PORTAL"])
    raw=json.loads(os.environ["SWE_BILLING_TEST_OFFERS"])
    require(isinstance(raw,list) and 1<=len(raw)<=10,"Invalid offer configuration")
    service=BillingService(dsn,settings.owner,StripeSandbox(os.environ["SWE_BILLING_TEST_KEY"]),os.environ["SWE_BILLING_TEST_WEBHOOK_SECRET"],cfg,[Offer(**o) for o in raw])
    return service
