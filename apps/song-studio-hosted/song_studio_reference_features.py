"""Aggregate structural, prosodic, lexical, phonological, and vocal-affordance reference analysis.

Extracts strictly non-reconstructive scalar distributions from authorized
reference text/LRC data (reusing BSD-licensed CMUdict and the SWE-152 structured
musical lexicon) and maps creator reference goals onto reusable functional
techniques for original writing.

Never stores, echoes, hashes individual lines, or outputs reference words,
collocation strings, quotes, or reconstructable lyric sequences.
"""
from collections import Counter
import re
import statistics

from song_studio_genre_conditioning import detect_effects, detect_genres
from song_studio_lexicon import load_musical_lexicon
from song_studio_lyric_tools import lexicon, normalized as norm_word, rhyme_key, syllables

WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
BRACKET_HEADER_RE = re.compile(r"^\s*\[([^\[\]\r\n]+)\]\s*$")
STAMP_RE = re.compile(r"^\[(\d+):(\d{2})(?:\.(\d{1,3}))?\]")
PAREN_LINE_RE = re.compile(r"^\s*\([^()\r\n]+\)\s*$")
PAREN_ANY_RE = re.compile(r"\([^()\r\n]+\)")

ENGLISH_FUNCTION_WORDS = frozenset((
    "a", "an", "the", "and", "or", "but", "if", "so", "as", "at", "by", "for",
    "from", "in", "into", "of", "on", "onto", "to", "up", "with", "without",
    "is", "am", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "will", "would", "shall", "should", "can", "could", "may",
    "might", "must", "i", "me", "my", "mine", "we", "us", "our", "you", "your",
    "he", "him", "his", "she", "her", "it", "its", "they", "them", "their",
    "this", "that", "these", "those", "who", "whom", "which", "what", "where",
    "when", "why", "how", "not", "no", "than", "then", "there", "here",
))

PREPOSITIONS = frozenset((
    "in", "on", "at", "by", "from", "into", "onto", "under", "beneath", "across",
    "along", "through", "behind", "past", "beyond", "inside", "outside",
    "en", "por", "con", "sin", "bajo", "sobre", "entre", "desde", "hasta",
))

SUBORDINATE_MARKERS = frozenset((
    "when", "while", "because", "although", "though", "until", "unless", "before",
    "after", "since", "wherever", "if", "cuando", "aunque", "porque", "mientras", "hasta",
))

SPANISH_FUNCTION_AND_COMMON = frozenset((
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al",
    "en", "con", "por", "para", "sin", "sobre", "entre", "hasta", "desde",
    "que", "qué", "como", "cómo", "cuando", "donde", "pero", "mas", "sino",
    "porque", "si", "sí", "no", "ni", "y", "o", "u", "yo", "tú", "tu", "él",
    "ella", "nosotros", "ellos", "ellas", "mi", "mis", "su", "sus", "me", "te",
    "se", "nos", "lo", "le", "les", "es", "son", "fue", "era", "está", "están",
    "estoy", "hay", "todo", "nada", "siempre", "nunca", "vida", "noche", "calle",
    "corazón", "tiempo", "fuego", "sombra", "camino", "atrás", "seguimos", "baile",
))

SIMILE_MARKERS = frozenset(("like", "than", "como", "cual"))
CONTRAST_MARKERS = frozenset(("but", "yet", "still", "though", "although", "while", "never", "ain't", "pero", "aunque", "sin"))
IMPERATIVE_VERBS = frozenset((
    "cut", "tear", "break", "run", "hold", "keep", "let", "look", "listen",
    "burn", "stand", "drop", "watch", "take", "leave", "stop", "count", "sign",
    "sever", "splinter", "mira", "deja", "corre", "rompe", "corta", "sigue",
))

# Non-reconstructive semantic imagery domain lexicons (used ONLY for aggregate scalar proportions)
DOMAIN_PHYSICAL_FORCE = frozenset((
    "iron", "steel", "rust", "rusted", "weld", "splinter", "sever", "fracture", "shatter",
    "crush", "tear", "burn", "ash", "blade", "wire", "bone", "undertow", "hammer", "stone",
    "glass", "grind", "bleed", "crack", "hierro", "acero", "fuego", "puñal", "ceniza",
))
DOMAIN_SPATIAL_PLACE_ROAD = frozenset((
    "road", "highway", "blacktop", "turnrow", "holler", "county", "street", "boulevard",
    "corner", "block", "ends", "porch", "bridge", "train", "mile", "miles", "border",
    "calle", "sierra", "rancho", "troca", "camino", "esquina", "frontera",
))
DOMAIN_NOCTURNAL_TIME_WEATHER = frozenset((
    "midnight", "night", "dawn", "dusk", "shadow", "shadows", "rain", "frost", "storm",
    "smoke", "fog", "cold", "winter", "clock", "hour", "hours", "rearview", "static",
    "madrugada", "noche", "sombra", "frío", "lluvia", "humo",
))
DOMAIN_WORK_MONEY_MOMENTUM = frozenset((
    "work", "shift", "ledger", "nickel", "dollar", "dime", "rent", "bill", "billed",
    "ticket", "docket", "motion", "finesse", "plug", "grind", "clocked", "freight",
    "jale", "feria", "plata", "cuenta", "pa'lante",
))
DOMAIN_LOYALTY_BETRAYAL = frozenset((
    "twin", "mandem", "pagan", "pagans", "wasteman", "promise", "oath", "trust", "lie",
    "lies", "fake", "crown", "hypocrite", "compa", "corillo", "plebe", "envidia",
    "traición", "espalda",
))
DOMAIN_BODY_VOICE = frozenset((
    "breath", "breathe", "throat", "lung", "lungs", "tongue", "teeth", "pulse", "vein",
    "hands", "knuckle", "eyes", "voice", "scream", "whisper", "voz", "pecho", "sangre",
))
DOMAIN_ABSTRACT_MORALIZING = frozenset((
    "hypocrisy", "morality", "society", "dishonesty", "injustice", "righteousness",
    "corruption", "ideology", "humanity", "sincerity", "hipocresía", "sociedad",
))

VISCERAL_PHONETIC_CLUSTERS = re.compile(r"(?:kr|gr|tr|br|dr|str|sk|sp|st|ch|sh|thr|spl)", re.IGNORECASE)
CROSS_WORD_LIQUID_STOP_RE = re.compile(r"\b\w*[lrp]\s+(?:tr|pr|cr|fr|pl|cl)\w*\b", re.IGNORECASE)
VOWEL_GROUP_RE = re.compile(r"[aeiouáéíóúü]+", re.IGNORECASE)
SPANISH_CHAR_RE = re.compile(r"[áéíóúüñ¿¡]", re.IGNORECASE)

# Phonologically distinct vowel height/backness classes (resolves Audit A2)
ALL_VOWEL_PHONES = frozenset((
    "AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW",
))
LOW_MID_MONOPHTHONG_VOWELS = frozenset(("AA", "AE", "AH", "AO", "EH", "ER"))
DIPHTHONG_VOWELS = frozenset(("AW", "AY", "EY", "OW", "OY"))
HIGH_BACK_VOWELS = frozenset(("UW", "UH"))

# Consonant attack & coda manner classes
PLOSIVE_AFFRICATE_PHONES = frozenset(("P", "B", "T", "D", "K", "G", "CH", "JH"))
VOICELESS_STOP_AFFRICATE_PHONES = frozenset(("P", "T", "K", "CH"))
VOICED_STOP_AFFRICATE_PHONES = frozenset(("B", "D", "G", "JH"))
SONORANT_NASAL_LIQUID_PHONES = frozenset(("M", "N", "NG", "L", "R", "W", "Y"))
FRICATIVE_PHONES = frozenset(("F", "V", "TH", "DH", "S", "Z", "SH", "ZH", "HH"))


def _is_spanish_exclusive_token(w):
    low = w.casefold()
    if SPANISH_CHAR_RE.search(low):
        return True
    ambiguous_homographs = {"sin", "me", "no", "si", "mi", "tu", "al", "lo", "la", "el", "un", "de", "en", "con", "son"}
    if low in ambiguous_homographs:
        return False
    return low in SPANISH_FUNCTION_AND_COMMON


def _is_spanish_token(w):
    low = w.casefold()
    return low in SPANISH_FUNCTION_AND_COMMON or bool(SPANISH_CHAR_RE.search(low))


def _classify_vowel_nucleus(vphone):
    if vphone == "IY":
        return "high_front_iy"
    if vphone == "IH":
        return "high_front_lax_ih"
    if vphone in HIGH_BACK_VOWELS:
        return "high_back_uw_uh"
    if vphone in DIPHTHONG_VOWELS:
        return "diphthong"
    if vphone in LOW_MID_MONOPHTHONG_VOWELS:
        return "low_mid_monophthong"
    return "spanish_or_oov_open_vowel"


def _classify_coda(coda_bases):
    if not coda_bases:
        return "open_syllable_no_coda"
    if len(coda_bases) >= 2:
        return "fricative_or_consonant_cluster"
    c = coda_bases[0]
    if c in SONORANT_NASAL_LIQUID_PHONES:
        return "sonorant_nasal_or_liquid"
    if c in VOICELESS_STOP_AFFRICATE_PHONES:
        return "voiceless_stop_or_affricate"
    if c in VOICED_STOP_AFFRICATE_PHONES:
        return "voiced_stop_or_affricate"
    return "fricative_or_consonant_cluster"


def _estimate_word_prosody_detailed(word, entries, lex_by_term):
    """Estimate prosody, vowel nucleus, final coda, and lookup provenance for one word."""
    low = word.casefold().replace("’", "'")
    en_key = norm_word(word)
    is_en_func = low in ENGLISH_FUNCTION_WORDS
    lex_item = lex_by_term.get(low)

    # 1. Check SWE-152 musical lexicon override first (e.g., Spanish 'feria', 'calle', 'pa'lante', compounds)
    if lex_item and (lex_item["pronunciation"]["cmudict_anglicized_override"] or en_key not in entries):
        syl = lex_item["pronunciation"]["syllables"]
        lex_stresses = sum(1 for s in lex_item["pronunciation"]["stress_pattern"].split("-") if s == "1")
        stresses = max(1, lex_stresses)
        metrical_stress = 0 if is_en_func and syl == 1 else stresses
        nuc_raw = lex_item["pronunciation"]["stressed_vowel_nucleus"]
        nucleus_cls = _classify_vowel_nucleus(nuc_raw) if not nuc_raw.endswith("_ES") else "spanish_or_oov_open_vowel"
        coda_raw = lex_item["pronunciation"]["final_coda"]
        if "OPEN" in coda_raw:
            coda_cls = "open_syllable_no_coda"
        elif coda_raw in SONORANT_NASAL_LIQUID_PHONES or "TAP" in coda_raw:
            coda_cls = "sonorant_nasal_or_liquid"
        elif coda_raw in VOICELESS_STOP_AFFRICATE_PHONES:
            coda_cls = "voiceless_stop_or_affricate"
        elif coda_raw in VOICED_STOP_AFFRICATE_PHONES:
            coda_cls = "voiced_stop_or_affricate"
        else:
            coda_cls = "fricative_or_consonant_cluster"
        onset_plosive = bool(re.match(r"^(?:p|b|t|d|k|g|ch|qu|c[aou])", low))
        open_end = coda_cls == "open_syllable_no_coda"
        rk = ("ASSONANT",) + tuple(lex_item["rhyme"]["assonant_vowel_family"].lower().split("-"))
        return {
            "syllables": syl,
            "citation_stresses": stresses,
            "metrical_stresses": metrical_stress,
            "onset_plosive": onset_plosive,
            "open_syllable_end": open_end,
            "vowel_nucleus_class": nucleus_cls,
            "final_coda_class": coda_cls,
            "rhyme_key": rk,
            "in_dictionary": True,
            "lexicon_override": True,
            "homograph_ambiguous": False,
            "spanish_confidence": "high_lexicon_or_tilde" if lex_item["language"] != "en" else None,
        }

    # 2. Check CMUdict General American pronunciation
    variants = entries.get(en_key)
    if variants:
        phones = variants[0]
        syl = max(1, syllables(phones))
        stresses = sum(1 for p in phones if p[-1:] == "1")
        if stresses == 0 and syl >= 1 and not is_en_func:
            stresses = 1
        metrical_stress = 0 if (is_en_func and syl == 1) else max(1 if not is_en_func else 0, stresses)
        first_base = re.sub(r"\d$", "", phones[0]) if phones else ""
        onset_plosive = first_base in PLOSIVE_AFFRICATE_PHONES

        # Locate final syllabic vowel nucleus and trailing consonant coda
        last_vowel_idx = -1
        last_vowel_base = ""
        for idx_p, ph in enumerate(phones):
            base = re.sub(r"\d$", "", ph)
            if base in ALL_VOWEL_PHONES:
                last_vowel_idx = idx_p
                last_vowel_base = base
        coda_bases = [re.sub(r"\d$", "", ph) for ph in phones[last_vowel_idx + 1 :]] if last_vowel_idx >= 0 else []
        nucleus_cls = _classify_vowel_nucleus(last_vowel_base) if last_vowel_base else "low_mid_monophthong"
        coda_cls = _classify_coda(coda_bases)
        open_end = coda_cls == "open_syllable_no_coda"
        rk = rhyme_key(phones)
        # Distinct stress/phoneme variants indicate homograph ambiguity (e.g., lead, tear, live, wind)
        distinct_rkeys = {rhyme_key(v) for v in variants}
        return {
            "syllables": syl,
            "citation_stresses": stresses,
            "metrical_stresses": metrical_stress,
            "onset_plosive": onset_plosive,
            "open_syllable_end": open_end,
            "vowel_nucleus_class": nucleus_cls,
            "final_coda_class": coda_cls,
            "rhyme_key": rk,
            "in_dictionary": True,
            "lexicon_override": False,
            "homograph_ambiguous": len(distinct_rkeys) > 1,
            "spanish_confidence": None,
        }

    # 3. Multilingual / Spanish / OOV orthographic fallback (handles Spanish diphthongs & tilde stress)
    # Coalesce Spanish rising/falling diphthongs (ia, ie, io, ua, ue, uo, ai, ei, oi) unless broken by í/ú hiatus tilde
    norm_es = re.sub(r"[iu][aeiouáéó]|[aeiouáéó][iu]", "V", low)
    vgroups = re.findall(r"V|[aeiouáéíóúü]+", norm_es, flags=re.IGNORECASE)
    raw_vgroups = VOWEL_GROUP_RE.findall(low)
    syl = max(1, len(vgroups))
    is_func = is_en_func or (low in SPANISH_FUNCTION_AND_COMMON and syl == 1)
    stresses = 0 if is_func else 1
    onset_plosive = bool(re.match(r"^(?:p|b|t|d|k|g|ch|qu|c[aou])", low))
    open_end = bool(re.search(r"[aeiouáéíóúy]\Z", low))

    if open_end:
        coda_cls = "open_syllable_no_coda"
    elif re.search(r"(?:[mnñlr])\Z", low):
        coda_cls = "sonorant_nasal_or_liquid"
    elif re.search(r"(?:ch|[ptk])\Z", low):
        coda_cls = "voiceless_stop_or_affricate"
    elif re.search(r"[bdg]\Z", low):
        coda_cls = "voiced_stop_or_affricate"
    else:
        coda_cls = "fricative_or_consonant_cluster"

    last_vg = raw_vgroups[-1].translate(str.maketrans("áéíóúü", "aeiouu")) if raw_vgroups else "a"
    if last_vg == "i" and not _is_spanish_token(low):
        nucleus_cls = "high_front_iy"
    elif last_vg == "u" and not _is_spanish_token(low):
        nucleus_cls = "high_back_uw_uh"
    elif len(last_vg) >= 2:
        nucleus_cls = "diphthong"
    elif _is_spanish_token(low):
        nucleus_cls = "spanish_or_oov_open_vowel"
    else:
        nucleus_cls = "low_mid_monophthong"

    norm_vowels = [
        v.translate(str.maketrans("áéíóúü", "aeiouu"))
        for v in raw_vgroups[-2:]
    ]
    rk = ("ASSONANT",) + tuple(norm_vowels) if norm_vowels else None
    es_conf = (
        "high_lexicon_or_tilde"
        if SPANISH_CHAR_RE.search(low)
        else ("medium_orthographic_heuristic" if _is_spanish_token(low) else None)
    )
    return {
        "syllables": syl,
        "citation_stresses": stresses,
        "metrical_stresses": stresses,
        "onset_plosive": onset_plosive,
        "open_syllable_end": open_end,
        "vowel_nucleus_class": nucleus_cls,
        "final_coda_class": coda_cls,
        "rhyme_key": rk,
        "in_dictionary": False,
        "lexicon_override": False,
        "homograph_ambiguous": False,
        "spanish_confidence": es_conf,
    }


def _count_spanish_synalepha(tokens):
    """Count adjacent vowel merges across word boundaries when Spanish tokens are present."""
    if not any(_is_spanish_token(t) for t in tokens):
        return 0
    merges = 0
    for a, b in zip(tokens, tokens[1:]):
        if re.search(r"[aeiouáéíóúy]\Z", a.casefold()) and re.match(r"^(?:h?[aeiouáéíóú]|y\Z)", b.casefold()):
            merges += 1
    return merges


def _empty_profile(explicit_headers, audio_analyzed):
    zero_nuclei = {
        "high_front_iy": 0.0,
        "high_front_lax_ih": 0.0,
        "high_back_uw_uh": 0.0,
        "low_mid_monophthong": 0.0,
        "diphthong": 0.0,
        "spanish_or_oov_open_vowel": 0.0,
    }
    zero_codas = {
        "open_syllable_no_coda": 0.0,
        "sonorant_nasal_or_liquid": 0.0,
        "voiceless_stop_or_affricate": 0.0,
        "voiced_stop_or_affricate": 0.0,
        "fricative_or_consonant_cluster": 0.0,
    }
    return {
        "section_structure": {
            "explicit_section_count": explicit_headers,
            "section_count": 0,
            "lines_per_section_mean": 0.0,
            "hook_to_verse_compression_ratio": None,
            "section_label_evidence": "none",
        },
        "rhyme_architecture": {
            "end_rhyme_line_share": 0.0,
            "couplet_aabb_share": 0.0,
            "alternate_abab_share": 0.0,
            "internal_rhyme_line_share": 0.0,
            "assonant_internal_chain_line_share": 0.0,
            "multisyllabic_end_rhyme_share": 0.0,
            "unrhymed_spotlight_line_share": 0.0,
        },
        "prosody_syllables_and_stress": {
            "syllables_per_line_mean": 0.0,
            "syllables_per_line_median": 0.0,
            "syllables_per_line_stdev": 0.0,
            "primary_stresses_per_line_mean": 0.0,
            "content_word_metrical_stresses_per_line_mean": 0.0,
            "dictionary_coverage_rate": 0.0,
            "lexicon_override_hit_count": 0,
            "homograph_pronunciation_ambiguity_share": 0.0,
            "spanish_phonology_confidence": "not_applicable",
            "spanish_synalepha_merge_count": 0,
        },
        "phonology_nuclei_and_codas": {
            "line_final_vowel_nucleus_distribution": zero_nuclei,
            "line_final_coda_distribution": zero_codas,
            "low_mid_or_diphthong_ending_share": 0.0,
            "high_front_iy_ending_share": 0.0,
            "cross_word_liquid_stop_cluster_count": 0,
        },
        "lexical_composition": {
            "function_word_share": 0.0,
            "content_word_share": 0.0,
            "content_to_function_ratio": 0.0,
            "contraction_share": 0.0,
            "type_token_ratio": 0.0,
            "bilingual_code_switch_line_share": 0.0,
            "bilingual_song_detected": False,
        },
        "vocabulary_and_genre_distribution": {
            "characteristic_or_uncommon_word_share": 0.0,
            "polysyllabic_content_word_share": 0.0,
            "musical_lexicon_hit_rate": 0.0,
            "vernacular_register_hit_share": 0.0,
            "visceral_or_concrete_register_hit_share": 0.0,
        },
        "collocation_and_phrase_construction": {
            "adjacent_content_pair_rate": 0.0,
            "prepositional_scene_anchor_rate": 0.0,
            "idiomatic_multiword_collocation_count": 0,
            "hyphenated_or_apostrophe_token_share": 0.0,
        },
        "semantic_and_imagery_distribution": {
            "physical_force_and_fracture_share": 0.0,
            "spatial_place_and_road_share": 0.0,
            "nocturnal_time_and_weather_share": 0.0,
            "work_money_and_momentum_share": 0.0,
            "loyalty_crew_and_betrayal_share": 0.0,
            "body_voice_and_breath_share": 0.0,
            "abstract_moralizing_label_share": 0.0,
            "concrete_to_abstract_imagery_ratio": 0.0,
        },
        "register_collocation_and_figurative_patterns": {
            "register_profile": "empty",
            "adjacent_content_collocation_density": 0.0,
            "simile_marker_rate": 0.0,
            "contrast_turn_rate": 0.0,
            "antithesis_juxtaposition_line_share": 0.0,
            "imperative_opening_share": 0.0,
            "behavioral_implication_vs_didactic_score": 0.0,
        },
        "syntax_enjambment_and_phrase_boundaries": {
            "words_per_line_median": 0.0,
            "words_per_line_range": 0,
            "setup_to_payoff_contrast_profile": "empty",
            "subordinate_clause_line_share": 0.0,
            "interrogative_line_share": 0.0,
            "clause_closed_line_share": 0.0,
            "enjambed_open_line_share": 0.0,
            "anaphora_parallel_opening_share": 0.0,
            "repeated_line_share": 0.0,
            "deliberate_bounded_repetition_detected": False,
            "mean_breath_group_words": 0.0,
            "degenerate_single_token_warning": False,
        },
        "punchline_and_payoff_architecture": {
            "stanza_final_compression_ratio": None,
            "payoff_emphasis_line_share": 0.0,
        },
        "vocal_arrangement_and_affordances": {
            "parenthetical_response_line_share": 0.0,
            "inline_parenthetical_line_share": 0.0,
            "standalone_parenthetical_line_share": 0.0,
            "full_parenthetical_passage_detected": False,
            "uppercase_emphasis_word_share": 0.0,
            "open_vowel_line_ending_share": 0.0,
            "plosive_affricate_onset_share": 0.0,
            "dominant_vocal_affordance": "none",
        },
        "vocal_delivery_compatibility": {
            "evidence_basis": "text_phonemic_and_syntactic_affordance_only",
            "audio_aligned_performance_verified": bool(audio_analyzed),
            "profiles": {},
        },
        "line_to_bar_alignment": {
            "status": "unverified_from_text",
            "equate_line_with_bar": False,
            "rationale": "No performed lines present; written lines are never equated with musical bars without tempo and onset alignment.",
        },
        "measurement_boundaries": _measurement_boundaries(None, audio_analyzed),
    }


def extract_structural_reference_profile(
    plain_lyrics="",
    synced_lyrics="",
    *,
    bpm=None,
    time_signature="4/4",
    audio_analyzed=False,
):
    """Extract strictly non-reconstructive aggregate structural, phonological, and genre-language features."""
    if not isinstance(plain_lyrics, str):
        plain_lyrics = ""
    if not isinstance(synced_lyrics, str):
        synced_lyrics = ""

    entries, _, ranks = lexicon()
    mus_lex = load_musical_lexicon()
    lex_by_term = {}
    multiword_lex_forms = []
    for item in mus_lex["entries"]:
        if item["authenticity_tier"] == "meta_production_not_sung":
            continue
        lex_by_term[item["normalized_term"]] = item
        if " " in item["normalized_term"]:
            multiword_lex_forms.append((item["normalized_term"], item))
        for alt in item["alternative_forms"]:
            an = alt.strip().casefold().replace("’", "'")
            if " " in an:
                multiword_lex_forms.append((an, item))
            elif an not in lex_by_term:
                lex_by_term[an] = item

    raw_lines = plain_lyrics.splitlines()
    sections = []
    current_sec = []
    explicit_headers = 0

    for raw in raw_lines:
        stripped = raw.strip()
        if not stripped:
            if current_sec:
                sections.append(current_sec)
                current_sec = []
            continue
        m_hdr = BRACKET_HEADER_RE.match(stripped)
        if m_hdr and not STAMP_RE.match(stripped):
            explicit_headers += 1
            if current_sec:
                sections.append(current_sec)
                current_sec = []
            continue
        clean_line = STAMP_RE.sub("", stripped).strip()
        if clean_line:
            current_sec.append(clean_line)
    if current_sec:
        sections.append(current_sec)

    performed_lines = [ln for sec in sections for ln in sec]
    line_tokens = [WORD_RE.findall(ln) for ln in performed_lines]
    valid_pairs = [(ln, toks) for ln, toks in zip(performed_lines, line_tokens) if toks]

    if not valid_pairs:
        return _empty_profile(explicit_headers, audio_analyzed)

    lines_only = [p[0] for p in valid_pairs]
    tokens_by_line = [p[1] for p in valid_pairs]
    n_lines = len(lines_only)
    words_per_line = [len(toks) for toks in tokens_by_line]

    sec_lengths = [sum(1 for ln in sec if WORD_RE.findall(ln)) for sec in sections]
    sec_lengths = [n for n in sec_lengths if n > 0]
    hook_verse_ratio = (
        round(min(sec_lengths) / max(sec_lengths), 3)
        if len(sec_lengths) >= 2 and max(sec_lengths) > 0
        else None
    )

    line_syllables = []
    line_citation_stresses = []
    line_metrical_stresses = []
    end_rhyme_keys = []
    internal_rhyme_hits = 0
    assonant_internal_hits = 0
    synalepha_total = 0

    total_words = 0
    dict_covered_words = 0
    lexicon_override_hits = 0
    homograph_ambiguous_words = 0
    es_high_conf_tokens = 0
    es_med_conf_tokens = 0

    function_words = 0
    content_words = 0
    polysyllabic_content_words = 0
    uncommon_characteristic_words = 0
    contractions = 0
    hyphen_or_apostrophe_tokens = 0
    uppercase_words = 0
    plosive_onsets = 0
    open_syllable_endings = 0
    adjacent_content_pairs = 0
    prepositional_anchors = 0
    simile_hits = 0
    contrast_hits = 0
    antithesis_lines = 0
    subordinate_lines = 0
    interrogative_lines = 0
    imperative_openings = 0
    bilingual_lines = 0
    english_lines = 0
    spanish_lines = 0
    visceral_cluster_hits = 0
    cross_word_cluster_count = 0

    # Domain imagery counters
    dom_force = 0
    dom_place = 0
    dom_night = 0
    dom_work = 0
    dom_loyalty = 0
    dom_body = 0
    dom_abstract = 0

    # Lexicon register counters
    lex_single_hits = 0
    lex_vernacular_hits = 0
    lex_visceral_concrete_hits = 0

    # Line-final phonology counters
    final_nucleus_counts = Counter()
    final_coda_counts = Counter()

    clause_closed = 0
    breath_groups = []
    paren_lines = 0
    inline_paren_lines = 0
    standalone_paren_lines = 0
    consec_paren = 0
    max_consec_paren = 0
    payoff_emphasis_lines = 0

    lowered_all_words = []

    for ln, toks in valid_pairs:
        syn = _count_spanish_synalepha(toks)
        synalepha_total += syn
        cross_word_cluster_count += len(CROSS_WORD_LIQUID_STOP_RE.findall(ln))

        syl_sum = 0
        cit_stress_sum = 0
        met_stress_sum = 0
        line_rkeys = []
        line_nuclei = []
        content_flags = []
        low_toks = []
        has_en = False
        has_es = False
        line_has_contrast = False
        line_has_subordinate = False

        for idx, w in enumerate(toks):
            total_words += 1
            low = w.casefold().replace("’", "'")
            low_toks.append(low)
            lowered_all_words.append(low)
            if len(w) >= 2 and w.isupper() and any(ch.isalpha() for ch in w):
                uppercase_words += 1
            if "'" in low or low.endswith("in'"):
                contractions += 1
                hyphen_or_apostrophe_tokens += 1
            elif "-" in ln:
                pass

            is_es_strong = _is_spanish_exclusive_token(low)
            is_es_any = _is_spanish_token(low)
            if is_es_strong:
                has_es = True
            elif not is_es_any and (low in ENGLISH_FUNCTION_WORDS or norm_word(low) in entries):
                has_en = True
            elif is_es_any and norm_word(low) not in entries:
                has_es = True

            is_func = low in ENGLISH_FUNCTION_WORDS or (
                low in SPANISH_FUNCTION_AND_COMMON
                and len(low) <= 5
                and low not in ("vida", "noche", "calle", "fuego", "baile")
            )
            if is_func:
                function_words += 1
                content_flags.append(False)
            else:
                content_words += 1
                content_flags.append(True)

            if low in SIMILE_MARKERS:
                simile_hits += 1
            if low in CONTRAST_MARKERS:
                contrast_hits += 1
                line_has_contrast = True
            if low in SUBORDINATE_MARKERS:
                line_has_subordinate = True
            if idx == 0 and low in IMPERATIVE_VERBS:
                imperative_openings += 1
            if VISCERAL_PHONETIC_CLUSTERS.search(low):
                visceral_cluster_hits += 1

            # Domain imagery classification (non-reconstructive counts)
            if low in DOMAIN_PHYSICAL_FORCE:
                dom_force += 1
            if low in DOMAIN_SPATIAL_PLACE_ROAD:
                dom_place += 1
            if low in DOMAIN_NOCTURNAL_TIME_WEATHER:
                dom_night += 1
            if low in DOMAIN_WORK_MONEY_MOMENTUM:
                dom_work += 1
            if low in DOMAIN_LOYALTY_BETRAYAL:
                dom_loyalty += 1
            if low in DOMAIN_BODY_VOICE:
                dom_body += 1
            if low in DOMAIN_ABSTRACT_MORALIZING:
                dom_abstract += 1

            litem = lex_by_term.get(low)
            if litem:
                lex_single_hits += 1
                if litem["register"] in ("colloquial_contemporary", "regional_vernacular", "subcultural_high_risk", "battle_craft_vernacular"):
                    lex_vernacular_hits += 1
                elif litem["register"] in ("poetic_visceral", "working_class_concrete"):
                    lex_visceral_concrete_hits += 1

            pinfo = _estimate_word_prosody_detailed(w, entries, lex_by_term)
            syl = pinfo["syllables"]
            syl_sum += syl
            cit_stress_sum += pinfo["citation_stresses"]
            met_stress_sum += pinfo["metrical_stresses"]

            if not is_func:
                if syl >= 3:
                    polysyllabic_content_words += 1
                en_k = norm_word(w)
                if litem or en_k not in ranks or ranks.get(en_k, 99999) > 4500:
                    uncommon_characteristic_words += 1

            if pinfo["in_dictionary"]:
                dict_covered_words += 1
            if pinfo["lexicon_override"]:
                lexicon_override_hits += 1
            if pinfo["homograph_ambiguous"]:
                homograph_ambiguous_words += 1
            if pinfo["spanish_confidence"] == "high_lexicon_or_tilde":
                es_high_conf_tokens += 1
            elif pinfo["spanish_confidence"] == "medium_orthographic_heuristic":
                es_med_conf_tokens += 1

            if pinfo["onset_plosive"]:
                plosive_onsets += 1
            if pinfo["rhyme_key"]:
                line_rkeys.append(pinfo["rhyme_key"])
            if not is_func:
                line_nuclei.append(pinfo["vowel_nucleus_class"])

            if idx == len(toks) - 1:
                final_nucleus_counts[pinfo["vowel_nucleus_class"]] += 1
                final_coda_counts[pinfo["final_coda_class"]] += 1
                if pinfo["open_syllable_end"]:
                    open_syllable_endings += 1

        if "-" in ln:
            hyphen_or_apostrophe_tokens += ln.count("-")

        # Prepositional scene anchors (content + preposition + determiner/content)
        for idx_t in range(len(low_toks) - 2):
            if content_flags[idx_t] and low_toks[idx_t + 1] in PREPOSITIONS:
                prepositional_anchors += 1

        if line_has_contrast and sum(content_flags) >= 2:
            antithesis_lines += 1
        if line_has_subordinate:
            subordinate_lines += 1
        if "?" in ln or "¿" in ln:
            interrogative_lines += 1

        if has_en and has_es:
            bilingual_lines += 1
        if has_en:
            english_lines += 1
        if has_es:
            spanish_lines += 1

        adjacent_content_pairs += sum(1 for a, b in zip(content_flags, content_flags[1:]) if a and b)
        adj_syl = max(1, syl_sum - syn)
        line_syllables.append(adj_syl)
        line_citation_stresses.append(cit_stress_sum)
        line_metrical_stresses.append(met_stress_sum)
        end_rhyme_keys.append(line_rkeys[-1] if line_rkeys else None)

        if len(line_rkeys) >= 2 and len(set(line_rkeys)) < len(line_rkeys):
            internal_rhyme_hits += 1
        if len(line_nuclei) >= 3 and Counter(line_nuclei).most_common(1)[0][1] >= 2:
            assonant_internal_hits += 1

        if re.search(r"[.!?;:—–]\s*\)*\s*\Z", ln):
            clause_closed += 1
        clauses = [c for c in re.split(r"[,;:.!?—–]+", ln) if WORD_RE.findall(c)]
        for cl in clauses:
            breath_groups.append(len(WORD_RE.findall(cl)))

        has_paren = bool(PAREN_ANY_RE.search(ln))
        is_standalone_paren = bool(PAREN_LINE_RE.match(ln))
        if has_paren:
            paren_lines += 1
            if is_standalone_paren:
                standalone_paren_lines += 1
            else:
                inline_paren_lines += 1
        if is_standalone_paren:
            consec_paren += 1
            max_consec_paren = max(max_consec_paren, consec_paren)
        else:
            consec_paren = 0

        if "!" in ln or has_paren or any(len(w) >= 2 and w.isupper() for w in toks):
            payoff_emphasis_lines += 1

    # Count multiword idiomatic lexicon collocations (scalar count only!)
    joined_low = "\n".join(ln.casefold().replace("’", "'") for ln in lines_only)
    multiword_hit_count = 0
    for mw_form, mw_item in multiword_lex_forms:
        if re.search(r"(?<![\w'])" + re.escape(mw_form) + r"(?![\w'])", joined_low):
            multiword_hit_count += 1
            if mw_item["semantic_category"] == "betrayal_and_hypocrisy":
                dom_loyalty += 1

    # End-rhyme architecture within sliding local window (+/- 3 lines)
    end_rhymed_flags = [False] * n_lines
    couplet_hits = 0
    abab_hits = 0
    multisyllabic_hits = 0

    for i, rk in enumerate(end_rhyme_keys):
        if rk is None:
            continue
        matched_here = False
        for j in range(max(0, i - 3), min(n_lines, i + 4)):
            if i != j and end_rhyme_keys[j] == rk:
                matched_here = True
                break
        if matched_here:
            end_rhymed_flags[i] = True
            vowel_phones_in_rk = sum(1 for ph in rk if ph in ALL_VOWEL_PHONES or rk[0] == "ASSONANT")
            if vowel_phones_in_rk >= 2 or (rk[0] == "ASSONANT" and len(rk) >= 3):
                multisyllabic_hits += 1
        if i + 1 < n_lines and rk == end_rhyme_keys[i + 1]:
            couplet_hits += 1
        if i + 2 < n_lines and rk == end_rhyme_keys[i + 2]:
            abab_hits += 1

    norm_lines = [" ".join(w.casefold() for w in toks) for toks in tokens_by_line]
    line_freq = Counter(norm_lines)
    repeated_lines = sum(cnt for cnt in line_freq.values() if cnt > 1)
    first_words = [toks[0].casefold() for toks in tokens_by_line]
    anaphora_pairs = sum(1 for a, b in zip(first_words, first_words[1:]) if a == b)

    stanza_ratios = []
    cursor = 0
    for sec in sections:
        sec_valid = [ln for ln in sec if WORD_RE.findall(ln)]
        k = len(sec_valid)
        if k >= 3:
            sec_syls = line_syllables[cursor : cursor + k]
            setup_mean = statistics.mean(sec_syls[:-1])
            if setup_mean > 0:
                stanza_ratios.append(sec_syls[-1] / setup_mean)
        cursor += k

    word_counts = Counter(lowered_all_words)
    ttr = len(word_counts) / max(1, total_words)
    dom_share = (word_counts.most_common(1)[0][1] / total_words) if total_words else 0.0
    degenerate_repeat = bool(total_words >= 4 and dom_share >= 0.55)
    deliberate_bounded_repeat = bool(
        not degenerate_repeat
        and ttr >= 0.30
        and (repeated_lines >= 2 or anaphora_pairs >= 1)
    )

    plosive_rate = plosive_onsets / max(1, total_words)
    open_end_rate = open_syllable_endings / max(1, n_lines)
    contraction_rate = contractions / max(1, total_words)
    content_share = content_words / max(1, total_words)

    # Phonological nucleus & coda distributions
    nucleus_dist = {
        k: round(final_nucleus_counts[k] / n_lines, 3)
        for k in (
            "high_front_iy",
            "high_front_lax_ih",
            "high_back_uw_uh",
            "low_mid_monophthong",
            "diphthong",
            "spanish_or_oov_open_vowel",
        )
    }
    coda_dist = {
        k: round(final_coda_counts[k] / n_lines, 3)
        for k in (
            "open_syllable_no_coda",
            "sonorant_nasal_or_liquid",
            "voiceless_stop_or_affricate",
            "voiced_stop_or_affricate",
            "fricative_or_consonant_cluster",
        )
    }
    low_mid_or_diph_end_share = round(
        nucleus_dist["low_mid_monophthong"]
        + nucleus_dist["diphthong"]
        + nucleus_dist["spanish_or_oov_open_vowel"],
        3,
    )
    high_front_iy_end_share = nucleus_dist["high_front_iy"]

    # Spanish phonology confidence summary (Audit A2)
    if spanish_lines == 0 and es_high_conf_tokens == 0 and es_med_conf_tokens == 0:
        es_conf_status = "not_applicable"
    elif es_high_conf_tokens >= es_med_conf_tokens and es_high_conf_tokens > 0:
        es_conf_status = "high_lexicon_or_tilde"
    else:
        es_conf_status = "medium_orthographic_heuristic"

    # Flexible setup/payoff architecture classification (Audit A3: Shadow Moses vs Dear Diary)
    wpl_med = float(statistics.median(words_per_line))
    wpl_range = max(words_per_line) - min(words_per_line)
    mean_stanza_comp = statistics.mean(stanza_ratios) if stanza_ratios else None
    if (wpl_range >= 4 and max(words_per_line) >= 7 and min(words_per_line) <= 5) or (
        mean_stanza_comp is not None and mean_stanza_comp <= 0.78
    ):
        setup_payoff_profile = "extended_setup_compact_payoff"
    elif wpl_med <= 5.0 and max(words_per_line) <= 7:
        setup_payoff_profile = "uniform_compact_percussive"
    elif wpl_med >= 8.5:
        setup_payoff_profile = "sustained_narrative_clauses"
    else:
        setup_payoff_profile = "balanced_moderate"

    if contractions > 0 or bilingual_lines > 0:
        reg_profile = "colloquial_idiomatic"
    elif content_share >= 0.55 and (visceral_cluster_hits / max(1, total_words)) >= 0.18:
        reg_profile = "visceral_high_impact"
    elif statistics.mean(line_syllables) >= 10.5:
        reg_profile = "narrative_conversational"
    else:
        reg_profile = "concise_lyrical"

    if plosive_rate >= 0.34 and statistics.mean(line_syllables) <= 9.5:
        dom_affordance = "percussive_plosive_attack"
    elif open_end_rate >= 0.45 and contraction_rate >= 0.04:
        dom_affordance = "connected_elastic_pocket"
    elif low_mid_or_diph_end_share >= 0.55 and open_end_rate >= 0.40:
        dom_affordance = "sustained_open_vowel_melodic"
    else:
        dom_affordance = "balanced_conversational"

    concrete_sum = dom_force + dom_place + dom_night + dom_work + dom_body
    concrete_to_abstract = round(concrete_sum / max(1, dom_abstract), 2)
    # High concrete action/contrast without didactic moralizing labels yields high behavioral implication score
    implication_score = round(
        min(
            1.0,
            max(
                0.0,
                0.5
                + 0.25 * min(1.0, (concrete_sum + contrast_hits) / max(1, n_lines))
                - 0.45 * min(1.0, (dom_abstract * 2.0) / max(1, n_lines)),
            ),
        ),
        3,
    )

    vocal_compat = _compute_vocal_delivery_compatibility(
        setup_payoff_profile=setup_payoff_profile,
        wpl_med=wpl_med,
        plosive_rate=plosive_rate,
        open_end_rate=open_end_rate,
        low_mid_or_diph_end_share=low_mid_or_diph_end_share,
        high_front_iy_end_share=high_front_iy_end_share,
        contraction_rate=contraction_rate,
        internal_rhyme_rate=internal_rhyme_hits / n_lines,
        dom_force=dom_force,
        dom_place=dom_place,
        dom_abstract=dom_abstract,
        degenerate_repeat=degenerate_repeat,
        bilingual_detected=bool(english_lines > 0 and spanish_lines > 0) or spanish_lines > 0,
        cross_word_cluster_count=cross_word_cluster_count,
        audio_analyzed=audio_analyzed,
    )

    stamps = []
    for line in synced_lyrics.splitlines():
        m = STAMP_RE.match(line)
        if m and line[m.end():].strip():
            mm, ss, frac = m.groups()
            if int(ss) < 60:
                stamps.append(60 * int(mm) + int(ss) + float("0." + (frac or "0")))
    stamps = sorted(set(stamps))
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    lrc_summary = None
    if stamps:
        span_sec = max(0.0, stamps[-1] - stamps[0])
        lrc_summary = {
            "timed_nonempty_line_count": len(stamps),
            "median_line_onset_gap_seconds": round(statistics.median(gaps), 2) if gaps else None,
            "long_gap_count_over_8_seconds": sum(1 for g in gaps if g > 8.0),
            "estimated_words_per_second": round(total_words / span_sec, 2) if span_sec >= 2.0 else None,
        }

    bar_alignment = _evaluate_line_to_bar_alignment(
        bpm=bpm,
        time_signature=time_signature,
        median_gap=(statistics.median(gaps) if gaps else None),
    )

    return {
        "section_structure": {
            "explicit_section_count": explicit_headers,
            "section_count": len(sec_lengths),
            "lines_per_section_mean": round(statistics.mean(sec_lengths), 2) if sec_lengths else 0.0,
            "lines_per_section_min": min(sec_lengths) if sec_lengths else 0,
            "lines_per_section_max": max(sec_lengths) if sec_lengths else 0,
            "hook_to_verse_compression_ratio": hook_verse_ratio,
            "section_label_evidence": "explicit_brackets" if explicit_headers > 0 else "stanza_blank_line_inferred",
        },
        "rhyme_architecture": {
            "end_rhyme_line_share": round(sum(end_rhymed_flags) / n_lines, 3),
            "couplet_aabb_share": round(couplet_hits / max(1, n_lines - 1), 3),
            "alternate_abab_share": round(abab_hits / max(1, n_lines - 2), 3) if n_lines >= 3 else 0.0,
            "internal_rhyme_line_share": round(internal_rhyme_hits / n_lines, 3),
            "assonant_internal_chain_line_share": round(assonant_internal_hits / n_lines, 3),
            "multisyllabic_end_rhyme_share": round(multisyllabic_hits / n_lines, 3),
            "unrhymed_spotlight_line_share": round(1.0 - (sum(end_rhymed_flags) / n_lines), 3),
        },
        "prosody_syllables_and_stress": {
            "syllables_per_line_mean": round(statistics.mean(line_syllables), 2),
            "syllables_per_line_median": round(float(statistics.median(line_syllables)), 2),
            "syllables_per_line_stdev": round(statistics.pstdev(line_syllables), 2) if n_lines >= 2 else 0.0,
            "primary_stresses_per_line_mean": round(statistics.mean(line_citation_stresses), 2),
            "content_word_metrical_stresses_per_line_mean": round(statistics.mean(line_metrical_stresses), 2),
            "stress_to_syllable_ratio": round(sum(line_metrical_stresses) / max(1, sum(line_syllables)), 3),
            "dictionary_coverage_rate": round(dict_covered_words / max(1, total_words), 3),
            "lexicon_override_hit_count": lexicon_override_hits,
            "homograph_pronunciation_ambiguity_share": round(homograph_ambiguous_words / max(1, total_words), 3),
            "spanish_phonology_confidence": es_conf_status,
            "spanish_synalepha_merge_count": synalepha_total,
        },
        "phonology_nuclei_and_codas": {
            "line_final_vowel_nucleus_distribution": nucleus_dist,
            "line_final_coda_distribution": coda_dist,
            "low_mid_or_diphthong_ending_share": low_mid_or_diph_end_share,
            "high_front_iy_ending_share": high_front_iy_end_share,
            "cross_word_liquid_stop_cluster_count": cross_word_cluster_count,
        },
        "lexical_composition": {
            "function_word_share": round(function_words / max(1, total_words), 3),
            "content_word_share": round(content_share, 3),
            "content_to_function_ratio": round(content_words / max(1, function_words), 3),
            "contraction_share": round(contraction_rate, 3),
            "type_token_ratio": round(ttr, 3),
            "bilingual_code_switch_line_share": round(bilingual_lines / n_lines, 3),
            "bilingual_song_detected": bool(english_lines > 0 and spanish_lines > 0),
        },
        "vocabulary_and_genre_distribution": {
            "characteristic_or_uncommon_word_share": round(uncommon_characteristic_words / max(1, content_words), 3),
            "polysyllabic_content_word_share": round(polysyllabic_content_words / max(1, content_words), 3),
            "musical_lexicon_hit_rate": round((lex_single_hits + multiword_hit_count) / max(1, n_lines), 3),
            "vernacular_register_hit_share": round(lex_vernacular_hits / max(1, total_words), 3),
            "visceral_or_concrete_register_hit_share": round(lex_visceral_concrete_hits / max(1, total_words), 3),
        },
        "collocation_and_phrase_construction": {
            "adjacent_content_pair_rate": round(adjacent_content_pairs / max(1, total_words - n_lines), 3),
            "prepositional_scene_anchor_rate": round(prepositional_anchors / n_lines, 3),
            "idiomatic_multiword_collocation_count": multiword_hit_count,
            "hyphenated_or_apostrophe_token_share": round(hyphen_or_apostrophe_tokens / max(1, total_words), 3),
        },
        "semantic_and_imagery_distribution": {
            "physical_force_and_fracture_share": round(dom_force / max(1, content_words), 3),
            "spatial_place_and_road_share": round(dom_place / max(1, content_words), 3),
            "nocturnal_time_and_weather_share": round(dom_night / max(1, content_words), 3),
            "work_money_and_momentum_share": round(dom_work / max(1, content_words), 3),
            "loyalty_crew_and_betrayal_share": round(dom_loyalty / max(1, content_words), 3),
            "body_voice_and_breath_share": round(dom_body / max(1, content_words), 3),
            "abstract_moralizing_label_share": round(dom_abstract / max(1, content_words), 3),
            "concrete_to_abstract_imagery_ratio": concrete_to_abstract,
        },
        "register_collocation_and_figurative_patterns": {
            "register_profile": reg_profile,
            "adjacent_content_collocation_density": round(adjacent_content_pairs / max(1, total_words - n_lines), 3),
            "simile_marker_rate": round(simile_hits / n_lines, 3),
            "contrast_turn_rate": round(contrast_hits / n_lines, 3),
            "antithesis_juxtaposition_line_share": round(antithesis_lines / n_lines, 3),
            "imperative_opening_share": round(imperative_openings / n_lines, 3),
            "behavioral_implication_vs_didactic_score": implication_score,
        },
        "syntax_enjambment_and_phrase_boundaries": {
            "words_per_line_median": round(wpl_med, 2),
            "words_per_line_range": wpl_range,
            "setup_to_payoff_contrast_profile": setup_payoff_profile,
            "subordinate_clause_line_share": round(subordinate_lines / n_lines, 3),
            "interrogative_line_share": round(interrogative_lines / n_lines, 3),
            "clause_closed_line_share": round(clause_closed / n_lines, 3),
            "enjambed_open_line_share": round(1.0 - (clause_closed / n_lines), 3),
            "anaphora_parallel_opening_share": round(anaphora_pairs / max(1, n_lines - 1), 3),
            "repeated_line_share": round(repeated_lines / n_lines, 3),
            "deliberate_bounded_repetition_detected": deliberate_bounded_repeat,
            "mean_breath_group_words": round(statistics.mean(breath_groups), 2) if breath_groups else 0.0,
            "degenerate_single_token_warning": degenerate_repeat,
        },
        "punchline_and_payoff_architecture": {
            "stanza_final_compression_ratio": round(mean_stanza_comp, 3) if mean_stanza_comp is not None else None,
            "payoff_emphasis_line_share": round(payoff_emphasis_lines / n_lines, 3),
        },
        "vocal_arrangement_and_affordances": {
            "parenthetical_response_line_share": round(paren_lines / n_lines, 3),
            "inline_parenthetical_line_share": round(inline_paren_lines / n_lines, 3),
            "standalone_parenthetical_line_share": round(standalone_paren_lines / n_lines, 3),
            "full_parenthetical_passage_detected": max_consec_paren >= 2,
            "uppercase_emphasis_word_share": round(uppercase_words / max(1, total_words), 3),
            "open_vowel_line_ending_share": round(open_end_rate, 3),
            "plosive_affricate_onset_share": round(plosive_rate, 3),
            "dominant_vocal_affordance": dom_affordance,
        },
        "vocal_delivery_compatibility": vocal_compat,
        "line_to_bar_alignment": bar_alignment,
        "measurement_boundaries": _measurement_boundaries(lrc_summary, audio_analyzed),
    }


def _compute_vocal_delivery_compatibility(
    *,
    setup_payoff_profile,
    wpl_med,
    plosive_rate,
    open_end_rate,
    low_mid_or_diph_end_share,
    high_front_iy_end_share,
    contraction_rate,
    internal_rhyme_rate,
    dom_force,
    dom_place,
    dom_abstract,
    degenerate_repeat,
    bilingual_detected,
    cross_word_cluster_count,
    audio_analyzed,
):
    """Estimate text-derived vocal affordance compatibility without claiming audio evidence."""
    if degenerate_repeat:
        base_penalty = 0.55
    else:
        base_penalty = 0.0

    # 1. Extreme-metal harsh scream: supports BOTH compact percussive AND extended-setup/compact-payoff (Audit A3)
    harsh_score = 0.45 - base_penalty
    if setup_payoff_profile in ("uniform_compact_percussive", "extended_setup_compact_payoff"):
        harsh_score += 0.22
    elif wpl_med > 12.0:
        harsh_score -= 0.15
    if plosive_rate >= 0.24 or dom_force > 0:
        harsh_score += 0.18
    if low_mid_or_diph_end_share >= 0.50:
        harsh_score += 0.12
    if dom_abstract >= 2:
        harsh_score -= 0.12

    # 2. Sustained melodic / operatic belt: favors low/mid open or diphthong sustains
    belt_score = 0.40 - base_penalty + 0.30 * low_mid_or_diph_end_share + 0.20 * open_end_rate

    # 3. Connected Southern melodic trap: favors open/sonorant glides, contractions, moderate cadence
    trap_score = 0.42 - base_penalty + 0.22 * open_end_rate + (0.18 if contraction_rate > 0 else 0.0) + (0.12 if 4.5 <= wpl_med <= 10.5 else 0.0)

    # 4. Clipped UK drill / double-time rap: favors plosive attacks & internal rhyme density
    drill_score = 0.40 - base_penalty + 0.32 * min(1.0, plosive_rate * 2.2) + 0.20 * min(1.0, internal_rhyme_rate * 2.0)

    # 5. Bilingual Spanglish / corrido: checks open vowels and flags cross-word '-l tr-' friction
    bilingual_score = (0.68 if bilingual_detected else 0.35) - base_penalty + 0.18 * open_end_rate - (0.15 if cross_word_cluster_count >= 2 else 0.0)

    # 6. Conversational Americana / country: favors concrete spatial scenes & conversational line lengths
    americana_score = 0.45 - base_penalty + (0.20 if dom_place > 0 else 0.0) + (0.18 if 5.0 <= wpl_med <= 11.5 else 0.0)

    def _clamp(v):
        return round(max(0.0, min(1.0, v)), 3)

    return {
        "evidence_basis": "text_phonemic_and_syntactic_affordance_only",
        "audio_aligned_performance_verified": bool(audio_analyzed),
        "profiles": {
            "extreme_metal_harsh_scream": {
                "affordance_score": _clamp(harsh_score),
                "phrase_architecture_mode": setup_payoff_profile,
                "conditional_high_front_iy_caution": bool(high_front_iy_end_share >= 0.30),
            },
            "sustained_melodic_belt": {
                "affordance_score": _clamp(belt_score),
            },
            "connected_southern_melodic_trap": {
                "affordance_score": _clamp(trap_score),
            },
            "clipped_uk_drill_or_double_time_rap": {
                "affordance_score": _clamp(drill_score),
            },
            "bilingual_spanglish_or_corrido": {
                "affordance_score": _clamp(bilingual_score),
                "consonant_cluster_hook_friction": bool(cross_word_cluster_count >= 2),
            },
            "conversational_americana_or_country": {
                "affordance_score": _clamp(americana_score),
            },
        },
    }


def _evaluate_line_to_bar_alignment(*, bpm, time_signature, median_gap):
    if not (isinstance(bpm, (int, float)) and 20 <= bpm <= 400 and median_gap is not None and median_gap > 0):
        return {
            "status": "unverified_from_text",
            "equate_line_with_bar": False,
            "rationale": (
                "A written lyric line is NEVER equated with a musical bar from text alone. "
                "Establishing bar alignment requires verified BPM, time signature, and aligned performance/LRC onset data."
            ),
        }
    beats_per_bar = 3.0 if time_signature == "3/4" else (2.0 if time_signature in ("2/4", "6/8") else 4.0)
    bar_seconds = (60.0 / float(bpm)) * beats_per_bar
    ratio = median_gap / bar_seconds
    if 0.85 <= ratio <= 1.15:
        return {
            "status": "tempo_lrc_corroborated_single_bar_estimate",
            "equate_line_with_bar": True,
            "estimated_bars_per_line": round(ratio, 2),
            "rationale": f"Median LRC line-onset interval ({median_gap:.2f}s) approximates 1 bar ({bar_seconds:.2f}s at {bpm} BPM {time_signature}); still an onset estimate, not syllable-level alignment.",
        }
    return {
        "status": "multi_bar_or_sub_bar_phrasing_detected",
        "equate_line_with_bar": False,
        "estimated_bars_per_line": round(ratio, 2),
        "rationale": f"Median LRC line-onset interval ({median_gap:.2f}s) equals ~{ratio:.2f} bars at {bpm} BPM {time_signature}, proving 1 written line != 1 musical bar.",
    }


def _measurement_boundaries(lrc_summary, audio_analyzed):
    return {
        "text_measurable": [
            "section_line_distributions",
            "dictionary_and_musical_lexicon_syllable_stress_estimates",
            "vowel_nucleus_height_vs_final_coda_manner_distributions",
            "rhyme_density_internal_assonant_and_multisyllabic_placement",
            "function_vs_content_word_and_contraction_ratios",
            "non_reconstructive_semantic_domain_and_collocation_rates",
            "setup_to_payoff_contrast_and_inline_vs_standalone_parentheses",
            "text_derived_vocal_delivery_affordance_estimates",
        ],
        "lrc_timestamp_estimated": lrc_summary if lrc_summary is not None else "unavailable_no_synced_timestamps",
        "audio_or_aligned_performance_required": (
            "verified_via_external_audio_analysis"
            if audio_analyzed
            else {
                "sung_melody_f0_pitch_contour": "not_measurable_from_text",
                "vibrato_depth_and_rate": "not_measurable_from_text",
                "microtiming_pocket_offset_ms": "not_measurable_from_text",
                "vocal_timbre_formant_and_distortion_grain": "not_measurable_from_text",
                "dynamic_velocity_curve": "not_measurable_from_text",
                "exact_syllable_to_beat_grid_alignment": "not_measurable_from_text",
                "speaker_diarization_identity": "not_measurable_from_text",
            }
        ),
    }


def derive_reference_informed_plan(
    description="",
    *,
    reference_profile=None,
    target_genre=None,
    forbidden_reference_terms=(),
):
    """Map a creator's reference description and/or aggregate profile into reusable techniques."""
    combined = f"{description or ''} {target_genre or ''}".strip()
    genres = detect_genres(combined)
    effects = detect_effects(combined)

    technique_ids = ["tech-notation-reference-structural-translation"]
    targets = {}

    if isinstance(reference_profile, dict) and reference_profile.get("section_structure", {}).get("section_count", 0) > 0:
        pros = reference_profile["prosody_syllables_and_stress"]
        rhy = reference_profile["rhyme_architecture"]
        aff = reference_profile["vocal_arrangement_and_affordances"]
        pun = reference_profile["punchline_and_payoff_architecture"]
        lex = reference_profile["lexical_composition"]
        phon = reference_profile.get("phonology_nuclei_and_codas", {})
        syn = reference_profile.get("syntax_enjambment_and_phrase_boundaries", {})

        targets = {
            "target_syllables_per_line_mean": pros["syllables_per_line_mean"],
            "target_primary_stresses_per_line": pros["primary_stresses_per_line_mean"],
            "target_content_metrical_stresses_per_line": pros.get("content_word_metrical_stresses_per_line_mean"),
            "cadence_variation_stdev": pros["syllables_per_line_stdev"],
            "setup_to_payoff_contrast_profile": syn.get("setup_to_payoff_contrast_profile"),
            "target_end_rhyme_share": rhy["end_rhyme_line_share"],
            "target_internal_rhyme_share": rhy["internal_rhyme_line_share"],
            "target_content_word_share": lex["content_word_share"],
            "low_mid_or_diphthong_ending_share": phon.get("low_mid_or_diphthong_ending_share"),
            "high_front_iy_ending_share": phon.get("high_front_iy_ending_share"),
            "dominant_vocal_affordance": aff["dominant_vocal_affordance"],
            "equate_line_with_bar": reference_profile["line_to_bar_alignment"]["equate_line_with_bar"],
        }

        if pros["syllables_per_line_stdev"] >= 2.0 or (pun["stanza_final_compression_ratio"] or 1.0) <= 0.8:
            technique_ids.append("tech-prosody-rap-cadence-alternation")
            technique_ids.append("tech-rhetoric-punchline-polysemy-callback")
        if rhy["unrhymed_spotlight_line_share"] >= 0.2:
            technique_ids.append("tech-prosody-melodic-math-stress-groups")
        if lex["bilingual_code_switch_line_share"] > 0 or lex.get("bilingual_song_detected") or pros["spanish_synalepha_merge_count"] > 0:
            technique_ids.append("tech-lexicon-spanglish-code-switching")
        if aff["full_parenthetical_passage_detected"] or aff["parenthetical_response_line_share"] >= 0.2:
            technique_ids.append("tech-notation-parenthetical-secondary-passage")
        if aff["dominant_vocal_affordance"] in ("percussive_plosive_attack", "sustained_open_vowel_melodic"):
            technique_ids.append("tech-prosody-vowel-consonant-matching")
            technique_ids.append("tech-vocal-performance-lexical-affordance")

    low = combined.casefold()
    if any(g in ("trap", "rap") for g in genres):
        if "atlanta" in low or "drawl" in low or "melodic" in low:
            technique_ids.append("tech-vocal-atlanta-pocket-and-melodic-flow")
            technique_ids.append("tech-lexicon-regional-southern-connected")
        else:
            technique_ids.append("tech-prosody-rap-cadence-alternation")
    if any(g in ("metal", "thrash") for g in genres):
        technique_ids.append("tech-vocal-performance-lexical-affordance")
        technique_ids.append("tech-prod-low-end-sub-midrange-ownership")
    if "country" in genres:
        technique_ids.append("tech-narrative-scene-chorus-pivot")
    if "corridos" in genres or "spanglish" in low or "bilingual" in low:
        technique_ids.append("tech-lexicon-spanglish-code-switching")
    if "vocal_chops_stabs" in effects:
        technique_ids.append("tech-chops-rhythmic-vocal-stabs-slicing")
        if any(g in ("metal", "thrash") for g in genres):
            technique_ids.append("tech-chops-hybrid-genre-sampler-bridge")

    if "tech-prosody-melodic-math-stress-groups" not in technique_ids:
        technique_ids.append("tech-prosody-melodic-math-stress-groups")

    deduped_techs = []
    for tid in technique_ids:
        if tid not in deduped_techs:
            deduped_techs.append(tid)

    cleaned_forbidden = sorted({
        t.strip() for t in forbidden_reference_terms
        if isinstance(t, str) and t.strip()
    })

    return {
        "detected_genres": genres,
        "recommended_technique_ids": deduped_techs,
        "structural_targets": targets,
        "originality_firewall": {
            "copy_reference_lyrics": False,
            "imitate_identifiable_melody_or_catchphrase": False,
            "strip_reference_names_from_package": True,
            "forbidden_reference_terms": cleaned_forbidden,
            "instruction": (
                "Reproduce only the abstract structural, prosodic, phonological, and sonic techniques; "
                "invent an original premise, sensory scene, vocabulary, and hook with zero reference artist/track names."
            ),
        },
    }
