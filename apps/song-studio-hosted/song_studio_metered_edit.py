"""Sandbox-only, customer-scoped metered editing.

A trusted caller supplies a verified Principal and a fixture provider. There is
deliberately no live provider factory, HTTP mount or environment-based activation.
Credit resolution and stored delivery are atomic in the billing database.
"""
from dataclasses import dataclass
import json,re
from urllib.parse import urlsplit
from song_studio import sha
from song_studio_assistant import snapshot,suggest,CONFIRM
from song_studio_provider import ProviderFailure
from song_studio_unit_economics import ModelRate,estimate_attempt
from song_studio_credit_ledger import CreditLedger
import song_studio_dispatch_budget as dispatch_budget
from song_studio_customer_workspace import CustomerWorkspaces

SCHEMA="""CREATE TABLE IF NOT EXISTS swe_metered_edit_result(
account_id text NOT NULL, operation_id text NOT NULL,
state text NOT NULL CHECK(state IN ('delivered','failed','review')),
payload jsonb NOT NULL, usage_receipt jsonb NOT NULL,
created_at timestamptz NOT NULL DEFAULT now(),
PRIMARY KEY(account_id,operation_id),
FOREIGN KEY(account_id,operation_id) REFERENCES swe_credit_operation(account_id,operation_id))"""
KEYS={"request_id","run_id","expected_revision","field","start","end","selected","goal","confirmed"}
HEX32=re.compile(r"^[a-f0-9]{32}$")

@dataclass(frozen=True)
class EditPolicy:
    rate:ModelRate
    credit_cost:int=1
    budget:dispatch_budget.DispatchBudget=dispatch_budget.DispatchBudget()
    def __post_init__(self):
        if not isinstance(self.rate,ModelRate) or self.rate.provider!="fixture" or type(self.credit_cost) is not int or not 1<=self.credit_cost<=100:
            raise ValueError("Explicit synthetic provider rate required")
        dispatch_budget.envelope(self.budget,self.rate)

def validate_request(payload):
    if not isinstance(payload,dict) or set(payload)!=KEYS:raise ValueError("Invalid edit request")
    r=dict(payload)
    for k in ("request_id","run_id"):
        if not isinstance(r[k],str) or not HEX32.fullmatch(r[k]):raise ValueError("Invalid identifier")
    if r["confirmed"] is not True:raise ValueError("Explicit creative request required")
    if r["field"] not in ("lyrics","style") or type(r["expected_revision"]) is not int or r["expected_revision"]<1:raise ValueError("Invalid revision or field")
    if any(type(r[k]) is not int for k in ("start","end")) or not 0<=r["start"]<=r["end"]<=50000:raise ValueError("Invalid selection")
    if not isinstance(r["selected"],str) or len(r["selected"])>3000 or r["field"]=="lyrics" and not r["selected"].strip():raise ValueError("Invalid selection")
    if not isinstance(r["goal"],str) or not 1<=len(r["goal"].strip())<=1000:raise ValueError("Invalid goal")
    return r

class MeteredEdit:
    def __init__(self,ledger,workspaces,policy,provider):
        if not isinstance(ledger,CreditLedger) or urlsplit(ledger.dsn).path not in ("/swe_credit_fixture","/swe_billing_staging"):
            raise ValueError("Dedicated sandbox credit database required")
        if not isinstance(workspaces,CustomerWorkspaces) or workspaces.owner_hash!=ledger.owner_hash or not isinstance(policy,EditPolicy):
            raise ValueError("Customer workspace or policy mismatch")
        if getattr(provider,"synthetic_fixture",False) is not True:raise ValueError("No commercial provider configured")
        self.ledger,self.workspaces,self.policy,self.provider=ledger,workspaces,policy,provider

    def initialize(self):
        import psycopg
        self.ledger.initialize()
        with psycopg.connect(self.ledger.dsn,connect_timeout=5) as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:metered-edit:v1',0))")
            c.execute(SCHEMA)
        dispatch_budget.initialize(self.ledger)

    def _lookup(self,p,op,fingerprint):
        with self.ledger._transaction(p) as (c,a):
            row=c.execute("""SELECT o.request_hash,o.units,coalesce(r.outcome,'reserved'),m.state,m.payload
                FROM swe_credit_operation o LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
                LEFT JOIN swe_metered_edit_result m USING(account_id,operation_id)
                WHERE o.account_id=%s AND o.operation_id=%s""",(a,op)).fetchone()
            if row is None:return None
            if row[0]!=fingerprint:raise ValueError("Operation identity conflict")
            if row[3]=="delivered" and row[2]=="committed":return row[4]
            if row[3]=="failed" and row[2]=="released":return row[4]
            if row[3]=="review" or row[2]=="reserved":return {"status":"review_or_pending","operation_id":op,"credits_reserved":row[1]}
            raise RuntimeError("Operation needs reconciliation")

    def _finish(self,p,op,state,payload,receipt):
        """One commit point: output + financial resolution, or neither."""
        from psycopg.types.json import Jsonb
        if state not in ("delivered","failed","review"):raise ValueError("Invalid outcome")
        if len(json.dumps(payload,ensure_ascii=False).encode())>32000:raise ValueError("Result exceeds storage budget")
        with self.ledger._transaction(p) as (c,a):
            if not c.execute("SELECT 1 FROM swe_credit_operation WHERE account_id=%s AND operation_id=%s",(a,op)).fetchone():raise RuntimeError("Reservation missing")
            if c.execute("SELECT 1 FROM swe_credit_resolution WHERE account_id=%s AND operation_id=%s",(a,op)).fetchone():raise RuntimeError("Reservation already resolved")
            c.execute("INSERT INTO swe_metered_edit_result(account_id,operation_id,state,payload,usage_receipt) VALUES(%s,%s,%s,%s,%s)",(a,op,state,Jsonb(payload),Jsonb(receipt)))
            if state!="review":
                c.execute("INSERT INTO swe_credit_resolution(account_id,operation_id,outcome,evidence_id) VALUES(%s,%s,%s,%s)",(a,op,"committed" if state=="delivered" else "released","edit:"+sha(payload)))
        return payload

    def execute(self,p,payload):
        r=validate_request(payload)
        op="edit:"+r["request_id"]
        fingerprint=sha({"contract":"edit-v1","request":r})
        previous=self._lookup(p,op,fingerprint)
        if previous is not None:return previous
        # Resolve and validate exact customer song/revision BEFORE reserving.
        args=[r[k] for k in ("run_id","expected_revision","field","start","end","selected")]
        # Never hold a DB transaction during the remote call.
        workspaces=self.workspaces
        class View:
            def get_run(self,run_id):
                with workspaces._locked_studio(p,write=False) as (studio,_):
                    return workspaces._require_run_exists(studio,run_id)
        view=View()
        snapshot(view,*args)
        reservation=self.ledger.reserve(p,op,fingerprint,self.policy.credit_cost)
        if not reservation.new:return self._lookup(p,op,fingerprint)
        captured={}
        calls=0
        provider=self.provider
        rate=self.policy.rate
        ledger,budget=self.ledger,self.policy.budget
        class Capture:
            def complete(self,model,system,context,*,max_tokens):
                nonlocal calls
                if calls or model!=rate.model or max_tokens!=768:raise RuntimeError("Dispatch contract violated")
                dispatch_budget.authorize(ledger,p,op,budget,rate,system,context,max_tokens)
                calls+=1
                try:
                    result,receipt=provider.complete(model,system,context,max_tokens=max_tokens)
                    captured.update(receipt)
                    return result,receipt
                except ProviderFailure as exc:
                    captured.update(exc.receipt)
                    raise
        # Use the existing validated assistant path, with explicit fixture config.
        try:
            result=suggest(view,*args,r["goal"],CONFIRM,provider_factory=Capture,
                           config={"enabled":True,"provider":"fixture","model":rate.model})
            state="delivered" if result.get("status")=="suggested" else "failed"
        except (ValueError,LookupError,PermissionError):
            result={};state="failed"
        except Exception:
            result={};state="review" if calls else "failed"
        if calls and (not captured or captured.get("state")=="transport_unknown"):
            state="review"
        # Record only bounded receipt metrics; never store raw provider output/context.
        receipt={k:captured.get(k) for k in ("provider","requested_model","actual_model","response_id","state","usage","elapsed_ms","attempts","input_sha256","output_sha256")}
        cost=estimate_attempt(receipt,{(rate.provider,rate.model):rate})
        receipt.update(estimated_cost_usd=str(cost) if cost is not None else None,rate_source=rate.source,dispatch_count=calls)
        if state=="delivered":
            # Customer never receives backstage knowledge IDs or provider internals.
            safe={k:result[k] for k in ("run_id","expected_revision","field","start","end","selected","replacement","rationale","draft_sha256")}
            safe.update(status="suggested",operation_id=op,credits_charged=reservation.units)
        elif state=="review":
            safe={"status":"review_or_pending","operation_id":op,"credits_reserved":reservation.units}
        else:
            safe={"status":"not_delivered","operation_id":op,"credits_charged":0}
        return self._finish(p,op,state,safe,receipt)
