"""Unit tests for SWE-146 Increment 4: reference-informed structural & affordance analysis."""
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from song_studio_reference_features import (
    derive_reference_informed_plan,
    extract_structural_reference_profile,
)


class ReferenceFeaturesTests(unittest.TestCase):
    def test_zero_lyric_word_leakage_and_complete_feature_extraction(self):
        synthetic_lyrics = (
            "[Verse 1]\n"
            "Calibrated ledger with the velvet lantern burning\n"
            "Fabricated promises keep turning while we're learning\n"
            "Counted every nickel on the radiator grate\n"
            "Billed me for the wait.\n"
            "(HOLD THAT!)\n\n"
            "[Chorus]\n"
            "(Sign the crimson ticket in the rain)\n"
            "(Fold the silver docket on the train)\n"
        )
        profile = extract_structural_reference_profile(synthetic_lyrics)
        serialized = json.dumps(profile).casefold()
        for canary in ("calibrated", "velvet", "lantern", "radiator", "crimson", "docket", "nickel"):
            self.assertNotIn(canary, serialized)

        self.assertEqual(profile["section_structure"]["explicit_section_count"], 2)
        self.assertEqual(profile["section_structure"]["section_label_evidence"], "explicit_brackets")
        self.assertGreater(profile["rhyme_architecture"]["end_rhyme_line_share"], 0.5)
        self.assertGreater(profile["rhyme_architecture"]["internal_rhyme_line_share"], 0.0)
        self.assertGreater(profile["lexical_composition"]["content_word_share"], 0.4)
        self.assertTrue(profile["vocal_arrangement_and_affordances"]["full_parenthetical_passage_detected"])
        self.assertLess(profile["punchline_and_payoff_architecture"]["stanza_final_compression_ratio"], 0.75)

    def test_text_vs_audio_boundaries_and_line_not_equated_with_bar(self):
        lyrics = "Cold steel quiet on the boulevard tonight\nSin mirar atrás seguimos la otra noche"
        prof_text_only = extract_structural_reference_profile(lyrics)
        self.assertFalse(prof_text_only["line_to_bar_alignment"]["equate_line_with_bar"])
        self.assertEqual(prof_text_only["line_to_bar_alignment"]["status"], "unverified_from_text")
        self.assertTrue(prof_text_only["lexical_composition"]["bilingual_song_detected"])
        self.assertGreater(prof_text_only["prosody_syllables_and_stress"]["spanish_synalepha_merge_count"], 0)
        audio_req = prof_text_only["measurement_boundaries"]["audio_or_aligned_performance_required"]
        self.assertEqual(audio_req["sung_melody_f0_pitch_contour"], "not_measurable_from_text")
        self.assertEqual(audio_req["microtiming_pocket_offset_ms"], "not_measurable_from_text")

        # Multi-bar LRC intervals prove 1 written line != 1 musical bar at 140 BPM 4/4 (1 bar = 1.714s)
        synced_two_bars = "[00:01.00]First phrase here\n[00:04.45]Second phrase here\n[00:07.90]Third phrase here"
        prof_multi = extract_structural_reference_profile(
            "First phrase here\nSecond phrase here\nThird phrase here",
            synced_two_bars,
            bpm=140,
            time_signature="4/4",
        )
        self.assertFalse(prof_multi["line_to_bar_alignment"]["equate_line_with_bar"])
        self.assertEqual(prof_multi["line_to_bar_alignment"]["status"], "multi_bar_or_sub_bar_phrasing_detected")
        self.assertAlmostEqual(prof_multi["line_to_bar_alignment"]["estimated_bars_per_line"], 2.0, delta=0.15)

    def test_derive_reference_informed_plan_maps_to_techniques_with_firewall(self):
        synthetic_lyrics = (
            "[Verse 1]\n"
            "Twelve syllable setup with internal clever phrasing\n"
            "Twelve syllable mirror keeps the tension raising\n"
            "Another long setup on the corner waiting\n"
            "Short dry turn.\n"
        )
        prof = extract_structural_reference_profile(synthetic_lyrics)
        plan = derive_reference_informed_plan(
            "A reference-informed Atlanta melodic trap song with original lyrics",
            reference_profile=prof,
            forbidden_reference_terms=["Famous Artist", "Famous Track"],
        )
        self.assertIn("tech-notation-reference-structural-translation", plan["recommended_technique_ids"])
        self.assertIn("tech-vocal-atlanta-pocket-and-melodic-flow", plan["recommended_technique_ids"])
        self.assertIn("tech-prosody-rap-cadence-alternation", plan["recommended_technique_ids"])
        self.assertFalse(plan["originality_firewall"]["copy_reference_lyrics"])
        self.assertEqual(plan["originality_firewall"]["forbidden_reference_terms"], ["Famous Artist", "Famous Track"])


if __name__ == "__main__":
    unittest.main()
