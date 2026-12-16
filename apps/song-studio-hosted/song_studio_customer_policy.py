"""Customer launch boundary. Not registered on the owner-only server."""
import hashlib,re
from dataclasses import dataclass
from urllib.parse import urlsplit
import jwt

PRICE_CENTS=999
CURRENCY="usd"
TRIAL_DAYS=1
CUSTOMER_SCOPE="song:customer"
ID=re.compile(r"^[a-f0-9]{64}$")
def require_https_origin(value):
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("","/") or u.port not in (None,443):
        raise ValueError("Invalid configured origin")
    return value.rstrip("/")
@dataclass(frozen=True)
class Principal:
    account_id:str
    workspace_key:str
@dataclass(frozen=True)
class CustomerAuth:
    issuer:str
    audience:str
    client_id:str
    owner_audience:str
    owner_hash:str
    def __post_init__(self):
        require_https_origin(self.issuer)
        if not self.audience or self.audience==self.owner_audience or not self.client_id or not ID.fullmatch(self.owner_hash):
            raise ValueError("Customer auth must have separate audience and configured owner boundary")
class CustomerVerifier:
    def __init__(self,cfg,keys=None):
        self.cfg=cfg
        self.keys=keys or jwt.PyJWKClient(cfg.issuer.rstrip("/")+"/.well-known/jwks.json",timeout=5,lifespan=300)
    def verify(self,token):
        c=self.cfg
        try:
            if not isinstance(token,str) or not 30<=len(token)<=8192:raise ValueError()
            h=jwt.get_unverified_header(token)
            if h.get("alg") not in ("RS256","ES256") or not isinstance(h.get("kid"),str) or not 1<=len(h["kid"])<=200 or any(k in h for k in ("jku","jwk","x5u","x5c")):raise ValueError()
            v=jwt.decode(token,self.keys.get_signing_key_from_jwt(token).key,algorithms=["RS256","ES256"],issuer=c.issuer.rstrip("/")+"/",audience=c.audience,options={"require":["exp","iat","iss","aud","sub"]},leeway=10)
            audiences=v["aud"] if isinstance(v["aud"],list) else [v["aud"]]
            if c.owner_audience in audiences:raise ValueError()
            sub=v["sub"]
            if not isinstance(sub,str) or not sub.startswith("google-oauth2|") or not 1<=len(sub.split("|",1)[1])<=200:raise ValueError()
            if v.get("azp")!=c.client_id or not isinstance(v.get("scope"),str) or CUSTOMER_SCOPE not in v["scope"].split():raise ValueError()
            if type(v["iat"]) is not int or type(v["exp"]) is not int or v["exp"]<=v["iat"]:raise ValueError()
            if v.get("resource",c.audience)!=c.audience or hashlib.sha256(sub.encode()).hexdigest()==c.owner_hash:raise ValueError()
            account=hashlib.sha256(("songwriterengine:customer:v1\0"+v["iss"]+"\0"+sub).encode()).hexdigest()
            workspace=hashlib.sha256(("songwriterengine:workspace:v1\0"+account).encode()).hexdigest()
            if workspace==c.owner_hash:raise ValueError()
            return Principal(account,workspace)
        except Exception:raise PermissionError("Customer sign-in could not be verified.") from None

@dataclass(frozen=True)
class BillingAccount:
    account_id:str
    stripe_customer:str
    subscription:str|None=None
    trial_used:bool=False
    checkout_pending:bool=False
@dataclass(frozen=True)
class BillingConfig:
    origin:str
    price_id:str
    portal_configuration:str
    def __post_init__(self):
        require_https_origin(self.origin)
        if not re.fullmatch(r"price_[A-Za-z0-9]+",self.price_id) or not re.fullmatch(r"bpc_[A-Za-z0-9]+",self.portal_configuration):raise ValueError("Billing configuration unavailable")

def assert_binding(principal,account):
    if not ID.fullmatch(principal.account_id) or principal.account_id!=account.account_id or not re.fullmatch(r"cus_[A-Za-z0-9]+",account.stripe_customer):raise PermissionError("Billing account unavailable.")

def checkout_parameters(principal,account,cfg):
    """Caller must reserve checkout and consume eligibility atomically in durable storage."""
    assert_binding(principal,account)
    if account.checkout_pending or account.subscription is not None:raise ValueError("Manage your existing subscription instead.")
    params={"mode":"subscription","customer":account.stripe_customer,
            "line_items":[{"price":cfg.price_id,"quantity":1}],
            "client_reference_id":principal.account_id,
            "subscription_data":{"metadata":{"account_id":principal.account_id}},
            "payment_method_collection":"always","allow_promotion_codes":True,
            "success_url":cfg.origin.rstrip("/")+"/#account",
            "cancel_url":cfg.origin.rstrip("/")+"/#account"}
    if not account.trial_used:params["subscription_data"]["trial_period_days"]=TRIAL_DAYS
    return params

def portal_parameters(principal,account,cfg):
    assert_binding(principal,account)
    return {"customer":account.stripe_customer,"configuration":cfg.portal_configuration,"return_url":cfg.origin.rstrip("/")+"/#account"}

def valid_price(cfg,price,*,test_mode):
    try:
        return (type(test_mode) is bool and price["livemode"] is (not test_mode)
                and price["id"]==cfg.price_id and price["currency"]==CURRENCY
                and type(price["unit_amount"]) is int and price["unit_amount"]==PRICE_CENTS
                and price["recurring"]["interval"]=="month"
                and price["recurring"]["interval_count"]==1)
    except (KeyError,TypeError,AttributeError):return False

def entitlement(principal,account,cfg,subscription,now,*,test_mode):
    """Use a fresh server-retrieved Stripe object, never client-provided state."""
    assert_binding(principal,account)
    if type(test_mode) is not bool or type(now) is not int or not isinstance(subscription,dict):return False
    try:
        if not account.subscription or subscription["id"]!=account.subscription or subscription["customer"]!=account.stripe_customer or subscription["livemode"] is not (not test_mode):return False
        if subscription["metadata"]["account_id"]!=principal.account_id:return False
        items=subscription["items"]["data"]
        if not isinstance(items,list) or len(items)!=1:return False
        item=items[0]
        if type(item["quantity"]) is not int or item["quantity"]!=1 or not valid_price(cfg,item["price"],test_mode=test_mode):return False
        state=subscription["status"]
        if state=="trialing":end=subscription["trial_end"]
        elif state=="active":end=item.get("current_period_end",subscription.get("current_period_end"))
        else:return False
        return type(end) is int and now<end
    except (KeyError,TypeError,AttributeError):return False
