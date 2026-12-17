"""Fixed public-art allowlist, dimensions and guest-safe serving."""
import hashlib
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings, OwnerVerifier, create_app
from test_song_studio_owner_library import Memory
ROOT=Path(__file__).resolve().parent
class ArtTests(unittest.TestCase):
    def test_public_art_contract(self):
        assets=ROOT/"studio_art"
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            self.assertEqual(len(list(assets.iterdir())),27)
            for f in assets.iterdir():
                response=c.get("/studio-art/"+f.name)
                self.assertEqual(response.status_code,200,f.name)
                self.assertEqual(response.content,f.read_bytes())
                self.assertTrue(response.headers["content-type"].startswith("image/"))
                self.assertIn("script-src 'none'",response.headers["Content-Security-Policy"])
                self.assertEqual(response.headers["x-content-type-options"],"nosniff")
            for path in ("../song_studio_host.py","%2e%2e%2fsong_studio_host.py","membership-emblem-4x3.png","duet.webp","missing.webp"):
                self.assertEqual(c.get("/studio-art/"+path).status_code,404,path)
            self.assertEqual(c.get("/api/export").status_code,401)
            self.assertEqual(c.post("/api/private-research-sync",json={}).status_code,401)
            page=c.get("/")
            self.assertIn("img-src 'self'",page.headers["Content-Security-Policy"])
            self.assertIn("social-preview-1200x630.png",page.text)
            self.assertIn("apple-touch-icon",page.text)
    def test_art_references_and_size_budget(self):
        assets=ROOT/"studio_art"
        for f in ("song_studio_host.html","song_studio_host.css"):
            text=(ROOT/f).read_text(encoding="utf-8")
            for name in re.findall(r'/studio-art/([a-z0-9.-]+)',text):
                self.assertTrue((assets/name).is_file(),name)
        self.assertLess(sum(f.stat().st_size for f in assets.iterdir()),1500000)
        self.assertIn("COPY studio_art/",(ROOT/"Dockerfile").read_text())
if __name__=="__main__":unittest.main()
