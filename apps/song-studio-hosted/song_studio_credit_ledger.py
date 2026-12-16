"""Internal PostgreSQL credit ledger; not a public route or payment verifier.

Caller must supply an authenticated Principal and verified server-side grants.
Reservations return new=True only to the first caller. An ambiguous provider
outcome stays reserved until reconciled; never automatically redispatch it.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import re
from song_studio_customer_policy import Principal,ID

KINDS=("trial","monthly","purchased")
KEY=re.compile(r"^[A-Za-z0-9_.:-]{1,180}$")
MAX_UNITS=100000
SCHEMA=(
"""CREATE TABLE IF NOT EXISTS swe_credit_account_hold(
account_id text PRIMARY KEY REFERENCES song_studio_customer_account(account_id),
reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""",
"""CREATE TABLE IF NOT EXISTS swe_credit_grant(
grant_id text PRIMARY KEY, account_id text NOT NULL REFERENCES song_studio_customer_account(account_id),
kind text NOT NULL CHECK(kind IN ('trial','monthly','purchased')),
units integer NOT NULL CHECK(units BETWEEN 1 AND 100000),
expires_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
CHECK((kind='purchased')=(expires_at IS NULL)), UNIQUE(account_id,grant_id))""",
"""CREATE TABLE IF NOT EXISTS swe_credit_operation(
account_id text NOT NULL REFERENCES song_studio_customer_account(account_id),
operation_id text NOT NULL, request_hash text NOT NULL, units integer NOT NULL CHECK(units BETWEEN 1 AND 100000),
created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(account_id,operation_id))""",
"""CREATE TABLE IF NOT EXISTS swe_credit_allocation(
account_id text NOT NULL, operation_id text NOT NULL, grant_id text NOT NULL,
units integer NOT NULL CHECK(units>0), PRIMARY KEY(account_id,operation_id,grant_id),
FOREIGN KEY(account_id,operation_id) REFERENCES swe_credit_operation(account_id,operation_id),
FOREIGN KEY(account_id,grant_id) REFERENCES swe_credit_grant(account_id,grant_id))""",
"""CREATE TABLE IF NOT EXISTS swe_credit_resolution(
account_id text NOT NULL, operation_id text NOT NULL,
outcome text NOT NULL CHECK(outcome IN ('committed','released')), evidence_id text NOT NULL,
created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(account_id,operation_id),
FOREIGN KEY(account_id,operation_id) REFERENCES swe_credit_operation(account_id,operation_id))""",
"""CREATE TABLE IF NOT EXISTS swe_credit_reversal(
account_id text NOT NULL, grant_id text PRIMARY KEY, evidence_id text UNIQUE NOT NULL,
created_at timestamptz NOT NULL DEFAULT now(),
FOREIGN KEY(account_id,grant_id) REFERENCES swe_credit_grant(account_id,grant_id))""",
"""CREATE INDEX IF NOT EXISTS swe_credit_grant_account_idx ON swe_credit_grant(account_id,expires_at)""",
"""CREATE INDEX IF NOT EXISTS swe_credit_allocation_grant_idx ON swe_credit_allocation(grant_id)""",
)

def key(v):
    if not isinstance(v,str) or not KEY.fullmatch(v):raise ValueError("Invalid ledger key")
    return v

def units(v):
    if type(v) is not int or not 1<=v<=MAX_UNITS:raise ValueError("Invalid credit amount")
    return v

@dataclass(frozen=True)
class Reservation:
    operation_id:str
    units:int
    state:str
    new:bool

class CreditLedger:
    def __init__(self,dsn,owner_hash):
        if not dsn or not isinstance(owner_hash,str) or not ID.fullmatch(owner_hash):
            raise ValueError("Ledger configuration unavailable")
        self.dsn,self.owner_hash=dsn,owner_hash

    def initialize(self):
        """Explicit migration step after the existing customer account schema."""
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as c:
            c.execute("SET LOCAL statement_timeout = '10s'")
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended('songwriterengine:credit-schema:v1',0))")
            for stmt in SCHEMA:c.execute(stmt)

    @contextmanager
    def _transaction(self,p):
        if not isinstance(p,Principal) or any(not isinstance(v,str) or not ID.fullmatch(v) or v==self.owner_hash for v in (p.account_id,p.workspace_key)):
            raise PermissionError("Credit account unavailable")
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as c:
            c.execute("SET LOCAL statement_timeout = '10s'")
            row=c.execute("SELECT workspace_key FROM song_studio_customer_account WHERE account_id=%s FOR UPDATE",(p.account_id,)).fetchone()
            if row!=(p.workspace_key,):raise PermissionError("Credit account unavailable")
            yield c,p.account_id

    def grant(self,p,grant_id,kind,quantity,expires_at=None):
        """Internal only. grant_id must be canonical verified purchase/period ID.
        Expirations are UTC epoch seconds; paid grants do not expire."""
        key(grant_id);units(quantity)
        if kind not in KINDS or (kind=="purchased" and expires_at is not None) or (kind!="purchased" and (type(expires_at) is not int or not 0<expires_at<4102444800)):
            raise ValueError("Invalid credit grant")
        with self._transaction(p) as (c,a):
            old=c.execute("SELECT account_id,kind,units,extract(epoch FROM expires_at)::bigint FROM swe_credit_grant WHERE grant_id=%s",(grant_id,)).fetchone()
            if old is not None:
                if old!=(a,kind,quantity,expires_at):raise ValueError("Grant identity conflict")
                return False
            if kind=="trial" and c.execute("SELECT 1 FROM swe_credit_grant WHERE account_id=%s AND kind='trial'",(a,)).fetchone():
                raise ValueError("Trial credits already granted")
            if expires_at is not None and not c.execute("SELECT to_timestamp(%s)>statement_timestamp()",(expires_at,)).fetchone()[0]:
                raise ValueError("Credit grant expired")
            row=c.execute("INSERT INTO swe_credit_grant(grant_id,account_id,kind,units,expires_at) VALUES(%s,%s,%s,%s,to_timestamp(%s)) ON CONFLICT(grant_id) DO NOTHING RETURNING grant_id",(grant_id,a,kind,quantity,expires_at)).fetchone()
            if row is None:raise ValueError("Grant identity conflict")
            return True

    @staticmethod
    def _available(c,a):
        return c.execute("""SELECT g.grant_id,g.kind,g.units-coalesce((
            SELECT sum(al.units) FROM swe_credit_allocation al
            LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
            WHERE al.grant_id=g.grant_id AND coalesce(r.outcome,'reserved')<>'released'),0) AS remaining
            FROM swe_credit_grant g LEFT JOIN swe_credit_reversal rev ON rev.grant_id=g.grant_id
            WHERE g.account_id=%s AND rev.grant_id IS NULL AND (g.expires_at IS NULL OR g.expires_at>statement_timestamp())
            ORDER BY g.expires_at ASC NULLS LAST,g.created_at,g.grant_id""",(a,)).fetchall()

    def balance(self,p):
        with self._transaction(p) as (c,a):
            by_kind={k:0 for k in KINDS}
            for _,kind,remaining in self._available(c,a):
                if remaining<0:raise RuntimeError("Ledger integrity error")
                by_kind[kind]+=remaining
            held=c.execute("""SELECT coalesce(sum(o.units),0) FROM swe_credit_operation o
                LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
                WHERE o.account_id=%s AND r.operation_id IS NULL""",(a,)).fetchone()[0]
            return {"available":sum(by_kind.values()),"by_kind":by_kind,"reserved":held}

    def reserve(self,p,operation_id,request_hash,quantity):
        key(operation_id);units(quantity)
        if not isinstance(request_hash,str) or not ID.fullmatch(request_hash):raise ValueError("Invalid request hash")
        with self._transaction(p) as (c,a):
            old=c.execute("""SELECT o.request_hash,o.units,coalesce(r.outcome,'reserved')
                FROM swe_credit_operation o LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
                WHERE o.account_id=%s AND o.operation_id=%s""",(a,operation_id)).fetchone()
            if old:
                if old[:2]!=(request_hash,quantity):raise ValueError("Operation identity conflict")
                return Reservation(operation_id,quantity,old[2],False)
            if c.execute("SELECT 1 FROM swe_credit_account_hold WHERE account_id=%s",(a,)).fetchone():raise PermissionError("Account payment review required")
            available=self._available(c,a)
            if any(n<0 for _,_,n in available):raise RuntimeError("Ledger integrity error")
            if sum(n for _,_,n in available)<quantity:raise ValueError("Insufficient credits")
            c.execute("INSERT INTO swe_credit_operation(account_id,operation_id,request_hash,units) VALUES(%s,%s,%s,%s)",(a,operation_id,request_hash,quantity))
            need=quantity
            for g,_,n in available:
                take=min(need,n)
                if take:c.execute("INSERT INTO swe_credit_allocation(account_id,operation_id,grant_id,units) VALUES(%s,%s,%s,%s)",(a,operation_id,g,take))
                need-=take
                if not need:break
            if need:raise RuntimeError("Allocation incomplete")
            return Reservation(operation_id,quantity,"reserved",True)

    def resolve(self,p,operation_id,outcome,evidence_id):
        """Internal only: commit on durable delivery; release on confirmed failure.
        A timeout with unknown outcome is not confirmed failure."""
        key(operation_id);key(evidence_id)
        if outcome not in ("committed","released"):raise ValueError("Invalid outcome")
        with self._transaction(p) as (c,a):
            if not c.execute("SELECT 1 FROM swe_credit_operation WHERE account_id=%s AND operation_id=%s",(a,operation_id)).fetchone():
                raise ValueError("Reservation unavailable")
            old=c.execute("SELECT outcome,evidence_id FROM swe_credit_resolution WHERE account_id=%s AND operation_id=%s",(a,operation_id)).fetchone()
            if old:
                if old!=(outcome,evidence_id):raise ValueError("Resolution conflict")
                return False
            c.execute("INSERT INTO swe_credit_resolution(account_id,operation_id,outcome,evidence_id) VALUES(%s,%s,%s,%s)",(a,operation_id,outcome,evidence_id))
            return True

    def hold_account(self,p,reason):
        key(reason)
        with self._transaction(p) as (c,a):
            c.execute("INSERT INTO swe_credit_account_hold(account_id,reason) VALUES(%s,%s) ON CONFLICT(account_id) DO NOTHING",(a,reason))

    def reverse_unused_grant(self,p,grant_id,evidence_id):
        """Full unused-grant refund only. Spent or held grants need manual
        reconciliation; do not silently create a negative customer balance."""
        key(grant_id);key(evidence_id)
        with self._transaction(p) as (c,a):
            row=c.execute("SELECT kind FROM swe_credit_grant WHERE account_id=%s AND grant_id=%s",(a,grant_id)).fetchone()
            if row!=("purchased",):raise ValueError("Purchased grant unavailable")
            old=c.execute("SELECT evidence_id FROM swe_credit_reversal WHERE account_id=%s AND grant_id=%s",(a,grant_id)).fetchone()
            if old:
                if old!=(evidence_id,):raise ValueError("Reversal conflict")
                return False
            held_or_spent=c.execute("""SELECT 1 FROM swe_credit_allocation al
                LEFT JOIN swe_credit_resolution r USING(account_id,operation_id)
                WHERE al.account_id=%s AND al.grant_id=%s AND coalesce(r.outcome,'reserved')<>'released' LIMIT 1""",(a,grant_id)).fetchone()
            if held_or_spent:raise ValueError("Used or reserved grant requires reconciliation")
            c.execute("INSERT INTO swe_credit_reversal(account_id,grant_id,evidence_id) VALUES(%s,%s,%s)",(a,grant_id,evidence_id))
            return True
