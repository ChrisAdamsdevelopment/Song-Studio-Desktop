from test_fixture_authority import Signed
from assurance_bridge import bridge,fixture_mission,digest

class Compound(Signed):
    def setUp(self):
        super().setUp()
        self.p.update(objective='fixture',groups={'output':['format','second']})
        self.p['atoms']['second']=dict(self.atom)
        self.pin=digest(self.p)
        self.m=fixture_mission(self.p)
        self.rows=[self.sign(dict(self.body,atom=i,scope=self.pin)) for i in self.p['atoms']]
    def decision(self):
        return bridge(self.base,self.root,self.bundle,self.p,self.pin,self.m,self.rows,self.auth,110)
    def test_compound(self):
        self.assertTrue(self.decision()['complete'])
        self.rows.pop()
        self.assertIn('second',self.decision()['actions'])
        self.assertFalse(self.decision()['complete'])
    def test_scope(self):
        self.m['deliverables'].clear()
        self.assertFalse(self.decision()['complete'])
        self.p['groups']['output']=[]
        self.assertFalse(self.decision()['complete'])
        self.pin=digest(self.p)
        self.assertFalse(self.decision()['complete'])
    def test_dependency(self):
        self.atom['dependencies'][0]['sha256']='0'*64
        self.pin=digest(self.p)
        self.rows=[self.sign(dict(r['body'],scope=self.pin)) for r in self.rows]
        self.assertEqual(self.decision()['states']['format'],'STALE_OR_INVALIDATED')
    def test_conflict(self):
        self.rows.append(self.sign(dict(self.rows[0]['body'],result=False,observed='fail')))
        self.assertFalse(self.decision()['complete'])
