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
    def test_managed_breakdown_copy_clarity_and_honesty(self):
        js=(ROOT/"song_studio_host.js").read_text(encoding="utf-8")
        section=js.split("function breakdownBuilder(",1)[1].split("function style(",1)[0]
        for expected in (
            "Plan a 30- or 60-second heavy instrumental breakdown",
            "Build bar plan & prompts",
            "Review bar plan & prompts",
            "Approve for Suno",
            "Save & get Suno prompts",
            "Ready to paste into Suno",
            "Text prompts only — Suno generates the audio.",
            "Production cues (paste into Lyrics)",
        ):
            self.assertIn(expected,js)
        for forbidden in (
            "receipt_sha256",
            "cross_field",
            "background_methods",
            "playbook_card",
            "creator_selection_declared",
            "suno_handoff_prepared",
            "Audio generated",
        ):
            self.assertNotIn(forbidden,section)
    def test_managed_vocal_director_copy_clarity_and_honesty(self):
        js=(ROOT/"song_studio_host.js").read_text(encoding="utf-8")
        section=js.split("function vocalDirector(",1)[1].split("function lyrics(",1)[0]
        for expected in (
            "Vocal & duet director",
            "Assign solo or duet voices to each lyric section, keep every word and production cue in place",
            "Build vocal plan & prompts",
            "Preview fields",
            "Review vocal plan & prompts",
            "Confirm vocal prompt check",
            "Approve for Suno",
            "Save & get Suno prompts",
            "Ready to paste into Suno",
            "Vocal cues bracketed on own lines",
            "No unbracketed stage notes",
            "Text prompts only — Suno generates the audio.",
            "Suno can still swap or blend voices, so compare both clips Suno generates.",
            "Voice & sound preset (optional)",
            "Atlanta Deep Southern Pocket",
            "Atlanta Melodic Flow",
            "Editable text prompts only — presets guide vocal style, not an exact accent or voice.",
            "Lyric ideas for this style (optional)",
            "Your lyrics are never edited automatically",
            "Add ideas to Reference notes",
        ):
            self.assertIn(expected,js)
        for forbidden in (
            "receipt_sha256",
            "compiler_inputs",
            "cross_field",
            "background_methods",
            "playbook_card",
            "creator_selection_declared",
            "suno_handoff_prepared",
            "ALTERNATIVE_COMPARISONS",
            "Audio generated",
            "No sung stage notes",
            "guaranteed accent",
            "proven accent",
            "don't cut it off",
            "neither do we",
            "iamtriple7",
        ):
            self.assertNotIn(forbidden,section)
    def test_customer_workspace_copy_clarity_and_disabled_paid_ai_gate(self):
        js=(ROOT/"song_studio_host.js").read_text(encoding="utf-8")
        for expected in (
            "Sign in with Google",
            "AI lyric and style suggestions aren't turned on in this workspace.",
            "Your lyric editor, syllable and rhyme checker, arrangement planner, breakdown builder, and vocal director are ready to use.",
            "Available songwriting tools are free to use right now — paid memberships aren't turned on.",
            "Sandbox mode — no real charges.",
        ):
            self.assertIn(expected,js)
if __name__=="__main__":unittest.main()
