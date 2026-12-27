"""Genre-conditioned technique compatibility, vocal affordances, and microrhythm.

Models the interdependence of musical effect, genre conventions, supporting
instrumentation/production, linguistic/vocal affordances, conflicting prompt
signals, prompt placement, observed black-box model behavior, and quarantined
hypotheses — without claiming knowledge of Suno's hidden architecture.

Also formalizes structured expressive humanization versus independent random
timing jitter versus intentional machine-tight quantization.
"""
from collections import Counter
import re

WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.UNICODE)
BRACKET_LINE_RE = re.compile(r"^\s*\[[^\[\]\r\n]+\]\s*$")
PAREN_SPAN_RE = re.compile(r"\(([^()\r\n]+)\)")

STAGE_DIRECTION_IN_PARENS_RE = re.compile(
    r"\b(?:whisper(?:ed|ing)?|softly|loudly|scream(?:ed|ing)?|growl(?:ed|ing)?|echo(?:es|ing)?|"
    r"second\s+singer|voice\s+[ab12]|fade\s+out|guitar\s+solo|drums?\s+enter|spoken\s+softly|ad[- ]?lib\s+here)\b",
    re.IGNORECASE,
)

CONVERSATIONAL_PROSE_MARKERS = frozenset((
    "actually", "basically", "honestly", "probably", "somewhat", "meanwhile",
    "yesterday", "remembered", "conversation", "explained", "anyway", "suppose",
    "imagining", "wondering", "apparently", "situation", "relationship",
))

PLOSIVE_INITIAL_RE = re.compile(r"^(?:p|b|t|d|k|g|ch|cr|tr|br|gr|kr|st|sk|sp|str)", re.IGNORECASE)
PINCHED_ENDING_RE = re.compile(r"(?:kt|pst|gd|bd|pt|ft|dth|kts|pts|sks|sps)\Z", re.IGNORECASE)
OPEN_VOWEL_ENDING_RE = re.compile(r"(?:a|ah|ay|ai|ey|ee|oh|ow|oo|ou|igh|y|o|e)\Z", re.IGNORECASE)

GENRE_ALIASES = {
    "thrash": ("thrash", "speed metal"),
    "metal": ("metal", "extreme metal", "death metal", "deathcore", "metalcore", "groove metal", "djent", "polyrhythmic metal", "beatdown"),
    "electronic-trap": ("electronic trap", "festival trap", "hybrid trap", "edm trap"),
    "trap": ("trap", "atlanta trap", "southern trap", "melodic trap"),
    "uk-drill": ("uk drill", "drill"),
    "rap": ("rap", "hip-hop", "hip hop", "boom-bap", "boom bap", "battle rap", "battle-rap"),
    "edm": ("edm", "electronic", "dubstep", "brostep", "riddim", "tearout", "future bass", "house", "deep house", "tech house", "melodic house", "club house", "french house", "progressive house", "big room", "techno", "trance", "psytrance", "dnb", "drum and bass", "bass music", "synth"),
    "industrial": ("industrial", "ebm", "cyber metal", "aggrotech"),
    "country": ("country", "americana", "folk", "storytelling country"),
    "corridos": ("corrido", "corridos", "narcocorrido", "narcocorridos", "trap-corridos", "corridos tumbados"),
    "rnb": ("r&b", "rnb", "neo-soul", "soul", "gospel"),
    "opera": ("opera", "operatic", "classical soprano", "aria"),
    "pop": ("pop", "synth-pop", "indie pop"),
}

SUBGENRE_ALIASES = {
    "deep-house": ("deep house", "deep/melodic house", "deep/melodic club house"),
    "melodic-house": ("melodic house", "deep/melodic house", "deep/melodic club house"),
    "tech-house": ("tech house", "tech-house"),
    "club-house": ("club house", "club-house", "groove-first house", "contemporary house", "modern house"),
    "bass-house": ("bass house", "bass-house"),
    "melodic-bass": ("melodic bass", "melodic-bass", "future bass", "future-bass"),
    "french-house": ("french house", "french filter house"),
    "progressive-house": ("progressive house",),
    "big-room": ("big room", "big-room"),
    "techno": ("techno", "90s techno", "nineties techno", "eurodance"),
    "trance": ("trance", "psytrance"),
    "dubstep": ("dubstep", "brostep", "riddim", "tearout"),
    "bass-music": ("bass music", "dnb", "drum and bass", "neurofunk"),
    "electronic-trap": ("electronic trap", "festival trap", "hybrid trap", "edm trap"),
    "groove-metal": ("groove metal",),
    "thrash": ("thrash", "speed metal"),
    "deathcore": ("deathcore", "beatdown"),
    "metalcore": ("metalcore",),
    "djent": ("djent", "thall", "polyrhythmic metal"),
}

GENRE_FAMILIES = {
    "metal": frozenset((
        "metal", "thrash", "deathcore", "metalcore", "beatdown", "groove-metal",
        "polyrhythmic-metal", "progressive-metal", "death-metal", "alternative-metal",
        "djent", "thall", "nu-metal",
    )),
    "edm": frozenset((
        "edm", "electronic", "dubstep", "brostep", "riddim", "tearout", "future-bass",
        "house", "deep-house", "tech-house", "melodic-house", "club-house", "bass-house", "melodic-bass",
        "french-house", "progressive-house", "big-room", "techno", "trance",
        "psytrance", "dnb", "bass-music", "electronic-trap", "festival-trap", "hyperpop",
    )),
    "rap": frozenset((
        "rap", "hip-hop", "boom-bap", "trap", "battle-rap", "uk-drill", "grime",
        "electronic-trap", "festival-trap", "trap-corridos", "spanish-rap",
    )),
    "country": frozenset(("country", "americana", "folk")),
    "latin": frozenset(("corridos", "trap-corridos", "latin", "spanish-rap", "flamenco")),
    "rnb": frozenset(("rnb", "soul", "gospel", "funk")),
    "industrial": frozenset(("industrial",)),
    "opera": frozenset(("opera",)),
    "pop": frozenset(("pop", "rock", "punk", "indie")),
}

BROAD_GENRE_MARKERS = frozenset((
    "all-genres", "all-lyric-genres", "all-vocal-genres", "all-short-form-genres", "hybrid",
))

NEGATION_CLAUSE_TRIGGER_RE = re.compile(
    r"(?<!\w)(?:strictly\s+)?(?:"
    r"no|not|without|avoid(?:ing)?|exclude|excluding|omit(?:ting)?|never|"
    r"rather\s+than|instead\s+of|unlike|less\s+like|not\s+like|free\s+of|"
    r"zero|keep\s+out|stay\s+away\s+from|don['’]t\s+(?:want|use|make|sound\s+like)"
    r")\b",
    re.IGNORECASE,
)

POSITIVE_CLAUSE_PIVOT_RE = re.compile(
    r"\b(?:with|featuring|using|focused\s+on|centered\s+on|built\s+around|at\s+\d+|"
    r"\d+\s*bpm|\d{1,3}[- ]?(?:second|sec|s)\b|short[- ]form|highlight|verse|chorus|"
    r"drop|breakdown|intro|outro|tempo|style|lyrics|give\s+me|want|needs?|must\s+have|"
    r"solo\s+\w+\s+vocal)\b",
    re.IGNORECASE,
)

_OR_CONTINUATION_RE = re.compile(r"^\s*(?:or|nor)\b", re.IGNORECASE)
_AND_NEG_CONTINUATION_RE = re.compile(r"^\s*and\s+(?:no|not|without|avoid|never|zero)\b", re.IGNORECASE)


def _match_aliases_in_text(text, alias_map):
    low = (text or "").casefold()
    found = []
    for canonical_key, phrases in alias_map.items():
        for phrase in phrases:
            if re.search(r"(?<![\w-])" + re.escape(phrase) + r"(?![\w])", low):
                found.append(canonical_key)
                break
    return found


def _split_polarity_clauses(text):
    """Fast clause-polarity splitter without running full genre/subgenre alias tables."""
    if not isinstance(text, str) or not text.strip():
        return "", []
    norm = text.replace("–", "-").replace("—", "-")
    if not NEGATION_CLAUSE_TRIGGER_RE.search(norm):
        return norm, []
    positive_parts = []
    excluded_spans = []

    for sentence in re.split(r"[.;\n]+", norm):
        if not sentence.strip():
            continue
        in_neg_list = False
        for raw_seg in sentence.split(","):
            seg = raw_seg.strip()
            if not seg:
                continue
            m = NEGATION_CLAUSE_TRIGGER_RE.search(seg)
            if m:
                before = seg[:m.start()].strip()
                after = seg[m.start():].strip()
                if before:
                    positive_parts.append(before)
                if after:
                    excluded_spans.append(after)
                in_neg_list = True
                continue
            if in_neg_list:
                seg_words = WORD_RE.findall(seg)
                continues_neg = (
                    bool(_OR_CONTINUATION_RE.match(seg))
                    or bool(_AND_NEG_CONTINUATION_RE.match(seg))
                    or (len(seg_words) <= 4 and not POSITIVE_CLAUSE_PIVOT_RE.search(seg))
                )
                if continues_neg:
                    excluded_spans.append(seg)
                    continue
                in_neg_list = False
            positive_parts.append(seg)

    return ", ".join(positive_parts), excluded_spans


def parse_genre_polarity(text):
    """Separate positively requested genres/subgenres from negated or comparative exclusions."""
    positive_text, excluded_spans = _split_polarity_clauses(text)
    if not positive_text and not excluded_spans:
        return {
            "positive_genres": [],
            "excluded_genres": [],
            "positive_subgenres": [],
            "excluded_subgenres": [],
            "positive_text": "",
            "excluded_spans": [],
        }
    excluded_text = ", ".join(excluded_spans)

    pos_genres = _match_aliases_in_text(positive_text, GENRE_ALIASES)
    if "electronic-trap" in pos_genres and "trap" in pos_genres:
        pos_genres.remove("trap")
    if set(_match_aliases_in_text(positive_text, SUBGENRE_ALIASES)) & {"bass-house", "melodic-bass"}:
        pos_genres.append("edm")
    pos_genres = sorted(set(pos_genres))

    raw_excl_genres = _match_aliases_in_text(excluded_text, GENRE_ALIASES) if excluded_text else []
    if "electronic-trap" in raw_excl_genres and "trap" in raw_excl_genres:
        raw_excl_genres.remove("trap")
    # Positive requested genre beats an excluded sibling subgenre (e.g., deep house with 'no 90s techno')
    excl_genres = sorted(set(raw_excl_genres) - set(pos_genres))

    pos_subgenres = sorted(set(_match_aliases_in_text(positive_text, SUBGENRE_ALIASES)))
    excl_subgenres = sorted(set(_match_aliases_in_text(excluded_text, SUBGENRE_ALIASES)) - set(pos_subgenres)) if excluded_text else []

    return {
        "positive_genres": pos_genres,
        "excluded_genres": excl_genres,
        "positive_subgenres": pos_subgenres,
        "excluded_subgenres": excl_subgenres,
        "positive_text": positive_text,
        "excluded_spans": excluded_spans,
    }


def strip_negated_clauses(text):
    """Return only the non-negated portion of text for positive routing and lexical scoring."""
    positive_text, _ = _split_polarity_clauses(text)
    return positive_text


def _families_for_genres(genres):
    fams = set()
    for g in genres or ():
        gl = str(g).casefold()
        for fam, members in GENRE_FAMILIES.items():
            if gl in members:
                fams.add(fam)
    return fams


def assess_technique_applicability(
    tech,
    *,
    positive_genres=(),
    excluded_genres=(),
    instrumental=False,
    models=(),
    effects=(),
    hybrid_bridge_ids=(),
):
    """Determine whether a registered technique is applicable to the brief's positive intent.

    Returns (applicable: bool, reason: str). Shared by retrieval and method enforcement
    so an inapplicable technique is neither promoted nor falsely corroborated.
    """
    tid = tech["id"]
    app = tech["applicability"]
    vmodes = set(app["vocal_modes"])

    if instrumental and "instrumental_none" not in vmodes and "any" not in vmodes:
        return False, "contraindicated_instrumental_zero_vocals"
    if not instrumental and vmodes == {"instrumental_none"}:
        return False, "instrumental_only_technique"

    if models:
        app_models = set(app["applicable_models"])
        v6_ok = "suno-v6-family" in app_models and all(m.startswith("suno-v6") for m in models)
        if "model-independent" not in app_models and not (set(models) & app_models) and not v6_ok:
            return False, "model_version_mismatch"

    conv = {g.casefold() for g in app["genres_conventional"]}
    hyb = {g.casefold() for g in app["genres_hybrid_experimental"]}
    if conv & BROAD_GENRE_MARKERS:
        return True, "broadly_applicable"

    pos_set = {g.casefold() for g in (positive_genres or ())}
    excl_set = {g.casefold() for g in (excluded_genres or ())}
    pos_fams = _families_for_genres(pos_set)
    excl_fams = _families_for_genres(excl_set) - pos_fams
    conv_fams = _families_for_genres(conv)
    hyb_fams = _families_for_genres(hyb)

    # Explicitly allowed if conditioning selected this technique as an active hybrid bridge
    if tid in (hybrid_bridge_ids or ()):
        return True, "deliberate_hybrid_bridge"

    # Explicit exclusion blocks narrowly scoped techniques from excluded genre families
    if excl_fams and conv_fams and conv_fams.issubset(excl_fams):
        return False, "excluded_genre_contraindicated"

    # When positive genres are known, narrowly single-family techniques (e.g. metal-only,
    # corrido-only, rap-only) must match a requested genre family (or an intentional hybrid pair)
    if pos_fams and conv_fams and not (pos_fams & conv_fams):
        # Allow legitimate hybrid transfer ONLY when hybrid_experimental explicitly targets
        # the requested family AND a compatible effect/intent warrants transfer (not metal guitar
        # chugs bleeding into pure EDM/house because of the word 'breakdown' or 'motif').
        narrow_metal_only = conv_fams == {"metal"}
        if narrow_metal_only:
            return False, "genre_mismatch_metal_not_requested"
        narrow_latin_only = conv_fams <= {"latin", "country"} and "latin" in conv_fams
        if narrow_latin_only and "bilingual_spanglish_prosody" not in (effects or ()):
            return False, "genre_mismatch_latin_not_requested"
        narrow_rap_only = conv_fams == {"rap"}
        if narrow_rap_only and "rap" not in pos_fams:
            return False, "genre_mismatch_rap_not_requested"
        if not (pos_fams & hyb_fams) and not (hyb & BROAD_GENRE_MARKERS):
            return False, "genre_mismatch_inapplicable"

    return True, "applicable"

EFFECT_PROFILES = {
    "vocal_chops_stabs": {
        "patterns": (
            r"\bvocal\s+(?:stabs?|chops?|slic(?:e|es|ing)|cuts?|gates?)\b",
            r"\b(?:chopped|sliced|gated|retriggered|granular)\s+vocals?\b",
            r"\brhythmic\s+vocal\s+sampl(?:e|es|ing)\b",
        ),
        "sub_distinction": "Sampler-sliced/retriggered/gated rhythmic vocal fragments (distinct from ordinary performed vocal stutter or spoken ad-libs)",
        "conventional_genres": ("edm", "electronic-trap", "industrial", "pop"),
        "hybrid_genres": ("thrash", "metal", "rap", "trap", "country", "rnb", "corridos"),
        "primary_techniques": [
            "tech-chops-rhythmic-vocal-stabs-slicing",
            "tech-notation-house-bracket-parentheses-split",
        ],
        "hybrid_bridge_techniques": [
            "tech-chops-hybrid-genre-sampler-bridge",
            "tech-chops-orthographic-stutter-fragmentation",
            "tech-prod-low-end-sub-midrange-ownership",
        ],
        "native_supporting_context": [
            "Clean centered sub/808 fundamental with midrange space left open for pitched/percussive vocal slices between drum hits.",
            "Short 1–3 syllable vowel/consonant tokens in Lyrics rather than full narrative sentences during the drop/hook.",
            "Exclude 'long sung ballad verses' while keeping 'vocals' UNEXCLUDED.",
        ],
        "hybrid_supporting_context": [
            "Carve a localized 1–2 bar noise-gated guitar/instrument vacuum or industrial-sampler transition break so short vocal stabs are not masked by continuous high-gain rhythm guitars.",
            "Pair explicit sampler-triggered cue wording ('[Vocal: Sampler-sliced percussive vocal stabs]') with compact fragmented syllables ('(K-K-CUT!)') and an explicit next-section full-band reset.",
            "Avoid excluding 'electronic, synth, samples' globally if using an electronic sampler bridge; use a dry noise-gated percussion break if retaining pure guitar/drum timbres.",
        ],
        "observed_behavior": (
            "Firsthand creator observations report that vocal stabs and chops emerge more readily in electronic and synth-associated styles "
            "than in conventional metal prompts, where bare chop cues over continuous heavy guitars are often ignored or rendered as ordinary shouted lyrics."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): generator audio conditioning may associate vocal-chop descriptors more strongly with electronic/sampler "
            "timbral contexts than continuous distortion-guitar arrangements. Suno's internal training distribution and weights cannot be inspected."
        ),
    },
    "extreme_metal_harsh_vocals": {
        "patterns": (
            r"\b(?:guttural|death\s+growls?|growls?|fry\s+screams?|false[- ]cord|harsh\s+vocals?|harsh\s+screams?|screamed\s+vocals?|extreme[- ]metal\s+vocals?)\b",
            r"\bclean\s*/\s*harsh\b|\bclean\s+and\s+harsh\b",
        ),
        "sub_distinction": "Distorted high-effort harsh vocal timbre (fry/false-cord/guttural scream) requiring compact percussive linguistic affordances",
        "conventional_genres": ("metal", "thrash", "industrial"),
        "hybrid_genres": ("electronic-trap", "edm", "rap", "country", "opera", "pop"),
        "primary_techniques": [
            "tech-vocal-metal-clean-harsh-exchange",
            "tech-vocal-performance-lexical-affordance",
            "tech-lexicon-genre-collocation-register",
            "tech-prosody-vowel-consonant-matching",
        ],
        "hybrid_bridge_techniques": [
            "tech-vocal-four-axis-duet-contrast",
            "tech-prod-low-end-sub-midrange-ownership",
            "tech-notation-uppercase-escalation-elongation",
        ],
        "native_supporting_context": [
            "Noise-gated palm-muted low-register guitar chugs with clean-fundamental bass separation and dry punchy drum transients.",
            "Compact 3–7 word visceral declarations with plosive/affricate consonant attacks, syntactic momentum, and selective ALL CAPS peak words.",
            "Local '[Vocal: Deep guttural scream]' + '[Vocal Delivery: Raw, dry, percussive]' cues; keep 'clean vocals' out of Exclude if clean/harsh contrast is used.",
        ],
        "hybrid_supporting_context": [
            "Partition narrative/melodic verses from heavy harsh sections (sectional hybrid architecture) OR condense narrative lines into stark, short, percussive rhythmic clauses before applying harsh vocal cues.",
            "Provide aggressive rhythmic backing transients (syncopated low chugs, industrial percussion, or distorted 808 hits) under harsh vocal passages rather than sparse acoustic fingerpicking alone.",
        ],
        "observed_behavior": (
            "Creator reports suggest that lyric wording and delivery cues interact in extreme metal. The single-word repetition example is an illustration, not a tested audio result. "
            "Whether local and Style reinforcement improves low harsh vocals requires controlled audio comparison."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): learned joint text-audio representations may couple vocal distortion timbre with characteristic clause lengths, "
            "lexical collocations, and rhythmic backing density. Internal model weights and training corpus composition remain unknown."
        ),
    },
    "parenthetical_secondary_vocal": {
        "patterns": (
            r"\b(?:parenthes[ei]s|parenthetical|parenthesized)\b",
            r"\b(?:secondary|second|alternate)\s+(?:singer|vocalist|voice|rapper)\b",
        ),
        "sub_distinction": "Performed secondary vocalist passage or backing response enclosed in (Parentheses), distinct from unsung [Square Bracket] directions",
        "conventional_genres": ("rap", "trap", "uk-drill", "rnb", "metal", "pop", "country"),
        "hybrid_genres": ("edm", "industrial", "corridos"),
        "primary_techniques": [
            "tech-notation-parenthetical-secondary-passage",
            "tech-notation-house-bracket-parentheses-split",
            "tech-vocal-four-axis-duet-contrast",
        ],
        "hybrid_bridge_techniques": [
            "tech-prod-immediate-onset-targeted-exclude",
        ],
        "native_supporting_context": [
            "Define >=3 axes of acoustic contrast (register, timbre, vocal action, delivery) between lead and secondary voice in global Style and local [Vocal: ...] cues.",
            "Place ONLY performed words inside (Parentheses); keep all role/delivery instructions inside [Square Brackets].",
            "Keep 'ad-libs, backing vocals' out of global Exclude.",
        ],
        "hybrid_supporting_context": [
            "Carve vocal call-and-response gaps in dense electronic or guitar arrangements so the parenthesized secondary passage is foregrounded rather than buried.",
        ],
        "observed_behavior": (
            "Firsthand creator tests confirm (Parentheses) reliably trigger performed backing responses and can carry complete multi-line secondary passages, "
            "though realization varies across takes between recessed backing texture and foreground second singer."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): parenthetical spans in lyric data commonly represent backing vocals and call-and-response lines, biasing "
            "conditioning toward secondary vocal layering without deterministic speaker-ID binding."
        ),
    },
    "humanized_vs_quantized_drums": {
        "patterns": (
            r"\b(?:humaniz(?:ed|ation)|microtiming|microrhythm|live\s+drums?|random\s+jitter)\b",
            r"\b(?:machine[- ]tight|quantized|industrial\s+percussion|drum\s+machine\s+grid)\b",
        ),
        "sub_distinction": "Structured relational microtiming pocket versus intentional quantized machine precision (both contrasted against uncorrelated random timing jitter)",
        "conventional_genres": ("rap", "rnb", "country", "metal", "industrial", "edm", "trap"),
        "hybrid_genres": ("pop", "corridos", "thrash"),
        "primary_techniques": [
            "tech-groove-structured-humanization",
            "tech-groove-machine-tight-quantization",
            "tech-groove-halftime-locked-clock",
        ],
        "hybrid_bridge_techniques": [
            "tech-prod-low-end-sub-midrange-ownership",
        ],
        "native_supporting_context": [
            "For live humanization: specify systematic beat-relative pocket (laid-back snare on 2 & 4, ghost notes, kick-bass lock, phrase-arch dynamics), never 'random sloppy timing'.",
            "For machine-tight drive: specify razor-tight quantized 16th/triplet subdivisions, dry noise-gated transient cutoffs, and minimal room decay, avoiding the word 'live' (which triggers crowd wash).",
        ],
        "hybrid_supporting_context": [
            "Assign timing paradigm by instrument role or section (e.g., sequenced machine-tight 16th synth pulse underneath expressive behind-the-beat vocal phrasing) rather than requesting 'loose and quantized drums' simultaneously.",
        ],
        "observed_behavior": (
            "Empirical music-perception studies (Davies et al. 2013; 2024 Music Perception review) demonstrate that random onset jitter degrades groove, "
            "whereas genre-appropriate systematic microtiming or intentional quantization supports style authenticity."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): text descriptors like 'swung MPC pocket' vs 'quantized industrial percussion' steer broad rhythmic surface "
            "textures in generative audio rather than setting deterministic millisecond MIDI offsets."
        ),
    },
    "bilingual_spanglish_prosody": {
        "patterns": (
            r"\b(?:spanglish|bilingual|code[- ]switch(?:ing)?|spanish\s+hook|corridos?|narcocorridos?|synalepha|asonante)\b",
        ),
        "sub_distinction": "Constituent-aligned bilingual code-switching with cross-language vowel-family rhyme and language-native stress/synalepha",
        "conventional_genres": ("trap", "rap", "corridos", "pop", "rnb"),
        "hybrid_genres": ("metal", "edm", "country", "industrial"),
        "primary_techniques": [
            "tech-lexicon-spanglish-code-switching",
            "tech-prosody-vowel-consonant-matching",
            "tech-prosody-melodic-math-stress-groups",
        ],
        "hybrid_bridge_techniques": [
            "tech-lexicon-corrido-narrative-ballad",
            "tech-prod-low-end-sub-midrange-ownership",
        ],
        "native_supporting_context": [
            "Switch languages at natural clause, hook-turn, or call-and-response boundaries.",
            "Align stressed vowel nuclei (*rima asonante*) across English and Spanish line endings and count Spanish *synalepha* merged cross-word vowels.",
        ],
        "hybrid_supporting_context": [
            "Anchor vocal articulation and rhythmic pocket clearly in Style so bilingual switches retain consistent vocal timbre across heavy guitars or electronic drops.",
        ],
        "observed_behavior": (
            "Spanish and bilingual lines adhere more naturally when Spanish orthography/tildes and vowel-merged syllable counts match the rhythmic grid "
            "rather than literal word-for-word English calques."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): multilingual subword tokenization and phoneme conditioning likely respond better to intact clause constituents "
            "than mid-phrase ungrammatical calques."
        ),
    },
    "short_form_instrumental_breakdown": {
        "patterns": (
            r"\b(?:\d{1,2}[- ]?second|30s|60s|short[- ]form)\b.*\binstrumental\b",
            r"\binstrumental\b.*\b(?:breakdown|\d{1,2}[- ]?second|30s|60s|short[- ]form)\b",
            r"\b(?:instrumental\s+breakdown|breakdown\s+with\s+no\s+vocals|cue[- ]only\s+breakdown)\b",
        ),
        "sub_distinction": "Strict bar-budgeted cue-only instrumental metal/bass breakdown with positive rhythmic guitar/sub role and zero vocals",
        "conventional_genres": ("metal", "thrash", "edm"),
        "hybrid_genres": ("industrial", "electronic-trap"),
        "primary_techniques": [
            "tech-prod-short-form-30s-bar-budget",
            "tech-prod-positive-breakdown-chug-role",
            "tech-groove-halftime-locked-clock",
        ],
        "hybrid_bridge_techniques": [
            "tech-prod-low-end-sub-midrange-ownership",
        ],
        "native_supporting_context": [
            "4/4 bar budget matched to BPM (e.g., 20 bars for 30s at 160 BPM across 4 compact cue-only sections).",
            "Positive low-string palm-muted chug + silence-gap specification; exclude 'vocals, singing, spoken word, melodic shred lead, fade-out' (not broad 'solo').",
        ],
        "hybrid_supporting_context": [
            "Keep one locked BPM clock across hybrid electronic-metal stings and separate clean sub impact from noise-gated guitar transients.",
        ],
        "observed_behavior": (
            "Broad 'solo' exclusions can suppress heavy breakdowns, whereas positive palm-muted chug descriptors + narrow shred-lead exclusions "
            "preserve percussive breakdown focus; Suno strict duration caps upper length without guaranteeing natural cadence."
        ),
        "unverified_explanation": (
            "Hypothesis only (unverified): broad negative tokens like 'solo' may overlap in embedding space with featured instrumental breakdown passages."
        ),
    },
}


def detect_genres(text):
    """Detect positively requested normalized genres in a brief or Style string (excluding negated genres)."""
    return parse_genre_polarity(text)["positive_genres"]


def detect_effects(text):
    """Detect positively requested musical/performance effects from query, brief, or cues."""
    polarity = parse_genre_polarity(text)
    pos_low = (polarity["positive_text"] or "").casefold()
    raw_low = (text or "").casefold()
    matched = []
    for effect_id, spec in EFFECT_PROFILES.items():
        # Match against positive (non-negated) clauses; for short_form_instrumental_breakdown
        # also inspect raw_low ONLY for the explicit 'breakdown with no vocals' phrase.
        search_target = raw_low if effect_id == "short_form_instrumental_breakdown" else pos_low
        hits = [m for pat in spec["patterns"] for m in re.finditer(pat, search_target)]
        if effect_id == "short_form_instrumental_breakdown":
            if re.search(r"\b(?:no|not|avoid)\s+(?:an?\s+)?instrumental\b", raw_low):
                continue
        if any(not re.search(r"\b(?:no|without|avoid|exclude|omit)\s+(?:[a-z-]+\s+){0,2}$", search_target[:m.start()]) for m in hits):
            matched.append(effect_id)
    return matched


def inspect_lyric_vocal_affordances(lyrics, *, target_genres=(), target_effects=()):
    """Inspect draft lyrics for linguistic-to-performance affordance conflicts."""
    conflicts = []
    metrics = {
        "performed_line_count": 0,
        "word_count": 0,
        "mean_words_per_line": 0.0,
        "dominant_word_share": 0.0,
        "plosive_onset_share": 0.0,
        "open_vowel_ending_share": 0.0,
        "pinched_ending_share": 0.0,
        "conversational_marker_count": 0,
        "parenthetical_stage_direction_leaks": [],
    }
    if not isinstance(lyrics, str) or not lyrics.strip():
        return {"metrics": metrics, "conflicts": conflicts}

    for span in PAREN_SPAN_RE.findall(lyrics):
        # A performed emphatic word or phrase is not automatically a stage cue.
        if STAGE_DIRECTION_IN_PARENS_RE.search(span) and not (span.strip().isupper() or re.search(r"[!?]$",span.strip())):
            metrics["parenthetical_stage_direction_leaks"].append(span.strip()[:80])
    if metrics["parenthetical_stage_direction_leaks"]:
        conflicts.append({
            "code": "parenthetical_stage_direction_leak",
            "severity": "error",
            "message": "Stage directions inside (Parentheses) risk being sung aloud; move unsung cues to [Square Brackets] and keep only performed words in parentheses.",
        })

    raw_lines = [
        ln.strip() for ln in lyrics.splitlines()
        if ln.strip() and not BRACKET_LINE_RE.fullmatch(ln)
    ]
    tokenized_lines = [WORD_RE.findall(ln) for ln in raw_lines]
    tokenized_lines = [toks for toks in tokenized_lines if toks]
    if not tokenized_lines:
        return {"metrics": metrics, "conflicts": conflicts}

    all_words = [w.casefold() for toks in tokenized_lines for w in toks]
    counts = Counter(all_words)
    n_lines = len(tokenized_lines)
    n_words = len(all_words)
    mean_wpl = n_words / n_lines
    dom_word, dom_count = counts.most_common(1)[0]
    dom_share = dom_count / n_words
    plosive_onsets = sum(1 for w in all_words if PLOSIVE_INITIAL_RE.search(w))
    end_words = [toks[-1].casefold() for toks in tokenized_lines]
    open_endings = sum(1 for w in end_words if OPEN_VOWEL_ENDING_RE.search(w))
    pinched_endings = sum(1 for w in end_words if PINCHED_ENDING_RE.search(w))
    conv_markers = sum(1 for w in all_words if w in CONVERSATIONAL_PROSE_MARKERS)

    metrics.update({
        "performed_line_count": n_lines,
        "word_count": n_words,
        "mean_words_per_line": round(mean_wpl, 2),
        "dominant_word_share": round(dom_share, 3),
        "plosive_onset_share": round(plosive_onsets / max(1, n_words), 3),
        "open_vowel_ending_share": round(open_endings / max(1, n_lines), 3),
        "pinched_ending_share": round(pinched_endings / max(1, n_lines), 3),
        "conversational_marker_count": conv_markers,
    })

    if n_words >= 4 and dom_share >= 0.55:
        conflicts.append({
            "code": "degenerate_single_word_repetition",
            "severity": "warning",
            "message": (
                f"Single-token repetition dominates lyrics ({dom_share:.0%} identical token share). "
                "Harsh phonemes alone do not establish a compelling performance. Check intentional repetition, phrase contour and realized audio."
            ),
        })

    harsh_context = (
        "extreme_metal_harsh_vocals" in target_effects
        or any(g in ("metal", "thrash") for g in target_genres)
    )
    if harsh_context and (mean_wpl > 11.0 or conv_markers >= 2):
        conflicts.append({
            "code": "conversational_prose_vs_harsh_metal_affordance",
            "severity": "warning",
            "message": (
                "Long conversational/narrative clauses may be harder to fit to the requested harsh delivery. "
                "Consider shorter phrase groups, rhythmic attacks or sectional contrast only when consistent with the intended vocal arrangement."
            ),
        })

    belted_context = any(g in ("opera", "rnb") for g in target_genres)
    if belted_context and metrics["pinched_ending_share"] >= 0.5 and n_lines >= 2:
        conflicts.append({
            "code": "pinched_consonant_closures_on_sustained_vocals",
            "severity": "warning",
            "message": "High share of pinched consonant-cluster line endings fights sustained operatic/R&B vowel projection; land held phrase peaks on open vowels.",
        })

    return {"metrics": metrics, "conflicts": conflicts}


def analyze_genre_conditioning(
    intent,
    *,
    target_genre=None,
    lyrics="",
    style="",
    exclude="",
    model="v6.1",
):
    """Produce the 7-part genre-conditioned compatibility and bridge analysis."""
    combined_text = " ".join(x for x in (intent, target_genre or "", style) if x)
    polarity = parse_genre_polarity(combined_text)
    genres = detect_genres(target_genre) if target_genre else list(polarity["positive_genres"])
    for g in polarity["positive_genres"]:
        if g not in genres:
            genres.append(g)
    excluded_genres = list(polarity["excluded_genres"])
    if exclude:
        ex_pol = parse_genre_polarity(f"exclude {exclude}")
        for eg in ex_pol["excluded_genres"]:
            if eg not in genres and eg not in excluded_genres:
                excluded_genres.append(eg)
    excluded_genres = sorted(set(excluded_genres))
    effects = detect_effects(polarity["positive_text"])

    # Detect cross-genre narrative/vocal friction explicitly described in positive intent
    low_intent = (polarity["positive_text"] or "").casefold()
    if ("country" in genres and any(g in ("metal", "thrash") for g in genres)) and "extreme_metal_harsh_vocals" not in effects:
        if re.search(r"\b(?:growl|scream|harsh|extreme)\b", low_intent):
            effects.append("extreme_metal_harsh_vocals")
    if re.search(r"\bstop(?:\s*,\s*|\s+)stop(?:\s*,\s*|\s+)stop\b", low_intent) and not lyrics:
        lyrics = "stop stop stop stop stop stop"

    affordance_report = inspect_lyric_vocal_affordances(
        lyrics,
        target_genres=genres,
        target_effects=effects,
    )
    conflicts = list(affordance_report["conflicts"])
    low_ex = (exclude or "").casefold()

    exclusions={re.sub(r"^(?:no|without|exclude)\s+","",x.strip()).strip(" .") for x in re.split(r"[,;\n]",low_ex) if x.strip()}
    if "vocal_chops_stabs" in effects and (exclusions & {"vocals","vocal","singing","all vocals","all singing","vocal chops","vocal stabs","synthetic vocal chops"}):
        conflicts.append({
            "code": "exclude_blocks_requested_vocal_stabs",
            "severity": "error",
            "message": "Global Exclude contains 'vocals/singing', which suppresses requested vocal stabs/chops. Exclude 'long sung ballad verses' instead.",
        })
    if "parenthetical_secondary_vocal" in effects and (exclusions & {"ad-libs","adlibs","ad libs","backing vocals","backing vocal","all vocals","vocals","all ad-libs","all backing vocals"}):
        conflicts.append({
            "code": "exclude_blocks_parenthetical_secondary_vocal",
            "severity": "error",
            "message": "Global Exclude suppresses ad-libs/backing vocals while a parenthetical secondary vocal passage is requested.",
        })
    if ("short_form_instrumental_breakdown" in effects or "breakdown" in low_intent) and re.search(r"(?<![\w-])solo(?![\w-])", low_ex) and "shred" not in low_ex and "melodic" not in low_ex:
        conflicts.append({
            "code": "broad_solo_exclusion_risks_breakdown_suppression",
            "severity": "warning",
            "message": "Broad 'solo' in Exclude can suppress heavy breakdowns; replace with narrow 'melodic shred solo, 80s lead guitar' plus positive palm-muted chug descriptors.",
        })
    if ("clean/harsh" in low_intent or "clean and harsh" in low_intent) and re.search(r"\bclean\s+vocals?\b", low_ex):
        conflicts.append({
            "code": "exclude_mutes_clean_partner_in_clean_harsh_contrast",
            "severity": "error",
            "message": "Global Exclude 'clean vocals' applies to the entire track and mutes clean sections in a clean/harsh exchange.",
        })
    if ("country" in genres and any(g in ("metal", "thrash") for g in genres)) and re.search(r"\b(?:three[- ]act|conversational|storytelling)\b", low_intent):
        conflicts.append({
            "code": "genre_idiom_friction_narrative_prose_vs_extreme_metal",
            "severity": "warning",
            "message": (
                "Three-act conversational country narrative syntax and extreme-metal guttural vocals carry conflicting performance affordances. "
                "For deliberate hybrid experimentation, either use sectional voice contrast (conversational clean/gritty verses -> condensed percussive harsh chorus) "
                "or condense narrative beats into visceral rhythmic clauses."
            ),
        })

    effect_analyses = []
    recommended_techniques = []
    hybrid_detected = False

    for eff_id in effects:
        spec = EFFECT_PROFILES[eff_id]
        conv = set(spec["conventional_genres"])
        if not genres or any(g in conv for g in genres):
            rel = "conventional_practice"
            supporting = list(spec["native_supporting_context"])
            techs = list(spec["primary_techniques"])
        else:
            rel = "deliberate_hybrid_experimentation"
            hybrid_detected = True
            supporting = list(spec["hybrid_supporting_context"]) + list(spec["native_supporting_context"][:1])
            techs = list(spec["primary_techniques"]) + list(spec["hybrid_bridge_techniques"])

        for tid in techs:
            if tid not in recommended_techniques:
                recommended_techniques.append(tid)

        effect_analyses.append({
            "1_requested_musical_effect": {
                "effect_id": eff_id,
                "distinction": spec["sub_distinction"],
            },
            "2_conventional_genre_associations": {
                "idiomatic_genres": list(spec["conventional_genres"]),
                "target_genres": genres or ["unspecified"],
                "classification": rel,
            },
            "3_supporting_instruments_production_and_affordances": supporting,
            "4_conflicting_conditioning_signals": [c["message"] for c in conflicts],
            "5_prompt_wording_and_placement": {
                "style_field": (
                    "Declare global backbone genre, BPM/backbeat feel, clean sub vs midrange ownership, and explicit hybrid bridge role."
                    if rel == "deliberate_hybrid_experimentation"
                    else "Declare idiomatic genre pocket, BPM/subdivision, and vocal/instrument ownership."
                ),
                "lyrics_field": "Use separate-line [Section], [Arrangement: ...], [Vocal: ...], and [Vocal Delivery: ...] headers; keep (Parentheses) strictly for performed words/stabs.",
                "exclude_field": "Use narrow targeted exclusions that do not mute the requested effect or partner voice.",
            },
            "6_observed_model_behavior": {
                "summary": spec["observed_behavior"],
                "model_context": model,
                "audio_proven": False,
            },
            "7_unverified_explanations": spec["unverified_explanation"],
        })

    if any(c["code"] == "degenerate_single_word_repetition" for c in conflicts):
        if "tech-prosody-anti-monotony-phrase-contour" not in recommended_techniques:
            recommended_techniques.insert(0, "tech-prosody-anti-monotony-phrase-contour")
    if any(c["code"] in ("conversational_prose_vs_harsh_metal_affordance", "genre_idiom_friction_narrative_prose_vs_extreme_metal") for c in conflicts):
        for tid in ("tech-vocal-performance-lexical-affordance", "tech-lexicon-genre-collocation-register"):
            if tid not in recommended_techniques:
                recommended_techniques.insert(0, tid)

    overall_mode = (
        "contradictory_prompt_constraints"
        if any(c["severity"] == "error" for c in conflicts)
        else (
            "deliberate_hybrid_with_supporting_bridge"
            if hybrid_detected or any(c["code"].startswith("genre_idiom_friction") for c in conflicts)
            else "conventional_idiomatic"
        )
    )

    experiment = None
    if "vocal_chops_stabs" in effects:
        experiment = {
            "protocol_id": "EXP-COND-CHOP-01",
            "execution_status": "designed_not_executed_no_paid_calls",
            "arms": [
                "Arm A (Metal control): Conventional thrash metal + bare vocal stab instruction over continuous guitars.",
                "Arm B (Wording control): Conventional thrash metal + sampler-triggered syllable fragment notation.",
                "Arm C (Hybrid bridge): Thrash metal + localized 2-bar noise-gated/electronic sampler transition with identical vocal stab cue + thrash reset.",
                "Arm D (Native benchmark): Electronic trap + identical vocal stab cue (plus within-genre no-chop negative controls).",
            ],
            "controls": "Hold performed stab syllables, BPM/feel where compatible, model (v6.1), and Variety=0 constant across independent generation calls; score chop realization and core genre retention separately across both sibling takes.",
        }
    elif any(c["code"] in ("conversational_prose_vs_harsh_metal_affordance", "genre_idiom_friction_narrative_prose_vs_extreme_metal") for c in conflicts):
        experiment = {
            "protocol_id": "EXP-AFFORD-METAL-01",
            "execution_status": "designed_not_executed_no_paid_calls",
            "arms": [
                "Arm 1: Conversational narrative lyric + minimal vocal cues over extreme-metal backing.",
                "Arm 2: Conversational narrative lyric + explicit guttural bracket cues over extreme-metal backing.",
                "Arm 3: Matched-theme visceral percussive metal lexicon/collocations + minimal vocal cues over identical backing.",
                "Arm 4: Matched-theme visceral percussive metal lexicon/collocations + explicit guttural bracket cues over identical backing.",
            ],
            "controls": "2x2 factorial on independent v6.1 calls (sibling takes clustered); blind-score harsh vocal authenticity, intelligibility, natural stress, groove, and overall musical quality.",
        }

    return {
        "mode": overall_mode,
        "detected_genres": genres,
        "excluded_genres": excluded_genres,
        "positive_subgenres": polarity["positive_subgenres"],
        "excluded_subgenres": polarity["excluded_subgenres"],
        "detected_effects": effects,
        "effect_conditioning": effect_analyses,
        "affordance_inspection": affordance_report,
        "conflicts": conflicts,
        "recommended_technique_ids": recommended_techniques,
        "proposed_controlled_experiment": experiment,
    }


def compare_timing_paradigms():
    """Contrast structured expressive humanization, random timing jitter, and machine-tight quantization."""
    return {
        "paradigms": {
            "structured_expressive_humanization": {
                "summary": "Intentional, style-governed relational microtiming and dynamic hierarchy among coordinated performers.",
                "beat_relative_offsets": "Systematic directional offsets (e.g., laid-back snare/vocal drawl behind beat 2 & 4 in boom-bap/neo-soul/Atlanta pocket; pushed ahead-of-beat ride/downstrokes in thrash).",
                "performer_coordination": "Tight phase coupling between rhythm-section partners (kick onset locked to bass attack) preserving pocket cohesion.",
                "velocity_and_accent_contour": "Hierarchical metrical accents paired with soft snare/hi-hat ghost notes and dynamic breath swells.",
                "phrase_shape": "Phrase-initial pickup momentum and phrase-final lengthening at syntactic/breath boundaries.",
                "section_dependent_timing": "Relaxed conversational verse pocket tightening into unified downbeat impacts on choruses and half-time breakdowns.",
                "idiomatic_genres": ["boom-bap", "rnb", "soul", "funk", "country", "groove-metal", "alternative-metal"],
                "evidence": "Supported by empirical microrhythm literature (Davies et al. 2013; Madison & Sioros 2014; 2024 Music Perception review showing style- and voicing-contingent effects rather than a universal groove formula).",
            },
            "independent_random_timing_jitter": {
                "summary": "Uncorrelated per-note Gaussian or uniform onset/velocity perturbation around a quantized grid (anti-pattern).",
                "beat_relative_offsets": "Zero systematic pocket direction; random early/late collisions across subdivisions.",
                "performer_coordination": "Uncoupled drift tears kick, snare, and bass attacks apart, smearing low-end transients.",
                "velocity_and_accent_contour": "Unmotivated accent spikes undermine metrical hierarchy.",
                "phrase_shape": "No relationship to breath groups, harmonic tension, or cadence.",
                "section_dependent_timing": "Uniform sloppiness across sections.",
                "idiomatic_genres": [],
                "evidence": "Empirically degrades listener groove ratings compared with both quantized and systematically swung patterns (Davies et al. 2013, Music Perception doi:10.1525/mp.2013.30.5.497).",
            },
            "intentional_machine_tight_quantization": {
                "summary": "Deliberate sample-tight grid alignment and dry gated transient precision serving mechanical or hyper-syncopated genres.",
                "beat_relative_offsets": "Zero-offset quantized 16th/32nd/triplet subdivisions (or programmed deterministic MPC swing percentage).",
                "performer_coordination": "Exact unison transient alignment across kick, sequenced synth bass, or noise-gated polymetric guitar chugs.",
                "velocity_and_accent_contour": "Programmed step-accent precision with abrupt noise-gate silence gaps.",
                "phrase_shape": "Stepped 2/4/8-bar architectural subdivision ramps and hard vacuum stops.",
                "section_dependent_timing": "Locked master clock shifting cleanly between straight 16th builds and Beat-3 half-time drops.",
                "idiomatic_genres": ["industrial", "edm", "techno", "electronic-trap", "polyrhythmic-metal", "deathcore"],
                "evidence": "Genre-defining aesthetic convention where adding loose acoustic-drummer timing variation harms stylistic authenticity.",
            },
        },
        "selection_rule": (
            "Choose structured expressive humanization vs machine-tight quantization by genre and instrument function "
            "(or combine them intentionally across layers, such as laid-back vocal drawl over crisp programmed trap hats); "
            "never request random timing jitter."
        ),
    }


def recommend_timing_profile(genre, *, requested_feel=""):
    """Recommend concrete Style/Arrangement timing descriptors for a genre and feel."""
    g_list = detect_genres(f"{genre} {requested_feel}")
    low = strip_negated_clauses(f"{genre} {requested_feel}").casefold()
    wants_machine = bool(re.search(r"\b(?:machine[- ]tight|quantized|industrial|mechanical|sequenced|djent|polyrhythmic)\b", low))
    wants_human = bool(re.search(r"\b(?:humaniz(?:ed|ation)|live\s+drums?|swung|swing|laid[- ]back|pocket|ghost\s+notes?|ghost\s+hits?|organic|groove[- ]first)\b", low))
    is_house_groove = bool(re.search(r"\b(?:deep\s+house|club\s+house|tech\s+house|melodic\s+house|house)\b", low))

    if wants_machine and wants_human:
        return {
            "paradigm": "layered_contrast_pocket_over_tight_grid",
            "technique_ids": ["tech-groove-structured-humanization", "tech-groove-machine-tight-quantization"],
            "style_descriptor": (
                " Contrast razor-tight quantized industrial/programmed percussion transients on the rhythmic grid "
                "against expressive behind-the-beat vocal/lead phrasing with intentional ghost-note dynamics (avoid sloppy random timing)."
            ).strip(),
        }
    if is_house_groove and wants_human and not wants_machine:
        return {
            "paradigm": "layered_contrast_pocket_over_tight_grid",
            "technique_ids": ["tech-groove-structured-humanization"],
            "style_descriptor": (
                "Tight club kick-to-sub anchor paired with swung 16th hi-hats, velocity-shaped ghost percussion, "
                "and behind-the-beat expressive phrasing (structured groove pocket, not random timing drift)."
            ),
        }
    if wants_machine or any(g in ("industrial", "edm", "electronic-trap") for g in g_list):
        return {
            "paradigm": "intentional_machine_tight_quantization",
            "technique_ids": ["tech-groove-machine-tight-quantization", "tech-groove-halftime-locked-clock"],
            "style_descriptor": (
                "Razor-tight quantized rhythmic grid, dry noise-gated kick and snare transients locked to crisp subdivisions with minimal room decay."
            ),
        }
    return {
        "paradigm": "structured_expressive_humanization",
        "technique_ids": ["tech-groove-structured-humanization"],
        "style_descriptor": (
            "Expressive live-ensemble pocket with systematic beat-relative backbeat feel, subtle snare ghost notes, "
            "tight kick-to-bass coordination, and phrase-shaped dynamic swells (structured pocket, not random timing drift)."
        ),
    }
