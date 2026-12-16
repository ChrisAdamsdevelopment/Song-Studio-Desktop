"""Durable sandbox billing bindings and event inbox. Separate from owner storage."""
from contextlib import contextmanager
from dataclasses import dataclass
from song_studio_credit_ledger import CreditLedger
from song_studio_customer_policy import Principal,ID
from song_studio_stripe_credits import PaymentReview
import hashlib,json

SCHEMA=(
"""CREATE TABLE IF NOT EXISTS swe_billing_customer (
account_id text PRIMARY KEY REFERENCES song_studio_customer_account(account_id),
stripe_customer text UNIQUE, subscription text UNIQUE,
trial_used boolean NOT NULL DEFAULT false, started_at timestamptz NOT NULL DEFAULT now(),
hold_reason text, customer_attempt_at timestamptz)""",
"ALTER TABLE swe_billing_customer ADD COLUMN IF NOT EXISTS customer_attempt_at timestamptz",
"""CREATE TABLE IF NOT EXISTS swe_billing_checkout (
account_id text NOT NULL REFERENCES swe_billing_customer(account_id),
request_id text NOT NULL, kind text NOT NULL CHECK(kind IN ('monthly','purchased')),
price_id text NOT NULL, price_cents int NOT NULL, credits int NOT NULL,
trial_eligible boolean NOT NULL, trial_credits int NOT NULL,
session_id text UNIQUE, subscription text UNIQUE, payment_intent text UNIQUE,
state text NOT NULL DEFAULT 'creating' CHECK(state IN ('creating','open','complete','expired')),
created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(account_id,request_id))""",
"""CREATE UNIQUE INDEX IF NOT EXISTS swe_one_pending_checkout ON swe_billing_checkout(account_id) WHERE state IN ('creating','open')""",
"""CREATE TABLE IF NOT EXISTS swe_billing_event (
event_id text PRIMARY KEY, kind text NOT NULL, object_id text NOT NULL,
first_body_hash text NOT NULL, state text NOT NULL DEFAULT 'pending',
attempts integer NOT NULL DEFAULT 0, result jsonb, received_at timestamptz NOT NULL DEFAULT now())""",
"""CREATE TABLE IF NOT EXISTS swe_billing_payment (
payment_intent text PRIMARY KEY, account_id text NOT NULL REFERENCES swe_billing_customer(account_id),
grant_id text UNIQUE NOT NULL, source_id text NOT NULL, state text NOT NULL DEFAULT 'verified')""",
)

class BillingStore:
    def __init__(self,dsn,owner_hash):
        self.dsn=dsn;self.owner_hash=owner_hash
        self.ledger=CreditLedger(dsn,owner_hash)
    @contextmanager
    def connection(self):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(self.dsn,connect_timeout=5,autocommit=True,row_factory=dict_row) as c:
            c.execute("SET statement_timeout='12s'")
            yield c
    def initialize(self):
        # Registration schema is already created by CustomerAccounts.register.
        self.ledger.initialize()
        with self.connection() as c,c.transaction():
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:sandbox-billing-schema:v1',0))")
            for sql in SCHEMA:c.execute(sql)
    @contextmanager
    def lock(self,namespace,value):
        """Session lock spans remote calls, but never holds a DB row transaction."""
        with self.connection() as c:
            c.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))",("swe:"+namespace+":"+value,))
            yield c
    def check(self,c,p):
        if not isinstance(p,Principal) or any(not isinstance(x,str) or not ID.fullmatch(x) or x==self.owner_hash for x in (p.account_id,p.workspace_key)):
            raise PermissionError("Account unavailable")
        r=c.execute("SELECT workspace_key FROM song_studio_customer_account WHERE account_id=%s",(p.account_id,)).fetchone()
        if not r or r["workspace_key"]!=p.workspace_key:raise PermissionError("Account unavailable")
    def customer(self,c,p):
        self.check(c,p)
        c.execute("INSERT INTO swe_billing_customer(account_id) VALUES(%s) ON CONFLICT DO NOTHING",(p.account_id,))
        return c.execute("SELECT b.*,h.reason AS ledger_hold,extract(epoch FROM b.started_at)::bigint AS started_epoch FROM swe_billing_customer b LEFT JOIN swe_credit_account_hold h USING(account_id) WHERE b.account_id=%s",(p.account_id,)).fetchone()
    def principal(self,c,customer):
        row=c.execute("SELECT a.account_id,a.workspace_key FROM song_studio_customer_account a JOIN swe_billing_customer b USING(account_id) WHERE b.stripe_customer=%s",(customer,)).fetchone()
        if row is None:raise PaymentReview("Unbound Stripe customer")
        p=Principal(row["account_id"],row["workspace_key"]);self.check(c,p);return p
    def pending(self,c,p):
        return c.execute("SELECT *,extract(epoch FROM created_at)::bigint AS started_epoch FROM swe_billing_checkout WHERE account_id=%s AND state IN ('creating','open')",(p.account_id,)).fetchone()
    def checkout(self,c,session_id):
        row=c.execute("SELECT * FROM swe_billing_checkout WHERE session_id=%s",(session_id,)).fetchone()
        if not row:raise PaymentReview("Checkout not durably bound")
        return row
    def record_event(self,c,e,raw):
        ident=(e["type"],e["data"]["object"]["id"])
        c.execute("INSERT INTO swe_billing_event(event_id,kind,object_id,first_body_hash) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(e["id"],*ident,hashlib.sha256(raw).hexdigest()))
        row=c.execute("SELECT * FROM swe_billing_event WHERE event_id=%s",(e["id"],)).fetchone()
        if (row["kind"],row["object_id"])!=ident:raise PaymentReview("Event identity conflict")
        return row
    def event_result(self,c,event_id,state,result):
        c.execute("UPDATE swe_billing_event SET state=%s,attempts=attempts+1,result=%s::jsonb WHERE event_id=%s",(state,json.dumps(result),event_id))
    def payment(self,c,p,pi,grant,source):
        c.execute("INSERT INTO swe_billing_payment(payment_intent,account_id,grant_id,source_id) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",(pi,p.account_id,grant,source))
        row=c.execute("SELECT account_id,grant_id,source_id FROM swe_billing_payment WHERE payment_intent=%s",(pi,)).fetchone()
        if row!={"account_id":p.account_id,"grant_id":grant,"source_id":source}:raise PaymentReview("Payment identity conflict")
    def hold(self,c,p,reason):
        self.ledger.hold_account(p,reason)
        c.execute("UPDATE swe_billing_customer SET hold_reason=%s WHERE account_id=%s",(reason,p.account_id))
