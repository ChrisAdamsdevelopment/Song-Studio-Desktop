"""Operational production knowledge path & research intake contract (2026-12-26).

Maps Songwriter Engine's existing reviewed playbooks and technique registry onto
eight explicit musical production decision dimensions without inventing missing
evidence, rigid templates, or superficial numeric quality scores.

Also defines the fail-closed intake contract for forthcoming Nyx source
distillations and Deep Research findings (staged only; never auto-promoted).
"""
from copy import deepcopy
import re

PRODUCTION_PATH_SCHEMA = "songwriterengine-production-knowledge-path/1"
PRODUCTION_METHOD_INTAKE_SCHEMA = "songwriterengine-production-method-intake/1"

ALLOWED_INTAKE_ORIGINS = frozenset((
    "nyx_rag_distillation",
    "deep_research",
    "founder_firsthand",
    "controlled_audio_trial",
))

ALLOWED_INTAKE_EVIDENCE = frozenset((
    "primary_documented",
    "controlled_experiment",
    "firsthand_observation",
    "practitioner_consensus",
    "attributed_inference",
    "untested_hypothesis",
))

PRODUCTION_DECISION_DIMENSIONS = (
    {
        "id": "musical_identity_and_subgenre",
        "title": "Musical Identity and Subgenre",
        "decision_focus": (
            "Commit to a positive subgenre/era identity (or explicit functional fusion roles) "
            "and separate unwanted sibling eras or genres into narrow exclusions."
        ),
        "canonical_record_ids": [
            "suno-sty-producer-brief",
            "songwriting-genre-playbooks",
            "suno-sty-genre-fusion",
            "kb-genre-edm-bass-drop-playbook",
            "kb-genre-metal-sonic-dna-playbook",
            "kb-genre-rap-story-soul-blueprints",
        ],
        "technique_ids": [
            "tech-prod-low-end-sub-midrange-ownership",
            "tech-notation-reference-structural-translation",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Era-specific 2024-2026 subgenre producer distinctions (e.g., contemporary groove-first "
            "deep/club/melodic house vs retro 90s techno or big room) remain in journal audit/Deep Research "
            "and have zero controlled Suno audio validation."
        ),
    },
    {
        "id": "rhythmic_pocket_and_groove",
        "title": "Rhythmic Pocket and Groove",
        "decision_focus": (
            "Pair BPM and meter with concrete subdivision, backbeat placement (e.g., four-on-the-floor, "
            "swung 16ths, Beat-3 half-time), ghost-note hierarchy, or intentional machine-tight quantization."
        ),
        "canonical_record_ids": [
            "suno-sty-pulse-harmony",
            "kb-genre-edm-bass-drop-playbook",
            "suno-sty-producer-brief",
        ],
        "technique_ids": [
            "tech-groove-structured-humanization",
            "tech-groove-machine-tight-quantization",
            "tech-groove-halftime-locked-clock",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Generator adherence to subtle swing percentages, ghost-hit pocket, and kick-to-bass "
            "microtiming cues is unverified in controlled audio comparisons."
        ),
    },
    {
        "id": "harmonic_and_rhythmic_tension",
        "title": "Harmonic and Rhythmic Tension",
        "decision_focus": (
            "Specify tonal/modal color, rhythmic syncopation or rests, and how harmonic or timbral "
            "tension accumulates before resolving into the drop or chorus."
        ),
        "canonical_record_ids": [
            "suno-sty-pulse-harmony",
            "suno-local-cue-scope",
            "kb-genre-edm-bass-drop-playbook",
        ],
        "technique_ids": [
            "tech-prod-tension-subtraction-release-arc",
            "tech-prod-metal-motif-interlock-and-intervals",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Comparative effectiveness of harmonic vs timbral/rhythmic tension builders across "
            "contemporary electronic and rock styles is pending Deep Research and audio trials."
        ),
    },
    {
        "id": "bass_and_synthesizer_interaction",
        "title": "Bass and Synthesizer Interaction",
        "decision_focus": (
            "Describe audible envelope and call-and-response behavior between sub-bass, mid-bass/synth "
            "replies, filter movement, and withheld leads rather than listing plugin names."
        ),
        "canonical_record_ids": [
            "suno-sty-producer-brief",
            "kb-genre-edm-bass-drop-playbook",
            "suno-sty-pulse-harmony",
        ],
        "technique_ids": [
            "tech-prod-bass-synth-envelope-interaction",
            "tech-prod-low-end-sub-midrange-ownership",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Distillation of synthesis/envelope references from Nyx's staged corpus and controlled "
            "audio checks of bass-pluck/filter-envelope cues in Suno v6.1 remain open."
        ),
    },
    {
        "id": "instrumental_roles_and_frequency_ownership",
        "title": "Instrumental Roles and Frequency Ownership",
        "decision_focus": (
            "Assign one clear low-end/sub owner, define midrange harmonic/riff/vocal pockets, "
            "and describe transient/spatial relationships so layers do not mask each other."
        ),
        "canonical_record_ids": [
            "suno-sty-producer-brief",
            "suno-sty-genre-fusion",
            "suno-sty-field-allocation",
        ],
        "technique_ids": [
            "tech-prod-low-end-sub-midrange-ownership",
            "tech-prod-positive-breakdown-chug-role",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Mix-descriptor precedence and crowding thresholds across dense multi-instrument styles "
            "are practitioner inference pending controlled listening evaluation."
        ),
    },
    {
        "id": "vocal_identity_acting_and_performance",
        "title": "Vocal Identity, Acting and Performance",
        "decision_focus": (
            "Separate voice casting/register/timbre, phrase-local acting (onset, pitch bend/scoop, "
            "selective grit, vibrato timing, release), and chop/sample processing while keeping exclusions narrow."
        ),
        "canonical_record_ids": [
            "suno-sty-vocal-performer-profile",
            "suno-vocal-direction-taxonomy",
            "kb-bracket-phonetics-and-sample-illusions",
        ],
        "technique_ids": [
            "tech-vocal-expressive-inflection-and-layering",
            "tech-vocal-performance-lexical-affordance",
            "tech-chops-rhythmic-vocal-stabs-slicing",
            "tech-vocal-four-axis-duet-contrast",
        ],
        "vocal_only": True,
        "audio_proven": False,
        "knowledge_gap": (
            "Paired A/B audio tests of phrase-local blues/gospel vocal acting cues vs generic soulful "
            "labels under electronic club clocks remain unexecuted."
        ),
    },
    {
        "id": "arrangement_and_release",
        "title": "Arrangement and Release",
        "decision_focus": (
            "Plan section arc, subtraction before impact (kick/sub drop-out, silence gap, filter sweep), "
            "withheld drop motif entry, second-drop variation, and intentional ending resolution."
        ),
        "canonical_record_ids": [
            "suno-local-cue-scope",
            "kb-genre-edm-bass-drop-playbook",
            "suno-short-form-arrangement-recipes",
        ],
        "technique_ids": [
            "tech-prod-tension-subtraction-release-arc",
            "tech-prod-short-form-30s-bar-budget",
            "tech-prod-immediate-onset-targeted-exclude",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Natural cadence pacing vs strict duration caps and Drop 1 vs Drop 2 contrast reliability "
            "are untested in controlled Suno audio trials."
        ),
    },
    {
        "id": "local_cues_and_global_style_coordination",
        "title": "Local Section Cues and Global Style Coordination",
        "decision_focus": (
            "Keep global Style, local [Section]/[Arrangement]/[Vocal]/[Vocal Delivery] cues, "
            "(Parenthetical) performed words, narrow Exclude, and active creative plan aligned across revisions."
        ),
        "canonical_record_ids": [
            "suno-sty-field-allocation",
            "suno-int-cross-field-coordination",
            "suno-local-cue-scope",
            "suno-lyric-agent-method",
        ],
        "technique_ids": [
            "tech-notation-house-bracket-parentheses-split",
            "tech-prod-tension-subtraction-release-arc",
            "tech-prod-immediate-onset-targeted-exclude",
        ],
        "vocal_only": False,
        "audio_proven": False,
        "knowledge_gap": (
            "Exact carryover and reset boundaries between global Style and local bracket cues remain "
            "experimental observations rather than deterministic parser guarantees."
        ),
    },
)

DIMENSION_BY_ID = {d["id"]: d for d in PRODUCTION_DECISION_DIMENSIONS}

# Qualitative indicators of concrete audible production decisions (not rigid templates)
_DIMENSION_SIGNAL_PATTERNS = {
    "musical_identity_and_subgenre": re.compile(
        r"\b(?:bass[- ]house|melodic[- ]bass|deep\s+house|melodic\s+(?:club\s+)?house|tech\s+house|club\s+house|french\s+(?:filter\s+)?house|"
        r"progressive\s+house|groove[- ]first\s+(?:club\s+)?house|dubstep|brostep|riddim|tearout|future\s+bass|"
        r"drum\s+and\s+bass|dnb|neurofunk|electronic\s+trap|festival\s+trap|hybrid\s+trap|atlanta\s+(?:pocket|melodic)?\s*trap|"
        r"uk\s+drill|boom[- ]bap|groove\s+metal|thrash(?:\s+metal)?|deathcore|metalcore|djent|polyrhythmic\s+metal|"
        r"corridos?\s+tumbados|americana|neo[- ]soul|industrial\s+(?:rock|metal)?)\b",
        re.IGNORECASE,
    ),
    "rhythmic_pocket_and_groove": re.compile(
        r"\b(?:half[- ]time|beat[- ]?3|beat\s+three|swung|swing|16th|sixteenth|triplet|syncopat\w*|"
        r"ghost\s+(?:note|hit|snare)s?|laid[- ]back|behind\s+the\s+beat|pocket|kick[- ]to[- ](?:bass|chug)|"
        r"short[- ]decay\s+kick|four[- ]on[- ]the[- ]floor|subdivision|quantized|noise[- ]gated\s+(?:kick|snare|transient)|"
        r"double[- ]kick|stop[- ]start|rests?\b)",
        re.IGNORECASE,
    ),
    "harmonic_and_rhythmic_tension": re.compile(
        r"\b(?:[a-g][#b]?\s+(?:minor|major|dorian|phrygian|locrian|aeolian)|minor[- ]second|minor[- ]ninth|tritone|"
        r"dissonan\w*|tension|withheld|call[- ]and[- ]response|filter\s+(?:sweep|open\w*|shut|movement)|"
        r"pre[- ]drop\s+(?:silence|vacuum|lift|subtraction)|riser|subtract\w*|chord\s+inversion)\b",
        re.IGNORECASE,
    ),
    "bass_and_synthesizer_interaction": re.compile(
        r"\b(?:mono\s+sub|sub[- ]?bass\s+(?:duck|lock|anchor|groove|under|below)|duck(?:s|ing)?\s+(?:around|under)\s+kick|"
        r"plucked\s+bass|bass\s+(?:pluck|stab|reply|replies|call|envelope)|reese\s+bass|fm\s+(?:growl|bass|reply)|"
        r"wavetable|withheld\s+(?:warm\s+)?synth|synth\s+(?:lead\s+motif|stab|reply|pluck)|808\s+(?:glide|slide|sub)|"
        r"filter\s+envelope|damped\s+(?:chord|pluck|rhodes))\b",
        re.IGNORECASE,
    ),
    "instrumental_roles_and_frequency_ownership": re.compile(
        r"\b(?:centered\s+mono\s+sub|mono\s+sub|clean[- ]fundamental|low[- ]end\s+(?:separation|ownership|cutoff|clearance)|"
        r"sub\s+(?:under|below|separated|beneath)|midrange\s+(?:vocal|guitar|synth|bite|pocket|articulation)|"
        r"carv(?:e|ed|ing)\s+(?:space|pocket)|palm[- ]muted\s+(?:low|rhythm)|kick[- ]to[- ](?:bass|chug)|"
        r"high[- ]pass\w*|saturation|dry\s+(?:punchy|close[- ]mic|transient))\b",
        re.IGNORECASE,
    ),
    "vocal_identity_acting_and_performance": re.compile(
        r"\b(?:alto|contralto|baritone|tenor|soprano|chest[- ]weight\w*|head\s+voice|falsetto|"
        r"breathy|airy\s+onset|close[- ]mic|gritty|raspy|guttural|fry\s+scream|false[- ]cord|"
        r"pitch\s+(?:scoop|bend|slide)|vibrato|delayed\s+vibrato|laid[- ]back\s+(?:entrance|phrasing|vocal)|"
        r"chopped\s+(?:rhythmic\s+)?vocal|vocal\s+(?:stab|chop|pickup)|spoken\s+fragment|double[- ]track\w*|"
        r"solo\s+dark\s+\w+|blues[- ]influenced|dry\s+low\s+harsh)\b",
        re.IGNORECASE,
    ),
    "arrangement_and_release": re.compile(
        r"\b(?:\d+[- ]bar\s+(?:filtered|intro|build|breakdown|drop|reset)|filtered\s+(?:intro|breakdown|kick)|"
        r"subtract(?:ing|ion)?\s+(?:kick|sub|percussion)|silence\s+(?:gap|vacuum|stop)|"
        r"withheld\s+(?:synth|lead|drop)?\s*motif|second\s+drop|drop\s+release|immediate\s+(?:bar[- ]?1|impact|riff)|"
        r"hard\s+(?:stop|synchronized\s+hit)|reset\s+(?:before|into))\b",
        re.IGNORECASE,
    ),
    "local_cues_and_global_style_coordination": re.compile(
        r"\[(?:arrangement|vocal|vocal\s+delivery|intro|build|drop|breakdown|verse|chorus|bridge|outro)\b",
        re.IGNORECASE,
    ),
}

_GENERIC_PLACEHOLDER_PATTERNS = (
    ("generic_steady_beat", re.compile(r"\bsteady\s+beat\b", re.IGNORECASE)),
    ("generic_synth_bass_and_drums", re.compile(r"\bsynth\s+bass\s+and\s+drums\b", re.IGNORECASE)),
    ("generic_build_and_drop", re.compile(r"\bbuild\s+and\s+drop\b", re.IGNORECASE)),
    ("generic_clean_modern_mix", re.compile(r"\bclean\s+modern\s+mix\b", re.IGNORECASE)),
    ("generic_soulful_vocals_only", re.compile(r"\bsoulful\s+(?:female|male)\s+vocals?\b", re.IGNORECASE)),
    ("generic_electronic_house_music", re.compile(r"\belectronic\s+house\s+music\b", re.IGNORECASE)),
)


def list_production_dimensions():
    """Return all 8 canonical musical production decision dimensions."""
    return deepcopy(list(PRODUCTION_DECISION_DIMENSIONS))


def build_production_decision_guide(
    intent="",
    *,
    store_records=None,
    positive_genres=(),
    excluded_genres=(),
    positive_subgenres=(),
    excluded_subgenres=(),
    instrumental=False,
    selected_technique_ids=(),
):
    """Build a concise, store-bound operational production decision guide for retrieval packets."""
    records_map = store_records if isinstance(store_records, dict) else {}
    selected_tset = set(selected_technique_ids or ())
    dimensions_out = []

    for dim in PRODUCTION_DECISION_DIMENSIONS:
        if instrumental and dim["vocal_only"]:
            continue
        avail_records = [
            rid for rid in dim["canonical_record_ids"]
            if (not records_map) or (
                rid in records_map
                and records_map[rid].get("status") == "reviewed"
                and records_map[rid].get("type") == "knowledge"
            )
        ]
        matched_techs = [tid for tid in dim["technique_ids"] if tid in selected_tset]
        dimensions_out.append({
            "id": dim["id"],
            "title": dim["title"],
            "decision_focus": dim["decision_focus"],
            "available_record_ids": avail_records[:4],
            "matched_technique_ids": matched_techs,
            "audio_proven": False,
            "knowledge_gap": dim["knowledge_gap"],
        })

    return {
        "schema": PRODUCTION_PATH_SCHEMA,
        "identity_routing": {
            "positive_genres": list(positive_genres or ()),
            "positive_subgenres": list(positive_subgenres or ()),
            "excluded_genres": list(excluded_genres or ()),
            "excluded_subgenres": list(excluded_subgenres or ()),
            "instrumental": bool(instrumental),
        },
        "dimensions": dimensions_out,
        "research_intake_schema": PRODUCTION_METHOD_INTAKE_SCHEMA,
        "honesty_notice": (
            "Operational production dimensions expose existing reviewed guidance and explicit "
            "knowledge gaps without inventing unverified musical rules or claiming audio proof."
        ),
    }


def evaluate_production_decision_coverage(
    style,
    lyrics="",
    exclude="",
    *,
    mode="compose",
    instrumental=False,
    active_plan=None,
):
    """Deterministically assess whether a candidate states concrete production decisions
    versus passing format checks with generic placeholder labels.

    Does NOT assign a numeric quality score or enforce a rigid template.
    """
    if mode in ("revise", "compress"):
        return {
            "schema": PRODUCTION_PATH_SCHEMA,
            "status": "not_evaluated_for_lyric_revision",
            "covered_dimensions": [],
            "missing_dimensions": [],
            "generic_placeholder_signals": [],
            "advisory": "Targeted lyric revision preserves existing production Style unless Style changes were requested.",
        }

    style_text = str(style or "")
    lyrics_text = str(lyrics or "")
    exclude_text = str(exclude or "")
    combined = f"{style_text}\n{lyrics_text}"

    covered = []
    missing = []
    for dim in PRODUCTION_DECISION_DIMENSIONS:
        did = dim["id"]
        if instrumental and dim["vocal_only"]:
            continue
        if mode == "style" and did == "local_cues_and_global_style_coordination":
            # In style-only mode, coordination is evidenced by explicit non-empty Exclude
            # or section-specific Style contrast cues rather than lyric brackets.
            has_coord = bool(exclude_text.strip()) or bool(
                re.search(r"\b(?:intro|pre[- ]drop|build|breakdown|drop|verse|chorus|reset|contrast)\b", style_text, re.IGNORECASE)
                and not re.fullmatch(r".*\bbuild\s+and\s+drop\b.*", style_text, re.IGNORECASE | re.DOTALL)
            )
            if has_coord:
                covered.append(did)
            else:
                missing.append(did)
            continue

        pat = _DIMENSION_SIGNAL_PATTERNS[did]
        target_text = combined if did in ("vocal_identity_acting_and_performance", "arrangement_and_release", "local_cues_and_global_style_coordination") else style_text
        if pat.search(target_text):
            covered.append(did)
        else:
            missing.append(did)

    # Count bounded actor/action relationships even when the producer uses
    # different terminology. Performed lyrics cannot supply production evidence.
    clauses = re.split(r"[.;!\n]", style_text)
    extra = {
        "bass_and_synthesizer_interaction": r"\b(?:bass|808|sub)\b.{0,30}\b(?:answers?|repl(?:ies|y)|stops?|ducks?)\b.{0,32}\b(?:kick|snare|stabs?|synth)\b",
        "arrangement_and_release": r"\b(?:restore|return|bring back|reintroduce)\b.{0,25}\b(?:bass|sub|kick|riff|hook|drums?)\b",
        "harmonic_and_rhythmic_tension": r"\b(?:omit|delay|withhold|pull|mute)\b.{0,24}\b(?:bass|kick|sub|lows|answer|motif)\b",
    }
    for did, pattern in extra.items():
        if did in missing and any(re.search(pattern, c, re.I) for c in clauses):
            missing.remove(did)
            covered.append(did)

    placeholders = [
        code for code, pat in _GENERIC_PLACEHOLDER_PATTERNS
        if pat.search(style_text)
    ]

    # Under-specified when generic placeholders dominate or fewer than 3 concrete production
    # dimensions are articulated in a style/compose/instrumental candidate.
    is_under_specified = (len(covered) < 3) or (len(placeholders) >= 2 and len(covered) < 4)
    status = "under_specified" if is_under_specified else "concrete_decisions_present"

    if is_under_specified:
        missing_titles = [DIMENSION_BY_ID[d]["title"] for d in missing[:5]]
        advisory = (
            "Style passes formatting checks but lacks concrete audible production decisions "
            f"(missing concrete direction in: {', '.join(missing_titles)}). "
            "Specify audible relationships—groove pocket, bass/synth interaction, frequency ownership, "
            "vocal acting, or release contrast—rather than generic placeholders."
        )
    else:
        advisory = (
            f"Candidate articulates concrete production decisions across {len(covered)} "
            "dimensions (textual check only; audio realization remains untested)."
        )

    return {
        "schema": PRODUCTION_PATH_SCHEMA,
        "status": status,
        "covered_dimensions": covered,
        "missing_dimensions": missing,
        "generic_placeholder_signals": placeholders,
        "advisory": advisory,
    }


def validate_production_method_intake(payload):
    """Fail-closed validator for forthcoming Nyx / Deep Research distilled production methods."""
    if not isinstance(payload, dict):
        raise ValueError("Production method intake payload must be a JSON object.")
    required = {
        "schema",
        "method_id",
        "dimension_id",
        "title",
        "method_summary",
        "audible_decision",
        "applicability",
        "limitations_and_unknowns",
        "evidence_classification",
        "audio_proven",
        "source_provenance",
        "promotion_status",
    }
    optional = {"audio_trial_receipt_id", "target_record_ids", "target_technique_id"}
    extra = set(payload) - required - optional
    missing = required - set(payload)
    if missing or extra:
        raise ValueError(f"Intake field mismatch (missing={sorted(missing)}, extra={sorted(extra)}).")
    if payload["schema"] != PRODUCTION_METHOD_INTAKE_SCHEMA:
        raise ValueError(f"Unsupported intake schema: {payload['schema']!r}")
    if payload["dimension_id"] not in DIMENSION_BY_ID:
        raise ValueError(f"Unknown production dimension_id: {payload['dimension_id']!r}")
    if payload["promotion_status"] != "staged_pending_maintainer_review":
        raise ValueError("Incoming research must remain 'staged_pending_maintainer_review'; automatic canonical promotion is forbidden.")
    if payload["evidence_classification"] not in ALLOWED_INTAKE_EVIDENCE:
        raise ValueError(f"Invalid evidence_classification: {payload['evidence_classification']!r}")
    if type(payload["audio_proven"]) is not bool:
        raise ValueError("audio_proven must be boolean.")
    if payload["audio_proven"]:
        if payload["evidence_classification"] != "controlled_experiment" or not str(payload.get("audio_trial_receipt_id") or "").strip():
            raise ValueError("audio_proven=True requires evidence_classification='controlled_experiment' and non-empty audio_trial_receipt_id.")

    for field in ("method_id", "title", "method_summary", "audible_decision"):
        val = payload[field]
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Intake field {field!r} must be a non-empty string.")
    if not isinstance(payload["limitations_and_unknowns"], list) or not payload["limitations_and_unknowns"]:
        raise ValueError("limitations_and_unknowns must be a non-empty list.")

    app = payload["applicability"]
    if not isinstance(app, dict) or not {"genres_conventional", "genres_excluded_or_inapplicable", "vocal_modes"} <= set(app):
        raise ValueError("applicability must declare genres_conventional, genres_excluded_or_inapplicable, and vocal_modes.")
    if not app["genres_conventional"] or not app["vocal_modes"]:
        raise ValueError("applicability genres_conventional and vocal_modes must be non-empty.")

    prov = payload["source_provenance"]
    if not isinstance(prov, list) or not prov:
        raise ValueError("source_provenance must be a non-empty list.")
    for entry in prov:
        if not isinstance(entry, dict):
            raise ValueError("Each source_provenance entry must be an object.")
        if entry.get("origin") not in ALLOWED_INTAKE_ORIGINS:
            raise ValueError(f"Invalid provenance origin: {entry.get('origin')!r}")
        if not isinstance(entry.get("locator"), str) or not entry["locator"].strip():
            raise ValueError("Each provenance entry requires a non-empty locator (doc_id, URL, or receipt).")
        if entry.get("rights_cleared") is not True:
            raise ValueError("Source provenance must confirm rights_cleared=True before staging.")

    return deepcopy(payload)

# Only reviewed, scoped decisions travel across runs. Never mine previous lyrics.
def listener_methods(current, applicable, positive, instrumental, effects, stage):
    from song_studio import sha
    words = positive.casefold().replace("-", " ")
    def has(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", words))

    routes = set()
    if has(r"house|edm|electronic trap|festival trap|hybrid trap|hybrid bass|dubstep|(?:melodic|future) bass"):
        routes.update(("electronic", "motif", "release", "duration", "fields"))
        if has("house"):
            routes.add("house")
        if has("(?:festival|hybrid|electronic|edm) trap"):
            routes.add("festival")
        if has("dubstep"):
            routes.add("dubstep")
        if has("(?:melodic|future) bass"):
            routes.add("melodic")
        if not instrumental:
            if "vocal_chops_stabs" in effects:
                routes.add("chops")
            if (has(r"rasp\w*|soul\w*|blues\w*|gospel|belt\w*") and
                    has(r"solo|singer|vocalist|alto|contralto|tenor|baritone") and
                    not has("duet|ensemble|choir")):
                routes.add("soul")
    if not instrumental:
        if has(r"battle rap|rap battle|diss track|competitive freestyle"):
            routes.add("battle")
        if has(r"freestyle|(?:fast|rapid|double time) rap"):
            routes.add("freestyle")
    if has("metal|deathcore|metalcore|beatdown") and has("breakdown|slam|chugs?"):
        routes.add("metal")
    if not routes:
        return []
    out = []
    for rec in current.values():
        if (rec.get("visibility") != "local" or rec.get("type") != "knowledge"
                or rec.get("status") != "reviewed"):
            continue
        details = rec.get("details") or {}
        if details.get("creative_retrieval") is False or details.get("artifact_status") == "plan":
            continue
        items = details.get("listener_methods")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or item.get("route") not in routes:
                continue
            tid = item.get("technique_id")
            # The short bar-budget entry is instrumental-only. Vocal peaks use
            # the general release arc while retaining the original method pin.
            if item.get("route") == "duration" and not instrumental and tid == "tech-prod-short-form-30s-bar-budget":
                tid = "tech-prod-tension-subtraction-release-arc"
            sid = item.get("source_id")
            source = current.get(sid, {})
            if (not isinstance(tid, str) or tid not in applicable or item.get("dimension_id") not in DIMENSION_BY_ID
                    or sid not in rec.get("source_ids", ()) or source.get("type") != "source"
                    or source.get("status") != "reviewed"
                    or rec.get("source_revisions", {}).get(sid) != source.get("revision")):
                continue
            if not all(isinstance(item.get(k), str) and item[k].strip()
                       for k in ("method_id", "decision", "listen_for")):
                continue
            decision, test = item["decision"], item["listen_for"]
            if instrumental and item["route"] == "metal":
                decision, test = "Lock the kick to the guitar, choke both, then widen the spacing.", "Does the return feel heavier at the same level?"
            if instrumental and item["route"] == "festival":
                decision, test = "Offset kicks around one tuned 808. End its tail before the next attack.", "Does each tail clear the next attack?"
            if instrumental and item["route"] == "duration":
                decision = "Budget time back from the peak and allow an intentional ending. Verify actual duration separately."
            if instrumental and item["route"] == "fields":
                decision = "Keep the palette global and mark local changes in the arrangement."
            if stage in ("intent", "identity", "concept") and item["route"] in ("fields", "chops", "motif"):
                continue
            out.append(dict(route=item["route"], method_id=item["method_id"], technique_id=tid,
                            dimension_id=item["dimension_id"], decision=decision, listen_for=test,
                            record_id=rec["id"], revision=rec["revision"], record_sha256=sha(rec),
                            source_id=sid, source_revision=source["revision"], audio_proven=False))
    return sorted(out, key=lambda x: x["method_id"])


def rap_payoff_review(brief, lyrics):
    """An intent-based review gate independent of whether optional retrieval succeeds."""
    from song_studio_genre_conditioning import parse_genre_polarity
    positive=parse_genre_polarity(brief)["positive_text"]
    if not re.search(r"\b(?:freestyle|cypher|battle rap|rap battle|diss track)\b",positive,re.I):
        return None
    performed = [span.strip() for line in lyrics.splitlines()
                 for span in re.split(r"\[[^\]]*\]", line) if span.strip()]
    if not performed:
        return None
    return {"closing_line": performed[-1], "artistic_impact_verified": False}


def listener_application(package, path):
    """Locate concrete relationships. A reviewer still judges meaning and audible effect."""
    methods = path.get("listener_methods") or []
    if not methods:
        return {}
    routes = {m["route"] for m in methods}
    instrumental = path["identity_routing"]["instrumental"]
    lyrics = package["lyrics"]
    cues = re.findall(r"\[([^\]]+)\]", lyrics)
    parts = [x.strip() for x in re.split(r"[.;!\n]", package["style"] + "\n" + "\n".join(cues)) if x.strip()]
    def clause(*patterns):
        return next((part for part in parts if all(re.search(p, part, re.I) for p in patterns)), None)
    evidence = {}
    if "electronic" in routes:
        evidence["interaction"] = clause(r"\b(?:kick|snare|sub|808|bass|midbass|chords?)\b",
            r"\b(?:duck|answer|clear|dodge|follow|yield|trade|reply|replie|interlock|leave|cut|end|stop|mute|choke|decay|bend|land|tuck|slip|rest|wait|fill|skip|alternate)\w*\b",
            r"\b(?:after|before|between|behind|under|around|over|against|offbeat|gaps?|rests?|tail|space|holes?|beats?|backbeat|downbeat)\b")
        evidence["change"] = clause(r"\b(?:pull|strip|drop out|remove|thin|narrow|withhold|mute|filter|cut|delay|shorten|close|open|return|restore|reenter|widen|shift|double|lose|omit|lift|bring back)\w*\b",
                                     r"\b(?:kick|snare|sub|808|bass|lows|midbass|chords?|motif|riff|hats?|drums?|stabs?|hook|synth|note|beat|pulse|register)\b")
    if "soul" in routes:
        evidence["acting"] = clause(r"\b(?:belt|grain|rasp|scoop|chest|sustain|vowel|growl|crack)\w*\b",
                                     r"\b(?:into|until|then|from|behind|ahead|on|through|opens?|breaks?)\b")
    if "chops" in routes:
        sung = set(re.findall(r"\w+", re.sub(r"\[[^\]]+\]", "", lyrics).lower()))
        evidence["phrase_reply"] = next((p for p in parts if
            re.search(r"\b(?:chop|slice|fragment|cut|gate|retrigger)\w*", p, re.I) and
            re.search(r"\b(?:answer|repl|trade|between|gaps?|offbeat|against|after|before|holes?)\w*", p, re.I) and
            any(w.lower() in sung for w in re.findall(r"\b[A-Z]{2,}\b|(?<=[\"'])\w+(?=[\"'])", p))), None)
    payoff_review = None
    if "freestyle" in routes or "battle" in routes:
        # Keep delivery evidence distinct from artistic payoff. An instrument's
        # "punchy kick" is not evidence of a rap punchline or vocal phrasing.
        vocal_cues = [x.strip() for x in cues if re.match(
            r"\s*(?:vocal(?:\s+delivery)?|rap(?:ped)?|freestyle)\b", x, re.I)]
        vocal_style = [x for x in parts if re.search(
            r"\b(?:vocal(?:ist|s)?|voice|rapper|rap|mc)\b", x, re.I)]
        evidence["landing"] = next((x for x in vocal_cues + vocal_style
            if re.search(r"\b(?:words?|lines?|breath|syllables?|flow|runs?|vowels?|punchlines?|stress\w*|phrases?|voice|rap\w*|cadence)\b", x, re.I)
            and re.search(r"\b(?:before|behind|after|across|against|over|snare|kick|beat|rests?|gaps?|stop|alone|land\w*|clipp\w*|connected)\b", x, re.I)), None)
        # Quote only actual contiguous performed text, not annotations or
        # musical style. A literal closing-line anchor permits artistic review
        # without pretending a text feature measures impact.
        performed = [span.strip() for line in lyrics.splitlines()
                     for span in re.split(r"\[[^\]]*\]", line) if span.strip()]
        if performed:
            payoff_review = {
                "closing_line": performed[-1],
                "artistic_impact_verified": False,
                "review_questions": [
                    "Assess meaningful local payoff units separately; identify the setup/association and actual payoff, not merely a rhyme.",
                    "Judge stance against the brief: competitive attacks or brags when wanted; do not impose a moral or a continuous plot on associative freestyle.",
                    "Judge the exact closing line independently for first-listen clarity, force, novelty and the intended listener reaction; require revision if it fails.",
                    "Do not force a fixed unit length, recurring attack sequence or topic; preserve emotional continuity when explicitly requested.",
                ],
            }
    if "metal" in routes:
        evidence["interlock"] = clause(r"kick|drums?", r"guitars?|chugs?|riff|strings?", r"lock|together|with|cut|unison|mirror|double|choke|mute|match")
    if instrumental:
        voice = clause(r"\b(?:singer|vocalist|vocal chops?|sings?|sung|rapping|choir|belted|verse lyrics)\b")
        if voice and not re.search(r"\b(no|without|exclude)\b", voice, re.I):
            evidence["remove_voice_direction"] = None
    result = {"evidence": evidence, "needs_review": [k for k,v in evidence.items() if not v],
              "audition": [{"method_id": m["method_id"], "listen_for": m["listen_for"]} for m in methods],
              "audio_proven": False, "scope": "Text signals only. Review effect, alternatives and failure risk."}
    if payoff_review is not None:
        result["lyric_payoff_review"] = payoff_review
    return result
