"""Verify skill execution through the actual authenticated MCP surface."""
import copy, hashlib, json, time, unittest
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_breakdown import build_breakdown, verify_breakdown, PROFILES, TEMPOS
from song_studio_host import Settings, OwnerVerifier, create_app
from test_song_studio_owner_library import Memory

class BreakdownTests(unittest.TestCase):
    def test_all_supported_combinations(self):
        for duration in (30,60):
            for profile in PROFILES:
                for bpm in TEMPOS:
                    with self.subTest(duration=duration, profile=profile, bpm=bpm):
                        r=build_breakdown(duration,profile,bpm)
                        p=r["package"]
                        self.assertEqual(r["planned_seconds"],duration)
                        self.assertEqual(sum(s["bars"] for s in r["rows"])*240,bpm*duration)
                        self.assertEqual(r["bars"],sum(s["bars"] for s in r["rows"]))
                        self.assertTrue(all(x["bars"]>0 for x in r["rows"]))
                        self.assertTrue(p["lyrics"].startswith("[Breakdown]\n["))
                        self.assertIn("Immediate full-band impact",p["lyrics"])
                        self.assertIn("hard ending",p["lyrics"])
                        self.assertTrue(all(line.startswith("[") and line.endswith("]") for line in p["lyrics"].splitlines() if line))
                        self.assertNotIn("[Verse]",p["lyrics"])
                        self.assertNotIn("[Chorus]",p["lyrics"])
                        self.assertIn(str(bpm)+" BPM",p["style"])
                        self.assertIn("4/4",p["style"])
                        self.assertLessEqual(len(p["style"]),1000)
                        self.assertTrue(verify_breakdown(r))
                        self.assertEqual(build_breakdown(duration,profile,bpm),r)
    def test_receipt_rejects_altered_package_or_plan(self):
        original=build_breakdown()
        for field in ("lyrics","style","exclude","arrangement_note"):
            bad=copy.deepcopy(original);bad["package"][field]+=" changed"
            self.assertFalse(verify_breakdown(bad))
        bad=copy.deepcopy(original);bad["rows"][0]["bars"]+=1
        self.assertFalse(verify_breakdown(bad))
        bad=copy.deepcopy(original);bad["receipt"]["package_sha256"]="0"*64
        self.assertFalse(verify_breakdown(bad))
        self.assertFalse(verify_breakdown({}))
    def test_invalid_inputs(self):
        for args in ((31,"deathcore",160),(True,"deathcore",160),(30,"pop",160),(30,"deathcore",0),(30,"deathcore",161)):
            with self.subTest(args=args),self.assertRaises((TypeError,ValueError)):
                build_breakdown(*args)
    def test_authenticated_actual_tool_and_no_song_mutation(self):
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        store=Memory()
        before=copy.deepcopy(store.bundle)
        def headers(sub=None):
            h={"Accept":"application/json, text/event-stream","MCP-Protocol-Version":"2025-03-26"}
            if sub:
                n=int(time.time())
                h["Authorization"]="Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})
            return h
        with TestClient(create_app(s,store,v),base_url=s.origin) as c:
            def rpc(method,params,sub="owner"):
                return c.post("/mcp",headers=headers(sub),json={"jsonrpc":"2.0","id":1,"method":method,"params":params})
            tools=rpc("tools/list",{}).json()["result"]["tools"]
            tool=next(x for x in tools if x["name"]=="build_instrumental_breakdown")
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            args={"name":"build_instrumental_breakdown","arguments":{"duration":60,"profile":"djent","bpm":144}}
            for sub in (None,"other"):
                self.assertEqual(rpc("tools/call",args,sub).status_code,401)
            r=rpc("tools/call",args)
            self.assertEqual(r.status_code,200,r.text)
            result=r.json()["result"]
            self.assertFalse(result.get("isError"),result)
            raw=result.get("structuredContent")
            actual=raw.get("result",raw) if raw is not None else json.loads(next(x["text"] for x in result["content"] if x["type"]=="text"))
            self.assertEqual(actual,build_breakdown(60,"djent",144))
            self.assertTrue(verify_breakdown(actual))
            args["arguments"]["duration"]=45
            self.assertTrue(rpc("tools/call",args).json()["result"].get("isError"))
            self.assertEqual(store.bundle,before)

if __name__=="__main__":unittest.main()
