"""Unit tests for SWE-152 Increment 2: structured musical lexicon & regional/faceted checks."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from song_studio_lexicon import (
    LEXICON_SCHEMA,
    SUPPORTED_TRADITIONS,
    check_lyric_language_authenticity,
    load_musical_lexicon,
    lookup_lexicon,
    suggest_contextual_vocabulary_and_rhymes,
)


class MusicalLexiconTests(unittest.TestCase):
    def test_all_fourteen_traditions_and_supplemental_facets_validated(self):
        lex = load_musical_lexicon()
        self.assertEqual(lex["schema"], LEXICON_SCHEMA)
        self.assertEqual(set(lex["covered_traditions"]), set(SUPPORTED_TRADITIONS))
        self.assertGreaterEqual(lex["entry_count"], 40)

        feria = lookup_lexicon("feria", language="es-mx")[0]
        self.assertEqual(feria["pronunciation"]["syllables"], 2)
        self.assertTrue(feria["pronunciation"]["cmudict_anglicized_override"])
        self.assertEqual(feria["rhyme"]["assonant_vowel_family"], "E-A")
        self.assertEqual(feria["meaning_type"], "dual_literal_and_idiomatic")
        self.assertEqual(feria["evidence_status"], "verified_fact")
        self.assertIn("recorded_date", feria["provenance"])

        bare = lookup_lexicon("bare", genre="uk_drill")[0]
        self.assertIn("AUTO-ANTONYM TRAP", bare["ambiguity"])
        self.assertEqual(bare["region"], "uk-london-mle")

        pagan = lookup_lexicon("pagan", genre="grime")[0]
        self.assertIn("CRITICAL", pagan["ambiguity"])

        phat = lookup_lexicon("phat")[0]
        self.assertEqual(phat["datedness"], "legacy")

    def test_semantic_intent_vocal_effect_phonetic_and_negative_mature_queries(self):
        # 1. "aggressive double-time rap ad-lib"
        adlibs = lookup_lexicon("aggressive double-time rap ad-lib")
        self.assertTrue(adlibs)
        top_ids = {x["id"] for x in adlibs[:3]}
        self.assertIn("lex-hh-brrt", top_ids)
        self.assertIn("double_time_burst", adlibs[0]["performance_associations"]["vocal_effect_cues"])

        # 2. "Mexican trap metaphor for betrayal"
        betrayal = lookup_lexicon("Mexican trap metaphor for betrayal")
        self.assertTrue(betrayal)
        betrayal_ids = {x["id"] for x in betrayal[:4]}
        self.assertTrue({"lex-mx-doble-cara", "lex-lat-punal-espalda"} & betrayal_ids)

        # 3. "funny insult" & "introspective metaphor"
        insults = lookup_lexicon("funny insult")
        self.assertTrue({"lex-hh-benchwarmer", "lex-uk-wasteman", "lex-hh-cardboard"} & {x["id"] for x in insults[:4]})

        introspective = lookup_lexicon("introspective metaphor")
        self.assertTrue({"lex-gen-rearview", "lex-gen-static", "lex-mx-madrugada"} & {x["id"] for x in introspective[:4]})

        # 4. Desired vocal effects ("staccato chop", "breathy hook") & phonetic IPA key
        chops = lookup_lexicon("staccato chop")
        self.assertTrue({"lex-lat-na-vocable", "lex-hh-brrt", "lex-gen-static"} & {x["id"] for x in chops[:4]})

        breathy = lookup_lexicon("breathy hook")
        self.assertTrue({"lex-mx-madrugada", "lex-gen-rearview", "lex-gen-static"} & {x["id"] for x in breathy[:4]})

        ipa_hits = lookup_lexicon("", phonetic_key="/'fe.ɾja/")
        self.assertEqual(ipa_hits[0]["id"], "lex-mx-feria")

        # 5. Negative control: juvenile meme slang excluded in mature/somber queries
        mature_hits = lookup_lexicon("somber mature grief hip hop", mature_context=True)
        self.assertNotIn("lex-caut-rizz-meme", {x["id"] for x in mature_hits})
        rizz_blocked = lookup_lexicon("rizz", mature_context=True)
        self.assertEqual(rizz_blocked, [])

    def test_never_forces_slang_on_clean_standard_lyrics(self):
        clean_trap = (
            "[Verse 1]\n"
            "Midnight rain against the windshield glass\n"
            "Counted every mile we had to pass\n"
            "Kept my promise when the lights went low\n"
        )
        res = check_lyric_language_authenticity(
            clean_trap,
            target_genre="atlanta_southern_trap",
            target_region="us-south-atlanta",
        )
        self.assertFalse(res["forced_slang_required"])
        self.assertEqual(res["summary_status"], "clean")
        self.assertEqual(res["findings"], [])

    def test_detects_forced_dialect_collisions_juvenile_mismatch_and_cluster_friction(self):
        # Forced eye-dialect caricature
        caricature = check_lyric_language_authenticity("I wuz walkin' down dat street wit dem folks fer sho'")
        self.assertIn("forced_eye_dialect_caricature", {f["code"] for f in caricature["findings"]})

        # Cross-regional collision: UK London MLE + Atlanta Southern trap in one voice
        collision = check_lyric_language_authenticity(
            "Out in the ends with the mandem\n"
            "Locked in with my twin out the bando, no cap"
        )
        self.assertIn("cross_regional_slang_collision", {f["code"] for f in collision["findings"]})

        # Juvenile meme slang in mature/somber context
        juvenile = check_lyric_language_authenticity(
            "Standing by the headstone thinking bout unspoken rizz and skibidi nights",
            target_genre="hip_hop",
            mature_context=True,
        )
        self.assertIn("unsuitable_juvenile_meme_register", {f["code"] for f in juvenile["findings"]})

        # Spanish/Latin hook consonant-cluster transition friction ('del trap al trono')
        cluster = check_lyric_language_authenticity(
            "Del trap al trono siempre firme por el tren",
            target_genre="latin_trap",
            target_language="es-mx",
        )
        self.assertIn("consonant_cluster_hook_friction_advisory", {f["code"] for f in cluster["findings"]})

        # Slang stuffing + meta-production jargon + bro-country cliché cluster
        stuffed = check_lyric_language_authenticity("Got motion and drip with the plug, no cap, finesse")
        self.assertIn("slang_stuffing_overload", {f["code"] for f in stuffed["findings"]})

        meta_and_cliche = check_lyric_language_authenticity(
            "Sitting on the tailgate with a cold beer down a dirt road\n"
            "Playing palm-muted chugs over a blastbeat"
        )
        codes = {f["code"] for f in meta_and_cliche["findings"]}
        self.assertIn("meta_production_term_in_sung_lyrics", codes)
        self.assertIn("cliche_prop_cluster", codes)

    def test_contextual_rhyme_restores_musical_vocab_spanish_assonance_and_ee_filter(self):
        # Spanish assonant rhyme on 'jale' (A-E family) matches 'calle' and 'pa'lante'
        es_sug = suggest_contextual_vocabulary_and_rhymes("jale", genre="corridos_tumbados", language="es-mx")
        terms = {r["term"]: r for r in es_sug["rhyme_suggestions"]}
        self.assertIn("calle", terms)
        self.assertEqual(terms["calle"]["syllables"], 2)
        self.assertIn("pa'lante", terms)
        self.assertEqual(terms["pa'lante"]["syllables"], 3)

        # Harsh-vocal /i:/ filter suppresses IY-nucleus rhymes on 'speak' when avoid_high_front_ee=True
        ee_filtered = suggest_contextual_vocabulary_and_rhymes(
            "speak",
            genre="extreme_metal",
            avoid_high_front_ee=True,
        )
        self.assertEqual(ee_filtered["rhyme_suggestions"], [])

        # Targeted female harsh-vocal /i:/ advisory catches trailing-consonant /i:/ ('speak', 'breathe')
        ee_check = check_lyric_language_authenticity(
            "Tear the silence when I speak\nWatch the rusted iron breathe",
            target_genre="extreme_metal",
            harsh_female_ee_check=True,
        )
        self.assertIn(
            "harsh_vocal_high_front_ee_nucleus_advisory",
            {f["code"] for f in ee_check["findings"]},
        )


if __name__ == "__main__":
    unittest.main()
