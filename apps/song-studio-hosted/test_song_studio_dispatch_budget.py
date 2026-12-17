"""Synthetic budget envelope and actual PostgreSQL concurrency checks."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import test_song_studio_metered_edit as base
from song_studio_dispatch_budget import DispatchBudget,envelope,authorize,initialize
from song_studio_unit_economics import ModelRate
from song_studio_metered_edit import EditPolicy,MeteredEdit

class EnvelopeTests(unittest.TestCase):
    def test_explicit_rate_and_round_up(self):
        rate=ModelRate("fixture","test","1","3","synthetic")
        self.assertEqual(envelope(DispatchBudget(),rate),35072)
        self.assertEqual(envelope(DispatchBudget(),ModelRate("fixture","test",".000001","0","synthetic")),1)
        for kwargs in ({"account_usd":"0"},{"global_usd":".01"},{"max_input_bytes":True},{"max_output_tokens":769}):
            with self.assertRaises(ValueError):DispatchBudget(**kwargs)
        with self.assertRaises(ValueError):envelope(DispatchBudget(),ModelRate("other","test","1","3","synthetic"))

@unittest.skipUnless(base.DSN,"Disposable PostgreSQL fixture required")
class BudgetTests(unittest.TestCase):
    def setUp(self):
        base.MeteredEditTests.setUp(self)
        self.rate=self.policy.rate
        self.budget=DispatchBudget(account_usd=".036",global_usd=".072")
        self.service=MeteredEdit(self.ledger,self.ws,EditPolicy(self.rate,budget=self.budget),self.provider)
        self.service.initialize()
    def authorize(self,p,op,budget=None,context=None):
        return authorize(self.ledger,p,op,budget or self.budget,self.rate,"Test system",context or {"test":"input"},768)
    def reserve(self,p):
        op="edit:"+base.uid();self.ledger.reserve(p,op,base.digest(op),1);return op
    def test_failed_provider_cost_envelope_retained(self):
        self.ledger.grant(self.p,base.uid(),"purchased",5)
        self.provider.mode="provider_rejected"
        self.assertEqual(self.service.execute(self.p,self.req)["status"],"not_delivered")
        self.assertEqual(self.ledger.balance(self.p)["available"],5)
        self.provider.mode="success"
        req=dict(self.req,request_id=base.uid())
        self.assertEqual(self.service.execute(self.p,req)["status"],"not_delivered")
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.ledger.balance(self.p)["available"],5)
        with self.ledger._transaction(self.p) as (c,a):
            self.assertEqual(c.execute("SELECT count(*),sum(ceiling_microdollars) FROM swe_dispatch_budget_attempt WHERE account_id=%s",(a,)).fetchone(),(1,35072))
    def test_global_concurrent_accounts(self):
        # Global sum includes all prior test attempts: use current total plus
        # exactly two envelopes for this isolated batch, no deletion/reset.
        with self.ledger._transaction(self.p) as (c,a):
            total=c.execute("SELECT coalesce(sum(ceiling_microdollars),0) FROM swe_dispatch_budget_attempt").fetchone()[0]
        budget=DispatchBudget(account_usd=".036",global_usd=(Decimal(total)+72000)/1000000)
        pairs=[]
        for _ in range(6):
            p=base.principal();self.accounts.register(p);self.ledger.grant(p,base.uid(),"purchased",2)
            pairs.append((p,self.reserve(p)))
        def attempt(pair):
            try:self.authorize(*pair,budget=budget);return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(attempt,pairs))
        self.assertEqual(sum(results),2)
        with self.ledger._transaction(self.p) as (c,a):
            self.assertEqual(c.execute("SELECT sum(ceiling_microdollars) FROM swe_dispatch_budget_attempt").fetchone()[0],total+70144)
    def test_duplicate_resolved_hold_and_context(self):
        self.ledger.grant(self.p,base.uid(),"purchased",5)
        # Allow for earlier global attempts in shared disposable DB.
        budget=DispatchBudget(account_usd=".25",global_usd="5")
        op=self.reserve(self.p);self.authorize(self.p,op,budget=budget)
        with self.assertRaises(ValueError):self.authorize(self.p,op,budget=budget)
        other=self.reserve(self.p)
        with self.assertRaises(ValueError):self.authorize(self.p,other,budget=budget,context={"large":"x"*33000})
        self.ledger.resolve(self.p,other,"released","fixture")
        with self.assertRaises(ValueError):self.authorize(self.p,other,budget=budget)
        third=self.reserve(self.p);self.ledger.hold_account(self.p,"payment_review")
        with self.assertRaises(PermissionError):self.authorize(self.p,third,budget=budget)
if __name__=="__main__":unittest.main()
