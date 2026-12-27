"""Reproducible regressions for retrieval routing, corroboration honesty, plan alignment,
and the operational production knowledge path (2026-12-26).

Covers all diagnosed failure modes and all 8 verification scenarios:
1. Actual rejected EDM brief (negative genre mentions, metal leakage, core displacement, false corroboration).
2. Solo blues-influenced EDM vocal direction (no choir/opera/duet bleed).
3. Contemporary house with 'breakdown' / 'motif' / 'half-time' / 'synth stabs' (no metal chug or foreign lexicon leak).
4. Bass music and dubstep (sub/midrange ownership + bass/synth interaction without metal leakage).
5. Intentional EDM/trap fusion (preserves legitimate cross-genre fusion and flexibility).
6. Metal with an EDM exclusion (routes to metal, excludes EDM/fusion, corroborates real metal techniques).
7. Lyric revision changing the vocal chop phrase (detects stale plan alignment & Studio intent.avoid/JSON-key leaks).
8. Generic style prompt passing format checks without real production decisions.
"""
import tempfile
import unittest
from pathlib import Path

import music_kb
from song_studio import Studio, knowledge_pins, make_manifest, validate
from song_studio_background import classify, retrieve as bg_retrieve
from song_studio_genre_conditioning import analyze_genre_conditioning, detect_genres
from song_studio_method_enforcement import evaluate_candidate_method_application
from song_studio_production_path import (
    PRODUCTION_METHOD_INTAKE_SCHEMA,
    PRODUCTION_PATH_SCHEMA,
    list_production_dimensions,
    validate_production_method_intake,
)
from song_studio_retrieval import retrieve_operational_intelligence


REJECTED_EDM_BRIEF = (
    "Modern dark deep/melodic club house at 124 BPM, F minor, groove-first sub-bass and short bass stabs, "
    "withheld drop motif, sparse solo blues/gospel-influenced female vocal with chopped vocal phrase 'Tell the sun', "
    "strictly NO 90s techno, NOT metal guitars, avoid dubstep brostep wobble, no choir or opera vibrato, "
    "60-second short-form highlight with filtered breakdown before drop."
)

REJECTED_EDM_STYLE = (
    "Modern dark deep melodic club house; 124 BPM 4/4 swung 16th groove with half-time pre-drop subdivision feel; "
    "tight short-decay kick, mono sub bass ducking around kick with muted bass pluck reply and withheld synth lead motif on drop; "
    "solo dark alto blues-influenced female vocal, close breathy onset opening into brief gritty peak, sparse chopped vocal pickup; "
    "8-bar filtered breakdown subtracting kick and sub before punchy drop release; "
    "centered mono sub separated from midrange vocal and warm subtle saturation"
)

REJECTED_EDM_LYRICS = (
    "[Intro]\n"
    "[Arrangement: Filtered kick and sub pulse]\n"
    "[Vocal: Solo dark alto female]\n"
    "[Vocal Delivery: Close, breathy, laid-back behind the beat]\n"
    "Tell the sun to wait\n"
    "[Build]\n"
    "[Arrangement: Rising filter sweep, kick and sub subtract before drop]\n"
    "[Vocal: Chopped rhythmic vocal stab]\n"
    "Tell-tell-tell the sun\n"
    "[Drop]\n"
    "[Arrangement: Full sub-bass groove, withheld synth motif enters]\n"
    "Tell the sun to wait\n"
)


HERE = Path(__file__).resolve().parent
CORPUS_ROOT = HERE.parents[3]


class ProductionPathRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = music_kb.Store(CORPUS_ROOT)
        cls.pins = knowledge_pins(CORPUS_ROOT)

    def test_01_rejected_edm_brief_blocks_negative_genres_metal_leak_and_false_corroboration(self):
        genres, tasks, instrumental, _ = classify(REJECTED_EDM_BRIEF)
        self.assertIn("edm", genres)
        self.assertNotIn("metal", genres)
        self.assertFalse(instrumental)

        gc_genres = detect_genres(REJECTED_EDM_BRIEF)
        self.assertIn("edm", gc_genres)
        self.assertNotIn("metal", gc_genres)
        self.assertNotIn("opera", gc_genres)

        bg = bg_retrieve(self.store, REJECTED_EDM_BRIEF, "pre_draft")
        card_ids = [r["id"] for r in bg["records"]]
        self.assertNotIn("kb-genre-metal-sonic-dna-playbook", card_ids)
        self.assertIn("kb-genre-edm-bass-drop-playbook", card_ids)
        # Essential foundational methods must not be displaced by optional cards
        self.assertIn("suno-sty-producer-brief", card_ids)
        self.assertIn("suno-sty-field-allocation", card_ids)

        op = bg.get("operational_intelligence", {})
        tech_ids = [t["id"] for t in op.get("techniques", [])]
        self.assertNotIn("tech-prod-positive-breakdown-chug-role", tech_ids)
        self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", tech_ids)
        self.assertNotIn("tech-vocal-metal-clean-harsh-exchange", tech_ids)
        self.assertIn("tech-prod-low-end-sub-midrange-ownership", tech_ids)

        # Method enforcement must NEVER corroborate metal techniques on non-metal EDM
        audit_pool = list(dict.fromkeys(tech_ids + [
            "tech-prod-metal-motif-interlock-and-intervals",
            "tech-prod-positive-breakdown-chug-role",
            "tech-vocal-metal-clean-harsh-exchange",
        ]))
        enf = evaluate_candidate_method_application(
            REJECTED_EDM_BRIEF,
            {
                "title": "Tell the Sun",
                "lyrics": REJECTED_EDM_LYRICS,
                "style": REJECTED_EDM_STYLE,
                "exclude": "90s techno, metal guitars, dubstep wobble, choir, opera vibrato",
            },
            retrieved_technique_ids=audit_pool,
        )
        rva = enf["retrieved_vs_applied_audit"]
        corroborated = set(rva["deterministically_corroborated_technique_ids"])
        self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", corroborated)
        self.assertNotIn("tech-prod-positive-breakdown-chug-role", corroborated)
        self.assertNotIn("tech-vocal-metal-clean-harsh-exchange", corroborated)
        # Distinct status buckets: applicable vs inapplicable + experimentally_validated
        self.assertIn("inapplicable_technique_ids", rva)
        self.assertIn("tech-prod-metal-motif-interlock-and-intervals", rva["inapplicable_technique_ids"])
        self.assertEqual(rva.get("experimentally_validated_technique_ids"), [])

    def test_02_solo_blues_influenced_edm_vocal_direction_preserves_solo_vocal_and_excludes_choir_opera(self):
        brief = (
            "124 BPM dark deep melodic house with a solo dark alto blues-and-gospel-influenced female vocal, "
            "close breathy onset, pitch scoop, brief gritty catch on peak word, delayed vibrato release; "
            "NOT choir, no mass harmony, no organ-driven church backing, avoid operatic vibrato and no duet."
        )
        genres, tasks, instrumental, _ = classify(brief)
        self.assertIn("edm", genres)
        self.assertNotIn("duet", tasks)
        self.assertNotIn("metal", genres)
        self.assertNotIn("opera", detect_genres(brief))

        bg = bg_retrieve(self.store, brief, "pre_draft")
        card_ids = [r["id"] for r in bg["records"]]
        self.assertIn("suno-sty-vocal-performer-profile", card_ids)
        self.assertIn("suno-sty-producer-brief", card_ids)
        self.assertIn("kb-genre-edm-bass-drop-playbook", card_ids)
        self.assertNotIn("suno-vocal-direction-taxonomy", card_ids)
        self.assertNotIn("kb-genre-metal-sonic-dna-playbook", card_ids)

        op = bg.get("operational_intelligence", {})
        tech_ids = [t["id"] for t in op.get("techniques", [])]
        self.assertIn("tech-vocal-expressive-inflection-and-layering", tech_ids)
        self.assertNotIn("tech-prod-positive-breakdown-chug-role", tech_ids)
        self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", tech_ids)

    def test_03_contemporary_house_with_breakdown_motif_and_synth_stabs_blocks_metal_and_foreign_slang(self):
        brief = (
            "Contemporary groove-first club house at 126 BPM, F minor, tight kick and sub-bass pocket, "
            "short damped synth stabs answering in bass gaps, filtered 8-bar breakdown with half-time snare lift, "
            "withheld drop motif, sparse nocturnal late-night vocal hook."
        )
        pkt = retrieve_operational_intelligence(self.store, brief, "pre_draft", context_budget_chars=9000)
        tech_ids = [t["id"] for t in pkt["techniques"]]
        self.assertNotIn("tech-prod-positive-breakdown-chug-role", tech_ids)
        self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", tech_ids)
        self.assertNotIn("tech-prod-short-form-30s-bar-budget", tech_ids)
        self.assertIn("tech-prod-low-end-sub-midrange-ownership", tech_ids)
        # Must not inject Spanish/regional slang into an English house brief
        lex_ids = [x["id"] for x in pkt["lexicon_entries"]]
        self.assertNotIn("lex-mx-madrugada", lex_ids)
        self.assertFalse(any(x["language"].startswith("es") for x in pkt["lexicon_entries"]))

    def test_04_bass_music_and_dubstep_retrieves_low_end_and_halftime_without_metal(self):
        brief = (
            "Heavy modern dubstep and bass music at 140 BPM with Beat-3 half-time snare, "
            "clean centered mono sub bass under growling midrange FM/wavetable synth calls, "
            "filtered pre-drop silence vacuum and sparse hype vocal shout."
        )
        bg = bg_retrieve(self.store, brief, "pre_draft")
        card_ids = [r["id"] for r in bg["records"]]
        self.assertIn("kb-genre-edm-bass-drop-playbook", card_ids)
        self.assertIn("suno-sty-producer-brief", card_ids)
        self.assertNotIn("kb-genre-metal-sonic-dna-playbook", card_ids)

        tech_ids = [t["id"] for t in bg.get("operational_intelligence", {}).get("techniques", [])]
        self.assertIn("tech-prod-low-end-sub-midrange-ownership", tech_ids)
        self.assertIn("tech-groove-halftime-locked-clock", tech_ids)
        self.assertNotIn("tech-prod-positive-breakdown-chug-role", tech_ids)
        self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", tech_ids)

    def test_05_intentional_edm_trap_fusion_preserves_legitimate_fusion_and_flexibility(self):
        brief = (
            "Intentional EDM and Southern trap fusion at 144 BPM: festival hybrid electronic trap drop "
            "blending heavy 808 glides and trap hi-hat triplets with pitched vocal chops, "
            "midrange synth leads, and an Atlanta pocket rap verse."
        )
        genres, tasks, _, _ = classify(brief)
        self.assertIn("edm", genres)
        self.assertIn("rap", genres)
        self.assertIn("fusion", tasks)

        cond = analyze_genre_conditioning(brief)
        self.assertIn("electronic-trap", cond["detected_genres"])

        bg = bg_retrieve(self.store, brief, "pre_draft")
        card_ids = [r["id"] for r in bg["records"]]
        self.assertIn("suno-sty-genre-fusion", card_ids)
        self.assertIn("kb-genre-edm-bass-drop-playbook", card_ids)
        self.assertIn("suno-sty-producer-brief", card_ids)

    def test_06_metal_with_edm_exclusion_routes_to_metal_only_and_corroborates_metal_techniques(self):
        brief = (
            "Heavy groove metal at 150 BPM with palm-muted low guitar chugs, kick-to-chug interlock, "
            "dissonant minor-second riff motif, and harsh vocals; NO EDM, avoid dubstep synths, no electronic trap."
        )
        genres, tasks, _, _ = classify(brief)
        self.assertEqual(genres, {"metal"})
        self.assertNotIn("edm", genres)
        self.assertNotIn("rap", genres)
        self.assertNotIn("fusion", tasks)

        gc_genres = detect_genres(brief)
        self.assertEqual(gc_genres, ["metal"])

        bg = bg_retrieve(self.store, brief, "pre_draft")
        card_ids = [r["id"] for r in bg["records"]]
        self.assertIn("kb-genre-metal-sonic-dna-playbook", card_ids)
        self.assertIn("suno-sty-producer-brief", card_ids)
        self.assertNotIn("kb-genre-edm-bass-drop-playbook", card_ids)
        self.assertNotIn("suno-sty-genre-fusion", card_ids)

        # On a real metal candidate, metal techniques ARE applicable and corroborated
        metal_enf = evaluate_candidate_method_application(
            brief,
            {
                "title": "Iron Seam",
                "lyrics": "[Verse 1]\n[Vocal: Low harsh guttural]\nBreak the bolt across the iron beam\n[Breakdown]\n[Arrangement: Half-time stomp, palm-muted low-string chugs]\nCRUSH THE FRAME!",
                "style": (
                    "Modern groove metal; 150 BPM 4/4 shifting to Beat-3 half-time snare; "
                    "wide noise-gated palm-muted low-tuned rhythm guitars locking kick-to-chug with clean-fundamental bass and minor-second dissonant riff motif; "
                    "dry low harsh guttural vocals; tight punchy dry drum transients; clean mono sub below midrange guitar bite"
                ),
                "exclude": "EDM, dubstep synths, electronic trap, 80s shred guitar solo",
            },
            retrieved_technique_ids=[
                "tech-prod-metal-motif-interlock-and-intervals",
                "tech-prod-positive-breakdown-chug-role",
                "tech-prod-low-end-sub-midrange-ownership",
            ],
        )
        corroborated = set(metal_enf["retrieved_vs_applied_audit"]["deterministically_corroborated_technique_ids"])
        self.assertIn("tech-prod-metal-motif-interlock-and-intervals", corroborated)
        self.assertIn("tech-prod-positive-breakdown-chug-role", corroborated)
        self.assertIn("tech-prod-low-end-sub-midrange-ownership", corroborated)

    def test_07_lyric_revision_changing_vocal_chop_phrase_flags_stale_plan_and_blocks_avoid_leak(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "runs.sqlite3"
            studio = Studio(
                db,
                lambda: self.pins,
                lambda q, s: bg_retrieve(self.store, q, s),
            )
            started = studio.start(
                "Modern dark deep house track at 124 BPM with sparse solo soulful vocal and chopped hook 'Tell the sun'"
            )
            rid = started["run_id"]
            studio.record_stage(rid, "intent", {
                "objective": "Modern dark deep house highlight",
                "audience": "Club listeners",
                "emotional_posture": "Restrained longing with nocturnal release",
                "keep": ["groove-first bass", "sparse vocal chop 'Tell the sun'"],
                "avoid": ["90s techno", "metal guitars", "dubstep brostep", "church choir", "opera vibrato"],
                "assumptions": ["No audio generated"],
            })
            studio.record_stage(rid, "concept", {
                "premise": "Holding night tension before sunrise",
                "narrator": "Solo late-night observer",
                "belief": "The room is more honest in the dark",
                "evidence": ["Bass pulse holds steady", "Refrain 'Tell the sun' anchors drop"],
                "contradiction": "Wants dawn yet resists leaving the floor",
                "stakes": "Losing the night's spell",
                "turn": "Withheld synth motif opens on drop",
                "subtext": "Restraint carries weight",
                "resolution": "Open nocturnal groove",
            })
            studio.record_stage(rid, "identity", {
                "voice": "Solo dark alto female",
                "diction": "Sparse plain English",
                "perspective": "First person",
                "time": "Late night",
                "imagery": "Dark floor and horizon light",
                "rhythm": "124 BPM swung house pocket",
                "influences": [{"function": "groove", "traits": "Syncopated bass replies with rests", "source": "Contemporary deep club house"}],
            })
            plan_payload = {
                "sections": [
                    {"label": "Intro", "purpose": "Filtered kick and pulse", "energy": "low", "delivery": "Solo voice 'Tell the sun'"},
                    {"label": "Build", "purpose": "Filtered breakdown tension", "energy": "rising", "delivery": "Chopped stab 'Tell the sun'"},
                    {"label": "Drop", "purpose": "Sub-bass groove release", "energy": "high", "delivery": "Sparse refrain 'Tell the sun'"},
                ],
                "hook_strategy": "Repeat sparse chopped vocal phrase 'Tell the sun' across Intro, Build, and Drop",
                "rhyme_strategy": "Open vowel release on 'sun' / 'wait'",
                "performance": "Breathy close onset opening into gritty sustained peak on 'Tell the sun'",
                "contrast": "Filtered kick/bass subtraction before full drop motif",
                "branches": [{"name": "A", "direction": "Sparse chopped hook 'Tell the sun'"}],
                "single_branch_reason": "Focused single direction for initial baseline",
            }
            plan_res = studio.record_stage(rid, "plan", plan_payload)
            bg_plan = plan_res["background_methods"]
            # intent.avoid items must NOT trigger metal; concept JSON key 'subtext' must NOT trigger satire-subtext
            self.assertNotIn("metal", bg_plan["groups"])
            plan_card_ids = [r["id"] for r in bg_plan["records"]]
            self.assertNotIn("kb-genre-metal-sonic-dna-playbook", plan_card_ids)
            self.assertIn("suno-sty-producer-brief", plan_card_ids)
            self.assertIn("suno-sty-field-allocation", plan_card_ids)
            plan_tech_ids = [t["id"] for t in bg_plan.get("operational_intelligence", {}).get("techniques", [])]
            self.assertNotIn("tech-prod-positive-breakdown-chug-role", plan_tech_ids)
            self.assertNotIn("tech-prod-metal-motif-interlock-and-intervals", plan_tech_ids)
            plan_lex_ids = [x["id"] for x in bg_plan.get("operational_intelligence", {}).get("lexicon_entries", [])]
            self.assertNotIn("lex-mx-madrugada", plan_lex_ids)

            sp = {
                "genre": "Modern dark deep melodic club house",
                "pulse": "124 BPM, 4/4, swung 16th hi-hats with tight short-decay kick",
                "players": "Mono sub bass ducking around kick, damped plucked bass replies, withheld warm synth lead motif on drop",
                "performance": "Solo dark alto female vocal, close breathy onset opening into brief gritty swell, sparse chopped vocal pickup",
                "arc": "8-bar filtered intro, filtered kick/sub subtraction build, punchy full-groove drop release",
                "mix": "Clean centered mono sub, clear midrange vocal pocket, warm subtle saturation",
            }
            c1 = studio.submit(rid, "Tell the Sun", REJECTED_EDM_LYRICS, sp, "90s techno, choir")
            # Revise candidate changing vocal chop phrase from 'Tell the sun' to 'Hold the dark' WITHOUT updating plan
            revised_lyrics = (
                "[Intro]\n"
                "[Arrangement: Filtered kick and sub pulse]\n"
                "[Vocal: Solo dark alto female]\n"
                "[Vocal Delivery: Close, breathy, laid-back behind the beat]\n"
                "Hold the dark tonight\n"
                "[Build]\n"
                "[Arrangement: Rising filter sweep, kick and sub subtract before drop]\n"
                "[Vocal: Chopped rhythmic vocal stab]\n"
                "Hold-hold-hold the dark\n"
                "[Drop]\n"
                "[Arrangement: Full sub-bass groove, withheld synth motif enters]\n"
                "Hold the dark tonight\n"
            )
            c2 = studio.submit(
                rid,
                "Hold the Dark",
                revised_lyrics,
                sp,
                "90s techno, choir",
                parent_candidate_id=c1["candidate_id"],
                revision_note="Changed vocal chop phrase from 'Tell the sun' to 'Hold the dark'",
            )
            # Stale plan mismatch MUST be detected!
            plan_align = c2["method_enforcement"].get("plan_alignment")
            self.assertIsInstance(plan_align, dict)
            self.assertFalse(plan_align["aligned"])
            self.assertTrue(any("tell the sun" in p.casefold() for p in plan_align["stale_plan_phrases"]))
            self.assertNotEqual(c2["method_enforcement"]["overall_status"], "clean")

            # After updating plan to match 'Hold the dark', resubmitting aligns cleanly
            updated_plan = {
                "sections": [
                    {"label": "Intro", "purpose": "Filtered kick and pulse", "energy": "low", "delivery": "Solo voice 'Hold the dark'"},
                    {"label": "Build", "purpose": "Filtered breakdown tension", "energy": "rising", "delivery": "Chopped stab 'Hold the dark'"},
                    {"label": "Drop", "purpose": "Sub-bass groove release", "energy": "high", "delivery": "Sparse refrain 'Hold the dark'"},
                ],
                "hook_strategy": "Repeat sparse chopped vocal phrase 'Hold the dark' across Intro, Build, and Drop",
                "rhyme_strategy": "Open vowel release on 'dark' / 'tonight'",
                "performance": "Breathy close onset opening into gritty sustained peak on 'Hold the dark'",
                "contrast": "Filtered kick/bass subtraction before full drop motif",
                "branches": [{"name": "A", "direction": "Sparse chopped hook 'Hold the dark'"}],
                "single_branch_reason": "Focused single direction for revised hook",
            }
            studio.record_stage(rid, "plan", updated_plan)
            c3 = studio.submit(
                rid,
                "Hold the Dark",
                revised_lyrics,
                sp,
                "90s techno, choir",
                parent_candidate_id=c1["candidate_id"],
                revision_note="Aligned plan and lyrics to 'Hold the dark'",
            )
            self.assertTrue(c3["method_enforcement"]["plan_alignment"]["aligned"])

    def test_08_generic_style_prompt_passes_format_but_flags_missing_production_decisions(self):
        brief = "Modern dark deep house track with expressive solo vocal"
        generic_style = (
            "Modern electronic house music; 124 BPM steady beat; synth bass and drums; "
            "soulful female vocals; build and drop; clean modern mix"
        )
        m = make_manifest(brief, "style", "", [], None, 0.03, [])
        v = validate(m, {"title": "Generic Floor", "lyrics": "", "style": generic_style, "exclude": ""})
        self.assertTrue(v["pass"])  # Formatting checks still pass

        enf = evaluate_candidate_method_application(
            brief,
            {"title": "Generic Floor", "lyrics": "", "style": generic_style, "exclude": ""},
            mode="style",
            retrieved_technique_ids=[
                "tech-vocal-expressive-inflection-and-layering",
                "tech-prod-low-end-sub-midrange-ownership",
                "tech-notation-reference-structural-translation",
            ],
        )
        # Must NOT falsely corroborate techniques that have zero actual textual decisions
        corroborated = set(enf["retrieved_vs_applied_audit"]["deterministically_corroborated_technique_ids"])
        self.assertNotIn("tech-vocal-expressive-inflection-and-layering", corroborated)
        self.assertNotIn("tech-prod-low-end-sub-midrange-ownership", corroborated)
        self.assertNotIn("tech-notation-reference-structural-translation", corroborated)
        # Must explicitly flag missing concrete production decisions
        prod_check = enf.get("production_decision_check")
        self.assertIsInstance(prod_check, dict)
        self.assertEqual(prod_check["status"], "under_specified")
        self.assertGreaterEqual(len(prod_check["missing_dimensions"]), 3)
        self.assertNotEqual(enf["overall_status"], "clean")

    def test_09_operational_production_path_exposes_all_8_dimensions_and_fail_closed_research_intake(self):
        dims = list_production_dimensions()
        expected_ids = {
            "musical_identity_and_subgenre",
            "rhythmic_pocket_and_groove",
            "harmonic_and_rhythmic_tension",
            "bass_and_synthesizer_interaction",
            "instrumental_roles_and_frequency_ownership",
            "vocal_identity_acting_and_performance",
            "arrangement_and_release",
            "local_cues_and_global_style_coordination",
        }
        self.assertEqual({d["id"] for d in dims}, expected_ids)

        bg = bg_retrieve(self.store, REJECTED_EDM_BRIEF, "pre_draft")
        path = bg["operational_intelligence"]["production_decision_path"]
        self.assertEqual(path["schema"], PRODUCTION_PATH_SCHEMA)
        self.assertEqual({d["id"] for d in path["dimensions"]}, expected_ids)
        self.assertEqual(path["identity_routing"]["positive_genres"], ["edm", "rnb"])
        self.assertIn("metal", path["identity_routing"]["excluded_genres"])
        self.assertTrue(all(d["audio_proven"] is False for d in path["dimensions"]))
        self.assertTrue(all(bool(d["knowledge_gap"]) for d in path["dimensions"]))

        # Instrumental query omits vocal-only dimension cleanly
        inst_pkt = retrieve_operational_intelligence(
            self.store,
            "140 BPM dark dubstep instrumental with no vocals, mono sub and midrange FM bass",
            "style",
            context_budget_chars=9000,
        )
        inst_dim_ids = {d["id"] for d in inst_pkt["production_decision_path"]["dimensions"]}
        self.assertNotIn("vocal_identity_acting_and_performance", inst_dim_ids)
        self.assertEqual(len(inst_dim_ids), 7)

        # Valid Nyx / Deep Research staged intake passes
        valid_intake = {
            "schema": PRODUCTION_METHOD_INTAKE_SCHEMA,
            "method_id": "prod-house-kick-sub-ducking-envelope-v1",
            "dimension_id": "bass_and_synthesizer_interaction",
            "title": "Short-decay club kick with ducked mono sub and plucked mid-bass reply",
            "method_summary": "Separate short-decay club kick and centered sub fundamental from short low-passed mid-bass replies.",
            "audible_decision": "Describe kick decay, sub clearance, and plucked bass envelope call-and-response without naming plugins.",
            "applicability": {
                "genres_conventional": ["deep-house", "club-house", "tech-house"],
                "genres_excluded_or_inapplicable": ["metal", "opera"],
                "vocal_modes": ["any"],
            },
            "limitations_and_unknowns": ["Untested in controlled Suno v6.1 paired audio comparisons."],
            "evidence_classification": "practitioner_consensus",
            "audio_proven": False,
            "source_provenance": [
                {
                    "origin": "nyx_rag_distillation",
                    "locator": "staging/nyx-rag-ingestion-20261219/receipts/doc-example.json",
                    "rights_cleared": True,
                }
            ],
            "promotion_status": "staged_pending_maintainer_review",
        }
        self.assertEqual(validate_production_method_intake(valid_intake)["method_id"], valid_intake["method_id"])

        # Reject automatic canonical promotion
        auto_promote = dict(valid_intake, promotion_status="promoted_canonical")
        with self.assertRaises(ValueError):
            validate_production_method_intake(auto_promote)

        # Reject audio_proven=True without controlled experiment + trial receipt
        fake_proven = dict(valid_intake, audio_proven=True)
        with self.assertRaises(ValueError):
            validate_production_method_intake(fake_proven)

        # Reject uncleared source rights
        uncleared = dict(
            valid_intake,
            source_provenance=[{"origin": "deep_research", "locator": "https://example.com/interview", "rights_cleared": False}],
        )
        with self.assertRaises(ValueError):
            validate_production_method_intake(uncleared)

    def test_10_creative_flexibility_preserved_for_unusual_deliberate_cross_genre_experiments(self):
        # Deliberate thrash metal + localized sampler vocal-stab hybrid still gets bridge guidance
        hybrid_brief = "190 BPM thrash metal with a deliberate 2-bar noise-gated sampler vocal stab transition"
        cond = analyze_genre_conditioning(hybrid_brief)
        self.assertEqual(cond["mode"], "deliberate_hybrid_with_supporting_bridge")
        self.assertIn("tech-chops-hybrid-genre-sampler-bridge", cond["recommended_technique_ids"])

        pkt = retrieve_operational_intelligence(self.store, hybrid_brief, "pre_draft", context_budget_chars=9000)
        tids = [t["id"] for t in pkt["techniques"]]
        self.assertIn("tech-chops-hybrid-genre-sampler-bridge", tids)
        self.assertIn("tech-chops-rhythmic-vocal-stabs-slicing", tids)

        # Concrete non-template acoustic/electronic hybrid Style passes production decision check cleanly
        enf = evaluate_candidate_method_application(
            "Deliberate fusion blending groove metal riffs with industrial quantized synth pulses and dry harsh vocals",
            {
                "title": "Cold Rivet",
                "lyrics": "[Verse 1]\n[Arrangement: Quantized 16th synth pulse under palm-muted low guitar chugs]\n[Vocal: Dry low harsh guttural]\nLock the steel across the seam",
                "style": (
                    "Industrial groove metal fusion; 136 BPM 4/4 quantized 16th synth pulse against Beat-3 half-time snare; "
                    "centered mono sub below palm-muted low-tuned guitar chugs and dissonant minor-second riff motif; "
                    "dry low harsh baritone vocals; 4-bar filtered breakdown subtracting guitars before full band impact"
                ),
                "exclude": "80s shred solo, choir",
            },
            retrieved_technique_ids=[
                "tech-prod-metal-motif-interlock-and-intervals",
                "tech-prod-low-end-sub-midrange-ownership",
                "tech-groove-machine-tight-quantization",
            ],
        )
        self.assertEqual(enf["production_decision_check"]["status"], "concrete_decisions_present")
        self.assertEqual(enf["overall_status"], "clean")


    def test_11_specific_edm_identity_and_negative_vocal_effects(self):
        cond = analyze_genre_conditioning("45-second instrumental bass house, short syncopated synth stabs, no dubstep or vocal chops")
        self.assertIn("bass-house", cond["positive_subgenres"])
        self.assertIn("dubstep", cond["excluded_subgenres"])
        self.assertNotIn("dubstep", cond["positive_subgenres"])
        self.assertNotIn("vocal_chops_stabs", cond["detected_effects"])
        self.assertNotIn("tech-chops-rhythmic-vocal-stabs-slicing", cond["recommended_technique_ids"])
        melody = analyze_genre_conditioning("Melodic bass with wide chord swells, no house")
        self.assertIn("edm", melody["detected_genres"])
        self.assertIn("melodic-bass", melody["positive_subgenres"])

    def test_12_positive_sibling_genre_fusion_and_chops_retained(self):
        cond = analyze_genre_conditioning("Deliberate bass house and dubstep fusion with pitched vocal chops")
        self.assertIn("bass-house", cond["positive_subgenres"])
        self.assertIn("dubstep", cond["positive_subgenres"])
        self.assertIn("vocal_chops_stabs", cond["detected_effects"])


if __name__ == "__main__":
    unittest.main()
