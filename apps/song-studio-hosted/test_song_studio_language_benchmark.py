"""Unit tests for SWE-152 Increment 6: held-out linguistic & method-enforcement benchmark."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

from song_studio_language_benchmark import BENCHMARK_SCHEMA, run_heldout_language_benchmark


class HeldOutLanguageBenchmarkTests(unittest.TestCase):
    def test_heldout_retrieval_contrastive_scenarios_and_honest_audio_boundary(self):
        report = run_heldout_language_benchmark(ROOT)
        self.assertEqual(report["schema"], BENCHMARK_SCHEMA)
        self.assertEqual(report["lexicon_coverage"]["covered_tradition_count"], 14)

        ret = report["heldout_retrieval_metrics"]
        self.assertEqual(ret["positive_intent_recall"], 1.0)
        self.assertEqual(ret["negative_control_exclusion_rate"], 1.0)
        self.assertEqual(ret["context_budget_compliance_rate"], 1.0)
        self.assertTrue(ret["customer_private_data_exclusion_verified"])
        self.assertLess(ret["mean_warm_latency_ms"], 120.0)

        comp = report["baseline_vs_swe152_contrastive_evaluation"]
        self.assertEqual(comp["scenario_count"], 10)
        self.assertEqual(comp["swe152_discrimination_rate"], 1.0)
        self.assertGreaterEqual(comp["improvement_delta"], 0.70)

        ev = report["evidence_layer_separation"]
        self.assertEqual(ev["actual_listening_evidence"], "untested_no_audio")
        self.assertFalse(ev["better_audio_claimed"])


if __name__ == "__main__":
    unittest.main()
