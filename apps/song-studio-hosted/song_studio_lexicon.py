"""Structured, evidence-backed, licensed musical lexicon for Songwriter Engine (SWE-152).

Separates General American dictionary pronunciation (CMUdict) from regional,
multilingual, and genre-specific linguistic knowledge across:
- Atlanta / Southern trap
- UK drill and grime
- Hip-hop and battle rap
- Mexican Spanish, corridos, narcocorridos, and corridos tumbados
- Spanglish and Latin trap
- Extreme metal
- Country and Americana

Includes semantic intent, usage context, affect/style facets, evidence status
(verified_fact / attributed_inference / hypothesis / pending_research), literal vs
idiomatic meaning classification, cross-references, phonetic/IPA keys, and
performance/vocal-effect associations. Never forces slang into lyrics and never
equates regional vernacular with criminality.
"""
from copy import deepcopy
from functools import lru_cache
import re
import unicodedata

from song_studio_lyric_tools import lexicon as cmudict_lexicon, normalized as norm_en_word, rhyme_key, syllables
from song_studio_regional_presets import assert_sanitized_public_payload

LEXICON_SCHEMA = "songwriterengine-musical-lexicon/2"
LEXICON_VERSION = 2

SUPPORTED_TRADITIONS = (
    "atlanta_southern_trap",
    "uk_drill",
    "grime",
    "hip_hop",
    "battle_rap",
    "mexican_spanish",
    "corridos",
    "narcocorridos",
    "corridos_tumbados",
    "spanglish",
    "latin_trap",
    "extreme_metal",
    "country",
    "americana",
)

SUPPORTED_LANGUAGES = ("en", "es-mx", "es-caribbean", "spanglish")

SUPPORTED_REGIONS = (
    "us-south-atlanta",
    "uk-london-mle",
    "us-general",
    "mx-norte-sinaloa",
    "caribbean-urban",
    "us-rural-heartland-appalachia",
    "transregional",
)

SUPPORTED_REGISTERS = (
    "colloquial_contemporary",
    "regional_vernacular",
    "working_class_concrete",
    "poetic_visceral",
    "subcultural_high_risk",
    "battle_craft_vernacular",
    "meta_production_cue",
    "cliche_or_dated_caution",
    "juvenile_meme_caution",
)

MEANING_TYPES = (
    "literal",
    "idiomatic",
    "dual_literal_and_idiomatic",
)

SEMANTIC_CATEGORIES = (
    "truth_and_credibility",
    "hustle_and_momentum",
    "crew_and_loyalty",
    "betrayal_and_hypocrisy",
    "vehicle_and_travel",
    "money_and_work",
    "street_and_place",
    "aggression_and_fracture",
    "rhetorical_and_comic_dismissal",
    "nocturnal_and_introspective",
    "instrumentation_and_groove",
    "vocal_exclamation_and_ad_lib",
    "juvenile_meme_caution",
)

USAGE_CONTEXTS = (
    "trap_ad_lib",
    "double_time_rap_ad_lib",
    "verse_internal_collocation",
    "battle_rap_rebuttal",
    "corrido_narrative_stanza",
    "narcocorrido_conflict_narrative",
    "spanglish_hook_switch",
    "latin_trap_verse_or_hook",
    "metal_breakdown_callout",
    "visceral_verse_or_chorus",
    "americana_scene_anchor",
    "introspective_hook_or_verse",
    "style_or_arrangement_only",
    "cautionary_negative_control",
)

AFFECT_STYLE_TAGS = frozenset((
    "aggression",
    "betrayal",
    "camaraderie",
    "cautionary",
    "celebratory",
    "defiance",
    "humor",
    "introspective",
    "loyalty",
    "mockery",
    "nocturnal",
    "percussive",
    "sarcasm",
    "understatement",
    "urgent",
    "visceral",
    "warmth",
))

VOCAL_EFFECT_CUES = frozenset((
    "breathy_hook",
    "conversational_pocket",
    "double_time_burst",
    "downbeat_slam",
    "harsh_scream_attack",
    "melodic_autotune_glide",
    "open_vowel_hook_vocable",
    "parenthetical_ad_lib",
    "pitch_inflection_glide",
    "staccato_attack",
    "staccato_chop_compatible",
    "sustained_open_vowel",
    "unsung_instrument_cue",
))

AUTHENTICITY_TIERS = (
    "genuine_regional_idiom",
    "genre_concrete_diction",
    "meta_production_not_sung",
    "dated_or_cliche_caution",
)

DATEDNESS_LEVELS = ("current_active", "classic_enduring", "dated_overused_caution", "legacy")
EVIDENCE_STATUSES = ("verified_fact", "attributed_inference", "hypothesis", "pending_research")
CONFIDENCE_LEVELS = ("high", "medium", "conditional")
PRONUNCIATION_SOURCES = (
    "cmudict_general_american",
    "regional_phonological_override",
    "spanish_orthographic_phonology",
    "unverified_estimate",
)

# Forced eye-dialect caricature tokens (distinct from natural contractions like ain't / -in' / pa'lante / na')
FORCED_EYE_DIALECT_TOKENS = frozenset((
    "wuz", "dat", "dem", "dey", "dis", "fer", "git", "mah", "yuh", "gon'", "lawd", "sho'", "sumthin", "nuthin",
))

JUVENILE_MEME_TOKENS = frozenset((
    "rizz", "skibidi", "gyatt", "fanum", "mewing", "rizzler",
))

BRO_COUNTRY_CLICHE_PROPS = frozenset((
    "tailgate", "dirt road", "cold beer", "blue jeans", "tan legs", "friday night lights", "painted on",
))

MATURE_QUERY_SIGNALS = frozenset((
    "mature", "somber", "grief", "mourning", "funeral", "eulogy", "serious", "solemn", "elegy", "heartbreak",
))

INTENT_SYNONYMS = {
    "mexican": ("es-mx", "mexican_spanish", "corridos", "corridos_tumbados", "narcocorridos", "mx-norte-sinaloa"),
    "spanish": ("es-mx", "es-caribbean", "spanglish", "mexican_spanish", "latin_trap"),
    "latin": ("latin_trap", "spanglish", "es-caribbean", "es-mx", "corridos_tumbados"),
    "trap": ("atlanta_southern_trap", "latin_trap", "trap_ad_lib"),
    "atlanta": ("atlanta_southern_trap", "us-south-atlanta"),
    "southern": ("atlanta_southern_trap", "us-south-atlanta", "us-rural-heartland-appalachia"),
    "uk": ("uk_drill", "grime", "uk-london-mle"),
    "london": ("uk_drill", "grime", "uk-london-mle"),
    "drill": ("uk_drill", "double_time_rap_ad_lib"),
    "rap": ("hip_hop", "battle_rap", "atlanta_southern_trap", "uk_drill", "latin_trap"),
    "aggressive": ("aggression", "visceral", "harsh_scream_attack", "staccato_attack", "double_time_burst"),
    "double-time": ("double_time_rap_ad_lib", "double_time_burst", "staccato_attack", "urgent"),
    "doubletime": ("double_time_rap_ad_lib", "double_time_burst", "staccato_attack"),
    "ad-lib": ("trap_ad_lib", "double_time_rap_ad_lib", "parenthetical_ad_lib", "vocal_exclamation_and_ad_lib"),
    "adlib": ("trap_ad_lib", "double_time_rap_ad_lib", "parenthetical_ad_lib", "vocal_exclamation_and_ad_lib"),
    "betrayal": ("betrayal_and_hypocrisy", "betrayal"),
    "hypocrisy": ("betrayal_and_hypocrisy", "sarcasm"),
    "funny": ("humor", "mockery", "sarcasm", "rhetorical_and_comic_dismissal"),
    "insult": ("rhetorical_and_comic_dismissal", "mockery", "battle_rap_rebuttal"),
    "roast": ("rhetorical_and_comic_dismissal", "mockery", "humor", "battle_rap_rebuttal"),
    "introspective": ("nocturnal_and_introspective", "introspective", "introspective_hook_or_verse"),
    "metaphor": ("idiomatic", "dual_literal_and_idiomatic", "nocturnal_and_introspective", "betrayal_and_hypocrisy"),
    "staccato": ("staccato_attack", "staccato_chop_compatible", "percussive", "double_time_burst"),
    "chop": ("staccato_chop_compatible", "staccato_attack", "open_vowel_hook_vocable"),
    "breathy": ("breathy_hook", "introspective", "nocturnal"),
    "hook": ("breathy_hook", "open_vowel_hook_vocable", "spanglish_hook_switch", "introspective_hook_or_verse", "sustained_open_vowel"),
}

WORD_SCAN_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
BRACKET_LINE_RE = re.compile(r"^\s*\[[^\[\]\r\n]+\]\s*$")
QUERY_TOKEN_RE = re.compile(r"[a-z0-9áéíóúüñ'/-]+", re.IGNORECASE)


class MusicalLexiconError(ValueError):
    """Raised when a musical lexicon entry or dataset violates schema, licensing, or sanitization rules."""


def _clean_text(val, field, max_len=600):
    if not isinstance(val, str) or not val.strip() or len(val) > max_len:
        raise MusicalLexiconError(f"Invalid {field}: expected non-empty string <= {max_len} chars.")
    return val.strip()


def _clean_list(val, field, *, min_items=0, max_items=20, max_len=160):
    if not isinstance(val, (list, tuple)) or not (min_items <= len(val) <= max_items):
        raise MusicalLexiconError(f"Invalid {field}: expected {min_items}..{max_items} items.")
    out = []
    seen = set()
    for x in val:
        s = _clean_text(x, field, max_len=max_len)
        if s in seen:
            raise MusicalLexiconError(f"Duplicate item {s!r} in {field}.")
        seen.add(s)
        out.append(s)
    return out


def _normalize_term(s):
    norm = unicodedata.normalize("NFKC", s).strip().casefold().replace("’", "'")
    return re.sub(r"\s+", " ", norm)


def validate_lexicon_entry(entry):
    """Validate one structured musical lexicon entry (schema v2)."""
    if not isinstance(entry, dict):
        raise MusicalLexiconError("Lexicon entry must be a dict.")
    required = {
        "id",
        "term",
        "meaning",
        "meaning_type",
        "language",
        "region",
        "register",
        "semantic_category",
        "usage_context",
        "affect_and_style_tags",
        "genre_associations",
        "alternative_forms",
        "pronunciation",
        "rhyme",
        "idiomatic_usage",
        "collocations",
        "cultural_context",
        "ambiguity",
        "datedness",
        "authenticity_tier",
        "performance_associations",
        "cross_references",
        "evidence_status",
        "evidence",
        "provenance",
        "licensing",
        "confidence",
        "applicability_boundaries",
        "revision",
    }
    if set(entry) != required:
        missing = sorted(required - set(entry))
        extra = sorted(set(entry) - required)
        raise MusicalLexiconError(f"Lexicon entry field mismatch (missing={missing}, extra={extra}).")

    eid = _clean_text(entry["id"], "id", 96)
    if not re.fullmatch(r"lex-[a-z0-9]+(?:-[a-z0-9]+)+", eid):
        raise MusicalLexiconError(f"Invalid lexicon id {eid!r}")

    term = _clean_text(entry["term"], f"{eid}.term", 80)
    if entry["meaning_type"] not in MEANING_TYPES:
        raise MusicalLexiconError(f"{eid}: unsupported meaning_type {entry['meaning_type']!r}")
    if entry["language"] not in SUPPORTED_LANGUAGES:
        raise MusicalLexiconError(f"{eid}: unsupported language {entry['language']!r}")
    if entry["region"] not in SUPPORTED_REGIONS:
        raise MusicalLexiconError(f"{eid}: unsupported region {entry['region']!r}")
    if entry["register"] not in SUPPORTED_REGISTERS:
        raise MusicalLexiconError(f"{eid}: unsupported register {entry['register']!r}")
    if entry["semantic_category"] not in SEMANTIC_CATEGORIES:
        raise MusicalLexiconError(f"{eid}: unsupported semantic_category {entry['semantic_category']!r}")
    if entry["usage_context"] not in USAGE_CONTEXTS:
        raise MusicalLexiconError(f"{eid}: unsupported usage_context {entry['usage_context']!r}")
    if entry["datedness"] not in DATEDNESS_LEVELS:
        raise MusicalLexiconError(f"{eid}: unsupported datedness {entry['datedness']!r}")
    if entry["authenticity_tier"] not in AUTHENTICITY_TIERS:
        raise MusicalLexiconError(f"{eid}: unsupported authenticity_tier {entry['authenticity_tier']!r}")
    if entry["evidence_status"] not in EVIDENCE_STATUSES:
        raise MusicalLexiconError(f"{eid}: unsupported evidence_status {entry['evidence_status']!r}")
    if entry["confidence"] not in CONFIDENCE_LEVELS:
        raise MusicalLexiconError(f"{eid}: unsupported confidence {entry['confidence']!r}")
    if type(entry["revision"]) is not int or entry["revision"] < 1:
        raise MusicalLexiconError(f"{eid}: revision must be int >= 1")

    affects = _clean_list(entry["affect_and_style_tags"], f"{eid}.affect_and_style_tags", min_items=1, max_items=8, max_len=40)
    for tag in affects:
        if tag not in AFFECT_STYLE_TAGS:
            raise MusicalLexiconError(f"{eid}: unsupported affect tag {tag!r}")

    ga = entry["genre_associations"]
    if not isinstance(ga, dict) or set(ga) != {"primary", "compatible", "clashing"}:
        raise MusicalLexiconError(f"{eid}: genre_associations requires primary, compatible, clashing.")
    primary_g = _clean_list(ga["primary"], f"{eid}.primary", min_items=1, max_items=8, max_len=48)
    compat_g = _clean_list(ga["compatible"], f"{eid}.compatible", min_items=0, max_items=10, max_len=48)
    clash_g = _clean_list(ga["clashing"], f"{eid}.clashing", min_items=0, max_items=10, max_len=48)
    for g in primary_g + compat_g + clash_g:
        if g not in SUPPORTED_TRADITIONS:
            raise MusicalLexiconError(f"{eid}: unknown genre tradition {g!r}")

    pron = entry["pronunciation"]
    pron_req = {
        "source",
        "phones_or_ipa",
        "syllables",
        "stress_pattern",
        "stressed_vowel_nucleus",
        "final_coda",
        "cmudict_anglicized_override",
    }
    if not isinstance(pron, dict) or set(pron) != pron_req:
        raise MusicalLexiconError(f"{eid}: pronunciation requires {sorted(pron_req)}")
    if pron["source"] not in PRONUNCIATION_SOURCES:
        raise MusicalLexiconError(f"{eid}: invalid pronunciation.source {pron['source']!r}")
    if type(pron["syllables"]) is not int or not (1 <= pron["syllables"] <= 10):
        raise MusicalLexiconError(f"{eid}: invalid pronunciation.syllables")
    if type(pron["cmudict_anglicized_override"]) is not bool:
        raise MusicalLexiconError(f"{eid}: cmudict_anglicized_override must be bool")

    rhy = entry["rhyme"]
    if not isinstance(rhy, dict) or set(rhy) != {"perfect_family", "assonant_vowel_family", "regional_slant_note"}:
        raise MusicalLexiconError(f"{eid}: invalid rhyme fields")

    perf = entry["performance_associations"]
    if not isinstance(perf, dict) or set(perf) != {"vocal_effect_cues", "typical_bpm_range", "notation_hint"}:
        raise MusicalLexiconError(f"{eid}: invalid performance_associations fields")
    vcues = _clean_list(perf["vocal_effect_cues"], f"{eid}.vocal_effect_cues", min_items=1, max_items=6, max_len=48)
    for vc in vcues:
        if vc not in VOCAL_EFFECT_CUES:
            raise MusicalLexiconError(f"{eid}: invalid vocal_effect_cue {vc!r}")
    bpm_rng = perf["typical_bpm_range"]
    if bpm_rng is not None:
        if (
            not isinstance(bpm_rng, (list, tuple))
            or len(bpm_rng) != 2
            or type(bpm_rng[0]) is not int
            or type(bpm_rng[1]) is not int
            or not (40 <= bpm_rng[0] <= bpm_rng[1] <= 240)
        ):
            raise MusicalLexiconError(f"{eid}: invalid typical_bpm_range {bpm_rng!r}")
        bpm_rng = [bpm_rng[0], bpm_rng[1]]

    prov = entry["provenance"]
    if not isinstance(prov, dict) or set(prov) != {"author", "recorded_date", "source_type"}:
        raise MusicalLexiconError(f"{eid}: invalid provenance fields")

    bounds = entry["applicability_boundaries"]
    if not isinstance(bounds, dict) or set(bounds) != {"use_when", "avoid_when", "never_force_rule"}:
        raise MusicalLexiconError(f"{eid}: invalid applicability_boundaries fields")

    xrefs = _clean_list(entry["cross_references"], f"{eid}.cross_references", min_items=0, max_items=10, max_len=96)
    for xr in xrefs:
        if not re.fullmatch(r"(?:lex|tech|src)-[a-z0-9]+(?:-[a-z0-9]+)+", xr):
            raise MusicalLexiconError(f"{eid}: invalid cross_reference id {xr!r}")

    lic = _clean_text(entry["licensing"], f"{eid}.licensing", 240)
    if "original" not in lic.casefold() and "bsd" not in lic.casefold() and "cc" not in lic.casefold():
        raise MusicalLexiconError(f"{eid}: licensing must declare explicit permissive/original provenance.")

    normalized = {
        "id": eid,
        "revision": entry["revision"],
        "term": term,
        "normalized_term": _normalize_term(term),
        "meaning": _clean_text(entry["meaning"], f"{eid}.meaning", 360),
        "meaning_type": entry["meaning_type"],
        "language": entry["language"],
        "region": entry["region"],
        "register": entry["register"],
        "semantic_category": entry["semantic_category"],
        "usage_context": entry["usage_context"],
        "affect_and_style_tags": affects,
        "genre_associations": {
            "primary": primary_g,
            "compatible": compat_g,
            "clashing": clash_g,
        },
        "alternative_forms": _clean_list(entry["alternative_forms"], f"{eid}.alternative_forms", min_items=0, max_items=8, max_len=80),
        "pronunciation": {
            "source": pron["source"],
            "phones_or_ipa": _clean_text(pron["phones_or_ipa"], f"{eid}.phones_or_ipa", 120),
            "syllables": pron["syllables"],
            "stress_pattern": _clean_text(pron["stress_pattern"], f"{eid}.stress_pattern", 40),
            "stressed_vowel_nucleus": _clean_text(pron["stressed_vowel_nucleus"], f"{eid}.stressed_vowel_nucleus", 32),
            "final_coda": _clean_text(pron["final_coda"], f"{eid}.final_coda", 32),
            "cmudict_anglicized_override": pron["cmudict_anglicized_override"],
        },
        "rhyme": {
            "perfect_family": _clean_text(rhy["perfect_family"], f"{eid}.perfect_family", 64),
            "assonant_vowel_family": _clean_text(rhy["assonant_vowel_family"], f"{eid}.assonant_vowel_family", 64),
            "regional_slant_note": _clean_text(rhy["regional_slant_note"], f"{eid}.regional_slant_note", 240),
        },
        "idiomatic_usage": _clean_text(entry["idiomatic_usage"], f"{eid}.idiomatic_usage", 360),
        "collocations": _clean_list(entry["collocations"], f"{eid}.collocations", min_items=1, max_items=8, max_len=100),
        "cultural_context": _clean_text(entry["cultural_context"], f"{eid}.cultural_context", 360),
        "ambiguity": _clean_text(entry["ambiguity"], f"{eid}.ambiguity", 360),
        "datedness": entry["datedness"],
        "authenticity_tier": entry["authenticity_tier"],
        "performance_associations": {
            "vocal_effect_cues": vcues,
            "typical_bpm_range": bpm_rng,
            "notation_hint": _clean_text(perf["notation_hint"], f"{eid}.notation_hint", 240),
        },
        "cross_references": xrefs,
        "evidence_status": entry["evidence_status"],
        "evidence": _clean_text(entry["evidence"], f"{eid}.evidence", 320),
        "provenance": {
            "author": _clean_text(prov["author"], f"{eid}.provenance.author", 80),
            "recorded_date": _clean_text(prov["recorded_date"], f"{eid}.provenance.recorded_date", 32),
            "source_type": _clean_text(prov["source_type"], f"{eid}.provenance.source_type", 120),
        },
        "licensing": lic,
        "confidence": entry["confidence"],
        "applicability_boundaries": {
            "use_when": _clean_text(bounds["use_when"], f"{eid}.use_when", 280),
            "avoid_when": _clean_text(bounds["avoid_when"], f"{eid}.avoid_when", 280),
            "never_force_rule": _clean_text(bounds["never_force_rule"], f"{eid}.never_force_rule", 240),
        },
    }
    assert_sanitized_public_payload(normalized, context=f"lexicon:{eid}")
    return normalized


def _e(
    eid,
    term,
    meaning,
    *,
    mtype="idiomatic",
    lang,
    region,
    reg,
    sem,
    uctx="verse_internal_collocation",
    affects=("defiance",),
    primary,
    compat=(),
    clash=(),
    alts=(),
    p_src,
    phones,
    syl,
    stress,
    nucleus,
    coda,
    cmu_override=False,
    perf_rhyme,
    assonant,
    slant="Standard vowel-coda matching.",
    usage,
    collocs,
    culture,
    ambiguity,
    dated="current_active",
    tier="genuine_regional_idiom",
    vcues=("conversational_pocket",),
    bpm=None,
    notation="Standard lyric orthography; do not respell phonetically.",
    xrefs=(),
    ev_status="verified_fact",
    evidence,
    src_type="sociolinguistic_and_dictionary_reference",
    conf="high",
    use_when,
    avoid_when,
    rev=1,
):
    return {
        "id": eid,
        "revision": rev,
        "term": term,
        "meaning": meaning,
        "meaning_type": mtype,
        "language": lang,
        "region": region,
        "register": reg,
        "semantic_category": sem,
        "usage_context": uctx,
        "affect_and_style_tags": list(affects),
        "genre_associations": {"primary": list(primary), "compatible": list(compat), "clashing": list(clash)},
        "alternative_forms": list(alts),
        "pronunciation": {
            "source": p_src,
            "phones_or_ipa": phones,
            "syllables": syl,
            "stress_pattern": stress,
            "stressed_vowel_nucleus": nucleus,
            "final_coda": coda,
            "cmudict_anglicized_override": cmu_override,
        },
        "rhyme": {
            "perfect_family": perf_rhyme,
            "assonant_vowel_family": assonant,
            "regional_slant_note": slant,
        },
        "idiomatic_usage": usage,
        "collocations": list(collocs),
        "cultural_context": culture,
        "ambiguity": ambiguity,
        "datedness": dated,
        "authenticity_tier": tier,
        "performance_associations": {
            "vocal_effect_cues": list(vcues),
            "typical_bpm_range": list(bpm) if bpm is not None else None,
            "notation_hint": notation,
        },
        "cross_references": list(xrefs),
        "evidence_status": ev_status,
        "evidence": evidence,
        "provenance": {
            "author": "Songwriter Engine Research Architecture (SWE-152)",
            "recorded_date": "2026-12-16",
            "source_type": src_type,
        },
        "licensing": "Original-authored Songwriter Engine lexicographic entry; English ARPAbet cross-checked against BSD-licensed CMUdict where applicable.",
        "confidence": conf,
        "applicability_boundaries": {
            "use_when": use_when,
            "avoid_when": avoid_when,
            "never_force_rule": "Optional contextual vocabulary only; never insert automatically merely because a genre was chosen.",
        },
    }


_RAW_LEXICON_ENTRIES = (
    # --- ATLANTA / SOUTHERN TRAP ---
    _e(
        "lex-atl-no-cap", "no cap", "Without exaggeration, falsehood, or posturing; telling the plain truth.",
        mtype="idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="truth_and_credibility", uctx="trap_ad_lib", affects=("defiance", "understatement"),
        primary=("atlanta_southern_trap", "hip_hop"), compat=("latin_trap", "spanglish"), clash=("country", "americana", "extreme_metal"),
        alts=("ain't no cap", "zero cap"), p_src="regional_phonological_override", phones="N OW1 K AE1 P", syl=2, stress="1-1",
        nucleus="AE", coda="P", perf_rhyme="-AE-P", assonant="OW-AE",
        slant="Clipped bilabial /p/ stop locks cleanly to dry halftime snare or phrase-final ad-lib.",
        usage="Functions adverbially at clause edge or as a dry parenthetical response ('(no cap)').",
        collocs=("no cap in my tone", "spoke it, no cap", "real talk, no cap"),
        culture="Originated in Atlanta/Southern hip-hop ('to cap' = boast falsely) before broader mainstream diffusion.",
        ambiguity="Single token 'cap' homographs headwear, bottle lid, spending limit, or ammunition in standard English.",
        vcues=("parenthetical_ad_lib", "conversational_pocket"), bpm=(125, 155),
        notation="Works cleanly inline at clause end or in performed parentheses '(no cap)'.",
        xrefs=("lex-atl-cap", "tech-lexicon-regional-slang-collocation"),
        evidence="Documented Southern/AAVE hip-hop lexical scholarship and contemporary Atlanta trap usage.",
        use_when="Conversational trap/rap narrator contrasting lived proof against empty boasting.",
        avoid_when="Formal/poetic registers, traditional Americana, extreme metal, or lines already dense with slang.",
    ),
    _e(
        "lex-atl-cap", "cap", "Falsehood, exaggerated fronting, or fabricated claim.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="truth_and_credibility", uctx="battle_rap_rebuttal", affects=("sarcasm", "mockery", "understatement"),
        primary=("atlanta_southern_trap", "hip_hop", "battle_rap"), compat=("uk_drill",), clash=("extreme_metal", "americana"),
        alts=("cappin'", "capped"), p_src="cmudict_general_american", phones="K AE1 P", syl=1, stress="1",
        nucleus="AE", coda="P", perf_rhyme="-AE-P", assonant="AE",
        usage="Used as uncountable noun ('all cap') or intransitive verb ('stop cappin'').",
        collocs=("all cap on the record", "quit cappin'", "heard the cap"),
        culture="Longstanding AAVE verbal-dueling verb revitalized through Atlanta trap.",
        ambiguity="High polysemy: headwear, upper limit/budget cap, uppercase letter, or percussion cap.",
        vcues=("staccato_attack", "conversational_pocket"), bpm=(120, 155),
        xrefs=("lex-atl-no-cap",),
        evidence="Green (2002) African American English & contemporary Southern hip-hop lexicon.",
        use_when="Dry punchlines exposing fabricated boasts.",
        avoid_when="Contexts where 'budget cap' or literal headwear would create unintended confusion.",
    ),
    _e(
        "lex-atl-motion", "motion", "Active momentum, self-sustaining hustle, cashflow, and forward progress.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="hustle_and_momentum", uctx="verse_internal_collocation", affects=("understatement", "defiance"),
        primary=("atlanta_southern_trap", "hip_hop"), compat=("spanglish",), clash=("extreme_metal",),
        alts=("real motion", "got motion"), p_src="cmudict_general_american", phones="M OW1 SH AH0 N", syl=2, stress="1-0",
        nucleus="OW", coda="N", perf_rhyme="-OW-SH-AH-N", assonant="OW-AH",
        slant="Open /oʊ/ stressed vowel stretches naturally in connected melodic Southern trap flow.",
        usage="Uncountable noun paired with 'have', 'keep', or 'quiet'.",
        collocs=("quiet motion", "steady motion", "keep my own motion"),
        culture="Contemporary Southern/Atlanta vernacular favoring understated momentum over flashy boasting.",
        ambiguity="Homographs physical movement or parliamentary/court legal motion (useful for double-meaning wordplay).",
        vcues=("melodic_autotune_glide", "conversational_pocket"), bpm=(124, 150),
        xrefs=("tech-vocal-atlanta-melodic-connected-flow",),
        evidence="Contemporary Southern rap vernacular; CMUdict M OW1 SH AH0 N.",
        use_when="Melodic or pocket trap lines expressing earned agency and steady progress.",
        avoid_when="Overuse across consecutive bars.",
    ),
    _e(
        "lex-atl-finesse", "finesse", "Navigate a tight situation through tact, smooth timing, or clever leverage rather than brute force.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="hustle_and_momentum", uctx="verse_internal_collocation", affects=("understatement", "sarcasm"),
        primary=("atlanta_southern_trap", "hip_hop"), compat=("battle_rap", "uk_drill"), clash=("extreme_metal", "country"),
        alts=("finessed", "finessin'"), p_src="cmudict_general_american", phones="F AH0 N EH1 S", syl=2, stress="0-1",
        nucleus="EH", coda="S", perf_rhyme="-EH-S", assonant="AH-EH",
        usage="Transitive verb or noun highlighting resourcefulness.",
        collocs=("finesse the corner", "smooth finesse", "finessin' the clock"),
        culture="Standard English French loanword shifted into transitive Southern street-craft verb.",
        ambiguity="Standard English noun means delicate skill; hip-hop transitive verb can imply outmaneuvering someone.",
        vcues=("conversational_pocket",), bpm=(120, 155),
        evidence="CMUdict F AH0 N EH1 S; documented hip-hop semantic shift.",
        use_when="Iambic pickup phrases landing beat stress on the second syllable (-NESSE).",
        avoid_when="Trochaic lines forcing beat 1 onto unstressed 'fi-'.",
    ),
    _e(
        "lex-atl-plug", "plug", "Trusted primary supplier, insider contact, or direct resource connection.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="regional_vernacular",
        sem="money_and_work", uctx="verse_internal_collocation", affects=("understatement",),
        primary=("atlanta_southern_trap", "hip_hop"), compat=("latin_trap",), clash=("americana", "extreme_metal"),
        alts=("the plug",), p_src="cmudict_general_american", phones="P L AH1 G", syl=1, stress="1",
        nucleus="AH", coda="G", perf_rhyme="-AH-G", assonant="AH",
        usage="Countable singular noun denoting a direct source cutting out middlemen.",
        collocs=("direct to the plug", "called the plug", "cut the middle, keep the plug"),
        culture="Southern trap term generalized broadly to any insider hookup or promotional mention.",
        ambiguity="Also means electrical cord, spark plug, or promotional shout-out ('shameless plug').",
        vcues=("conversational_pocket",), bpm=(125, 152),
        evidence="CMUdict P L AH1 G; Southern trap lexicography.",
        use_when="Insider-shorthand metaphors or double-meaning wordplay with electrical/automotive imagery.",
        avoid_when="Songs avoiding street-economy tropes; never assume trap requires illicit themes.",
    ),
    _e(
        "lex-atl-bando", "bando", "Abandoned house or boarded structure symbolizing bleak starting conditions or grind.",
        mtype="idiomatic", lang="en", region="us-south-atlanta", reg="regional_vernacular",
        sem="street_and_place", uctx="verse_internal_collocation", affects=("cautionary", "defiance"),
        primary=("atlanta_southern_trap",), compat=("hip_hop",), clash=("country", "americana", "uk_drill", "extreme_metal"),
        alts=(), p_src="regional_phonological_override", phones="B AE1 N D OW0", syl=2, stress="1-0",
        nucleus="AE", coda="OPEN", perf_rhyme="-AE-N-D-OW", assonant="AE-OW",
        slant="Trochaic open-final /oʊ/ glides into halftime Southern vowel drawl.",
        usage="Concrete place noun; dated as a generic boast if used without lived detail.",
        collocs=("boarded bando", "out the bando"),
        culture="Clipped Atlanta coinage from 'abandoned' popularized in early-2010s Atlanta trap.",
        ambiguity="Absent from standard CMUdict; risk of cliché if dropped without specific narrative stakes.",
        dated="dated_overused_caution", tier="dated_or_cliche_caution",
        vcues=("melodic_autotune_glide", "conversational_pocket"), bpm=(125, 148),
        evidence="Atlanta trap regional clipping (abandoned -> bando).",
        conf="medium",
        use_when="Only when grounded in specific personal-origin contrast.",
        avoid_when="Generic trap pastiche or non-Atlanta narrators where 'bando' reads as 2014 cliché.",
    ),
    _e(
        "lex-atl-twin", "twin", "Close trusted confidant, day-one peer, or kindred partner.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="crew_and_loyalty", uctx="verse_internal_collocation", affects=("camaraderie", "loyalty", "warmth"),
        primary=("atlanta_southern_trap",), compat=("hip_hop",), clash=("extreme_metal", "country"),
        alts=("my twin",), p_src="cmudict_general_american", phones="T W IH1 N", syl=1, stress="1",
        nucleus="IH", coda="N", perf_rhyme="-IH-N", assonant="IH",
        slant="Southern pre-nasal vowel pin-pen merger (/ɪn/ ~ /ɛn/) allows natural slant rhymes with 'pen / ten / when'.",
        usage="Vocative address or affectionate loyalty noun.",
        collocs=("locked in with my twin", "same cloth, twin"),
        culture="Contemporary Atlanta camaraderie address; documents Southern pin-pen phonological rhyme expansion.",
        ambiguity="Literal biological sibling in standard English.",
        vcues=("conversational_pocket", "melodic_autotune_glide"), bpm=(124, 154),
        xrefs=("lex-uk-mandem", "lex-mx-compa", "lex-lat-corillo"),
        evidence="CMUdict T W IH1 N; Southern American English pin-pen merger (Labov et al. 2006 Atlas of North American English).",
        use_when="Atlanta camaraderie lines or Southern pin-pen slant-rhyme schemes.",
        avoid_when="Narratives involving literal family siblings where biological meaning would confuse.",
    ),
    _e(
        "lex-atl-skrrt", "skrrt", "Onomatopoeic tire-screech / abrupt lane-pivot vocal ad-lib marking sudden exit or momentum shift.",
        mtype="idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="vocal_exclamation_and_ad_lib", uctx="trap_ad_lib", affects=("urgent", "percussive", "defiance"),
        primary=("atlanta_southern_trap", "hip_hop"), compat=("latin_trap",), clash=("country", "americana", "extreme_metal", "corridos"),
        alts=("skrrt skrrt", "(skrrt!)"), p_src="regional_phonological_override", phones="S K ER1 T", syl=1, stress="1",
        nucleus="ER", coda="T", perf_rhyme="-ER-T", assonant="ER",
        slant="High pitch-inflection glide into crisp /t/ cutoff.",
        usage="Performed parenthetical ad-lib after vehicle or quick-exit bar.",
        collocs=("peel out (skrrt!)", "switch lanes (skrrt)"),
        culture="Atlanta trap vocal-percussion ad-lib mimicking tire slip.",
        ambiguity="Absent from CMUdict; overuse (>1–2 times per song) quickly sounds dated.",
        vcues=("parenthetical_ad_lib", "pitch_inflection_glide", "staccato_attack"), bpm=(130, 160),
        notation="Place in performed parentheses '(skrrt!)' at line tail; never repeat across every bar.",
        xrefs=("lex-hh-brrt", "tech-notation-parenthetical-secondary-passage"),
        ev_status="attributed_inference",
        evidence="Contemporary trap ad-lib performance practice.",
        src_type="production_and_performance_literature",
        use_when="Sparse parenthetical ad-lib accenting a vehicle or sudden-exit turn.",
        avoid_when="Introspective verses or dense ad-lib chains.",
    ),
    _e(
        "lex-atl-whip", "whip", "Personal car or vehicle (originally referencing steering wheel emblem/handling).",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-general", reg="colloquial_contemporary",
        sem="vehicle_and_travel", uctx="verse_internal_collocation", affects=("understatement",),
        primary=("hip_hop", "atlanta_southern_trap"), compat=("uk_drill",), clash=("americana", "extreme_metal"),
        alts=("the whip",), p_src="cmudict_general_american", phones="W IH1 P", syl=1, stress="1",
        nucleus="IH", coda="P", perf_rhyme="-IH-P", assonant="IH",
        usage="Concrete vehicle noun or steering verb ('whip the corner').",
        collocs=("parked the whip", "clean whip", "whip the turn"),
        culture="Pan-hip-hop vehicle term from 1990s East/South car culture.",
        ambiguity="Standard noun/verb for lash or kitchen whisking.",
        dated="classic_enduring",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(88, 155),
        xrefs=("lex-mx-troca",),
        evidence="CMUdict W IH1 P; pan-hip-hop vernacular.",
        use_when="Compact one-syllable vehicle reference fitting tight rhythmic pockets.",
        avoid_when="Period historical ballads or literal equestrian/ranch country.",
    ),
    _e(
        "lex-atl-drip", "drip", "Effortless personal style, poise, or sartorial presentation.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-south-atlanta", reg="colloquial_contemporary",
        sem="hustle_and_momentum", uctx="verse_internal_collocation", affects=("cautionary",),
        primary=("atlanta_southern_trap", "hip_hop"), compat=(), clash=("extreme_metal", "country", "americana"),
        alts=(), p_src="cmudict_general_american", phones="D R IH1 P", syl=1, stress="1",
        nucleus="IH", coda="P", perf_rhyme="-IH-P", assonant="IH",
        usage="Uncountable style noun; heavily commercialized post-2018.",
        collocs=("quiet drip", "rain and drip"),
        culture="Atlanta trap fashion term now widely overused in mainstream advertising.",
        ambiguity="Literal leaking water (useful only when anchored to actual rain/water metaphor).",
        dated="dated_overused_caution", tier="dated_or_cliche_caution",
        vcues=("conversational_pocket",), bpm=(125, 150),
        evidence="CMUdict D R IH1 P; late-2010s Atlanta diffusion.",
        use_when="Sparingly, ideally only when double-meaning liquid imagery earns it.",
        avoid_when="Serious high-stakes verses where pop-commercialized slang cheapens tone.",
    ),
    # --- UK DRILL & GRIME ---
    _e(
        "lex-uk-mandem", "mandem", "Close crew, circle of friends, or local peer group in Multicultural London English.",
        mtype="idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="crew_and_loyalty", uctx="verse_internal_collocation", affects=("camaraderie", "loyalty"),
        primary=("uk_drill", "grime"), compat=(), clash=("atlanta_southern_trap", "country", "americana", "corridos", "extreme_metal"),
        alts=("the mandem",), p_src="regional_phonological_override", phones="M AE1 N D EH2 M", syl=2, stress="1-2",
        nucleus="AE", coda="M", perf_rhyme="-AE-N-D-EH-M", assonant="AE-EH",
        slant="Clipped UK MLE trochee; nasal /m/ closure sits tightly on syncopated 142 BPM drill snares.",
        usage="Collective plural noun ('with the mandem').",
        collocs=("round the mandem", "loyal to the mandem", "mandem on the block"),
        culture="Jamaican Patois pluralizer (-dem) integrated into Multicultural London English (Cheshire et al. 2011).",
        ambiguity="Absent from CMUdict; immediately marks speaker as UK/Caribbean-diaspora rather than US.",
        vcues=("staccato_attack", "conversational_pocket"), bpm=(138, 146),
        xrefs=("lex-atl-twin", "lex-mx-compa", "lex-lat-corillo"),
        evidence="Cheshire et al. (2011, Journal of Sociolinguistics) Multicultural London English; Drummond (2018).",
        use_when="Authentic UK drill or grime persona grounded in London/UK setting.",
        avoid_when="US Atlanta trap, American boom-bap, or country (causes jarring cross-Atlantic dialect clash).",
    ),
    _e(
        "lex-uk-ends", "ends", "One's home neighborhood, local district, or familiar streets (UK MLE).",
        mtype="dual_literal_and_idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="street_and_place", uctx="verse_internal_collocation", affects=("loyalty", "understatement"),
        primary=("uk_drill", "grime"), compat=(), clash=("country", "americana", "atlanta_southern_trap"),
        alts=("the ends", "my ends"), p_src="cmudict_general_american", phones="EH1 N D Z", syl=1, stress="1",
        nucleus="EH", coda="NDZ", perf_rhyme="-EH-N-D-Z", assonant="EH",
        usage="Always pluralized with 'the' or possessive determiner ('back in my ends').",
        collocs=("out in the ends", "quiet in my ends", "left the ends"),
        culture="Core London grime/drill spatial term denoting neighborhood belonging.",
        ambiguity="Homographs standard English plural 'ends' (conclusions/edges).",
        vcues=("staccato_attack", "conversational_pocket"), bpm=(138, 146),
        evidence="CMUdict EH1 N D Z; UK grime/drill spatial lexicon.",
        use_when="UK drill/grime geographic grounding.",
        avoid_when="US regional narrators unless standard English sense ('make ends meet') is intended.",
    ),
    _e(
        "lex-uk-pagan", "pagan", "Untrustworthy person, backstabber, or disloyal outsider (UK MLE/Patois shift).",
        mtype="idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="betrayal_and_hypocrisy", uctx="verse_internal_collocation", affects=("betrayal", "defiance", "mockery"),
        primary=("uk_drill", "grime"), compat=(), clash=("extreme_metal", "country", "atlanta_southern_trap"),
        alts=("pagans",), p_src="cmudict_general_american", phones="P EY1 G AH0 N", syl=2, stress="1-0",
        nucleus="EY", coda="N", perf_rhyme="-EY-G-AH-N", assonant="EY-AH",
        usage="Countable noun warning against fake allies.",
        collocs=("watch for pagans", "no time for a pagan", "circle free of pagans"),
        culture="Jamaican/London grime semantic shift unrelated to pre-Christian religion.",
        ambiguity="CRITICAL: In extreme/black/folk metal, 'pagan' means pre-Christian mythic/folkloric religion, NOT a disloyal acquaintance!",
        vcues=("staccato_attack",), bpm=(138, 146),
        xrefs=("lex-mx-doble-cara", "lex-lat-punal-espalda"),
        evidence="CMUdict P EY1 G AH0 N; UK grime lexicography.",
        use_when="UK grime/drill loyalty and betrayal bars (or literal mythic sense in folk metal).",
        avoid_when="US rap where the UK slang sense is unfamiliar.",
    ),
    _e(
        "lex-uk-bare", "bare", "A lot of, many, or very (Multicultural London English quantifier/intensifier).",
        mtype="idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="truth_and_credibility", uctx="verse_internal_collocation", affects=("understatement", "sarcasm"),
        primary=("uk_drill", "grime"), compat=(), clash=("country", "americana", "atlanta_southern_trap"),
        alts=(), p_src="cmudict_general_american", phones="B EH1 R", syl=1, stress="1",
        nucleus="EH", coda="R_NONRHOTIC_UK", perf_rhyme="-EH-R", assonant="EH",
        slant="In non-rhotic London MLE (/bɛː/), rhymes cleanly with 'there / swear / air' without American retroflex /ɹ/.",
        usage="Pre-nominal quantifier ('bare noise', 'bare talk') — opposite of standard English 'minimal/uncovered'!",
        collocs=("bare talk on the net", "seen bare pressure", "making bare noise"),
        culture="Signature MLE semantic inversion from Jamaican English.",
        ambiguity="AUTO-ANTONYM TRAP: Standard English 'bare' means 'empty/scant', whereas UK MLE 'bare' means 'abundant/many'!",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(138, 146),
        evidence="Cheshire et al. (2011) MLE quantifier study; CMUdict B EH1 R (rhotic caveat noted).",
        use_when="UK drill/grime lines where surrounding UK context makes quantifier sense unambiguous.",
        avoid_when="Non-UK lyrics where 'bare pressure' would read as 'minimal pressure'.",
    ),
    _e(
        "lex-uk-reload", "reload", "Stop and restart a track from the beginning due to crowd acclaim in UK sound-system/grime culture ('pull up / wheel up').",
        mtype="dual_literal_and_idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="vocal_exclamation_and_ad_lib", uctx="double_time_rap_ad_lib", affects=("celebratory", "urgent", "defiance"),
        primary=("grime", "uk_drill"), compat=("hip_hop",), clash=("americana", "country"),
        alts=("wheel up", "pull up the riddim"), p_src="cmudict_general_american", phones="R IY1 L OW2 D", syl=2, stress="1-2",
        nucleus="IY", coda="D", perf_rhyme="-IY-L-OW-D", assonant="IY-OW",
        usage="Performance/cypher acclaim noun ('earned a reload') or DJ exclamation.",
        collocs=("instant reload", "wheel up the verse", "crowd screaming reload"),
        culture="Jamaican sound-system dubplate tradition carried into East London pirate-radio grime.",
        ambiguity="Homographs software refresh or firearm reloading; grime primary sense is DJ turntable spinback.",
        vcues=("parenthetical_ad_lib", "double_time_burst", "staccato_attack"), bpm=(138, 145),
        notation="Effective as an emphatic live-energy callout '(RELOAD!)' at 140 BPM grime transitions.",
        evidence="Bramwell (2015) UK Hip-Hop, Grime and the City; CMUdict.",
        use_when="Grime MC performance energy and live pirate-radio/rave references.",
        avoid_when="Somber acoustic ballads.",
    ),
    _e(
        "lex-uk-wasteman", "wasteman", "Ineffectual, irresponsible, or foolish person who squanders respect and opportunity.",
        mtype="idiomatic", lang="en", region="uk-london-mle", reg="regional_vernacular",
        sem="rhetorical_and_comic_dismissal", uctx="battle_rap_rebuttal", affects=("mockery", "sarcasm", "humor"),
        primary=("uk_drill", "grime"), compat=("battle_rap",), clash=("atlanta_southern_trap", "country", "americana", "corridos"),
        alts=(), p_src="regional_phonological_override", phones="W EY1 S T M AE2 N", syl=2, stress="1-2",
        nucleus="EY", coda="N", perf_rhyme="-EY-S-T-M-AE-N", assonant="EY-AE",
        usage="Dismissive character noun in UK grime/drill mockery.",
        collocs=("acting like a wasteman", "never trust a wasteman"),
        culture="London/Caribbean-diaspora compound absent from standard US dictionaries.",
        ambiguity="Not sanitation worker ('waste collector' in UK); strictly pejorative character assessment.",
        vcues=("staccato_attack", "conversational_pocket"), bpm=(136, 146),
        xrefs=("lex-hh-benchwarmer", "lex-hh-cardboard"),
        evidence="MLE lexicography (Drummond 2018).",
        use_when="UK grime/drill comic dismissal or character contrast.",
        avoid_when="US Southern or Midwest narrators.",
    ),
    # --- HIP-HOP & BATTLE RAP ---
    _e(
        "lex-hh-brrt", "brrt", "Aggressive percussive trilled/staccato vocal ad-lib punctuating double-time rap and drill bar endings.",
        mtype="idiomatic", lang="en", region="transregional", reg="colloquial_contemporary",
        sem="vocal_exclamation_and_ad_lib", uctx="double_time_rap_ad_lib", affects=("aggression", "urgent", "percussive"),
        primary=("hip_hop", "uk_drill", "atlanta_southern_trap"), compat=("latin_trap", "battle_rap"), clash=("country", "americana", "corridos"),
        alts=("grrt", "brr", "(brrt!)"), p_src="regional_phonological_override", phones="B ER1 T", syl=1, stress="1",
        nucleus="ER", coda="T", perf_rhyme="-ER-T", assonant="ER",
        slant="Bilabial/alveolar trill burst locking tightly to 16th/32nd-note hi-hat rolls and staccato chop pockets.",
        usage="Short percussive ad-lib placed in parentheses on beat 4 or upbeat pickup.",
        collocs=("locked the pocket (brrt!)", "double-time cut (grrt)"),
        culture="Contemporary trap, NY/UK drill, and Latin trap percussive vocal punctuation.",
        ambiguity="Absent from CMUdict; keep concise so TTS renders a tight burst rather than spelling letters.",
        vcues=("parenthetical_ad_lib", "double_time_burst", "staccato_attack", "staccato_chop_compatible"), bpm=(135, 170),
        notation="Use inline '(brrt!)' for quick same-voice punctuation or standalone line for call-and-response gap.",
        xrefs=("lex-atl-skrrt", "tech-notation-parenthetical-secondary-passage"),
        ev_status="attributed_inference",
        evidence="Contemporary drill/trap vocal ad-lib transcription and live parenthetical placement analysis.",
        src_type="production_and_performance_literature",
        use_when="Aggressive double-time rap or drill passages needing crisp rhythmic punctuation.",
        avoid_when="Acoustic storytelling, country, or solemn introspective ballads.",
    ),
    _e(
        "lex-hh-pocket", "pocket", "The microtimed rhythmic sweet spot where vocal syllables or bass/snare hits lock cohesively with the groove.",
        mtype="dual_literal_and_idiomatic", lang="en", region="transregional", reg="battle_craft_vernacular",
        sem="instrumentation_and_groove", uctx="verse_internal_collocation", affects=("understatement", "percussive"),
        primary=("hip_hop", "atlanta_southern_trap", "battle_rap"), compat=("uk_drill", "country", "americana"), clash=(),
        alts=("in the pocket", "deep pocket"), p_src="cmudict_general_american", phones="P AA1 K AH0 T", syl=2, stress="1-0",
        nucleus="AA", coda="T", perf_rhyme="-AA-K-AH-T", assonant="AA-AH",
        usage="Both musician production descriptor and self-referential rap craft noun.",
        collocs=("sit back in the pocket", "locked the pocket", "never slip out of pocket"),
        culture="Jazz/funk/hip-hop rhythm-section musicianship term; 'out of pocket' also means inappropriate conduct.",
        ambiguity="Literal clothing pocket vs musical groove pocket vs 'out of pocket' (out of line / out-of-pocket expense).",
        dated="classic_enduring",
        vcues=("conversational_pocket",), bpm=(75, 160),
        xrefs=("tech-rhythm-structured-microtiming-humanization",),
        evidence="Adams (2009, MTO 15.5); Madison & Sioros (2014); CMUdict P AA1 K AH0 T.",
        use_when="Style pulse prompts OR battle-rap double meanings linking groove precision with financial/conduct idioms.",
        avoid_when="None — versatile across Style and wordplay.",
    ),
    _e(
        "lex-hh-scheme", "scheme", "Sustained multi-bar chain of interconnected wordplay or semantic motifs around one conceptual domain in technical/battle rap.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-general", reg="battle_craft_vernacular",
        sem="rhetorical_and_comic_dismissal", uctx="battle_rap_rebuttal", affects=("sarcasm", "defiance"),
        primary=("battle_rap", "hip_hop"), compat=("uk_drill",), clash=(),
        alts=("wordplay scheme", "rhyme scheme"), p_src="cmudict_general_american", phones="S K IY1 M", syl=1, stress="1",
        nucleus="IY", coda="M", perf_rhyme="-IY-M", assonant="IY",
        usage="Craft analysis term or battle-rap meta-rebuttal noun; also UK/Scottish noun for housing estate.",
        collocs=("four-bar scheme", "flip the scheme", "tight internal scheme"),
        culture="Battle-rap league terminology (URL/KOTD) distinguishing connected motif chains from isolated puns.",
        ambiguity="Standard English 'illicit plot'; UK/Scottish 'housing scheme'. Note /i:/ high-front nucleus.",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(85, 145),
        evidence="Duinker (2021) hip-hop rhyme/flow segmentation; CMUdict S K IY1 M.",
        use_when="Battle-rap meta-commentary or technical rap planning notes.",
        avoid_when="Breaking fourth-wall immersion inside a non-meta narrative story song.",
    ),
    _e(
        "lex-hh-angle", "angle", "The chosen argumentative critique or character contradiction used to dismantle an opponent's credibility in battle rap.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-general", reg="battle_craft_vernacular",
        sem="betrayal_and_hypocrisy", uctx="battle_rap_rebuttal", affects=("sarcasm", "mockery"),
        primary=("battle_rap", "hip_hop"), compat=(), clash=(),
        alts=("take an angle", "fresh angle"), p_src="cmudict_general_american", phones="AE1 NG G AH0 L", syl=2, stress="1-0",
        nucleus="AE", coda="L", perf_rhyme="-AE-NG-G-AH-L", assonant="AE-AH",
        usage="Rhetorical framing noun or geometry/camera double-meaning pivot.",
        collocs=("worked the angle", "wrong angle", "every angle exposed"),
        culture="Battle-rap rhetorical craft prioritizing character contradiction over generic insults.",
        ambiguity="Geometric corner or ulterior motive ('working an angle').",
        vcues=("conversational_pocket",), bpm=(85, 145),
        xrefs=("tech-rhetoric-mirrored-hypocrisy-satire",),
        evidence="CMUdict AE1 NG G AH0 L; battle-rap rhetorical analysis.",
        use_when="Satirical/battle-rap concept planning or double-meaning camera/geometry lines.",
        avoid_when="Unanchored meta-jargon in emotional ballads.",
    ),
    _e(
        "lex-hh-reach", "reach", "Forced, implausible pun or stretched syllable distortion that sacrifices natural speech to claim wordplay.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-general", reg="battle_craft_vernacular",
        sem="rhetorical_and_comic_dismissal", uctx="battle_rap_rebuttal", affects=("mockery", "humor", "sarcasm"),
        primary=("battle_rap", "hip_hop"), compat=(), clash=(),
        alts=("that's a reach", "reaching"), p_src="cmudict_general_american", phones="R IY1 CH", syl=1, stress="1",
        nucleus="IY", coda="CH", perf_rhyme="-IY-CH", assonant="IY",
        usage="Critical diagnostic noun/verb for forced wordplay.",
        collocs=("zero reach", "never force a reach", "beyond their reach"),
        culture="Battle-rap audience/judge penalty term when a rapper bends pronunciation unnaturally to force a pun.",
        ambiguity="Standard physical extension or influence span.",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(85, 145),
        evidence="CMUdict R IY1 CH; battle-rap critique terminology.",
        use_when="Critiquing forced puns or double-meaning boxing/arm-span lines.",
        avoid_when="Forcing unnatural syllable stress.",
    ),
    _e(
        "lex-hh-benchwarmer", "benchwarmer", "Comic sports-metaphor dismissal framing a loud challenger as a non-starter watching from the sidelines.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-general", reg="battle_craft_vernacular",
        sem="rhetorical_and_comic_dismissal", uctx="battle_rap_rebuttal", affects=("humor", "mockery", "sarcasm", "understatement"),
        primary=("battle_rap", "hip_hop"), compat=("atlanta_southern_trap",), clash=("extreme_metal", "corridos"),
        alts=("riding the pine", "fourth-quarter benchwarmer"), p_src="regional_phonological_override", phones="B EH1 N CH W AO2 R M ER0", syl=3, stress="1-2-0",
        nucleus="EH", coda="R", perf_rhyme="-AO-R-M-ER", assonant="EH-AO-ER",
        slant="Punchy 3-syllable compound landing comic deflation without relying on profanity.",
        usage="Understated funny insult contrasting loud talk with zero playing time.",
        collocs=("loudest benchwarmer in the gym", "ring talk from a benchwarmer"),
        culture="Hip-hop & battle-rap comic sports-understatement tradition.",
        ambiguity="Clean literal-to-figurative sports mapping.",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(85, 150),
        xrefs=("lex-uk-wasteman", "lex-hh-cardboard", "tech-rhetoric-misdirection-punchline"),
        evidence="CMUdict component lookup (B EH1 N CH + W AO1 R M ER0); battle-rap comic deflation craft.",
        use_when="Witty battle-rap or sarcastic rap punchlines deflating pretentious boasting with humor.",
        avoid_when="Solemn non-ironic tragedies.",
    ),
    _e(
        "lex-hh-cardboard", "cardboard crown", "Figurative image for hollow, prop-like authority or fake toughness that collapses under real weather.",
        mtype="idiomatic", lang="en", region="transregional", reg="poetic_visceral",
        sem="rhetorical_and_comic_dismissal", uctx="battle_rap_rebuttal", affects=("humor", "sarcasm", "mockery", "understatement"),
        primary=("battle_rap", "hip_hop"), compat=("americana", "extreme_metal"), clash=(),
        alts=("cardboard flex", "cardboard armor"), p_src="regional_phonological_override", phones="K AA1 R D B AO2 R D K R AW1 N", syl=3, stress="1-2-1",
        nucleus="AW", coda="N", perf_rhyme="-AW-N", assonant="AA-AO-AW",
        usage="Concrete visual insult exposing pretentious posturing through material fragility.",
        collocs=("cardboard crown in the rain", "wearing cardboard armor"),
        culture="Concrete object-juxtaposition punchline craft.",
        ambiguity="Unambiguous concrete metaphor.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(84, 150),
        xrefs=("lex-hh-benchwarmer", "tech-rhetoric-mirrored-hypocrisy-satire"),
        evidence="CMUdict component lookup (K AA1 R D B AO2 R D + K R AW1 N).",
        use_when="Sarcastic or comic-defiant lines exposing fake grandeur without moralizing.",
        avoid_when="Literal packaging descriptions.",
    ),
    _e(
        "lex-hh-phat", "phat", "1990s hip-hop approving adjective ('excellent, rich-sounding, attractive'); preserved as historical legacy marker.",
        mtype="idiomatic", lang="en", region="us-general", reg="cliche_or_dated_caution",
        sem="instrumentation_and_groove", uctx="cautionary_negative_control", affects=("cautionary", "celebratory"),
        primary=("hip_hop",), compat=(), clash=("extreme_metal", "country", "americana", "corridos", "uk_drill"),
        alts=(), p_src="cmudict_general_american", phones="F AE1 T", syl=1, stress="1",
        nucleus="AE", coda="T", perf_rhyme="-AE-T", assonant="AE",
        usage="Historical 1990s boom-bap/G-funk era marker; anachronistic in contemporary 2020s trap or drill.",
        collocs=("phat beat", "phat bassline"),
        culture="1990s hip-hop orthographic coin distinguishing acclaim from body weight.",
        ambiguity="Homophone of 'fat'; immediately dates narrator to ~1992–1999 era.",
        dated="legacy", tier="dated_or_cliche_caution",
        vcues=("conversational_pocket",), bpm=(86, 102),
        evidence="CMUdict F AE1 T; 1990s hip-hop historical lexicography (Smitherman 2000).",
        use_when="ONLY in intentional 1990s period boom-bap/G-funk throwback pieces.",
        avoid_when="Contemporary 2020s rap, trap, or drill where 'phat' sounds anachronistic.",
    ),
    # --- MEXICAN SPANISH, CORRIDOS, NARCOCORRIDOS & CORRIDOS TUMBADOS ---
    _e(
        "lex-mx-compa", "compa", "Trusted friend, comrade, or close peer in Mexican Spanish (clipped from compadre).",
        mtype="idiomatic", lang="es-mx", region="mx-norte-sinaloa", reg="regional_vernacular",
        sem="crew_and_loyalty", uctx="corrido_narrative_stanza", affects=("camaraderie", "loyalty", "warmth"),
        primary=("mexican_spanish", "corridos", "corridos_tumbados"), compat=("spanglish", "narcocorridos", "latin_trap"), clash=("uk_drill", "grime", "extreme_metal"),
        alts=("compadre", "mi compa"), p_src="spanish_orthographic_phonology", phones="/'kom.pa/", syl=2, stress="1-0",
        nucleus="O_ES", coda="OPEN_VOWEL_A", perf_rhyme="-ompa", assonant="O-A",
        slant="Spanish llana stress on /o/ followed by open /a/; merges via synalepha when followed by vowel-initial word ('compa_aquí').",
        usage="Warm or serious direct address among peers without implying criminal subject matter.",
        collocs=("firme mi compa", "saludos al compa", "palabra de compa"),
        culture="Everyday northern/general Mexican camaraderie address central to traditional and tumbado corridos.",
        ambiguity="Absent from CMUdict; distinct from Caribbean 'pana' or 'corillo'.",
        vcues=("conversational_pocket", "sustained_open_vowel"), bpm=(85, 135),
        xrefs=("lex-lat-corillo", "lex-uk-mandem", "lex-atl-twin"),
        evidence="Diccionario del Español de México (COLMEX); regional corrido ballad tradition.",
        use_when="Mexican regional, corrido tumbado, or Mexican-American Spanglish camaraderie lines.",
        avoid_when="Caribbean-specific Latin trap personas (where 'corillo / pana' is regional) or non-Hispanic English country.",
    ),
    _e(
        "lex-mx-doble-cara", "doble cara", "Two-faced hypocrite or false friend who smiles in person while plotting betrayal behind one's back.",
        mtype="idiomatic", lang="es-mx", region="transregional", reg="colloquial_contemporary",
        sem="betrayal_and_hypocrisy", uctx="latin_trap_verse_or_hook", affects=("betrayal", "sarcasm", "defiance"),
        primary=("mexican_spanish", "latin_trap", "corridos_tumbados", "corridos"), compat=("spanglish", "narcocorridos"), clash=("country", "uk_drill"),
        alts=("dos caras", "gente doble cara"), p_src="spanish_orthographic_phonology", phones="/'do.βle 'ka.ɾa/", syl=4, stress="1-0-1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_A", perf_rhyme="-aɾa", assonant="A-A",
        slant="Open A-A assonant ending rhymes cleanly with 'espalda / madrugada / nada / plata / mirada' in Mexican trap & corridos tumbados.",
        usage="Idiomatic noun/adjective phrase exposing inner-circle hypocrisy.",
        collocs=("sonrisa doble cara", "lejos de los doble cara", "cayó la doble cara"),
        culture="Core Mexican trap, corrido tumbado, and pan-Hispanic betrayal metaphor.",
        ambiguity="4 syllables with two trochaic feet (DO-ble CA-ra); fits 3/4 waltz tumbado or halftime Latin trap.",
        vcues=("sustained_open_vowel", "melodic_autotune_glide", "conversational_pocket"), bpm=(85, 140),
        xrefs=("lex-lat-punal-espalda", "lex-mx-envidia", "lex-uk-pagan"),
        evidence="COLMEX Mexican Spanish idiom phrasing & contemporary corrido tumbado / Mexican trap thematic usage.",
        use_when="Mexican trap, corrido tumbado, or Spanglish lines exposing fake loyalty and betrayal.",
        avoid_when="Over-explaining the metaphor after already showing the two-faced action.",
    ),
    _e(
        "lex-mx-envidia", "envidia", "Corrosive disguised resentment from peers watching someone advance; staple loyalty-vs-betrayal motif in Mexican trap and corridos.",
        mtype="literal", lang="es-mx", region="transregional", reg="colloquial_contemporary",
        sem="betrayal_and_hypocrisy", uctx="corrido_narrative_stanza", affects=("betrayal", "introspective", "defiance"),
        primary=("mexican_spanish", "corridos_tumbados", "latin_trap", "corridos"), compat=("spanglish",), clash=("uk_drill", "country"),
        alts=("la envidia", "pura envidia"), p_src="spanish_orthographic_phonology", phones="/em.'bi.ðja/", syl=3, stress="0-1-0",
        nucleus="I_ES", coda="OPEN_VOWEL_A", perf_rhyme="-iðja", assonant="I-A",
        slant="3 syllables ('en-VI-dia') via /ja/ rising diphthong (NOT 4 syllables); I-A assonance matches 'mentira / herida / vida / salida'.",
        usage="Abstract-to-concrete noun often personified ('la envidia no duerme').",
        collocs=("pesa la envidia", "sonrisa con envidia", "lejos de la envidia"),
        culture="Pervasive Mexican regional and Latin urban lyrical motif contrasting quiet work against resentful onlookers.",
        ambiguity="Count final '-dia' as 1 diphthong syllable in Spanish prosody.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("sustained_open_vowel", "melodic_autotune_glide"), bpm=(85, 138),
        xrefs=("lex-mx-doble-cara", "lex-lat-punal-espalda"),
        evidence="COLMEX & Spanish rising-diphthong prosody.",
        use_when="Mexican trap and corrido tumbado verses contrasting earned progress against peer betrayal.",
        avoid_when="Anglicizing '-dia' into two separate syllables.",
    ),
    _e(
        "lex-mx-troca", "troca", "Pickup truck or heavy work/road vehicle in northern Mexican and border Spanish.",
        mtype="literal", lang="es-mx", region="mx-norte-sinaloa", reg="regional_vernacular",
        sem="vehicle_and_travel", uctx="corrido_narrative_stanza", affects=("understatement",),
        primary=("corridos", "corridos_tumbados", "mexican_spanish"), compat=("spanglish", "narcocorridos"), clash=("uk_drill", "grime", "extreme_metal"),
        alts=("la troca", "trocón"), p_src="spanish_orthographic_phonology", phones="/'tɾo.ka/", syl=2, stress="1-0",
        nucleus="O_ES", coda="OPEN_VOWEL_A", perf_rhyme="-oka", assonant="O-A",
        slant="Assonant O-A rhyme pairs naturally with 'boca / toca / sombra / hora / sola' in corrido stanzas.",
        usage="Concrete regional noun replacing central-Mexican 'camioneta' in northern/border songwriting.",
        collocs=("sube a la troca", "polvo en la troca", "troca por la sierra"),
        culture="Established northern Mexican / US-border Spanish loan adaptation of 'truck'.",
        ambiguity="Absent from CMUdict; specific to northern Mexico and US Southwest Spanish.",
        vcues=("conversational_pocket", "sustained_open_vowel"), bpm=(85, 132),
        xrefs=("lex-atl-whip",),
        evidence="Diccionario del Español de México (COLMEX) regional norteño usage.",
        use_when="Northern Mexican corridos, corridos tumbados, and border Spanglish highway scenes.",
        avoid_when="Peninsular or Rioplatense Spanish contexts.",
    ),
    _e(
        "lex-mx-feria", "feria", "Cash, working money, or pocket bankroll in Mexican Spanish (alongside standard 'carnival/fair').",
        mtype="dual_literal_and_idiomatic", lang="es-mx", region="mx-norte-sinaloa", reg="colloquial_contemporary",
        sem="money_and_work", uctx="corrido_narrative_stanza", affects=("understatement", "defiance"),
        primary=("mexican_spanish", "corridos_tumbados", "corridos"), compat=("spanglish", "latin_trap"), clash=("uk_drill", "extreme_metal"),
        alts=("la feria",), p_src="spanish_orthographic_phonology", phones="/'fe.ɾja/", syl=2, stress="1-0",
        nucleus="E_ES", coda="OPEN_VOWEL_A", cmu_override=True, perf_rhyme="-erja", assonant="E-A",
        slant="OVERRIDE CMUdict: CMUdict anglicizes 'feria' to 3 syllables (F EH1 R IY0 AH0); authentic Spanish counts 2 syllables ('fe-ria') via /ja/ rising diphthong!",
        usage="Everyday Mexican colloquial noun for earned money or change.",
        collocs=("contando la feria", "buscando la feria", "sin feria en la bolsa"),
        culture="Widespread Mexican colloquialism from small change to general earnings.",
        ambiguity="CMUdict false-friend syllable trap (2 Spanish syllables vs 3 English) + polysemy with town festival/fair.",
        vcues=("conversational_pocket",), bpm=(85, 135),
        xrefs=("lex-mx-jale", "tech-lexicon-bilingual-prosodic-codeswitch"),
        evidence="COLMEX Diccionario del Español de México; Spanish diphthong prosody rules.",
        use_when="Corridos tumbados, Mexican rap, or Spanglish earned-stakes lines (count as 2 syllables!).",
        avoid_when="Counting as 3 syllables in a tight octosyllabic corrido line.",
    ),
    _e(
        "lex-mx-jale", "jale", "Work, job, shift, hustle, or serious task in northern Mexican Spanish.",
        mtype="dual_literal_and_idiomatic", lang="es-mx", region="mx-norte-sinaloa", reg="regional_vernacular",
        sem="money_and_work", uctx="corrido_narrative_stanza", affects=("understatement", "loyalty"),
        primary=("mexican_spanish", "corridos", "corridos_tumbados"), compat=("spanglish",), clash=("uk_drill", "extreme_metal"),
        alts=("el jale", "puro jale"), p_src="spanish_orthographic_phonology", phones="/'xa.le/", syl=2, stress="1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_E", perf_rhyme="-ale", assonant="A-E",
        slant="Assonant A-E family rhymes smoothly with 'calle / tarde / baile / nadie / sale' in corridos and Spanglish hooks.",
        usage="Everyday working-class noun ('saliendo del jale' = getting off work).",
        collocs=("firme en el jale", "saliendo del jale", "temprano pal jale"),
        culture="Northern Mexican working-class vernacular from 'jalar' (to pull/work hard).",
        ambiguity="Can mean ordinary honest day-job OR high-risk operation depending on surrounding verbs; never equate northern Spanish with crime.",
        vcues=("conversational_pocket", "sustained_open_vowel"), bpm=(85, 135),
        xrefs=("lex-lat-calle", "lex-mx-feria"),
        evidence="COLMEX northern Mexican lexicon.",
        use_when="Earned-stakes Mexican regional or Spanglish verses grounding work and perseverance.",
        avoid_when="Assuming 'jale' implies crime when ordinary work is meant.",
    ),
    _e(
        "lex-mx-plebe", "plebe", "Young person, kid, or crew peer in Sinaloan/Sonoran Spanish ('la plebada' = the young crew).",
        mtype="idiomatic", lang="es-mx", region="mx-norte-sinaloa", reg="regional_vernacular",
        sem="crew_and_loyalty", uctx="corrido_narrative_stanza", affects=("camaraderie", "warmth"),
        primary=("corridos", "corridos_tumbados", "mexican_spanish"), compat=("narcocorridos",), clash=("uk_drill", "country", "extreme_metal"),
        alts=("plebes", "la plebada"), p_src="spanish_orthographic_phonology", phones="/'ple.βe/", syl=2, stress="1-0",
        nucleus="E_ES", coda="OPEN_VOWEL_E", perf_rhyme="-ebe", assonant="E-E",
        usage="Sinaloan colloquial noun without the archaic aristocratic disdain of English 'plebeian'.",
        collocs=("los plebes del rancho", "alerta la plebada"),
        culture="Signature Sinaloan/northwestern Mexican regional marker.",
        ambiguity="False friend with English 'plebe' (1-syllable military freshman / derogatory plebeian).",
        vcues=("conversational_pocket",), bpm=(88, 135),
        evidence="Sinaloan regional Spanish lexicography.",
        use_when="Northwestern Mexican / Sinaloan corrido settings.",
        avoid_when="Non-Sinaloan Spanish varieties where 'plebe' sounds derogatory.",
    ),
    _e(
        "lex-mx-belico", "bélico", "Aggressive, combative, or conflict-charged register marker associated with 'corridos bélicos' / narcocorrido subculture.",
        mtype="idiomatic", lang="es-mx", region="mx-norte-sinaloa", reg="subcultural_high_risk",
        sem="aggression_and_fracture", uctx="narcocorrido_conflict_narrative", affects=("aggression", "cautionary", "defiance"),
        primary=("narcocorridos",), compat=("corridos_tumbados",), clash=("country", "americana", "uk_drill"),
        alts=("belicón", "porte bélico"), p_src="spanish_orthographic_phonology", phones="/'be.li.ko/", syl=3, stress="1-0-0",
        nucleus="E_ES", coda="OPEN_VOWEL_O", perf_rhyme="-eliko", assonant="E-I-O",
        slant="Esdrújula proparoxytone (stress on 1st of 3 syllables: BÉ-li-co); requires 2 unstressed trailing beats at phrase end.",
        usage="High-intensity subgenre/posture adjective; keep written tilde 'é' so TTS does not mis-stress 'be-LI-co'.",
        collocs=("tono bélico", "corrido bélico"),
        culture="Standard Spanish 'warlike' repurposed in 2022+ Mexican regional music for hard-edged brass/tololoche corridos.",
        ambiguity="HIGH REGISTER RISK: Strongly signals narcocorrido/conflict subgenre; do NOT inject into heartbreak/romantic corridos tumbados or general Spanish pop.",
        vcues=("staccato_attack", "conversational_pocket"), bpm=(95, 138),
        notation="Always retain written tilde 'é' ('bélico') to preserve esdrújula stress.",
        evidence="Contemporary Mexican regional genre taxonomy & Spanish esdrújula stress rules.",
        conf="high",
        use_when="Explicitly requested hard-edged corrido bélico / conflict-narrative critique.",
        avoid_when="Romantic corridos tumbados, family ballads, or customer prompts that did not request conflict themes.",
    ),
    _e(
        "lex-mx-requinto", "requinto", "High-strung twelve-string/six-string acoustic lead guitar driving nimble melodic counter-lines in sierreño and corridos tumbados.",
        mtype="literal", lang="es-mx", region="mx-norte-sinaloa", reg="meta_production_cue",
        sem="instrumentation_and_groove", uctx="style_or_arrangement_only", affects=("percussive", "warmth"),
        primary=("corridos", "corridos_tumbados", "mexican_spanish"), compat=("spanglish",), clash=("extreme_metal", "uk_drill"),
        alts=("bajo quinto", "tololoche"), p_src="spanish_orthographic_phonology", phones="/re.'kin.to/", syl=3, stress="0-1-0",
        nucleus="I_ES", coda="OPEN_VOWEL_O", perf_rhyme="-into", assonant="I-O",
        usage="Primarily a Style/Arrangement instrument role descriptor (can appear in self-referential musician verses).",
        collocs=("requinto acoustic lead runs", "bajo quinto percussive strums", "slapped tololoche bass"),
        culture="Sierreño / corridos tumbados acoustic string trio instrumentation.",
        ambiguity="Distinguish lead 'requinto' (upper-mid melody) from rhythm 'bajo quinto' (percussive chords) and upright 'tololoche' (acoustic bass).",
        tier="meta_production_not_sung",
        vcues=("unsung_instrument_cue",), bpm=(85, 135),
        notation="Place in Style field or [Arrangement: requinto acoustic lead]; do not leave as unweighted lyric note.",
        evidence="Mexican sierreño organology & Playbook 4.4 Blueprint L1.",
        use_when="Style / Arrangement prompts assigning upper-midrange acoustic lead separate from 808 sub.",
        avoid_when="Stacking 15 competing acoustic + clave + brass + 808 descriptors in one muddy 92 BPM Style prompt.",
    ),
    _e(
        "lex-mx-madrugada", "madrugada", "The quiet pre-dawn hours between midnight and sunrise (richer and more idiomatic in Spanish lyricism than literal 'temprano').",
        mtype="literal", lang="es-mx", region="transregional", reg="poetic_visceral",
        sem="nocturnal_and_introspective", uctx="introspective_hook_or_verse", affects=("nocturnal", "introspective", "warmth"),
        primary=("mexican_spanish", "corridos", "corridos_tumbados", "spanglish"), compat=("latin_trap",), clash=(),
        alts=("de madrugada", "en la madrugada"), p_src="spanish_orthographic_phonology", phones="/ma.ðɾu.'ɣa.ða/", syl=4, stress="0-0-1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_A", perf_rhyme="-ada", assonant="A-A",
        slant="Open /a-a/ assonance pairs effortlessly with 'calle / nada / plata / mirada / espalda' across sustained breathy or melodic hooks.",
        usage="Temporal scene anchor setting sleepless reflection, highway travel, or late work.",
        collocs=("tres de la madrugada", "frío de madrugada", "solo en la madrugada"),
        culture="Pan-Hispanic temporal noun with no single-word English equivalent.",
        ambiguity="4 syllables with stress on syllable 3 (ma-dru-GA-da).",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("breathy_hook", "sustained_open_vowel", "melodic_autotune_glide"), bpm=(75, 130),
        xrefs=("lex-gen-rearview",),
        evidence="Pan-Hispanic lyric prosody & COLMEX.",
        use_when="Spanish and Spanglish nocturnal scene openings and breathy/open-vowel sustained hooks.",
        avoid_when="Tight 5-syllable clipped half-bars without room for a 4-syllable word.",
    ),
    # --- SPANGLISH & LATIN TRAP ---
    _e(
        "lex-lat-punal-espalda", "puñal por la espalda", "Dagger in the back; vivid Mexican/Latin trap metaphor for betrayal by a trusted inner-circle confidant.",
        mtype="idiomatic", lang="es-mx", region="transregional", reg="poetic_visceral",
        sem="betrayal_and_hypocrisy", uctx="latin_trap_verse_or_hook", affects=("betrayal", "visceral", "defiance", "introspective"),
        primary=("latin_trap", "mexican_spanish", "corridos_tumbados"), compat=("spanglish", "corridos"), clash=("country", "uk_drill"),
        alts=("por la espalda", "traición por la espalda"), p_src="spanish_orthographic_phonology", phones="/pu.'ɲal poɾ la es.'pal.da/", syl=6, stress="0-1-0-0-1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_A", perf_rhyme="-alda", assonant="A-A",
        slant="Synalepha merges 'la_es-pal-da' into 6 sung syllables (not 7); A-A assonance locks with 'doble cara / madrugada / nada / plata'.",
        usage="Visceral betrayal metaphor contrasting loyal face-to-face conduct with cowardly treachery.",
        collocs=("puñal por la espalda", "hablan por la espalda", "cicatriz en la espalda"),
        culture="Pan-Hispanic & Mexican trap betrayal imagery.",
        ambiguity="Account for synalepha ('la_es-') when aligning syllable counts to beat subdivisions.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("sustained_open_vowel", "melodic_autotune_glide"), bpm=(82, 140),
        notation="Keep tilde 'ñ' ('puñal'); count 'la es-' as one coalesced sung syllable via synalepha.",
        xrefs=("lex-mx-doble-cara", "lex-mx-envidia", "tech-lexicon-bilingual-prosodic-codeswitch"),
        evidence="Pan-Hispanic idiom & Spanish synalepha prosody.",
        use_when="Mexican trap, Latin trap, or corrido tumbado hooks/verses depicting inner-circle betrayal.",
        avoid_when="Stacking mixed metaphors in the same couplet.",
    ),
    _e(
        "lex-lat-na-vocable", "na', na', na'", "Open-vowel clipped Spanish/Latin trap rhythmic hook vocable (from 'nada') that avoids tongue-twisting consonant clusters.",
        mtype="idiomatic", lang="spanglish", region="transregional", reg="colloquial_contemporary",
        sem="vocal_exclamation_and_ad_lib", uctx="spanglish_hook_switch", affects=("percussive", "defiance", "understatement"),
        primary=("latin_trap", "spanglish", "mexican_spanish"), compat=("corridos_tumbados", "hip_hop"), clash=("extreme_metal", "country"),
        alts=("na, na, na", "no pasa na'"), p_src="spanish_orthographic_phonology", phones="/na na na/", syl=3, stress="1-1-1",
        nucleus="A_ES", coda="OPEN_VOWEL_A", perf_rhyme="-a", assonant="A",
        slant="Pure open /a/ vowel onset/release cleanly supports staccato rhythmic chops and 92 BPM Latin trap bounce where '-l tr-' clusters ('del trap al trono') stumble!",
        usage="Colloquial apocopated 'nada' ('na'') used as a rhythmic hook tag or staccato chop motif.",
        collocs=("no deben na', na', na'", "sin decir na', na', na'"),
        culture="Caribbean & Mexican urban vocal apocope documented in founder Volume IV Latin trap hook testing.",
        ambiguity="Apostrophe marks apocopated 'nada', distinct from English 'nah'.",
        vcues=("open_vowel_hook_vocable", "staccato_chop_compatible", "staccato_attack"), bpm=(86, 138),
        notation="Use commas and optional apostrophe ('na', na', na'') for clean staccato separation.",
        xrefs=("tech-prod-vocal-chops-stabs-conditioning", "tech-lexicon-bilingual-prosodic-codeswitch"),
        ev_status="attributed_inference",
        evidence="Founder Volume IV Latin/Mexican hook articulation note (2026-12-05): open 'na', na', na'' succeeded where '-l tr-' consonant cluster stumbled.",
        src_type="founder_comparative_hook_observation",
        use_when="Rhythmic Latin trap / Spanglish hooks needing crisp staccato or chop-friendly open vowels.",
        avoid_when="Formal written Spanish prose ballads.",
    ),
    _e(
        "lex-spn-palante", "pa'lante", "Forward, onward, keep pushing ahead despite setbacks (colloquial contraction of 'para adelante').",
        mtype="idiomatic", lang="spanglish", region="transregional", reg="colloquial_contemporary",
        sem="hustle_and_momentum", uctx="spanglish_hook_switch", affects=("defiance", "warmth", "understatement"),
        primary=("spanglish", "latin_trap", "mexican_spanish"), compat=("corridos_tumbados", "hip_hop"), clash=("uk_drill", "extreme_metal"),
        alts=("pa lante", "seguimos pa'lante"), p_src="spanish_orthographic_phonology", phones="/pa.'lan.te/", syl=3, stress="0-1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_E", perf_rhyme="-ante", assonant="A-E",
        slant="Prosodic contraction compresses 6 dictionary syllables ('pa-ra-a-de-lan-te') into 3 tight musical beats ('pa-LAN-te')!",
        usage="Natural spoken Spanish/Spanglish contraction preserving authentic musical cadence.",
        collocs=("siempre pa'lante", "mirando pa'lante", "firme y pa'lante"),
        culture="Pan-Hispanic spoken contraction (not caricatured eye-dialect).",
        ambiguity="3 syllables with stress on '-LAN-'; A-E assonance links with 'calle / jale / tarde'.",
        dated="classic_enduring",
        vcues=("conversational_pocket", "sustained_open_vowel"), bpm=(85, 140),
        notation="Standard single apostrophe 'pa'lante' guides 3-syllable vocal synthesis.",
        xrefs=("lex-lat-calle", "lex-mx-jale"),
        evidence="Lipski (2008) & pan-Hispanic spoken prosodic contraction.",
        use_when="Spanglish or Latin urban resilience hooks where 6-syllable 'para adelante' would drag the meter.",
        avoid_when="Expanding mechanically to 'para adelante' inside a tight 3-beat pocket.",
    ),
    _e(
        "lex-lat-corillo", "corillo", "Tight-knit crew, inner circle, or group of friends in Puerto Rican / Caribbean urban Spanish.",
        mtype="idiomatic", lang="es-caribbean", region="caribbean-urban", reg="regional_vernacular",
        sem="crew_and_loyalty", uctx="latin_trap_verse_or_hook", affects=("camaraderie", "loyalty"),
        primary=("latin_trap", "spanglish"), compat=("hip_hop",), clash=("corridos", "narcocorridos", "country", "uk_drill"),
        alts=("el corillo",), p_src="spanish_orthographic_phonology", phones="/ko.'ɾi.ʝo/", syl=3, stress="0-1-0",
        nucleus="I_ES", coda="OPEN_VOWEL_O", perf_rhyme="-iʝo", assonant="I-O",
        usage="Caribbean urban collective noun (regional counterpart to Mexican 'plebada/compas' and UK 'mandem').",
        collocs=("activo con el corillo", "leal al corillo"),
        culture="Puerto Rican reggaetón and Latin trap vernacular.",
        ambiguity="REGIONAL BOUNDARY: Marks Caribbean/PR Spanish; do NOT mix into Sinaloan corridos alongside 'plebe/troca' unless writing a deliberate Mexico-PR collab.",
        vcues=("conversational_pocket", "melodic_autotune_glide"), bpm=(88, 140),
        xrefs=("lex-mx-compa", "lex-uk-mandem", "lex-atl-twin"),
        evidence="Puerto Rican urban Spanish lexicography (Lipski 2008).",
        use_when="Caribbean Latin trap or East-Coast/PR Spanglish verses.",
        avoid_when="Northern Mexican corridos where 'compas / plebada' is the authentic regional form.",
    ),
    _e(
        "lex-lat-jangueo", "jangueo", "Night out, social gathering, or street hangout (Caribbean/Spanglish adaptation of English 'hang out').",
        mtype="idiomatic", lang="spanglish", region="caribbean-urban", reg="colloquial_contemporary",
        sem="street_and_place", uctx="latin_trap_verse_or_hook", affects=("celebratory", "nocturnal"),
        primary=("latin_trap", "spanglish"), compat=(), clash=("corridos", "country", "americana", "extreme_metal"),
        alts=("janguear", "de jangueo"), p_src="spanish_orthographic_phonology", phones="/xaŋ.'ɡe.o/", syl=3, stress="0-1-0",
        nucleus="E_ES", coda="OPEN_VOWEL_O", perf_rhyme="-eo", assonant="E-O",
        slant="Hiatus /e.o/ keeps 3 distinct syllables (jan-GUE-o), rhyming with 'deseo / veo / trofeo'.",
        usage="Spanglish noun/verb integrated into Spanish morphology.",
        collocs=("noche de jangueo", "salimos de jangueo"),
        culture="Established Puerto Rican & US-Latino bilingual morphological borrowing.",
        ambiguity="Absent from English CMUdict; distinct Caribbean/US-Latino urban register.",
        vcues=("melodic_autotune_glide", "conversational_pocket"), bpm=(90, 132),
        evidence="Lipski (2008) Varieties of Spanish in the United States.",
        use_when="Upbeat or nocturnal Caribbean Latin trap / Spanglish scenes.",
        avoid_when="Formal Spanish ballads or rural Mexican corridos.",
    ),
    _e(
        "lex-lat-frontear", "frontear", "Posture arrogantly, flex, or challenge someone publicly (Spanglish/Latin trap verb from 'front').",
        mtype="idiomatic", lang="spanglish", region="caribbean-urban", reg="colloquial_contemporary",
        sem="truth_and_credibility", uctx="latin_trap_verse_or_hook", affects=("defiance", "understatement", "sarcasm"),
        primary=("latin_trap", "spanglish"), compat=("battle_rap",), clash=("americana", "country", "extreme_metal"),
        alts=("fronteando", "sin frontear"), p_src="spanish_orthographic_phonology", phones="/fɾon.te.'aɾ/", syl=3, stress="0-0-1",
        nucleus="A_ES", coda="R_TAP_ES", perf_rhyme="-ear", assonant="A",
        usage="Intransitive verb often negated ('sin frontear' = without needing to brag).",
        collocs=("trabajando sin frontear", "quieren frontear"),
        culture="Bilingual hip-hop/Latin trap verbal adaptation.",
        ambiguity="Aguda stress on final syllable (-AR).",
        vcues=("conversational_pocket", "staccato_attack"), bpm=(88, 145),
        evidence="Caribbean & US-Latino urban bilingual lexicon.",
        use_when="Latin trap / Spanglish understatement contrasting quiet work with loud posturing.",
        avoid_when="Traditional acoustic folk.",
    ),
    _e(
        "lex-lat-calle", "calle", "Street, lived pavement reality, or neighborhood proving ground.",
        mtype="dual_literal_and_idiomatic", lang="es-mx", region="transregional", reg="colloquial_contemporary",
        sem="street_and_place", uctx="spanglish_hook_switch", affects=("understatement", "loyalty"),
        primary=("mexican_spanish", "latin_trap", "spanglish", "corridos_tumbados"), compat=("corridos", "hip_hop"), clash=(),
        alts=("en la calle", "la calle"), p_src="spanish_orthographic_phonology", phones="/'ka.ʝe/", syl=2, stress="1-0",
        nucleus="A_ES", coda="OPEN_VOWEL_E", cmu_override=True, perf_rhyme="-aʝe", assonant="A-E",
        slant="OVERRIDE CMUdict: CMUdict anglicizes 'calle' to K AE1 L or K AA1 Y EY0; authentic Spanish /'ka.ʝe/ is 2 syllables in the A-E assonant family ('jale / tarde / baile / nadie')!",
        usage="Concrete spatial noun and bilingual code-switch anchor.",
        collocs=("luces de la calle", "frío en la calle", "escuela de la calle"),
        culture="Pan-Hispanic urban and regional songwriting staple.",
        ambiguity="CMUdict anglicized false-friend warning.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("sustained_open_vowel", "conversational_pocket"), bpm=(80, 145),
        xrefs=("lex-mx-jale", "lex-spn-palante"),
        evidence="Pan-Hispanic lexicon; Spanish yeísmo phonology.",
        use_when="Spanish or Spanglish clause-boundary switches pairing English /aɪ/ or Spanish A-E assonance.",
        avoid_when="Using anglicized /kæl/ pronunciation.",
    ),
    # --- EXTREME METAL ---
    _e(
        "lex-mtl-undertow", "undertow", "Submerged pulling current, inescapable physical drag, or hidden downward force.",
        mtype="dual_literal_and_idiomatic", lang="en", region="transregional", reg="poetic_visceral",
        sem="aggression_and_fracture", uctx="visceral_verse_or_chorus", affects=("visceral", "introspective", "aggression"),
        primary=("extreme_metal",), compat=("americana", "country", "hip_hop"), clash=(),
        alts=(), p_src="cmudict_general_american", phones="AH1 N D ER0 T OW2", syl=3, stress="1-0-2",
        nucleus="AH", coda="OPEN_OW", perf_rhyme="-AH-N-D-ER-T-OW", assonant="AH-ER-OW",
        slant="Low-mid /ʌ/ primary stress + open back rounded /oʊ/ ending avoids shrill high-front /i:/ ceiling on female and male harsh screams!",
        usage="Concrete physical-force noun superior to abstract 'sadness' or 'darkness' in heavy music.",
        collocs=("dragged beneath the undertow", "iron undertow", "caught inside the undertow"),
        culture="Modern metalcore, deathcore, and alt-metal physical-pressure imagery.",
        ambiguity="Unambiguous concrete hydro-force metaphor.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("harsh_scream_attack", "sustained_open_vowel"), bpm=(110, 195),
        xrefs=("tech-lexicon-extreme-metal-visceral-affordance",),
        evidence="CMUdict AH1 N D ER0 T OW2; extreme-metal vocal-affordance vowel analysis (non-/i:/ open back coda).",
        use_when="Sustained harsh-scream or clean-chorus line endings needing open low/back resonance rather than pinched /i:/.",
        avoid_when="Stacking 5 water clichés ('drowning / ocean / waves / undertow') in one stanza.",
    ),
    _e(
        "lex-mtl-splinter", "splinter", "Fracture violently into sharp fragments; concrete material failure under pressure.",
        mtype="dual_literal_and_idiomatic", lang="en", region="transregional", reg="poetic_visceral",
        sem="aggression_and_fracture", uctx="visceral_verse_or_chorus", affects=("aggression", "visceral", "percussive"),
        primary=("extreme_metal",), compat=("battle_rap", "americana"), clash=(),
        alts=("splintered", "splinters"), p_src="cmudict_general_american", phones="S P L IH1 N T ER0", syl=2, stress="1-0",
        nucleus="IH", coda="R", perf_rhyme="-IH-N-T-ER", assonant="IH-ER",
        slant="Crisp /spl/ + /nt/ consonant attack locks aggressively to fast double-kick and palm-muted guitar transients.",
        usage="Active physical verb or tactile noun.",
        collocs=("splinter at the weld", "bone and timber splinter", "splintered frame"),
        culture="Visceral physical-destruction lexicon characteristic of thrash, deathcore, and metalcore.",
        ambiguity="Verb or countable noun.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("harsh_scream_attack", "staccato_attack"), bpm=(120, 210),
        xrefs=("tech-lexicon-extreme-metal-visceral-affordance",),
        evidence="CMUdict S P L IH1 N T ER0; plosive-cluster attack affordance.",
        use_when="Percussive extreme-metal verses where consonant transients drive rhythmic aggression.",
        avoid_when="Soft legato neo-soul melismas requiring smooth consonant-free glides.",
    ),
    _e(
        "lex-mtl-sever", "sever", "Cut cleanly and irreversibly through a bond, nerve, or structural tie.",
        mtype="literal", lang="en", region="transregional", reg="poetic_visceral",
        sem="aggression_and_fracture", uctx="metal_breakdown_callout", affects=("aggression", "defiance", "visceral"),
        primary=("extreme_metal",), compat=("battle_rap", "hip_hop"), clash=(),
        alts=("severed",), p_src="cmudict_general_american", phones="S EH1 V ER0", syl=2, stress="1-0",
        nucleus="EH", coda="R", perf_rhyme="-EH-V-ER", assonant="EH-ER",
        slant="Mid-open /ɛ/ stressed nucleus avoids high-front /i:/ screech on harsh vocal sustains and rhymes cleanly with 'never / tether / pressure'.",
        usage="High-impact transitive imperative or participial adjective.",
        collocs=("sever the tether", "sever every wire", "severed at the root"),
        culture="Core extreme-metal decisive-action verb.",
        ambiguity="Unambiguous transitive action verb.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("harsh_scream_attack", "downbeat_slam"), bpm=(105, 195),
        evidence="CMUdict S EH1 V ER0; non-/i:/ harsh-vocal vowel-nucleus compatibility.",
        use_when="Compact emphatic breakdown callouts and harsh-vocal declarations.",
        avoid_when="Light conversational pop.",
    ),
    _e(
        "lex-mtl-blegh", "blegh", "Percussive guttural harsh-vocal breakdown exclamation locking to a downbeat cymbal/chug slam.",
        mtype="idiomatic", lang="en", region="transregional", reg="subcultural_high_risk",
        sem="vocal_exclamation_and_ad_lib", uctx="metal_breakdown_callout", affects=("aggression", "visceral", "cautionary"),
        primary=("extreme_metal",), compat=(), clash=("country", "americana", "corridos", "atlanta_southern_trap", "uk_drill"),
        alts=("BLEGH!",), p_src="regional_phonological_override", phones="B L EH1 G", syl=1, stress="1",
        nucleus="EH", coda="G", perf_rhyme="-EH-G", assonant="EH",
        slant="Mid-front /ɛ/ + velar /g/ guttural release; absent from CMUdict.",
        usage="Standalone 1-syllable performed pre-breakdown vocal callout (never a conversational prose word).",
        collocs=("BLEGH!", "(BLEGH!)"),
        culture="Metalcore/deathcore breakdown callout popularized across 2010s–2020s heavy music (also self-aware genre trope if overused).",
        ambiguity="Absent from CMUdict; TTS may read literally if not paired with explicit harsh-scream vocal cue.",
        dated="dated_overused_caution", tier="dated_or_cliche_caution",
        vcues=("harsh_scream_attack", "downbeat_slam", "parenthetical_ad_lib"), bpm=(110, 185),
        notation="Use standalone 'BLEGH!' or '(BLEGH!)' immediately before a half-time breakdown drop.",
        ev_status="attributed_inference",
        evidence="Modern metalcore/deathcore performance convention.",
        conf="conditional",
        use_when="At most once at a half-time metalcore/deathcore breakdown entry when creator wants classic metalcore punctuation.",
        avoid_when="Serious progressive/atmospheric metal or thrash where 'blegh' reads as a meme trope.",
    ),
    _e(
        "lex-mtl-chug", "palm-muted chugs", "Low-string percussive damped guitar attacks locked to kick subdivisions (production descriptor, not sung lyric).",
        mtype="literal", lang="en", region="transregional", reg="meta_production_cue",
        sem="instrumentation_and_groove", uctx="style_or_arrangement_only", affects=("aggression", "percussive"),
        primary=("extreme_metal",), compat=(), clash=("country", "corridos", "atlanta_southern_trap"),
        alts=("chugs", "blastbeat", "tremolo-picked", "tritone"), p_src="regional_phonological_override", phones="P AA1 L M M Y UW1 T AH0 D CH AH1 G Z", syl=4, stress="1-1-0-1",
        nucleus="AH", coda="GZ", perf_rhyme="-AH-G-Z", assonant="AH",
        usage="STRICTLY a Style or [Arrangement: ...] cue; do NOT place production jargon inside sung Lyrics.",
        collocs=("syncopated palm-muted low-string chugs", "double-kick locked to guitar chugs", "dissonant tritone stabs"),
        culture="Metal guitar practitioner vocabulary specifying positive rhythmic role so breakdowns do not drift into 80s shred solos.",
        ambiguity="Putting 'blastbeat' or 'palm-muted chugs' in unweighted lyric lines causes Suno to sing production notes aloud!",
        tier="meta_production_not_sung",
        vcues=("unsung_instrument_cue",), bpm=(100, 220),
        notation="Place strictly inside Style or [Arrangement: syncopated palm-muted low-string chugs].",
        xrefs=("tech-arr-30sec-instrumental-breakdown-firewall",),
        evidence="Metal Sonic DNA Playbook 4.2 & breakdown positive-role audit.",
        use_when="Style 'players/pulse' fields and [Arrangement: ...] square-bracket section headers.",
        avoid_when="Inside sung lyric stanzas.",
    ),
    # --- COUNTRY, AMERICANA & TRANSREGIONAL INTROSPECTIVE METAPHORS ---
    _e(
        "lex-cty-turnrow", "turnrow", "Unpaved strip at the edge of a planted field where tractors turn and farm hands park.",
        mtype="literal", lang="en", region="us-rural-heartland-appalachia", reg="working_class_concrete",
        sem="street_and_place", uctx="americana_scene_anchor", affects=("understatement", "introspective", "warmth"),
        primary=("americana", "country"), compat=(), clash=("uk_drill", "grime", "latin_trap", "extreme_metal"),
        alts=("turn-row",), p_src="regional_phonological_override", phones="T ER1 N R OW2", syl=2, stress="1-2",
        nucleus="ER", coda="OPEN_OW", perf_rhyme="-ER-N-R-OW", assonant="ER-OW",
        slant="Absent from CMUdict/word_rank; open /oʊ/ second syllable sustains warmly on baritone/pedal-steel turnarounds.",
        usage="Earned rural spatial anchor replacing overused generic 'dirt road'.",
        collocs=("parked along the turnrow", "dust off the turnrow", "edge of the turnrow"),
        culture="Authentic Southern/Midwestern agricultural geography.",
        ambiguity="Compound absent from CMUdict (split 'turn' + 'row' to verify phoneme components).",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("sustained_open_vowel", "conversational_pocket"), bpm=(68, 118),
        evidence="Dictionary of American Regional English (DARE) agricultural compound.",
        use_when="Americana and narrative country scenes needing specific lived geography instead of bro-country clichés.",
        avoid_when="Urban apartment narratives.",
    ),
    _e(
        "lex-cty-blacktop", "blacktop", "Asphalt two-lane highway or sun-baked county road.",
        mtype="literal", lang="en", region="us-rural-heartland-appalachia", reg="working_class_concrete",
        sem="vehicle_and_travel", uctx="americana_scene_anchor", affects=("introspective", "understatement"),
        primary=("country", "americana"), compat=("hip_hop", "extreme_metal"), clash=("grime",),
        alts=("two-lane blacktop",), p_src="cmudict_general_american", phones="B L AE1 K T AA2 P", syl=2, stress="1-2",
        nucleus="AE", coda="P", perf_rhyme="-AE-K-T-AA-P", assonant="AE-AA",
        slant="Present in CMUdict but filtered OUT of top-50k 1950s book rankings — restored by musical lexicon!",
        usage="Concrete tactile road noun carrying heat, distance, and working travel.",
        collocs=("heat off the blacktop", "two-lane blacktop", "wet blacktop"),
        culture="Classic American highway/heartland songwriting diction.",
        ambiguity="Spondaic/trochaic compound (BLACK-top).",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("conversational_pocket",), bpm=(70, 128),
        evidence="CMUdict B L AE1 K T AA2 P (restored from lyric_word_rank omission).",
        use_when="Concrete road/travel verses in Americana, country, or Southern rock.",
        avoid_when="Stacking redundant road synonyms in one line.",
    ),
    _e(
        "lex-cty-holler", "holler", "Narrow wooded mountain valley or creek settlement in Appalachian/Southern English (distinct from verb 'to shout').",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-rural-heartland-appalachia", reg="regional_vernacular",
        sem="street_and_place", uctx="americana_scene_anchor", affects=("warmth", "loyalty", "introspective"),
        primary=("americana", "country"), compat=(), clash=("uk_drill", "grime", "latin_trap"),
        alts=("up the holler",), p_src="cmudict_general_american", phones="HH AA1 L ER0", syl=2, stress="1-0",
        nucleus="AA", coda="R", perf_rhyme="-AA-L-ER", assonant="AA-ER",
        slant="Rhymes with 'collar / dollar / caller' for working-class blue-collar couplets.",
        usage="Spatial noun ('down in the holler') or colloquial verb ('holler my name').",
        collocs=("frost in the holler", "creek through the holler", "blue-collar holler"),
        culture="Appalachian and Ozark regional topographic variant of 'hollow'.",
        ambiguity="Dual noun ('valley') and verb ('shout') senses in Southern/Appalachian English.",
        dated="classic_enduring",
        vcues=("sustained_open_vowel", "conversational_pocket"), bpm=(66, 120),
        evidence="CMUdict HH AA1 L ER0; Dictionary of American Regional English (DARE).",
        use_when="Appalachian/Americana geographic grounding or blue-collar rhyme pairs.",
        avoid_when="Non-Appalachian urban settings (unless verb sense 'call out' is intended).",
    ),
    _e(
        "lex-cty-county-line", "county line", "Jurisdictional boundary marker symbolizing departure, jurisdiction limits, or point of no return.",
        mtype="dual_literal_and_idiomatic", lang="en", region="us-rural-heartland-appalachia", reg="working_class_concrete",
        sem="vehicle_and_travel", uctx="americana_scene_anchor", affects=("introspective", "defiance", "nocturnal"),
        primary=("country", "americana"), compat=("atlanta_southern_trap",), clash=("uk_drill", "grime"),
        alts=("state line", "milepost"), p_src="regional_phonological_override", phones="K AW1 N T IY0 L AY1 N", syl=3, stress="1-0-1",
        nucleus="AY", coda="N", perf_rhyme="-AY-N", assonant="AW-IY-AY",
        slant="Open diphthong /aɪ/ + nasal /n/ sustains cleanly on acoustic/baritone phrase endings (and monophthongizes smoothly in Southern singing).",
        usage="Multi-word compound boundary anchor absent from single-word CMUdict.",
        collocs=("past the county line", "sign at the county line", "taillights at the county line"),
        culture="Enduring American narrative ballad spatial marker.",
        ambiguity="3 syllables with primary phrase stress on final 'LINE'.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("sustained_open_vowel", "breathy_hook"), bpm=(68, 124),
        evidence="Multi-word CMUdict composition (K AW1 N T IY0 + L AY1 N).",
        use_when="Narrative country/Americana chorus turns and scene exits.",
        avoid_when="Repeating in every verse without concrete action.",
    ),
    _e(
        "lex-gen-rearview", "rearview", "Concrete automotive mirror used as an introspective metaphor for outgrowing past regret, betrayal, or old versions of oneself.",
        mtype="dual_literal_and_idiomatic", lang="en", region="transregional", reg="poetic_visceral",
        sem="nocturnal_and_introspective", uctx="introspective_hook_or_verse", affects=("introspective", "nocturnal", "understatement"),
        primary=("hip_hop", "country", "americana", "atlanta_southern_trap"), compat=("spanglish", "latin_trap"), clash=(),
        alts=("in the rearview", "rearview glass"), p_src="regional_phonological_override", phones="R IH1 R V Y UW2", syl=2, stress="1-2",
        nucleus="IH", coda="OPEN_UW", perf_rhyme="-V-Y-UW", assonant="IH-UW",
        slant="Rounded back /uː/ release supports intimate breathy hooks and nocturnal melodic sustains.",
        usage="Compact introspective metaphor anchoring emotional distance in a physical object.",
        collocs=("shrinking in the rearview", "smoke in the rearview", "left the noise in the rearview"),
        culture="Cross-genre road-reflection metaphor across hip-hop, R&B, country, and Americana.",
        ambiguity="2 syllables ('REAR-view'); compound absent from top-50k book list.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("breathy_hook", "sustained_open_vowel", "melodic_autotune_glide"), bpm=(70, 140),
        xrefs=("lex-mx-madrugada", "lex-cty-blacktop"),
        evidence="CMUdict component lookup (R IH1 R + V Y UW1); cross-genre lyric imagery.",
        use_when="Introspective hooks, nocturnal drive verses, and breathy melodic transitions.",
        avoid_when="Cliché phrasing ('objects in mirror are closer') unless deliberately twisted.",
    ),
    _e(
        "lex-gen-static", "static", "Radio/electrical hiss used metaphorically for unresolved emotional friction, mental noise, or interpersonal tension.",
        mtype="dual_literal_and_idiomatic", lang="en", region="transregional", reg="poetic_visceral",
        sem="nocturnal_and_introspective", uctx="introspective_hook_or_verse", affects=("introspective", "nocturnal", "percussive"),
        primary=("hip_hop", "extreme_metal", "americana"), compat=("atlanta_southern_trap", "uk_drill"), clash=(),
        alts=("white static", "dead static"), p_src="cmudict_general_american", phones="S T AE1 T IH0 K", syl=2, stress="1-0",
        nucleus="AE", coda="K", perf_rhyme="-AE-T-IH-K", assonant="AE-IH",
        slant="Crisp /st/ onset and /t/-/k/ stops make 'static' compatible with both breathy nocturnal hooks and staccato vocal-chop edits.",
        usage="Dual introspective metaphor (emotional noise) and hip-hop interpersonal conflict noun ('want static').",
        collocs=("static on the line", "cut through the static", "zero static"),
        culture="Bridges introspective nocturnal lyricism with classic hip-hop 'conflict/friction' slang.",
        ambiguity="Dual sense: acoustic/emotional interference vs hip-hop 'beef/conflict'.",
        dated="classic_enduring", tier="genre_concrete_diction",
        vcues=("breathy_hook", "staccato_chop_compatible", "staccato_attack"), bpm=(75, 160),
        evidence="CMUdict S T AE1 T IH0 K; hip-hop & modern rock polysemy.",
        use_when="Introspective breathy hooks about disconnection OR staccato rhythmic chop motifs.",
        avoid_when="Ambiguous sentences where 'unchanging' (adjective) clashes with 'radio noise' (noun).",
    ),
    _e(
        "lex-cty-tailgate", "tailgate", "Pickup truck rear gate; overused bro-country checklist prop when stacked with beer/dirt-road tropes.",
        mtype="literal", lang="en", region="us-general", reg="cliche_or_dated_caution",
        sem="vehicle_and_travel", uctx="cautionary_negative_control", affects=("cautionary",),
        primary=("country",), compat=("americana",), clash=("extreme_metal", "uk_drill"),
        alts=(), p_src="cmudict_general_american", phones="T EY1 L G EY2 T", syl=2, stress="1-2",
        nucleus="EY", coda="T", perf_rhyme="-EY-T", assonant="EY-EY",
        usage="Acceptable as a single functional work-truck detail ('tools on the tailgate'); cliché defect when stacked with 'cold beer + dirt road + blue jeans'.",
        collocs=("rusted tailgate", "toolbox on the tailgate"),
        culture="Commercial radio bro-country trope cluster diagnostic.",
        ambiguity="Noun (truck gate / stadium party) or verb (follow too closely in traffic).",
        dated="dated_overused_caution", tier="dated_or_cliche_caution",
        vcues=("conversational_pocket",), bpm=(80, 125),
        evidence="CMUdict T EY1 L G EY2 T; Playbook 4.4 Blueprint C1 cliché audit.",
        use_when="Only as one specific earned work detail without cliché prop-stacking.",
        avoid_when="Stacking alongside 'dirt road', 'cold beer', or 'blue jeans' checklist props.",
    ),
    # --- NEGATIVE CONTROL: JUVENILE / VIRAL MEME SLANG ---
    _e(
        "lex-caut-rizz-meme", "rizz", "Viral short-form social-media slang for flirtatious charm (clipped from 'charisma'); jarring and juvenile in mature or high-stakes songwriting.",
        mtype="idiomatic", lang="en", region="us-general", reg="juvenile_meme_caution",
        sem="juvenile_meme_caution", uctx="cautionary_negative_control", affects=("cautionary", "humor"),
        primary=("hip_hop",), compat=(), clash=("extreme_metal", "country", "americana", "corridos", "narcocorridos", "corridos_tumbados", "uk_drill", "grime"),
        alts=("skibidi", "rizzler", "gyatt"), p_src="regional_phonological_override", phones="R IH1 Z", syl=1, stress="1",
        nucleus="IH", coda="Z", perf_rhyme="-IH-Z", assonant="IH",
        usage="Negative-control registry marker preventing viral TikTok/Gen-Alpha meme tokens from polluting mature, somber, or serious genre lyrics.",
        collocs=("unspoken rizz",),
        culture="2023+ internet streamer/meme slang; breaks tonal immersion in serious songwriting.",
        ambiguity="CRITICAL REGISTER MISMATCH in somber, mature, grief, romantic-ballad, or gritty regional contexts.",
        dated="dated_overused_caution", tier="dated_or_cliche_caution",
        vcues=("conversational_pocket",), bpm=None,
        evidence="Contemporary internet-slang register boundary audit (SWE-152 negative control).",
        use_when="ONLY when a user explicitly asks for tongue-in-cheek internet-meme parody.",
        avoid_when="ALL mature, somber, introspective, romantic, traditional, or serious genre songwriting.",
    ),
)


@lru_cache(maxsize=1)
def load_musical_lexicon():
    """Return the validated, immutable musical lexicon dataset."""
    entries = [validate_lexicon_entry(raw) for raw in _RAW_LEXICON_ENTRIES]
    seen_ids = set()
    for item in entries:
        if item["id"] in seen_ids:
            raise MusicalLexiconError(f"Duplicate lexicon ID: {item['id']}")
        seen_ids.add(item["id"])
    # Verify internal lex-* cross_references exist
    for item in entries:
        for xr in item["cross_references"]:
            if xr.startswith("lex-") and xr not in seen_ids:
                raise MusicalLexiconError(f"{item['id']} references unknown lexicon entry {xr!r}")
    covered = {g for item in entries for g in item["genre_associations"]["primary"] + item["genre_associations"]["compatible"]}
    missing_traditions = set(SUPPORTED_TRADITIONS) - covered
    if missing_traditions:
        raise MusicalLexiconError(f"Lexicon missing required traditions: {sorted(missing_traditions)}")
    return {
        "schema": LEXICON_SCHEMA,
        "version": LEXICON_VERSION,
        "entry_count": len(entries),
        "covered_traditions": list(SUPPORTED_TRADITIONS),
        "entries": entries,
    }


def _entry_facet_bag(item):
    parts = [
        item["normalized_term"],
        item["meaning"].casefold(),
        item["meaning_type"],
        item["language"],
        item["region"],
        item["register"],
        item["semantic_category"],
        item["usage_context"],
        item["idiomatic_usage"].casefold(),
        item["cultural_context"].casefold(),
        item["pronunciation"]["phones_or_ipa"].casefold(),
        item["pronunciation"]["stressed_vowel_nucleus"].casefold(),
        item["rhyme"]["perfect_family"].casefold(),
        item["rhyme"]["assonant_vowel_family"].casefold(),
        " ".join(item["affect_and_style_tags"]),
        " ".join(item["genre_associations"]["primary"]),
        " ".join(item["genre_associations"]["compatible"]),
        " ".join(item["alternative_forms"]).casefold(),
        " ".join(item["collocations"]).casefold(),
        " ".join(item["performance_associations"]["vocal_effect_cues"]),
    ]
    return " ".join(parts)


def lookup_lexicon(
    query="",
    *,
    genre=None,
    region=None,
    language=None,
    register=None,
    semantic_category=None,
    usage_context=None,
    affect=None,
    vocal_effect=None,
    phonetic_key=None,
    mature_context=False,
    include_cautionary=True,
    include_meta_cues=False,
):
    """Search the musical lexicon by term, semantic intent, vocal effect, affect, multilingual facet, or phonetic/IPA key."""
    dataset = load_musical_lexicon()
    q_norm = _normalize_term(query) if isinstance(query, str) else ""
    q_tokens = [t.casefold() for t in QUERY_TOKEN_RE.findall(q_norm) if len(t) >= 2]
    inferred_mature = bool(mature_context) or any(t in MATURE_QUERY_SIGNALS for t in q_tokens)

    g_norm = _normalize_term(genre).replace(" ", "_").replace("-", "_") if isinstance(genre, str) and genre.strip() else None
    reg_norm = region.strip().casefold() if isinstance(region, str) and region.strip() else None
    lang_norm = language.strip().casefold() if isinstance(language, str) and language.strip() else None
    register_norm = register.strip().casefold() if isinstance(register, str) and register.strip() else None
    sem_norm = _normalize_term(semantic_category).replace(" ", "_") if isinstance(semantic_category, str) and semantic_category.strip() else None
    uctx_norm = _normalize_term(usage_context).replace(" ", "_") if isinstance(usage_context, str) and usage_context.strip() else None
    aff_norm = _normalize_term(affect).replace(" ", "_") if isinstance(affect, str) and affect.strip() else None
    veff_norm = _normalize_term(vocal_effect).replace(" ", "_") if isinstance(vocal_effect, str) and vocal_effect.strip() else None
    phon_norm = phonetic_key.strip().casefold() if isinstance(phonetic_key, str) and phonetic_key.strip() else None

    results = []
    for item in dataset["entries"]:
        if inferred_mature and item["register"] in ("juvenile_meme_caution", "cliche_or_dated_caution"):
            continue
        if inferred_mature and item["authenticity_tier"] == "dated_or_cliche_caution":
            continue
        if not include_cautionary and item["authenticity_tier"] == "dated_or_cliche_caution":
            continue
        if not include_meta_cues and item["authenticity_tier"] == "meta_production_not_sung":
            if not q_norm or q_norm != item["normalized_term"]:
                continue
        if g_norm:
            g_all = set(item["genre_associations"]["primary"]) | set(item["genre_associations"]["compatible"])
            if g_norm not in g_all:
                continue
        if reg_norm and item["region"] != reg_norm and item["region"] != "transregional":
            continue
        if lang_norm and item["language"] != lang_norm and not (lang_norm == "spanglish" and item["language"].startswith("es")):
            continue
        if register_norm and item["register"] != register_norm:
            continue
        if sem_norm and item["semantic_category"] != sem_norm:
            continue
        if uctx_norm and item["usage_context"] != uctx_norm:
            continue
        if aff_norm and aff_norm not in item["affect_and_style_tags"]:
            continue
        if veff_norm and not any(veff_norm in vc for vc in item["performance_associations"]["vocal_effect_cues"]):
            continue
        if phon_norm:
            p_blob = (
                f"{item['pronunciation']['phones_or_ipa']} "
                f"{item['pronunciation']['stressed_vowel_nucleus']} "
                f"{item['rhyme']['perfect_family']} "
                f"{item['rhyme']['assonant_vowel_family']}"
            ).casefold()
            if phon_norm not in p_blob:
                continue

        score = 0
        if not q_norm:
            score = 5 if (g_norm and g_norm in item["genre_associations"]["primary"]) else 2
        else:
            alt_norms = {_normalize_term(a) for a in item["alternative_forms"]}
            if q_norm == item["normalized_term"]:
                score = 30
            elif q_norm in alt_norms:
                score = 24
            elif q_norm in item["normalized_term"] or any(q_norm in a for a in alt_norms):
                score = 15
            elif q_norm in item["meaning"].casefold() or any(q_norm in c.casefold() for c in item["collocations"]):
                score = 12
            else:
                # Multi-facet semantic intent / vocal effect / multilingual query scoring
                bag = _entry_facet_bag(item)
                matched_intent_groups = 0
                intent_points = 0
                for tok in q_tokens:
                    if tok in ("for", "the", "and", "with", "in", "of", "to"):
                        continue
                    expansions = (tok,) + INTENT_SYNONYMS.get(tok, ())
                    best_pts = 0
                    for ex in expansions:
                        if ex in item["genre_associations"]["primary"] or ex == item["semantic_category"] or ex == item["usage_context"]:
                            best_pts = max(best_pts, 5)
                        elif ex in item["affect_and_style_tags"] or ex in item["performance_associations"]["vocal_effect_cues"]:
                            best_pts = max(best_pts, 4)
                        elif ex == item["language"] or ex == item["region"] or ex == item["meaning_type"]:
                            best_pts = max(best_pts, 4)
                        elif ex in item["genre_associations"]["compatible"]:
                            best_pts = max(best_pts, 3)
                        elif ex in bag:
                            best_pts = max(best_pts, 2)
                    if best_pts > 0:
                        if tok in item["meaning"].casefold() or any(tok in c.casefold() for c in item["collocations"]):
                            best_pts += 2
                        intent_points += best_pts
                        matched_intent_groups += 1
                if matched_intent_groups >= 2 or (len(q_tokens) == 1 and intent_points > 0):
                    score = intent_points
                    if item["register"] == "juvenile_meme_caution" and "meme" not in q_tokens and "juvenile" not in q_tokens and "rizz" not in q_tokens:
                        score = 0
                    elif item["authenticity_tier"] == "dated_or_cliche_caution":
                        score = max(0, score - 6)

        if score > 0:
            results.append((score, item["id"], deepcopy(item)))

    results.sort(key=lambda x: (-x[0], x[1]))
    return [item for _, _, item in results]


def suggest_contextual_vocabulary_and_rhymes(
    target_word="",
    *,
    genre=None,
    region=None,
    language=None,
    mature_context=False,
    avoid_high_front_ee=False,
    limit=12,
):
    """Suggest context-appropriate rhymes and genre/regional vocabulary without forcing slang.

    Combines BSD-licensed CMUdict pronunciations with the structured musical lexicon,
    restoring legitimate musical vocabulary omitted from 1950s book rankings, supporting
    Spanish rima asonante, and optionally filtering high-front /i:/ ('IY') harsh-vocal endings.
    """
    if type(limit) is not int or not (1 <= limit <= 30):
        raise ValueError("limit must be 1..30")
    dataset = load_musical_lexicon()
    cmu_entries, cmu_rhyme_idx, cmu_ranks = cmudict_lexicon()

    w_clean = _normalize_term(target_word) if isinstance(target_word, str) else ""
    g_norm = _normalize_term(genre).replace(" ", "_").replace("-", "_") if isinstance(genre, str) and genre.strip() else None

    lex_by_term = {item["normalized_term"]: item for item in dataset["entries"]}
    target_lex = lex_by_term.get(w_clean)

    target_cmu_keys = set()
    target_assonant = None
    target_syls = set()

    if target_lex and target_lex["pronunciation"]["cmudict_anglicized_override"]:
        target_assonant = target_lex["rhyme"]["assonant_vowel_family"]
        target_syls = {target_lex["pronunciation"]["syllables"]}
    elif w_clean:
        variants = cmu_entries.get(norm_en_word(w_clean), [])
        for ph in variants:
            rk = rhyme_key(ph)
            if rk:
                target_cmu_keys.add(rk)
            target_syls.add(syllables(ph))
        if target_lex:
            target_assonant = target_lex["rhyme"]["assonant_vowel_family"]
            target_syls.add(target_lex["pronunciation"]["syllables"])
        elif not variants and re.search(r"[aeiouáéíóúü]", w_clean):
            vgroups = [
                v.translate(str.maketrans("áéíóúü", "aeiouu")).upper()
                for v in re.findall(r"[aeiouáéíóúü]+", w_clean)
            ]
            if vgroups:
                target_assonant = "-".join(vgroups[-2:])

    rhyme_suggestions = []
    seen_words = {w_clean}

    # 1. Check musical lexicon entries first (includes compounds & Spanish assonance omitted from CMUdict!)
    for item in dataset["entries"]:
        if item["normalized_term"] in seen_words:
            continue
        if item["authenticity_tier"] in ("meta_production_not_sung", "dated_or_cliche_caution"):
            continue
        if item["register"] == "juvenile_meme_caution":
            continue
        if g_norm and g_norm in item["genre_associations"]["clashing"]:
            continue
        if avoid_high_front_ee and item["pronunciation"]["stressed_vowel_nucleus"] in ("IY", "I_ES"):
            continue

        matched_kind = None
        last_tok = norm_en_word(item["normalized_term"].split()[-1])
        item_cmu = cmu_entries.get(last_tok, []) if not item["pronunciation"]["cmudict_anglicized_override"] else []
        if target_cmu_keys and any(rhyme_key(p) in target_cmu_keys for p in item_cmu):
            matched_kind = "perfect_lexicon_rhyme"
        elif target_assonant and item["rhyme"]["assonant_vowel_family"] == target_assonant:
            matched_kind = "assonant_or_regional_rhyme"

        if matched_kind:
            seen_words.add(item["normalized_term"])
            rhyme_suggestions.append({
                "term": item["term"],
                "syllables": item["pronunciation"]["syllables"],
                "match_type": matched_kind,
                "source": "musical_lexicon",
                "register": item["register"],
                "region": item["region"],
                "collocation_example": item["collocations"][0],
                "note": item["rhyme"]["regional_slant_note"],
            })

    # 2. Supplement with CMUdict rhymes (filtering out /i:/ IY nucleus and juvenile/eye-dialect tokens)
    if target_cmu_keys and len(rhyme_suggestions) < limit:
        candidates = set().union(*(cmu_rhyme_idx[k] for k in target_cmu_keys))
        candidates -= seen_words
        ranked_cmu = [
            w for w in candidates
            if w in cmu_ranks and w not in FORCED_EYE_DIALECT_TOKENS and w not in JUVENILE_MEME_TOKENS
        ]

        def _cmu_rank(w):
            same_syl = any(syllables(p) in target_syls for p in cmu_entries[w] if rhyme_key(p) in target_cmu_keys)
            in_lex = w in lex_by_term
            return (not in_lex, not same_syl, cmu_ranks[w], w)

        for w in sorted(ranked_cmu, key=_cmu_rank):
            if len(rhyme_suggestions) >= limit:
                break
            w_variants = [p for p in cmu_entries[w] if rhyme_key(p) in target_cmu_keys]
            if avoid_high_front_ee and any(any(ph.startswith("IY") for ph in p) for p in w_variants):
                continue
            ns = sorted({syllables(p) for p in w_variants})
            rhyme_suggestions.append({
                "term": w,
                "syllables": ns[0] if ns else 1,
                "match_type": "cmudict_perfect_rhyme",
                "source": "cmudict_general_american",
                "register": "general_english",
                "region": "general",
                "collocation_example": None,
                "note": "General American dictionary pronunciation; regional vowel realization may vary.",
            })

    # 3. Context-appropriate optional genre/regional vocabulary (never forced)
    contextual_vocab = lookup_lexicon(
        "",
        genre=g_norm,
        region=region,
        language=language,
        mature_context=mature_context,
        include_cautionary=False,
        include_meta_cues=False,
    )[:6]

    return {
        "target_word": target_word,
        "target_lexicon_entry": deepcopy(target_lex),
        "avoid_high_front_ee_applied": bool(avoid_high_front_ee),
        "rhyme_suggestions": rhyme_suggestions[:limit],
        "optional_contextual_vocabulary": [
            {
                "id": x["id"],
                "term": x["term"],
                "meaning": x["meaning"],
                "meaning_type": x["meaning_type"],
                "semantic_category": x["semantic_category"],
                "usage_context": x["usage_context"],
                "language": x["language"],
                "region": x["region"],
                "register": x["register"],
                "syllables": x["pronunciation"]["syllables"],
                "collocations": x["collocations"][:2],
                "vocal_effect_cues": x["performance_associations"]["vocal_effect_cues"],
                "use_when": x["applicability_boundaries"]["use_when"],
            }
            for x in contextual_vocab
        ],
        "policy_note": "Suggestions are strictly opt-in creative options; standard unmarked vocabulary is always valid.",
    }


def check_lyric_language_authenticity(
    lyrics,
    *,
    target_genre=None,
    target_region=None,
    target_language=None,
    mature_context=False,
    harsh_female_ee_check=False,
):
    """Evaluate draft lyrics for forced dialect, cross-region collisions, slang stuffing,
    juvenile/mature register clashes, consonant-cluster hook friction, sung production jargon,
    and optional harsh-vocal /i:/ line endings.

    Never penalizes a song for using zero slang words.
    """
    dataset = load_musical_lexicon()
    cmu_entries, _, _ = cmudict_lexicon()
    g_norm = _normalize_term(target_genre).replace(" ", "_").replace("-", "_") if isinstance(target_genre, str) and target_genre.strip() else None

    findings = []
    matched_entries = []
    if not isinstance(lyrics, str) or not lyrics.strip():
        return {
            "forced_slang_required": False,
            "matched_lexicon_terms": [],
            "detected_regions": [],
            "ambiguity_and_phonology_notes": [],
            "findings": [],
            "summary_status": "clean",
        }

    performed_lines = [
        ln.strip() for ln in lyrics.splitlines()
        if ln.strip() and not BRACKET_LINE_RE.fullmatch(ln)
    ]
    full_low = "\n".join(performed_lines).casefold().replace("’", "'")
    all_tokens = [t.casefold().replace("’", "'") for ln in performed_lines for t in WORD_SCAN_RE.findall(ln)]

    # 1. Forced eye-dialect caricature detection
    eye_dialect_hits = sorted({t for t in all_tokens if t in FORCED_EYE_DIALECT_TOKENS})
    if len(eye_dialect_hits) >= 2:
        findings.append({
            "code": "forced_eye_dialect_caricature",
            "severity": "warning",
            "terms": eye_dialect_hits,
            "message": (
                f"Detected artificial phonetic eye-dialect respellings ({', '.join(eye_dialect_hits)}). "
                "Prefer natural regional syntax, stress, and standard contractions (-in', ain't, pa'lante) over caricatured spelling that degrades vocal TTS intelligibility."
            ),
        })

    # 2. Juvenile meme-slang register mismatch check
    meme_hits = sorted({t for t in all_tokens if t in JUVENILE_MEME_TOKENS})
    if meme_hits and (mature_context or g_norm in ("americana", "country", "corridos", "corridos_tumbados", "extreme_metal")):
        findings.append({
            "code": "unsuitable_juvenile_meme_register",
            "severity": "warning",
            "terms": meme_hits,
            "message": (
                f"Viral meme slang ({', '.join(meme_hits)}) clashes sharply with a mature, somber, or serious {g_norm or 'songwriting'} register."
            ),
        })

    # 3. Scan lexicon matches (including multi-word phrases and alternative forms)
    regions_seen = set()
    slang_lines_overloaded = []
    meta_cue_leaks = []
    ambiguity_notes = []
    high_risk_register_hits = []
    legacy_hits = []

    for item in dataset["entries"]:
        forms = [item["normalized_term"]] + [_normalize_term(a) for a in item["alternative_forms"]]
        hit_form = None
        for f in forms:
            if not f:
                continue
            if re.search(r"(?<![\w'])" + re.escape(f) + r"(?![\w'])", full_low):
                hit_form = f
                break
        if not hit_form:
            continue

        matched_entries.append({
            "id": item["id"],
            "term": item["term"],
            "matched_form": hit_form,
            "region": item["region"],
            "language": item["language"],
            "register": item["register"],
            "semantic_category": item["semantic_category"],
            "usage_context": item["usage_context"],
            "authenticity_tier": item["authenticity_tier"],
            "evidence_status": item["evidence_status"],
        })
        if item["region"] not in ("transregional", "us-general"):
            regions_seen.add(item["region"])

        if item["authenticity_tier"] == "meta_production_not_sung":
            meta_cue_leaks.append(item["term"])
        if item["datedness"] == "legacy":
            legacy_hits.append(item["term"])
        if item["register"] == "subcultural_high_risk":
            high_risk_register_hits.append((item["term"], item["ambiguity"]))
        if "TRAP" in item["ambiguity"] or "CRITICAL" in item["ambiguity"] or "OVERRIDE" in item["ambiguity"]:
            ambiguity_notes.append({"term": item["term"], "note": item["ambiguity"]})

        if g_norm and g_norm in item["genre_associations"]["clashing"]:
            if item["normalized_term"] == "pagan" and g_norm == "extreme_metal":
                ambiguity_notes.append({
                    "term": "pagan",
                    "note": "In extreme metal, 'pagan' carries its pre-Christian folkloric/mythic sense rather than the UK MLE 'backstabber' slang sense.",
                })
            else:
                findings.append({
                    "code": "genre_lexicon_clash",
                    "severity": "warning",
                    "terms": [item["term"]],
                    "message": (
                        f"Term '{item['term']}' ({item['region']} / {', '.join(item['genre_associations']['primary'])}) "
                        f"clashes with target genre '{g_norm}'. Keep only if writing an intentional cross-genre hybrid."
                    ),
                })

    if meta_cue_leaks:
        findings.append({
            "code": "meta_production_term_in_sung_lyrics",
            "severity": "warning",
            "terms": meta_cue_leaks,
            "message": (
                f"Production/instrument descriptors ({', '.join(meta_cue_leaks)}) appear inside sung lyric lines; "
                "move unsung sonic descriptors to Style or [Arrangement: ...] square brackets."
            ),
        })

    if legacy_hits:
        findings.append({
            "code": "legacy_era_slang_advisory",
            "severity": "advisory",
            "terms": legacy_hits,
            "message": (
                f"Historical legacy slang ({', '.join(legacy_hits)}) marks a 1990s throwback era; verify period framing is intentional."
            ),
        })

    # 4. Cross-regional dialect collision (e.g., UK London MLE + US Atlanta/Rural OR Sinaloan + Caribbean)
    incompatible_region_pairs = (
        ("uk-london-mle", "us-south-atlanta"),
        ("uk-london-mle", "us-rural-heartland-appalachia"),
        ("uk-london-mle", "mx-norte-sinaloa"),
        ("mx-norte-sinaloa", "caribbean-urban"),
    )
    for r_a, r_b in incompatible_region_pairs:
        if r_a in regions_seen and r_b in regions_seen:
            findings.append({
                "code": "cross_regional_slang_collision",
                "severity": "warning",
                "terms": sorted([m["term"] for m in matched_entries if m["region"] in (r_a, r_b)]),
                "message": (
                    f"Lyrics mix distinct regional vernaculars ({r_a} and {r_b}) in the same voice. "
                    "Separate speakers explicitly in a multi-regional feature/cypher or unify the narrator's regional voice."
                ),
            })

    if target_region and regions_seen:
        tr = target_region.strip().casefold()
        mismatched_reg = sorted(r for r in regions_seen if r != tr)
        if mismatched_reg:
            findings.append({
                "code": "target_region_mismatch",
                "severity": "warning",
                "terms": [m["term"] for m in matched_entries if m["region"] in mismatched_reg],
                "message": f"Detected regional terms from {mismatched_reg} while target region is '{tr}'.",
            })

    # 5. Per-line slang stuffing check (>2 vernacular slang headwords in one short line)
    vernacular_forms = [
        item["normalized_term"]
        for item in dataset["entries"]
        if item["register"] in ("colloquial_contemporary", "regional_vernacular", "subcultural_high_risk", "juvenile_meme_caution")
    ]
    for idx, ln in enumerate(performed_lines, 1):
        ln_low = ln.casefold().replace("’", "'")
        hits_in_line = [
            vf for vf in vernacular_forms
            if re.search(r"(?<![\w'])" + re.escape(vf) + r"(?![\w'])", ln_low)
        ]
        if len(hits_in_line) >= 3:
            slang_lines_overloaded.append((idx, hits_in_line))
    if slang_lines_overloaded:
        findings.append({
            "code": "slang_stuffing_overload",
            "severity": "warning",
            "terms": slang_lines_overloaded[0][1],
            "message": (
                f"Line {slang_lines_overloaded[0][0]} packs {len(slang_lines_overloaded[0][1])} slang terms "
                f"({', '.join(slang_lines_overloaded[0][1])}) into a single bar. Idiomatic writing uses regional vocabulary sparingly in natural collocations."
            ),
        })

    # 6. Bro-country cliché cluster check
    bro_hits = sorted(p for p in BRO_COUNTRY_CLICHE_PROPS if p in full_low)
    if len(bro_hits) >= 2:
        findings.append({
            "code": "cliche_prop_cluster",
            "severity": "warning",
            "terms": bro_hits,
            "message": (
                f"Stacked stock checklist props ({', '.join(bro_hits)}). Replace generic props with one specific lived room, tool, or action."
            ),
        })

    # 7. High-risk subcultural register advisory
    for term_name, amb_note in high_risk_register_hits:
        findings.append({
            "code": "high_risk_subcultural_register",
            "severity": "advisory",
            "terms": [term_name],
            "message": amb_note,
        })

    # 8. Spanish / Latin hook consonant-cluster transition check ('-l tr-' / '-p al tr-' tongue-twister friction)
    if g_norm in ("latin_trap", "spanglish", "mexican_spanish", "corridos_tumbados", "corridos") or target_language in ("es-mx", "es-caribbean", "spanglish"):
        cluster_matches = re.findall(r"\b\w*[lrp]\s+(?:tr|pr|cr|fr|pl|cl)\w*\b", full_low)
        if len(cluster_matches) >= 2:
            findings.append({
                "code": "consonant_cluster_hook_friction_advisory",
                "severity": "advisory",
                "terms": cluster_matches[:4],
                "message": (
                    f"Dense cross-word liquid/stop consonant transitions ({', '.join(cluster_matches[:3])}) can trip fast Spanish/Spanglish vocal pocket "
                    "(e.g., 'del trap al trono'); compare smoother open-vowel transitions or clipped vocables where rhythmic bounce is primary."
                ),
            })

    # 9. Optional targeted vocalist-conditioned /i:/ ('IY') harsh-vocal line-ending check (Audit A2/A5)
    ee_ending_words = []
    if harsh_female_ee_check:
        for ln in performed_lines:
            toks = WORD_SCAN_RE.findall(ln)
            if not toks:
                continue
            last_w = norm_en_word(toks[-1])
            variants = cmu_entries.get(last_w, [])
            if variants:
                phones = variants[0]
                vowel_phones = [re.sub(r"\d$", "", p) for p in phones if p[-1:].isdigit()]
                if vowel_phones and vowel_phones[-1] == "IY":
                    ee_ending_words.append(toks[-1])
        if ee_ending_words:
            findings.append({
                "code": "harsh_vocal_high_front_ee_nucleus_advisory",
                "severity": "advisory",
                "terms": ee_ending_words[:6],
                "message": (
                    f"Line-final high-front /i:/ vowel nucleus detected ({', '.join(ee_ending_words[:4])}). "
                    "Conditional vocalist note (not a universal ban): in some female harsh-scream voices, sustained line-final /i:/ "
                    "(even with a trailing consonant like 'speak' or 'breathe') can pull pitch shrill; compare meaning-matched mid/back-vowel alternatives if harshness thins out."
                ),
            })

    has_warning = any(f["severity"] == "warning" for f in findings)
    return {
        "forced_slang_required": False,
        "matched_lexicon_terms": matched_entries,
        "detected_regions": sorted(regions_seen),
        "ambiguity_and_phonology_notes": ambiguity_notes,
        "findings": findings,
        "summary_status": "warnings_present" if has_warning else ("advisories_present" if findings else "clean"),
    }
