"""Narrow public copy regression checks, not a substitute for editorial review."""
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class PublicCopy(unittest.TestCase):
    def test_landing_copy_and_gate(self):
        js=(ROOT/"song_studio_host.js").read_text(encoding="utf-8")
        landing=js.split("function signedOut(){",1)[1].split("function dateLabel(",1)[0]
        for expected in ("Build your song before you hit Generate.","Start with your own lyrics","Suno or Udio","Check rhymes and syllables","copy your style prompt","Compare earlier versions"):
            self.assertIn(expected,landing)
        for forbidden in ("Private preview","Public registration","billing testing","PLANNED MEMBERSHIP","Triple7","developer diagnostics"):
            self.assertNotIn(forbidden,landing)
        self.assertIn("if(terms?.available===true",landing)
        self.assertNotIn("transform:rotate(-1deg)",(ROOT/"song_studio_host.css").read_text(encoding="utf-8"))
    def test_mandatory_workflow_present(self):
        repo=ROOT.parent.parent
        self.assertIn("docs/copywriting-workflow.md",(repo/"AGENTS.md").read_text(encoding="utf-8"))
        self.assertTrue((repo/"docs"/"copywriting-workflow.md").is_file())
if __name__=="__main__":unittest.main()
