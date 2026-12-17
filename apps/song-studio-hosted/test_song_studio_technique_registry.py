"""Unit tests for SWE-146 Increment 2: functional technique registry and boundaries."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))

import music_kb
import song_studio_customer_seed
from song_studio_host_store import materialize
from song_studio_technique_registry import (
    FUNCTIONAL_DOMAINS,
    TECHNIQUE_REGISTRY_SCHEMA,
    TECHNIQUE_REGISTRY_VERSION,
    TechniqueRegressionError,
    TechniqueRegistryError,
    apply_technique_registry_update,
    bind_registry_to_store,
    default_technique_registry,
    get_technique,
    list_techniques,
    validate_technique_entry,
    validate_technique_registry,
)


class TechniqueRegistryTests(unittest.TestCase):
    def test_all_nine_functional_domains_populated_and_validated(self):
        reg = default_technique_registry()
        self.assertEqual(reg["schema"], TECHNIQUE_REGISTRY_SCHEMA)
        self.assertEqual(reg["version"], TECHNIQUE_REGISTRY_VERSION)
        covered_domains = {t["domain"] for t in reg["techniques"]}
        self.assertEqual(covered_domains, set(FUNCTIONAL_DOMAINS))
        self.assertGreaterEqual(len(reg["techniques"]), 28)

        # Every required SWE-146 domain topic has dedicated technique coverage
        ids = {t["id"] for t in reg["techniques"]}
        for expected in (
            "tech-rhetoric-mirrored-hypocrisy-satire",
            "tech-rhetoric-punchline-polysemy-callback",
            "tech-narrative-hook-anchored-montage",
            "tech-narrative-scene-chorus-pivot",
            "tech-lexicon-spanglish-code-switching",
            "tech-lexicon-corrido-narrative-ballad",
            "tech-prosody-melodic-math-stress-groups",
            "tech-prosody-anti-monotony-phrase-contour",
            "tech-vocal-performance-lexical-affordance",
            "tech-vocal-atlanta-pocket-and-melodic-flow",
            "tech-vocal-uk-drill-clipped-displacement",
            "tech-groove-structured-humanization",
            "tech-groove-machine-tight-quantization",
            "tech-chops-rhythmic-vocal-stabs-slicing",
            "tech-chops-hybrid-genre-sampler-bridge",
            "tech-prod-short-form-30s-bar-budget",
            "tech-prod-positive-breakdown-chug-role",
            "tech-notation-parenthetical-secondary-passage",
            "tech-notation-contested-diacritic-hold",
            "tech-notation-reference-structural-translation",
        ):
            self.assertIn(expected, ids)

    def test_shared_visibility_excludes_local_contested_and_private_provenance(self):
        shared_items = list_techniques(visibility="shared", include_contested=True)
        shared_ids = {t["id"] for t in shared_items}
        self.assertNotIn("tech-notation-contested-diacritic-hold", shared_ids)
        self.assertIsNone(get_technique("tech-notation-contested-diacritic-hold", visibility="shared"))
        local_item = get_technique("tech-notation-contested-diacritic-hold", visibility="all")
        self.assertIsNotNone(local_item)
        self.assertEqual(local_item["validation_status"], "contested_hold")

        # Shared projection strips local-only source provenance entries
        blob = str(shared_items).casefold()
        for forbidden in ("on paper 777", "on paper 888", "don't cut it off", "neither do we", "strip the thread", "src-triple7-"):
            self.assertNotIn(forbidden, blob)

    def test_schema_rejects_audio_overclaims_unsanitized_shared_and_broken_refs(self):
        reg = default_technique_registry()
        sample = deepcopy(reg["techniques"][0])

        # audio_proven=True without controlled_experiment must fail closed
        bad_audio = deepcopy(sample)
        bad_audio["audio_proven"] = True
        with self.assertRaises(TechniqueRegistryError):
            validate_technique_entry(bad_audio)

        # Overclaiming guaranteed accent/voice without audio proof must fail closed
        overclaim = deepcopy(sample)
        overclaim["intended_effect"] = "Delivers a guaranteed accent every single time."
        with self.assertRaises(TechniqueRegistryError):
            validate_technique_entry(overclaim)

        # Leaking filesystem path or founder marker in a shared entry must fail closed
        leaked = deepcopy(sample)
        leaked["examples"]["apply"] = r"Load private file D:\AI Music Knowledge Source\journal\secret.md"
        with self.assertRaises(TechniqueRegistryError):
            validate_technique_entry(leaked)

        # Unknown prerequisite tech-* reference in registry must fail closed
        bad_reg = deepcopy(reg)
        bad_reg["techniques"][0]["prerequisites"] = ["tech-nonexistent-dependency"]
        with self.assertRaises(TechniqueRegistryError):
            validate_technique_registry(bad_reg)

    def test_monotonic_update_and_regression_rejection(self):
        base = default_technique_registry()
        upgraded = deepcopy(base)
        upgraded["version"] = base["version"] + 1
        upgraded["techniques"][0]["revision"] += 1
        upgraded["techniques"][0]["intended_effect"] += " Preserves comedic timing."
        applied = apply_technique_registry_update(base, upgraded)
        self.assertEqual(applied["version"], 2)
        self.assertEqual(applied["techniques"][0]["revision"], 2)

        # Stale top-level version rejected
        with self.assertRaises(TechniqueRegressionError):
            apply_technique_registry_update(applied, base)

        # Content drift without incrementing technique revision rejected
        drift = deepcopy(applied)
        drift["version"] = 3
        drift["techniques"][0]["definition"] += " Drift without rev bump."
        with self.assertRaises(TechniqueRegistryError):
            apply_technique_registry_update(applied, drift)

        # Removing an active technique ID rejected
        dropped = deepcopy(applied)
        dropped["version"] = 3
        dropped["techniques"] = dropped["techniques"][1:]
        with self.assertRaises(TechniqueRegressionError):
            apply_technique_registry_update(applied, dropped)

    def test_store_binding_across_owner_customer_and_empty_classified_stores(self):
        owner_store = music_kb.Store(ROOT)
        owner_bound = bind_registry_to_store(owner_store)
        self.assertEqual(owner_bound["effective_visibility"], "all")
        owner_ids = {t["id"] for t in owner_bound["techniques"]}
        self.assertIn("tech-notation-contested-diacritic-hold", owner_ids)
        self.assertIn("tech-chops-rhythmic-vocal-stabs-slicing", owner_ids)

        bundle = song_studio_customer_seed.build_clean_customer_bundle()
        with materialize(bundle) as (_, cust_store, _):
            cust_bound = bind_registry_to_store(cust_store)
            self.assertEqual(cust_bound["effective_visibility"], "shared")
            cust_ids = {t["id"] for t in cust_bound["techniques"]}
            self.assertNotIn("tech-notation-contested-diacritic-hold", cust_ids)
            self.assertIn("tech-vocal-atlanta-pocket-and-melodic-flow", cust_ids)
            self.assertIn("tech-rhetoric-mirrored-hypocrisy-satire", cust_ids)
            self.assertIn("tech-notation-reference-structural-translation", cust_ids)
            for tech in cust_bound["techniques"]:
                self.assertEqual(tech["visibility"], "shared")
                self.assertTrue(all(r["visibility"] == "shared" for r in tech["resolved_records"]))
                self.assertTrue(all(p["visibility"] == "shared" for p in tech["source_provenance"]))

        # Synthetic negative-control store where all knowledge records have creative_retrieval=False
        empty_rows = {
            "src-1": {"id": "src-1", "type": "source", "status": "reviewed", "visibility": "local", "revision": 1},
            "songwriting-performed-language": {
                "id": "songwriting-performed-language",
                "type": "knowledge",
                "status": "reviewed",
                "visibility": "local",
                "revision": 2,
                "source_ids": ["src-1"],
                "details": {"creative_retrieval": False},
            },
        }
        empty_bound = bind_registry_to_store(SimpleNamespace(current=lambda: empty_rows))
        self.assertEqual(empty_bound["techniques"], [])


if __name__ == "__main__":
    unittest.main()
