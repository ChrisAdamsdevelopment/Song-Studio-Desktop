"""Executable founder songwriting method contracts and candidate enforcement receipts (SWE-152 Increment 4).

Operationalizes the 11 accumulated founder songwriting methods into drafting,
revision, and critique contracts. Enforces the rule that retrieving a technique
does NOT prove it was applied: every candidate evaluation records which
techniques were retrieved, declared, deterministically corroborated in text, or
overridden, while strictly separating deterministic code checks, attributed
model critique, and actual audio listening evidence.
"""
from copy import deepcopy
import hashlib
import json
import re

from song_studio_genre_conditioning import analyze_genre_conditioning, detect_effects, detect_genres
from song_studio_lexicon import check_lyric_language_authenticity
from song_studio_reference_features import BRACKET_HEADER_RE, WORD_RE, extract_structural_reference_profile
from song_studio_technique_registry import default_technique_registry

METHOD_ENFORCEMENT_SCHEMA = "songwriterengine-method-enforcement/1"

DIDACTIC_HYPOCRISY_RE = re.compile(
    r"\b(?:is\s+a\s+hypocrite|are\s+hypocrites|that['’]?s\s+hypocrisy|such\s+hypocrisy|"
    r"pure\s+hypocrisy|the\s+moral\s+is|preach(?:es|ing)?\s+what\s+(?:he|she|they)\s+don['’]?t\s+practice|"
    r"society\s+is\s+so\s+corrupt)\b",
    re.IGNORECASE,
)

MELODRAMATIC_SELF_PITY_RE = re.compile(
    r"\b(?:my\s+shattered\s+soul\s+cries|so\s+broken\s+and\s+hopeless\s+inside|"
    r"drowning\s+in\s+endless\s+tears\s+of\s+pain|nobody\s+understands\s+my\s+agony)\b",
    re.IGNORECASE,
)

LINEAR_CHRONOLOGY_MARKERS_RE = re.compile(
    r"\b(?:first\s+we|then\s+the\s+next\s+day|a\s+week\s+later|years\s+later\s+we|finally\s+in\s+the\s+end)\b",
    re.IGNORECASE,
)

EXPLOSIVE_TIMBRE_CONFUSION_RE = re.compile(
    r"\bexplosive\s+(?:timbre|vocal\s+timbre|tone\s+color|vocal\s+grain|voice\s+texture)\b",
    re.IGNORECASE,
)

INTERVAL_HARMONIC_CONFUSION_RE = re.compile(
    r"\b(?:pinch|natural|artificial)\s+(?:tritone|minor[- ]second|minor[- ]ninth|octave)\s+harmonics?\b|"
    r"\bconsonant\s+(?:tritone|minor[- ]second|minor[- ]ninth)\b",
    re.IGNORECASE,
)

REFERENCE_DIRECTED_CUE_RE = re.compile(
    r"\b(?:reference[- ]informed|reference\s+(?:song|track|artist)|inspired\s+by|in\s+the\s+style\s+of|"
    r"modeled\s+on|like\s+the\s+(?:song|track)\b|lrclib)\b",
    re.IGNORECASE,
)

STYLE_IMITATION_LEAK_RE = re.compile(
    r"\b(?:in\s+the\s+style\s+of|sound(?:s|ing)?\s+like|type\s+beat|feat\.\s+[A-Z])\b",
    re.IGNORECASE,
)

FOUNDER_METHOD_CONTRACTS = (
    {
        "id": "method-01-behavioral-hypocrisy-subtext",
        "title": "Expose hypocrisy through concrete actions rather than explaining it",
        "principle": "Juxtapose contradictory actions, self-incriminating quotes, and physical details so the listener infers hypocrisy without didactic moralizing.",
        "applicable_stages": ["develop", "compose", "revise", "critique"],
        "linked_technique_ids": ["tech-rhetoric-mirrored-hypocrisy-satire"],
        "drafting_contract": "Show the contradicted behavior directly; delete any explanatory summary line telling the listener 'that is hypocrisy'.",
        "critique_contract": "Flag didactic thesis tails and abstract moralizing labels; verify behavioral contrast carries the subtext.",
    },
    {
        "id": "method-02-misdirection-juxtaposition-punchlines",
        "title": "Build punchlines through misdirection, juxtaposition and reversal",
        "principle": "Set an expectation in the setup clause and pivot on a polysemous hinge word, concrete object contrast, or compressed final turn.",
        "applicable_stages": ["compose", "revise", "critique"],
        "linked_technique_ids": ["tech-rhetoric-punchline-polysemy-callback", "tech-prosody-rap-cadence-alternation"],
        "drafting_contract": "Place the reversal or hinge word at phrase end with landing space rather than burying it mid-run-on.",
        "critique_contract": "Verify setup-to-payoff compression or contrast turn architecture without forced pronunciation ('reach').",
    },
    {
        "id": "method-03-humor-defiant-understatement",
        "title": "Communicate serious consequences with humor and defiant understatement",
        "principle": "Frame high stakes through dry wit, comic deflation, or restrained understatement where appropriate instead of melodramatic self-pity.",
        "applicable_stages": ["develop", "compose", "revise", "critique"],
        "linked_technique_ids": ["tech-rhetoric-mirrored-hypocrisy-satire"],
        "drafting_contract": "Use dry understatement or concrete comic contrast to sharpen stakes; avoid over-emoting.",
        "critique_contract": "Check that emotional posture preserves dry humor/restraint rather than collapsing into melodramatic clichés.",
    },
    {
        "id": "method-04-thematic-anecdotal-montage",
        "title": "Use thematic anecdotal montage when chronological narrative is unsuitable",
        "principle": "Connect distinct lived vignettes around a shared hook thesis when step-by-step A-to-B-to-C chronology drags rhythmic genres.",
        "applicable_stages": ["develop", "compose", "critique"],
        "linked_technique_ids": ["tech-narrative-hook-anchored-montage"],
        "drafting_contract": "Give each verse a distinct concrete angle escalating stakes into the hook rather than linear diary connectors.",
        "critique_contract": "Verify verses add new angle/consequence rather than linear 'first... next day... finally' exposition when montage is chosen.",
    },
    {
        "id": "method-05-regional-speech-and-musical-stress",
        "title": "Preserve natural regional speech patterns and musical stress",
        "principle": "Honor authentic regional collocations, contractions, Spanish synalepha/diphthongs, and conversational word stress without forced slang or eye-dialect caricature.",
        "applicable_stages": ["compose", "revise", "critique"],
        "linked_technique_ids": ["tech-prosody-melodic-math-stress-groups", "tech-lexicon-spanglish-code-switching"],
        "drafting_contract": "Never force slang merely because a genre was selected; never use caricatured eye-dialect ('wuz/dat/fer') or mix clashing regional dialects in one speaker.",
        "critique_contract": "Run regional authenticity, polysemy, register, and bilingual syllable/stress checks.",
    },
    {
        "id": "method-06-construct-language-for-performance",
        "title": "Construct language for the intended performance rather than imposing vocal instructions afterward",
        "principle": "Choose syntax, clause lengths, consonant onsets, vowel nuclei, and codas that naturally invite the target vocal delivery.",
        "applicable_stages": ["develop", "compose", "revise", "critique"],
        "linked_technique_ids": ["tech-vocal-performance-lexical-affordance", "tech-prosody-vowel-consonant-matching", "tech-prosody-anti-monotony-phrase-contour"],
        "drafting_contract": "Match lexical/phonemic affordances to vocal delivery (flexible setup/payoff or compact attack in heavy vocals; open low/mid vowels on belts; smooth transitions in fast Spanish hooks).",
        "critique_contract": "Audit vowel-nucleus height vs coda manner, degenerate single-word repetition, and clause-to-delivery compatibility.",
    },
    {
        "id": "method-07-parentheses-performed-secondary-words",
        "title": "Understand parentheses as potentially performed secondary words or backing responses",
        "principle": "Keep (Parentheses) 100% performed words (short ad-libs or full secondary passages), put unsung directions in [Square Brackets], and preserve inline vs standalone parenthetical geometry.",
        "applicable_stages": ["compose", "style", "revise", "critique"],
        "linked_technique_ids": ["tech-notation-parenthetical-secondary-passage", "tech-notation-inline-vs-standalone-parentheses", "tech-notation-house-bracket-parentheses-split"],
        "drafting_contract": "Never place stage directions in parentheses; choose inline vs standalone next-line parentheses deliberately and keep Exclude from blocking backing vocals.",
        "critique_contract": "Verify zero parenthetical stage-direction leaks, unblocked Exclude, and preserved inline vs standalone line placement.",
    },
    {
        "id": "method-08-conditional-uppercase-emphasis",
        "title": "Treat uppercase emphasis as conditional, not guaranteed",
        "principle": "Selective ALL CAPS biases climax projection when paired with supporting vocal/arrangement cues, whereas solid walls of ALL CAPS lose contrast and do not guarantee screams.",
        "applicable_stages": ["compose", "revise", "critique"],
        "linked_technique_ids": ["tech-notation-uppercase-escalation-elongation"],
        "drafting_contract": "Reserve ALL CAPS for targeted climax/callout peaks and reinforce vocal timbre in Style and [Vocal: ...].",
        "critique_contract": "Flag indiscriminate whole-verse ALL CAPS walls and unreinforced scream assumptions.",
    },
    {
        "id": "method-09-joint-genre-lyrics-vocals-production",
        "title": "Evaluate genre, lyrics, vocals, instrumentation and production cues jointly",
        "principle": "Align Lyrics, Style, and Exclude as one interdependent musical system—separating atmosphere, delivery emotion, and burst attack while preventing Exclude self-sabotage or overcrowded mix mud.",
        "applicable_stages": ["develop", "compose", "style", "revise", "critique"],
        "linked_technique_ids": ["tech-vocal-expressive-inflection-and-layering", "tech-prod-metal-motif-interlock-and-intervals", "tech-prod-low-end-sub-midrange-ownership"],
        "drafting_contract": "Coordinate rhythmic density, riff/bass interlock, positive role cues, and narrow exclusions across Lyrics, Style, and Exclude.",
        "critique_contract": "Run joint cross-field conditioning checks, descriptor-axis checks, interval-vs-harmonic checks, and instrument-crowding checks.",
    },
    {
        "id": "method-10-reference-informed-zero-copy",
        "title": "Retrieve reference-informed techniques without copying another artist's lyrics",
        "principle": "Translate authorized reference songs into non-reconstructive structural/phonological targets and functional Style traits with a recorded receipt (or justified skip) and zero copied text or artist names.",
        "applicable_stages": ["develop", "compose", "style", "critique"],
        "linked_technique_ids": ["tech-notation-reference-structural-translation"],
        "drafting_contract": "Record a non-reconstructive reference receipt (or explicit skip reason) on reference-directed runs; write 100% original scenes and sanitized Style fields.",
        "critique_contract": "Verify reference receipt/skip accountability and enforce zero artist/track name or phrase leakage across all candidate fields.",
    },
    {
        "id": "method-11-targeted-revision-line-preservation",
        "title": "Preserve strong existing lines during targeted revisions",
        "principle": "Surgical revisions repair the diagnosed defect while keeping exact protected lines, working prosodic contours, capitalization, and parenthetical geometry intact.",
        "applicable_stages": ["revise", "critique", "feedback"],
        "linked_technique_ids": ["tech-notation-inline-vs-standalone-parentheses", "tech-prosody-melodic-math-stress-groups"],
        "drafting_contract": "Modify only what the revision brief authorizes; preserve protected lines verbatim and retain strong anchor lines and prosodic shape.",
        "critique_contract": "Compare revised candidate against source lyrics for protected-line integrity, anchor retention ratio, and parenthetical/stress preservation.",
    },
)


def list_founder_methods(*, stage=None):
    """Return validated founder songwriting method contracts, optionally filtered by stage."""
    reg_ids = {t["id"] for t in default_technique_registry()["techniques"]}
    out = []
    for item in FOUNDER_METHOD_CONTRACTS:
        for tid in item["linked_technique_ids"]:
            if tid not in reg_ids:
                raise ValueError(f"Founder method {item['id']} links unknown technique {tid!r}")
        if stage is None or stage in item["applicable_stages"]:
            out.append(deepcopy(item))
    return out


def _clean_hash(obj):
    canonical = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _performed_lines(lyrics):
    if not isinstance(lyrics, str):
        return []
    out = []
    for ln in lyrics.splitlines():
        s = ln.strip()
        if s and not BRACKET_HEADER_RE.match(s):
            out.append(s)
    return out


def _extract_verified_reference_receipt(reference_receipt):
    if not isinstance(reference_receipt, dict):
        return None
    if reference_receipt.get("structural_profile") or reference_receipt.get("receipt_sha256"):
        return reference_receipt
    nested = reference_receipt.get("reference_receipt")
    if isinstance(nested, dict) and (nested.get("structural_profile") or nested.get("receipt_sha256")):
        return nested
    feats = reference_receipt.get("features")
    if isinstance(feats, dict) and isinstance(feats.get("structural_profile"), dict):
        return {"structural_profile": feats["structural_profile"], "receipt_sha256": None}
    return None


def build_drafting_method_plan(
    brief,
    *,
    mode="compose",
    target_genre=None,
    retrieved_packet=None,
    reference_receipt=None,
    reference_skip_reason=None,
):
    """Compile an executable pre-drafting method contract for compose, revise, style, or critique."""
    text = f"{brief or ''} {target_genre or ''}".strip()
    low = text.casefold()
    genres = detect_genres(text)
    effects = detect_effects(text)

    active_ids = [
        "method-05-regional-speech-and-musical-stress",
        "method-06-construct-language-for-performance",
        "method-07-parentheses-performed-secondary-words",
        "method-08-conditional-uppercase-emphasis",
        "method-09-joint-genre-lyrics-vocals-production",
    ]
    if mode == "style":
        active_ids = [
            "method-07-parentheses-performed-secondary-words",
            "method-09-joint-genre-lyrics-vocals-production",
        ]

    if re.search(r"\b(?:hypocri|satir|sarcas|irony|ironic|expose|preach|contradict|two[- ]faced|doble\s+cara)\b", low):
        active_ids.insert(0, "method-01-behavioral-hypocrisy-subtext")
    if re.search(r"\b(?:punchline|wordplay|battle|misdirection|double\s+meaning|reversal|roast|insult)\b", low) or any(
        g in ("rap", "trap", "uk-drill") for g in genres
    ):
        if "method-02-misdirection-juxtaposition-punchlines" not in active_ids:
            active_ids.append("method-02-misdirection-juxtaposition-punchlines")
    if re.search(r"\b(?:humor|funny|understatement|defian|deadpan|dark\s+comedy|sarcas|witty)\b", low):
        if "method-03-humor-defiant-understatement" not in active_ids:
            active_ids.append("method-03-humor-defiant-understatement")
    if re.search(r"\b(?:montage|vignette|anecdot|non[- ]chronological|thematic)\b", low) or (
        any(g in ("trap", "rap", "uk-drill", "metal") for g in genres) and "storytelling" not in low
    ):
        if mode != "style" and "method-04-thematic-anecdotal-montage" not in active_ids:
            active_ids.append("method-04-thematic-anecdotal-montage")

    ref_directed = bool(REFERENCE_DIRECTED_CUE_RE.search(text) or reference_receipt is not None)
    if ref_directed and "method-10-reference-informed-zero-copy" not in active_ids:
        active_ids.append("method-10-reference-informed-zero-copy")

    if mode in ("revise", "compress") and "method-11-targeted-revision-line-preservation" not in active_ids:
        active_ids.append("method-11-targeted-revision-line-preservation")

    # Reference-first accountability gate (Audit A4)
    verified_ref = _extract_verified_reference_receipt(reference_receipt)
    if not ref_directed:
        ref_gate = {"status": "not_reference_directed", "compliant": True}
    elif verified_ref is not None:
        ref_gate = {
            "status": "verified_reference_receipt_present",
            "compliant": True,
            "receipt_sha256": verified_ref.get("receipt_sha256"),
        }
    elif isinstance(reference_skip_reason, str) and len(reference_skip_reason.strip()) >= 8:
        ref_gate = {
            "status": "explicit_justified_skip_recorded",
            "compliant": True,
            "skip_reason": reference_skip_reason.strip(),
        }
    else:
        ref_gate = {
            "status": "missing_reference_receipt_or_justified_skip",
            "compliant": False,
            "message": (
                "Reference-directed run requires either a non-reconstructive reference analysis receipt "
                "(analyze_lrclib_reference / extract_structural_reference_profile) or an explicit reference_skip_reason."
            ),
        }

    retrieved_techs = []
    if isinstance(retrieved_packet, dict):
        retrieved_techs = [
            t["id"] for t in retrieved_packet.get("techniques", [])
            if isinstance(t, dict) and "id" in t
        ]

    by_id = {m["id"]: m for m in FOUNDER_METHOD_CONTRACTS}
    active_contracts = [deepcopy(by_id[mid]) for mid in active_ids if mid in by_id]

    plan = {
        "schema": METHOD_ENFORCEMENT_SCHEMA,
        "mode": mode,
        "detected_genres": genres,
        "detected_effects": effects,
        "reference_directed": ref_directed,
        "reference_accountability_gate": ref_gate,
        "active_founder_methods": active_contracts,
        "retrieved_technique_ids": retrieved_techs,
        "enforcement_rule": "Retrieval of a technique does not prove application; candidate submission must corroborate applied techniques.",
    }
    plan["plan_sha256"] = _clean_hash(plan)
    return plan


def _corroborate_technique_in_candidate(tid, *, profile, conditioning, lang_check, lyrics, style, exclude):
    """Deterministically test whether textual/structural markers corroborate a technique in candidate fields."""
    low_lyr = (lyrics or "").casefold()
    low_sty = (style or "").casefold()
    aff = profile["vocal_arrangement_and_affordances"]
    rhy = profile["rhyme_architecture"]
    pros = profile["prosody_syllables_and_stress"]
    syn = profile["syntax_enjambment_and_phrase_boundaries"]
    reg = profile["register_collocation_and_figurative_patterns"]
    lex = profile["lexical_composition"]

    if tid == "tech-rhetoric-mirrored-hypocrisy-satire":
        return (
            not DIDACTIC_HYPOCRISY_RE.search(lyrics or "")
            and reg["behavioral_implication_vs_didactic_score"] >= 0.48
            and profile["section_structure"]["section_count"] > 0
        )
    if tid in ("tech-rhetoric-punchline-polysemy-callback", "tech-prosody-rap-cadence-alternation"):
        comp = profile["punchline_and_payoff_architecture"]["stanza_final_compression_ratio"]
        return bool(
            rhy["internal_rhyme_line_share"] > 0
            or reg["contrast_turn_rate"] > 0
            or (comp is not None and comp <= 0.92)
            or pros["syllables_per_line_stdev"] >= 1.2
        )
    if tid == "tech-narrative-hook-anchored-montage":
        return profile["section_structure"]["section_count"] >= 2 and not LINEAR_CHRONOLOGY_MARKERS_RE.search(lyrics or "")
    if tid == "tech-lexicon-spanglish-code-switching":
        return bool(lex["bilingual_code_switch_line_share"] > 0 or lex.get("bilingual_song_detected") or pros["spanish_synalepha_merge_count"] > 0)
    if tid == "tech-notation-parenthetical-secondary-passage":
        return bool(
            aff["parenthetical_response_line_share"] > 0
            and not any(c["code"] in ("parenthetical_stage_direction_leak", "exclude_blocks_parenthetical_secondary_vocal") for c in conditioning["conflicts"])
        )
    if tid == "tech-notation-inline-vs-standalone-parentheses":
        return bool(
            (aff["inline_parenthetical_line_share"] > 0 or aff["standalone_parenthetical_line_share"] > 0)
            and not any(c["code"] == "parenthetical_stage_direction_leak" for c in conditioning["conflicts"])
        )
    if tid == "tech-notation-house-bracket-parentheses-split":
        return bool(
            profile["section_structure"]["explicit_section_count"] > 0
            and not any(c["code"] == "parenthetical_stage_direction_leak" for c in conditioning["conflicts"])
        )
    if tid == "tech-notation-uppercase-escalation-elongation":
        return 0.0 < aff["uppercase_emphasis_word_share"] <= 0.45
    if tid == "tech-vocal-performance-lexical-affordance":
        return not syn["degenerate_single_token_warning"] and not any(
            c["code"] == "conversational_prose_vs_harsh_metal_affordance" for c in conditioning["conflicts"]
        )
    if tid == "tech-prosody-anti-monotony-phrase-contour":
        return not syn["degenerate_single_token_warning"] and syn["words_per_line_median"] > 1.5
    if tid in ("tech-chops-rhythmic-vocal-stabs-slicing", "tech-chops-hybrid-genre-sampler-bridge"):
        return bool(
            ("chop" in low_sty or "stab" in low_sty or "sliced" in low_sty or "chop" in low_lyr or "stab" in low_lyr)
            and not any(c["code"] == "exclude_blocks_requested_vocal_stabs" for c in conditioning["conflicts"])
        )
    if tid in ("tech-prod-short-form-30s-bar-budget", "tech-prod-positive-breakdown-chug-role", "tech-prod-metal-motif-interlock-and-intervals"):
        return bool(
            re.search(r"\b(?:palm[- ]muted|chug|motif|double[- ]kick|half[- ]time|subdivision)\b", f"{low_sty} {low_lyr}")
            and not INTERVAL_HARMONIC_CONFUSION_RE.search(f"{style} {lyrics}")
        )
    if tid == "tech-vocal-expressive-inflection-and-layering":
        return bool(style.strip()) and not EXPLOSIVE_TIMBRE_CONFUSION_RE.search(f"{style} {lyrics}")
    if tid in ("tech-groove-structured-humanization", "tech-groove-machine-tight-quantization"):
        return bool(re.search(r"\b(?:pocket|ghost|laid[- ]back|quantized|grid|noise[- ]gated|tight|groove)\b", low_sty))
    if tid == "tech-notation-reference-structural-translation":
        return not STYLE_IMITATION_LEAK_RE.search(f"{style} {lyrics}")
    if tid == "tech-prosody-melodic-math-stress-groups":
        return profile["section_structure"]["section_count"] > 0 and pros["content_word_metrical_stresses_per_line_mean"] > 0
    # Generic fallback: corroborated only if no conditioning/language errors contradict it and relevant field is non-empty
    return bool((lyrics or "").strip() or (style or "").strip()) and lang_check["summary_status"] != "warnings_present"


def evaluate_candidate_method_application(
    manifest_or_brief,
    candidate_fields,
    *,
    mode=None,
    target_genre=None,
    mature_context=False,
    harsh_female_ee_check=False,
    retrieved_technique_ids=(),
    declared_applied_techniques=(),
    declared_overrides=(),
    reference_receipt=None,
    reference_skip_reason=None,
    source_lyrics=None,
    protected_lines=(),
    forbidden_terms=(),
    model_critique_reviews=None,
    listening_evidence=None,
):
    """Audit a song candidate against all 11 founder methods and verify retrieved vs applied techniques."""
    if isinstance(manifest_or_brief, dict):
        brief_text = str(manifest_or_brief.get("request") or "")
        effective_mode = mode or manifest_or_brief.get("mode") or "compose"
        effective_source = source_lyrics if source_lyrics is not None else (manifest_or_brief.get("source_text") or "")
        effective_protected = list(protected_lines) if protected_lines else list(manifest_or_brief.get("protected") or ())
        effective_forbidden = list(forbidden_terms) if forbidden_terms else list(manifest_or_brief.get("forbidden") or ())
        bg_intel = (manifest_or_brief.get("background") or {}).get("operational_intelligence") or {}
        if not retrieved_technique_ids and isinstance(bg_intel, dict):
            retrieved_technique_ids = [
                t["id"] for t in bg_intel.get("techniques", [])
                if isinstance(t, dict) and "id" in t
            ]
    else:
        brief_text = str(manifest_or_brief or "")
        effective_mode = mode or "compose"
        effective_source = source_lyrics or ""
        effective_protected = list(protected_lines or ())
        effective_forbidden = list(forbidden_terms or ())

    cfields = candidate_fields if isinstance(candidate_fields, dict) else {}
    title = str(cfields.get("title") or "")
    lyrics = str(cfields.get("lyrics") or "")
    style = str(cfields.get("style") or "")
    exclude = str(cfields.get("exclude") or "")

    low_brief = f"{brief_text} {target_genre or ''} {style}".casefold()
    inferred_mature = bool(mature_context) or bool(
        re.search(r"\b(?:mature|somber|grief|mourning|eulogy|funeral|solemn|elegy)\b", brief_text.casefold())
    )
    inferred_female_harsh = bool(harsh_female_ee_check) or bool(
        re.search(r"\bfemale\b", low_brief) and re.search(r"\b(?:harsh|scream|guttural|growl|fry)\b", low_brief)
    )

    genres = detect_genres(f"{brief_text} {target_genre or ''} {style}")
    primary_genre_for_lex = (
        "atlanta_southern_trap" if ("atlanta" in low_brief and "trap" in genres) else
        "uk_drill" if "uk-drill" in genres else
        "corridos_tumbados" if "corridos tumbados" in low_brief else
        "corridos" if "corridos" in genres else
        "extreme_metal" if any(g in ("metal", "thrash") for g in genres) else
        "country" if "country" in genres else
        "hip_hop" if "rap" in genres else
        target_genre
    )

    profile = extract_structural_reference_profile(lyrics)
    conditioning = analyze_genre_conditioning(
        brief_text,
        target_genre=target_genre,
        lyrics=lyrics,
        style=style,
        exclude=exclude,
    )
    lang_check = check_lyric_language_authenticity(
        lyrics,
        target_genre=primary_genre_for_lex,
        mature_context=inferred_mature,
        harsh_female_ee_check=inferred_female_harsh,
    )

    method_results = {}
    deterministic_findings = []

    def _record_method(mid, status, summary, evidence_metrics=None):
        method_results[mid] = {
            "status": status,
            "summary": summary,
            "evidence": evidence_metrics or {},
        }
        if status in ("warning", "violated", "advisory"):
            deterministic_findings.append({
                "method_id": mid,
                "severity": "error" if status == "violated" else ("warning" if status == "warning" else "advisory"),
                "message": summary,
            })

    # --- Method 01: Expose hypocrisy through concrete actions rather than explaining it ---
    satire_active = bool(re.search(r"\b(?:hypocri|satir|sarcas|irony|ironic|two[- ]faced|doble\s+cara)\b", brief_text.casefold()))
    didactic_hit = DIDACTIC_HYPOCRISY_RE.search(lyrics)
    imp_score = profile["register_collocation_and_figurative_patterns"]["behavioral_implication_vs_didactic_score"]
    abs_share = profile["semantic_and_imagery_distribution"]["abstract_moralizing_label_share"]
    if effective_mode == "style":
        _record_method("method-01-behavioral-hypocrisy-subtext", "not_applicable_to_brief", "Style-only run contains no narrative lyrics.")
    elif didactic_hit or (satire_active and abs_share >= 0.12):
        _record_method(
            "method-01-behavioral-hypocrisy-subtext",
            "warning",
            "Candidate explains hypocrisy didactically instead of letting concrete contradictory actions expose it.",
            {"didactic_phrase_matched": bool(didactic_hit), "abstract_moralizing_label_share": abs_share, "implication_score": imp_score},
        )
    elif satire_active:
        _record_method(
            "method-01-behavioral-hypocrisy-subtext",
            "satisfied",
            "Behavioral implication carries satirical contradiction without didactic moralizing labels.",
            {"implication_score": imp_score, "abstract_moralizing_label_share": abs_share},
        )
    else:
        _record_method("method-01-behavioral-hypocrisy-subtext", "satisfied", "No didactic moralizing explanation tails detected.", {"implication_score": imp_score})

    # --- Method 02: Build punchlines through misdirection, juxtaposition and reversal ---
    punch_active = bool(
        re.search(r"\b(?:punchline|wordplay|battle|misdirection|reversal|roast|sarcas)\b", brief_text.casefold())
        or any(g in ("rap", "trap", "uk-drill") for g in genres)
    )
    comp_ratio = profile["punchline_and_payoff_architecture"]["stanza_final_compression_ratio"]
    anti_share = profile["register_collocation_and_figurative_patterns"]["antithesis_juxtaposition_line_share"]
    int_rhyme = profile["rhyme_architecture"]["internal_rhyme_line_share"]
    if effective_mode == "style" or not punch_active:
        _record_method("method-02-misdirection-juxtaposition-punchlines", "not_applicable_to_brief", "Not a punchline-targeted lyric brief.")
    elif anti_share > 0 or (comp_ratio is not None and comp_ratio <= 0.92) or int_rhyme > 0 or profile["register_collocation_and_figurative_patterns"]["contrast_turn_rate"] > 0:
        _record_method(
            "method-02-misdirection-juxtaposition-punchlines",
            "satisfied",
            "Detected contrast/juxtaposition turns, internal rhyme hinge, or setup-to-payoff compression.",
            {"antithesis_line_share": anti_share, "stanza_final_compression_ratio": comp_ratio, "internal_rhyme_share": int_rhyme},
        )
    else:
        _record_method(
            "method-02-misdirection-juxtaposition-punchlines",
            "advisory",
            "Flat uniform declarative lines without clear contrast turn or setup-to-payoff compression; sharpen punchline landing.",
            {"antithesis_line_share": anti_share, "stanza_final_compression_ratio": comp_ratio},
        )

    # --- Method 03: Communicate serious consequences with humor and defiant understatement ---
    under_active = bool(re.search(r"\b(?:humor|funny|understatement|defian|deadpan|witty|sarcas)\b", brief_text.casefold()))
    melo_hit = MELODRAMATIC_SELF_PITY_RE.search(lyrics)
    if effective_mode == "style" or not under_active:
        _record_method("method-03-humor-defiant-understatement", "not_applicable_to_brief", "Humor/understatement not specifically requested.")
    elif melo_hit:
        _record_method(
            "method-03-humor-defiant-understatement",
            "warning",
            "Melodramatic self-pity cliché undermines requested humor/defiant understatement.",
            {"melodrama_matched": True},
        )
    else:
        _record_method("method-03-humor-defiant-understatement", "satisfied", "Maintains restrained/defiant tone free of melodramatic self-pity clichés.")

    # --- Method 04: Use thematic anecdotal montage when chronological narrative is unsuitable ---
    montage_active = bool(re.search(r"\b(?:montage|vignette|anecdot|non[- ]chronological)\b", brief_text.casefold()))
    chrono_hits = LINEAR_CHRONOLOGY_MARKERS_RE.findall(lyrics)
    if effective_mode == "style" or not montage_active:
        _record_method("method-04-thematic-anecdotal-montage", "not_applicable_to_brief", "Explicit montage contract not requested.")
    elif len(chrono_hits) >= 2:
        _record_method(
            "method-04-thematic-anecdotal-montage",
            "warning",
            "Linear step-by-step chronological connectors ('first... next day... finally') conflict with requested thematic montage.",
            {"chronological_markers": len(chrono_hits)},
        )
    else:
        _record_method(
            "method-04-thematic-anecdotal-montage",
            "satisfied",
            "Thematic vignette structure avoids linear diary connectors.",
            {"section_count": profile["section_structure"]["section_count"]},
        )

    # --- Method 05: Preserve natural regional speech patterns and musical stress ---
    if effective_mode == "style":
        _record_method("method-05-regional-speech-and-musical-stress", "not_applicable_to_brief", "Style-only run.")
    elif lang_check["summary_status"] == "warnings_present":
        _record_method(
            "method-05-regional-speech-and-musical-stress",
            "warning",
            lang_check["findings"][0]["message"],
            {"finding_codes": [f["code"] for f in lang_check["findings"]], "forced_slang_required": False},
        )
    elif lang_check["findings"]:
        _record_method(
            "method-05-regional-speech-and-musical-stress",
            "advisory",
            lang_check["findings"][0]["message"],
            {"finding_codes": [f["code"] for f in lang_check["findings"]], "forced_slang_required": False},
        )
    else:
        _record_method(
            "method-05-regional-speech-and-musical-stress",
            "satisfied",
            "Regional diction, register, and bilingual stress/prosody are authentic with zero forced slang.",
            {"matched_lexicon_count": len(lang_check["matched_lexicon_terms"]), "forced_slang_required": False},
        )

    # --- Method 06: Construct language for intended performance ---
    aff_conflicts = [
        c for c in conditioning["conflicts"]
        if c["code"] in (
            "degenerate_single_word_repetition",
            "conversational_prose_vs_harsh_metal_affordance",
            "pinched_consonant_closures_on_sustained_vocals",
            "genre_idiom_friction_narrative_prose_vs_extreme_metal",
        )
    ]
    if effective_mode == "style":
        _record_method("method-06-construct-language-for-performance", "not_applicable_to_brief", "Style-only run.")
    elif aff_conflicts:
        _record_method(
            "method-06-construct-language-for-performance",
            "warning",
            aff_conflicts[0]["message"],
            {
                "conflict_codes": [c["code"] for c in aff_conflicts],
                "setup_to_payoff_profile": profile["syntax_enjambment_and_phrase_boundaries"]["setup_to_payoff_contrast_profile"],
            },
        )
    else:
        _record_method(
            "method-06-construct-language-for-performance",
            "satisfied",
            "Phrase architecture, vowel nuclei, and consonant codas align with target performance affordances.",
            {
                "dominant_affordance": profile["vocal_arrangement_and_affordances"]["dominant_vocal_affordance"],
                "setup_to_payoff_profile": profile["syntax_enjambment_and_phrase_boundaries"]["setup_to_payoff_contrast_profile"],
                "high_front_iy_ending_share": profile["phonology_nuclei_and_codas"]["high_front_iy_ending_share"],
            },
        )

    # --- Method 07: Parentheses as performed secondary words + inline vs standalone preservation ---
    paren_conflicts = [
        c for c in conditioning["conflicts"]
        if c["code"] in ("parenthetical_stage_direction_leak", "exclude_blocks_parenthetical_secondary_vocal")
    ]
    src_prof = extract_structural_reference_profile(effective_source) if effective_source.strip() else None
    paren_geometry_shifted = False
    if src_prof and effective_mode in ("revise", "compress"):
        src_aff = src_prof["vocal_arrangement_and_affordances"]
        cur_aff = profile["vocal_arrangement_and_affordances"]
        if (src_aff["standalone_parenthetical_line_share"] > 0 and cur_aff["standalone_parenthetical_line_share"] == 0 and cur_aff["inline_parenthetical_line_share"] > 0) or (
            src_aff["inline_parenthetical_line_share"] > 0 and cur_aff["inline_parenthetical_line_share"] == 0 and cur_aff["standalone_parenthetical_line_share"] > 0
        ):
            if "parenthetical_geometry" not in {str(o).casefold() for o in declared_overrides}:
                paren_geometry_shifted = True

    if paren_conflicts:
        _record_method(
            "method-07-parentheses-performed-secondary-words",
            "violated",
            paren_conflicts[0]["message"],
            {"conflict_codes": [c["code"] for c in paren_conflicts]},
        )
    elif paren_geometry_shifted:
        _record_method(
            "method-07-parentheses-performed-secondary-words",
            "warning",
            "Revision silently converted standalone parenthetical lines into inline tails (or vice versa), which alters voice carryover.",
            {
                "inline_share": profile["vocal_arrangement_and_affordances"]["inline_parenthetical_line_share"],
                "standalone_share": profile["vocal_arrangement_and_affordances"]["standalone_parenthetical_line_share"],
            },
        )
    else:
        _record_method(
            "method-07-parentheses-performed-secondary-words",
            "satisfied",
            "Parentheses contain strictly performed words (zero stage-direction leaks) with clear inline vs standalone geometry.",
            {
                "inline_share": profile["vocal_arrangement_and_affordances"]["inline_parenthetical_line_share"],
                "standalone_share": profile["vocal_arrangement_and_affordances"]["standalone_parenthetical_line_share"],
            },
        )

    # --- Method 08: Treat uppercase emphasis as conditional, not guaranteed ---
    up_share = profile["vocal_arrangement_and_affordances"]["uppercase_emphasis_word_share"]
    n_perf_lines = len(_performed_lines(lyrics))
    has_vocal_cue_support = bool(re.search(r"\[vocal(?:[^\[\]]*)\]|\b(?:scream|shout|belt|aggressive|harsh|emphatic|bark)\b", f"{lyrics} {style}", re.IGNORECASE))
    if effective_mode == "style":
        _record_method("method-08-conditional-uppercase-emphasis", "not_applicable_to_brief", "Style-only run.")
    elif n_perf_lines >= 4 and up_share > 0.45:
        _record_method(
            "method-08-conditional-uppercase-emphasis",
            "warning",
            f"Indiscriminate ALL CAPS ({up_share:.0%} of words) flattens dynamic contrast; uppercase is conditional emphasis, not a deterministic scream switch.",
            {"uppercase_emphasis_word_share": up_share},
        )
    elif up_share > 0.08 and not has_vocal_cue_support:
        _record_method(
            "method-08-conditional-uppercase-emphasis",
            "advisory",
            "Uppercase lyric words detected without explicit vocal intensity cues in Style or [Vocal: ...]; reinforce delivery acoustically because uppercase alone is conditional.",
            {"uppercase_emphasis_word_share": up_share},
        )
    else:
        _record_method(
            "method-08-conditional-uppercase-emphasis",
            "satisfied",
            "Uppercase emphasis is bounded and coordinated with vocal direction.",
            {"uppercase_emphasis_word_share": up_share},
        )

    # --- Method 09: Joint evaluation of genre, lyrics, vocals, instrumentation & production cues ---
    cross_errors = [
        c for c in conditioning["conflicts"]
        if c["code"] in (
            "exclude_blocks_requested_vocal_stabs",
            "exclude_blocks_parenthetical_secondary_vocal",
            "exclude_mutes_clean_partner_in_clean_harsh_contrast",
            "broad_solo_exclusion_risks_breakdown_suppression",
        )
    ]
    axis_confusion = bool(EXPLOSIVE_TIMBRE_CONFUSION_RE.search(f"{style} {lyrics}"))
    interval_confusion = bool(INTERVAL_HARMONIC_CONFUSION_RE.search(f"{style} {lyrics}"))
    unrequested_deathcore = bool(
        "deathcore" in style.casefold()
        and "deathcore" not in brief_text.casefold()
        and "deathcore" not in (target_genre or "").casefold()
    )
    style_clause_commas = len([x for x in style.split(",") if x.strip()])

    if cross_errors and any(c["severity"] == "error" for c in cross_errors):
        _record_method(
            "method-09-joint-genre-lyrics-vocals-production",
            "violated",
            cross_errors[0]["message"],
            {"conflict_codes": [c["code"] for c in cross_errors]},
        )
    elif cross_errors or axis_confusion or interval_confusion:
        msg = (
            cross_errors[0]["message"] if cross_errors else
            "Descriptor axis confusion: 'explosive' describes sudden dynamic attack burst, not steady vocal timbre/grain." if axis_confusion else
            "Terminology confusion: distinguish harmonic pitch intervals (tritone/minor-second dissonance) from physical guitar harmonics (pinch/natural harmonics)."
        )
        _record_method(
            "method-09-joint-genre-lyrics-vocals-production",
            "warning",
            msg,
            {"axis_confusion": axis_confusion, "interval_confusion": interval_confusion},
        )
    elif unrequested_deathcore or style_clause_commas >= 16:
        msg = (
            "Style defaulted to 'deathcore' without 'deathcore' in the brief; verify whether low groove/metalcore harsh register avoids unwanted high-register deathcore lead bias."
            if unrequested_deathcore
            else f"Style packs {style_clause_commas} comma-separated descriptors; pruning competing instruments reduces midrange mud."
        )
        _record_method(
            "method-09-joint-genre-lyrics-vocals-production",
            "advisory",
            msg,
            {"unrequested_deathcore": unrequested_deathcore, "style_comma_segments": style_clause_commas},
        )
    else:
        _record_method(
            "method-09-joint-genre-lyrics-vocals-production",
            "satisfied",
            "Genre, lyrics, vocal cues, positive instrument roles, and narrow exclusions align coherently.",
            {"conditioning_mode": conditioning["mode"]},
        )

    # --- Method 10: Reference-informed techniques without copying ---
    ref_directed = bool(REFERENCE_DIRECTED_CUE_RE.search(brief_text) or reference_receipt is not None)
    combined_pkg = "\n".join((title, lyrics, style, exclude))
    leaked_forbidden = [
        ft for ft in effective_forbidden
        if isinstance(ft, str) and ft.strip() and ft.strip().casefold() in combined_pkg.casefold()
    ]
    imitation_leak = bool(STYLE_IMITATION_LEAK_RE.search(combined_pkg))
    if leaked_forbidden or imitation_leak:
        _record_method(
            "method-10-reference-informed-zero-copy",
            "violated",
            (
                f"Forbidden reference term(s) leaked into candidate package: {leaked_forbidden}"
                if leaked_forbidden
                else "Style/Lyrics contains 'in the style of / sound like / type beat' imitation phrasing instead of translated audible traits."
            ),
            {"leaked_terms": leaked_forbidden, "imitation_phrase_leak": imitation_leak},
        )
    elif ref_directed and not (
        _extract_verified_reference_receipt(reference_receipt) is not None
        or (isinstance(reference_skip_reason, str) and len(reference_skip_reason.strip()) >= 8)
    ):
        _record_method(
            "method-10-reference-informed-zero-copy",
            "advisory",
            "Reference-directed brief lacks an attached non-reconstructive reference_receipt or explicit reference_skip_reason.",
            {"reference_directed": True},
        )
    elif ref_directed:
        _record_method(
            "method-10-reference-informed-zero-copy",
            "satisfied",
            "Reference-directed translation verified with receipt/skip accountability and zero reference leakage.",
            {"reference_directed": True},
        )
    else:
        _record_method("method-10-reference-informed-zero-copy", "satisfied", "Zero reference artist/track imitation phrasing detected.")

    # --- Method 11: Preserve strong existing lines during targeted revisions ---
    if effective_mode not in ("revise", "compress") and not effective_source.strip() and not effective_protected:
        _record_method("method-11-targeted-revision-line-preservation", "not_applicable_to_brief", "New composition run without prior source lyrics.")
    else:
        missing_protected = [pl for pl in effective_protected if isinstance(pl, str) and pl and pl not in lyrics]
        src_lines = _performed_lines(effective_source)
        cur_lines = _performed_lines(lyrics)
        src_norm_set = {ln.strip() for ln in src_lines}
        retained_count = sum(1 for ln in cur_lines if ln.strip() in src_norm_set)
        retention_share = round(retained_count / max(1, len(src_lines)), 3) if src_lines else 1.0
        syl_delta = (
            round(
                abs(
                    profile["prosody_syllables_and_stress"]["syllables_per_line_mean"]
                    - src_prof["prosody_syllables_and_stress"]["syllables_per_line_mean"]
                ),
                2,
            )
            if src_prof
            else 0.0
        )
        if missing_protected:
            _record_method(
                "method-11-targeted-revision-line-preservation",
                "violated",
                f"Protected line(s) missing or altered during revision ({len(missing_protected)} missing).",
                {"missing_protected_count": len(missing_protected), "retained_exact_line_share": retention_share},
            )
        elif src_lines and effective_mode == "revise" and retention_share <= 0.34 and "full_structural_rewrite" not in {str(o).casefold() for o in declared_overrides}:
            _record_method(
                "method-11-targeted-revision-line-preservation",
                "warning",
                f"Targeted revision discarded {1.0 - retention_share:.0%} of source lines; preserve strong existing lines unless a full rewrite was explicitly authorized.",
                {"retained_exact_line_share": retention_share, "syllables_per_line_delta": syl_delta},
            )
        else:
            _record_method(
                "method-11-targeted-revision-line-preservation",
                "satisfied",
                "Protected lines and strong source anchor lines/prosody preserved within revision boundary.",
                {"retained_exact_line_share": retention_share, "syllables_per_line_delta": syl_delta},
            )

    # --- Retrieved vs Applied Technique Audit ---
    dedup_retrieved = list(dict.fromkeys(t for t in (retrieved_technique_ids or ()) if isinstance(t, str) and t))
    dedup_declared = list(dict.fromkeys(t for t in (declared_applied_techniques or ()) if isinstance(t, str) and t))
    candidate_pool = list(dict.fromkeys(dedup_retrieved + dedup_declared))

    corroborated = []
    uncorroborated = []
    for tid in candidate_pool:
        if _corroborate_technique_in_candidate(
            tid,
            profile=profile,
            conditioning=conditioning,
            lang_check=lang_check,
            lyrics=lyrics,
            style=style,
            exclude=exclude,
        ):
            corroborated.append(tid)
        else:
            uncorroborated.append(tid)

    # --- Three-Layer Validation Separation ---
    reviews_list = list(model_critique_reviews or ())
    dims_covered = sorted({r.get("dimension") for r in reviews_list if isinstance(r, dict) and r.get("dimension")})
    all_retain = bool(reviews_list) and all(r.get("recommendation") == "retain" for r in reviews_list if isinstance(r, dict))

    has_audio = bool(
        isinstance(listening_evidence, dict)
        and listening_evidence.get("status") in ("creator_reported", "measured_audio_verified")
    )

    violated_count = sum(1 for v in method_results.values() if v["status"] == "violated")
    warning_count = sum(1 for v in method_results.values() if v["status"] == "warning")
    advisory_count = sum(1 for v in method_results.values() if v["status"] == "advisory")

    receipt = {
        "schema": METHOD_ENFORCEMENT_SCHEMA,
        "mode": effective_mode,
        "overall_status": (
            "blocked_by_violation" if violated_count > 0 else
            "warnings_present" if warning_count > 0 else
            "advisories_present" if advisory_count > 0 else
            "clean"
        ),
        "retrieved_vs_applied_audit": {
            "retrieval_proves_application": False,
            "retrieved_technique_ids": dedup_retrieved,
            "declared_applied_technique_ids": dedup_declared,
            "deterministically_corroborated_technique_ids": corroborated,
            "retrieved_but_uncorroborated_in_text_ids": uncorroborated,
            "declared_overrides": [str(o) for o in (declared_overrides or ())],
        },
        "founder_method_results": method_results,
        "validation_layers": {
            "deterministic_checks": {
                "evidence_type": "code_verified_textual_and_phonemic_analysis",
                "violation_count": violated_count,
                "warning_count": warning_count,
                "advisory_count": advisory_count,
                "findings": deterministic_findings,
            },
            "model_critique": {
                "evidence_type": "attributed_rubric_review_not_audio",
                "recorded_review_count": len(reviews_list),
                "dimensions_covered": dims_covered,
                "all_recorded_reviews_retain": all_retain,
            },
            "listening_evidence": {
                "evidence_type": "actual_audio_or_creator_listening",
                "status": listening_evidence["status"] if has_audio else "untested_no_audio",
                "better_audio_claimed": False,
                "details": deepcopy(listening_evidence) if has_audio else "No audio generated or auditioned; passing deterministic checks and model critique never proves better audio.",
            },
        },
    }
    receipt["receipt_sha256"] = _clean_hash(receipt)
    return receipt
