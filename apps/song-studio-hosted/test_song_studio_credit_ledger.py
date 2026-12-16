"""Integration tests require a disposable localhost PostgreSQL database.

No automatic production configuration; invoke the isolated journal runner.
"""
import os,time,uuid,hashlib,unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from song_studio_customer_policy import Principal
from song_studio_customer_accounts import CustomerAccounts
from song_studio_credit_ledger import CreditLedger

DSN=os.environ.get("SWE_CREDIT_TEST_DSN","")
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def uid():return uuid.uuid4().hex
@unittest.skipUnless(DSN,"Disposable PostgreSQL fixture required")
class LedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        u=urlsplit(DSN)
        if u.hostname!="127.0.0.1" or u.path!="/swe_credit_fixture":
            raise RuntimeError("Refuse non-fixture database")
        cls.owner=digest("fixture-owner")
        cls.accounts=CustomerAccounts(DSN,cls.owner)
        cls.ledger=CreditLedger(DSN,cls.owner)
    def setUp(self):
        self.p=Principal(digest(uid()),digest(uid()))
        self.accounts.register(self.p)
        self.ledger.initialize()
        self.h=digest("operation payload")
    def grant(self,n=10,kind="purchased",end=None):
        g=uid();self.assertTrue(self.ledger.grant(self.p,g,kind,n,end));return g
    def reserve(self,n=1,op=None):
        return self.ledger.reserve(self.p,op or uid(),self.h,n)
    def test_lifecycle_and_retry(self):
        self.grant()
        a=self.reserve(3)
        self.assertTrue(a.new)
        self.assertFalse(self.reserve(3,a.operation_id).new)
        self.assertEqual(self.ledger.balance(self.p)["available"],7)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],3)
        self.assertTrue(self.ledger.resolve(self.p,a.operation_id,"committed","delivery1"))
        self.assertFalse(self.ledger.resolve(self.p,a.operation_id,"committed","delivery1"))
        self.assertEqual(self.reserve(3,a.operation_id).state,"committed")
        with self.assertRaises(ValueError):self.ledger.resolve(self.p,a.operation_id,"released","failure1")
        b=self.reserve(2)
        self.ledger.resolve(self.p,b.operation_id,"released","failure2")
        self.assertEqual(self.ledger.balance(self.p)["available"],7)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],0)
    def test_grants_and_trial(self):
        g=self.grant(5)
        self.assertFalse(self.ledger.grant(self.p,g,"purchased",5))
        with self.assertRaises(ValueError):self.ledger.grant(self.p,g,"purchased",6)
        t=int(time.time())+600
        self.grant(2,"trial",t)
        with self.assertRaises(ValueError):self.grant(2,"trial",t)
        self.grant(3,"monthly",t+600)
        self.reserve(4)
        self.assertEqual(self.ledger.balance(self.p)["by_kind"],{"trial":0,"monthly":1,"purchased":5})
    def test_concurrent_reservations_no_overspend(self):
        self.grant(5)
        def try_one(i):
            try:return self.reserve(1).new
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=12) as ex: successes=list(ex.map(try_one,range(16)))
        self.assertEqual(sum(successes),5)
        self.assertEqual(self.ledger.balance(self.p)["available"],0)
        self.assertEqual(self.ledger.balance(self.p)["reserved"],5)
    def test_concurrent_same_request(self):
        self.grant(4);op=uid()
        with ThreadPoolExecutor(max_workers=8) as ex: results=list(ex.map(lambda _:self.reserve(2,op),range(8)))
        self.assertEqual(sum(x.new for x in results),1)
        self.assertEqual(self.ledger.balance(self.p)["available"],2)
        with self.assertRaises(ValueError):self.reserve(3,op)
        with self.assertRaises(ValueError):self.ledger.reserve(self.p,op,digest("changed"),2)
    def test_account_isolation(self):
        g=self.grant();a=self.reserve()
        other=Principal(digest(uid()),digest(uid()));self.accounts.register(other)
        self.assertEqual(self.ledger.balance(other)["available"],0)
        with self.assertRaises(ValueError):self.ledger.grant(other,g,"purchased",10)
        with self.assertRaises(ValueError):self.ledger.resolve(other,a.operation_id,"released","foreign")
        for p in (Principal(self.p.account_id,other.workspace_key),Principal(self.owner,self.p.workspace_key),Principal(digest(uid()),digest(uid()))):
            with self.assertRaises(PermissionError):self.ledger.balance(p)
    def test_unused_refund_and_refuse_used(self):
        g=self.grant(3)
        self.assertTrue(self.ledger.reverse_unused_grant(self.p,g,uid()))
        self.assertEqual(self.ledger.balance(self.p)["available"],0)
        h=self.grant(4);op=self.reserve(1)
        with self.assertRaises(ValueError):self.ledger.reverse_unused_grant(self.p,h,uid())
        self.ledger.resolve(self.p,op.operation_id,"released",uid())
        e=uid();self.assertTrue(self.ledger.reverse_unused_grant(self.p,h,e))
        self.assertFalse(self.ledger.reverse_unused_grant(self.p,h,e))
    def test_expiry_does_not_restore_purchased(self):
        self.grant(3);self.grant(2,"monthly",int(time.time())+3)
        a=self.reserve(2)
        time.sleep(3.2)
        self.assertEqual(self.ledger.balance(self.p)["available"],3)
        self.ledger.resolve(self.p,a.operation_id,"released",uid())
        self.assertEqual(self.ledger.balance(self.p)["available"],3)
    def test_validation_and_restart(self):
        for bad in (0,-1,True,1.5,100001):
            with self.assertRaises(ValueError):self.reserve(bad)
        with self.assertRaises(ValueError):self.ledger.grant(self.p,uid(),"monthly",2,int(time.time())-10)
        with self.assertRaises(ValueError):self.ledger.grant(self.p,uid(),"purchased",2,int(time.time())+100)
        self.grant(2);a=self.reserve()
        restored=CreditLedger(DSN,self.owner)
        self.assertEqual(restored.balance(self.p)["reserved"],1)
        self.assertFalse(restored.reserve(self.p,a.operation_id,self.h,1).new)
if __name__=="__main__":unittest.main()
