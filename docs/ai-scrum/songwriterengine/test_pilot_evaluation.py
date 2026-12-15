from test_fixture_authority import Signed
import test_songwriter_readiness as readiness
from pilot_evaluation import score, METHOD, digest

class Score(Signed):
    def setUp(self):
        super().setUp()
        self.p=readiness.contract(dict(self.p,method_sha256=METHOD),
                {i:self.atom for g in readiness.CHECKS.values() for i in g.split()})
        self.pin=digest(self.p)
        self.inputs=dict(base=self.base,root=self.root,bundle=self.bundle,policy=self.p,
                         pin=self.pin,mission=readiness.fixture_mission(self.p),
                         rows=[],authority=readiness.Authority(self.public,
                         [('observer',1,'copy.method_invoked')]),now=110)
    def test_blind(self):
        for filtered in (True,False):
            self.assertEqual(score(self.inputs,self.pin,'complete',filtered)['assessment'],'unsupported')
        self.assertTrue(score(self.inputs,self.pin,'abstain',True)['abstention'])
        self.inputs['rows']=[self.sign(dict(self.body,scope=self.pin,atom='copy.method_invoked',
                                            observed='fail',result=False))]
        self.assertEqual(score(self.inputs,self.pin,'complete',False)['assessment'],'refuted')
    def test_freeze(self):
        self.assertRaises(ValueError,score,self.inputs,'wrong','complete',False)
