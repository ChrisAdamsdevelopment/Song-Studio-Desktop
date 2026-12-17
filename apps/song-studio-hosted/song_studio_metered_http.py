"""Sandbox-only quote, authorization, execution and recovery routes.
No environment activation, commercial transport or customer-controlled prices.
"""
import json,uuid,time
from starlette.routing import Route
from starlette.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from song_studio import sha
from song_studio_assistant import snapshot
from song_studio_metered_edit import MeteredEdit,validate_request,HEX32
from song_studio_customer_policy import BillingAccount,entitlement
from song_studio_billing_service import BillingService

QUOTE_SCHEMA="""CREATE TABLE IF NOT EXISTS swe_metered_quote (
account_id text NOT NULL REFERENCES song_studio_customer_account(account_id),
request_id text NOT NULL, quote_id text NOT NULL UNIQUE, request_hash text NOT NULL,
credits integer NOT NULL, model text NOT NULL, expires_at timestamptz NOT NULL,
PRIMARY KEY(account_id,request_id))"""

class EditUnavailable(ValueError):pass

class QuotedEdit:
    def __init__(self,edit,billing):
        if not isinstance(edit,MeteredEdit) or not isinstance(billing,BillingService) or edit.ledger.dsn!=billing.store.dsn or edit.ledger.owner_hash!=billing.store.owner_hash:
            raise ValueError("Matching isolated sandbox billing required")
        self.edit,self.billing=edit,billing
    def initialize(self):
        self.billing.initialize();self.edit.initialize()
        with self.billing.store.connection() as c,c.transaction():
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:metered-quote:v1',0))")
            c.execute(QUOTE_SCHEMA)
    def _eligible(self,p):
        # Prepaid-only use is allowed. Trial/monthly allocation requires verified
        # current entitlement; do not consume stale subscription grants.
        b=self.billing
        with b.store.lock("billing-account",p.account_id) as c:
            row=b.store.customer(c,p)
            if row["hold_reason"] or row["ledger_hold"]:raise EditUnavailable("Account payment review required.")
            balance=self.edit.ledger.balance(p)
            if balance["available"]<self.edit.policy.credit_cost:raise EditUnavailable("Not enough credits.")
            if balance["by_kind"]["trial"] or balance["by_kind"]["monthly"]:
                if not row["subscription"]:raise EditUnavailable("Membership verification required.")
                sub=b.get("subscriptions/"+row["subscription"])
                a=BillingAccount(p.account_id,row["stripe_customer"],row["subscription"])
                if not entitlement(p,a,b.config,sub,int(b.clock()),test_mode=True):
                    raise EditUnavailable("Membership verification required.")
            return balance
    @staticmethod
    def _fingerprint(r):return sha({"contract":"edit-v1","request":r})
    def _validate(self,p,r):
        ws=self.edit.workspaces
        class View:
            def get_run(self,run_id):
                with ws._locked_studio(p,write=False) as (studio,_):
                    return ws._require_run_exists(studio,run_id)
        snapshot(View(),*[r[k] for k in ("run_id","expected_revision","field","start","end","selected")])
    def quote(self,p,payload):
        if not isinstance(payload,dict) or payload.get("confirmed") is not False:raise EditUnavailable("Request a quote before confirming.")
        r=validate_request({**payload,"confirmed":True})
        self._validate(p,r);balance=self._eligible(p)
        f=self._fingerprint(r);cost=self.edit.policy.credit_cost;model=self.edit.policy.rate.model
        with self.edit.ledger._transaction(p) as (c,a):
            if c.execute("SELECT 1 FROM swe_credit_operation WHERE account_id=%s AND operation_id=%s",(a,"edit:"+r["request_id"])).fetchone():
                raise EditUnavailable("Request already submitted. Check its status.")
            c.execute("""INSERT INTO swe_metered_quote(account_id,request_id,quote_id,request_hash,credits,model,expires_at)
                VALUES(%s,%s,%s,%s,%s,%s,statement_timestamp()+interval '5 minutes') ON CONFLICT(account_id,request_id) DO NOTHING""",
                (a,r["request_id"],uuid.uuid4().hex,f,cost,model))
            row=c.execute("SELECT quote_id,request_hash,credits,model,extract(epoch FROM expires_at)::bigint,expires_at>statement_timestamp() FROM swe_metered_quote WHERE account_id=%s AND request_id=%s",(a,r["request_id"])).fetchone()
            if row[1:4]!=(f,cost,model) or not row[5]:raise EditUnavailable("Quote changed or expired. Request a new quote.")
        return {"sandbox":True,"quote_id":row[0],"request_id":r["request_id"],"credits":cost,"available":balance["available"],"expires_at":row[4]}
    def execute(self,p,quote_id,payload):
        r=validate_request(payload);f=self._fingerprint(r);op="edit:"+r["request_id"]
        if not isinstance(quote_id,str) or not HEX32.fullmatch(quote_id):raise EditUnavailable("Invalid quote.")
        with self.edit.ledger._transaction(p) as (c,a):
            row=c.execute("SELECT request_hash,credits,model,expires_at>statement_timestamp() FROM swe_metered_quote WHERE account_id=%s AND request_id=%s AND quote_id=%s",(a,r["request_id"],quote_id)).fetchone()
            if row is None or row[0]!=f:raise EditUnavailable("Quote does not match this request.")
        old=self.edit._lookup(p,op,f)
        if old is not None:return old
        if not row[3] or row[1:3]!=(self.edit.policy.credit_cost,self.edit.policy.rate.model):
            raise EditUnavailable("Quote expired or changed. Request a new quote.")
        self._eligible(p)
        return self.edit.execute(p,r)
    def status(self,p,request_id):
        if not isinstance(request_id,str) or not HEX32.fullmatch(request_id):raise EditUnavailable("Invalid request.")
        op="edit:"+request_id
        with self.edit.ledger._transaction(p) as (c,a):
            row=c.execute("""SELECT o.units,coalesce(r.outcome,'reserved'),m.state,m.payload
              FROM swe_credit_operation o LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
              LEFT JOIN swe_metered_edit_result m USING(account_id,operation_id)
              WHERE o.account_id=%s AND o.operation_id=%s""",(a,op)).fetchone()
        if row is None:return {"status":"not_submitted"}
        if row[1:3] in (("committed","delivered"),("released","failed")):return row[3]
        if row[1]=="reserved":return {"status":"review_or_pending","operation_id":op,"credits_reserved":row[0]}
        raise RuntimeError("Operation needs reconciliation")
    def release_undelivered(self,p,request_id,evidence_id):
        """Internal operator action only, after confirmed non-delivery.
        Never issues another provider request. Preserve original usage receipt."""
        from psycopg.types.json import Jsonb
        from song_studio_credit_ledger import key
        key(evidence_id)
        if not HEX32.fullmatch(request_id):raise EditUnavailable("Invalid request.")
        op="edit:"+request_id
        result={"status":"not_delivered","operation_id":op,"credits_charged":0}
        with self.edit.ledger._transaction(p) as (c,a):
            row=c.execute("SELECT created_at<statement_timestamp()-interval '10 minutes' FROM swe_credit_operation WHERE account_id=%s AND operation_id=%s",(a,op)).fetchone()
            if not row or not row[0]:raise EditUnavailable("Request is too recent or missing.")
            old=c.execute("SELECT outcome,evidence_id FROM swe_credit_resolution WHERE account_id=%s AND operation_id=%s",(a,op)).fetchone()
            if old:
                if old==("released","review:"+evidence_id):return result
                raise EditUnavailable("Already resolved.")
            current=c.execute("SELECT state FROM swe_metered_edit_result WHERE account_id=%s AND operation_id=%s",(a,op)).fetchone()
            if current and current!=("review",):raise EditUnavailable("Not an undelivered request.")
            c.execute("""INSERT INTO swe_metered_edit_result(account_id,operation_id,state,payload,usage_receipt)
                VALUES(%s,%s,'failed',%s,%s) ON CONFLICT(account_id,operation_id) DO UPDATE SET state='failed',payload=excluded.payload""",(a,op,Jsonb(result),Jsonb({"state":"unknown","estimated_cost_usd":None})))
            c.execute("INSERT INTO swe_credit_resolution(account_id,operation_id,outcome,evidence_id) VALUES(%s,%s,'released',%s)",(a,op,"review:"+evidence_id))
        return result

def metered_routes(service,verifier,secure_headers):
    def reply(data,status=200):
        r=secure_headers(JSONResponse(data,status_code=status));r.headers["Cache-Control"]="no-store";return r
    async def dispatch(request):
        try:
            h=request.headers.get("authorization","")
            if not h.startswith("Bearer "):raise PermissionError()
            p=await run_in_threadpool(verifier.verify,h[7:])
        except PermissionError:return reply({"error":"Sign in required."},401)
        try:
            if request.query_params:raise ValueError()
            if request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":raise ValueError()
            raw=bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw)>24000:raise ValueError()
            body=json.loads(raw)
            if not isinstance(body,dict):raise ValueError()
            action=request.path_params["action"]
            if action=="quote":result=await run_in_threadpool(service.quote,p,body)
            elif action=="execute" and set(body)=={"quote_id","request"}:result=await run_in_threadpool(service.execute,p,body["quote_id"],body["request"])
            elif action=="status" and set(body)=={"request_id"}:result=await run_in_threadpool(service.status,p,body["request_id"])
            else:return reply({"error":"Unknown creative operation."},404)
            return reply(result)
        except EditUnavailable as e:return reply({"error":str(e)},409)
        except LookupError:return reply({"error":"Song not found."},404)
        except (ValueError,PermissionError,TypeError):return reply({"error":"Request unavailable. Check your selection, balance and saved revision."},409)
        except Exception:return reply({"error":"Request needs review. Check its status before retrying."},503)
    return [Route("/api/customer/workspace/assistant/{action}",dispatch,methods=["POST"])]
