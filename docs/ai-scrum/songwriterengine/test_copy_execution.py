import json
import tempfile
import unittest
from unittest.mock import patch
import copy_execution as c
import copy_comparison as compare


class CopyExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from historical_copy_fixture import install
        install(cls,c)
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = c.Path(temp.name)/'case'
        cls.pin = c.generate(cls.folder,lambda:100_000_000_000)
        cls.original = (cls.folder/'trace.json').read_bytes()
        cls.candidate = (cls.folder/'candidate.js').read_bytes()

    def setUp(self):
        self.trace = json.loads(self.original)
        self.rows = self.trace['rows']
        self.path = self.folder/'candidate.js'
        self.path.write_bytes(self.candidate)

    def decide(self,now=101):
        c.write(self.folder/'trace.json',self.trace)
        return c.verify(self.folder,self.pin,now)

    def reject(self):
        self.assertFalse(self.decide()['complete'])

    def test_complete_local(self):
        verdict = self.decide()
        self.assertTrue(verdict['complete'],verdict)
        self.assertFalse(verdict['production_verified'] or verdict['human_accepted'])
        self.assertEqual(verdict['improvement'],'UNMEASURED')
        self.assertEqual(len(self.rows),22)

    def test_delivery_only(self):
        del self.rows[4:]
        self.reject()

    def test_wrong_method(self):
        self.trace['policy']['method']='old'
        self.reject()

    def test_changed_dependency(self):
        with patch.object(c,'PROBE',self.path):
            self.reject()

    def test_missing_stage(self):
        del self.rows[10:12]
        self.reject()

    def test_unrelated(self):
        self.path.write_text('another task')
        self.reject()

    def test_post_review_change(self):
        self.path.write_bytes(self.candidate+b' ')
        self.reject()

    def test_forgery(self):
        self.rows[4]['signature']='00'*64
        self.reject()

    def test_builder_review(self):
        # A genuine builder signature with no authority to perform the review.
        builder = c.Ed25519PrivateKey.generate()
        keys = [builder,c.Ed25519PrivateKey.generate(),c.Ed25519PrivateKey.generate()]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = c.Path(temp.name)/'other'
        with patch.object(c.Ed25519PrivateKey,'generate',side_effect=keys):
            pin = c.generate(folder,lambda:100_000_000_000)
        trace = json.loads((folder/'trace.json').read_bytes())
        row = trace['rows'][-1]
        row['signature']=builder.sign(c.message('copy-v1',row['body'])).hex()
        c.write(folder/'trace.json',trace)
        self.assertIn('reviewed signature',c.verify(folder,pin,101)['errors'])

    def test_stale(self):
        self.assertFalse(self.decide(100+c.TTL+1)['complete'])

    def test_unsupported_claim(self):
        self.rows[5]['body']['content']['output']['claim']='Automatically sends to generator'
        self.assertIn('output content',self.decide()['errors'])

    def test_omission(self):
        del self.trace['policy']['required']['critique']
        self.reject()

    def test_production_claim(self):
        self.trace['production_verified']=True
        self.reject()

    def test_same_raw_task(self):
        for task in compare.TASKS:
            self.assertEqual(len({compare.assignment(task,a)['block'] for a in 'ABCD'}),1)
        score=compare.score_raw(c.sha(self.candidate),claims_checked=2,claims_supported=1)
        self.assertEqual(score['accuracy'],0.5)
        self.assertIsNone(score['quality_1_to_5'])
        self.assertRaises(ValueError,compare.score_raw,'fixture',arm='D')
        self.assertEqual(compare.join_after_scoring(score,'exclude','C',True,True,True)['score'],score)
