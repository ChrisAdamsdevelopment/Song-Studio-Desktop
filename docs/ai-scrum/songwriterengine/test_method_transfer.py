"""Synthetic controls. Production and actual model evidence stay outside fixtures."""
import unittest
from unittest.mock import patch
from pathlib import Path
from method_transfer import TASK,JS,apply,step,finish,digest,sha
from local_critique import prompt,MODEL
from songwriter_readiness import evaluate_method

class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import method_transfer as method
        import copy_execution as original
        from historical_copy_fixture import install
        global JS
        before=JS
        JS=install(cls,method,original)
        cls.addClassCleanup(lambda:globals().__setitem__("JS",before))

    def make(self,text='Add an idea and choose a starting view.'):
        trace=[]
        for v in ['Blank fields on creation','First-time writer','Unclear next view',
                  'Input then choice',[text,'A second idea'],dict(text=text,why='short')]:
            step(TASK,trace,v,100)
        rows=[dict(task='new',candidate=sha(apply(TASK,text)),action='empty-style-route',
                   label=text,at=101,width=w,height=h,fit=True,browser='HeadlessChrome/fixture',
                   css=sha(JS.with_suffix('.css').read_bytes()),
                   harness=sha(Path(__file__).with_name('render_copy.py').read_bytes()))
              for w,h in [(1280,800),(390,844)]]
        with patch('method_transfer.time.time',return_value=102):
            self.record=finish(TASK,trace,rows)
        self.review=dict(model_digest='8f68893c685c-fixture',record=digest(self.record),
                         candidate=rows[0]['candidate'],at=103,
                         request=dict(model=MODEL,prompt=prompt(rows[0])),
                         reply=dict(model=MODEL,done=True,done_reason='stop',response='Fixture only. Clear action matches supported choice. Risk of wrapping on narrow phones. ACCEPT'))
        self.pin=digest(self.review)

    def setUp(self):
        self.make()

    def result_for(self,now=110,repin=False):
        if repin:
            self.review['record']=digest(self.record)
            self.pin=digest(self.review)
        return evaluate_method(TASK,self.record,digest(self.record),self.review,self.pin,now)

    def denied(self,**kw):
        self.assertEqual(self.result_for(**kw)['local']['copy.application_verified'],'UNVERIFIED')

    def test_positive(self):
        r=self.result_for()
        self.assertEqual(list(r['local'].values()),['SATISFIED']*6)
        self.assertFalse(any(r[k] for k in ['production_verified','human_accepted','launch_authorized']))

    def test_alternative(self):
        self.make('Name your song. Pick Lyrics or Style to begin.')
        self.test_positive()

    def test_wrong_subject(self):
        self.review['candidate']='another'
        self.denied(repin=True)

    def test_fabrication(self):
        self.review['reply']['response']='fabricated ACCEPT'
        self.denied()

    def test_modified(self):
        self.record['trace'][5]['output']['text']='Changed'
        self.denied(repin=True)

    def test_environment(self):
        self.record['rows'][1]['width']=1280
        self.denied(repin=True)

    def test_missing(self):
        del self.record['trace'][2]
        self.denied(repin=True)

    def test_unrelated(self):
        self.record['rows'][1]['candidate']='unrelated'
        self.denied(repin=True)

    def test_expired(self):
        self.denied(now=4000)

    def test_misleading(self):
        self.make('Add an idea and choose a view. Automatically generates finished songs.')
        self.denied()

    def test_revise(self):
        self.review['reply']['response']='fixture REVISE'
        self.denied(repin=True)

    def test_generic(self):
        self.record={'result':'PASS'}
        self.denied()

    def test_method_drift(self):
        self.record['trace'][2]['rule']='another version'
        self.denied(repin=True)

    def test_contradiction(self):
        self.review['reply']['response']='The action is ambiguous. Risk of opening the wrong view. ACCEPT'
        r=self.result_for(repin=True)
        self.assertEqual(r['model_decision'],'CONFLICTED')
        self.assertEqual(r['local']['copy.application_verified'],'UNVERIFIED')

    def test_empty_acceptance(self):
        self.review['reply']['response']='ACCEPT'
        self.denied(repin=True)
