"""Unit, adversarial, and Studio-compatibility tests for Vocal and Duet Director (SWE-133)."""
import copy
import tempfile
import unittest
from pathlib import Path

from song_studio import Studio
from song_studio_vocal_director import (
    CAST_TYPES,
    DEFAULT_CASTS,
    EVIDENCE_TIERS,
    MODELS,
    PERFORMANCE_PATTERNS,
    compare_vocal_alternatives,
    compile_vocal_direction,
    extract_performed_lyrics,
    verify_lyric_preservation,
    verify_vocal_package,
)
from song_studio_vocal_evaluation import (
    EVALUATION_DIMENSIONS,
    build_controlled_experiment_suite,
    build_cross_model_vocal_matrix,
    evaluate_take_observation,
    summarize_experiment_results,
    verify_experiment_controls,
)
from song_studio_workflow import TOPICS


SAMPLE_LYRICS = """[Verse 1]
Cold rain tapping on the freight-yard glass
Counting every boxcar rumbling past
Don't let the lantern flicker in the draft
Hold steady to the handle of the shaft

[Verse 2]
Iron wheels screech on the switch-track bend
Check every bolt from beginning to end
Read every gauge while the pressure climbs
Keep both hands locked on the heavy lines

[Chorus]
Carry the fire through the freezing gale (HOLD FAST!)
Steel stays true on the midnight rail (ALL NIGHT!)
Never back down when the signals fail (STAND TALL!)
Bring this engine through the driving hail"""


class VocalDirectorCompilerTests(unittest.TestCase):
    def test_evidence_stratified_six_alternatives_and_no_false_proof(self):
        report = compare_vocal_alternatives()
        self.assertFalse(report["audio_proven"])
        self.assertEqual(tuple(report["evidence_tiers"]), EVIDENCE_TIERS)
        alts = report["alternatives"]
        self.assertEqual(len(alts), 6)
        for alt in alts:
            for tier in EVIDENCE_TIERS:
                self.assertTrue(isinstance(alt[tier], list) and len(alt[tier]) >= 1, (alt["id"], tier))
            self.assertEqual(alt["verification_status"], "unproven_pending_authorized_audio_trial")
        self.assertIn("Vocal A / Vocal B", " ".join(alts[0]["owner_observation"]))
        self.assertEqual(
            set(report["recovery_playbook"]),
            {
                "replace_section",
                "clean_boundary_extend",
                "multitrack_stem_reconstruction",
                "remaster_cross_model_cover",
                "full_regeneration",
            },
        )

    def test_all_six_cast_types_and_four_models_compile_and_verify(self):
        for cast_type in CAST_TYPES:
            for model in MODELS:
                pkg = compile_vocal_direction(
                    title=f"{cast_type}-{model}",
                    lyrics=SAMPLE_LYRICS,
                    cast_type=cast_type,
                    model=model,
                    duration=90,
                )
                self.assertTrue(verify_vocal_package(pkg, source_lyrics=SAMPLE_LYRICS), (cast_type, model))
                self.assertFalse(pkg["validation_receipt"]["audio_verified"])
                self.assertTrue(all(pkg["validation_receipt"]["checks"].values()), pkg["validation_receipt"]["checks"])
                self.assertNotIn("Vocal A", pkg["fields"]["lyrics"])
                self.assertNotIn("Vocal B", pkg["fields"]["lyrics"])
                if cast_type == "solo":
                    self.assertTrue(pkg["provider_options"]["single_voice_id_allowed"])
                else:
                    self.assertIsNone(pkg["provider_options"]["vocal_gender"])
                    self.assertFalse(pkg["provider_options"]["single_voice_id_allowed"])
                    self.assertGreaterEqual(
                        pkg["validation_receipt"]["acoustic_contrast"]["min_contrasting_axes"], 3
                    )

        # Single-singer dynamic clean->harsh mode (Playbook 5.1 exception)
        solo_clean_harsh = compile_vocal_direction(
            title="Internal Split",
            lyrics=SAMPLE_LYRICS,
            cast_type="clean_harsh_contrast",
            voices=[
                copy.deepcopy(DEFAULT_CASTS["clean_harsh_contrast"][0]),
                copy.deepcopy(DEFAULT_CASTS["clean_harsh_contrast"][1]),
            ],
            single_singer_multi_mode=True,
        )
        self.assertTrue(verify_vocal_package(solo_clean_harsh, source_lyrics=SAMPLE_LYRICS))
        self.assertTrue(solo_clean_harsh["provider_options"]["single_voice_id_allowed"])

    def test_exact_lyric_word_and_orthography_preservation(self):
        tricky_lyrics = """[Intro]
[Vintage Sample]
One last coin before the jukebox dies...
[Vintage Sample]

[Verse 1]
[Vocals: fragile, layered, cracking]
Why can't I see? 'CAUSE EVERYTHING'S AGAINST ME!
I keep running...
Running...
RUUUUNNING!

[Chorus: screamed call and response]
I, I, I, I, I T I T
Corazón de hierro in the pouring rain (HATE!)
Never spellcheck st-st-static pain (RED! RED! RED!)"""

        pkg = compile_vocal_direction(
            title="Orthography Lock",
            lyrics=tricky_lyrics,
            cast_type="clean_harsh_contrast",
        )
        self.assertTrue(verify_vocal_package(pkg, source_lyrics=tricky_lyrics))
        before = extract_performed_lyrics(tricky_lyrics)
        after = extract_performed_lyrics(pkg["fields"]["lyrics"])
        self.assertEqual(before["performed_lines"], after["performed_lines"])
        self.assertEqual(before["words"], after["words"])
        # Non-vocal cue [Vintage Sample] preserved intact!
        self.assertEqual(pkg["fields"]["lyrics"].count("[Vintage Sample]"), 2)

        # Tampering with even one word invalidates package verification and preservation check.
        tampered = copy.deepcopy(pkg)
        tampered["fields"]["lyrics"] = tampered["fields"]["lyrics"].replace("RUUUUNNING!", "RUNNING!")
        self.assertFalse(verify_vocal_package(tampered, source_lyrics=tricky_lyrics))
        with self.assertRaises(ValueError):
            verify_lyric_preservation(tricky_lyrics, tampered["fields"]["lyrics"], allow_lyric_revision=False)

        # Authorized revision requires explicit >=12-char rationale.
        with self.assertRaises(ValueError):
            verify_lyric_preservation(tricky_lyrics, tampered["fields"]["lyrics"], allow_lyric_revision=True, revision_authorization="ok")
        rev_receipt = verify_lyric_preservation(
            tricky_lyrics,
            tampered["fields"]["lyrics"],
            allow_lyric_revision=True,
            revision_authorization="Creator explicitly approved normalizing elongated vowel.",
        )
        self.assertTrue(rev_receipt["revision_authorized"])
        self.assertFalse(rev_receipt["exact_words_preserved"])

        # Plain untagged multi-stanza lyrics parse cleanly without losing a word.
        plain_lyrics = "First stanza line one\nFirst stanza line two\n\nSecond stanza line one\nSecond stanza line two"
        plain_pkg = compile_vocal_direction(title="Plain Stanzas", lyrics=plain_lyrics, cast_type="two_male_voices")
        self.assertTrue(verify_vocal_package(plain_pkg, source_lyrics=plain_lyrics))
        self.assertEqual(len(plain_pkg["section_manifest"]), 2)

        # Intervening [Chorus] between [Verse 1] and [Verse 2] still alternates verses cleanly (voice_1 -> harmony -> voice_2).
        vcv_lyrics = "[Verse 1]\nBar one\n\n[Chorus]\nHook bar\n\n[Verse 2]\nBar two"
        vcv_pkg = compile_vocal_direction(title="Verse Chorus Verse", lyrics=vcv_lyrics, cast_type="two_male_voices")
        self.assertEqual(vcv_pkg["section_manifest"][0]["primary_voice"], "voice_1")
        self.assertEqual(vcv_pkg["section_manifest"][1]["pattern"], "harmony")
        self.assertEqual(vcv_pkg["section_manifest"][2]["primary_voice"], "voice_2")

        # Unauthorized inject_responses or revised_lyrics fails closed; authorized revision records unified diff.
        with self.assertRaisesRegex(ValueError, "allow_lyric_revision=True"):
            compile_vocal_direction(
                title="Unauthorized Echo",
                lyrics="[Chorus]\nRaise the signal high",
                cast_type="male_female_duet",
                section_assignments=[{"section": "Chorus", "pattern": "call_and_response", "inject_responses": ["SIGNAL HIGH!"]}],
            )
        auth_pkg = compile_vocal_direction(
            title="Authorized Echo",
            lyrics="[Chorus]\nRaise the signal high",
            cast_type="male_female_duet",
            section_assignments=[{"section": "Chorus", "pattern": "call_and_response", "inject_responses": ["SIGNAL HIGH!"]}],
            allow_lyric_revision=True,
            revision_authorization="Creator explicitly requested adding parenthetical shout echo.",
        )
        # Default verify_vocal_package rejects self-declared allow_lyric_revision=True unless server caller permits it!
        self.assertFalse(verify_vocal_package(auth_pkg, source_lyrics="[Chorus]\nRaise the signal high"))
        self.assertTrue(
            verify_vocal_package(
                auth_pkg,
                source_lyrics="[Chorus]\nRaise the signal high",
                allow_authorized_revision=True,
            )
        )
        self.assertIn("(SIGNAL HIGH!)", auth_pkg["fields"]["lyrics"])
        self.assertIsNotNone(auth_pkg["validation_receipt"]["lyric_preservation"]["performed_diff"])

        # Forbidden artist/reference name in Style is rejected.
        with self.assertRaisesRegex(ValueError, "Forbidden reference or artist term"):
            compile_vocal_direction(
                title="Artist Leak",
                lyrics=plain_lyrics,
                cast_type="two_male_voices",
                musical_style={"genre": "Boom-bap like Wu-Tang Clan"},
                forbidden_style_terms=["Wu-Tang Clan"],
            )

    def test_all_six_performance_patterns_and_handoff_resets(self):
        six_section_lyrics = "\n\n".join(
            [
                "[Verse 1]\nLine one alpha\nLine two alpha",
                "[Verse 2]\nLine one beta\nLine two beta",
                "[Bridge]\nTrade line one\nTrade line two\nTrade line three\nTrade line four",
                "[Pre-Chorus]\nCall out the signal\nAnswer from the dark",
                "[Chorus]\nLocked together on the main refrain\nVoice to voice across the open plain",
                "[Outro]\nFinal chord above the fading rain (FADING RAIN!)",
            ]
        )
        assignments = [
            {"section": "Verse 1", "pattern": "solo_lead", "primary_voice": "voice_1"},
            {"section": "Verse 2", "pattern": "section_handoff", "primary_voice": "voice_2"},
            {"section": "Bridge", "pattern": "line_by_line_exchange", "primary_voice": "voice_1", "secondary_voice": "voice_2", "turn_lines": 1},
            {"section": "Pre-Chorus", "pattern": "call_and_response", "primary_voice": "voice_1", "secondary_voice": "voice_2"},
            {"section": "Chorus", "pattern": "unison", "primary_voice": "voice_1", "secondary_voice": "voice_2"},
            {"section": "Outro", "pattern": "harmony", "primary_voice": "voice_2", "secondary_voice": "voice_1", "harmony_interval": "octave and third"},
        ]
        pkg = compile_vocal_direction(
            title="Six Pattern Matrix",
            lyrics=six_section_lyrics,
            cast_type="two_male_voices",
            section_assignments=assignments,
        )
        self.assertTrue(verify_vocal_package(pkg, source_lyrics=six_section_lyrics))
        observed_patterns = [s["pattern"] for s in pkg["section_manifest"]]
        self.assertEqual(tuple(observed_patterns), PERFORMANCE_PATTERNS)
        self.assertTrue(pkg["section_manifest"][1]["explicit_state_reset"])
        self.assertIn("octave unison", pkg["fields"]["lyrics"])
        self.assertIn("octave and third vocal harmony", pkg["fields"]["lyrics"])
        # Same-gender 1-line exchange emits risk warning.
        self.assertTrue(any("1-line rapid exchanges" in w for w in pkg["warnings"]))

    def test_rejection_of_anonymous_ab_labels_sung_hazards_and_exclude_conflicts(self):
        # 1. Reject anonymous Vocal A / B or Rapper 1 / 2 labels in production calls.
        bad_voices = copy.deepcopy(DEFAULT_CASTS["two_male_voices"])
        bad_voices[0]["anchor"] = "Vocal A"
        with self.assertRaisesRegex(ValueError, "Anonymous A/B"):
            compile_vocal_direction(title="Bad A/B", lyrics=SAMPLE_LYRICS, cast_type="two_male_voices", voices=bad_voices)

        # 2. Reject two male rappers with identical register/timbre/cadence (<3 contrasting axes).
        cloned_male = [
            copy.deepcopy(DEFAULT_CASTS["two_male_voices"][0]),
            {**copy.deepcopy(DEFAULT_CASTS["two_male_voices"][0]), "id": "voice_2", "label": "Second Gravelly Baritone"},
        ]
        with self.assertRaisesRegex(ValueError, "insufficient acoustic separation"):
            compile_vocal_direction(title="Cloned MCs", lyrics=SAMPLE_LYRICS, cast_type="two_male_voices", voices=cloned_male)

        # 3. Reject parenthetical stage directions that Suno sings aloud.
        for bad_paren in ("(whispered)", "(softly)", "(Vocal B)", "(with reverb)"):
            with self.assertRaisesRegex(ValueError, "Parenthetical stage direction"):
                compile_vocal_direction(
                    title="Stage Leak",
                    lyrics=f"[Verse 1]\nWalk across the floor {bad_paren}",
                    cast_type="solo",
                )

        # 4. Reject inline speaker prefixes that Suno vocalizes.
        with self.assertRaisesRegex(ValueError, "Inline speaker prefix"):
            compile_vocal_direction(
                title="Prefix Leak",
                lyrics="[Verse 1]\nVocal A: Step up to the microphone\nVocal B: Take the second bar",
                cast_type="two_male_voices",
            )

        # 5. Reject global Exclude terms that suppress an active partner voice!
        with self.assertRaisesRegex(ValueError, "Global Exclude"):
            compile_vocal_direction(
                title="Muted Partner",
                lyrics=SAMPLE_LYRICS,
                cast_type="male_female_duet",
                exclude="male vocals, crowd noise",
            )
        with self.assertRaisesRegex(ValueError, "Global Exclude"):
            compile_vocal_direction(
                title="Muted Screamer",
                lyrics=SAMPLE_LYRICS,
                cast_type="clean_harsh_contrast",
                exclude="screaming, stadium echo",
            )
        with self.assertRaisesRegex(ValueError, "Global Exclude"):
            compile_vocal_direction(
                title="Muted Rapper",
                lyrics=SAMPLE_LYRICS,
                cast_type="rap_sung_contrast",
                exclude="rap, acoustic folk",
            )

    def test_mid_section_production_cues_instrumental_breaks_and_recalculated_hash_forgery(self):
        # Exact SWE-136 independent review reproduction + tempo, instrumental break, transition, and final cues:
        cued_lyrics = """[Verse 1]
[Vocal: Old conflicting vocal cue that should be replaced]
[Vocal Delivery: Old conflicting delivery cue]
First line of this song
[Beat: Double kick enters]
Second line of this song
[Tempo: Half-time drop at 72 BPM feel]
Third line with (INTENTIONAL AD-LIB!) and RUUUUN!

[Instrumental Break]
[Guitar: Syncopated low palm-muted riff]
[Transition: Reverse cymbal swell into chorus]

[Chorus]
Fourth line opening the hook
[Arrangement: Full choir and crash cymbals open wide]
Fifth line closing the hook

[Outro]
Final line of this song
[Beat: Synchronized band hit and short decay]
[End]"""

        for pattern in PERFORMANCE_PATTERNS:
            assignments = [{"section": "Verse 1", "pattern": pattern, "primary_voice": "voice_1"}]
            if pattern == "line_by_line_exchange":
                assignments[0]["turn_lines"] = 1
            pkg = compile_vocal_direction(
                title="Cue Placement Regression",
                lyrics=cued_lyrics,
                cast_type="two_male_voices",
                section_assignments=assignments,
                existing_style="Progressive metalcore; 144 BPM, 4/4; drop-tuned 7-string guitars; dry punchy snare",
            )
            self.assertTrue(verify_vocal_package(pkg, source_lyrics=cued_lyrics), pattern)
            out = pkg["fields"]["lyrics"]
            # Conflicting old vocal cues must be replaced, never duplicated.
            self.assertNotIn("Old conflicting vocal cue", out)
            self.assertNotIn("Old conflicting delivery cue", out)
            # Non-vocal cues must retain exact relative positions between lyric lines!
            idx_l1 = out.index("First line of this song")
            idx_beat = out.index("[Beat: Double kick enters]")
            idx_l2 = out.index("Second line of this song")
            idx_tempo = out.index("[Tempo: Half-time drop at 72 BPM feel]")
            idx_l3 = out.index("Third line with (INTENTIONAL AD-LIB!) and RUUUUN!")
            idx_inst = out.index("[Instrumental Break]")
            idx_gtr = out.index("[Guitar: Syncopated low palm-muted riff]")
            idx_trans = out.index("[Transition: Reverse cymbal swell into chorus]")
            idx_l4 = out.index("Fourth line opening the hook")
            idx_arr = out.index("[Arrangement: Full choir and crash cymbals open wide]")
            idx_l5 = out.index("Fifth line closing the hook")
            idx_l6 = out.index("Final line of this song")
            idx_out_beat = out.index("[Beat: Synchronized band hit and short decay]")
            idx_end = out.index("[End]")
            self.assertLess(idx_l1, idx_beat, pattern)
            self.assertLess(idx_beat, idx_l2, pattern)
            self.assertLess(idx_l2, idx_tempo, pattern)
            self.assertLess(idx_tempo, idx_l3, pattern)
            self.assertLess(idx_l3, idx_inst, pattern)
            self.assertLess(idx_inst, idx_gtr, pattern)
            self.assertLess(idx_gtr, idx_trans, pattern)
            self.assertLess(idx_trans, idx_l4, pattern)
            self.assertLess(idx_l4, idx_arr, pattern)
            self.assertLess(idx_arr, idx_l5, pattern)
            self.assertLess(idx_l5, idx_l6, pattern)
            self.assertLess(idx_l6, idx_out_beat, pattern)
            self.assertLess(idx_out_beat, idx_end, pattern)

            # Instrumental Break section must NOT receive any [Vocal: ...] tag.
            inst_block = out.split("[Instrumental Break]", 1)[1].split("[Chorus]", 1)[0]
            self.assertNotIn("[Vocal:", inst_block)

            # Existing non-vocal Style clauses are preserved intact!
            for clause in ("Progressive metalcore", "144 BPM, 4/4", "drop-tuned 7-string guitars", "dry punchy snare"):
                self.assertIn(clause, pkg["fields"]["style"])

        # Adversarial hash-recalculation forgery test:
        # Even if an attacker mutates Style/Lyrics/Manifest AND recalculates every SHA-256 digest,
        # verify_vocal_package re-executes the compiler and rejects the forged package!
        from song_studio_vocal_director import digest as vd_digest
        forged = copy.deepcopy(pkg)
        forged["fields"]["style"] += "; injected unauthorized prompt text"
        forged["validation_receipt"]["fields_sha256"] = vd_digest(forged["fields"])
        core = {k: v for k, v in forged["validation_receipt"].items() if k != "receipt_sha256"}
        forged["validation_receipt"]["receipt_sha256"] = vd_digest(core)
        self.assertFalse(verify_vocal_package(forged))

        # Swapping compiler_inputs['lyrics'] is also caught when verifying against authoritative source_lyrics!
        alt_pkg = compile_vocal_direction(title="Swapped", lyrics="[Verse 1]\nDifferent line altogether", cast_type="solo")
        self.assertFalse(verify_vocal_package(alt_pkg, source_lyrics=cued_lyrics))

    def test_compatibility_with_existing_song_studio_submission_and_handoff(self):
        pkg = compile_vocal_direction(
            title="Warehouse Cypher",
            lyrics=SAMPLE_LYRICS,
            cast_type="two_male_voices",
            model="v6.1",
            duration=90,
        )
        with tempfile.TemporaryDirectory() as tmp:
            pins = [{"id": "fixture", "revision": 1, "sha256": "a" * 64}]
            studio = Studio(Path(tmp) / "songs.sqlite", lambda: pins)
            rid = studio.start("Two contrasting male rappers trading verses on a 94 BPM beat", mode="compose")["run_id"]
            studio.record_stage(
                rid,
                "intent",
                {
                    "objective": "Two-MC boom-bap narrative with distinct vocal personas",
                    "audience": "Hip-hop listeners",
                    "emotional_posture": "Tense and resolute",
                    "keep": ["Original freight-yard lyrics verbatim"],
                    "avoid": ["Anonymous Vocal A/B collapse"],
                    "assumptions": ["Text cues condition speaker contrast probabilistically"],
                },
            )
            studio.record_stage(
                rid,
                "concept",
                {
                    "premise": "Two night-shift workers holding the rail line through a storm",
                    "narrator": "Dual first-person trade-off",
                    "belief": "Discipline holds under pressure",
                    "evidence": ["Counting every boxcar rumbling past", "Check every bolt from beginning to end"],
                    "contradiction": "Freezing storm vs steady hands",
                    "stakes": "Keeping the engine on the rails",
                    "turn": "Both voices unite on the chorus",
                    "subtext": "Mutual trust forged through hard work",
                    "resolution": "Engine brought safely through the hail",
                },
            )
            studio.record_stage(
                rid,
                "identity",
                {
                    "voice": "Deep gravelly baritone MC paired with high razor-crisp tenor MC",
                    "diction": "Concrete industrial nouns",
                    "perspective": "Present-tense physical action",
                    "time": "Midnight shift",
                    "imagery": "Boxcars, switch-tracks, gauges, hail",
                    "rhythm": "Laid-back swing contrasted with rapid staccato bursts",
                    "influences": [],
                },
            )
            studio.record_stage(
                rid,
                "plan",
                {
                    "sections": [
                        {"label": s["section_label"], "purpose": s["pattern"], "energy": "Focused", "delivery": s["primary_voice"]}
                        for s in pkg["section_manifest"]
                    ],
                    "hook_strategy": "Dual-voice harmony chorus with shouted parenthetical answers",
                    "rhyme_strategy": "AABB concrete monosyllabic punch rhymes",
                    "performance": pkg["style_parts"]["performance"],
                    "contrast": "Deep gravelly behind-the-beat baritone vs high rapid staccato tenor",
                    "branches": [{"name": "four-axis-two-mc", "direction": "Orthogonal acoustic contrast"}],
                    "single_branch_reason": "Testing compiled Vocal Director package",
                },
            )
            submitted = studio.submit(
                rid,
                pkg["fields"]["title"],
                pkg["fields"]["lyrics"],
                pkg["style_parts"],
                pkg["fields"]["exclude"],
                model="v6.1",
            )
            self.assertTrue(submitted["validation"]["pass"], submitted["validation"])
            cid, ph = submitted["candidate_id"], submitted["package_sha256"]
            for dim, topics in TOPICS.items():
                findings = [
                    {
                        "topic": t,
                        "quote": "Cold rain tapping on the freight-yard glass",
                        "observation": "Exact original lyrics and vocal contrast preserved",
                        "action": "Retain compiled duet package",
                    }
                    for t in topics
                ]
                studio.record_review(rid, cid, ph, dim, findings, "retain")
            studio.select(rid, cid, ph, "I approve this exact package")
            handoff = studio.prepare_suno_handoff(rid, cid, ph)
            self.assertEqual(handoff["status"], "prepared_not_sent")
            self.assertEqual(handoff["fields"]["lyrics"], pkg["fields"]["lyrics"])
            self.assertEqual(handoff["fields"]["style"], pkg["fields"]["style"])


class ControlledExperimentAndEvaluationTests(unittest.TestCase):
    def test_controlled_suite_invariance_and_zero_credit_spend(self):
        suite = build_controlled_experiment_suite(model="v6.1", duration=60, planned_calls_per_arm=2)
        self.assertEqual(tuple(suite["evaluation_dimensions"]), EVALUATION_DIMENSIONS)
        self.assertEqual(suite["budget_summary"]["credits_spent"], 0)
        self.assertFalse(suite["budget_summary"]["paid_inference_executed"])
        self.assertTrue(suite["budget_summary"]["authorization_required"])

        check = verify_experiment_controls(suite)
        self.assertTrue(check["valid"], check["failures"])
        self.assertEqual(check["experiment_count"], 6)

        # Tampering with one arm's lyrics or Variety slider is caught by verify_experiment_controls!
        bad_suite = copy.deepcopy(suite)
        bad_suite["experiments"][0]["arms"][1]["package"]["provider_options"]["variety"] = 2
        self.assertFalse(verify_experiment_controls(bad_suite)["valid"])

        # Cross-model matrix holds exact compiled fields constant across v6, v6-wild, v6.1, v6.1-wild.
        matrix = build_cross_model_vocal_matrix(cast_type="two_male_voices")
        self.assertEqual(len(matrix["arms"]), 4)
        self.assertEqual(matrix["total_planned_calls"], 4)
        self.assertEqual(matrix["total_planned_takes"], 8)
        self.assertEqual(matrix["estimated_standard_credits"], 40)
        self.assertEqual(matrix["credits_spent"], 0)
        self.assertFalse(matrix["proven"])

    def test_seven_dimension_take_evaluator_human_listening_gate_and_clustering(self):
        suite = build_controlled_experiment_suite(model="v6.1", duration=60, planned_calls_per_arm=2)
        exp1 = suite["experiments"][0]
        arm_a_pkg = exp1["arms"][0]["package"]
        arm_b_pkg = exp1["arms"][1]["package"]
        performed = extract_performed_lyrics(arm_b_pkg["fields"]["lyrics"])["performed_lines"]
        full_transcript = "\n".join(performed)

        # 1. Automated alignment without human_listener_verified=True CANNOT certify speaker separation!
        unverified_obs = {
            "call_id": "call-001",
            "take_id": "take-001a",
            "take_index": 1,
            "human_listener_verified": False,
            "voice_separation": {"distinctness_rating": 5, "timbral_collapse_detected": False},
            "sung_transcript": full_transcript,
            "ending": {"ending_class": "natural_resolution", "actual_duration_seconds": 58.4},
        }
        ev_unverified = evaluate_take_observation(arm_b_pkg, unverified_obs)
        self.assertFalse(ev_unverified["metrics"]["voice_separation"]["verified"])
        self.assertEqual(ev_unverified["metrics"]["voice_separation"]["status"], "unverified_requires_human_listening")
        self.assertFalse(ev_unverified["technical_gate_pass"])

        # 2. Defective anonymous A/B take: voice collapse, swapped Verse 2, sung "Vocal B" cue,
        #    dropped last 2 lines, unintended chipmunk sample artifact, clipped at 60s cap!
        bad_lines = [
            {
                "line_index": idx,
                "expected_voices": ["voice_1" if idx < 8 else "voice_2"],
                "observed_voices": ["voice_1"],  # Voice 2 collapsed into Voice 1!
                "bleed": idx >= 8,
            }
            for idx in range(len(performed))
        ]
        partial_transcript = "\n".join(performed[:-2])
        defective_obs = {
            "call_id": "call-a1",
            "take_id": "take-a1-1",
            "take_index": 1,
            "human_listener_verified": True,
            "voice_separation": {"distinctness_rating": 1, "timbral_collapse_detected": True},
            "line_assignments": bad_lines,
            "sung_instruction_phrases": ["Vocal B"],
            "sung_transcript": partial_transcript,
            "vocal_sampling_artifacts": ["pitched_chipmunk_sample"],
            "ending": {"ending_class": "clipped_at_cap", "final_lyric_completed": False, "actual_duration_seconds": 60.0},
            "musical_quality": {
                "listener_id": "blind-rater-1",
                "blinded": True,
                "vocal_conviction": 2,
                "rhythmic_pocket": 3,
                "mix_intelligibility": 2,
                "overall_musical_quality": 2,
            },
        }
        ev_bad = evaluate_take_observation(arm_a_pkg, defective_obs, allow_benchmark_controls=True)
        self.assertFalse(ev_bad["technical_gate_pass"])
        self.assertEqual(ev_bad["metrics"]["assignment_accuracy"]["exact_line_accuracy"], 0.5)
        self.assertEqual(ev_bad["metrics"]["assignment_accuracy"]["swap_rate"], 0.5)
        self.assertEqual(ev_bad["metrics"]["unwanted_sung_instructions"]["sung_instruction_count"], 1)
        self.assertGreater(ev_bad["metrics"]["missing_lyrics"]["missing_word_count"], 10)
        self.assertTrue(ev_bad["metrics"]["vocal_sampling"]["unintended_sampling_detected"])
        self.assertFalse(ev_bad["metrics"]["ending_completion"]["natural_resolution"])

        # 3. Clean 4-axis two-MC sibling takes (2 takes from 1 call_id -> clustered as 1 independent call, NOT 2!).
        good_lines = [
            {
                "line_index": idx,
                "expected_voices": ["voice_1" if idx < 8 else "voice_2"],
                "observed_voices": ["voice_1" if idx < 8 else "voice_2"],
                "bleed": False,
            }
            for idx in range(len(performed))
        ]
        good_obs_1 = {
            "call_id": "call-b1",
            "take_id": "take-b1-1",
            "take_index": 1,
            "human_listener_verified": True,
            "voice_separation": {"distinctness_rating": 5, "timbral_collapse_detected": False},
            "line_assignments": good_lines,
            "sung_instruction_phrases": [],
            "sung_transcript": full_transcript,
            "vocal_sampling_artifacts": [],
            "ending": {"ending_class": "natural_resolution", "final_lyric_completed": True, "actual_duration_seconds": 57.8},
            "musical_quality": {
                "listener_id": "blind-rater-1",
                "blinded": True,
                "vocal_conviction": 4,
                "rhythmic_pocket": 5,
                "mix_intelligibility": 5,
                "overall_musical_quality": 5,
            },
        }
        good_obs_2 = {**copy.deepcopy(good_obs_1), "take_id": "take-b1-2", "take_index": 2}

        summary = summarize_experiment_results(
            exp1,
            {
                "arm_a_anonymous_ab": [defective_obs],
                "arm_b_four_axis_profiles": [good_obs_1, good_obs_2],
            },
            min_independent_calls=5,
        )
        # Sibling takes clustered: 2 takes from call-b1 == 1 independent call!
        self.assertEqual(summary["arms"]["arm_b_four_axis_profiles"]["takes_evaluated"], 2)
        self.assertEqual(summary["arms"]["arm_b_four_axis_profiles"]["independent_calls"], 1)
        self.assertEqual(summary["arms"]["arm_b_four_axis_profiles"]["take_level_pass_rate"], 1.0)
        # Because independent_calls (1) < min_independent_calls (5), format_proven MUST remain False!
        self.assertEqual(summary["evidence_grade"], "preliminary_insufficient_sample")
        self.assertFalse(summary["format_proven"])

        # Duplicate take_id within an arm is rejected!
        with self.assertRaisesRegex(ValueError, "Duplicate take_id"):
            summarize_experiment_results(
                exp1,
                {"arm_a_anonymous_ab": [defective_obs], "arm_b_four_axis_profiles": [good_obs_1, good_obs_1]},
            )
        # Duplicate take_index on the same call_id is rejected!
        dup_idx_obs = {**copy.deepcopy(good_obs_2), "take_id": "take-b1-dupidx", "take_index": 1}
        with self.assertRaisesRegex(ValueError, "Duplicate take_index"):
            summarize_experiment_results(
                exp1,
                {"arm_a_anonymous_ab": [defective_obs], "arm_b_four_axis_profiles": [good_obs_1, dup_idx_obs]},
            )
        # Reused call_id across different comparison arms is rejected!
        cross_arm_reuse = {**copy.deepcopy(good_obs_1), "call_id": "call-a1", "take_id": "take-cross-2", "take_index": 2}
        with self.assertRaisesRegex(ValueError, "Reused call_id"):
            summarize_experiment_results(
                exp1,
                {"arm_a_anonymous_ab": [defective_obs], "arm_b_four_axis_profiles": [cross_arm_reuse]},
            )


if __name__ == "__main__":
    unittest.main()
