"""Unit tests for SWE-146 Increment 4 & SWE-152 Increment 3: genre-language & phonological reference analysis."""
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
            "Billed me for the wait. (PAID IN FULL!)\n"
            "(HOLD THAT!)\n\n"
            "[Chorus]\n"
            "(Sign the crimson ticket in the rain)\n"
            "(Fold the silver docket on the train)\n"
        )
        profile = extract_structural_reference_profile(synthetic_lyrics)
        serialized = json.dumps(profile).casefold()
        for canary in ("calibrated", "velvet", "lantern", "radiator", "crimson", "docket", "nickel", "paid"):
            self.assertNotIn(canary, serialized)

        self.assertEqual(profile["section_structure"]["explicit_section_count"], 2)
        self.assertEqual(profile["section_structure"]["section_label_evidence"], "explicit_brackets")
        self.assertGreater(profile["rhyme_architecture"]["end_rhyme_line_share"], 0.5)
        self.assertGreater(profile["rhyme_architecture"]["internal_rhyme_line_share"], 0.0)
        self.assertGreater(profile["lexical_composition"]["content_word_share"], 0.4)
        self.assertTrue(profile["vocal_arrangement_and_affordances"]["full_parenthetical_passage_detected"])
        self.assertGreater(profile["vocal_arrangement_and_affordances"]["inline_parenthetical_line_share"], 0.0)
        self.assertGreater(profile["vocal_arrangement_and_affordances"]["standalone_parenthetical_line_share"], 0.0)
        self.assertLess(profile["punchline_and_payoff_architecture"]["stanza_final_compression_ratio"], 0.78)
        self.assertGreater(profile["collocation_and_phrase_construction"]["prepositional_scene_anchor_rate"], 0.0)

    def test_vowel_nucleus_height_separates_from_final_coda_and_function_stress(self):
        # Audit A2 reproducer: previously both yielded open_vowel_line_ending_share = 0.333
        high_front_lines = "I see\nI breathe\nYou speak"
        low_mid_lines = "I saw\nI rot\nYou stop"

        p_iy = extract_structural_reference_profile(high_front_lines)
        p_low = extract_structural_reference_profile(low_mid_lines)

        nuc_iy = p_iy["phonology_nuclei_and_codas"]["line_final_vowel_nucleus_distribution"]
        nuc_low = p_low["phonology_nuclei_and_codas"]["line_final_vowel_nucleus_distribution"]

        self.assertEqual(nuc_iy["high_front_iy"], 1.0)
        self.assertEqual(nuc_iy["low_mid_monophthong"], 0.0)
        self.assertEqual(nuc_low["high_front_iy"], 0.0)
        self.assertEqual(nuc_low["low_mid_monophthong"], 1.0)

        # Coda separation: 'see' (open), 'breathe' (fricative DH), 'speak' (voiceless stop K)
        coda_iy = p_iy["phonology_nuclei_and_codas"]["line_final_coda_distribution"]
        self.assertAlmostEqual(coda_iy["open_syllable_no_coda"], 0.333, places=2)
        self.assertAlmostEqual(coda_iy["fricative_or_consonant_cluster"], 0.333, places=2)
        self.assertAlmostEqual(coda_iy["voiceless_stop_or_affricate"], 0.333, places=2)

        # Function words 'I' and 'You' suppressed in metrical content stress (1 content word per line -> 1.0!)
        self.assertEqual(p_iy["prosody_syllables_and_stress"]["content_word_metrical_stresses_per_line_mean"], 1.0)
        self.assertGreater(
            p_iy["prosody_syllables_and_stress"]["primary_stresses_per_line_mean"],
            p_iy["prosody_syllables_and_stress"]["content_word_metrical_stresses_per_line_mean"],
        )

        # Conditional high-front /i:/ caution triggers on p_iy, not p_low
        self.assertTrue(
            p_iy["vocal_delivery_compatibility"]["profiles"]["extreme_metal_harsh_scream"]["conditional_high_front_iy_caution"]
        )
        self.assertFalse(
            p_low["vocal_delivery_compatibility"]["profiles"]["extreme_metal_harsh_scream"]["conditional_high_front_iy_caution"]
        )

    def test_spanish_lexicon_override_flexible_metal_setup_payoff_and_repetition_modes(self):
        # Spanish CMUdict override ('feria' = 2 syl, 'calle' = 2 syl) + high phonology confidence
        es_text = "Contando la feria en la calle\nFirme en el jale de madrugada"
        p_es = extract_structural_reference_profile(es_text)
        self.assertGreaterEqual(p_es["prosody_syllables_and_stress"]["lexicon_override_hit_count"], 2)
        self.assertEqual(p_es["prosody_syllables_and_stress"]["spanish_phonology_confidence"], "high_lexicon_or_tilde")
        self.assertGreater(p_es["semantic_and_imagery_distribution"]["work_money_and_momentum_share"], 0.0)

        # Audit A3: Extended setup + compact percussive payoff (Shadow Moses style) scores strongly for harsh vocals
        mixed_metal = (
            "Dragging rusted iron cables across the splintered concrete floor tonight\n"
            "Watching every hollow promise fracture underneath the weight we bore\n"
            "Sever the wire!\n"
        )
        p_metal = extract_structural_reference_profile(mixed_metal)
        self.assertEqual(
            p_metal["syntax_enjambment_and_phrase_boundaries"]["setup_to_payoff_contrast_profile"],
            "extended_setup_compact_payoff",
        )
        self.assertGreaterEqual(
            p_metal["vocal_delivery_compatibility"]["profiles"]["extreme_metal_harsh_scream"]["affordance_score"],
            0.75,
        )

        # Deliberate bounded chorus repetition vs degenerate 'stop stop stop'
        bounded_hook = (
            "Cut through the static on the midnight road\n"
            "Leave the rusted weight inside the undertow\n"
            "Cut through the static on the midnight road\n"
        )
        p_hook = extract_structural_reference_profile(bounded_hook)
        self.assertTrue(p_hook["syntax_enjambment_and_phrase_boundaries"]["deliberate_bounded_repetition_detected"])
        self.assertFalse(p_hook["syntax_enjambment_and_phrase_boundaries"]["degenerate_single_token_warning"])

        p_degen = extract_structural_reference_profile("stop stop stop stop\nstop stop stop stop")
        self.assertTrue(p_degen["syntax_enjambment_and_phrase_boundaries"]["degenerate_single_token_warning"])
        self.assertLess(
            p_degen["vocal_delivery_compatibility"]["profiles"]["extreme_metal_harsh_scream"]["affordance_score"],
            0.40,
        )

    def test_text_vs_audio_boundaries_and_line_not_equated_with_bar(self):
        lyrics = "Cold steel quiet on the boulevard tonight\nSin mirar atrás seguimos la otra noche"
        prof_text_only = extract_structural_reference_profile(lyrics)
        self.assertFalse(prof_text_only["line_to_bar_alignment"]["equate_line_with_bar"])
        self.assertEqual(prof_text_only["line_to_bar_alignment"]["status"], "unverified_from_text")
        self.assertTrue(prof_text_only["lexical_composition"]["bilingual_song_detected"])
        self.assertGreater(prof_text_only["prosody_syllables_and_stress"]["spanish_synalepha_merge_count"], 0)
        self.assertFalse(prof_text_only["vocal_delivery_compatibility"]["audio_aligned_performance_verified"])
        audio_req = prof_text_only["measurement_boundaries"]["audio_or_aligned_performance_required"]
        self.assertEqual(audio_req["sung_melody_f0_pitch_contour"], "not_measurable_from_text")
        self.assertEqual(audio_req["vibrato_depth_and_rate"], "not_measurable_from_text")
        self.assertEqual(audio_req["microtiming_pocket_offset_ms"], "not_measurable_from_text")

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
