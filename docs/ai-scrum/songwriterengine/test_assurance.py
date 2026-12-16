import sys, json, unittest
from pathlib import Path
from assurance import assess, digest

class Fixture(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parent / 'contract_reference'
        import hashlib
        manifest = json.loads((source/'PROVENANCE.json').read_text(encoding='utf-8'))
        for rel, expected in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((source/rel).read_bytes()).hexdigest(), expected, rel)
        if str(source) not in sys.path:sys.path.insert(0,str(source))
        import importlib.util
        spec = importlib.util.spec_from_file_location('swe_contract_validators', source/'validators.py')
        validators = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = validators
        spec.loader.exec_module(validators)
        self.assertEqual(Path(validators.__file__).parent, source)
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
