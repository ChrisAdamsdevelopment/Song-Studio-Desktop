"""Separate customer identity persistence. No owner workspace or billing access."""
from dataclasses import dataclass
from song_studio_customer_policy import ID,Principal

@dataclass(frozen=True)
class RegisteredAccount:
    account_id:str
    workspace_key:str
    created:bool

class CustomerAccounts:
    def __init__(self,dsn,owner_hash):
        if not dsn or not ID.fullmatch(owner_hash):raise ValueError("Account storage unavailable")
        self.dsn=dsn
        self.owner_hash=owner_hash

    @staticmethod
    def _ensure_schema(c):
        # Serialize first-time schema initialization across distinct customers.
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('songwriterengine:customer-accounts-schema:v1',0))")
        c.execute("""CREATE TABLE IF NOT EXISTS song_studio_customer_account (
            account_id text PRIMARY KEY CHECK(account_id ~ '^[a-f0-9]{64}$'),
            workspace_key text UNIQUE NOT NULL CHECK(workspace_key ~ '^[a-f0-9]{64}$'),
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    def initialize(self):
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as c:
            c.execute("SET LOCAL statement_timeout = '10s'")
            self._ensure_schema(c)

    def register(self,principal):
        if not isinstance(principal,Principal) or not ID.fullmatch(principal.account_id) or not ID.fullmatch(principal.workspace_key) or self.owner_hash in (principal.account_id,principal.workspace_key):
            raise PermissionError("Account unavailable")
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as c:
            c.execute("SET LOCAL statement_timeout = '10s'")
            self._ensure_schema(c)
            # A workspace is not imported from the owner. Account registration only.
            inserted=c.execute("INSERT INTO song_studio_customer_account(account_id,workspace_key) VALUES(%s,%s) ON CONFLICT(account_id) DO NOTHING RETURNING account_id",(principal.account_id,principal.workspace_key)).fetchone()
            row=c.execute("SELECT account_id,workspace_key FROM song_studio_customer_account WHERE account_id=%s",(principal.account_id,)).fetchone()
            if row!=(principal.account_id,principal.workspace_key):
                raise PermissionError("Account binding unavailable")
            return RegisteredAccount(row[0],row[1],inserted is not None)
