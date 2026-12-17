"""Unit tests for SWE-146 Increment 3: genre-conditioned compatibility & humanization."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from song_studio_genre_conditioning import (
    analyze_genre_conditioning,
    compare_timing_paradigms,
    inspect_lyric_vocal_affordances,
    recommend_timing_profile,
)


class GenreConditioningTests(unittest.TestCase):
    def test_vocal_stabs_in_electronic_trap_vs_thrash_metal(self):
        native = analyze_genre_conditioning("Vocal stabs in electronic trap")
        self.assertEqual(native["mode"], "conventional_idiomatic")
        self.assertIn("vocal_chops_stabs", native["detected_effects"])
        ec_native = native["effect_conditioning"][0]
        self.assertEqual(
            ec_native["2_conventional_genre_associations"]["classification"],
            "conventional_practice",
        )
        self.assertIn("tech-chops-rhythmic-vocal-stabs-slicing", native["recommended_technique_ids"])
        self.assertNotIn("tech-chops-hybrid-genre-sampler-bridge", native["recommended_technique_ids"])

        hybrid = analyze_genre_conditioning("Vocal stabs in thrash metal")
        self.assertEqual(hybrid["mode"], "deliberate_hybrid_with_supporting_bridge")
        ec_hybrid = hybrid["effect_conditioning"][0]
        self.assertEqual(
            ec_hybrid["2_conventional_genre_associations"]["classification"],
            "deliberate_hybrid_experimentation",
        )
        # All 7 required distinction layers are explicitly populated
        for key in (
            "1_requested_musical_effect",
            "2_conventional_genre_associations",
            "3_supporting_instruments_production_and_affordances",
            "4_conflicting_conditioning_signals",
            "5_prompt_wording_and_placement",
            "6_observed_model_behavior",
            "7_unverified_explanations",
        ):
            self.assertIn(key, ec_hybrid)
        # Does not prohibit uncommon combination; retrieves supporting bridge techniques & 4-arm experiment
        self.assertIn("tech-chops-rhythmic-vocal-stabs-slicing", hybrid["recommended_technique_ids"])
        self.assertIn("tech-chops-hybrid-genre-sampler-bridge", hybrid["recommended_technique_ids"])
        self.assertIn("Hypothesis only", ec_hybrid["7_unverified_explanations"])
        self.assertEqual(hybrid["proposed_controlled_experiment"]["protocol_id"], "EXP-COND-CHOP-01")
        self.assertEqual(len(hybrid["proposed_controlled_experiment"]["arms"]), 4)

    def test_detects_exclude_and_parenthetical_contradictions(self):
        blocked = analyze_genre_conditioning(
            "Vocal stabs in electronic trap",
            lyrics="[Drop]\n(whispered echoes)\nCut the line",
            exclude="vocals, singing, acoustic guitar",
        )
        self.assertEqual(blocked["mode"], "contradictory_prompt_constraints")
        codes = {c["code"] for c in blocked["conflicts"]}
        self.assertIn("exclude_blocks_requested_vocal_stabs", codes)
        self.assertIn("parenthetical_stage_direction_leak", codes)

        broad_solo = analyze_genre_conditioning(
            "30-second deathcore instrumental breakdown",
            exclude="vocals, solo",
        )
        self.assertIn(
            "broad_solo_exclusion_risks_breakdown_suppression",
            {c["code"] for c in broad_solo["conflicts"]},
        )

    def test_detects_conversational_narrative_and_single_word_affordance_mismatches(self):
        prose_metal = analyze_genre_conditioning(
            "Extreme metal guttural growls",
            target_genre="metal",
            lyrics=(
                "Yesterday I actually remembered the conversation that we probably had down by the county line\n"
                "And honestly I was wondering why the situation in our relationship never worked out fine"
            ),
        )
        codes = {c["code"] for c in prose_metal["conflicts"]}
        self.assertIn("conversational_prose_vs_harsh_metal_affordance", codes)
        self.assertIn("tech-vocal-performance-lexical-affordance", prose_metal["recommended_technique_ids"])
        self.assertEqual(prose_metal["proposed_controlled_experiment"]["protocol_id"], "EXP-AFFORD-METAL-01")

        stop_repeat = inspect_lyric_vocal_affordances(
            "stop, stop, stop, stop\nstop, stop, stop, stop",
            target_genres=("metal",),
            target_effects=("extreme_metal_harsh_vocals",),
        )
        self.assertIn(
            "degenerate_single_word_repetition",
            {c["code"] for c in stop_repeat["conflicts"]},
        )

    def test_scoped_exclusion_and_performed_response(self):
        r=analyze_genre_conditioning("Extreme metal female guttural growls and parenthesized backing response",lyrics="I won't go (SCREAM!)",exclude="opening filler ad-libs, extended intro, clean singing")
        codes={c["code"] for c in r["conflicts"]}
        self.assertNotIn("parenthetical_stage_direction_leak",codes)
        self.assertNotIn("exclude_blocks_parenthetical_secondary_vocal",codes)
        r=analyze_genre_conditioning("Extreme metal, female harsh vocals, no vocal chops",lyrics="Cut the cord (CUT!)",exclude="synthetic vocal chops")
        self.assertNotIn("vocal_chops_stabs",r["detected_effects"])
        self.assertNotIn("exclude_blocks_requested_vocal_stabs",{c["code"] for c in r["conflicts"]})
        r=analyze_genre_conditioning("Vocal chops in trap",exclude="vocals, long ballad verses")
        self.assertIn("exclude_blocks_requested_vocal_stabs",{c["code"] for c in r["conflicts"]})

    def test_humanization_vs_random_jitter_vs_machine_tight_quantization(self):
        comp = compare_timing_paradigms()
        self.assertEqual(
            set(comp["paradigms"]),
            {
                "structured_expressive_humanization",
                "independent_random_timing_jitter",
                "intentional_machine_tight_quantization",
            },
        )
        jitter = comp["paradigms"]["independent_random_timing_jitter"]
        self.assertEqual(jitter["idiomatic_genres"], [])
        self.assertIn("degrades", jitter["evidence"])

        human = recommend_timing_profile("neo-soul", requested_feel="humanized live drums")
        self.assertEqual(human["paradigm"], "structured_expressive_humanization")
        self.assertIn("tech-groove-structured-humanization", human["technique_ids"])

        tight = recommend_timing_profile("industrial", requested_feel="machine-tight percussion")
        self.assertEqual(tight["paradigm"], "intentional_machine_tight_quantization")
        self.assertIn("tech-groove-machine-tight-quantization", tight["technique_ids"])

        contrast = recommend_timing_profile(
            "industrial rock",
            requested_feel="humanized live drums versus intentional machine-tight industrial percussion",
        )
        self.assertEqual(contrast["paradigm"], "layered_contrast_pocket_over_tight_grid")
        self.assertIn("tech-groove-structured-humanization", contrast["technique_ids"])
        self.assertIn("tech-groove-machine-tight-quantization", contrast["technique_ids"])


if __name__ == "__main__":
    unittest.main()
