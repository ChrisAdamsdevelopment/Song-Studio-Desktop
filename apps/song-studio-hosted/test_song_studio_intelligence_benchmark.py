"""Unit tests for SWE-146 Increment 6: reproducible 12-query founder benchmark."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

from song_studio_intelligence_benchmark import BENCHMARK_SCHEMA, run_benchmark


class IntelligenceBenchmarkTests(unittest.TestCase):
    def test_founder_benchmark_exceeds_baseline_with_zero_private_leaks_and_zero_spend(self):
        report = run_benchmark(ROOT, context_budget_chars=12000)
        self.assertEqual(report["schema"], BENCHMARK_SCHEMA)
        summary = report["measured_summary"]
        comp = report["comparison_vs_baseline"]

        self.assertEqual(summary["query_count"], 12)
        self.assertGreaterEqual(summary["owner_mean_capability_recall"], 0.95)
        self.assertGreaterEqual(summary["customer_mean_capability_recall"], 0.95)
        self.assertGreaterEqual(summary["owner_mean_technique_precision"], 0.80)
        self.assertEqual(summary["duplicate_rate"], 0.0)
        self.assertEqual(summary["customer_private_data_exclusion_rate"], 1.0)
        self.assertEqual(summary["negative_control_clean_rate"], 1.0)
        self.assertLessEqual(summary["owner_max_context_chars"], 12000)

        self.assertIsNotNone(comp)
        self.assertGreater(comp["owner_recall_delta"], 0.50)
        self.assertGreater(comp["customer_recall_delta"], 0.65)
        self.assertGreater(comp["owner_context_chars_reduction_pct"], 70.0)
        self.assertGreater(comp["owner_warm_latency_speedup_x"], 3.0)

        by_id = {c["id"]: c for c in report["case_results"]}
        # Paired vocal stabs comparison: native in electronic trap vs hybrid bridge in thrash metal
        self.assertEqual(by_id["Q05a_vocal_stabs_trap"]["owner"]["conditioning_mode"], "conventional_idiomatic")
        self.assertEqual(
            by_id["Q05b_vocal_stabs_thrash"]["owner"]["conditioning_mode"],
            "deliberate_hybrid_with_supporting_bridge",
        )
        self.assertIn(
            "tech-chops-hybrid-genre-sampler-bridge",
            by_id["Q05b_vocal_stabs_thrash"]["owner"]["technique_ids"],
        )

        # Genre-language affordance & degenerate single-word repetition diagnostics
        self.assertIn(
            "genre_idiom_friction_narrative_prose_vs_extreme_metal",
            by_id["Q10_metal_language_affordance"]["owner"]["conflict_codes"],
        )
        self.assertIn(
            "degenerate_single_word_repetition",
            by_id["Q11_single_word_repetition_failure"]["owner"]["conflict_codes"],
        )

        # Zero paid experiments executed
        for exp in report["preregistered_audio_experiments"]:
            self.assertEqual(exp["paid_calls_executed"], 0)


if __name__ == "__main__":
    unittest.main()
