"""Conservative durable spending envelopes for synthetic metered operations.

Lifetime staging allowances, not a live tariff or provider invoice. Failed and
ambiguous attempts retain their full envelope. No automatic reset or refund.
Production requires a verified token bound and commercial tariff.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING
import json
from song_studio_unit_economics import ModelRate, amount
from song_studio_credit_ledger import key

SCHEMA="""CREATE TABLE IF NOT EXISTS swe_dispatch_budget_attempt(
account_id text NOT NULL, operation_id text NOT NULL,
provider text NOT NULL, model text NOT NULL, rate_source text NOT NULL,
input_rate numeric NOT NULL, output_rate numeric NOT NULL,
input_bytes integer NOT NULL, input_token_bound integer NOT NULL,
output_token_bound integer NOT NULL, ceiling_microdollars bigint NOT NULL CHECK(ceiling_microdollars>0),
created_at timestamptz NOT NULL DEFAULT now(),
PRIMARY KEY(account_id,operation_id),
FOREIGN KEY(account_id,operation_id) REFERENCES swe_credit_operation(account_id,operation_id))"""

@dataclass(frozen=True)
class DispatchBudget:
    # Explicit synthetic fixture allowances; not a commercial pricing decision.
    account_usd:Decimal=Decimal("0.25")
    global_usd:Decimal=Decimal("5")
    max_input_bytes:int=32768
    max_input_tokens:int=32768
    max_output_tokens:int=768
    def __post_init__(self):
        for k in ("account_usd","global_usd"):
            n=amount(getattr(self,k))
            if not Decimal("0.000001")<=n<=Decimal("1000000"):
                raise ValueError("Invalid staging allowance")
            object.__setattr__(self,k,n)
        if self.account_usd>self.global_usd:raise ValueError("Account allowance exceeds global")
        for k in ("max_input_bytes","max_input_tokens","max_output_tokens"):
            n=getattr(self,k)
            if type(n) is not int or not 1<=n<=1000000:raise ValueError("Invalid request bound")
        if self.max_output_tokens!=768:raise ValueError("Unexpected editor output bound")

def envelope(budget,rate):
    if not isinstance(budget,DispatchBudget) or not isinstance(rate,ModelRate) or rate.provider!="fixture":
        raise ValueError("Synthetic tariff and budget required")
    # Dollars per million tokens * tokens = microdollars. Round upward.
    result=(rate.input_per_million*budget.max_input_tokens+
            rate.output_per_million*budget.max_output_tokens).to_integral_value(rounding=ROUND_CEILING)
    if not 0<result<=10**12:raise ValueError("Unusable dispatch tariff")
    return int(result)

def initialize(ledger):
    import psycopg
    with psycopg.connect(ledger.dsn,connect_timeout=5) as c:
        c.execute("SET LOCAL statement_timeout='10s'")
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:dispatch-budget-schema:v1',0))")
        c.execute(SCHEMA)

def authorize(ledger,p,operation_id,budget,rate,system,context,max_tokens):
    """Commit the worst-case allowance BEFORE dispatch. Never redispatch a key."""
    key(operation_id)
    ceiling=envelope(budget,rate)
    if type(max_tokens) is not int or max_tokens!=budget.max_output_tokens:
        raise ValueError("Output bound mismatch")
    payload=json.dumps({"system":system,"context":context},ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(payload)>budget.max_input_bytes:raise ValueError("Input context exceeds staging budget")
    with ledger._transaction(p) as (c,a):
        # Account lock precedes shared budget lock. All writers use this order.
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:dispatch-budget-global:v1',0))")
        if c.execute("SELECT 1 FROM swe_credit_account_hold WHERE account_id=%s",(a,)).fetchone():
            raise PermissionError("Payment review required")
        if not c.execute("""SELECT 1 FROM swe_credit_operation o
            LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
            WHERE o.account_id=%s AND o.operation_id=%s AND r.operation_id IS NULL""",(a,operation_id)).fetchone():
            raise ValueError("Unresolved reservation required")
        if c.execute("SELECT 1 FROM swe_dispatch_budget_attempt WHERE account_id=%s AND operation_id=%s",(a,operation_id)).fetchone():
            raise ValueError("Attempt already authorized")
        # Lifetime budget; never drop unknown or failed attempts from the sum.
        account_total,global_total=c.execute("""SELECT coalesce(sum(ceiling_microdollars) FILTER(WHERE account_id=%s),0),
            coalesce(sum(ceiling_microdollars),0) FROM swe_dispatch_budget_attempt""",(a,)).fetchone()
        if account_total+ceiling>budget.account_usd*1000000 or global_total+ceiling>budget.global_usd*1000000:
            raise ValueError("Staging inference allowance exhausted")
        c.execute("""INSERT INTO swe_dispatch_budget_attempt(account_id,operation_id,provider,model,rate_source,input_rate,output_rate,input_bytes,input_token_bound,output_token_bound,ceiling_microdollars)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (a,operation_id,rate.provider,rate.model,rate.source,rate.input_per_million,rate.output_per_million,len(payload),budget.max_input_tokens,max_tokens,ceiling))
    return ceiling
