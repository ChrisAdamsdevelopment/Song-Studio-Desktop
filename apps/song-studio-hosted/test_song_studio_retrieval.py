"""Unit tests for SWE-146 Increment 5: budgeted explainable hybrid retrieval."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

import music_kb
import song_studio_background
import song_studio_customer_seed
from song_studio_host_store import materialize
from song_studio_retrieval import (
    RECEIPT_SCHEMA,
    RETRIEVAL_POLICY,
    SongcraftRetrievalIndex,
    evaluate_retrieval_alternatives,
    retrieve_operational_intelligence,
)


class HybridRetrievalTests(unittest.TestCase):
    def test_budget_determinism_receipts_and_warm_cache_speed(self):
        store = music_kb.Store(ROOT)
        idx = SongcraftRetrievalIndex()
        pkt1 = retrieve_operational_intelligence(
            store,
            "Vocal stabs in thrash metal",
            "pre_draft",
            context_budget_chars=6500,
            index=idx,
        )
        t0 = time.perf_counter()
        pkt2 = retrieve_operational_intelligence(
            store,
            "Vocal stabs in thrash metal",
            "pre_draft",
            context_budget_chars=6500,
            index=idx,
        )
        warm_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(pkt1, pkt2)
        self.assertEqual(pkt1["policy"], RETRIEVAL_POLICY)
        self.assertEqual(pkt1["retrieval_receipt"]["schema"], RECEIPT_SCHEMA)
        self.assertLessEqual(pkt1["retrieval_receipt"]["budget_accounting"]["used_chars"], 6500)
        self.assertLess(warm_ms, 150.0)

        tids = [t["id"] for t in pkt1["techniques"]]
        self.assertIn("tech-chops-rhythmic-vocal-stabs-slicing", tids)
        self.assertIn("tech-chops-hybrid-genre-sampler-bridge", tids)
        self.assertTrue(pkt1["retrieval_receipt"]["budget_accounting"]["budget_trimmed_ids"])
        self.assertEqual(len(tids), len(set(tids)))

        pkt_default = retrieve_operational_intelligence(
            store,
            "Vocal stabs in thrash metal",
            "pre_draft",
            index=idx,
        )
        self.assertIn(
            "tech-notation-house-bracket-parentheses-split",
            [t["id"] for t in pkt_default["techniques"]],
        )

        rids = [r["id"] for r in pkt1["records"]]
        self.assertEqual(len(rids), len(set(rids)))
        self.assertIn("suno-sty-genre-fusion", rids)
        self.assertIn("kb-bracket-phonetics-and-sample-illusions", rids)

    def test_visibility_isolation_and_zero_private_leak_in_customer_seed(self):
        bundle = song_studio_customer_seed.build_clean_customer_bundle()
        with materialize(bundle) as (_, cust_store, _):
            pkt = retrieve_operational_intelligence(
                cust_store,
                "Deep Atlanta trap with a connected melodic flow, natural stress, and acute diacritics",
                "pre_draft",
                context_budget_chars=7000,
            )
            self.assertEqual(pkt["effective_visibility"], "shared")
            tids = [t["id"] for t in pkt["techniques"]]
            self.assertIn("tech-vocal-atlanta-pocket-and-melodic-flow", tids)
            self.assertNotIn("tech-notation-contested-diacritic-hold", tids)
            self.assertTrue(all(r["visibility"] == "shared" for r in pkt["records"]))

            serialized = json.dumps(pkt).casefold()
            for forbidden in ("on paper", "don't cut it off", "neither do we", "strip the thread", "src-triple7-", "chillpanic"):
                self.assertNotIn(forbidden, serialized)

    def test_contraindications_negations_and_contested_evidence_disclosures(self):
        store = music_kb.Store(ROOT)
        # Instrumental breakdown suppresses all vocal/lyric/duet/chop techniques
        inst = retrieve_operational_intelligence(
            store,
            "A 30-second instrumental breakdown with no vocals",
            "pre_draft",
        )
        inst_tids = {t["id"] for t in inst["techniques"]}
        self.assertIn("tech-prod-short-form-30s-bar-budget", inst_tids)
        self.assertIn("tech-prod-positive-breakdown-chug-role", inst_tids)
        self.assertFalse(
            inst_tids
            & {
                "tech-vocal-four-axis-duet-contrast",
                "tech-chops-rhythmic-vocal-stabs-slicing",
                "tech-rhetoric-mirrored-hypocrisy-satire",
                "tech-lexicon-spanglish-code-switching",
            }
        )

        # Contested diacritics query on owner store discloses warning without auto-promoting as active guidance
        diac = retrieve_operational_intelligence(
            store,
            "Rap lyrics with acute accent diacritics and IPA stress marks",
            "revise",
        )
        self.assertNotIn("tech-notation-contested-diacritic-hold", {t["id"] for t in diac["techniques"]})
        contested_ids = {d["technique_id"] for d in diac["evidence_disclosures"]["contested_or_held_methods"]}
        self.assertIn("tech-notation-contested-diacritic-hold", contested_ids)
        self.assertTrue(diac["evidence_disclosures"]["missing_audio_or_experimental_evidence"])
        self.assertTrue(diac["evidence_disclosures"]["unverified_primary_source_handles"])

    def test_incremental_index_update_and_rebuild_integrity(self):
        store = music_kb.Store(ROOT)
        idx = SongcraftRetrievalIndex().sync(store)
        self.assertTrue(idx.verify_integrity(store))
        sig_before = idx.signature

        rec = deepcopy(idx.current_records["suno-lyric-agent-method"])
        rec["revision"] = rec["revision"] + 1
        rec["content"] = rec["content"] + "\n\nIncremental update canary note."
        changed = idx.incremental_update_record(rec)
        self.assertTrue(changed)
        self.assertNotEqual(idx.signature, sig_before)
        self.assertFalse(idx.incremental_update_record(rec))

        # Rebuild restores exact disk store state
        idx.rebuild(store)
        self.assertEqual(idx.signature, sig_before)
        self.assertTrue(idx.verify_integrity(store))

    def test_background_retrieve_integrates_intelligence_and_alternatives_documented(self):
        store = music_kb.Store(ROOT)
        pkt = song_studio_background.retrieve(
            store,
            "A full secondary singer passage using parentheses",
            "pre_draft",
        )
        rids = {r["id"] for r in pkt["records"]}
        self.assertIn("suno-vocal-direction-taxonomy", rids)
        self.assertIn("suno-lyric-agent-method", rids)
        self.assertIn("operational_intelligence", pkt)
        tids = {t["id"] for t in pkt["operational_intelligence"]["techniques"]}
        self.assertIn("tech-notation-parenthetical-secondary-passage", tids)

        alts = evaluate_retrieval_alternatives()
        decisions = {x["approach"]: x["decision"] for x in alts["evaluated_approaches"]}
        self.assertEqual(
            decisions["in_memory_stat_cached_facets_bm25_aliases_and_dependency_graph"],
            "adopted_canonical_swe146",
        )
        self.assertEqual(
            decisions["external_vector_database_embeddings"],
            "deferred_unnecessary_at_measured_scale",
        )


if __name__ == "__main__":
    unittest.main()
