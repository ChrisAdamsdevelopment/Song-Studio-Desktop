import copy, hashlib, io, json, unittest
from unittest.mock import patch
from song_studio import sha
from song_studio_assistant import suggest, status, CONFIRM
from song_studio_provider import NvidiaText

MODEL="fixture/model"
class Workspace:
    def __init__(self):
        self.run={"current":True,"manifest":{"brief":"Original rock lyric", "protected":["Keep this"]},
                  "working_copy":{"revision":3,"lyrics":"Keep this\nA line to test\nThe end","style":"Dark rock","reference_notes":"Use short breath groups."},
                  "background_methods":{"context":{"working_revision":3},"receipt_sha256":"methods-fixture","records":[{"id":"method-one","revision":2,"guidance":"Use original vivid detail."}]}}
    def get_run(self,rid):
        if rid!="fixture":raise ValueError("Unknown song")
        return copy.deepcopy(self.run)
class Response(io.BytesIO):
    status=200
class Transport:
    def __init__(self,result=None,model=MODEL,finish="stop",mutate=None):
        self.result=result if result is not None else {"replacement":"A line to bend","rationale":"Shorter image","method_ids":["method-one"]}
        self.model=model;self.finish=finish;self.mutate=mutate;self.calls=[]
    def open(self,req,timeout):
        self.calls.append(json.loads(req.data))
        if self.mutate:self.mutate()
        return Response(json.dumps({"id":"fixture-response","model":self.model,"usage":{"total_tokens":200},"choices":[{"message":{"content":json.dumps(self.result)},"finish_reason":self.finish}]}).encode())
class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.ws=Workspace()
        self.env=patch.dict("os.environ",{"SONG_STUDIO_ASSISTANT_ENABLED":"1","SONG_STUDIO_ASSISTANT_MODEL":MODEL,"NVIDIA_API_KEY":"fixture-token"})
        self.env.start();self.addCleanup(self.env.stop)
    def request(self,transport=None,**kw):
        args=dict(run_id="fixture",expected_revision=3,field="lyrics",start=10,end=24,selected="A line to test",goal="Keep the rhythm",confirmation=CONFIRM)
        args.update(kw)
        t=transport or Transport()
        return suggest(self.ws,**args,provider_factory=lambda:NvidiaText("fixture-token",opener=t))
    def test_actual_adapter_and_no_write(self):
        t=Transport();before=copy.deepcopy(self.ws.run);r=self.request(t)
        self.assertEqual(r["replacement"],"A line to bend")
        self.assertEqual(r["receipt"]["actual_model"],MODEL)
        self.assertEqual(r["review_status"],"unreviewed working-copy suggestion")
        self.assertEqual(self.ws.run,before)
        self.assertEqual(len(t.calls),1)
        self.assertEqual(t.calls[0]["max_tokens"],768)
        context=json.loads(t.calls[0]["messages"][1]["content"])
        self.assertEqual(context["reference_notes"],"Use short breath groups.")
        self.assertEqual(context["methods"][0]["id"],"method-one")
        self.assertNotIn("fixture-token",json.dumps(r))
    def test_confirmation_and_revision_before_inference(self):
        t=Transport()
        for args in ({"confirmation":"yes"},{"expected_revision":2},{"selected":"bad"}):
            with self.assertRaises(ValueError):self.request(t,**args)
        self.assertEqual(t.calls,[])
    def test_no_methods_no_call(self):
        self.ws.run["background_methods"]["records"]=[]
        t=Transport()
        with self.assertRaises(ValueError):self.request(t)
        self.assertEqual(t.calls,[])
    def test_stale_after_call(self):
        def mutate():self.ws.run["working_copy"]["revision"]=4
        with self.assertRaises(ValueError):self.request(Transport(mutate=mutate))
    def test_invalid_provider_outputs(self):
        for t in (Transport(model="different"),Transport(result={"replacement":"x","rationale":"r","method_ids":["invented"]}),Transport(result={"replacement":"x","rationale":"r","method_ids":["method-one"],"extra":"bad"})):
            with self.assertRaises(ValueError):self.request(t)
        self.assertEqual(self.request(Transport(finish="length"))["status"],"provider_failed")
    def test_protected_text(self):
        with self.assertRaises(ValueError):self.request(start=0,end=9,selected="Keep this")
    def test_apply_context_rechecks_research_and_revision(self):
        from song_studio_assistant import check_context
        r=self.request()
        args={k:r[k] for k in ("run_id","expected_revision","field","start","end","selected","draft_sha256","methods_sha256")}
        self.assertEqual(check_context(self.ws,**args)["status"],"current")
        self.ws.run["background_methods"]["receipt_sha256"]="changed"
        with self.assertRaises(ValueError):check_context(self.ws,**args)
        self.ws.run["background_methods"]["receipt_sha256"]="methods-fixture"
        self.ws.run["working_copy"]["revision"]=4
        with self.assertRaises(ValueError):check_context(self.ws,**args)
    def test_disabled_no_call(self):
        with patch.dict("os.environ",{"SONG_STUDIO_ASSISTANT_ENABLED":"0"}):
            t=Transport();self.assertFalse(status()["enabled"])
            self.assertEqual(self.request(t)["status"],"not_configured");self.assertEqual(t.calls,[])
    def test_style_whole_field_and_limit(self):
        t=Transport(result={"replacement":"x"*1001,"rationale":"r","method_ids":["method-one"]})
        with self.assertRaises(ValueError):self.request(t,field="style",start=0,end=9,selected="Dark rock")
        with self.assertRaises(ValueError):self.request(field="style",start=0,end=4,selected="Dark")
if __name__=="__main__":unittest.main()
