from test_fixture_authority import Signed,Authority
from assurance_bridge import fixture_mission,digest
from songwriter_readiness import contract,evaluate_fixture,CHECKS,inventory

class Readiness(Signed):
    def setUp(self):
        super().setUp()
        ids=[i for group in CHECKS.values() for i in group.split()]
        self.p=contract(self.p,dict.fromkeys(ids,self.atom))
        self.pin=digest(self.p)
        roles={i:'owner' if i.startswith('human.') else 'observer' for i in ids}
        self.auth=Authority(self.public,[(r,1,i) for i,r in roles.items()])
        self.m=fixture_mission(self.p)
        self.rows={i:self.sign(dict(self.body,scope=self.pin,atom=i,verifier=r),role=r)
                   for i,r in roles.items()}
    def decision(self):
        return evaluate_fixture(self.base,self.root,self.bundle,self.p,self.pin,self.m,
                                list(self.rows.values()),self.auth,110)
    def test_complete_fixture(self):
        r=self.decision()
        self.assertTrue(r['complete'],r)
        for key in ('production_verified','commercially_ready','launch_authorized'):
            self.assertFalse(r[key])
    def test_unsupported(self):
        self.m['status']='commercially ready'
        self.rows.clear()
        self.assertFalse(self.decision()['complete'])
        self.assertTrue(all(v['state']=='UNVERIFIED' for g in inventory().values() for v in g.values()))
    def test_missing_method(self):
        del self.rows['copy.method_invoked']
        self.assertIn('copy.method_invoked',self.decision()['actions'])
    def test_removed_scope(self):
        del self.p['atoms']['copy.application_verified']
        self.pin=digest(self.p)
        self.assertFalse(self.decision()['complete'])
    def test_forged_launch(self):
        i='human.public_launch_authorized'
        self.rows[i]=self.sign(self.rows[i]['body'])
        self.assertFalse(self.decision()['complete'])
    def test_binding(self):
        for k in ('tenant','project','deployment','environment'):
            old=self.p[k]
            self.p[k]='production'
            self.pin=digest(self.p)
            self.assertFalse(self.decision()['complete'])
            self.p[k]=old
