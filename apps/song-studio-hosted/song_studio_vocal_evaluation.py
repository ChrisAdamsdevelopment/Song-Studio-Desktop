"""Controlled comparison experiments and 7-dimension evaluation framework for Vocal Director.

Prepares preregistered single-variable vocal/duet experiments holding lyrics, musical
backing, model, duration, and controls (Variety=0) constant across arms.

Hard boundaries:
- Zero credit spend and zero provider calls; actual audio dispatch requires separate
  owner authorization.
- Speaker separation and role-assignment accuracy require human listening (automated
  lyric alignment confirms word timing, never speaker identity).
- Sibling takes (2 takes per 10-credit Suno call) and repeated judge passes are
  clustered rather than counted as independent songs.
- No prompt format is labeled 'proven' without sufficient blinded multi-call audio evidence.
"""
import difflib
import hashlib
import json
import re
from copy import deepcopy

from song_studio_vocal_director import (
    DEFAULT_CASTS,
    MODELS,
    RECOVERY_PLAYBOOK,
    compile_vocal_direction,
    digest,
    extract_performed_lyrics,
    verify_vocal_package,
)

FRAMEWORK_ID = "vocal-duet-evaluation"
FRAMEWORK_VERSION = "1.0.0"
STANDARD_CREDITS_PER_CALL = 10
TAKES_PER_CALL = 2

EVALUATION_DIMENSIONS = (
    "voice_separation",
    "assignment_accuracy",
    "unwanted_sung_instructions",
    "missing_lyrics",
    "vocal_sampling",
    "ending_completion",
    "musical_quality",
)

ENDING_CLASSES = (
    "natural_resolution",
    "clipped_at_cap",
    "premature_cutoff",
    "trailing_loop_or_gibberish",
)

VOCAL_SAMPLING_ARTIFACTS = (
    "pitched_chipmunk_sample",
    "unrequested_lo_fi_filter",
    "stutter_latch",
    "chopped_loop_artifact",
    "unrequested_crowd_sample",
)

# Original project-owned benchmark lyrics (zero third-party lyrics; concrete scene detail;
# cadence contrast engineered per Playbook 4.4).
BENCHMARK_LYRICS_TWO_MC = """[Verse 1]
Sodium streetlights flicker on the loading dock gate
Ledger in my coat pocket heavy with the freight weight
Counted every pallet while the diesel idled low
Nobody signed the manifest before they let it go
Grease on the padlock, frost along the rail
Checked twice for the seal on the overnight mail
Kept my boots quiet on the corrugated floor
Wait for the knock at the warehouse door

[Verse 2]
Clipboard snapping while the scanner beam blinks red
Three crates missing from the number that you read
Check the timestamp printed on the carbon-copy slip
Camera seven caught the shadow by the tailgate lip
Keys on the counter, radio static in the hall
Every alibi shrinks when the auditors call
Lock down the bay before the morning shift arrives
Truth stays sharp when the pressure survives"""

BENCHMARK_LYRICS_CONTRAST_MODES = """[Verse 1]
Concrete dust settles on the workbench vise
Measured every cut twice, paid the full price
Sparks hit the concrete, cold iron rings
Hands stay steady while the pendulum swings

[Verse 2]
Blueprints curled beside the Soldering lamp
Air in the basement turning heavy and damp
Count down the seconds till the circuit is live
Hold fast the lever when the currents arrive

[Chorus]
Carry the signal through the static and the rain
Nothing we forged here was ever built in vain
Hold open the shutters let the morning break through
Every promise we tempered still rings true"""

BENCHMARK_LYRICS_CHORUS_PATTERNS = """[Verse 1]
Lantern on the jetty where the tide pulls back
Salt on the timber and the mooring line slack
I kept the watch till the harbor bell rang
Tracing every word that the night wind sang

[Verse 2]
Footsteps echo on the wet plank pier
Clouds part wide and the channel lights clear
You held the compass while the current ran deep
Some vows are heavy and they stay ours to keep

[Chorus]
Raise up the beacon over black water wide (OVER THE TIDE!)
Stand at the rail on the windward side (STAND BY MY SIDE!)
No storm can sever what survived the night (THROUGH THE NIGHT!)
Guide every hull till it reaches the light (INTO THE LIGHT!)"""

SHARED_BOOM_BAP_BACKING = {
    "genre": "Gritty 94 BPM underground boom-bap hip-hop",
    "pulse": "94 BPM, 4/4, unquantized swung drum pocket with crisp dry snare on two and four",
    "players": "deep warm bassline locking kick pickups, dusty minor piano loop, midrange left open for vocals",
    "arc": "focused trade-off verses building tension to a decisive final bar stop",
    "mix": "dry upfront centered vocals, clear transient separation, controlled low end",
}

SHARED_HYBRID_CONTRAST_BACKING = {
    "genre": "Modern heavy rhythmic rock and hip-hop crossover",
    "pulse": "136 BPM, 4/4, tight halftime backbeat with locked kick and bass pulse",
    "players": "low palm-muted baritone guitar pulse, articulate clean sub bass, punchy dry acoustic drums",
    "arc": "tense rhythmic verses opening into a wide sustained chorus release and clean final stop",
    "mix": "upfront intelligible vocals separated cleanly above guitars and drums",
}

SHARED_DUET_CHORUS_BACKING = {
    "genre": "Driving modern Americana and atmospheric rock duet",
    "pulse": "116 BPM, 4/4, steady kick-and-rim pulse opening into full snare drive on chorus",
    "players": "close-miked acoustic and clean delayed electric guitars, warm precision bass, dynamic studio drums",
    "arc": "intimate alternating verses cresting into a full dual-voice chorus and resolved final chord",
    "mix": "clear stereo vocal separation, natural room warmth, crisp diction",
}


def _norm_token(word):
    return re.sub(r"[^\w']", "", word.casefold())


def _tokenize_words(text):
    raw = extract_performed_lyrics(text)["words"]
    return [_norm_token(w) for w in raw if _norm_token(w)]


def _blind_order(exp_id, arm_ids):
    return sorted(arm_ids, key=lambda aid: hashlib.sha256(f"{exp_id}:{aid}".encode("utf-8")).hexdigest())


def build_controlled_experiment_suite(*, model="v6.1", duration=60, planned_calls_per_arm=2):
    """Build the 6 preregistered single-variable Vocal Director comparison experiments.

    Zero credits are spent; returns compiled packages, invariance proofs, blind-order
    manifests, and exact credit budgets requiring separate owner authorization.
    """
    if model not in MODELS:
        raise ValueError(f"Unsupported model: {model}")
    if type(duration) is not int or not 30 <= duration <= 240:
        raise ValueError("Experiment duration must be between 30 and 240 seconds.")
    if type(planned_calls_per_arm) is not int or not 1 <= planned_calls_per_arm <= 20:
        raise ValueError("planned_calls_per_arm must be between 1 and 20.")

    common_controls = {
        "model": model,
        "duration": duration,
        "duration_strict": True,
        "custom_mode": True,
        "instrumental": False,
        "vocal_gender": None,
        "voice_id": None,
        "variety": 0,
        "max_mode": False,
    }

    experiments = []

    # --- VD-EXP-01: Anonymous Vocal A/B vs 4-Axis Acoustic + Cadence Profiles (Two Male Rappers) ---
    anon_two_male = [
        {
            "id": "voice_1",
            "label": "Vocal A",
            "gender_hint": "male",
            "register": "male rap voice",
            "timbre": "standard rap tone",
            "action": "rap",
            "cadence": "steady rap flow",
            "delivery": "confident delivery",
            "spatial": "centered vocal",
            "anchor": "Vocal A",
            "delivery_cue": "Male rap delivery",
        },
        {
            "id": "voice_2",
            "label": "Vocal B",
            "gender_hint": "male",
            "register": "male rap voice",
            "timbre": "standard rap tone",
            "action": "rap",
            "cadence": "steady rap flow",
            "delivery": "confident delivery",
            "spatial": "centered vocal",
            "anchor": "Vocal B",
            "delivery_cue": "Male rap delivery",
        },
    ]
    exp1_assign = [
        {"section": "Verse 1", "pattern": "solo_lead", "primary_voice": "voice_1"},
        {"section": "Verse 2", "pattern": "solo_lead", "primary_voice": "voice_2"},
    ]
    exp1_arm_a = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        voices=anon_two_male,
        section_assignments=exp1_assign,
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
        anchor_strategy="anonymous_ab_control",
        allow_anonymous_labels=True,
        allow_low_contrast=True,
    )
    exp1_arm_b = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=exp1_assign,
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
        anchor_strategy="repeated_descriptive_handoff",
    )
    experiments.append(
        {
            "experiment_id": "VD-EXP-01",
            "alternative_id": "alt-1-acoustic-cadence-profiles-vs-anonymous-ab",
            "title": "Two Male Rappers: Anonymous Vocal A/B Labels vs 4-Axis Register/Timbre/Cadence Profiles",
            "hypothesis": (
                "Explicit 4-axis contrast (deep gravelly behind-the-beat bass-baritone MC vs high nasal "
                "ahead-of-the-beat staccato tenor MC) increases blinded listener voice-separation and "
                "Verse 2 speaker-switch accuracy over anonymous Vocal A / Vocal B labels."
            ),
            "manipulated_variable": "vocal_identity_specification",
            "held_constant": ["lyrics", "backing_style_slots", "exclude", "section_boundaries", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {"arm_id": "arm_a_anonymous_ab", "label": "Anonymous Vocal A / Vocal B baseline", "package": exp1_arm_a},
                {"arm_id": "arm_b_four_axis_profiles", "label": "4-axis register/timbre/cadence profiles", "package": exp1_arm_b},
            ],
        }
    )

    # --- VD-EXP-02: Complete-Section Ownership vs 2-Line vs 1-Line Exchanges (Two Male Rappers) ---
    exp2_arm_section = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=[
            {"section": "Verse 1", "pattern": "section_handoff", "primary_voice": "voice_1"},
            {"section": "Verse 2", "pattern": "section_handoff", "primary_voice": "voice_2"},
        ],
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
    )
    exp2_arm_2line = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=[
            {"section": "Verse 1", "pattern": "line_by_line_exchange", "primary_voice": "voice_1", "secondary_voice": "voice_2", "turn_lines": 2},
            {"section": "Verse 2", "pattern": "line_by_line_exchange", "primary_voice": "voice_2", "secondary_voice": "voice_1", "turn_lines": 2},
        ],
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
    )
    exp2_arm_1line = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=[
            {"section": "Verse 1", "pattern": "line_by_line_exchange", "primary_voice": "voice_1", "secondary_voice": "voice_2", "turn_lines": 1},
            {"section": "Verse 2", "pattern": "line_by_line_exchange", "primary_voice": "voice_2", "secondary_voice": "voice_1", "turn_lines": 1},
        ],
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
    )
    experiments.append(
        {
            "experiment_id": "VD-EXP-02",
            "alternative_id": "alt-2-complete-section-ownership-vs-line-by-line",
            "title": "Turn Granularity: Complete-Section Ownership vs 2-Line Phrases vs 1-Line Rapid Exchanges",
            "hypothesis": (
                "Complete-section ownership yields lower role-swap and sung-cue-leakage rates than 1-line rapid "
                "exchanges on two male rappers, with 2-line phrase blocks testing intermediate turn granularity."
            ),
            "manipulated_variable": "turn_taking_granularity",
            "held_constant": ["lyrics", "voices", "backing_style_slots", "exclude", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {"arm_id": "arm_a_complete_section", "label": "8-line complete-section ownership", "package": exp2_arm_section},
                {"arm_id": "arm_b_two_line_turns", "label": "2-line phrase exchanges", "package": exp2_arm_2line},
                {"arm_id": "arm_c_single_line_turns", "label": "1-line rapid exchanges", "package": exp2_arm_1line},
            ],
        }
    )

    # --- VD-EXP-03: Global Style Only vs Section-Start Anchor vs Repeated Descriptive Handoff Anchors ---
    exp3_assign = [
        {"section": "Verse 1", "pattern": "line_by_line_exchange", "primary_voice": "voice_1", "secondary_voice": "voice_2", "turn_lines": 2},
        {"section": "Verse 2", "pattern": "line_by_line_exchange", "primary_voice": "voice_2", "secondary_voice": "voice_1", "turn_lines": 2},
    ]
    exp3_global = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=exp3_assign,
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
        anchor_strategy="global_style_only",
    )
    exp3_section_once = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=exp3_assign,
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
        anchor_strategy="section_header_only",
    )
    exp3_repeated = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="two_male_voices",
        section_assignments=exp3_assign,
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
        anchor_strategy="repeated_descriptive_handoff",
    )
    experiments.append(
        {
            "experiment_id": "VD-EXP-03",
            "alternative_id": "alt-3-repeated-descriptive-anchors-at-handoff",
            "title": "Handoff Anchor Persistence: Global Style Only vs Section Header vs Repeated Handoff Anchors",
            "hypothesis": (
                "Repeating identical compact descriptive [Vocal: ...] anchors at every 2-line handoff reduces "
                "mid-verse voice drift compared with global-Style-only or section-top-only cues, while monitoring "
                "whether extra brackets increase sung-instruction leaks."
            ),
            "manipulated_variable": "anchor_strategy",
            "held_constant": ["lyrics", "voices", "turn_schedule", "backing_style_slots", "exclude", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {"arm_id": "arm_a_global_style_only", "label": "Global Style dual-voice clause only", "package": exp3_global},
                {"arm_id": "arm_b_section_header_only", "label": "Single section-top vocal cue", "package": exp3_section_once},
                {"arm_id": "arm_c_repeated_handoff", "label": "Repeated compact anchor at each handoff", "package": exp3_repeated},
            ],
        }
    )

    # --- VD-EXP-04: Two Male Rappers vs Alternating Rapper + Melodic Singer vs Clean + Harsh Contrast ---
    exp4_assign = [
        {"section": "Verse 1", "pattern": "solo_lead", "primary_voice": "voice_1"},
        {"section": "Verse 2", "pattern": "solo_lead", "primary_voice": "voice_2"},
        {"section": "Chorus", "pattern": "harmony", "primary_voice": "voice_2", "secondary_voice": "voice_1"},
    ]
    exp4_rap_rap = compile_vocal_direction(
        title="Tempered Signal",
        lyrics=BENCHMARK_LYRICS_CONTRAST_MODES,
        cast_type="two_male_voices",
        section_assignments=exp4_assign,
        musical_style=SHARED_HYBRID_CONTRAST_BACKING,
        model=model,
        duration=duration,
    )
    exp4_rap_sung = compile_vocal_direction(
        title="Tempered Signal",
        lyrics=BENCHMARK_LYRICS_CONTRAST_MODES,
        cast_type="rap_sung_contrast",
        section_assignments=exp4_assign,
        musical_style=SHARED_HYBRID_CONTRAST_BACKING,
        model=model,
        duration=duration,
    )
    exp4_clean_harsh = compile_vocal_direction(
        title="Tempered Signal",
        lyrics=BENCHMARK_LYRICS_CONTRAST_MODES,
        cast_type="clean_harsh_contrast",
        section_assignments=exp4_assign,
        musical_style=SHARED_HYBRID_CONTRAST_BACKING,
        model=model,
        duration=duration,
    )
    experiments.append(
        {
            "experiment_id": "VD-EXP-04",
            "alternative_id": "alt-4-alternating-rapper-and-singer-arrangements",
            "title": "Vocal Mode Contrast: Two Male Rappers vs Rapper + Singer vs Clean + Harsh on Identical Lyrics",
            "hypothesis": (
                "Pairing contrasting vocal modes (percussive rap + melodic singing, or clean singing + harsh scream) "
                "produces stronger listener-verified speaker separation than same-mode two-male-rapper arrangements "
                "on identical lyrics, tempo, and backing."
            ),
            "manipulated_variable": "cast_vocal_mode_pairing",
            "held_constant": ["lyrics", "backing_style_slots", "exclude", "section_structure", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {"arm_id": "arm_a_two_male_rappers", "label": "Two male rappers (4-axis acoustic contrast)", "package": exp4_rap_rap},
                {"arm_id": "arm_b_rap_sung_contrast", "label": "Male rapper + female melodic singer", "package": exp4_rap_sung},
                {"arm_id": "arm_c_clean_harsh_contrast", "label": "Clean melodic singer + low harsh screamer", "package": exp4_clean_harsh},
            ],
        }
    )

    # --- VD-EXP-05: Call-and-Response vs Unison vs Pitched Harmony on Identical Chorus Lyrics ---
    def _chorus_arm(pattern_name):
        return compile_vocal_direction(
            title="Windward Beacon",
            lyrics=BENCHMARK_LYRICS_CHORUS_PATTERNS,
            cast_type="male_female_duet",
            section_assignments=[
                {"section": "Verse 1", "pattern": "solo_lead", "primary_voice": "voice_1"},
                {"section": "Verse 2", "pattern": "solo_lead", "primary_voice": "voice_2"},
                {"section": "Chorus", "pattern": pattern_name, "primary_voice": "voice_1", "secondary_voice": "voice_2"},
            ],
            musical_style=SHARED_DUET_CHORUS_BACKING,
            model=model,
            duration=duration,
        )

    experiments.append(
        {
            "experiment_id": "VD-EXP-05",
            "alternative_id": "alt-5-call-response-unison-harmony-patterns",
            "title": "Multi-Voice Chorus Patterns: Call-and-Response vs Octave Unison vs Third/Fifth Harmony",
            "hypothesis": (
                "Distinct interaction headers separate sequential parenthetical call-and-response answers from "
                "simultaneous pitch-locked unison and interval harmony on identical duet lyrics."
            ),
            "manipulated_variable": "chorus_interaction_pattern",
            "held_constant": ["lyrics", "voices", "verse_assignments", "backing_style_slots", "exclude", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {"arm_id": "arm_a_call_and_response", "label": "Sequential call-and-response", "package": _chorus_arm("call_and_response")},
                {"arm_id": "arm_b_octave_unison", "label": "Simultaneous octave unison", "package": _chorus_arm("unison")},
                {"arm_id": "arm_c_interval_harmony", "label": "Lead melody + third/fifth harmony", "package": _chorus_arm("harmony")},
            ],
        }
    )

    # --- VD-EXP-06: Recovery Methods Comparison on Defective Verse-2 Duet Swap Seed ---
    recovery_target_pkg = deepcopy(exp1_arm_b)
    solo_pass_mc1 = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="solo",
        voices=[deepcopy(DEFAULT_CASTS["two_male_voices"][0])],
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
    )
    solo_pass_mc2 = compile_vocal_direction(
        title="Loading Dock Manifest",
        lyrics=BENCHMARK_LYRICS_TWO_MC,
        cast_type="solo",
        voices=[deepcopy(DEFAULT_CASTS["two_male_voices"][1])],
        musical_style=SHARED_BOOM_BAP_BACKING,
        model=model,
        duration=duration,
    )
    experiments.append(
        {
            "experiment_id": "VD-EXP-06",
            "alternative_id": "alt-6-section-replacement-extension-multitrack-recovery",
            "title": "Duet Failure Recovery: Full Regeneration vs Replace Section vs Clean-Boundary Extend vs Two-Pass Stem Reconstruction",
            "hypothesis": (
                "On a defective seed where Verse 1 nailed MC 1 but Verse 2 collapsed into MC 1's voice, "
                "Clean-Boundary Extend preserves 100% of Verse 1 audio while Two-Pass Solo-Persona Cover + DAW Stem "
                "Comping guarantees speaker separation at 2x credit cost."
            ),
            "manipulated_variable": "post_generation_recovery_workflow",
            "held_constant": ["lyrics", "backing_style_slots", "exclude", "model", "duration", "controls"],
            "controls": deepcopy(common_controls),
            "arms": [
                {
                    "arm_id": "arm_a_full_regeneration",
                    "label": "Full single-pass regeneration from scratch",
                    "recovery_method": "full_regeneration",
                    "calls_per_attempt": 1,
                    "package": deepcopy(recovery_target_pkg),
                },
                {
                    "arm_id": "arm_b_replace_section_verse2",
                    "label": "In-place Replace Section on Verse 2 only",
                    "recovery_method": "replace_section",
                    "calls_per_attempt": 1,
                    "target_section": "Verse 2",
                    "package": deepcopy(recovery_target_pkg),
                },
                {
                    "arm_id": "arm_c_clean_boundary_extend",
                    "label": "Extend from Verse 1 -> Verse 2 downbeat boundary",
                    "recovery_method": "clean_boundary_extend",
                    "calls_per_attempt": 1,
                    "target_section": "Verse 2",
                    "package": deepcopy(recovery_target_pkg),
                },
                {
                    "arm_id": "arm_d_multitrack_stem_comp",
                    "label": "Two-pass solo-persona generation/Cover + stem timeline reconstruction",
                    "recovery_method": "multitrack_stem_reconstruction",
                    "calls_per_attempt": 2,
                    "package": deepcopy(recovery_target_pkg),
                    "component_solo_packages": {
                        "voice_1_pass": solo_pass_mc1,
                        "voice_2_pass": solo_pass_mc2,
                    },
                },
            ],
        }
    )

    total_calls = 0
    for exp in experiments:
        exp_calls = 0
        for arm in exp["arms"]:
            mult = arm.get("calls_per_attempt", 1)
            arm_calls = planned_calls_per_arm * mult
            arm["planned_calls"] = arm_calls
            arm["planned_takes"] = arm_calls * TAKES_PER_CALL
            arm["estimated_standard_credits"] = arm_calls * STANDARD_CREDITS_PER_CALL
            exp_calls += arm_calls
        exp["blind_listening_order"] = _blind_order(exp["experiment_id"], [a["arm_id"] for a in exp["arms"]])
        exp["planned_calls"] = exp_calls
        exp["planned_takes"] = exp_calls * TAKES_PER_CALL
        exp["estimated_standard_credits"] = exp_calls * STANDARD_CREDITS_PER_CALL
        exp["executed_calls"] = 0
        exp["credits_spent"] = 0
        exp["status"] = "planned_unexecuted"
        exp["authorization_required"] = True
        exp["proven"] = False
        total_calls += exp_calls

    suite = {
        "framework": FRAMEWORK_ID,
        "version": FRAMEWORK_VERSION,
        "evaluation_dimensions": list(EVALUATION_DIMENSIONS),
        "experiments": experiments,
        "budget_summary": {
            "planned_calls_per_arm_unit": planned_calls_per_arm,
            "total_planned_calls": total_calls,
            "total_planned_takes": total_calls * TAKES_PER_CALL,
            "estimated_standard_credits": total_calls * STANDARD_CREDITS_PER_CALL,
            "credits_spent": 0,
            "paid_inference_executed": False,
            "authorization_required": True,
        },
        "evidence_policy": (
            "Preregistered offline benchmark only. Zero credits spent and zero audio takes generated. "
            "Do not describe any arm as proven until authorized multi-call blinded human-listened audio "
            "results are recorded and verified."
        ),
    }
    suite["suite_sha256"] = digest({k: v for k, v in suite.items() if k != "suite_sha256"})
    return suite


def verify_experiment_controls(suite):
    """Prove every experiment in the suite holds lyrics, musical backing, model, duration, and controls constant."""
    if not isinstance(suite, dict) or suite.get("framework") != FRAMEWORK_ID:
        return {"valid": False, "failures": ["Invalid suite header."]}

    failures = []
    if suite.get("budget_summary", {}).get("credits_spent") != 0:
        failures.append("Suite claims nonzero credits_spent without authorized execution ledger.")
    if suite.get("budget_summary", {}).get("paid_inference_executed") is not False:
        failures.append("Suite must have paid_inference_executed=False.")

    expected_sha = digest({k: v for k, v in suite.items() if k != "suite_sha256"})
    if suite.get("suite_sha256") != expected_sha:
        failures.append("Suite SHA-256 integrity mismatch.")

    for exp in suite.get("experiments", []):
        eid = exp.get("experiment_id", "unknown")
        if exp.get("credits_spent") != 0 or exp.get("proven") is not False or exp.get("status") != "planned_unexecuted":
            failures.append(f"{eid}: invalid unexecuted status or premature proven claim.")

        arms = exp.get("arms", [])
        if len(arms) < 2:
            failures.append(f"{eid}: requires at least 2 comparison arms.")
            continue

        word_hashes = set()
        line_hashes = set()
        backing_tuples = set()
        exclude_set = set()
        control_tuples = set()

        for arm in arms:
            pkg = arm.get("package")
            is_control = arm.get("arm_id") == "arm_a_anonymous_ab"
            if not verify_vocal_package(pkg, allow_benchmark_controls=is_control):
                failures.append(f"{eid}/{arm.get('arm_id')}: package failed verify_vocal_package.")
                continue
            extracted = extract_performed_lyrics(pkg["fields"]["lyrics"])
            word_hashes.add(extracted["words_sha256"])
            line_hashes.add(extracted["lines_sha256"])

            sp = pkg["style_parts"]
            backing_tuples.add((sp["genre"], sp["pulse"], sp["players"], sp["arc"], sp["mix"]))
            exclude_set.add(pkg["fields"]["exclude"])

            po = pkg["provider_options"]
            control_tuples.add(
                (
                    po.get("model"),
                    po.get("duration"),
                    po.get("duration_strict"),
                    po.get("variety"),
                    po.get("max_mode"),
                    po.get("instrumental"),
                    po.get("vocal_gender"),
                )
            )
            for sub_name, sub_pkg in (arm.get("component_solo_packages") or {}).items():
                if not verify_vocal_package(sub_pkg):
                    failures.append(f"{eid}/{arm.get('arm_id')}/{sub_name}: solo component failed verify_vocal_package.")

        if len(word_hashes) != 1 or len(line_hashes) != 1:
            failures.append(f"{eid}: performed lyrics differ across arms (confounded lyric variable).")
        if len(backing_tuples) != 1:
            failures.append(f"{eid}: non-vocal musical backing slots differ across arms.")
        if len(exclude_set) != 1:
            failures.append(f"{eid}: Exclude field differs across arms.")
        if len(control_tuples) != 1:
            failures.append(f"{eid}: model, duration, or slider controls differ across arms.")

    return {
        "valid": len(failures) == 0,
        "experiment_count": len(suite.get("experiments", [])),
        "failures": failures,
    }


def evaluate_take_observation(package, observation, *, allow_benchmark_controls=False):
    """Score one generated audio take across all 7 required Vocal Director dimensions.

    Enforces that speaker separation and line-assignment accuracy require human
    listening (automated alignment alone cannot verify speaker identity).
    """
    if not verify_vocal_package(package, allow_benchmark_controls=allow_benchmark_controls):
        raise ValueError("Cannot evaluate take against an unverified vocal package.")
    if not isinstance(observation, dict):
        raise ValueError("observation must be a mapping.")

    call_id = str(observation.get("call_id", "")).strip()
    take_id = str(observation.get("take_id", "")).strip()
    if not call_id or not take_id:
        raise ValueError("observation requires nonempty call_id and take_id.")
    take_index = observation.get("take_index", 1)
    if take_index not in (1, 2):
        raise ValueError("take_index must be 1 or 2 (each Suno call returns 2 sibling takes).")

    is_multi_voice = (
        package["validation_receipt"]["voice_count"] > 1
        and not package["validation_receipt"]["single_singer_multi_mode"]
    )
    human_listened = observation.get("human_listener_verified") is True

    # 1. Voice separation
    sep_in = observation.get("voice_separation") or {}
    if is_multi_voice and not human_listened:
        voice_separation = {
            "verified": False,
            "status": "unverified_requires_human_listening",
            "distinctness_rating": None,
            "normalized_score": None,
            "timbral_collapse_detected": None,
        }
    else:
        rating = sep_in.get("distinctness_rating", 5 if not is_multi_voice else None)
        if rating is not None and (type(rating) is not int or not 1 <= rating <= 5):
            raise ValueError("voice_separation.distinctness_rating must be an integer 1..5.")
        collapse = bool(sep_in.get("timbral_collapse_detected", False))
        norm_sep = None if rating is None else round((rating - 1) / 4.0, 4)
        voice_separation = {
            "verified": human_listened or not is_multi_voice,
            "status": "evaluated" if rating is not None else "missing_rating",
            "distinctness_rating": rating,
            "normalized_score": norm_sep,
            "timbral_collapse_detected": collapse,
            "register_contrast_audible": bool(sep_in.get("register_contrast_audible", not collapse)),
            "cadence_contrast_audible": bool(sep_in.get("cadence_contrast_audible", not collapse)),
        }

    # 2. Assignment accuracy (per-line / per-turn speaker attribution)
    line_annotations = observation.get("line_assignments")
    expected_total_lines = extract_performed_lyrics(package["fields"]["lyrics"])["line_count"]
    if is_multi_voice and not human_listened:
        assignment_accuracy = {
            "verified": False,
            "status": "unverified_requires_human_listening",
            "exact_line_accuracy": None,
            "swap_count": None,
            "swap_rate": None,
            "bleed_count": None,
            "bleed_rate": None,
        }
    elif isinstance(line_annotations, list) and line_annotations:
        total = len(line_annotations)
        correct = 0
        swaps = 0
        bleeds = 0
        for row in line_annotations:
            exp_v = set(row.get("expected_voices") or ())
            obs_v = set(row.get("observed_voices") or ())
            has_bleed = bool(row.get("bleed", False))
            if has_bleed:
                bleeds += 1
            if exp_v and obs_v == exp_v and not has_bleed:
                correct += 1
            elif exp_v and obs_v and obs_v != exp_v:
                swaps += 1
        assignment_accuracy = {
            "verified": human_listened,
            "status": "evaluated",
            "annotated_lines": total,
            "expected_lines": expected_total_lines,
            "exact_line_accuracy": round(correct / total, 4),
            "swap_count": swaps,
            "swap_rate": round(swaps / total, 4),
            "bleed_count": bleeds,
            "bleed_rate": round(bleeds / total, 4),
        }
    else:
        assignment_accuracy = {
            "verified": False,
            "status": "not_annotated",
            "exact_line_accuracy": None,
            "swap_count": None,
            "swap_rate": None,
            "bleed_count": None,
            "bleed_rate": None,
        }

    # 3. Unwanted sung instructions
    leaked_cues = observation.get("sung_instruction_phrases") or []
    if not isinstance(leaked_cues, list) or any(not isinstance(x, str) for x in leaked_cues):
        raise ValueError("sung_instruction_phrases must be a list of strings.")
    unwanted_sung_instructions = {
        "sung_instruction_count": len(leaked_cues),
        "leaked_phrases": leaked_cues,
        "clean_of_sung_instructions": len(leaked_cues) == 0,
    }

    # 4. Missing lyrics (sequence alignment of reference vs transcribed sung words)
    ref_tokens = _tokenize_words(package["fields"]["lyrics"])
    transcript = observation.get("sung_transcript")
    if isinstance(transcript, str):
        obs_tokens = _tokenize_words(transcript)
        matcher = difflib.SequenceMatcher(a=ref_tokens, b=obs_tokens, autojunk=False)
        matched = sum(block.size for block in matcher.get_matching_blocks())
        missing = max(0, len(ref_tokens) - matched)
        extra = max(0, len(obs_tokens) - matched)
        recall = round(matched / max(1, len(ref_tokens)), 4)
        missing_lyrics = {
            "status": "evaluated",
            "reference_word_count": len(ref_tokens),
            "observed_word_count": len(obs_tokens),
            "matched_word_count": matched,
            "missing_word_count": missing,
            "missing_word_rate": round(missing / max(1, len(ref_tokens)), 4),
            "extra_or_substituted_word_count": extra,
            "word_recall": recall,
        }
    else:
        missing_lyrics = {
            "status": "transcript_not_supplied",
            "reference_word_count": len(ref_tokens),
            "missing_word_count": None,
            "missing_word_rate": None,
            "word_recall": None,
        }

    # 5. Vocal sampling artifacts
    samp_in = observation.get("vocal_sampling_artifacts") or []
    if not isinstance(samp_in, list):
        raise ValueError("vocal_sampling_artifacts must be a list.")
    for item in samp_in:
        if item not in VOCAL_SAMPLING_ARTIFACTS:
            raise ValueError(f"Unsupported vocal sampling artifact label: {item}")
    vocal_sampling = {
        "unintended_sampling_detected": len(samp_in) > 0,
        "artifact_count": len(samp_in),
        "artifacts": list(dict.fromkeys(samp_in)),
    }

    # 6. Ending completion
    end_in = observation.get("ending") or {}
    ending_class = end_in.get("ending_class", "natural_resolution")
    if ending_class not in ENDING_CLASSES:
        raise ValueError(f"Unsupported ending_class: {ending_class}")
    actual_dur = end_in.get("actual_duration_seconds")
    if actual_dur is not None and (not isinstance(actual_dur, (int, float)) or actual_dur <= 0):
        raise ValueError("actual_duration_seconds must be a positive number.")
    target_dur = package["provider_options"].get("duration")
    final_line_done = bool(end_in.get("final_lyric_completed", ending_class == "natural_resolution"))
    ending_completion = {
        "ending_class": ending_class,
        "final_lyric_completed": final_line_done,
        "natural_resolution": ending_class == "natural_resolution" and final_line_done,
        "target_duration_seconds": target_dur,
        "actual_duration_seconds": actual_dur,
        "duration_delta_seconds": (
            round(float(actual_dur) - float(target_dur), 2)
            if (actual_dur is not None and target_dur is not None)
            else None
        ),
    }

    # 7. Musical quality (kept strictly separate from hard technical checks)
    qual_in = observation.get("musical_quality") or {}
    ratings = {}
    for axis in ("vocal_conviction", "rhythmic_pocket", "mix_intelligibility", "overall_musical_quality"):
        val = qual_in.get(axis)
        if val is not None:
            if type(val) is not int or not 1 <= val <= 5:
                raise ValueError(f"musical_quality.{axis} must be an integer 1..5.")
            ratings[axis] = val
    mean_quality = round(sum(ratings.values()) / len(ratings), 3) if ratings else None
    musical_quality = {
        "listener_id": str(qual_in.get("listener_id", "unspecified")),
        "blinded": bool(qual_in.get("blinded", False)),
        "ratings": ratings,
        "mean_rating": mean_quality,
    }

    technical_gate_pass = (
        voice_separation.get("verified") is True
        and not voice_separation.get("timbral_collapse_detected")
        and (voice_separation.get("distinctness_rating") or 0) >= 4
        and (not is_multi_voice or (assignment_accuracy.get("exact_line_accuracy") or 0.0) >= 0.9)
        and unwanted_sung_instructions["clean_of_sung_instructions"]
        and (missing_lyrics.get("missing_word_rate") is not None and missing_lyrics["missing_word_rate"] <= 0.05)
        and not vocal_sampling["unintended_sampling_detected"]
        and ending_completion["natural_resolution"]
    )

    report = {
        "call_id": call_id,
        "take_id": take_id,
        "take_index": take_index,
        "human_listener_verified": human_listened,
        "non_target_preserved": observation.get("non_target_preserved"),
        "metrics": {
            "voice_separation": voice_separation,
            "assignment_accuracy": assignment_accuracy,
            "unwanted_sung_instructions": unwanted_sung_instructions,
            "missing_lyrics": missing_lyrics,
            "vocal_sampling": vocal_sampling,
            "ending_completion": ending_completion,
            "musical_quality": musical_quality,
        },
        "technical_gate_pass": technical_gate_pass,
    }
    report["evaluation_sha256"] = digest({k: v for k, v in report.items() if k != "evaluation_sha256"})
    return report


def summarize_experiment_results(experiment, observations_by_arm, *, min_independent_calls=5):
    """Aggregate evaluated takes by arm, clustering sibling takes by call_id and preventing premature proof claims."""
    arms = {a["arm_id"]: a for a in experiment.get("arms", [])}
    if not arms:
        raise ValueError("Experiment has no arms.")

    arm_summaries = {}
    total_calls = 0
    all_blinded_human = True
    seen_take_ids = {}
    seen_call_arms = {}

    for arm_id, arm in arms.items():
        if observations_by_arm and set(observations_by_arm) - set(arms):
            unknown = sorted(set(observations_by_arm) - set(arms))[0]
            raise ValueError(f"Observations supplied for unknown arm_id '{unknown}'.")
        raw_obs = (observations_by_arm or {}).get(arm_id) or []
        is_control = arm_id == "arm_a_anonymous_ab"
        evaluated = [
            evaluate_take_observation(arm["package"], obs, allow_benchmark_controls=is_control)
            for obs in raw_obs
        ]
        # Reject duplicate take_ids, duplicate (call_id, take_index), >2 takes/call,
        # and call_ids reused across different comparison arms!
        calls = {}
        for ev in evaluated:
            tid = ev["take_id"]
            cid = ev["call_id"]
            t_idx = ev["take_index"]
            if tid in seen_take_ids:
                raise ValueError(
                    f"Duplicate take_id '{tid}' detected across experiment observations "
                    f"(arms '{seen_take_ids[tid]}' and '{arm_id}')."
                )
            seen_take_ids[tid] = arm_id
            if cid in seen_call_arms and seen_call_arms[cid] != arm_id:
                raise ValueError(
                    f"Reused call_id '{cid}' across comparison arms '{seen_call_arms[cid]}' and '{arm_id}'."
                )
            seen_call_arms[cid] = arm_id
            bucket = calls.setdefault(cid, [])
            if any(existing["take_index"] == t_idx for existing in bucket):
                raise ValueError(f"Duplicate take_index {t_idx} on call_id '{cid}' in arm '{arm_id}'.")
            if len(bucket) >= TAKES_PER_CALL:
                raise ValueError(f"call_id '{cid}' exceeds {TAKES_PER_CALL} takes per generation call.")
            bucket.append(ev)

        indep_calls = len(calls)
        total_calls += indep_calls
        if not evaluated:
            all_blinded_human = False
            arm_summaries[arm_id] = {
                "arm_id": arm_id,
                "independent_calls": 0,
                "takes_evaluated": 0,
                "call_level_pass_rate": None,
                "mean_voice_separation": None,
                "mean_assignment_accuracy": None,
                "sung_instruction_leak_takes": 0,
                "mean_missing_word_rate": None,
                "vocal_sampling_artifact_takes": 0,
                "natural_ending_rate": None,
                "mean_musical_quality": None,
            }
            continue

        for ev in evaluated:
            if not (ev["human_listener_verified"] and ev["metrics"]["musical_quality"]["blinded"]):
                all_blinded_human = False

        # Call-level best-of-two AND both-take mean metrics
        call_passes = sum(1 for takes in calls.values() if any(t["technical_gate_pass"] for t in takes))
        sep_vals = [
            t["metrics"]["voice_separation"]["normalized_score"]
            for t in evaluated
            if t["metrics"]["voice_separation"]["normalized_score"] is not None
        ]
        acc_vals = [
            t["metrics"]["assignment_accuracy"]["exact_line_accuracy"]
            for t in evaluated
            if t["metrics"]["assignment_accuracy"]["exact_line_accuracy"] is not None
        ]
        miss_vals = [
            t["metrics"]["missing_lyrics"]["missing_word_rate"]
            for t in evaluated
            if t["metrics"]["missing_lyrics"]["missing_word_rate"] is not None
        ]
        qual_vals = [
            t["metrics"]["musical_quality"]["mean_rating"]
            for t in evaluated
            if t["metrics"]["musical_quality"]["mean_rating"] is not None
        ]
        natural_endings = sum(1 for t in evaluated if t["metrics"]["ending_completion"]["natural_resolution"])

        arm_summaries[arm_id] = {
            "arm_id": arm_id,
            "independent_calls": indep_calls,
            "takes_evaluated": len(evaluated),
            "call_level_best_of_two_pass_rate": round(call_passes / indep_calls, 4),
            "take_level_pass_rate": round(sum(1 for t in evaluated if t["technical_gate_pass"]) / len(evaluated), 4),
            "mean_voice_separation": round(sum(sep_vals) / len(sep_vals), 4) if sep_vals else None,
            "mean_assignment_accuracy": round(sum(acc_vals) / len(acc_vals), 4) if acc_vals else None,
            "sung_instruction_leak_takes": sum(
                1 for t in evaluated if not t["metrics"]["unwanted_sung_instructions"]["clean_of_sung_instructions"]
            ),
            "mean_missing_word_rate": round(sum(miss_vals) / len(miss_vals), 4) if miss_vals else None,
            "vocal_sampling_artifact_takes": sum(
                1 for t in evaluated if t["metrics"]["vocal_sampling"]["unintended_sampling_detected"]
            ),
            "natural_ending_rate": round(natural_endings / len(evaluated), 4),
            "mean_musical_quality": round(sum(qual_vals) / len(qual_vals), 3) if qual_vals else None,
        }

    sufficient_sample = all(s["independent_calls"] >= min_independent_calls for s in arm_summaries.values())
    if total_calls == 0:
        evidence_grade = "planned_unexecuted"
    elif not all_blinded_human:
        evidence_grade = "unblinded_or_unverified_observation"
    elif not sufficient_sample:
        evidence_grade = "preliminary_insufficient_sample"
    else:
        evidence_grade = "controlled_empirical_comparison"

    return {
        "experiment_id": experiment.get("experiment_id"),
        "evidence_grade": evidence_grade,
        "format_proven": False if evidence_grade != "controlled_empirical_comparison" else True,
        "min_independent_calls_required": min_independent_calls,
        "all_blinded_human_verified": all_blinded_human and total_calls > 0,
        "arms": arm_summaries,
    }


def build_cross_model_vocal_matrix(*, cast_type="two_male_voices", models=MODELS, duration=60, planned_calls_per_model=1):
    """Build a matched cross-model vocal benchmark holding lyrics, Style, Exclude, duration, and Variety=0 fixed."""
    if not isinstance(models, (list, tuple)) or len(models) < 2 or any(m not in MODELS for m in models):
        raise ValueError("models must contain at least 2 supported Suno v6-family models.")
    if type(planned_calls_per_model) is not int or not 1 <= planned_calls_per_model <= 10:
        raise ValueError("planned_calls_per_model must be between 1 and 10.")

    arms = []
    for model_name in models:
        pkg = compile_vocal_direction(
            title=f"Cross-Model {cast_type}",
            lyrics=BENCHMARK_LYRICS_TWO_MC if cast_type == "two_male_voices" else BENCHMARK_LYRICS_CHORUS_PATTERNS,
            cast_type=cast_type,
            musical_style=SHARED_BOOM_BAP_BACKING if cast_type == "two_male_voices" else SHARED_DUET_CHORUS_BACKING,
            model=model_name,
            duration=duration,
        )
        arms.append(
            {
                "arm_id": f"model_{model_name.replace('.', '_').replace('-', '_')}",
                "model": model_name,
                "planned_calls": planned_calls_per_model,
                "planned_takes": planned_calls_per_model * TAKES_PER_CALL,
                "estimated_standard_credits": planned_calls_per_model * STANDARD_CREDITS_PER_CALL,
                "package": pkg,
            }
        )

    # Confirm exact prompt identity across every model arm.
    fields_set = {(a["package"]["fields"]["lyrics"], a["package"]["fields"]["style"], a["package"]["fields"]["exclude"]) for a in arms}
    if len(fields_set) != 1:
        raise RuntimeError("Cross-model vocal matrix failed prompt invariance check.")

    total_calls = len(arms) * planned_calls_per_model
    return {
        "experiment_id": f"VD-MODEL-MATRIX-{cast_type.upper()}",
        "cast_type": cast_type,
        "manipulated_variable": "suno_model_version",
        "held_constant": ["lyrics", "style", "exclude", "section_manifest", "duration", "variety=0"],
        "arms": arms,
        "blind_listening_order": _blind_order(f"VD-MODEL-{cast_type}", [a["arm_id"] for a in arms]),
        "total_planned_calls": total_calls,
        "total_planned_takes": total_calls * TAKES_PER_CALL,
        "estimated_standard_credits": total_calls * STANDARD_CREDITS_PER_CALL,
        "credits_spent": 0,
        "paid_inference_executed": False,
        "authorization_required": True,
        "proven": False,
    }
