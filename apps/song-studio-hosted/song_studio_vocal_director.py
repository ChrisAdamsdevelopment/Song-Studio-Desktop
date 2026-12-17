"""Backend Vocal and Duet Director compiler and evidence-stratified strategy register.

Compiles existing lyrics, vocal cast profiles, section assignments, and performance
patterns into copy-ready Suno Custom Mode Lyrics, Style, and Exclude fields plus an
internal section-assignment manifest and deterministic validation receipt.

Hard invariants:
- Preserves 100% of original performed lyric words, ordering, and intentional
  orthography unless allow_lyric_revision=True with explicit revision_authorization.
- Never emits anonymous "Vocal A / Vocal B" labels in production packages (permitted
  only when allow_anonymous_labels=True for controlled negative-control benchmark arms).
- Never uses global Exclude terms that suppress any active vocalist in the cast.
- Never spends credits, calls external providers, or claims any prompt syntax is
  empirically proven prior to controlled multi-take human-listened audio trials.
"""
import hashlib
import json
import re
from copy import deepcopy
from song_studio_workflow import revision_diff

SKILL_ID = "vocal-duet-director"
VERSION = "1.0.0"

MODELS = ("v6.1", "v6.1-wild", "v6", "v6-wild")
EVIDENCE_TIERS = (
    "official_documented",
    "community_reported",
    "owner_observation",
    "untested_hypothesis",
)
CAST_TYPES = (
    "solo",
    "male_female_duet",
    "two_male_voices",
    "two_female_voices",
    "rap_sung_contrast",
    "clean_harsh_contrast",
)
PERFORMANCE_PATTERNS = (
    "solo_lead",
    "section_handoff",
    "line_by_line_exchange",
    "call_and_response",
    "unison",
    "harmony",
)
ANCHOR_STRATEGIES = (
    "repeated_descriptive_handoff",
    "section_header_only",
    "global_style_only",
    "anonymous_ab_control",
)
PRESET_CATEGORIES = (
    "regional_accent",
    "vocal_delivery",
    "genre_technique",
    "production_profile",
)
_PRESET_ID_RE = re.compile(r"^[a-z][a-z0-9-]{2,79}\Z")
RECOVERY_METHODS = (
    "replace_section",
    "clean_boundary_extend",
    "multitrack_stem_reconstruction",
    "remaster_cross_model_cover",
    "full_regeneration",
)

# Payload boundaries verified against connected Suno MCP schema (SWE-118 / Playbook 7.1).
MAX_TITLE_CHARS = 256
MAX_STYLE_CHARS = 1000
MAX_EXCLUDE_CHARS = 1000
MAX_LYRICS_CHARS = 5000
MAX_CUE_WORDS = 11
WARN_CUE_DENSITY = 14
MAX_CUE_DENSITY = 24

# Evidence-stratified comparison of the six vocal/duet alternatives required for SWE-133.
ALTERNATIVE_COMPARISONS = (
    {
        "id": "alt-1-acoustic-cadence-profiles-vs-anonymous-ab",
        "title": "Distinct register, timbre, cadence and delivery descriptions instead of anonymous A/B labels",
        "official_documented": [
            "Suno Custom Mode and connected MCP audio_create expose at most one global vocal_gender and one single voice_id per call; no multi-voice_id array or reserved 'Vocal A / Vocal B' speaker token exists (src-suno-mcp-official@1, src-suno-v6-official-controls@1, SWE-118).",
            "Suno Help Article 15140993 (2026-12-14) states v6.1 improves vocal clarity, pronunciation, detailed prompt adherence, and duets, without publishing a formal speaker-label grammar or numeric success rate (src-suno-v61-deep-research-20261215@2).",
        ],
        "community_reported": [
            "Systematic r/SunoAI v6 holding-lyrics-constant report observed single bare vocal labels converging to one homogenized default singer, while multi-attribute performer profiles (register, resonance, grain, attack, pocket) differentiated voices more often (src-suno-v6-community-vocal-profile@1).",
            "ChillPanic v6.1 rap tests reported flat, monotonous rap cadence when syllable density and rhythmic pocket are uniform (kb-genre-rap-story-soul-blueprints@1, SWE-120).",
        ],
        "owner_observation": [
            "Owner firsthand observation (2026-12-16): assigning two male rappers with 'Vocal A / Vocal B' instructions frequently fails to produce sufficiently distinct performers.",
            "Owner firsthand contrastive descriptor practice ('breathy yet aggressive', '[Vocal: Raw, Harsh Timbre]' + '[Vocal Delivery: Screamed]') separates surface grain from attack (src-triple7-lyric-observations-20261130@1, src-triple7-style-observations-20261130@1).",
        ],
        "untested_hypothesis": [
            "Whether enforcing >=3-4 orthogonal contrast axes (register + timbre/grain + rhythmic cadence/pocket + consonant delivery) measurably increases blinded listener voice-separation scores for two male rappers in v6.1/v6.1-wild compared with anonymous Vocal A/B tags at Variety=0 (preregistered in VD-EXP-01).",
        ],
        "compiler_policy": "Reject anonymous Vocal A/B, Voice 1/2, or Rapper 1/2 labels in production packages; require >=3 contrasting acoustic/cadence dimensions across multi-voice partners.",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
    {
        "id": "alt-2-complete-section-ownership-vs-line-by-line",
        "title": "Complete-section ownership versus frequent line-by-line exchanges",
        "official_documented": [
            "Suno v6.1 release notes and Help Article 15140993 claim improved section-local [bracket] cue responsiveness and duet behavior, without specifying minimum stable turn length in bars or lines.",
        ],
        "community_reported": [
            "12-Hacks practitioner synthesis (SWE-120 9:30-10:09) reports complete-verse ownership with a shared chorus is more stable against voice drift/swapping than rapid line-by-line alternation.",
            "Suno Zone v6.1 launch video (SWE-119 0:15-1:33) reported 4/4 generations succeeded on an argument duet escalating from section turns to line-by-line alternation, but sample was small (n=4), style changed on Wild, and speakers were not same-gender male rappers.",
        ],
        "owner_observation": [
            "Founder arrangements (All I See Is Red, 190 BPM Thrash) anchor major vocal/energy shifts at clear section headers ([Verse 1], [Verse 2], [Chorus], [Breakdown], [Verse 3]) while using parenthetical call-and-response inside hooks.",
        ],
        "untested_hypothesis": [
            "Exact swap-rate and timbral-bleed degradation curve from 8-line complete-section ownership to 2-line phrase trade-offs to 1-line exchanges for same-gender vs cross-gender casts in v6.1 (preregistered in VD-EXP-02).",
        ],
        "compiler_policy": "Default same-gender casts (especially two_male_voices and two_female_voices) to complete-section ownership or >=2-4 line phrase blocks, flagging 1-line same-gender rapid exchanges as elevated swap/bleed risk and keeping cue counts within coherence budgets.",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
    {
        "id": "alt-3-repeated-descriptive-anchors-at-handoff",
        "title": "Repeated descriptive vocal anchors at each handoff",
        "official_documented": [
            "Suno publishes no closing-tag stack (e.g., [/Voice A] is undocumented) and no persistent variable binding assigning a custom name token in Style to later lyric blocks.",
        ],
        "community_reported": [
            "12-Hacks 'triple reinforcement' (global Style dual-voice declaration + repeated local section vocal descriptors) and Playbook 3.2 positive state-reset headers address soft cue carryover across transitions.",
            "Competing dense-cue caveat: Suno Zone reported ~20 production cues adhered in one v6.1 demo (SWE-119), whereas ChillPanic judged a 12-heterogeneous-cue v6.1 test incoherent with sung telephone cues (SWE-120 33:51-38:07) and community S21 notes verbose brackets risk being sung aloud.",
        ],
        "owner_observation": [
            "Founder paired framing (repeating [Vintage Sample] before and after a passage, repeating explicit [Vocal Delivery: ...] shifts on Verse 1 -> Chorus -> Breakdown -> Verse 3) successfully steered local state transitions without formal closing tags.",
        ],
        "untested_hypothesis": [
            "Whether repeating identical compact (3-6 word) acoustic anchors ([Vocal: ...] + [Vocal Delivery: ...]) at every speaker handoff outperforms global-Style-only or first-appearance-only cues without increasing unwanted sung-instruction leaks (preregistered in VD-EXP-03).",
        ],
        "compiler_policy": "Reuse an immutable, compact 3-6 word acoustic signature per voice at every speaker handoff alongside a dual-persona global Style clause, while enforcing strict cue-word and total-cue-density caps.",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
    {
        "id": "alt-4-alternating-rapper-and-singer-arrangements",
        "title": "Alternating rapper and singer arrangements",
        "official_documented": [
            "Suno Custom Mode conditions jointly on rhythmic/melodic genre descriptors in Style and structural/performance tags in Lyrics; no official comparative benchmark exists for rap/sung vs rap/rap separation.",
        ],
        "community_reported": [
            "Metalcore, nu-metal, hip-hop/R&B, and pop-rap practitioner reports (Playbooks 4.2, 4.4, 5.1) indicate pairing percussive speech/rap verses with sustained melodic sung hooks creates strong structural and pitch-contour separation even when register partially overlaps.",
        ],
        "owner_observation": [
            "Owner observed two male rappers (same vocal action/mode) collapsing under A/B labels, whereas contrasting vocal modes (strained/guttural screams vs fragile/imperfect melodic lines in All I See Is Red) produced clear section-by-section contrast.",
        ],
        "untested_hypothesis": [
            "Magnitude of speaker-separation gain when shifting Partner B from a second male rapper to a melodic singer (or harsh vocalist) on matched bar structure and backing beat in v6.1 (preregistered in VD-EXP-04).",
        ],
        "compiler_policy": "Support dedicated rap_sung_contrast and clean_harsh_contrast cast architectures separating rhythmic speech/rap verses (syllable-varied cadence, dry upfront pocket) from sustained vowel-open melodic or screamed sections.",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
    {
        "id": "alt-5-call-response-unison-harmony-patterns",
        "title": "Call-and-response, unison and harmony as separate performance patterns",
        "official_documented": [
            "Suno Music Glossary and Custom Mode docs reference backing vocals, harmonies, choir, and call-and-response descriptively, without formal syntactic differentiation between simultaneous unison, interval harmony, and sequential answers.",
        ],
        "community_reported": [
            "Practitioner convention (Playbook 3.1, S21) separates [Square Brackets] (unsung meta-cues) from (Parentheses) (literally sung/shouted backing answers); Busy Works Beats v6.1 era sweep (SWE-119) observed smoother stacked R&B harmonies than v6 with occasional residual filter artifacts.",
        ],
        "owner_observation": [
            "Owner firsthand verification in All I See Is Red: 'All I see is (HATE!)' and '(RED! RED! RED! RED! RED!)' under '[Chorus: screamed call and response]' reliably produced distinct secondary shouted responses without singing meta-instructions.",
        ],
        "untested_hypothesis": [
            "Whether v6.1 reliably distinguishes octave/pitch unison cues from third/fifth harmony cues and sequential parenthetical call-and-response on identical chorus lyrics at Variety=0 (preregistered in VD-EXP-05).",
        ],
        "compiler_policy": "Compile call_and_response, unison, and harmony via distinct acoustic headers and strict parentheses validation (parentheses allowed ONLY for actual performed response words, never stage directions; unison specifies pitch-locked dual timbre; harmony specifies primary melody voice + interval harmony voice).",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
    {
        "id": "alt-6-section-replacement-extension-multitrack-recovery",
        "title": "Section replacement, extension and multitrack reconstruction as recovery methods",
        "official_documented": [
            "Suno officially documents Replace Section / section editing, Extend, Cover, Remaster, Voices, Stem Separation (v6.1 FAQ claims reduced stem bleed), and Studio 2.0 multitrack audio/MIDI editing (src-suno-v6-official-controls@1, src-suno-multimodal-midi-studio@1, src-suno-mcp-official@1).",
        ],
        "community_reported": [
            "ChillPanic (03-suno-skills.txt 10:09-15:27) observed Suno's lyric/section edit altering an unintended adjacent pre-chorus alongside the target verse, and noted Extend keep/recreate boundary seams.",
            "Independent v6.1 stem checks (SWE-118, SWE-119) report cleaner vocal and drum AutoSplit stems than v6, while bass/guitar isolation remains imperfect and Studio track generation occasionally adds unrequested drums/reverb.",
        ],
        "owner_observation": [
            "Owner firsthand hybrid & refinement workflows: (1) generate instrumental/backing in Suno and record or comp distinct vocal takes in BandLab/DAW (src-triple7-hybrid-observations-20261130@1); (2) iterative Remaster -> Cross-Model Cover -> Human Listen/Select loop (src-triple7-all-i-see-is-red-refinement-20261201@1).",
        ],
        "untested_hypothesis": [
            "Comparative credit cost, seam smoothness, non-target waveform preservation, and duet-role repair success across Replace Section vs Clean-Boundary Extend vs Two-Pass Voice-Locked Cover + DAW Stem Comping vs Full Regeneration (preregistered in VD-EXP-06 / sp-15).",
        ],
        "compiler_policy": "Mark clean section-start handoff boundaries in section_manifest and emit structured non-destructive recovery plans ranked by failure locus (1-section swap -> Replace Section or Clean-Boundary Extend; persistent same-gender collapse -> Two-Pass Solo-Persona Cover + DAW Stem Reconstruction; whole-mix thinness -> Remaster/Cross-Model Cover).",
        "verification_status": "unproven_pending_authorized_audio_trial",
    },
)


# Canonical multi-axis voice presets covering all six required cast configurations.
# Every voice defines: id, label, gender_hint, register, timbre, action, cadence, delivery, spatial, anchor, delivery_cue.
DEFAULT_CASTS = {
    "solo": [
        {
            "id": "lead",
            "label": "Lead Vocalist",
            "gender_hint": "unspecified",
            "register": "mid-low warm baritone-tenor",
            "timbre": "smoky chest resonance with breathy yet articulate grain",
            "action": "clean dynamic singing",
            "cadence": "conversational pocket phrasing opening into sustained chorus holds",
            "delivery": "restrained close-mic intimacy escalating into urgent chest belt",
            "spatial": "dry centered upfront lead with short dark plate tail",
            "anchor": "Warm smoky mid-low lead vocal",
            "delivery_cue": "Restrained close-mic verse intimacy rising to full chorus belt",
        }
    ],
    "male_female_duet": [
        {
            "id": "voice_1",
            "label": "Low Warm Male Baritone",
            "gender_hint": "male",
            "register": "low resonant baritone",
            "timbre": "weathered warm chest grain with dry woody resonance",
            "action": "clean chest-voice singing",
            "cadence": "unhurried slightly behind-the-beat grounded phrasing",
            "delivery": "steady understated conviction with firm consonant onsets",
            "spatial": "close centered dry mic presence",
            "anchor": "Low warm male baritone",
            "delivery_cue": "Grounded behind-the-beat chest warmth, dry close mic",
        },
        {
            "id": "voice_2",
            "label": "Clear Airy Female Mezzo-Soprano",
            "gender_hint": "female",
            "register": "high agile mezzo-soprano",
            "timbre": "clear airy bell-like tone with light breath shimmer",
            "action": "expressive head-to-mixed belt singing",
            "cadence": "fluid forward-moving legato lines with sustained open vowels",
            "delivery": "bright emotional lift releasing into controlled vibrato",
            "spatial": "open forward presence with subtle stereo air",
            "anchor": "Clear airy female mezzo-soprano",
            "delivery_cue": "Fluid legato lift, bright forward resonance",
        },
    ],
    "two_male_voices": [
        {
            "id": "voice_1",
            "label": "Deep Gravelly Laid-Back Baritone MC",
            "gender_hint": "male",
            "register": "deep heavy bass-baritone",
            "timbre": "gravelly smoky chest rasp with dark weighty low-mid body",
            "action": "deliberate boom-bap rap",
            "cadence": "laid-back behind-the-beat swing with sparse heavy punchline pauses",
            "delivery": "commanding stoic deadpan weight and hard plosive endings",
            "spatial": "bone-dry dead-center close condenser presence",
            "anchor": "Deep gravelly bass-baritone rap",
            "delivery_cue": "Laid-back behind-the-beat weight, dry stoic chest grit",
        },
        {
            "id": "voice_2",
            "label": "High Razor-Crisp Rapid Tenor MC",
            "gender_hint": "male",
            "register": "high forward lyric tenor",
            "timbre": "bright nasal razor-crisp tone with zero low-chest rasp",
            "action": "rapid-fire staccato double-time rap",
            "cadence": "urgent ahead-of-the-beat sixteen-note bursts with sharp cadence flips",
            "delivery": "wired agile animated urgency and clipped consonant precision",
            "spatial": "bright forward upper-mid presence with tight slap reflection",
            "anchor": "High nasal staccato tenor rap",
            "delivery_cue": "Urgent ahead-of-the-beat rapid bursts, bright clipped diction",
        },
    ],
    "two_female_voices": [
        {
            "id": "voice_1",
            "label": "Dark Smoky Contralto",
            "gender_hint": "female",
            "register": "low dark contralto",
            "timbre": "velvety smoky chest-dominant grain with dusky warmth",
            "action": "soulful low-register chest singing",
            "cadence": "laid-back syncopated behind-the-beat pocket phrasing",
            "delivery": "intimate hushed restraint with straight-tone tension",
            "spatial": "close dry warm ribbon-mic intimacy",
            "anchor": "Low smoky dark contralto",
            "delivery_cue": "Laid-back hushed chest warmth, straight-tone tension",
        },
        {
            "id": "voice_2",
            "label": "Bright Crystalline Soprano",
            "gender_hint": "female",
            "register": "high crystalline soprano",
            "timbre": "pure bell-clear head-voice brilliance with zero chest rasp",
            "action": "soaring agile upper-register singing",
            "cadence": "crisp on-the-beat rhythmic lift with long sustained vowel arcs",
            "delivery": "radiant urgent projection opening into shimmering vibrato",
            "spatial": "open airy upper-spectrum presence",
            "anchor": "High bright crystalline soprano",
            "delivery_cue": "Soaring crisp head-voice lift, sustained radiant vowels",
        },
    ],
    "rap_sung_contrast": [
        {
            "id": "voice_1",
            "label": "Percussive Dry Mid-Low Rapper",
            "gender_hint": "male",
            "register": "mid-low baritone",
            "timbre": "dry gritty close-miked chest texture",
            "action": "percussive rhythmic rap",
            "cadence": "tight pocket-locked multisyllabic bars alternating with short punch stops",
            "delivery": "urgent conversational intensity and crisp consonant bite",
            "spatial": "upfront bone-dry centered vocal pocket",
            "anchor": "Dry gritty baritone rap",
            "delivery_cue": "Percussive pocket-locked rap, crisp dry consonant bite",
        },
        {
            "id": "voice_2",
            "label": "Soaring Melodic Chorus Singer",
            "gender_hint": "female",
            "register": "high clear mezzo-soprano",
            "timbre": "silky resonant clean tone with airy harmonic overtones",
            "action": "sustained legato melodic singing",
            "cadence": "broad half-note vowel sustains floating over the beat",
            "delivery": "cathartic emotional belt with warm controlled vibrato",
            "spatial": "wide polished vocal presence with short plate tail",
            "anchor": "Soaring clear mezzo-soprano singing",
            "delivery_cue": "Sustained legato melodic belt, open vowel resonance",
        },
    ],
    "clean_harsh_contrast": [
        {
            "id": "voice_1",
            "label": "Clean Breath-Taut Melodic Singer",
            "gender_hint": "female",
            "register": "mid-high mezzo-soprano",
            "timbre": "clear breathy fragile-to-soaring clean tone",
            "action": "clean melodic chest-to-belt singing",
            "cadence": "measured spacious melodic phrases with sustained open endings",
            "delivery": "tense vulnerable restraint opening into cathartic melodic sustain",
            "spatial": "clear centered clean vocal above the guitars",
            "anchor": "Clear breathy mezzo clean singing",
            "delivery_cue": "Measured melodic sustain, clear emotional lift",
        },
        {
            "id": "voice_2",
            "label": "Deep Harsh False-Cord Screamer",
            "gender_hint": "male",
            "register": "low guttural baritone-bass",
            "timbre": "raw heavily saturated harsh rasp and metallic throat grit",
            "action": "harsh false-cord scream and low growl",
            "cadence": " blunt percussive rhythmic barks locked to kick and snare hits",
            "delivery": "ferocious dry confrontational intensity with abrupt cutoffs",
            "spatial": "aggressive dry forward mid-low punch",
            "anchor": "Low harsh false-cord scream",
            "delivery_cue": "Percussive dry ferocious bark locked to drum hits",
        },
    ],
}

RECOVERY_PLAYBOOK = {
    "replace_section": {
        "method": "replace_section",
        "evidence_tier": "official_documented_feature_with_community_caveat",
        "when_to_use": "90% of the take is strong and only one bounded section (e.g., Verse 2 speaker swap or one garbled line) failed.",
        "known_risks": "Community v6/v6.1 editor walkthroughs (03-suno-skills.txt 10:09-10:48) observed adjacent Pre-Chorus drift when editing a Verse in place.",
        "estimated_calls": 1,
        "estimated_takes": 2,
        "estimated_standard_credits": 10,
    },
    "clean_boundary_extend": {
        "method": "clean_boundary_extend",
        "evidence_tier": "official_documented_feature_with_community_caveat",
        "when_to_use": "Opening section(s) nailed Voice 1, but everything from a clean structural seam (e.g., start of Verse 2 or Bridge) onward swapped or degraded.",
        "known_risks": "Extend preserves audio strictly before the timestamp seam; transition bar requires clean downbeat alignment and explicit positive [Vocal: ...] reset header.",
        "estimated_calls": 1,
        "estimated_takes": 2,
        "estimated_standard_credits": 10,
    },
    "multitrack_stem_reconstruction": {
        "method": "multitrack_stem_reconstruction",
        "evidence_tier": "owner_observation_and_official_studio_stems",
        "when_to_use": "Two same-gender voices repeatedly homogenize in single-pass generation, or 100% deterministic speaker separation is required.",
        "known_risks": "Requires two generation/Cover passes (each locked to one distinct solo persona or creator-recorded vocal in BandLab/DAW) plus stem split and timeline comping; residual stem bleed possible on dense guitars.",
        "estimated_calls": 2,
        "estimated_takes": 4,
        "estimated_standard_credits": 20,
    },
    "remaster_cross_model_cover": {
        "method": "remaster_cross_model_cover",
        "evidence_tier": "owner_observation",
        "when_to_use": "Melody, groove, and turn-taking skeleton work, but vocal conviction, harsh/clean contrast, or drum/mix clarity need refinement (founder All I See Is Red loop).",
        "known_risks": "Over-iterating or low Audio Influence (<50) can wash out raw grit or drift vocal identity; compare each hop directly against parent take.",
        "estimated_calls": 2,
        "estimated_takes": 4,
        "estimated_standard_credits": 20,
    },
    "full_regeneration": {
        "method": "full_regeneration",
        "evidence_tier": "official_documented",
        "when_to_use": "Core tempo, melody, and both vocal personas failed from Bar 1.",
        "known_risks": "Discards entire seed; fix Style contrast axes or lyric syllable density before spending another call.",
        "estimated_calls": 1,
        "estimated_takes": 2,
        "estimated_standard_credits": 10,
    },
}

_ANONYMOUS_LABEL_RE = re.compile(
    r"\b(?:vocal\s*[ab12]|voice\s*[ab12]|singer\s*[ab12]|rapper\s*[ab12]|mc\s*[ab12]|speaker\s*[ab12]|person\s*[ab12])\b",
    re.I,
)
_INLINE_SPEAKER_PREFIX_RE = re.compile(
    r"^\s*(?:vocal\s*[ab12]|voice\s*[ab12]|singer\s*[ab12]|rapper\s*[ab12]|mc\s*[ab12]|speaker\s*[ab12]|male|female|both|all)\s*:\s+\S",
    re.I,
)
_SECTION_HEADER_RE = re.compile(
    r"^\s*\[((?:intro|verse|pre[- ]?chorus|chorus|hook|post[- ]?chorus|bridge|build[- ]?up|build|pre[- ]?drop|drop|breakdown|strip[- ]?back|interlude|instrumental(?:\s+break)?|guitar\s+solo|solo|final\s+chorus|final\s+assault|outro)\b[^\]]*)\]\s*$",
    re.I,
)
_STANDALONE_BRACKET_RE = re.compile(r"^\s*\[([^\[\]\r\n]+)\]\s*$")
_VOCAL_META_BRACKET_RE = re.compile(r"^\s*\[(?:vocal|vocals|vocal\s+delivery|voice)\s*:[^\[\]\r\n]+\]\s*$", re.I)
_PAREN_SPAN_RE = re.compile(r"\(([^()\r\n]+)\)")
_STAGE_DIRECTION_PAREN_RE = re.compile(
    r"^(?:"
    r"(?:softly|quietly|loudly|whisper(?:ed|ing|s)?|scream(?:ed|ing|s)?|shout(?:ed|ing|s)?|spoken|sung|rapped|"
    r"harmony|harmonies|unison|ad[- ]?libs?|backing\s+vocals?|echo(?:ed|es|ing)?|fade\s+out|pause|silence|"
    r"vocal\s*[ab12]|voice\s*[ab12]|rapper\s*[ab12]|singer\s*[ab12]|male\s+voice|female\s+voice)"
    r"|(?:in\s+a\s+\w+\s+voice)|(?:with\s+(?:reverb|delay|echo|grit|rasp))"
    r")$",
    re.I,
)
_WORD_TOKEN_RE = re.compile(r"[^\W_]+(?:['\u2019\-][^\W_]+)*", re.UNICODE)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def compare_vocal_alternatives():
    """Return the evidence-stratified evaluation of all six vocal/duet alternatives."""
    return {
        "skill": SKILL_ID,
        "version": VERSION,
        "evidence_tiers": list(EVIDENCE_TIERS),
        "alternatives": deepcopy(list(ALTERNATIVE_COMPARISONS)),
        "recovery_playbook": deepcopy(RECOVERY_PLAYBOOK),
        "audio_proven": False,
        "notice": (
            "Distinguishes officially documented Suno features, community-reported techniques, "
            "owner firsthand observations, and untested hypotheses. No prompt format is marked "
            "proven prior to controlled multi-take human-listened audio evaluation."
        ),
    }


def _clean_text(value, max_len, field_name, *, allow_empty=False):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    stripped = value.strip()
    if not allow_empty and not stripped:
        raise ValueError(f"{field_name} must be nonempty.")
    if len(stripped) > max_len:
        raise ValueError(f"{field_name} exceeds {max_len} characters.")
    return stripped


def _cue_word_count(bracket_inner):
    return len(re.findall(r"\S+", bracket_inner.strip()))


def normalize_preset_selection(raw, *, allow_anonymous_labels=False):
    """Validate and normalize an optional preset-selection snapshot bound to a vocal package."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("preset_selection must be a mapping when provided.")
    allowed_keys = {"id", "version", "category", "label", "suggested_controls"}
    if set(raw) != allowed_keys:
        raise ValueError("preset_selection requires exact keys: id, version, category, label, suggested_controls.")
    pid = raw.get("id")
    if not isinstance(pid, str) or not _PRESET_ID_RE.fullmatch(pid):
        raise ValueError("Invalid preset_selection.id.")
    ver = raw.get("version")
    if type(ver) is not int or not 1 <= ver <= 100000:
        raise ValueError("preset_selection.version must be a positive integer.")
    cat = raw.get("category")
    if not isinstance(cat, str) or cat not in PRESET_CATEGORIES:
        raise ValueError("Unsupported preset_selection.category.")
    label = _clean_text(raw.get("label", ""), 120, "preset_selection.label")
    if not allow_anonymous_labels and _ANONYMOUS_LABEL_RE.search(label):
        raise ValueError("Anonymous speaker label is not allowed in preset_selection.label.")
    controls_in = raw.get("suggested_controls")
    if not isinstance(controls_in, dict) or not set(controls_in) <= {"style_influence", "weirdness", "variety"}:
        raise ValueError("Invalid preset_selection.suggested_controls.")
    norm_controls = {}
    for key in ("style_influence", "weirdness"):
        if key in controls_in:
            val = controls_in[key]
            if type(val) not in (int, float) or not 0.0 <= float(val) <= 1.0:
                raise ValueError(f"preset_selection.suggested_controls.{key} must be between 0.0 and 1.0.")
            norm_controls[key] = round(float(val), 4)
    if "variety" in controls_in:
        val = controls_in["variety"]
        if type(val) is not int or not 0 <= val <= 100:
            raise ValueError("preset_selection.suggested_controls.variety must be an integer between 0 and 100.")
        norm_controls["variety"] = val
    return {
        "id": pid,
        "version": ver,
        "category": cat,
        "label": label,
        "suggested_controls": norm_controls,
    }


def normalize_voice_profile(raw, *, allow_anonymous_labels=False):
    """Validate and normalize one vocalist profile across acoustic & cadence axes."""
    if not isinstance(raw, dict):
        raise ValueError("Each voice profile must be a mapping.")
    vid = _clean_text(raw.get("id", ""), 40, "voice.id")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_\-]{0,39}", vid):
        raise ValueError(f"Invalid voice id: {vid}")
    label = _clean_text(raw.get("label", vid), 120, "voice.label")
    gender_hint = _clean_text(raw.get("gender_hint", "unspecified"), 24, "voice.gender_hint").lower()
    if gender_hint not in ("male", "female", "nonbinary", "unspecified"):
        raise ValueError(f"Unsupported gender_hint: {gender_hint}")

    register = _clean_text(raw.get("register", ""), 160, f"voice[{vid}].register")
    timbre = _clean_text(raw.get("timbre", ""), 200, f"voice[{vid}].timbre")
    action = _clean_text(raw.get("action", ""), 160, f"voice[{vid}].action")
    cadence = _clean_text(raw.get("cadence", ""), 200, f"voice[{vid}].cadence")
    delivery = _clean_text(raw.get("delivery", ""), 200, f"voice[{vid}].delivery")
    spatial = _clean_text(raw.get("spatial", "close dry upfront presence"), 160, f"voice[{vid}].spatial")
    anchor = _clean_text(raw.get("anchor", f"{register} {action}"), 90, f"voice[{vid}].anchor")
    delivery_cue = _clean_text(
        raw.get("delivery_cue", f"{delivery}, {spatial}"),
        110,
        f"voice[{vid}].delivery_cue",
    )

    if not allow_anonymous_labels:
        for field_name, val in (("label", label), ("anchor", anchor), ("register", register), ("timbre", timbre)):
            if _ANONYMOUS_LABEL_RE.search(val):
                raise ValueError(
                    f"Anonymous A/B or numbered speaker label in voice[{vid}].{field_name} ('{val}') is unreliable; "
                    "specify concrete register, timbre, cadence, and delivery traits instead."
                )

    if _cue_word_count("Vocal: " + anchor) > MAX_CUE_WORDS:
        raise ValueError(f"voice[{vid}].anchor is too verbose for a safe bracket cue; keep to 2-7 descriptive words.")
    if _cue_word_count("Vocal Delivery: " + delivery_cue) > MAX_CUE_WORDS + 3:
        raise ValueError(f"voice[{vid}].delivery_cue is too verbose; keep concise to prevent sung-instruction leaks.")

    return {
        "id": vid,
        "label": label,
        "gender_hint": gender_hint,
        "register": register,
        "timbre": timbre,
        "action": action,
        "cadence": cadence,
        "delivery": delivery,
        "spatial": spatial,
        "anchor": anchor,
        "delivery_cue": delivery_cue,
    }


def _axis_tokens(text):
    stop = {"with", "and", "the", "into", "over", "from", "voice", "vocal", "vocals", "singing", "delivery", "tone"}
    return {w for w in re.findall(r"[a-z0-9\-]+", text.casefold()) if len(w) > 2 and w not in stop}


def measure_cast_contrast(voices):
    """Evaluate acoustic and cadence separation across a vocal cast."""
    if len(voices) <= 1:
        return {
            "multi_voice": False,
            "pair_count": 0,
            "min_contrasting_axes": 4,
            "pairs": [],
            "homogenization_risk": "low",
            "warnings": [],
        }
    pairs = []
    warnings = []
    min_axes = 4
    for i in range(len(voices)):
        for j in range(i + 1, len(voices)):
            a, b = voices[i], voices[j]
            axis_diff = {}
            for axis in ("register", "timbre", "action", "cadence"):
                ta, tb = _axis_tokens(a[axis]), _axis_tokens(b[axis])
                overlap = len(ta & tb) / max(1, len(ta | tb))
                axis_diff[axis] = overlap < 0.45
            contrasting_count = sum(1 for v in axis_diff.values() if v)
            min_axes = min(min_axes, contrasting_count)
            same_gender = (
                a["gender_hint"] != "unspecified"
                and a["gender_hint"] == b["gender_hint"]
            )
            same_action = not axis_diff["action"]
            if same_gender and same_action and contrasting_count < 3:
                risk = "high"
                warnings.append(
                    f"Same-gender/same-mode pair ({a['id']}, {b['id']}) differs on only {contrasting_count}/4 axes; "
                    "high homogenization risk."
                )
            elif contrasting_count < 3:
                risk = "elevated"
                warnings.append(
                    f"Voice pair ({a['id']}, {b['id']}) differs on only {contrasting_count}/4 axes; "
                    "separate register, timbre, action, and cadence."
                )
            elif same_gender and same_action:
                risk = "moderate_same_mode_same_gender"
            else:
                risk = "controlled"
            pairs.append(
                {
                    "voice_a": a["id"],
                    "voice_b": b["id"],
                    "same_gender": same_gender,
                    "contrasting_axes_count": contrasting_count,
                    "axes": axis_diff,
                    "risk": risk,
                }
            )
    overall_risk = (
        "high"
        if any(p["risk"] == "high" for p in pairs)
        else "elevated"
        if any(p["risk"] == "elevated" for p in pairs)
        else "moderate"
        if any(p["risk"].startswith("moderate") for p in pairs)
        else "low"
    )
    return {
        "multi_voice": True,
        "pair_count": len(pairs),
        "min_contrasting_axes": min_axes,
        "pairs": pairs,
        "homogenization_risk": overall_risk,
        "warnings": warnings,
    }


def _is_vocal_only_annotation(detail_text):
    """Return True when a combined '[Section: detail]' suffix describes only vocal delivery."""
    low = detail_text.casefold()
    non_vocal_terms = (
        "kick", "drum", "snare", "cymbal", "guitar", "riff", "chug", "bass",
        "synth", "piano", "tempo", "bpm", "half-time", "halftime", "stop",
        "silence", "drop", "solo", "instrument", "band", "beat", "chord",
    )
    if any(t in low for t in non_vocal_terms):
        return False
    vocal_terms = (
        "vocal", "scream", "whisper", "spoken", "sung", "sing", "rap",
        "harmony", "unison", "call and response", "call-and-response",
        "delivery", "chorus", "chant", "growl", "belt", "falsetto",
    )
    return any(t in low for t in vocal_terms)


def extract_performed_lyrics(lyrics_text):
    """Extract ordered performed lyric lines, non-vocal production cues, and exact word tokens.

    Excludes standalone vocal-direction meta-brackets ([Vocal: ...], [Vocals: ...],
    [Vocal Delivery: ...], [Voice: ...]) and [Section] headers from performed_lines,
    while separately tracking the exact interleaved sequence of section boundaries,
    non-vocal production cues ([Beat: ...], [Tempo: ...], [Transition: ...], [End], etc.),
    and performed lyric lines so non-vocal cue positions are verified 1-to-1.
    """
    if not isinstance(lyrics_text, str):
        raise ValueError("Lyrics must be a string.")
    performed_lines = []
    non_vocal_cues = []
    interleaved_stream = []
    words = []
    for raw_line in lyrics_text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        m_sec = _SECTION_HEADER_RE.match(stripped)
        if m_sec:
            raw_header = m_sec.group(1).strip()
            base_label = raw_header.split(":", 1)[0].strip()
            interleaved_stream.append({"kind": "section", "label": base_label.casefold()})
            if ":" in raw_header:
                inline_detail = raw_header.split(":", 1)[1].strip()
                if inline_detail and not _is_vocal_only_annotation(inline_detail):
                    cue_line = f"[Arrangement: {inline_detail}]"
                    non_vocal_cues.append(cue_line)
                    interleaved_stream.append({"kind": "cue", "text": cue_line})
            continue
        if _STANDALONE_BRACKET_RE.fullmatch(stripped):
            if _VOCAL_META_BRACKET_RE.fullmatch(stripped):
                continue
            non_vocal_cues.append(stripped)
            interleaved_stream.append({"kind": "cue", "text": stripped})
            continue
        performed_lines.append(stripped)
        interleaved_stream.append({"kind": "lyric", "text": stripped})
        words.extend(_WORD_TOKEN_RE.findall(stripped))
    return {
        "performed_lines": performed_lines,
        "non_vocal_cues": non_vocal_cues,
        "interleaved_stream": interleaved_stream,
        "words": words,
        "line_count": len(performed_lines),
        "cue_count": len(non_vocal_cues),
        "word_count": len(words),
        "lines_sha256": digest(performed_lines),
        "words_sha256": digest(words),
        "stream_sha256": digest(interleaved_stream),
    }


def verify_lyric_preservation(source_lyrics, compiled_lyrics, *, allow_lyric_revision=False, revision_authorization=""):
    """Verify every original performed lyric word, line, and non-vocal cue position survived unchanged."""
    before = extract_performed_lyrics(source_lyrics)
    after = extract_performed_lyrics(compiled_lyrics)
    exact_lines = before["performed_lines"] == after["performed_lines"]
    exact_words = before["words"] == after["words"]
    exact_cues = before["non_vocal_cues"] == after["non_vocal_cues"]
    source_has_sections = any(x["kind"] == "section" for x in before["interleaved_stream"])
    if source_has_sections:
        exact_stream = before["interleaved_stream"] == after["interleaved_stream"]
    else:
        exact_stream = (
            [x for x in before["interleaved_stream"] if x["kind"] != "section"]
            == [x for x in after["interleaved_stream"] if x["kind"] != "section"]
        )
    diff_info = None
    if not allow_lyric_revision:
        if not exact_lines or not exact_words or not exact_cues or not exact_stream:
            raise ValueError(
                "Lyric and production-cue preservation check failed: compiled package altered performed words, "
                "lines, or relative non-vocal cue positions without explicit revision authorization."
            )
        auth_status = "strict_verbatim_preserved"
    else:
        if not exact_cues:
            raise ValueError("Non-vocal production cues must retain exact order and text during vocal compilation.")
        if not isinstance(revision_authorization, str) or len(revision_authorization.strip()) < 12:
            raise ValueError("Explicit revision_authorization rationale (>=12 chars) is required when allow_lyric_revision=True.")
        auth_status = "authorized_revision"
        if not exact_lines or not exact_words:
            diff_info = revision_diff("\n".join(before["performed_lines"]), "\n".join(after["performed_lines"]))
    return {
        "exact_lines_preserved": exact_lines,
        "exact_words_preserved": exact_words,
        "exact_non_vocal_cues_preserved": exact_cues,
        "exact_cue_positions_preserved": exact_stream,
        "source_line_count": before["line_count"],
        "compiled_line_count": after["line_count"],
        "non_vocal_cue_count": after["cue_count"],
        "source_word_count": before["word_count"],
        "compiled_word_count": after["word_count"],
        "source_words_sha256": before["words_sha256"],
        "compiled_words_sha256": after["words_sha256"],
        "source_lines_sha256": before["lines_sha256"],
        "compiled_lines_sha256": after["lines_sha256"],
        "source_stream_sha256": before["stream_sha256"],
        "compiled_stream_sha256": after["stream_sha256"],
        "revision_authorized": bool(allow_lyric_revision),
        "authorization_status": auth_status,
        "performed_diff": diff_info,
    }


def inspect_lyric_hazards(lyrics_text, *, allow_anonymous_labels=False):
    """Detect sung-instruction hazards: parenthetical stage directions, inline speaker prefixes, verbose brackets."""
    parenthetical_hazards = []
    inline_speaker_hazards = []
    verbose_brackets = []
    anonymous_brackets = []
    bracket_count = 0

    for line_no, raw_line in enumerate(lyrics_text.splitlines(), 1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        m_br = _STANDALONE_BRACKET_RE.fullmatch(stripped)
        if m_br:
            bracket_count += 1
            inner = m_br.group(1).strip()
            if _cue_word_count(inner) > MAX_CUE_WORDS + 4:
                verbose_brackets.append({"line": line_no, "cue": stripped})
            if not allow_anonymous_labels and _ANONYMOUS_LABEL_RE.search(inner):
                anonymous_brackets.append({"line": line_no, "cue": stripped})
            continue
        if _INLINE_SPEAKER_PREFIX_RE.match(stripped):
            inline_speaker_hazards.append({"line": line_no, "text": stripped})
        for span in _PAREN_SPAN_RE.findall(stripped):
            clean_span = " ".join(span.strip().split())
            if _STAGE_DIRECTION_PAREN_RE.fullmatch(clean_span):
                parenthetical_hazards.append({"line": line_no, "parenthetical": f"({span})"})

    return {
        "bracket_cue_count": bracket_count,
        "parenthetical_stage_directions": parenthetical_hazards,
        "inline_speaker_prefixes": inline_speaker_hazards,
        "verbose_brackets": verbose_brackets,
        "anonymous_brackets": anonymous_brackets,
        "dense_cue_warning": bracket_count > WARN_CUE_DENSITY,
        "exceeds_cue_cap": bracket_count > MAX_CUE_DENSITY,
    }


def parse_lyric_sections(lyrics_text):
    """Parse existing user lyrics into ordered sections preserving exact mid-section cue positions.

    Each section contains an ordered `items` list of `{"kind": "lyric", "text": ...}`
    and `{"kind": "cue", "text": ...}` entries so non-vocal production instructions
    ([Beat: ...], [Tempo: ...], [Transition: ...], [Vintage Sample], [End], etc.)
    stay at their exact position before, between, or after lyric lines. Only
    conflicting standalone vocal-direction tags ([Vocal: ...], [Vocals: ...],
    [Vocal Delivery: ...], [Voice: ...]) are stripped for replacement.
    """
    if not isinstance(lyrics_text, str) or not lyrics_text.strip():
        raise ValueError("Provide nonempty lyrics to compile vocal direction.")

    lines = lyrics_text.splitlines()
    has_explicit_headers = any(_SECTION_HEADER_RE.match(line) for line in lines)

    if not has_explicit_headers:
        stanzas = []
        current_items = []
        for raw_line in lines:
            stripped = raw_line.strip()
            if not stripped:
                if current_items:
                    stanzas.append(current_items)
                    current_items = []
                continue
            if _STANDALONE_BRACKET_RE.fullmatch(stripped):
                if not _VOCAL_META_BRACKET_RE.fullmatch(stripped):
                    current_items.append({"kind": "cue", "text": stripped})
            else:
                current_items.append({"kind": "lyric", "text": stripped})
        if current_items:
            stanzas.append(current_items)
        sections = []
        for idx, items in enumerate(stanzas, 1):
            lyric_lines = [x["text"] for x in items if x["kind"] == "lyric"]
            sections.append(
                {
                    "index": idx - 1,
                    "label": f"Verse {idx}",
                    "items": items,
                    "lyric_lines": lyric_lines,
                }
            )
        if not sections or not any(s["lyric_lines"] for s in sections):
            raise ValueError("Lyrics contain no singable or performable lines.")
        return sections

    sections = []
    current = None
    pre_header_items = []

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue
        m_sec = _SECTION_HEADER_RE.match(stripped)
        if m_sec:
            if pre_header_items:
                sections.append(
                    {
                        "index": len(sections),
                        "label": "Intro",
                        "items": pre_header_items,
                        "lyric_lines": [x["text"] for x in pre_header_items if x["kind"] == "lyric"],
                    }
                )
                pre_header_items = []
            raw_header = m_sec.group(1).strip()
            clean_label = raw_header.split(":", 1)[0].strip()
            initial_items = []
            if ":" in raw_header:
                inline_detail = raw_header.split(":", 1)[1].strip()
                if inline_detail and not _is_vocal_only_annotation(inline_detail):
                    initial_items.append({"kind": "cue", "text": f"[Arrangement: {inline_detail}]"})
            current = {
                "index": len(sections),
                "label": clean_label,
                "items": initial_items,
                "lyric_lines": [],
            }
            sections.append(current)
            continue

        if _STANDALONE_BRACKET_RE.fullmatch(stripped):
            if _VOCAL_META_BRACKET_RE.fullmatch(stripped):
                continue
            item = {"kind": "cue", "text": stripped}
            if current is None:
                pre_header_items.append(item)
            else:
                current["items"].append(item)
            continue

        item = {"kind": "lyric", "text": stripped}
        if current is None:
            pre_header_items.append(item)
        else:
            current["items"].append(item)
            current["lyric_lines"].append(stripped)

    if pre_header_items:
        sections.append(
            {
                "index": len(sections),
                "label": "Verse 1",
                "items": pre_header_items,
                "lyric_lines": [x["text"] for x in pre_header_items if x["kind"] == "lyric"],
            }
        )

    if not any(s["lyric_lines"] for s in sections):
        raise ValueError("Lyrics contain section tags but zero performable lyric lines.")
    return sections


def _check_exclude_conflicts(exclude_text, voices, cast_type):
    """Fail closed if global Exclude mutes or suppresses any active vocalist in the cast."""
    low = exclude_text.casefold()
    genders = {v["gender_hint"] for v in voices}
    actions_blob = " ".join(v["action"] + " " + v["timbre"] + " " + v["delivery"] for v in voices).casefold()

    if re.search(r"\b(?:all\s+vocals|no\s+vocals|vocals|singing)\b", low) and not re.search(
        r"\b(?:crowd\s+vocals|gang\s+vocals|chipmunk\s+vocals|auto[- ]?tuned\s+vocals|background\s+vocals)\b",
        low,
    ):
        raise ValueError("Global Exclude suppresses vocals on a vocal song.")

    if "male" in genders and re.search(r"\bmale\s+(?:vocals?|voice|singer|rap(?:per)?)\b", low):
        raise ValueError("Global Exclude contains 'male vocals/voice', which suppresses an active male cast member across the entire track.")
    if "female" in genders and re.search(r"\bfemale\s+(?:vocals?|voice|singer|rap(?:per)?)\b", low):
        raise ValueError("Global Exclude contains 'female vocals/voice', which suppresses an active female cast member across the entire track.")
    if re.search(r"\b(?:scream|growl|harsh)\w*\b", actions_blob) and re.search(
        r"\b(?:scream(?:ed|ing|s)?|harsh\s+vocals?|growl(?:ed|ing|s)?)\b", low
    ):
        raise ValueError("Global Exclude suppresses harsh/screamed vocals needed by an active cast member.")
    if re.search(r"\brap\b", actions_blob) and re.search(r"\b(?:rap|rapping|hip[- ]?hop\s+vocals?)\b", low):
        raise ValueError("Global Exclude suppresses rap delivery needed by an active cast member.")
    if cast_type != "solo" and len(voices) > 1 and re.search(r"\bduets?\b", low):
        raise ValueError("Global Exclude suppresses duets on a multi-voice arrangement.")


def _default_assignment_for_section(sec_idx, verse_ordinal, section_label, cast_type, voices):
    """Sensible musician defaults when per-section assignments are omitted."""
    if len(voices) == 1:
        return {"pattern": "solo_lead", "primary_voice": voices[0]["id"]}

    v1, v2 = voices[0]["id"], voices[1]["id"]
    low_label = section_label.casefold()
    is_chorus = any(k in low_label for k in ("chorus", "hook", "refrain"))
    is_bridge_or_break = any(k in low_label for k in ("bridge", "breakdown", "drop", "outro", "final"))

    if cast_type == "rap_sung_contrast":
        if is_chorus:
            return {"pattern": "solo_lead", "primary_voice": v2}
        if is_bridge_or_break:
            return {"pattern": "call_and_response", "primary_voice": v1, "secondary_voice": v2}
        return {"pattern": "solo_lead", "primary_voice": v1}

    if cast_type == "clean_harsh_contrast":
        if "breakdown" in low_label or "drop" in low_label:
            return {"pattern": "solo_lead", "primary_voice": v2}
        if is_chorus:
            return {"pattern": "call_and_response", "primary_voice": v1, "secondary_voice": v2}
        return {"pattern": "section_handoff", "primary_voice": v1 if verse_ordinal % 2 == 0 else v2}

    if is_chorus:
        return {"pattern": "harmony", "primary_voice": v1, "secondary_voice": v2}
    if is_bridge_or_break:
        return {"pattern": "line_by_line_exchange", "primary_voice": v1, "secondary_voice": v2, "turn_lines": 2}
    return {"pattern": "section_handoff", "primary_voice": v1 if verse_ordinal % 2 == 0 else v2}


def _build_vocal_style_clause(cast_type, voices, section_manifest):
    patterns_used = {s["pattern"] for s in section_manifest}
    if len(voices) == 1:
        v = voices[0]
        return (
            f"{v['register']} lead vocal with {v['timbre']}, {v['action']}, "
            f"{v['cadence']}, {v['delivery']}, {v['spatial']}"
        )

    v1, v2 = voices[0], voices[1]
    interaction_bits = []
    if "section_handoff" in patterns_used or "solo_lead" in patterns_used:
        interaction_bits.append("distinct section-by-section vocal handoffs")
    if "line_by_line_exchange" in patterns_used:
        interaction_bits.append("back-and-forth vocal exchanges")
    if "call_and_response" in patterns_used:
        interaction_bits.append("interlocking call-and-response answers")
    if "unison" in patterns_used:
        interaction_bits.append("octave-locked unison hooks")
    if "harmony" in patterns_used:
        interaction_bits.append("two-part harmony choruses")
    interaction = ", ".join(interaction_bits) or "distinct dual-vocal contrast"

    return (
        f"contrasting dual-vocal arrangement pairing a {v1['register']} ({v1['timbre']}, {v1['action']}, {v1['cadence']}) "
        f"against a {v2['register']} ({v2['timbre']}, {v2['action']}, {v2['cadence']}); "
        f"{interaction}; clear speaker separation"
    )


def _strip_existing_vocal_clauses(existing_style):
    """Preserve all non-vocal musical/production clauses from an existing Style string."""
    if not isinstance(existing_style, str) or not existing_style.strip():
        return []
    # Never carry over legacy 'Arrangement plan:' metadata inside Style.
    cleaned = re.sub(r"(?:^|;)\s*Arrangement plan:[^;]*", "", existing_style, flags=re.I)
    kept = []
    for raw_part in cleaned.split(";"):
        part = raw_part.strip()
        if not part:
            continue
        low = part.casefold()
        if (
            low.startswith("contrasting dual-vocal arrangement pairing ")
            or low in ("clear speaker separation", "distinct dual-vocal contrast")
            or (" lead vocal with " in low and low.count(",") >= 3)
            or any(
                low.startswith(prefix)
                for prefix in (
                    "distinct section-by-section vocal handoffs",
                    "back-and-forth vocal exchanges",
                    "interlocking call-and-response answers",
                    "octave-locked unison hooks",
                    "two-part harmony choruses",
                )
            )
        ):
            continue
        kept.append(part)
    return kept


def compile_vocal_direction(
    *,
    title,
    lyrics,
    revised_lyrics=None,
    cast_type="male_female_duet",
    voices=None,
    section_assignments=None,
    musical_style=None,
    existing_style="",
    exclude="",
    forbidden_style_terms=None,
    model="v6.1",
    duration=None,
    anchor_strategy="repeated_descriptive_handoff",
    single_singer_multi_mode=False,
    allow_lyric_revision=False,
    revision_authorization="",
    allow_anonymous_labels=False,
    allow_low_contrast=False,
    preset_selection=None,
):
    """Compile lyrics, vocal cast, and section assignments into a verified Suno package."""
    clean_title = _clean_text(title, MAX_TITLE_CHARS, "title")
    norm_preset = normalize_preset_selection(preset_selection, allow_anonymous_labels=allow_anonymous_labels)
    if cast_type not in CAST_TYPES:
        raise ValueError(f"Unsupported cast_type: {cast_type}")
    if model not in MODELS:
        raise ValueError(f"Unsupported Suno model: {model}")
    if anchor_strategy not in ANCHOR_STRATEGIES:
        raise ValueError(f"Unsupported anchor_strategy: {anchor_strategy}")
    if anchor_strategy == "anonymous_ab_control" and not allow_anonymous_labels:
        raise ValueError("anonymous_ab_control is restricted to controlled benchmark negative-control arms.")
    if duration is not None and (type(duration) is not int or not 15 <= duration <= 360):
        raise ValueError("duration must be an integer between 15 and 360 seconds when provided.")

    raw_voices = deepcopy(DEFAULT_CASTS[cast_type]) if voices is None else voices
    if not isinstance(raw_voices, list) or not 1 <= len(raw_voices) <= 4:
        raise ValueError("voices must contain between 1 and 4 vocalist profiles.")
    if cast_type == "solo" and len(raw_voices) != 1:
        raise ValueError("solo cast_type requires exactly 1 voice profile.")
    if cast_type != "solo" and not single_singer_multi_mode and len(raw_voices) < 2:
        raise ValueError(f"{cast_type} requires at least 2 distinct voice profiles unless single_singer_multi_mode=True.")

    norm_voices = [normalize_voice_profile(v, allow_anonymous_labels=allow_anonymous_labels) for v in raw_voices]
    voice_by_id = {}
    for idx, v in enumerate(norm_voices):
        if v["id"] in voice_by_id:
            raise ValueError(f"Duplicate voice id: {v['id']}")
        v["slot_letter"] = chr(ord("A") + idx)
        voice_by_id[v["id"]] = v

    contrast = measure_cast_contrast(norm_voices)
    if (
        contrast["multi_voice"]
        and not single_singer_multi_mode
        and not allow_low_contrast
        and contrast["min_contrasting_axes"] < 3
    ):
        raise ValueError(
            "Multi-voice cast has insufficient acoustic separation (<3 contrasting axes across register, timbre, "
            "action, cadence); differentiate voices to avoid performer homogenization."
        )

    if revised_lyrics is not None and not allow_lyric_revision:
        raise ValueError("revised_lyrics requires allow_lyric_revision=True and explicit revision_authorization.")
    working_lyrics = lyrics if revised_lyrics is None else revised_lyrics

    input_hazards = inspect_lyric_hazards(working_lyrics, allow_anonymous_labels=allow_anonymous_labels)
    if input_hazards["parenthetical_stage_directions"]:
        bad = input_hazards["parenthetical_stage_directions"][0]
        raise ValueError(
            f"Parenthetical stage direction {bad['parenthetical']} on line {bad['line']} risks being sung aloud; "
            "use [Square Brackets] for meta-directions and (Parentheses) only for sung/shouted words."
        )
    if input_hazards["inline_speaker_prefixes"]:
        bad = input_hazards["inline_speaker_prefixes"][0]
        raise ValueError(
            f"Inline speaker prefix on line {bad['line']} ('{bad['text']}') risks being vocalized as lyrics; "
            "assign speakers through section_assignments and standalone [Vocal: ...] cues."
        )

    parsed_sections = parse_lyric_sections(working_lyrics)
    assignments_in = section_assignments or []
    if not isinstance(assignments_in, list):
        raise ValueError("section_assignments must be a list when provided.")

    def _resolve_assignment(sec_idx, verse_ord, sec_label):
        for item in assignments_in:
            if not isinstance(item, dict):
                raise ValueError("Each section assignment must be a mapping.")
            if item.get("section_index") == sec_idx:
                return item
        for item in assignments_in:
            if isinstance(item.get("section"), str) and item["section"].strip().casefold() == sec_label.casefold():
                return item
        return _default_assignment_for_section(sec_idx, verse_ord, sec_label, cast_type, norm_voices)

    def _voice_header_lines(voice_obj, *, include_delivery=True, reset_from_prior=False):
        if anchor_strategy == "global_style_only":
            return []
        if anchor_strategy == "anonymous_ab_control":
            return [f"[Vocal: Vocal {voice_obj['slot_letter']}]"]
        lines_out = [f"[Vocal: {voice_obj['anchor']}]"]
        if include_delivery or reset_from_prior:
            lines_out.append(f"[Vocal Delivery: {voice_obj['delivery_cue']}]")
        return lines_out

    compiled_blocks = []
    section_manifest = []
    seen_voices = set()
    previous_active_voice = None
    warnings = list(contrast["warnings"])
    verse_ordinal = 0

    for sec in parsed_sections:
        sec_idx = sec["index"]
        sec_label = sec["label"]
        low_sec = sec_label.casefold()
        is_verse_like = not any(
            k in low_sec for k in ("chorus", "hook", "refrain", "bridge", "breakdown", "drop", "intro", "outro", "interlude", "solo")
        )
        s_lines = list(sec["lyric_lines"])
        spec = _resolve_assignment(sec_idx, verse_ordinal, sec_label)
        if is_verse_like:
            verse_ordinal += 1
        pattern = spec.get("pattern", "solo_lead")
        if pattern not in PERFORMANCE_PATTERNS:
            raise ValueError(f"Unsupported performance pattern '{pattern}' on section '{sec_label}'.")

        primary_id = spec.get("primary_voice", norm_voices[0]["id"])
        if primary_id not in voice_by_id:
            raise ValueError(f"Unknown primary_voice '{primary_id}' on section '{sec_label}'.")
        primary = voice_by_id[primary_id]

        secondary_id = spec.get("secondary_voice")
        if pattern in ("line_by_line_exchange", "call_and_response", "unison", "harmony"):
            if len(norm_voices) < 2 and not single_singer_multi_mode:
                raise ValueError(f"Pattern '{pattern}' requires two voices.")
            if secondary_id is None:
                secondary_id = next((v["id"] for v in norm_voices if v["id"] != primary_id), primary_id)
            if secondary_id not in voice_by_id:
                raise ValueError(f"Unknown secondary_voice '{secondary_id}' on section '{sec_label}'.")
        secondary = voice_by_id[secondary_id] if secondary_id else None

        sec_items = [dict(it) for it in sec["items"]]
        injected = spec.get("inject_responses")
        if injected:
            if not allow_lyric_revision:
                raise ValueError(
                    "inject_responses cannot add new parenthetical words unless allow_lyric_revision=True."
                )
            if not isinstance(injected, list) or any(not isinstance(x, str) or not x.strip() for x in injected):
                raise ValueError("inject_responses must be a list of nonempty sung response strings.")
            updated_lines = []
            lyr_cursor = 0
            for it in sec_items:
                if it["kind"] != "lyric":
                    continue
                base_line = it["text"]
                if lyr_cursor < len(injected):
                    resp_clean = injected[lyr_cursor].strip()
                    if not (resp_clean.startswith("(") and resp_clean.endswith(")")):
                        resp_clean = f"({resp_clean})"
                    check_h = inspect_lyric_hazards(resp_clean, allow_anonymous_labels=allow_anonymous_labels)
                    if check_h["parenthetical_stage_directions"]:
                        raise ValueError("inject_responses must contain performable words, never stage directions.")
                    base_line = f"{base_line} {resp_clean}"
                    it["text"] = base_line
                updated_lines.append(base_line)
                lyr_cursor += 1
            s_lines = updated_lines

        block_lines = [f"[{sec_label}]"]

        reset_needed = previous_active_voice is not None and previous_active_voice != primary_id
        turns_recorded = []

        if not s_lines:
            for it in sec_items:
                block_lines.append(it["text"])
            turns_recorded.append({"voice_ids": [], "line_count": 0, "mode": "instrumental_break"})
        elif pattern in ("solo_lead", "section_handoff"):
            emit_cue = (
                anchor_strategy != "global_style_only"
                and (
                    anchor_strategy != "section_header_only"
                    or primary_id not in seen_voices
                    or reset_needed
                )
            )
            if emit_cue:
                block_lines.extend(_voice_header_lines(primary, include_delivery=True, reset_from_prior=reset_needed))
            seen_voices.add(primary_id)
            for it in sec_items:
                block_lines.append(it["text"])
            previous_active_voice = primary_id
            turns_recorded.append({"voice_ids": [primary_id], "line_count": len(s_lines), "mode": pattern})

        elif pattern == "line_by_line_exchange":
            turn_size = spec.get("turn_lines", 2)
            if type(turn_size) is not int or not 1 <= turn_size <= 16:
                raise ValueError("turn_lines must be an integer between 1 and 16.")
            if (
                turn_size == 1
                and primary["gender_hint"] != "unspecified"
                and primary["gender_hint"] == secondary["gender_hint"]
            ):
                warnings.append(
                    f"Section '{sec_label}' uses 1-line rapid exchanges between two {primary['gender_hint']} voices; "
                    "2-4 line phrase blocks or complete-section ownership reduce voice-swap risk."
                )
            order = [primary, secondary]
            lyr_idx = 0
            current_turn_count = 0
            current_turn_speaker = None
            for it in sec_items:
                if it["kind"] == "cue":
                    block_lines.append(it["text"])
                    continue
                if lyr_idx % turn_size == 0:
                    if current_turn_speaker is not None and current_turn_count > 0:
                        turns_recorded.append(
                            {"voice_ids": [current_turn_speaker["id"]], "line_count": current_turn_count, "mode": "turn_exchange"}
                        )
                    turn_idx = lyr_idx // turn_size
                    speaker = order[turn_idx % 2]
                    current_turn_speaker = speaker
                    current_turn_count = 0
                    if turn_idx > 0 and anchor_strategy == "repeated_descriptive_handoff":
                        block_lines.append("")
                    if anchor_strategy == "repeated_descriptive_handoff":
                        block_lines.extend(_voice_header_lines(speaker, include_delivery=(turn_idx < 2)))
                    elif anchor_strategy == "anonymous_ab_control":
                        block_lines.extend(_voice_header_lines(speaker, include_delivery=False))
                    elif anchor_strategy == "section_header_only" and turn_idx == 0:
                        block_lines.append(f"[Vocal: {primary['anchor']} alternating with {secondary['anchor']}]")
                    seen_voices.add(speaker["id"])
                    previous_active_voice = speaker["id"]
                block_lines.append(it["text"])
                current_turn_count += 1
                lyr_idx += 1
            if current_turn_speaker is not None and current_turn_count > 0:
                turns_recorded.append(
                    {"voice_ids": [current_turn_speaker["id"]], "line_count": current_turn_count, "mode": "turn_exchange"}
                )

        elif pattern == "call_and_response":
            has_inline_parens = any(_PAREN_SPAN_RE.search(line) for line in s_lines)
            if anchor_strategy == "anonymous_ab_control":
                block_lines.append(
                    f"[Vocal: Vocal {primary['slot_letter']} call with Vocal {secondary['slot_letter']} response]"
                )
            elif anchor_strategy != "global_style_only":
                block_lines.append(f"[Vocal: {primary['anchor']} lead with {secondary['anchor']} answers]")
                block_lines.append(
                    "[Vocal Delivery: Call-and-response interplay; parenthetical words shouted or sung by second voice]"
                    if has_inline_parens
                    else f"[Vocal Delivery: {primary['delivery_cue']}]"
                )
            if has_inline_parens or len(s_lines) == 1:
                for it in sec_items:
                    block_lines.append(it["text"])
                turns_recorded.append(
                    {
                        "voice_ids": [primary_id, secondary["id"]],
                        "line_count": len(s_lines),
                        "mode": "inline_parenthetical_response" if has_inline_parens else "single_line_call",
                    }
                )
            else:
                lyr_idx = 0
                for it in sec_items:
                    if it["kind"] == "cue":
                        block_lines.append(it["text"])
                        continue
                    speaker = primary if lyr_idx % 2 == 0 else secondary
                    if anchor_strategy == "repeated_descriptive_handoff" and lyr_idx > 0:
                        block_lines.append(f"[Vocal: {speaker['anchor']}]")
                    block_lines.append(it["text"])
                    turns_recorded.append(
                        {
                            "voice_ids": [speaker["id"]],
                            "line_count": 1,
                            "mode": "call" if lyr_idx % 2 == 0 else "response",
                        }
                    )
                    lyr_idx += 1
            seen_voices.update((primary_id, secondary["id"]))
            previous_active_voice = secondary["id"]

        elif pattern == "unison":
            if anchor_strategy == "anonymous_ab_control":
                block_lines.append(f"[Vocal: Vocal {primary['slot_letter']} and Vocal {secondary['slot_letter']} unison]")
            elif anchor_strategy != "global_style_only":
                block_lines.append(f"[Vocal: {primary['anchor']} and {secondary['anchor']} octave unison]")
                block_lines.append("[Vocal Delivery: Tightly pitch-locked simultaneous dual-lead unison]")
            for it in sec_items:
                block_lines.append(it["text"])
            seen_voices.update((primary_id, secondary["id"]))
            previous_active_voice = "unison:" + primary_id + "+" + secondary["id"]
            turns_recorded.append(
                {"voice_ids": [primary_id, secondary["id"]], "line_count": len(s_lines), "mode": "unison"}
            )

        elif pattern == "harmony":
            interval = _clean_text(spec.get("harmony_interval", "third and fifth"), 40, "harmony_interval")
            if anchor_strategy == "anonymous_ab_control":
                block_lines.append(
                    f"[Vocal: Vocal {primary['slot_letter']} lead with Vocal {secondary['slot_letter']} harmony]"
                )
            elif anchor_strategy != "global_style_only":
                block_lines.append(f"[Vocal: {primary['anchor']} lead with {secondary['anchor']} harmony]")
                block_lines.append(f"[Vocal Delivery: Primary melody upfront with tight {interval} vocal harmony]")
            for it in sec_items:
                block_lines.append(it["text"])
            seen_voices.update((primary_id, secondary["id"]))
            previous_active_voice = "harmony:" + primary_id + "+" + secondary["id"]
            turns_recorded.append(
                {
                    "voice_ids": [primary_id, secondary["id"]],
                    "line_count": len(s_lines),
                    "mode": "harmony",
                    "harmony_interval": interval,
                }
            )

        compiled_blocks.append("\n".join(block_lines))
        sec_words = sum(len(_WORD_TOKEN_RE.findall(line)) for line in s_lines)
        section_manifest.append(
            {
                "section_index": sec_idx,
                "section_label": sec_label,
                "pattern": pattern,
                "primary_voice": primary_id,
                "secondary_voice": secondary["id"] if secondary else None,
                "line_count": len(s_lines),
                "word_count": sec_words,
                "turn_count": len(turns_recorded),
                "turns": turns_recorded,
                "explicit_state_reset": reset_needed,
                "clean_recovery_boundary": True,
                "recommended_section_recovery": (
                    "multitrack_stem_reconstruction"
                    if (
                        pattern == "line_by_line_exchange"
                        and secondary is not None
                        and primary["gender_hint"] == secondary["gender_hint"]
                        and primary["gender_hint"] != "unspecified"
                    )
                    else "replace_section"
                    if sec_idx < len(parsed_sections) - 1
                    else "clean_boundary_extend"
                ),
            }
        )

    compiled_lyrics = "\n\n".join(compiled_blocks)
    if len(compiled_lyrics) > MAX_LYRICS_CHARS:
        raise ValueError(f"Compiled Lyrics ({len(compiled_lyrics)} chars) exceed {MAX_LYRICS_CHARS}-character Suno limit.")

    # Assemble 6-slot Producer Brief Style (compatible with Studio.submit STYLE_KEYS),
    # preserving unrelated non-vocal musical/production clauses from existing_style when provided.
    ms = musical_style or {}
    if not isinstance(ms, dict):
        raise ValueError("musical_style must be a mapping of musical backing traits when provided.")
    if not isinstance(existing_style, str):
        raise ValueError("existing_style must be a string.")
    preserved_clauses = _strip_existing_vocal_clauses(existing_style)
    vocal_clause = _build_vocal_style_clause(cast_type, norm_voices, section_manifest)

    if preserved_clauses and not ms:
        genre_slot = preserved_clauses[0][:220]
        bpm_clause = next((c for c in preserved_clauses[1:] if re.search(r"\b(?:bpm|4/4|3/4|6/8|5/4|7/8|half[- ]?time|pulse|rhythm)\b", c, re.I)), None)
        pulse_slot = (bpm_clause or "steady locked rhythmic pocket")[:180]
        remaining = [c for c in preserved_clauses[1:] if c != bpm_clause]
        players_slot = ("; ".join(remaining) if remaining else "articulate band arrangement leaving clear vocal midrange")[:260]
        performance_slot = vocal_clause
        arc_slot = "focused section dynamics building to chorus payoff and clean resolved ending"
        mix_slot = "upfront intelligible vocals, balanced low end, crisp separation"
        # Keep the creator's exact non-vocal clauses in order and append the vocal direction clause!
        compiled_style = "; ".join([*preserved_clauses, vocal_clause])
        style_parts = {
            "genre": genre_slot,
            "pulse": pulse_slot,
            "players": players_slot,
            "performance": performance_slot,
            "arc": arc_slot,
            "mix": mix_slot,
        }
    else:
        genre_slot = _clean_text(ms.get("genre", "Modern dynamic studio production"), 220, "musical_style.genre")
        pulse_slot = _clean_text(ms.get("pulse", "120 BPM, 4/4, locked pocket"), 180, "musical_style.pulse")
        players_slot = _clean_text(
            ms.get("players", "articulate rhythm section with clear midrange space left open for vocals"),
            260,
            "musical_style.players",
        )
        perf_prefix = _clean_text(ms.get("performance", ""), 160, "musical_style.performance", allow_empty=True)
        performance_slot = f"{perf_prefix}; {vocal_clause}" if perf_prefix else vocal_clause
        arc_slot = _clean_text(
            ms.get(
                "arc",
                "focused verse setup escalating into high-contrast chorus payoff and clean resolved ending",
            ),
            220,
            "musical_style.arc",
        )
        mix_slot = _clean_text(
            ms.get(
                "mix",
                "upfront intelligible vocals, balanced low end, crisp transient separation, natural room depth",
            ),
            220,
            "musical_style.mix",
        )
        style_parts = {
            "genre": genre_slot,
            "pulse": pulse_slot,
            "players": players_slot,
            "performance": performance_slot,
            "arc": arc_slot,
            "mix": mix_slot,
        }
        compiled_style = "; ".join(style_parts[k] for k in ("genre", "pulse", "players", "performance", "arc", "mix"))
    if len(compiled_style) > MAX_STYLE_CHARS:
        raise ValueError(f"Compiled Style ({len(compiled_style)} chars) exceeds {MAX_STYLE_CHARS}-character Suno limit.")
    if re.search(r"(?:^|;)\s*Arrangement plan:", compiled_style, re.I):
        raise ValueError("Style must not embed internal Arrangement plan metadata.")
    if forbidden_style_terms:
        if not isinstance(forbidden_style_terms, (list, tuple)):
            raise ValueError("forbidden_style_terms must be a list or tuple of strings.")
        low_style_ex = (compiled_style + " " + str(exclude)).casefold()
        for term in forbidden_style_terms:
            if isinstance(term, str) and term.strip() and term.strip().casefold() in low_style_ex:
                raise ValueError(f"Forbidden reference or artist term '{term.strip()}' found in Style/Exclude.")

    default_excludes = [
        "slurred unintelligible mumbled diction",
        "sung stage directions",
        "unintended chipmunk pitch-shifted vocal sample",
        "abrupt mid-word cutoff",
    ]
    user_excludes = [x.strip() for x in exclude.split(",") if x.strip()] if isinstance(exclude, str) else []
    merged_excludes = list(dict.fromkeys([*user_excludes, *default_excludes]))
    compiled_exclude = ", ".join(merged_excludes)
    if len(compiled_exclude) > MAX_EXCLUDE_CHARS:
        raise ValueError(f"Compiled Exclude ({len(compiled_exclude)} chars) exceeds {MAX_EXCLUDE_CHARS}-character limit.")

    _check_exclude_conflicts(compiled_exclude, norm_voices, cast_type)

    preservation = verify_lyric_preservation(
        lyrics,
        compiled_lyrics,
        allow_lyric_revision=allow_lyric_revision,
        revision_authorization=revision_authorization,
    )
    output_hazards = inspect_lyric_hazards(compiled_lyrics, allow_anonymous_labels=allow_anonymous_labels)
    if output_hazards["parenthetical_stage_directions"] or output_hazards["inline_speaker_prefixes"]:
        raise RuntimeError("Compiled lyrics introduced a sung-instruction hazard.")
    if output_hazards["exceeds_cue_cap"]:
        raise ValueError(
            f"Compiled lyrics contain {output_hazards['bracket_cue_count']} bracket cues (max {MAX_CUE_DENSITY}); "
            "use 2-4 line turns or complete-section ownership to prevent dense-cue coherence breakdown."
        )
    if output_hazards["dense_cue_warning"]:
        warnings.append(
            f"Compiled lyrics contain {output_hazards['bracket_cue_count']} bracket cues; monitor both generated takes "
            "for cue-overload drift or switch rapid 1-line turns to 2-line turns."
        )

    is_multi_voice = len(norm_voices) > 1 and not single_singer_multi_mode
    solo_gender = (
        norm_voices[0]["gender_hint"]
        if (not is_multi_voice and norm_voices[0]["gender_hint"] in ("male", "female"))
        else None
    )
    provider_options = {
        "custom_mode": True,
        "instrumental": False,
        "model": model,
        "vocal_gender": None if is_multi_voice else solo_gender,
        "single_voice_id_allowed": not is_multi_voice,
        "variety": 0,
        "max_mode": False,
        **({"duration": duration, "duration_strict": True} if duration is not None else {}),
    }

    fields = {
        "title": clean_title,
        "lyrics": compiled_lyrics,
        "style": compiled_style,
        "exclude": compiled_exclude,
    }
    checks = {
        "lyric_words_preserved": preservation["exact_words_preserved"] or preservation["revision_authorized"],
        "lyric_lines_preserved": preservation["exact_lines_preserved"] or preservation["revision_authorized"],
        "non_vocal_cue_positions_preserved": (
            preservation["exact_cue_positions_preserved"]
            if not preservation["revision_authorized"]
            else preservation["exact_non_vocal_cues_preserved"]
        ),
        "separate_line_brackets": True,
        "no_parenthetical_stage_directions": len(output_hazards["parenthetical_stage_directions"]) == 0,
        "no_inline_speaker_prefixes": len(output_hazards["inline_speaker_prefixes"]) == 0,
        "no_anonymous_ab_labels": len(output_hazards["anonymous_brackets"]) == 0,
        "no_global_exclude_voice_conflict": True,
        "acoustic_contrast_sufficient": (not is_multi_voice) or contrast["min_contrasting_axes"] >= 3,
        "within_field_limits": (
            len(clean_title) <= MAX_TITLE_CHARS
            and len(compiled_style) <= MAX_STYLE_CHARS
            and len(compiled_exclude) <= MAX_EXCLUDE_CHARS
            and len(compiled_lyrics) <= MAX_LYRICS_CHARS
        ),
        "within_cue_density_cap": not output_hazards["exceeds_cue_cap"],
    }

    compiler_inputs = {
        "title": clean_title,
        "lyrics": lyrics,
        "revised_lyrics": revised_lyrics,
        "cast_type": cast_type,
        "voices": deepcopy(raw_voices),
        "section_assignments": deepcopy(assignments_in),
        "musical_style": deepcopy(ms),
        "existing_style": existing_style,
        "exclude": exclude if isinstance(exclude, str) else "",
        "forbidden_style_terms": list(forbidden_style_terms) if forbidden_style_terms else None,
        "model": model,
        "duration": duration,
        "anchor_strategy": anchor_strategy,
        "single_singer_multi_mode": bool(single_singer_multi_mode),
        "allow_lyric_revision": bool(allow_lyric_revision),
        "revision_authorization": revision_authorization if allow_lyric_revision else "",
        "allow_anonymous_labels": bool(allow_anonymous_labels),
        "allow_low_contrast": bool(allow_low_contrast),
    }
    if norm_preset is not None:
        compiler_inputs["preset_selection"] = deepcopy(norm_preset)

    receipt_core = {
        "skill": SKILL_ID,
        "version": VERSION,
        "cast_type": cast_type,
        "single_singer_multi_mode": bool(single_singer_multi_mode),
        "anchor_strategy": anchor_strategy,
        "model": model,
        "voice_count": len(norm_voices),
        "voices": norm_voices,
        **({"preset_selection": deepcopy(norm_preset)} if norm_preset is not None else {}),
        "compiler_inputs": compiler_inputs,
        "acoustic_contrast": contrast,
        "lyric_preservation": preservation,
        "cue_diagnostics": output_hazards,
        "checks": checks,
        "fields_sha256": digest(fields),
        "section_manifest_sha256": digest(section_manifest),
        "provider_options_sha256": digest(provider_options),
        "status": "package_compiled_not_generated",
        "audio_verified": False,
        "evidence_status": "heuristic_conditioning_package_not_proven_until_audio_tested",
    }
    validation_receipt = {
        **receipt_core,
        "receipt_sha256": digest(receipt_core),
    }

    return {
        "fields": fields,
        "style_parts": style_parts,
        "provider_options": provider_options,
        "section_manifest": section_manifest,
        "recovery_options": deepcopy(RECOVERY_PLAYBOOK),
        "warnings": warnings,
        "validation_receipt": validation_receipt,
    }


def verify_vocal_package(
    package,
    *,
    source_lyrics=None,
    allow_authorized_revision=False,
    allow_benchmark_controls=False,
):
    """Re-execute the compiler from canonical inputs and compare the entire output.

    Rejects tampered packages even when an untrusted caller recalculates every
    SHA-256 digest, and rejects self-declared lyric-revision or negative-control
    flags unless explicitly permitted by the server caller.
    """
    try:
        if not isinstance(package, dict):
            return False
        receipt = package["validation_receipt"]
        if receipt.get("skill") != SKILL_ID or receipt.get("version") != VERSION:
            return False
        if receipt.get("audio_verified") is not False:
            return False

        inputs = receipt.get("compiler_inputs")
        if not isinstance(inputs, dict):
            return False
        expected_keys = {
            "title",
            "lyrics",
            "revised_lyrics",
            "cast_type",
            "voices",
            "section_assignments",
            "musical_style",
            "existing_style",
            "exclude",
            "forbidden_style_terms",
            "model",
            "duration",
            "anchor_strategy",
            "single_singer_multi_mode",
            "allow_lyric_revision",
            "revision_authorization",
            "allow_anonymous_labels",
            "allow_low_contrast",
        }
        if set(inputs) not in (expected_keys, expected_keys | {"preset_selection"}):
            return False

        if source_lyrics is not None and inputs["lyrics"] != source_lyrics:
            return False
        if inputs["allow_lyric_revision"] and not allow_authorized_revision:
            return False
        if (
            inputs["allow_anonymous_labels"]
            or inputs["allow_low_contrast"]
            or inputs["anchor_strategy"] == "anonymous_ab_control"
        ) and not allow_benchmark_controls:
            return False

        recompiled = compile_vocal_direction(**deepcopy(inputs))
        return recompiled == package
    except (KeyError, TypeError, ValueError):
        return False


def advise_vocal_phrasing_and_language(
    lyrics,
    *,
    cast_type="solo",
    voices=None,
    style="",
    preset_selection=None,
):
    """Produce read-only, musician-facing phrasing and regional language guidance
    for Vocal Director previews and takes without mutating lyrics or package digests.
    """
    from song_studio_lexicon import check_lyric_language_authenticity
    from song_studio_reference_features import extract_structural_reference_profile
    from song_studio_regional_presets import assert_sanitized_public_payload

    text = lyrics if isinstance(lyrics, str) else ""
    style_text = style if isinstance(style, str) else ""
    preset_id = (preset_selection or {}).get("id", "") if isinstance(preset_selection, dict) else ""
    low_ctx = f"{style_text} {preset_id} {cast_type}".casefold()

    target_genre = None
    target_region = None
    if "atlanta" in low_ctx or "southern" in low_ctx:
        target_genre = "atlanta_southern_trap"
        target_region = "us-south-atlanta"
    elif "uk-drill" in low_ctx or "uk drill" in low_ctx or "grime" in low_ctx:
        target_genre = "uk_drill"
        target_region = "uk-london-mle"
    elif "corrido" in low_ctx:
        target_genre = "corridos_tumbados"
    elif "latin" in low_ctx or "spanglish" in low_ctx:
        target_genre = "latin_trap"
    elif "metal" in low_ctx or "thrash" in low_ctx or cast_type == "clean_harsh_contrast":
        target_genre = "extreme_metal"
    elif "country" in low_ctx or "americana" in low_ctx:
        target_genre = "country"

    voice_list = voices if isinstance(voices, (list, tuple)) else ()
    female_harsh = any(
        isinstance(v, dict)
        and str(v.get("gender_hint", "")).casefold() == "female"
        and re.search(r"\b(?:harsh|scream|growl|fry|false[- ]cord|guttural)\b", f"{v.get('action','')} {v.get('timbre','')}".casefold())
        for v in voice_list
    )

    profile = extract_structural_reference_profile(text)
    lang_check = check_lyric_language_authenticity(
        text,
        target_genre=target_genre,
        target_region=target_region,
        harsh_female_ee_check=female_harsh,
    )

    notes = []
    for finding in lang_check["findings"][:4]:
        notes.append({
            "category": "regional_and_register_fit",
            "severity": finding["severity"],
            "advice": finding["message"],
        })

    aff = profile["vocal_arrangement_and_affordances"]
    syn = profile["syntax_enjambment_and_phrase_boundaries"]
    if aff["inline_parenthetical_line_share"] > 0 and aff["standalone_parenthetical_line_share"] > 0:
        notes.append({
            "category": "parenthetical_placement",
            "severity": "advisory",
            "advice": (
                "Your lyrics use both same-line inline (responses) and standalone next-line (responses); "
                "keep each placement intentional, as standalone lines give cleaner call-and-response separation."
            ),
        })
    if target_genre == "extreme_metal" and syn["words_per_line_median"] > 11.0:
        notes.append({
            "category": "genre_phrasing_fit",
            "severity": "advisory",
            "advice": (
                "Long conversational lines (>11 words median) can soften harsh vocal impact; "
                "consider pairing longer setups with compact 3-6 word payoff lines."
            ),
        })

    payload = {
        "lyrics_modified": False,
        "phrase_architecture": syn["setup_to_payoff_contrast_profile"],
        "dominant_vocal_affordance": aff["dominant_vocal_affordance"],
        "inline_parenthetical_share": aff["inline_parenthetical_line_share"],
        "standalone_parenthetical_share": aff["standalone_parenthetical_line_share"],
        "advisories": notes,
    }
    assert_sanitized_public_payload(payload, context="vocal_phrasing_guidance")
    return payload
