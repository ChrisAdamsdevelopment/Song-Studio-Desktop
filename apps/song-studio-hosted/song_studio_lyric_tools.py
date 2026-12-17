"""Local pronunciation, contextual rhyme, vocabulary, and regional phrasing aids.
Dictionary and structured musical-lexicon estimates, not sung meter or AI."""
from collections import defaultdict
from functools import lru_cache
import re
from pathlib import Path
HERE = Path(__file__).resolve().parent

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
TAG = re.compile(r"\[[^\]\r\n]*\]|\([^()\r\n]*\)")
MAX_LINE = 1000
ALL_VOWEL_BASES = frozenset(("AA","AE","AH","AO","AW","AY","EH","ER","EY","IH","IY","OW","OY","UH","UW"))

def normalized(word):
    return word.lower().replace("’", "'")

def syllables(phones):
    return sum(p[-1:].isdigit() for p in phones)

def rhyme_key(phones):
    # Last stressed vowel through the end; unstressed-only variants have no key.
    for i in range(len(phones)-1,-1,-1):
        if phones[i][-1:] in ("1","2"):
            return tuple(re.sub(r"\d$", "", p) for p in phones[i:])
    return None

@lru_cache(maxsize=1)
def lexicon():
    entries=defaultdict(list)
    for line in (HERE/"cmudict.dict").read_text(encoding="utf-8").splitlines():
        if not line or line.startswith(";;;"):continue
        word,*phones=line.split(" #",1)[0].split()
        entries[re.sub(r"\(\d+\)$","",word)].append(phones)
    ranks={w:i for i,w in enumerate((HERE/"lyric_word_rank.txt").read_text(encoding="utf-8").splitlines())}
    index=defaultdict(set)
    for word, variants in entries.items():
        if not re.fullmatch(r"[a-z]+(?:'[a-z]+)?",word):
            continue
        for phones in variants:
            key=rhyme_key(phones)
            if key:index[key].add(word)
    return entries,index,ranks

def _end_phonology_classes(phones):
    if not phones:
        return None, None
    last_v_idx = -1
    last_v = ""
    for idx, p in enumerate(phones):
        b = re.sub(r"\d$", "", p)
        if b in ALL_VOWEL_BASES:
            last_v_idx = idx
            last_v = b
    if not last_v:
        return None, None
    if last_v == "IY":
        nuc = "high_front_iy"
    elif last_v == "IH":
        nuc = "high_front_lax_ih"
    elif last_v in ("UW", "UH"):
        nuc = "high_back_uw_uh"
    elif last_v in ("AW", "AY", "EY", "OW", "OY"):
        nuc = "diphthong"
    else:
        nuc = "low_mid_monophthong"
    codas = [re.sub(r"\d$", "", p) for p in phones[last_v_idx + 1 :]]
    if not codas:
        coda = "open_syllable_no_coda"
    elif len(codas) >= 2:
        coda = "fricative_or_consonant_cluster"
    elif codas[0] in ("M", "N", "NG", "L", "R", "W", "Y"):
        coda = "sonorant_nasal_or_liquid"
    elif codas[0] in ("P", "T", "K", "CH"):
        coda = "voiceless_stop_or_affricate"
    elif codas[0] in ("B", "D", "G", "JH"):
        coda = "voiced_stop_or_affricate"
    else:
        coda = "fricative_or_consonant_cluster"
    return nuc, coda

def analyze_line(line, *, genre=None, region=None, language=None, mature_context=False, avoid_high_front_ee=False):
    if not isinstance(line,str) or len(line)>MAX_LINE or "\n" in line or "\r" in line:
        raise ValueError("Select one lyric line, up to 1000 characters.")
    entries,index,ranks=lexicon()
    masked=TAG.sub(lambda m:" "*len(m.group()),line)
    if any(c in masked for c in "[]()"):raise ValueError("Complete the performance cue before checking this line.")
    spans=list(WORD.finditer(masked))
    words=[m.group() for m in spans]

    # Lazy import avoids circular load during song_studio_lexicon bootstrap
    mus_by_term = {}
    if genre or region or language or avoid_high_front_ee or mature_context:
        from song_studio_lexicon import load_musical_lexicon
        mus_by_term = {
            e["normalized_term"]: e
            for e in load_musical_lexicon()["entries"]
            if e["authenticity_tier"] != "meta_production_not_sung"
        }

    counts=[];unknown=[]
    for word in words:
        w_norm = normalized(word)
        m_item = mus_by_term.get(w_norm)
        if m_item and (m_item["pronunciation"]["cmudict_anglicized_override"] or w_norm not in entries):
            ns = [m_item["pronunciation"]["syllables"]]
        else:
            variants=entries.get(w_norm,[])
            ns=sorted({syllables(p) for p in variants if syllables(p)})
        counts.append({"word":word,"counts":ns})
        if not ns:unknown.append(word)
    low=sum(min(w["counts"]) for w in counts if w["counts"])
    high=sum(max(w["counts"]) for w in counts if w["counts"])
    end=normalized(words[-1]) if words else ""
    variants=entries.get(end,[])
    keys={k for p in variants if (k:=rhyme_key(p))}
    matches=set().union(*(index[k] for k in keys)) if keys else set()
    matches.discard(end)
    matches={w for w in matches if w in ranks}
    # Rank by matching syllable count then ordinary length; no semantic claims.
    target_counts={syllables(p) for p in variants}
    def rank(w):
        same=any(syllables(p) in target_counts for p in entries[w] if rhyme_key(p) in keys)
        return (not same,ranks[w],w)
    rhymes=[]
    for w in sorted(matches,key=rank):
        if len(rhymes) >= 24:
            break
        w_vars = [p for p in entries[w] if rhyme_key(p) in keys]
        if avoid_high_front_ee and any(any(ph.startswith("IY") for ph in p) for p in w_vars):
            continue
        ns=sorted({syllables(p) for p in w_vars})
        rhymes.append({"word":w,"counts":ns})

    nuc_cls, coda_cls = _end_phonology_classes(variants[0]) if variants else (None, None)
    result = {"words":counts,"known_syllables_min":low,"known_syllables_max":high,
            "complete":not unknown,"unknown":unknown,"end_word":words[-1] if words else "",
            "end_vowel_nucleus_class":nuc_cls,"end_coda_class":coda_cls,
            "rhymes":rhymes,"method":"English pronunciation dictionary; alternatives may vary by accent.",
            "end_span_utf16":[len(line[:spans[-1].start()].encode("utf-16-le"))//2,len(line[:spans[-1].end()].encode("utf-16-le"))//2] if spans else None}

    if genre or region or language or avoid_high_front_ee or mature_context:
        from song_studio_lexicon import check_lyric_language_authenticity, suggest_contextual_vocabulary_and_rhymes
        ctx_sug = suggest_contextual_vocabulary_and_rhymes(
            words[-1] if words else "",
            genre=genre,
            region=region,
            language=language,
            mature_context=mature_context,
            avoid_high_front_ee=avoid_high_front_ee,
            limit=12,
        )
        lang_chk = check_lyric_language_authenticity(
            line,
            target_genre=genre,
            target_region=region,
            target_language=language,
            mature_context=mature_context,
            harsh_female_ee_check=avoid_high_front_ee,
        )
        result["contextual_assistance"] = {
            "contextual_rhymes": ctx_sug["rhyme_suggestions"],
            "optional_vocabulary": ctx_sug["optional_contextual_vocabulary"],
            "language_check": lang_chk,
        }
    return result


def assist_lyric_passage(
    lyrics,
    *,
    target_word="",
    genre=None,
    region=None,
    language=None,
    mature_context=False,
    harsh_female_ee_check=False,
):
    """Non-destructive passage-level lyric assistance combining regional checks,
    contextual rhymes/vocabulary, and genre-conditioned phonological phrasing advice.
    Never rewrites or mutates user lyrics.
    """
    if not isinstance(lyrics, str) or len(lyrics) > 50000:
        raise ValueError("Provide lyrics up to 50,000 characters.")
    from song_studio_lexicon import check_lyric_language_authenticity, suggest_contextual_vocabulary_and_rhymes
    from song_studio_reference_features import extract_structural_reference_profile

    profile = extract_structural_reference_profile(lyrics)
    lang_check = check_lyric_language_authenticity(
        lyrics,
        target_genre=genre,
        target_region=region,
        target_language=language,
        mature_context=mature_context,
        harsh_female_ee_check=harsh_female_ee_check,
    )

    focus_word = target_word.strip() if isinstance(target_word, str) else ""
    if not focus_word:
        toks = WORD.findall(TAG.sub(" ", lyrics))
        focus_word = toks[-1] if toks else ""

    suggestions = suggest_contextual_vocabulary_and_rhymes(
        focus_word,
        genre=genre,
        region=region,
        language=language,
        mature_context=mature_context,
        avoid_high_front_ee=harsh_female_ee_check,
        limit=10,
    )

    phrasing_advice = []
    syn = profile["syntax_enjambment_and_phrase_boundaries"]
    phon = profile["phonology_nuclei_and_codas"]
    aff = profile["vocal_arrangement_and_affordances"]
    g_low = (genre or "").casefold()

    if syn["degenerate_single_token_warning"]:
        phrasing_advice.append(
            "Single-word repetition dominates the passage; build syntactic contrast or concrete action so vocal performance has phrase contour."
        )
    if "metal" in g_low or "thrash" in g_low:
        if syn["words_per_line_median"] > 11.0:
            phrasing_advice.append(
                "Long conversational lines (>11 words median) can fight harsh vocal attacks; consider compact 3-6 word payoffs or contrasting extended setups with sharp downbeat declarations."
            )
        if harsh_female_ee_check and phon["high_front_iy_ending_share"] >= 0.30:
            phrasing_advice.append(
                "High share of line-final /i:/ vowel nuclei detected; if female harsh vocals pull shrill on sustained endings, test mid/back vowel alternatives."
            )
    if ("corrido" in g_low or "latin" in g_low or "spanglish" in g_low) and phon["cross_word_liquid_stop_cluster_count"] >= 2:
        phrasing_advice.append(
            "Dense cross-word liquid/stop clusters (such as '-l tr-') can trip rapid Spanish/Spanglish pocket; open-vowel transitions ride 90-135 BPM bounce more cleanly."
        )
    if aff["inline_parenthetical_line_share"] > 0 and aff["standalone_parenthetical_line_share"] > 0:
        phrasing_advice.append(
            "Passage mixes inline same-line (ad-libs) and standalone next-line (responses); preserve each placement deliberately as voice carryover can differ."
        )

    return {
        "lyrics_preserved_unchanged": True,
        "focus_word": focus_word,
        "suggestions": suggestions,
        "language_authenticity": lang_check,
        "phonology_nuclei_and_codas": phon,
        "vocal_delivery_compatibility": profile["vocal_delivery_compatibility"],
        "phrasing_advice": phrasing_advice,
    }
