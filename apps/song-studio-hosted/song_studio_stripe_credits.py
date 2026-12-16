"""Internal Stripe-to-credit fulfillment contract, not a public webhook endpoint.

Pinned snapshot API shape. A trusted server must load account bindings, configured
SKUs and fresh Stripe objects using its own credentials. No browser-supplied
payment evidence is accepted. No network requests or live configuration here.
"""
from dataclasses import dataclass
import hashlib,hmac,json,re
from song_studio_customer_policy import Principal,BillingAccount,BillingConfig,assert_binding,valid_price,entitlement,PRICE_CENTS
from song_studio_credit_ledger import units

API_VERSION="2025-06-30.basil"
CHECKOUT_EVENTS=("checkout.session.completed","checkout.session.async_payment_succeeded")
MAX_BODY=262144
class PaymentReview(ValueError):
    """Fail closed; reconcile rather than silently acknowledge fulfillment."""

def require(condition,reason):
    if not condition:raise PaymentReview(reason)

def stripe_id(value,prefix):
    require(isinstance(value,str) and re.fullmatch(re.escape(prefix)+r"[A-Za-z0-9_]{1,120}",value) is not None,"Invalid Stripe object ID")
    return value

def strict_int(value,expected):
    return type(value) is int and value==expected

def verify_event(raw,signature,secret,*,now,test_mode):
    """Stripe v1 HMAC of timestamp + exact raw body; bounded replay window."""
    require(type(now) is int and type(test_mode) is bool,"Invalid verifier configuration")
    require(isinstance(secret,str) and secret.startswith("whsec_") and len(secret)>=20,"Missing signing secret")
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_BODY and isinstance(signature,str) and 0<len(signature)<=4096,"Invalid webhook envelope")
    parts=[p.strip().split("=",1) for p in signature.split(",")]
    stamps=[p[1] for p in parts if len(p)==2 and p[0]=="t"]
    signatures=[p[1] for p in parts if len(p)==2 and p[0]=="v1" and re.fullmatch(r"[0-9a-f]{64}",p[1])]
    require(len(stamps)==1 and re.fullmatch(r"[0-9]{1,12}",stamps[0]) and signatures,"Missing signature")
    stamp=int(stamps[0])
    require(abs(now-stamp)<=300,"Webhook timestamp outside tolerance")
    expected=hmac.new(secret.encode(),stamps[0].encode()+b"."+raw,hashlib.sha256).hexdigest()
    require(any(hmac.compare_digest(expected,s) for s in signatures),"Webhook signature mismatch")
    def unique(pairs):
        result={}
        for k,v in pairs:
            require(k not in result,"Duplicate JSON key")
            result[k]=v
        return result
    try:event=json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _: (_ for _ in ()).throw(PaymentReview("Invalid JSON number")))
    except (ValueError,UnicodeError,RecursionError):raise PaymentReview("Invalid webhook JSON") from None
    require(isinstance(event,dict) and event.get("object")=="event" and event.get("livemode") is (not test_mode),"Wrong event mode")
    stripe_id(event.get("id"),"evt_")
    require(event.get("api_version")==API_VERSION and not event.get("account") and not event.get("context"),"Unsupported event version or account")
    return event

@dataclass(frozen=True)
class Pack:
    price_id:str
    price_cents:int
    credits:int
    def __post_init__(self):
        stripe_id(self.price_id,"price_");units(self.credits)
        require(type(self.price_cents) is int and 0<self.price_cents<=1000000,"Invalid pack amount")

@dataclass(frozen=True)
class Grant:
    grant_id:str
    kind:str
    credits:int
    expires_at:int|None
    payment_intent:str
    source_id:str

def object_check(obj,name,prefix,test_mode):
    require(isinstance(obj,dict) and obj.get("object")==name and obj.get("livemode") is (not test_mode),"Invalid "+name+" evidence")
    return stripe_id(obj.get("id"),prefix)

def one_item(collection):
    require(isinstance(collection,dict) and collection.get("has_more") is False and isinstance(collection.get("data"),list) and len(collection["data"])==1,"Incomplete or unsupported line items")
    return collection["data"][0]

def charge_check(pi,charge,customer,amount,*,test_mode,full_refund=False):
    pid=object_check(pi,"payment_intent","pi_",test_mode)
    cid=object_check(charge,"charge","ch_",test_mode)
    require(pi.get("customer")==customer and pi.get("currency")=="usd" and pi.get("status")=="succeeded" and strict_int(pi.get("amount_received"),amount) and strict_int(pi.get("amount"),amount) and pi.get("latest_charge")==cid,"Payment not settled or mismatched")
    require(charge.get("payment_intent")==pid and charge.get("customer")==customer and charge.get("currency")=="usd" and charge.get("status")=="succeeded" and charge.get("paid") is True and charge.get("captured") is True and strict_int(charge.get("amount"),amount) and strict_int(charge.get("amount_captured"),amount),"Charge not captured or mismatched")
    require(charge.get("disputed") is False,"Dispute requires review")
    require(charge.get("refunded") is full_refund and strict_int(charge.get("amount_refunded"),amount if full_refund else 0),"Refund state requires review")
    return pid

def checkout_grant(event,p,account,pack,expected_session,session,pi,charge,*,test_mode,full_refund=False):
    """Strict full-price one-pack checkout. Promotions/tax/quantity variants
    require separate explicit policy, not inference from arbitrary metadata."""
    assert_binding(p,account)
    sid=object_check(session,"checkout.session","cs_",test_mode)
    require(sid==expected_session,"Checkout identity mismatch")
    if full_refund:
        require(event["type"]=="charge.refunded" and event["data"]["object"]["id"]==charge.get("id"),"Refund identity mismatch")
    else:
        require(event["type"] in CHECKOUT_EVENTS and event["data"]["object"]["id"]==sid,"Checkout event mismatch")
    require(session.get("mode")=="payment" and session.get("status")=="complete" and session.get("payment_status")=="paid" and session.get("customer")==account.stripe_customer and session.get("client_reference_id")==p.account_id,"Checkout unpaid or wrong account")
    require(session.get("metadata",{}).get("account_id")==p.account_id and session.get("currency")=="usd" and strict_int(session.get("amount_total"),pack.price_cents) and strict_int(session.get("amount_subtotal"),pack.price_cents),"Checkout amount or account mismatch")
    line=one_item(session.get("line_items"))
    price=line["price"]
    require(price.get("id")==pack.price_id and price.get("livemode") is (not test_mode) and price.get("type")=="one_time" and price.get("currency")=="usd" and strict_int(price.get("unit_amount"),pack.price_cents) and strict_int(line.get("quantity"),1) and strict_int(line.get("amount_total"),pack.price_cents),"Unrecognized pack")
    pid=charge_check(pi,charge,account.stripe_customer,pack.price_cents,test_mode=test_mode,full_refund=full_refund)
    require(session.get("payment_intent")==pid,"Payment intent mismatch")
    return Grant("stripe:purchase:"+pid,"purchased",pack.credits,None,pid,sid)

def monthly_grant(event,p,account,cfg,monthly_credits,invoice,subscription,invoice_payment,pi,charge,*,now,test_mode):
    """Grant only for current, fully paid, non-prorated monthly service period.
    Zero-dollar trial invoices and discounts are intentionally not fulfilled."""
    assert_binding(p,account);units(monthly_credits)
    iid=object_check(invoice,"invoice","in_",test_mode)
    sid=object_check(subscription,"subscription","sub_",test_mode)
    require(event["type"]=="invoice.paid" and event["data"]["object"]["id"]==iid,"Invoice identity mismatch")
    require(subscription.get("status")=="active" and entitlement(p,account,cfg,subscription,now,test_mode=test_mode),"Subscription not active or bound")
    require(invoice.get("customer")==account.stripe_customer and invoice.get("status")=="paid" and invoice.get("currency")=="usd" and invoice.get("collection_method")=="charge_automatically" and invoice.get("billing_reason") in ("subscription_create","subscription_cycle"),"Unsupported invoice")
    require(strict_int(invoice.get("amount_paid"),PRICE_CENTS) and strict_int(invoice.get("total"),PRICE_CENTS) and strict_int(invoice.get("amount_remaining"),0),"Invoice amount mismatch")
    parent=invoice.get("parent") or {}
    require(parent.get("type")=="subscription_details" and parent.get("subscription_details",{}).get("subscription")==sid,"Wrong invoice subscription")
    line=one_item(invoice.get("lines"))
    item=one_item(subscription.get("items"))
    require(line.get("livemode") is (not test_mode) and line.get("currency")=="usd" and strict_int(line.get("amount"),PRICE_CENTS) and strict_int(line.get("quantity"),1),"Invoice line mismatch")
    details=line.get("parent",{}).get("subscription_item_details",{})
    require(line.get("parent",{}).get("type")=="subscription_item_details" and details.get("subscription")==sid and details.get("subscription_item")==item["id"] and details.get("proration") is False,"Unsupported invoice line")
    require(line.get("pricing",{}).get("type")=="price_details" and line["pricing"].get("price_details",{}).get("price")==cfg.price_id,"Wrong monthly price")
    start,end=line["period"]["start"],line["period"]["end"]
    require(type(start) is int and type(end) is int and start<=now<end and 27*86400<=end-start<=32*86400 and item.get("current_period_start")==start and item.get("current_period_end")==end,"Stale or unexpected billing period")
    trial_end=subscription.get("trial_end")
    require(trial_end is None or (type(trial_end) is int and trial_end<=start),"Paid period overlaps trial")
    payid=object_check(invoice_payment,"invoice_payment","inpay_",test_mode)
    require(invoice_payment.get("invoice")==iid and invoice_payment.get("currency")=="usd" and invoice_payment.get("status")=="paid" and strict_int(invoice_payment.get("amount_paid"),PRICE_CENTS) and strict_int(invoice_payment.get("amount_requested"),PRICE_CENTS),"Invoice payment mismatch")
    require(one_item(invoice.get("payments")).get("id")==payid,"Invoice payment collection mismatch")
    pid=charge_check(pi,charge,account.stripe_customer,PRICE_CENTS,test_mode=test_mode)
    require(invoice_payment.get("payment",{}).get("type")=="payment_intent" and invoice_payment["payment"].get("payment_intent")==pid,"Invoice payment intent mismatch")
    return Grant("stripe:monthly:"+sid+":"+str(start),"monthly",monthly_credits,end,pid,iid)

def fulfill(raw,signature,secret,*,now,test_mode,load_evidence,ledger):
    """Internal worker entry. load_evidence(event) MUST retrieve server-owned
    bindings and fresh provider objects; never accept customer payloads.
    Retry after a crash is safe for the same canonical grant ID. Event queue,
    durable billing bindings and live Stripe reader are separate release gates."""
    event=verify_event(raw,signature,secret,now=now,test_mode=test_mode)
    if event.get("type") not in (*CHECKOUT_EVENTS,"invoice.paid","charge.refunded"):
        return {"state":"not_fulfilled","event_id":event["id"]}
    try:
        e=load_evidence(event)
        p=e["principal"];account=e["account"]
        if event["type"] in (*CHECKOUT_EVENTS,"charge.refunded"):
            grant=checkout_grant(event,p,account,e["pack"],e["expected_session"],e["session"],e["payment_intent"],e["charge"],test_mode=test_mode,full_refund=event["type"]=="charge.refunded")
        else:
            grant=monthly_grant(event,p,account,e["config"],e["monthly_credits"],e["invoice"],e["subscription"],e["invoice_payment"],e["payment_intent"],e["charge"],now=now,test_mode=test_mode)
    except (KeyError,TypeError,AttributeError,IndexError):raise PaymentReview("Incomplete payment evidence") from None
    if event["type"]=="charge.refunded":
        # No automatic clawback of used credits, and no creation of monetary refunds.
        # An unmatched/partly used grant raises for operator reconciliation.
        refund=e.get("refund")
        rid=object_check(refund,"refund","re_",test_mode)
        require(refund.get("status")=="succeeded" and refund.get("charge")==e["charge"]["id"] and refund.get("payment_intent")==grant.payment_intent and refund.get("currency")=="usd" and strict_int(refund.get("amount"),e["pack"].price_cents),"Refund not fully settled")
        changed=ledger.reverse_unused_grant(p,grant.grant_id,"stripe:full-refund:"+rid)
        return {"state":"reversed" if changed else "already_reversed","event_id":event["id"],"grant_id":grant.grant_id,"source_id":grant.source_id}
    created=ledger.grant(p,grant.grant_id,grant.kind,grant.credits,grant.expires_at)
    return {"state":"granted" if created else "already_granted","event_id":event["id"],"grant_id":grant.grant_id,"source_id":grant.source_id}
