"""SVG asset contract and same-origin HTTP boundary."""
import re
import hashlib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio_host import Settings, OwnerVerifier, create_app
from test_song_studio_owner_library import Memory

ROOT=Path(__file__).resolve().parent
NS="{http://www.w3.org/2000/svg}"
class IconTests(unittest.TestCase):
    def test_safe_symbol_library_and_references(self):
        raw=(ROOT/"song_studio_icons.svg").read_text(encoding="utf-8")
        tree=ET.fromstring(raw)
        symbols=tree.findall(NS+"symbol")
        ids={s.attrib["id"] for s in symbols}
        self.assertEqual(len(symbols),27)
        self.assertEqual(len(ids),27)
        self.assertTrue({"songs","add","overview","lyrics","style","references","history","account","copy","save","external","undo","search","assist"}<=ids)
        for node in tree.iter():
            self.assertIn(node.tag.removeprefix(NS),{"svg","symbol","g","path","rect","circle","ellipse"})
            for key in node.attrib:
                self.assertFalse(key.lower().startswith("on") or key.endswith("href"))
        for s in symbols:
            self.assertEqual(s.attrib["viewBox"],"0 0 24 24")
            g=s.find(NS+"g")
            self.assertEqual(g.attrib["stroke"],"currentColor")
            self.assertGreater(len(g),0)
        html=(ROOT/"song_studio_host.html").read_text(encoding="utf-8")
        js=(ROOT/"song_studio_host.js").read_text(encoding="utf-8")
        self.assertTrue(set(re.findall(r'/studio-icons.svg#([a-z]+)',html))<=ids)
        declared=re.search(r'const ICON_IDS=new Set\(\[(.*?)\]\)',js).group(1)
        self.assertEqual(set(re.findall(r'"([a-z]+)"',declared)),ids)
        self.assertIn("song_studio_icons.svg",(ROOT/"Dockerfile").read_text())
    def test_served_icon_csp_and_no_arbitrary_file_route(self):
        s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner").hexdigest(),"postgresql://fixture","fixture")
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
        with TestClient(create_app(s,Memory(),v),base_url=s.origin) as c:
            page=c.get("/")
            self.assertEqual(page.status_code,200)
            self.assertIn("img-src 'self'",page.headers["Content-Security-Policy"])
            response=c.get("/studio-icons.svg")
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.content,(ROOT/"song_studio_icons.svg").read_bytes())
            self.assertTrue(response.headers["content-type"].startswith("image/svg+xml"))
            self.assertEqual(response.headers["x-content-type-options"],"nosniff")
            self.assertIn("script-src 'none'",response.headers["Content-Security-Policy"])
            self.assertEqual(c.get("/song_studio_host.py").status_code,404)
            self.assertEqual(c.get("/api/export").status_code,401)

if __name__=="__main__":
    unittest.main()
