"""Aggregate structural, prosodic, lexical, and vocal-affordance reference analysis.

Extracts strictly non-reconstructive scalar distributions from authorized
reference text/LRC data (reusing CMUdict from song_studio_lyric_tools) and maps
creator reference goals onto reusable functional techniques for original writing.

Never stores, echoes, hashes individual lines, or outputs reference words,
collocation strings, quotes, or reconstructable lyric sequences.
"""
from collections import Counter
import re
import statistics

from song_studio_genre_conditioning import detect_effects, detect_genres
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
    "mira", "deja", "corre", "rompe", "corta", "sigue",
))
VISCERAL_PHONETIC_CLUSTERS = re.compile(r"(?:kr|gr|tr|br|dr|str|sk|sp|st|ch|sh|thr)", re.IGNORECASE)
VOWEL_GROUP_RE = re.compile(r"[aeiouáéíóúü]+", re.IGNORECASE)
SPANISH_CHAR_RE = re.compile(r"[áéíóúüñ¿¡]", re.IGNORECASE)
OPEN_VOWEL_PHONES = frozenset(("AA", "AE", "AO", "AW", "AY", "EY", "IY", "OW", "OY", "UW"))
PLOSIVE_AFFRICATE_PHONES = frozenset(("P", "B", "T", "D", "K", "G", "CH", "JH"))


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


def _estimate_word_prosody(word, entries):
    """Estimate (syllable_count, primary_stress_count, onset_is_plosive, ending_is_open_vowel, rkey)."""
    low = norm_word(word)
    variants = entries.get(low)
    if variants:
        phones = variants[0]
        syl = max(1, syllables(phones))
        stresses = sum(1 for p in phones if p[-1:] == "1")
        if stresses == 0 and syl >= 1 and low not in ENGLISH_FUNCTION_WORDS:
            stresses = 1
        first_base = re.sub(r"\d$", "", phones[0]) if phones else ""
        last_base = re.sub(r"\d$", "", phones[-1]) if phones else ""
        onset_plosive = first_base in PLOSIVE_AFFRICATE_PHONES
        open_end = last_base in OPEN_VOWEL_PHONES
        rk = rhyme_key(phones)
        return syl, stresses, onset_plosive, open_end, rk

    # Multilingual / OOV fallback (handles Spanish aguda/llana/esdrújula & English compounds)
    vgroups = VOWEL_GROUP_RE.findall(low)
    syl = max(1, len(vgroups))
    is_func = low in ENGLISH_FUNCTION_WORDS or (low in SPANISH_FUNCTION_AND_COMMON and syl == 1)
    stresses = 0 if is_func else 1
    onset_plosive = bool(re.match(r"^(?:p|b|t|d|k|g|ch|qu|c[aou])", low))
    open_end = bool(re.search(r"[aeiouáéíóúy]\Z", low))
    # Assonant vowel-pair rhyme key for Spanish / OOV words
    norm_vowels = [
        v.translate(str.maketrans("áéíóúü", "aeiouu"))
        for v in vgroups[-2:]
    ]
    rk = ("ASSONANT",) + tuple(norm_vowels) if norm_vowels else None
    return syl, stresses, onset_plosive, open_end, rk


def _count_spanish_synalepha(tokens):
    """Count adjacent vowel merges across word boundaries when Spanish tokens are present."""
    if not any(_is_spanish_token(t) for t in tokens):
        return 0
    merges = 0
    for a, b in zip(tokens, tokens[1:]):
        if re.search(r"[aeiouáéíóúy]\Z", a.casefold()) and re.match(r"^(?:h?[aeiouáéíóú]|y\Z)", b.casefold()):
            merges += 1
    return merges


def extract_structural_reference_profile(
    plain_lyrics="",
    synced_lyrics="",
    *,
    bpm=None,
    time_signature="4/4",
    audio_analyzed=False,
):
    """Extract strictly non-reconstructive aggregate structural and performability features."""
    if not isinstance(plain_lyrics, str):
        plain_lyrics = ""
    if not isinstance(synced_lyrics, str):
        synced_lyrics = ""

    entries, _, _ = lexicon()
    raw_lines = plain_lyrics.splitlines()

    sections = []
    current_sec = []
    explicit_headers = 0
    blank_breaks = 0

    for raw in raw_lines:
        stripped = raw.strip()
        if not stripped:
            if current_sec:
                sections.append(current_sec)
                current_sec = []
                blank_breaks += 1
            continue
        m_hdr = BRACKET_HEADER_RE.match(stripped)
        if m_hdr:
            # Strip LRC timestamps from being misread as section headers
            if not STAMP_RE.match(stripped):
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
                "multisyllabic_end_rhyme_share": 0.0,
                "unrhymed_spotlight_line_share": 0.0,
            },
            "prosody_syllables_and_stress": {
                "syllables_per_line_mean": 0.0,
                "syllables_per_line_median": 0.0,
                "syllables_per_line_stdev": 0.0,
                "primary_stresses_per_line_mean": 0.0,
                "spanish_synalepha_merge_count": 0,
            },
            "lexical_composition": {
                "function_word_share": 0.0,
                "content_word_share": 0.0,
                "content_to_function_ratio": 0.0,
                "contraction_share": 0.0,
                "type_token_ratio": 0.0,
                "bilingual_code_switch_line_share": 0.0,
            },
            "register_collocation_and_figurative_patterns": {
                "register_profile": "empty",
                "adjacent_content_collocation_density": 0.0,
                "simile_marker_rate": 0.0,
                "contrast_turn_rate": 0.0,
                "imperative_opening_share": 0.0,
            },
            "syntax_enjambment_and_phrase_boundaries": {
                "clause_closed_line_share": 0.0,
                "enjambed_open_line_share": 0.0,
                "anaphora_parallel_opening_share": 0.0,
                "repeated_line_share": 0.0,
                "mean_breath_group_words": 0.0,
                "degenerate_single_token_warning": False,
            },
            "punchline_and_payoff_architecture": {
                "stanza_final_compression_ratio": None,
                "payoff_emphasis_line_share": 0.0,
            },
            "vocal_arrangement_and_affordances": {
                "parenthetical_response_line_share": 0.0,
                "full_parenthetical_passage_detected": False,
                "uppercase_emphasis_word_share": 0.0,
                "open_vowel_line_ending_share": 0.0,
                "plosive_affricate_onset_share": 0.0,
                "dominant_vocal_affordance": "none",
            },
            "line_to_bar_alignment": {
                "status": "unverified_from_text",
                "equate_line_with_bar": False,
                "rationale": "No performed lines present; written lines are never equated with musical bars without tempo and onset alignment.",
            },
            "measurement_boundaries": _measurement_boundaries(None, audio_analyzed),
        }

    lines_only = [p[0] for p in valid_pairs]
    tokens_by_line = [p[1] for p in valid_pairs]
    n_lines = len(lines_only)

    # Section distributions
    sec_lengths = [sum(1 for ln in sec if WORD_RE.findall(ln)) for sec in sections]
    sec_lengths = [n for n in sec_lengths if n > 0]
    hook_verse_ratio = (
        round(min(sec_lengths) / max(sec_lengths), 3)
        if len(sec_lengths) >= 2 and max(sec_lengths) > 0
        else None
    )

    # Per-line prosody, rhyme, lexical, syntax, and affordances
    line_syllables = []
    line_stresses = []
    end_rhyme_keys = []
    internal_rhyme_hits = 0
    synalepha_total = 0

    total_words = 0
    function_words = 0
    content_words = 0
    contractions = 0
    uppercase_words = 0
    plosive_onsets = 0
    open_vowel_endings = 0
    adjacent_content_pairs = 0
    simile_hits = 0
    contrast_hits = 0
    imperative_openings = 0
    bilingual_lines = 0
    english_lines = 0
    spanish_lines = 0
    visceral_cluster_hits = 0

    clause_closed = 0
    breath_groups = []
    paren_lines = 0
    consec_paren = 0
    max_consec_paren = 0
    payoff_emphasis_lines = 0

    lowered_all_words = []

    for ln, toks in valid_pairs:
        syn = _count_spanish_synalepha(toks)
        synalepha_total += syn
        syl_sum = 0
        stress_sum = 0
        line_rkeys = []
        content_flags = []
        has_en = False
        has_es = False

        for idx, w in enumerate(toks):
            total_words += 1
            low = w.casefold().replace("’", "'")
            lowered_all_words.append(low)
            if len(w) >= 2 and w.isupper() and any(ch.isalpha() for ch in w):
                uppercase_words += 1
            if "'" in low or low.endswith("in'"):
                contractions += 1
            is_es_strong = _is_spanish_exclusive_token(low)
            is_es_any = _is_spanish_token(low)
            if is_es_strong:
                has_es = True
            elif not is_es_any and (low in ENGLISH_FUNCTION_WORDS or low in entries):
                has_en = True
            elif is_es_any and low not in entries:
                has_es = True

            is_func = low in ENGLISH_FUNCTION_WORDS or (low in SPANISH_FUNCTION_AND_COMMON and len(low) <= 5 and low not in ("vida", "noche", "calle", "fuego", "baile"))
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
            if idx == 0 and low in IMPERATIVE_VERBS:
                imperative_openings += 1
            if VISCERAL_PHONETIC_CLUSTERS.search(low):
                visceral_cluster_hits += 1

            syl, st, onset_p, open_e, rk = _estimate_word_prosody(w, entries)
            syl_sum += syl
            stress_sum += st
            if onset_p:
                plosive_onsets += 1
            if idx == len(toks) - 1 and open_e:
                open_vowel_endings += 1
            if rk:
                line_rkeys.append(rk)

        if has_en and has_es:
            bilingual_lines += 1
        if has_en:
            english_lines += 1
        if has_es:
            spanish_lines += 1

        adjacent_content_pairs += sum(1 for a, b in zip(content_flags, content_flags[1:]) if a and b)
        adj_syl = max(1, syl_sum - syn)
        line_syllables.append(adj_syl)
        line_stresses.append(stress_sum)
        end_rhyme_keys.append(line_rkeys[-1] if line_rkeys else None)

        # Internal rhyme: duplicate rhyme key within the line or matching mid-line key
        if len(line_rkeys) >= 2 and len(set(line_rkeys)) < len(line_rkeys):
            internal_rhyme_hits += 1

        if re.search(r"[.!?;:—–]\s*\)*\s*\Z", ln):
            clause_closed += 1
        clauses = [c for c in re.split(r"[,;:.!?—–]+", ln) if WORD_RE.findall(c)]
        for cl in clauses:
            breath_groups.append(len(WORD_RE.findall(cl)))

        has_paren = bool(PAREN_ANY_RE.search(ln))
        if has_paren:
            paren_lines += 1
        if PAREN_LINE_RE.match(ln):
            consec_paren += 1
            max_consec_paren = max(max_consec_paren, consec_paren)
        else:
            consec_paren = 0

        if "!" in ln or has_paren or any(len(w) >= 2 and w.isupper() for w in toks):
            payoff_emphasis_lines += 1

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
            vowel_phones_in_rk = sum(1 for ph in rk if ph in OPEN_VOWEL_PHONES or ph in ("IH", "EH", "UH", "AH", "ER") or rk[0] == "ASSONANT")
            if vowel_phones_in_rk >= 2 or (rk[0] == "ASSONANT" and len(rk) >= 3):
                multisyllabic_hits += 1
        if i + 1 < n_lines and rk == end_rhyme_keys[i + 1]:
            couplet_hits += 1
        if i + 2 < n_lines and rk == end_rhyme_keys[i + 2]:
            abab_hits += 1

    # Anaphora & repeated lines (using anonymous structural hashes/counters inside function only, never returned!)
    norm_lines = [" ".join(w.casefold() for w in toks) for toks in tokens_by_line]
    line_freq = Counter(norm_lines)
    repeated_lines = sum(cnt for cnt in line_freq.values() if cnt > 1)
    first_words = [toks[0].casefold() for toks in tokens_by_line]
    anaphora_pairs = sum(1 for a, b in zip(first_words, first_words[1:]) if a == b)

    # Stanza-final punchline/landing compression ratio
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
    dom_share = (word_counts.most_common(1)[0][1] / total_words) if total_words else 0.0
    degenerate_repeat = bool(total_words >= 4 and dom_share >= 0.55)

    plosive_rate = plosive_onsets / max(1, total_words)
    open_end_rate = open_vowel_endings / max(1, n_lines)
    contraction_rate = contractions / max(1, total_words)
    content_share = content_words / max(1, total_words)

    if contractions > 0 or bilingual_lines > 0:
        reg_profile = "colloquial_idiomatic"
    elif content_share >= 0.58 and (visceral_cluster_hits / max(1, total_words)) >= 0.22:
        reg_profile = "visceral_high_impact"
    elif statistics.mean(line_syllables) >= 10.5:
        reg_profile = "narrative_conversational"
    else:
        reg_profile = "concise_lyrical"

    if plosive_rate >= 0.34 and statistics.mean(line_syllables) <= 9.5:
        dom_affordance = "percussive_plosive_attack"
    elif open_end_rate >= 0.55 and contraction_rate >= 0.04:
        dom_affordance = "connected_elastic_pocket"
    elif open_end_rate >= 0.55:
        dom_affordance = "sustained_open_vowel_melodic"
    else:
        dom_affordance = "balanced_conversational"

    # Parse LRC timestamps if available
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
            "multisyllabic_end_rhyme_share": round(multisyllabic_hits / n_lines, 3),
            "unrhymed_spotlight_line_share": round(1.0 - (sum(end_rhymed_flags) / n_lines), 3),
        },
        "prosody_syllables_and_stress": {
            "syllables_per_line_mean": round(statistics.mean(line_syllables), 2),
            "syllables_per_line_median": round(float(statistics.median(line_syllables)), 2),
            "syllables_per_line_stdev": round(statistics.pstdev(line_syllables), 2) if n_lines >= 2 else 0.0,
            "primary_stresses_per_line_mean": round(statistics.mean(line_stresses), 2),
            "stress_to_syllable_ratio": round(sum(line_stresses) / max(1, sum(line_syllables)), 3),
            "spanish_synalepha_merge_count": synalepha_total,
        },
        "lexical_composition": {
            "function_word_share": round(function_words / max(1, total_words), 3),
            "content_word_share": round(content_share, 3),
            "content_to_function_ratio": round(content_words / max(1, function_words), 3),
            "contraction_share": round(contraction_rate, 3),
            "type_token_ratio": round(len(word_counts) / max(1, total_words), 3),
            "bilingual_code_switch_line_share": round(bilingual_lines / n_lines, 3),
            "bilingual_song_detected": bool(english_lines > 0 and spanish_lines > 0),
        },
        "register_collocation_and_figurative_patterns": {
            "register_profile": reg_profile,
            "adjacent_content_collocation_density": round(adjacent_content_pairs / max(1, total_words - n_lines), 3),
            "simile_marker_rate": round(simile_hits / n_lines, 3),
            "contrast_turn_rate": round(contrast_hits / n_lines, 3),
            "imperative_opening_share": round(imperative_openings / n_lines, 3),
        },
        "syntax_enjambment_and_phrase_boundaries": {
            "clause_closed_line_share": round(clause_closed / n_lines, 3),
            "enjambed_open_line_share": round(1.0 - (clause_closed / n_lines), 3),
            "anaphora_parallel_opening_share": round(anaphora_pairs / max(1, n_lines - 1), 3),
            "repeated_line_share": round(repeated_lines / n_lines, 3),
            "mean_breath_group_words": round(statistics.mean(breath_groups), 2) if breath_groups else 0.0,
            "degenerate_single_token_warning": degenerate_repeat,
        },
        "punchline_and_payoff_architecture": {
            "stanza_final_compression_ratio": round(statistics.mean(stanza_ratios), 3) if stanza_ratios else None,
            "payoff_emphasis_line_share": round(payoff_emphasis_lines / n_lines, 3),
        },
        "vocal_arrangement_and_affordances": {
            "parenthetical_response_line_share": round(paren_lines / n_lines, 3),
            "full_parenthetical_passage_detected": max_consec_paren >= 2,
            "uppercase_emphasis_word_share": round(uppercase_words / max(1, total_words), 3),
            "open_vowel_line_ending_share": round(open_end_rate, 3),
            "plosive_affricate_onset_share": round(plosive_rate, 3),
            "dominant_vocal_affordance": dom_affordance,
        },
        "line_to_bar_alignment": bar_alignment,
        "measurement_boundaries": _measurement_boundaries(lrc_summary, audio_analyzed),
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
            "dictionary_and_orthographic_syllable_stress_estimates",
            "rhyme_density_internal_and_multisyllabic_placement",
            "function_vs_content_word_and_contraction_ratios",
            "structural_collocation_and_rhetorical_turn_rates",
            "clause_closure_enjambment_and_anaphora_rates",
            "open_vowel_vs_plosive_phonetic_affordances",
        ],
        "lrc_timestamp_estimated": lrc_summary if lrc_summary is not None else "unavailable_no_synced_timestamps",
        "audio_or_aligned_performance_required": (
            "verified_via_external_audio_analysis"
            if audio_analyzed
            else {
                "sung_melody_f0_pitch_contour": "not_measurable_from_text",
                "microtiming_pocket_offset_ms": "not_measurable_from_text",
                "vocal_timbre_and_distortion_grain": "not_measurable_from_text",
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

        targets = {
            "target_syllables_per_line_mean": pros["syllables_per_line_mean"],
            "target_primary_stresses_per_line": pros["primary_stresses_per_line_mean"],
            "cadence_variation_stdev": pros["syllables_per_line_stdev"],
            "target_end_rhyme_share": rhy["end_rhyme_line_share"],
            "target_internal_rhyme_share": rhy["internal_rhyme_line_share"],
            "target_content_word_share": lex["content_word_share"],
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
                "Reproduce only the abstract structural, prosodic, and sonic techniques; "
                "invent an original premise, sensory scene, vocabulary, and hook with zero reference artist/track names."
            ),
        },
    }
