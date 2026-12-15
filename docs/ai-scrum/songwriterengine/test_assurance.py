import os, sys, json, unittest
from pathlib import Path
from assurance import assess, digest

class Fixture(unittest.TestCase):
    def setUp(self):
        source = os.getenv('ASSURANCE_CONTRACTS')
        if not source:
            self.skipTest('set ASSURANCE_CONTRACTS to audited validator directory')
        sys.path.append(source)
        import validators
        self.assertEqual(Path(validators.__file__).parent, Path(source))
        self.base = validators
        self.root = Path(source)/'fixtures'
        self.bundle = json.loads((self.root/'valid/valid_01_full_lifecycle.json').read_text())
        refs = {r['id']:dict(path=r['path'],sha256=r['sha256'])
                for r in self.bundle['records'] if r['record_type']=='artifact'}
        self.atom = dict(predicate='format', version=1, subject=refs['artifact:final'],
                         dependencies=[refs['artifact:ctx_spec']], controls=[refs['artifact:format_log']])
        self.p = dict(version=1, environment='fixture', project='SongwriterEngine',
                      tenant='sandbox', run='run:W1', task='task:T1', revision=1,
                      deployment='fixture-1', ttl=60, bundle=digest(self.bundle),
                      atoms={'format':self.atom})
        self.body = dict(scope=digest(self.p), atom='format', verifier='observer',
                         version=1, observed='pass', result=True, time=100, provenance='fixture')
    def check_rows(self, rows, verify=lambda r,p:True):
        return assess(self.base,self.root,self.bundle,self.p,rows,verify,110)

class Sidecar(Fixture):
    def test_missing(self):
        self.assertEqual(self.check_rows([])['states']['format'],'UNVERIFIED')
    def test_positive(self):
        self.assertTrue(self.check_rows([dict(body=self.body)])['accepted'])
    def test_outcomes(self):
        no = dict(body=dict(self.body,result=False,observed='fail'))
        for rows,state in [([no],'REFUTED'),([no,dict(body=self.body)],'CONFLICTED'),
                           ([dict(body=dict(self.body,time=0))],'STALE_OR_INVALIDATED')]:
            self.assertEqual(self.check_rows(rows)['states']['format'],state)
    def test_base(self):
        self.bundle['extra']=1
        self.assertFalse(self.check_rows([dict(body=self.body)])['accepted'])
