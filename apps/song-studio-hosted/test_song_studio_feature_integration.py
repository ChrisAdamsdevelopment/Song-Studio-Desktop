"""Integration tests for SWE-152 Increment 5: connecting lexicon and method enforcement to backend features."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

import music_kb
from song_studio import Studio
import song_studio_background
from song_studio_lyric_reference import build_reference_receipt
from song_studio_lyric_tools import analyze_line, assist_lyric_passage
from song_studio_reference_features import extract_structural_reference_profile
from song_studio_retrieval import retrieve_operational_intelligence
from song_studio_vocal_director import advise_vocal_phrasing_and_language, compile_vocal_direction, verify_vocal_package
from song_studio_workflow import workflow_contract


class FeatureIntegrationTests(unittest.TestCase):
    def test_lyric_tools_contextual_rhymes_spanish_overrides_and_passage_assist(self):
        # Default analyze_line remains backward-compatible and exposes phonology classes
        r_ee = analyze_line("Tear the silence when I speak")
        self.assertEqual(r_ee["end_word"], "speak")
        self.assertEqual(r_ee["end_vowel_nucleus_class"], "high_front_iy")
        self.assertEqual(r_ee["end_coda_class"], "voiceless_stop_or_affricate")

        # Genre/language-aware analyze_line applies Spanish CMUdict syllable override ('feria' -> [2], not [3])
        r_es = analyze_line("Contando la feria en el jale", genre="corridos_tumbados", language="es-mx")
        word_map = {w["word"]: w["counts"] for w in r_es["words"]}
        self.assertEqual(word_map["feria"], [2])
        self.assertIn("contextual_assistance", r_es)
        rhyme_terms = {x["term"] for x in r_es["contextual_assistance"]["contextual_rhymes"]}
        self.assertIn("calle", rhyme_terms)

        # Passage assistance preserves user text verbatim and provides non-destructive advice
        orig = "[Verse 1]\nTear the silence when I speak (HOLD IT!)\n(SEVER NOW!)\nWatch the rusted iron breathe"
        assisted = assist_lyric_passage(orig, genre="extreme_metal", harsh_female_ee_check=True)
        self.assertTrue(assisted["lyrics_preserved_unchanged"])
        self.assertTrue(assisted["phrasing_advice"])
        self.assertEqual(
            assisted["language_authenticity"]["findings"][0]["code"],
            "harsh_vocal_high_front_ee_nucleus_advisory",
        )

    def test_reference_receipt_and_vocal_director_phrasing_guidance_preserve_digests(self):
        prof = extract_structural_reference_profile(
            "Dragging rusted iron cables across the concrete floor\nSever the wire!"
        )
        receipt = build_reference_receipt(prof, target_genre="extreme_metal", description="Heavy groove metal")
        self.assertEqual(receipt["status"], "analyzed_non_reconstructive")
        self.assertFalse(receipt["raw_lyrics_stored"])
        self.assertEqual(len(receipt["receipt_sha256"]), 64)

        skip_receipt = build_reference_receipt(
            skip_reason="Track unavailable in LRCLIB; using abstract setup-payoff contrast.",
            target_genre="extreme_metal",
        )
        self.assertEqual(skip_receipt["status"], "explicit_justified_skip")

        # Vocal Director compile + verify unaffected; phrasing guidance sanitized & non-destructive
        lyrics = "[Verse 1]\nTear the silence when I speak\nWatch the rusted iron breathe"
        compiled = compile_vocal_direction(
            title="Iron Signal",
            lyrics=lyrics,
            cast_type="solo",
            voices=[
                {
                    "id": "lead",
                    "label": "Female Harsh Screamer",
                    "gender_hint": "female",
                    "register": "mid-low aggressive alto",
                    "timbre": "raw saturated false-cord harsh grit",
                    "action": "harsh scream and bark",
                    "cadence": "percussive downbeat attacks",
                    "delivery": "ferocious dry intensity",
                    "spatial": "upfront dry center",
                    "anchor": "Female harsh false-cord scream",
                    "delivery_cue": "Dry ferocious downbeat harsh attacks",
                }
            ],
        )
        self.assertTrue(verify_vocal_package(compiled, source_lyrics=lyrics))
        guidance = advise_vocal_phrasing_and_language(
            compiled["fields"]["lyrics"],
            cast_type="solo",
            voices=compiled["validation_receipt"]["voices"],
            style=compiled["fields"]["style"],
        )
        self.assertFalse(guidance["lyrics_modified"])
        self.assertTrue(any("/i:/" in a["advice"] for a in guidance["advisories"]))
        raw_g = json.dumps(guidance)
        for backstage in ("lex-", "tech-", "method-", "Knowledge "):
            self.assertNotIn(backstage, raw_g)

    def test_retrieval_lexicon_integration_background_degradation_transparency_and_studio_candidate_audit(self):
        store = music_kb.Store(ROOT)
        pkt = retrieve_operational_intelligence(
            store,
            "Mexican trap metaphor for betrayal with aggressive double-time rap ad-lib",
            "pre_draft",
        )
        self.assertTrue(pkt["lexicon_entries"])
        lex_ids = set(pkt["retrieval_receipt"]["selected_lexicon_ids"])
        self.assertTrue(lex_ids & {"lex-mx-doble-cara", "lex-lat-punal-espalda", "lex-hh-brrt"})
        self.assertLessEqual(
            pkt["retrieval_receipt"]["budget_accounting"]["used_chars"],
            pkt["retrieval_receipt"]["budget_accounting"]["context_budget_chars"],
        )

        bg = song_studio_background.retrieve(store, "Deep Atlanta trap with connected melodic flow", "pre_draft")
        self.assertEqual(bg["operational_intelligence_status"], "ok")
        self.assertIn("lexicon_entries", bg["operational_intelligence"])

        # End-to-end Studio run verifies retrieved != applied audit, critique_context, and feedback listening layer
        self.assertIn("founder_method_enforcement", workflow_contract())
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "studio.sqlite3"
            studio = Studio(
                db,
                pin_loader=lambda: [{"id": "core", "revision": 1, "sha256": "b" * 64}],
                background_loader=lambda q, s: song_studio_background.retrieve(store, q, s),
            )
            started = studio.start(
                "Sarcastic rap verse exposing hypocrisy through concrete actions with humor and understatement"
            )
            rid = started["run_id"]
            studio.record_stage(
                rid,
                "intent",
                {
                    "objective": "Expose two-faced charity boasting through actions",
                    "audience": "Hip-hop listeners",
                    "emotional_posture": "Dry sarcastic restraint and humor",
                    "keep": ["Behavioral contrast"],
                    "avoid": ["Didactic preaching"],
                    "assumptions": ["92 BPM boom-bap"],
                },
            )
            studio.record_stage(
                rid,
                "concept",
                {
                    "premise": "Banquet speaker pockets the collection tin",
                    "narrator": "Deadpan bookkeeper",
                    "belief": "Actions audit louder than speeches",
                    "evidence": ["Champagne on cuff at sobriety gala", "Billed the charity ledger"],
                    "contradiction": "Public sermon vs private invoice",
                    "stakes": "Credibility collapse",
                    "turn": "Quiet receipt drop",
                    "subtext": "Listener infers hypocrisy without moralizing label",
                    "resolution": "Dry understatement exit",
                },
            )
            studio.record_stage(
                rid,
                "identity",
                {
                    "voice": "Dry deadpan baritone",
                    "diction": "Concrete accounting details",
                    "perspective": "First-person observer",
                    "time": "Present evening",
                    "imagery": "Cuffs, ledgers, receipts",
                    "rhythm": "Laid-back 92 BPM pocket",
                    "influences": [],
                },
            )
            studio.record_stage(
                rid,
                "plan",
                {
                    "sections": [{"label": "Verse 1", "purpose": "Expose contradiction", "energy": "Measured", "delivery": "Dry pocket rap"}],
                    "hook_strategy": "Compressed final receipt line",
                    "rhyme_strategy": "AABB with internal hinge",
                    "performance": "Close-mic baritone",
                    "contrast": "Long setup into 3-word landing",
                    "branches": [{"name": "ledger-branch", "direction": "Deadpan auditor angle"}],
                    "single_branch_reason": "Focused single satirical verse verification",
                },
            )
            sub = studio.submit(
                rid,
                "Banquet Ledger",
                (
                    "[Verse 1]\n"
                    "He blessed the sobriety banquet with champagne on his cuff\n"
                    "Yet billed the charity ledger just to call the auditor's bluff\n"
                    "Signed the voucher.\n"
                ),
                {
                    "genre": "90s boom-bap hip-hop",
                    "pulse": "92 BPM, 4/4, laid-back snare pocket with subtle ghost notes",
                    "players": "Dusty upright bass locked to kick, sparse Rhodes chords",
                    "performance": "Dry close-mic baritone rap, restrained deadpan phrasing",
                    "arc": "Steady verse build into dry stop before final line",
                    "mix": "Upfront dry vocal, warm low end, crisp snare transient",
                },
                exclude="sung chorus, stadium reverb",
                applied_techniques=["tech-rhetoric-mirrored-hypocrisy-satire"],
            )
            cid = sub["candidate_id"]
            ph = sub["package_sha256"]
            self.assertTrue(sub["validation"]["pass"])
            enf = sub["method_enforcement"]
            self.assertIn(
                "tech-rhetoric-mirrored-hypocrisy-satire",
                enf["retrieved_vs_applied_audit"]["deterministically_corroborated_technique_ids"],
            )
            self.assertEqual(enf["validation_layers"]["listening_evidence"]["status"], "untested_no_audio")

            ctx = studio.critique_context(rid, cid, "semantic")
            self.assertIn("method_enforcement", ctx)

            # After creator records actual listening outcome, evaluate_candidate reflects creator_reported audio layer!
            studio.feedback(
                rid,
                cid,
                ph,
                {"liked": ["Dry pocket landing"], "change": [], "keep": ["Signed the voucher."], "notes": "Auditioned take"},
                outcome={"status": "creator_reported", "description": "Clear baritone pocket on take 1", "reference": "local-audition-1"},
            )
            updated_enf = studio.evaluate_candidate(rid, cid)
            self.assertEqual(updated_enf["validation_layers"]["listening_evidence"]["status"], "creator_reported")


if __name__ == "__main__":
    unittest.main()
