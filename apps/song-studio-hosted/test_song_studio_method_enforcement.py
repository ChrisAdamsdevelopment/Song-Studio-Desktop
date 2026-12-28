"""Unit tests for SWE-152 Increment 4: founder songwriting method enforcement contracts."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from song_studio_method_enforcement import (
    FOUNDER_METHOD_CONTRACTS,
    build_drafting_method_plan,
    evaluate_candidate_method_application,
    list_founder_methods,
)
from song_studio_reference_features import extract_structural_reference_profile


class MethodEnforcementTests(unittest.TestCase):
    def test_all_eleven_founder_methods_registered_and_linked(self):
        methods = list_founder_methods()
        self.assertEqual(len(methods), 11)
        self.assertEqual(len(FOUNDER_METHOD_CONTRACTS), 11)

    def test_short_horizon_posture_does_not_force_theme_or_diss(self):
        battle=build_drafting_method_plan("Competitive freestyle rap, sharp attacks, no narrative")
        self.assertEqual(battle["composition_posture"]["mode"],"short_horizon_associative")
        self.assertTrue(battle["composition_posture"]["competitive"])
        self.assertNotIn("method-04-thematic-anecdotal-montage",
                         {m["id"] for m in battle["active_founder_methods"]})
        opened=build_drafting_method_plan("Open freestyle rap with dexterous delivery")
        self.assertFalse(opened["composition_posture"]["competitive"])
        anchored=build_drafting_method_plan("Freestyle rap with sustained emotional continuity")
        self.assertEqual(anchored["composition_posture"]["mode"],"anchored_continuity")
        excluded=build_drafting_method_plan("Narrative country ballad. Avoid freestyle rap")
        self.assertNotIn("composition_posture",excluded)

    def test_reference_directed_plan_requires_receipt_or_explicit_skip(self):
        blocked_plan = build_drafting_method_plan(
            "Write an original dark metalcore anthem inspired by a reference song's setup-to-payoff cadence",
            mode="compose",
        )
        self.assertTrue(blocked_plan["reference_directed"])
        self.assertFalse(blocked_plan["reference_accountability_gate"]["compliant"])

        skipped_plan = build_drafting_method_plan(
            "Write an original dark metalcore anthem inspired by a reference song's setup-to-payoff cadence",
            mode="compose",
            reference_skip_reason="Reference track unavailable in LRCLIB; applying abstract setup-to-payoff contrast directly.",
        )
        self.assertTrue(skipped_plan["reference_accountability_gate"]["compliant"])

        prof = extract_structural_reference_profile("Long setup across the rusted floor tonight\nSever the wire!")
        receipt_plan = build_drafting_method_plan(
            "Write an original dark metalcore anthem inspired by a reference song",
            mode="compose",
            reference_receipt={"structural_profile": prof, "receipt_sha256": "abc12345"},
        )
        self.assertTrue(receipt_plan["reference_accountability_gate"]["compliant"])

    def test_retrieval_does_not_prove_application_and_three_layers_stay_separate(self):
        # Retrieved Spanglish + parenthetical techniques, but candidate applies neither
        uncorroborated = evaluate_candidate_method_application(
            "Sarcastic rap verse exposing hypocrisy with humor and defiant understatement",
            {
                "title": "Clean Receipt",
                "lyrics": (
                    "[Verse 1]\n"
                    "He blessed the sobriety banquet with champagne on his cuff\n"
                    "Yet billed the charity ledger just to call the auditor's bluff\n"
                    "Signed the voucher.\n"
                ),
                "style": "Dry 92 BPM boom-bap pocket, laid-back snare ghost notes, close-mic baritone rap delivery.",
                "exclude": "singing, stadium reverb",
            },
            retrieved_technique_ids=[
                "tech-rhetoric-mirrored-hypocrisy-satire",
                "tech-notation-parenthetical-secondary-passage",
                "tech-lexicon-spanglish-code-switching",
            ],
            declared_applied_techniques=["tech-rhetoric-mirrored-hypocrisy-satire"],
            model_critique_reviews=[{"dimension": "semantic", "recommendation": "retain"}],
        )
        audit = uncorroborated["retrieved_vs_applied_audit"]
        self.assertFalse(audit["retrieval_proves_application"])
        self.assertIn("tech-rhetoric-mirrored-hypocrisy-satire", audit["deterministically_corroborated_technique_ids"])
        self.assertIn("tech-notation-parenthetical-secondary-passage", audit["retrieved_but_uncorroborated_in_text_ids"])
        self.assertIn("tech-lexicon-spanglish-code-switching", audit["retrieved_but_uncorroborated_in_text_ids"])

        layers = uncorroborated["validation_layers"]
        self.assertEqual(layers["deterministic_checks"]["violation_count"], 0)
        self.assertEqual(layers["model_critique"]["recorded_review_count"], 1)
        self.assertEqual(layers["listening_evidence"]["status"], "untested_no_audio")
        self.assertFalse(layers["listening_evidence"]["better_audio_claimed"])

    def test_catches_didactic_hypocrisy_caps_wall_axis_confusions_and_reference_leak(self):
        bad = evaluate_candidate_method_application(
            "Sarcastic rap verse exposing hypocrisy inspired by a reference track",
            {
                "title": "Moral Lecture",
                "lyrics": (
                    "[Verse 1]\n"
                    "HE IS A HYPOCRITE WHO PREACHES WHAT HE DON'T PRACTICE\n"
                    "THAT'S HYPOCRISY AND SOCIETY IS SO CORRUPT\n"
                    "LISTEN TO THIS (whispered softly with echo)\n"
                    "EVERY LINE IS SOLID SHOUTED CAPS HERE\n"
                ),
                "style": "Explosive vocal timbre, pinch tritone harmonics, sound like Famous Artist.",
                "exclude": "ad-libs, backing vocals",
            },
            forbidden_terms=["Famous Artist"],
        )
        self.assertEqual(bad["overall_status"], "blocked_by_violation")
        res = bad["founder_method_results"]
        self.assertEqual(res["method-01-behavioral-hypocrisy-subtext"]["status"], "warning")
        self.assertEqual(res["method-07-parentheses-performed-secondary-words"]["status"], "violated")
        self.assertEqual(res["method-08-conditional-uppercase-emphasis"]["status"], "warning")
        self.assertEqual(res["method-10-reference-informed-zero-copy"]["status"], "violated")

        # Also check descriptor axis confusion ('explosive vocal timbre') when Exclude is clean
        axis_only = evaluate_candidate_method_application(
            "Heavy groove metal verse",
            {
                "title": "Iron Weld",
                "lyrics": "[Verse 1]\nSplinter the rusted frame\nSever every wire",
                "style": "Heavy groove metal, explosive vocal timbre, tight palm-muted chugs.",
                "exclude": "80s melodic shred solo",
            },
        )
        self.assertEqual(
            axis_only["founder_method_results"]["method-09-joint-genre-lyrics-vocals-production"]["status"],
            "warning",
        )

    def test_rhyme_or_contrast_is_not_proof_of_punchline_quality(self):
        receipt=evaluate_candidate_method_application(
            "Competitive freestyle battle rap, hard punchlines",
            {"title":"Unproven","lyrics":"[Verse]\nBright light at night but I sit tight\nI might write, alright\nEnjoy your day",
             "style":"Hard trap beat with punchy kick and sub.","exclude":""})
        result=receipt["founder_method_results"]["method-02-misdirection-juxtaposition-punchlines"]
        self.assertEqual(result["status"],"advisory")
        self.assertFalse(result["evidence"]["artistic_impact_verified"])
        self.assertTrue(result["evidence"]["qualified_review_required"])

    def test_revision_enforces_strong_line_and_parenthetical_geometry_preservation(self):
        source = (
            "[Verse 1]\n"
            "Dragging rusted cables across the concrete floor\n"
            "(SEVER THE WIRE!)\n"
            "Counted every fracture underneath the weight we bore\n"
            "Hold the line at the iron gate\n"
        )
        # Silent standalone -> inline collapse + discarding >=66% of lines triggers warnings
        flattened_rewrite = evaluate_candidate_method_application(
            "Tighten line 3 rhyme without rewriting the verse",
            {
                "title": "Rewritten",
                "lyrics": (
                    "[Verse 1]\n"
                    "Brand new opening line (SEVER THE WIRE!)\n"
                    "Completely different second line\n"
                    "Unrelated third line\n"
                    "Hold the line at the iron gate\n"
                ),
                "style": "Heavy groove metal, dry low harsh vocals, palm-muted chugs.",
                "exclude": "",
            },
            mode="revise",
            source_lyrics=source,
            protected_lines=["Hold the line at the iron gate"],
        )
        res = flattened_rewrite["founder_method_results"]
        self.assertEqual(res["method-07-parentheses-performed-secondary-words"]["status"], "warning")
        self.assertEqual(res["method-11-targeted-revision-line-preservation"]["status"], "warning")

        # Surgical repair preserving strong lines & standalone parenthetical geometry passes cleanly
        surgical = evaluate_candidate_method_application(
            "Tighten line 3 rhyme without rewriting the verse",
            {
                "title": "Surgical",
                "lyrics": (
                    "[Verse 1]\n"
                    "Dragging rusted cables across the concrete floor\n"
                    "(SEVER THE WIRE!)\n"
                    "Watched the iron fracture behind the bolted door\n"
                    "Hold the line at the iron gate\n"
                ),
                "style": "Heavy groove metal, dry low harsh vocals, palm-muted chugs.",
                "exclude": "",
            },
            mode="revise",
            source_lyrics=source,
            protected_lines=["Hold the line at the iron gate"],
        )
        self.assertEqual(surgical["overall_status"], "clean")
        self.assertEqual(
            surgical["founder_method_results"]["method-11-targeted-revision-line-preservation"]["status"],
            "satisfied",
        )


if __name__ == "__main__":
    unittest.main()
