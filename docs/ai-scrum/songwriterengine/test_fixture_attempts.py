import tempfile, sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from test_fixture_authority import Signed
from fixture_attempts import setup,reserve,advance,digest

class Attempts(Signed):
    def setUp(self):
        super().setUp()
        import dispatch_ledger
        from pathlib import Path
        import durable_workflow
        expected=Path(__file__).resolve().parent/'contract_reference'
        self.assertEqual(Path(dispatch_ledger.__file__).resolve().parent,expected)
        self.assertEqual(Path(durable_workflow.__file__).resolve().parent,expected)
        self.l=dispatch_ledger
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=tmp.name+'/test.db'
        setup(self.l,self.db,2)
        self.req=dict(self.p,action='simulate',provider='live',money='none',
                      kind='unsafe',units=1,attempt='op')
    def start(self,r):
        return reserve(self.l,self.db,r,self.approve(r),self.auth,lambda:110)
    def move(self,n,target,proof=None):
        advance(self.l,self.db,'op',n,target,self.auth,proof)
    def test_rollback(self):
        with patch.object(self.l,'event',side_effect=InterruptedError):
            self.assertRaises(InterruptedError,self.start,self.req)
        self.assertEqual(self.start(self.req),'reserved')
    def test_concurrent(self):
        def consume(op):
            try:
                return self.start(dict(self.req,attempt=op))
            except sqlite3.IntegrityError:
                return 'spent'
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(consume,['a','b']),['spent','reserved'])
    def test_unknown(self):
        self.start(self.req)
        self.assertEqual(self.start(self.req),'reserved')
        self.move(0,'in_flight')
        self.assertRaises(ValueError,self.move,0,'unknown')
        self.move(1,'unknown')
        self.assertRaises(ValueError,self.move,2,'in_flight')
        self.assertRaises(ValueError,self.start,dict(self.req,attempt='other'))
        b=dict(attempt='op',scope=digest(self.req),revision=2,outcome='success')
        self.assertRaises(ValueError,self.move,2,'success',self.sign(b,'reconcile','builder'))
        self.move(2,'success',self.sign(b,'reconcile'))
        self.assertEqual(self.start(self.req),'success')
    def test_boundaries(self):
        for args in [dict(action='launch'),dict(money='charge'),dict(units=3)]:
            self.assertRaises(ValueError,self.start,dict(self.req,**args))
    def test_read(self):
        self.start(dict(self.req,kind='read'))
        self.move(0,'in_flight')
        self.move(1,'unknown')
        self.move(2,'in_flight')
