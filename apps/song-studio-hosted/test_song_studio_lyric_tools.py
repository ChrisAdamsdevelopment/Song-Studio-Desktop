import hashlib,time,unittest
from types import SimpleNamespace
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from starlette.testclient import TestClient
from song_studio_host import Settings,OwnerVerifier,create_app
from song_studio_lyric_tools import analyze_line
from test_song_studio_owner_library import Memory

class LyricTools(unittest.TestCase):
    def test_real_pronunciation(self):
        r=analyze_line("[Verse] I know that sound before you speak [whisper]")
        self.assertEqual((r["known_syllables_min"],r["known_syllables_max"]),(8,8))
        self.assertTrue(r["complete"]);self.assertEqual(r["end_word"],"speak")
        self.assertTrue({"weak","peak","seek"} & {x["word"] for x in r["rhymes"]})
    def test_variants_and_unknown(self):
        r=analyze_line("fire");self.assertEqual(r["known_syllables_min"],1);self.assertEqual(r["known_syllables_max"],2)
        r=analyze_line("I qzxnotaword 漢字");self.assertFalse(r["complete"]);self.assertEqual(r["unknown"],["qzxnotaword","漢字"])
        self.assertTrue(analyze_line("don't")["complete"])
        self.assertEqual(analyze_line("[Chorus]")["words"],[])
        self.assertEqual(analyze_line("(guitar solo)")["words"],[])
        r=analyze_line("🎵 Hold on (yeah) [whisper]!")
        self.assertEqual(r["end_word"],"on")
        self.assertEqual(r["end_span_utf16"],[8,10])
        with self.assertRaises(ValueError):analyze_line("hold [whisper")
        for v in ("a\nb","x"*1001,None):
            with self.assertRaises(ValueError):analyze_line(v)
    def test_endpoint_authentication_and_failures(self):
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"fixture-owner").hexdigest(),"postgresql://fixture")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        def auth(sub):
            n=int(time.time())
            return {"Authorization":"Bearer "+jwt.encode(dict(sub=sub,iss=s.issuer,aud=s.resource,iat=n-1,exp=n+120,scope="song:studio",azp="fixture"),key,algorithm="RS256",headers={"kid":"fixture"})}
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            path="/api/lyric-analysis"
            for h in ({},auth("other")):
                self.assertEqual(c.post(path,json={"line":"speak"},headers=h).status_code,401)
            h=auth("fixture-owner")
            r=c.post(path,json={"line":"I know that sound before you speak"},headers=h)
            self.assertEqual(r.status_code,200);self.assertEqual(r.json()["known_syllables_min"],8)
            for b in ({"line":"a\nb"},{"line":"x"*9000},{"line":1},{"line":"a","other":1}):
                self.assertEqual(c.post(path,json=b,headers=h).status_code,400)
if __name__=="__main__":unittest.main()
