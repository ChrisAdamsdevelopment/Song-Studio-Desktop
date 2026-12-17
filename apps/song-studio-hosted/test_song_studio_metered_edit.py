"""Credit-controlled suggestions against real disposable PostgreSQL and customer songs."""
import hashlib,os,tempfile,unittest,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from song_studio import sha
from song_studio_customer_policy import Principal
from song_studio_customer_accounts import CustomerAccounts
from song_studio_customer_workspace import CustomerWorkspaces,_derive_expected_workspace_key
from song_studio_credit_ledger import CreditLedger
from song_studio_metered_edit import MeteredEdit,EditPolicy
from song_studio_unit_economics import ModelRate
from song_studio_provider import ProviderFailure

DSN=os.environ.get("SWE_CREDIT_TEST_DSN","")
def uid():return uuid.uuid4().hex
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def principal():
    a=digest(uid());return Principal(a,_derive_expected_workspace_key(a))
class Fixture:
    synthetic_fixture=True
    def __init__(self,mode="success"):self.calls=0;self.mode=mode
    def complete(self,model,system,context,*,max_tokens):
        self.calls+=1
        receipt=dict(provider="fixture",requested_model=model,actual_model=model,response_id=uid(),state="received",finish_reason="stop",usage={"prompt_tokens":1000,"completion_tokens":100,"total_tokens":1100},attempts=1)
        if self.mode in ("transport_unknown","provider_rejected"):
            receipt["state"]=self.mode
            raise ProviderFailure(self.mode,receipt)
        result={"replacement":"I followed the midnight train","rationale":"More concrete imagery.","method_ids":[context["methods"][0]["id"]]}
        if self.mode=="invalid":result["method_ids"]=["not-available"]
        receipt["output_sha256"]=sha(result)
        return result,receipt

@unittest.skipUnless(DSN,"Disposable PostgreSQL fixture required")
class MeteredEditTests(unittest.TestCase):
    def setUp(self):
        u=urlsplit(DSN)
        if u.hostname!="127.0.0.1" or u.path!="/swe_credit_fixture":raise RuntimeError("Refuse non-fixture database")
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.owner=digest("owner");self.p=principal()
        self.accounts=CustomerAccounts(DSN,self.owner);self.accounts.register(self.p)
        self.ledger=CreditLedger(DSN,self.owner)
        self.ws=CustomerWorkspaces(Path(self.tmp.name)/"customer.sqlite",self.owner)
        self.ws.initialize()
        self.provider=Fixture()
        self.policy=EditPolicy(ModelRate("fixture","edit-test","1","3","synthetic test rate"))
        self.service=MeteredEdit(self.ledger,self.ws,self.policy,self.provider);self.service.initialize()
        self.run=self.ws.create_song(self.p,uid(),"Test song","A song about leaving home")["run_id"]
        self.line="I walked into the rain"
        self.ws.save_working_copy(self.p,self.run,request_id=uid(),expected_revision=1,title="Test song",lyrics="[Verse]\n"+self.line,style="Dark trap")
        self.req=dict(request_id=uid(),run_id=self.run,expected_revision=2,field="lyrics",start=8,end=8+len(self.line),selected=self.line,goal="Make the imagery more concrete",confirmed=True)
    def grant(self,n=5):self.ledger.grant(self.p,uid(),"purchased",n)
    def test_success_replay_and_cost(self):
        self.grant()
        a=self.service.execute(self.p,self.req)
        self.assertEqual(a["status"],"suggested");self.assertEqual(a["credits_charged"],1)
        self.assertEqual(self.ledger.balance(self.p)["available"],4)
        self.assertEqual(self.ws.get_customer_run(self.p,self.run)["working_copy"]["lyrics"],"[Verse]\n"+self.line)
        self.assertNotIn("method_ids",a)
        service=MeteredEdit(self.ledger,self.ws,self.policy,self.provider)
        self.assertEqual(service.execute(self.p,self.req),a);self.assertEqual(self.provider.calls,1)
        with self.ledger._transaction(self.p) as (c,acct):
            row=c.execute("SELECT usage_receipt FROM swe_metered_edit_result WHERE account_id=%s",(acct,)).fetchone()[0]
        self.assertEqual(row["estimated_cost_usd"],"0.0013")
        with self.assertRaises(ValueError):service.execute(self.p,dict(self.req,goal="Different request"))
    def test_failure_and_invalid_output_release(self):
        self.grant()
        for mode in ("provider_rejected","invalid"):
            self.provider.mode=mode
            req=dict(self.req,request_id=uid())
            a=self.service.execute(self.p,req)
            self.assertEqual(a["status"],"not_delivered")
            self.assertEqual(self.service.execute(self.p,req),a)
            self.assertEqual(self.ledger.balance(self.p)["available"],5)
        self.assertEqual(self.provider.calls,2)
    def test_unknown_held_no_redispatch(self):
        self.grant();self.provider.mode="transport_unknown"
        a=self.service.execute(self.p,self.req)
        self.assertEqual(a["status"],"review_or_pending")
        self.assertEqual(self.service.execute(self.p,self.req),a)
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],1)
    def test_preflight_insufficient_stale_cross_account(self):
        with self.assertRaises(ValueError):self.service.execute(self.p,self.req)
        self.grant()
        with self.assertRaises(ValueError):self.service.execute(self.p,dict(self.req,expected_revision=1))
        other=principal();self.accounts.register(other);self.ledger.grant(other,uid(),"purchased",5)
        with self.assertRaises((LookupError,ValueError)):self.service.execute(other,self.req)
        self.assertEqual(self.provider.calls,0);self.assertEqual(self.ledger.balance(other)["available"],5)
        self.ledger.hold_account(self.p,"payment_review")
        with self.assertRaises(PermissionError):self.service.execute(self.p,self.req)
        self.assertEqual(self.ledger.balance(self.p)["available"],5)
    def test_concurrent_same_request(self):
        self.grant()
        with ThreadPoolExecutor(max_workers=4) as ex:results=list(ex.map(lambda _:self.service.execute(self.p,self.req),range(4)))
        self.assertTrue(any(r["status"]=="suggested" for r in results))
        self.assertEqual(self.provider.calls,1);self.assertEqual(self.ledger.balance(self.p)["available"],4)
    def test_atomic_failure_and_no_retry_dispatch(self):
        from unittest.mock import patch
        self.grant()
        with patch.object(self.service,"_finish",side_effect=RuntimeError("synthetic persistence interruption")):
            with self.assertRaises(RuntimeError):self.service.execute(self.p,self.req)
        self.assertEqual(self.service.execute(self.p,self.req)["status"],"review_or_pending")
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],1)
        with self.ledger._transaction(self.p) as (c,a):
            self.assertIsNone(c.execute("SELECT 1 FROM swe_metered_edit_result WHERE account_id=%s",(a,)).fetchone())
            self.assertIsNone(c.execute("SELECT 1 FROM swe_credit_resolution WHERE account_id=%s",(a,)).fetchone())
    def test_database_rollback_after_both_inserts(self):
        from contextlib import contextmanager
        from unittest.mock import patch
        self.grant()
        # Interrupt the real database transaction after its statements execute.
        original=self.ledger._transaction
        @contextmanager
        def interrupted(p):
            with original(p) as (c,a):
                yield c,a
                raise RuntimeError("Synthetic failure before database commit")
        original_finish=self.service._finish
        def fail_finish(*args):
            with patch.object(self.ledger,"_transaction",interrupted):
                return original_finish(*args)
        with patch.object(self.service,"_finish",side_effect=fail_finish):
            with self.assertRaises(RuntimeError):self.service.execute(self.p,self.req)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],1)
        with original(self.p) as (c,a):
            self.assertIsNone(c.execute("SELECT 1 FROM swe_metered_edit_result WHERE account_id=%s",(a,)).fetchone())
            self.assertIsNone(c.execute("SELECT 1 FROM swe_credit_resolution WHERE account_id=%s",(a,)).fetchone())
        self.assertEqual(self.service.execute(self.p,self.req)["status"],"review_or_pending")
        self.assertEqual(self.provider.calls,1)
if __name__=="__main__":unittest.main()
