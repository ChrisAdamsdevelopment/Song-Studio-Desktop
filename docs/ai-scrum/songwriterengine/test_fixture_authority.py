from test_assurance import Fixture
from fixture_authority import Authority, message
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

class Signed(Fixture):
    def setUp(self):
        super().setUp()
        self.keys={k:Ed25519PrivateKey.generate() for k in ('builder','observer','owner')}
        self.public={k:v.public_key() for k,v in self.keys.items()}
        self.auth=Authority(self.public,[('observer',1,'format')])
    def sign(self,b,kind='evidence',role='observer'):
        return dict(body=b,signature=self.keys[role].sign(message(kind,b)).hex())
    def approve(self,p,nonce='n',role='owner'):
        return self.sign(dict(scope=__import__('mission_gate').digest(p),nonce=nonce,expires=120),
                         'approval',role)

class TrustTests(Signed):
    def test_approval(self):
        a=self.approve(self.p)
        for _ in range(2):
            self.assertTrue(self.auth.approved(a,self.p,110))
        self.assertFalse(self.auth.approved(a,self.p,120))
        self.assertFalse(self.auth.approved(self.approve(self.p,role='builder'),self.p,110))
        for field in 'tenant project run revision deployment atoms'.split():
            self.assertFalse(self.auth.approved(a,dict(self.p,**{field:'changed'}),110))
        live=dict(self.p,environment='production')
        self.assertFalse(self.auth.approved(self.approve(live),live,110))
    def test_evidence(self):
        r=self.sign(self.body)
        self.assertTrue(self.check_rows([r],self.auth.evidence)['accepted'])
        self.assertFalse(Authority(self.public,[]).evidence(r,'format'))
        for bad in [self.sign(self.body,role='builder'),dict(r,signature='00'),
                    dict(r,body=dict(self.body,time=109))]:
            self.assertFalse(self.check_rows([bad],self.auth.evidence)['accepted'])
