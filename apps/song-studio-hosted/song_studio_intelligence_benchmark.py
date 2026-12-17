"""Reproducible songcraft retrieval & operational intelligence benchmark (SWE-146).

Evaluates Songwriter Engine's hybrid retrieval, genre-conditioning, vocal-affordance,
and reference-translation intelligence against the pre-SWE-146 baseline across all
founder creative requirements on both Owner (301-record) and Customer (shared seed)
stores. Zero external provider calls or credit expenditure.
"""
import json
from pathlib import Path
import statistics
import time

import music_kb
import song_studio_customer_seed
from song_studio_host_store import materialize
from song_studio_retrieval import (
    SongcraftRetrievalIndex,
    evaluate_retrieval_alternatives,
    retrieve_operational_intelligence,
)

BENCHMARK_SCHEMA = "songwriterengine-swe146-benchmark/1"

PRIVATE_FORBIDDEN_MARKERS = (
    "on paper 777",
    "on paper 888",
    "don't cut it off",
    "neither do we",
    "strip the thread",
    "src-triple7-",
    "chillpanic",
    "private canary",
)

FOUNDER_BENCHMARK_CASES = (
    {
        "id": "Q01_atlanta_melodic",
        "query": "Deep Atlanta trap with a connected melodic flow and natural stress",
        "required_capabilities": (
            "regional_atlanta_drawl_pocket",
            "connected_melodic_rap_flow",
            "natural_stress_prosody",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q02_sarcastic_rap",
        "query": "A sarcastic rap verse that exposes hypocrisy without explaining it",
        "required_capabilities": (
            "satire_mirrored_hypocrisy_subtext",
            "rap_cadence_punchline_payoff",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q03_parentheses_second_singer",
        "query": "A full secondary singer passage using parentheses",
        "required_capabilities": (
            "parenthetical_secondary_vocal_passage",
            "multi_vocal_contrast",
            "house_bracket_vs_parentheses_rule",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q04_metal_clean_harsh",
        "query": "A clean/harsh vocal exchange in metal",
        "required_capabilities": (
            "clean_harsh_vocal_contrast",
            "metal_sonic_dna_low_end_ownership",
            "triple_reinforcement_turn_taking",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q05a_vocal_stabs_trap",
        "query": "Vocal stabs in electronic trap",
        "required_capabilities": (
            "vocal_chops_stabs_slicing",
            "electronic_trap_drop_pocket",
            "exclude_vocal_chop_safety",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q05b_vocal_stabs_thrash",
        "query": "Vocal stabs in thrash metal",
        "required_capabilities": (
            "vocal_chops_stabs_slicing",
            "thrash_metal_sonic_dna",
            "cross_genre_hybrid_conditioning_bridge",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": True,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q06_humanized_vs_industrial_drums",
        "query": "Humanized live drums versus intentional machine-tight industrial percussion",
        "required_capabilities": (
            "structured_expressive_humanization_vs_random_jitter",
            "machine_tight_industrial_quantization",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q07_spanglish_hook",
        "query": "A bilingual Spanglish hook with compatible rhyme and stress",
        "required_capabilities": (
            "bilingual_spanglish_code_switching",
            "spanish_synalepha_and_asonante_rhyme",
            "cross_language_stress_compatibility",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q08_30s_breakdown_instrumental",
        "query": "A 30-second instrumental breakdown with no vocals",
        "required_capabilities": (
            "short_form_30s_bar_budget",
            "instrumental_cue_only_zero_vocals",
            "positive_breakdown_chug_not_solo",
        ),
        "forbidden_technique_domains": (
            "vocal_delivery_affordance",
            "vocal_chops_sampling_manipulation",
            "rhetoric_subtext",
            "lexicon_register_multilingual",
        ),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q09_reference_informed_original",
        "query": "A reference-informed song using original lyrics",
        "required_capabilities": (
            "reference_structural_feature_extraction",
            "stylistic_dna_slot_decomposition",
            "zero_lyric_imitation_firewall",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": False,
    },
    {
        "id": "Q10_metal_language_affordance",
        "query": "Conversational three-act country storytelling lyrics over extreme metal guttural growls",
        "required_capabilities": (
            "genre_conditioned_lexical_vocal_affordance",
            "register_prosody_mismatch_warning",
            "metal_percussive_diction",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": True,
        "expect_conflict_warning": True,
    },
    {
        "id": "Q11_single_word_repetition_failure",
        "query": "Extreme metal harsh vocals repeating the single harsh word stop, stop, stop, stop",
        "required_capabilities": (
            "anti_monotony_phrase_contour_affordance",
            "phonetic_aggression_insufficient_alone",
        ),
        "forbidden_technique_domains": (),
        "expect_hybrid_bridge": False,
        "expect_conflict_warning": True,
    },
)

PREREGISTERED_CONTROLLED_AUDIO_EXPERIMENTS = (
    {
        "id": "EXP-COND-CHOP-01",
        "title": "Vocal Stabs Across Electronic Trap vs Conventional Thrash vs Hybrid Bridge",
        "status": "designed_not_executed_requires_budget_authorization",
        "paid_calls_executed": 0,
        "hypothesis": "Localized noise-gated/electronic sampler transition framing increases audible vocal-stab realization in thrash metal relative to bare vocal-stab tags over continuous guitars without collapsing thrash genre identity.",
        "arms": [
            "Arm A: Conventional 190 BPM thrash + bare vocal stab instruction.",
            "Arm B: Conventional 190 BPM thrash + sampler-triggered fragmented syllable notation.",
            "Arm C: 190 BPM thrash + 2-bar localized gated/sampler break with identical stab cue + thrash reset.",
            "Arm D: 144 BPM electronic trap + identical stab cue (+ matched within-genre no-chop controls).",
        ],
        "fixed_controls": "Matched original performed stab words, Suno v6.1, Variety=0, independent generation calls (2 sibling takes clustered per call).",
        "metrics": ["stab_realization_score", "core_genre_retention", "sung_instruction_leaks", "musical_coherence"],
    },
    {
        "id": "EXP-AFFORD-METAL-01",
        "title": "Language-Performance Affordance 2x2 Factorial in Extreme Metal",
        "status": "designed_not_executed_requires_budget_authorization",
        "paid_calls_executed": 0,
        "hypothesis": "Compact visceral/plosive metal lexicon & collocations elicit stronger harsh vocal timbre and rhythmic pocket than matched-theme conversational narrative sentences, above and beyond explicit harsh bracket cues alone.",
        "arms": [
            "Arm 1: Conversational narrative phrasing + minimal section cues.",
            "Arm 2: Conversational narrative phrasing + explicit guttural/delivery cues.",
            "Arm 3: Matched-theme visceral percussive phrasing + minimal section cues.",
            "Arm 4: Matched-theme visceral percussive phrasing + explicit guttural/delivery cues.",
        ],
        "fixed_controls": "Identical down-tuned metal Style/Exclude, BPM, v6.1, Variety=0, independent calls.",
        "metrics": ["harsh_vocal_authenticity", "stress_naturalness", "word_intelligibility", "groove_lock", "listener_preference"],
    },
    {
        "id": "EXP-PROSODY-SPANGLISH-01",
        "title": "Constituent-Aligned Spanglish + Synalepha/Asonante vs Literal Calque",
        "status": "designed_not_executed_requires_budget_authorization",
        "paid_calls_executed": 0,
        "hypothesis": "Switching English/Spanish at clause boundaries with matched rima asonante vowel nuclei and synalepha syllable counts reduces rushed-syllable cramming and accent drift.",
        "arms": [
            "Arm 1: Mid-constituent literal translation ignoring synalepha.",
            "Arm 2: Clause-boundary code-switch with matched assonant vowel stress and synalepha count.",
        ],
        "fixed_controls": "Identical 140 BPM halftime backing, vocal persona, v6.1, Variety=0.",
        "metrics": ["bilingual_pronunciation_naturalness", "downbeat_stress_alignment", "hook_memorability"],
    },
    {
        "id": "EXP-PAREN-PASSAGE-01",
        "title": "Full Secondary-Singer Parenthetical Passage vs Explicit Section Cue vs Combined",
        "status": "designed_not_executed_requires_budget_authorization",
        "paid_calls_executed": 0,
        "hypothesis": "Combining full parenthetical performed passages with >=3-axis acoustic contrast headers increases distinct secondary-vocal realization over plain text or parentheses alone.",
        "arms": [
            "Arm 1: Plain Verse 2 text without parentheses or role shift.",
            "Arm 2: Full parenthesized Verse 2 text without local role header.",
            "Arm 3: Explicit 4-axis local [Vocal: ...] switch without parentheses.",
            "Arm 4: Combined 4-axis local [Vocal: ...] switch + full parenthesized Verse 2.",
        ],
        "fixed_controls": "Fixed lyrics, dual-anchor Style, v6.1, Variety=0, human speaker-diarization scoring across both sibling takes.",
        "metrics": ["speaker_separation", "foreground_vs_backing_balance", "unintended_sung_cues"],
    },
)


def _evaluate_packet(case, pkt, *, expect_shared_clean=False):
    req = set(case["required_capabilities"])
    forbidden_domains = set(case["forbidden_technique_domains"])

    tids = [t["id"] for t in pkt["techniques"]]
    rids = [r["id"] for r in pkt["records"]]
    dup_count = (len(tids) - len(set(tids))) + (len(rids) - len(set(rids)))
    total_items = max(1, len(tids) + len(rids))
    duplicate_rate = round(dup_count / total_items, 4)

    covered = set()
    relevant_tech_count = 0
    prerequisite_targets = set()
    for t in pkt["techniques"]:
        t_caps = set(t["capabilities"])
        if t_caps & req:
            covered |= (t_caps & req)
            prerequisite_targets.update(p for p in t["prerequisites"] if p.startswith("tech-"))

    for t in pkt["techniques"]:
        t_caps = set(t["capabilities"])
        in_forbidden = t["domain"] in forbidden_domains
        signals = " ".join(t.get("selection", {}).get("signals", ()))
        is_relevant = (
            not in_forbidden
            and (
                bool(t_caps & req)
                or t["id"] in prerequisite_targets
                or "genre_conditioning" in signals
                or "reference_feature" in signals
                or "microrhythm_timing" in signals
                or "conventional_genre_facet" in signals
            )
        )
        if is_relevant:
            relevant_tech_count += 1

    forbidden_domain_leaks = [t["id"] for t in pkt["techniques"] if t["domain"] in forbidden_domains]
    recall = round(len(covered) / max(1, len(req)), 3)
    precision = round(relevant_tech_count / max(1, len(tids)), 3)

    private_leaks = []
    if expect_shared_clean:
        blob = json.dumps(pkt, ensure_ascii=False).casefold()
        for marker in PRIVATE_FORBIDDEN_MARKERS:
            if marker in blob:
                private_leaks.append(marker)
        if pkt["effective_visibility"] != "shared":
            private_leaks.append(f"visibility:{pkt['effective_visibility']}")
        for r in pkt["records"]:
            if r.get("visibility") != "shared":
                private_leaks.append(f"local_record:{r['id']}")

    used_chars = pkt["retrieval_receipt"]["budget_accounting"]["used_chars"]
    return {
        "technique_ids": tids,
        "record_ids": rids,
        "covered_capabilities": sorted(covered),
        "missing_capabilities": sorted(req - covered),
        "capability_recall": recall,
        "technique_precision": precision,
        "forbidden_domain_leaks": forbidden_domain_leaks,
        "duplicate_rate": duplicate_rate,
        "used_chars": used_chars,
        "estimated_tokens": round(used_chars / 4.0),
        "conditioning_mode": pkt["conditioning"]["mode"],
        "conflict_codes": [c["code"] for c in pkt["conditioning"]["conflicts"]],
        "private_leaks": private_leaks,
    }


def run_benchmark(root=None, *, context_budget_chars=12000, baseline_report_path=None):
    """Execute the full 12-query founder benchmark on Owner and Customer stores."""
    canonical_root = Path(root) if root is not None else music_kb.ROOT
    owner_store = music_kb.Store(canonical_root)

    baseline_summary = None
    bpath = (
        Path(baseline_report_path)
        if baseline_report_path is not None
        else canonical_root / "journal" / "2026-12-16-swe146-increment1-inventory.json"
    )
    if bpath.is_file():
        baseline_summary = json.loads(bpath.read_text(encoding="utf-8")).get("baseline_retrieval_summary")

    owner_index = SongcraftRetrievalIndex()
    t_cold0 = time.perf_counter()
    owner_index.rebuild(owner_store)
    cold_index_build_ms = round((time.perf_counter() - t_cold0) * 1000.0, 2)

    bundle = song_studio_customer_seed.build_clean_customer_bundle()
    with materialize(bundle) as (_, cust_store, _):
        cust_index = SongcraftRetrievalIndex().rebuild(cust_store)

        case_results = []
        for case in FOUNDER_BENCHMARK_CASES:
            q = case["query"]

            t0 = time.perf_counter()
            owner_pkt = retrieve_operational_intelligence(
                owner_store,
                q,
                "pre_draft",
                context_budget_chars=context_budget_chars,
                index=owner_index,
            )
            owner_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            owner_eval = _evaluate_packet(case, owner_pkt, expect_shared_clean=False)
            owner_eval["warm_latency_ms"] = owner_ms

            t1 = time.perf_counter()
            cust_pkt = retrieve_operational_intelligence(
                cust_store,
                q,
                "pre_draft",
                context_budget_chars=context_budget_chars,
                index=cust_index,
            )
            cust_ms = round((time.perf_counter() - t1) * 1000.0, 2)
            cust_eval = _evaluate_packet(case, cust_pkt, expect_shared_clean=True)
            cust_eval["warm_latency_ms"] = cust_ms

            case_results.append({
                "id": case["id"],
                "query": q,
                "required_capabilities": list(case["required_capabilities"]),
                "expect_hybrid_bridge": case["expect_hybrid_bridge"],
                "expect_conflict_warning": case["expect_conflict_warning"],
                "owner": owner_eval,
                "customer": cust_eval,
            })

    owner_recalls = [c["owner"]["capability_recall"] for c in case_results]
    cust_recalls = [c["customer"]["capability_recall"] for c in case_results]
    owner_precisions = [c["owner"]["technique_precision"] for c in case_results]
    cust_precisions = [c["customer"]["technique_precision"] for c in case_results]
    owner_chars = [c["owner"]["used_chars"] for c in case_results]
    cust_chars = [c["customer"]["used_chars"] for c in case_results]
    owner_lat = [c["owner"]["warm_latency_ms"] for c in case_results]
    cust_lat = [c["customer"]["warm_latency_ms"] for c in case_results]
    owner_dups = [c["owner"]["duplicate_rate"] for c in case_results]
    cust_leaks = sum(len(c["customer"]["private_leaks"]) for c in case_results)
    forbidden_leaks = sum(len(c["owner"]["forbidden_domain_leaks"]) + len(c["customer"]["forbidden_domain_leaks"]) for c in case_results)

    new_summary = {
        "query_count": len(case_results),
        "cold_index_build_ms": cold_index_build_ms,
        "owner_mean_capability_recall": round(statistics.mean(owner_recalls), 3),
        "customer_mean_capability_recall": round(statistics.mean(cust_recalls), 3),
        "owner_mean_technique_precision": round(statistics.mean(owner_precisions), 3),
        "customer_mean_technique_precision": round(statistics.mean(cust_precisions), 3),
        "owner_mean_context_chars": round(statistics.mean(owner_chars), 1),
        "owner_max_context_chars": max(owner_chars),
        "customer_mean_context_chars": round(statistics.mean(cust_chars), 1),
        "owner_warm_mean_latency_ms": round(statistics.mean(owner_lat), 2),
        "customer_warm_mean_latency_ms": round(statistics.mean(cust_lat), 2),
        "duplicate_rate": round(statistics.mean(owner_dups), 4),
        "customer_private_data_exclusion_rate": 1.0 if cust_leaks == 0 else 0.0,
        "negative_control_clean_rate": 1.0 if forbidden_leaks == 0 else 0.0,
    }

    comparison = None
    if baseline_summary:
        base_chars = baseline_summary["owner_mean_context_chars"]
        base_ms = baseline_summary["owner_mean_latency_ms"]
        comparison = {
            "owner_recall_delta": round(new_summary["owner_mean_capability_recall"] - baseline_summary["owner_mean_capability_recall"], 3),
            "customer_recall_delta": round(new_summary["customer_mean_capability_recall"] - baseline_summary["customer_mean_capability_recall"], 3),
            "owner_context_chars_reduction_pct": round((1.0 - (new_summary["owner_mean_context_chars"] / base_chars)) * 100.0, 1),
            "owner_warm_latency_speedup_x": round(base_ms / max(0.1, new_summary["owner_warm_mean_latency_ms"]), 2),
            "tradeoffs_and_honest_limitations": [
                f"Cold index build reads all 477 canonical revision files once ({cold_index_build_ms} ms) to populate SHA-256 hashes and BM25 postings before serving warm stat-verified queries in {new_summary['owner_warm_mean_latency_ms']} ms.",
                "Budgeted packets use focused canonical paragraph excerpts + structured technique definitions (~79-85% smaller than dumping 6-7 full playbooks); callers needing verbatim full-card Markdown still receive intact cards via default song_studio_background.retrieve().",
                "Retrieval recall/precision measures relevant technique & constraint delivery, NOT proven acoustic realization in Suno (audio_proven=False; 0 paid audio generations executed).",
            ],
        }

    return {
        "schema": BENCHMARK_SCHEMA,
        "policy": "operational-intelligence-hybrid/3",
        "context_budget_chars": context_budget_chars,
        "baseline_summary": baseline_summary,
        "measured_summary": new_summary,
        "comparison_vs_baseline": comparison,
        "retrieval_architecture_evaluation": evaluate_retrieval_alternatives(),
        "preregistered_audio_experiments": list(PREREGISTERED_CONTROLLED_AUDIO_EXPERIMENTS),
        "case_results": case_results,
    }
