"""Versioned functional songcraft technique registry with applicability boundaries.

Organizes reusable songwriting, prosodic, vocal, microrhythmic, sampling,
production, and model-conditioning techniques by musical function rather than
document title, with strict visibility isolation and canonical Store binding.
"""
from copy import deepcopy
import re

from song_studio import sha
from song_studio_regional_presets import PresetValidationError, assert_sanitized_public_payload

TECHNIQUE_REGISTRY_SCHEMA = "songwriterengine-technique-registry/1"
TECHNIQUE_REGISTRY_VERSION = 1

TECHNIQUE_ID_RE = re.compile(r"^tech-[a-z0-9]+(?:-[a-z0-9]+){1,10}\Z")

FUNCTIONAL_DOMAINS = (
    "rhetoric_subtext",
    "narrative_discourse",
    "lexicon_register_multilingual",
    "prosody_phonetics",
    "vocal_delivery_affordance",
    "microtiming_groove_humanization",
    "vocal_chops_sampling_manipulation",
    "instrumentation_arrangement_production",
    "prompt_notation_model_behavior",
)

ALLOWED_STAGES = frozenset(("develop", "compose", "style", "package", "critique", "revise", "feedback"))

EVIDENCE_CLASSIFICATIONS = (
    "primary_documented",
    "controlled_experiment",
    "firsthand_observation",
    "practitioner_consensus",
    "attributed_inference",
    "contested_or_mixed",
    "untested_hypothesis",
)

VALIDATION_STATUSES = (
    "reviewed_operational",
    "conditionally_supported",
    "experimental_candidate",
    "contested_hold",
)

TRANSFER_STATUSES = (
    "broadly_applicable",
    "genre_conditioned",
    "model_conditioned",
    "hybrid_bridge_required",
    "contested_experimental",
)

OVERCLAIM_RE = re.compile(
    r"\b(?:guaranteed\s+(?:accent|voice|duet|chop|hit|tempo)|100%\s+deterministic|proven\s+suno\s+weights|exact\s+training\s+corpus)\b",
    re.IGNORECASE,
)


class TechniqueRegistryError(ValueError):
    """Raised when a technique entry or registry update violates schema or safety rules."""


class TechniqueRegressionError(TechniqueRegistryError):
    """Raised when an update downgrades registry/technique versions or removes active IDs."""


def _nonempty_str(value, field_name, max_len=2400):
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        raise TechniqueRegistryError(f"Invalid {field_name}: expected non-empty string <= {max_len} chars.")
    return value.strip()


def _str_list(value, field_name, *, min_items=0, max_items=40, max_len=400):
    if not isinstance(value, (list, tuple)) or not (min_items <= len(value) <= max_items):
        raise TechniqueRegistryError(f"Invalid {field_name}: expected {min_items}..{max_items} items.")
    cleaned = []
    seen = set()
    for item in value:
        s = _nonempty_str(item, field_name, max_len=max_len)
        if s in seen:
            raise TechniqueRegistryError(f"Duplicate value {s!r} in {field_name}.")
        seen.add(s)
        cleaned.append(s)
    return cleaned


def validate_technique_entry(entry):
    """Validate a single technique record and enforce honesty/visibility rules."""
    if not isinstance(entry, dict):
        raise TechniqueRegistryError("Technique entry must be an object.")
    required = {
        "id",
        "revision",
        "domain",
        "title",
        "definition",
        "intended_effect",
        "capabilities",
        "aliases",
        "applicability",
        "prerequisites",
        "incompatibilities",
        "limitations_and_failures",
        "examples",
        "evidence_classification",
        "audio_proven",
        "validation_status",
        "visibility",
        "canonical_record_ids",
        "source_provenance",
    }
    if set(entry) != required:
        missing = sorted(required - set(entry))
        extra = sorted(set(entry) - required)
        raise TechniqueRegistryError(f"Technique entry fields mismatch (missing={missing}, extra={extra}).")

    tid = entry["id"]
    if not isinstance(tid, str) or not TECHNIQUE_ID_RE.fullmatch(tid):
        raise TechniqueRegistryError(f"Invalid technique id: {tid!r}")
    rev = entry["revision"]
    if type(rev) is not int or rev < 1:
        raise TechniqueRegistryError(f"Technique {tid}: revision must be positive integer.")
    domain = entry["domain"]
    if domain not in FUNCTIONAL_DOMAINS:
        raise TechniqueRegistryError(f"Technique {tid}: unsupported functional domain {domain!r}.")

    title = _nonempty_str(entry["title"], f"{tid}.title", 180)
    definition = _nonempty_str(entry["definition"], f"{tid}.definition", 1600)
    intended_effect = _nonempty_str(entry["intended_effect"], f"{tid}.intended_effect", 1200)
    capabilities = _str_list(entry["capabilities"], f"{tid}.capabilities", min_items=1, max_items=16, max_len=120)
    aliases = _str_list(entry["aliases"], f"{tid}.aliases", min_items=1, max_items=30, max_len=120)
    prerequisites = _str_list(entry["prerequisites"], f"{tid}.prerequisites", min_items=0, max_items=16, max_len=240)
    incompatibilities = _str_list(entry["incompatibilities"], f"{tid}.incompatibilities", min_items=1, max_items=16, max_len=300)
    limitations = _str_list(entry["limitations_and_failures"], f"{tid}.limitations_and_failures", min_items=1, max_items=12, max_len=500)
    canonical_record_ids = _str_list(entry["canonical_record_ids"], f"{tid}.canonical_record_ids", min_items=1, max_items=12, max_len=120)

    app = entry["applicability"]
    app_req = {
        "stages",
        "genres_conventional",
        "genres_hybrid_experimental",
        "languages",
        "vocal_modes",
        "applicable_models",
        "tested_contexts",
        "transfer_status",
    }
    if not isinstance(app, dict) or set(app) != app_req:
        raise TechniqueRegistryError(f"Technique {tid}: applicability must define {sorted(app_req)}.")
    stages = _str_list(app["stages"], f"{tid}.applicability.stages", min_items=1, max_items=7, max_len=32)
    if any(s not in ALLOWED_STAGES for s in stages):
        raise TechniqueRegistryError(f"Technique {tid}: unknown stage in {stages!r}.")
    if app["transfer_status"] not in TRANSFER_STATUSES:
        raise TechniqueRegistryError(f"Technique {tid}: invalid transfer_status {app['transfer_status']!r}.")
    norm_app = {
        "stages": stages,
        "genres_conventional": _str_list(app["genres_conventional"], f"{tid}.genres_conventional", min_items=1, max_items=24, max_len=64),
        "genres_hybrid_experimental": _str_list(app["genres_hybrid_experimental"], f"{tid}.genres_hybrid_experimental", min_items=0, max_items=24, max_len=64),
        "languages": _str_list(app["languages"], f"{tid}.languages", min_items=1, max_items=12, max_len=48),
        "vocal_modes": _str_list(app["vocal_modes"], f"{tid}.vocal_modes", min_items=1, max_items=12, max_len=64),
        "applicable_models": _str_list(app["applicable_models"], f"{tid}.applicable_models", min_items=1, max_items=10, max_len=48),
        "tested_contexts": _str_list(app["tested_contexts"], f"{tid}.tested_contexts", min_items=1, max_items=10, max_len=240),
        "transfer_status": app["transfer_status"],
    }

    ex = entry["examples"]
    if not isinstance(ex, dict) or set(ex) != {"apply", "avoid"}:
        raise TechniqueRegistryError(f"Technique {tid}: examples must contain 'apply' and 'avoid'.")
    norm_examples = {
        "apply": _nonempty_str(ex["apply"], f"{tid}.examples.apply", 1200),
        "avoid": _nonempty_str(ex["avoid"], f"{tid}.examples.avoid", 1200),
    }

    ev = entry["evidence_classification"]
    if ev not in EVIDENCE_CLASSIFICATIONS:
        raise TechniqueRegistryError(f"Technique {tid}: invalid evidence_classification {ev!r}.")
    audio_proven = entry["audio_proven"]
    if type(audio_proven) is not bool:
        raise TechniqueRegistryError(f"Technique {tid}: audio_proven must be boolean.")
    if audio_proven and ev != "controlled_experiment":
        raise TechniqueRegistryError(f"Technique {tid}: audio_proven=True requires controlled_experiment evidence.")

    val_status = entry["validation_status"]
    if val_status not in VALIDATION_STATUSES:
        raise TechniqueRegistryError(f"Technique {tid}: invalid validation_status {val_status!r}.")
    if ev == "contested_or_mixed" and val_status == "reviewed_operational":
        raise TechniqueRegistryError(f"Technique {tid}: contested_or_mixed evidence cannot be reviewed_operational.")

    vis = entry["visibility"]
    if vis not in ("shared", "local"):
        raise TechniqueRegistryError(f"Technique {tid}: visibility must be 'shared' or 'local'.")

    prov = entry["source_provenance"]
    if not isinstance(prov, (list, tuple)) or not (1 <= len(prov) <= 20):
        raise TechniqueRegistryError(f"Technique {tid}: source_provenance requires 1..20 entries.")
    norm_prov = []
    for idx, p in enumerate(prov):
        if not isinstance(p, dict) or set(p) != {"source_id", "citation", "primary_verified", "visibility"}:
            raise TechniqueRegistryError(f"Technique {tid}: invalid source_provenance[{idx}].")
        if p["visibility"] not in ("shared", "local") or type(p["primary_verified"]) is not bool:
            raise TechniqueRegistryError(f"Technique {tid}: invalid provenance flags at [{idx}].")
        norm_prov.append({
            "source_id": _nonempty_str(p["source_id"], f"{tid}.source_id", 120),
            "citation": _nonempty_str(p["citation"], f"{tid}.citation", 360),
            "primary_verified": p["primary_verified"],
            "visibility": p["visibility"],
        })
    if vis == "shared" and not any(p["visibility"] == "shared" for p in norm_prov):
        raise TechniqueRegistryError(f"Shared technique {tid} must retain at least one shared provenance entry.")

    normalized = {
        "id": tid,
        "revision": rev,
        "domain": domain,
        "title": title,
        "definition": definition,
        "intended_effect": intended_effect,
        "capabilities": capabilities,
        "aliases": aliases,
        "applicability": norm_app,
        "prerequisites": prerequisites,
        "incompatibilities": incompatibilities,
        "limitations_and_failures": limitations,
        "examples": norm_examples,
        "evidence_classification": ev,
        "audio_proven": audio_proven,
        "validation_status": val_status,
        "visibility": vis,
        "canonical_record_ids": canonical_record_ids,
        "source_provenance": norm_prov,
    }

    text_blob = " ".join([
        title,
        definition,
        intended_effect,
        norm_examples["apply"],
        norm_examples["avoid"],
        " ".join(limitations),
    ])
    if not audio_proven and OVERCLAIM_RE.search(text_blob):
        raise TechniqueRegistryError(f"Technique {tid}: unsupported causal or deterministic audio claim.")

    if vis == "shared":
        shared_view = project_technique_for_visibility(normalized, "shared")
        try:
            assert_sanitized_public_payload(shared_view, context=f"technique:{tid}")
        except PresetValidationError as exc:
            raise TechniqueRegistryError(f"Shared technique {tid} failed public sanitization: {exc}") from exc
        private_markers = ("on paper 777", "on paper 888", "don't cut it off", "neither do we", "strip the thread", "triple7")
        lowered = str(shared_view).casefold()
        for marker in private_markers:
            if marker in lowered:
                raise TechniqueRegistryError(f"Shared technique {tid} leaked founder marker {marker!r}.")
        path_or_uri_re = re.compile(r"(?:[a-z]:\\+|/users/|/home/|internal://)", re.IGNORECASE)
        if path_or_uri_re.search(str(shared_view)):
            raise TechniqueRegistryError(f"Shared technique {tid} leaked local path or internal URI.")

    return normalized


def project_technique_for_visibility(entry, visibility="shared"):
    """Return a deep-copied technique filtered to the caller's visibility boundary."""
    if visibility not in ("shared", "all"):
        raise TechniqueRegistryError(f"Unsupported visibility filter {visibility!r}.")
    if visibility == "shared" and entry["visibility"] != "shared":
        return None
    out = deepcopy(entry)
    if visibility == "shared":
        out["source_provenance"] = [p for p in out["source_provenance"] if p["visibility"] == "shared"]
    return out


def validate_technique_registry(registry):
    """Validate an entire versioned technique registry and cross-technique references."""
    if not isinstance(registry, dict) or set(registry) != {"schema", "version", "techniques"}:
        raise TechniqueRegistryError("Technique registry requires exact keys: schema, version, techniques.")
    if registry["schema"] != TECHNIQUE_REGISTRY_SCHEMA:
        raise TechniqueRegistryError(f"Unsupported registry schema: {registry['schema']!r}")
    version = registry["version"]
    if type(version) is not int or version < 1:
        raise TechniqueRegistryError("Registry version must be a positive integer.")
    items = registry["techniques"]
    if not isinstance(items, (list, tuple)) or not items:
        raise TechniqueRegistryError("Registry must contain at least one technique.")

    normalized_items = []
    seen_ids = set()
    for raw in items:
        item = validate_technique_entry(raw)
        if item["id"] in seen_ids:
            raise TechniqueRegistryError(f"Duplicate technique id in registry: {item['id']}")
        seen_ids.add(item["id"])
        normalized_items.append(item)

    # Verify any prerequisite/incompatibility token shaped like 'tech-*' resolves to a real technique ID.
    for item in normalized_items:
        for field in ("prerequisites", "incompatibilities"):
            for ref in item[field]:
                if ref.startswith("tech-") and ref not in seen_ids:
                    raise TechniqueRegistryError(f"Technique {item['id']} references unknown {field} ID {ref!r}.")
                if ref == item["id"]:
                    raise TechniqueRegistryError(f"Technique {item['id']} cannot self-reference in {field}.")

    return {
        "schema": TECHNIQUE_REGISTRY_SCHEMA,
        "version": version,
        "techniques": normalized_items,
    }


def apply_technique_registry_update(current_registry, candidate_registry):
    """Apply a validated monotonic update without dropping existing technique IDs."""
    cur = validate_technique_registry(current_registry)
    cand = validate_technique_registry(candidate_registry)
    if cand["version"] < cur["version"]:
        raise TechniqueRegressionError(f"Stale registry version {cand['version']} < {cur['version']}.")
    cur_map = {t["id"]: t for t in cur["techniques"]}
    cand_map = {t["id"]: t for t in cand["techniques"]}
    removed = sorted(set(cur_map) - set(cand_map))
    if removed:
        raise TechniqueRegressionError(f"Registry update cannot remove active technique IDs: {removed}")
    for tid, old_t in cur_map.items():
        new_t = cand_map[tid]
        if new_t["revision"] < old_t["revision"]:
            raise TechniqueRegressionError(f"Technique {tid} revision regressed ({new_t['revision']} < {old_t['revision']}).")
        if new_t["revision"] == old_t["revision"] and new_t != old_t:
            raise TechniqueRegistryError(f"Technique {tid} modified content without incrementing revision.")
    if cand["version"] == cur["version"] and cand != cur:
        raise TechniqueRegistryError("Modified technique registry must increment top-level version.")
    return cand


def _shared_prov(citation, primary_verified=True, source_id="songwriterengine-approved-craft-baseline"):
    return {
        "source_id": source_id,
        "citation": citation,
        "primary_verified": primary_verified,
        "visibility": "shared",
    }


def _local_prov(source_id, citation, primary_verified=False):
    return {
        "source_id": source_id,
        "citation": citation,
        "primary_verified": primary_verified,
        "visibility": "local",
    }


_DEFAULT_TECHNIQUES = (
    # 1. rhetoric_subtext
    {
        "id": "tech-rhetoric-mirrored-hypocrisy-satire",
        "revision": 1,
        "domain": "rhetoric_subtext",
        "title": "Mirrored Hypocrisy, Satire & Comic Understatement",
        "definition": "Expose contradiction or hypocrisy by juxtaposing conflicting actions, self-incriminating quotes, and defiant understatement rather than preaching a moral lesson or explaining the joke.",
        "intended_effect": "Produces biting satirical rap, punk, or country verses where the listener infers absurdity from concrete behavioral contrasts.",
        "capabilities": ["satire_mirrored_hypocrisy_subtext", "rhetorical_irony_understatement"],
        "aliases": ["sarcastic", "sarcasm", "satire", "satirical", "hypocrisy", "irony", "subtext", "battle rap mockery", "unreliable narrator", "understatement"],
        "applicability": {
            "stages": ["develop", "compose", "critique", "revise"],
            "genres_conventional": ["rap", "battle-rap", "trap", "punk", "country", "folk", "industrial", "metal"],
            "genres_hybrid_experimental": ["pop", "rnb", "edm"],
            "languages": ["en", "en-us-southern", "es-mx", "spanglish"],
            "vocal_modes": ["rap_pocket", "melodic_rap", "clean_singing", "harsh_scream_growl"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["rap and narrative satire planning; controlled audio comparison unrun"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-prosody-melodic-math-stress-groups"],
        "incompatibilities": ["Didactic moralizing summary lines that explain the hypocrisy after the punchline"],
        "limitations_and_failures": [
            "Subtle deadpan irony can read as literal endorsement if setup and contrasting action lack concrete physical detail.",
            "Over-explaining the thesis ('that's hypocrisy') collapses comedic and dramatic tension.",
        ],
        "examples": {
            "apply": "He blessed the sobriety banquet with champagne on his cuff / Billed the charity ledger just to call the auditor's bluff.",
            "avoid": "He is a massive hypocrite who preaches rules he never follows himself.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-semantic-concept-map", "songwriting-emotional-direction", "songwriting-genre-playbooks"],
        "source_provenance": [
            _shared_prov("Semantic concept mapping: contradiction, narrator belief vs lived evidence, listener inference"),
            _local_prov("src-music-songwriting-research-20261130", "Module IV semantic concept & subtext architecture", False),
        ],
    },
    {
        "id": "tech-rhetoric-punchline-polysemy-callback",
        "revision": 1,
        "domain": "rhetoric_subtext",
        "title": "Punchline Setup-Payoff Compression, Polysemy & Callbacks",
        "definition": "Build punchlines from hinged double meanings (polysemy), misdirection, and cross-verse callbacks, landing the payoff word at phrase end followed by a brief rhythmic rest or dry ad-lib space.",
        "intended_effect": "Sharpens comedic or aggressive payoff comprehension by pairing semantic surprise with rhythmic landing space.",
        "capabilities": ["rap_cadence_punchline_payoff", "polysemy_double_meaning_callbacks"],
        "aliases": ["punchline", "punchlines", "double meaning", "polysemy", "wordplay", "callback", "callbacks", "misdirection", "payoff"],
        "applicability": {
            "stages": ["compose", "critique", "revise"],
            "genres_conventional": ["rap", "battle-rap", "trap", "boom-bap", "uk-drill", "country"],
            "genres_hybrid_experimental": ["metalcore", "pop", "punk"],
            "languages": ["en", "en-us-southern", "en-uk-drill", "es-mx", "spanglish"],
            "vocal_modes": ["rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["rap and country chorus-turn craft; delivery timing probabilistic in Suno"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-prosody-rap-cadence-alternation"],
        "incompatibilities": ["Burying the hinge word mid-bar inside an 18-syllable breathless run-on line"],
        "limitations_and_failures": [
            "Written wordplay fails audibly if rushed syllable density swallows consonant articulation on the hinge word.",
            "Text alone cannot guarantee pre-payoff micro-pause duration in generated audio.",
        ],
        "examples": {
            "apply": "Twelve-syllable concrete setup building one expectation / Six-syllable dry hinge turn. (Hold up!)",
            "avoid": "Packing three unrelated puns into one unpunctuated twenty-word line with zero breath gap.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-rap-story-soul-blueprints", "songwriting-genre-playbooks", "songwriting-performed-language"],
        "source_provenance": [
            _shared_prov("Cadence-break punchline landing & breath gap design"),
            _local_prov("src-chillpanic-terra-comparison-20261215", "Technical rap prosody and payoff landing analysis 3:54-6:31", True),
        ],
    },
    # 2. narrative_discourse
    {
        "id": "tech-narrative-hook-anchored-montage",
        "revision": 1,
        "domain": "narrative_discourse",
        "title": "Hook-Anchored Thematic Montage & Earned-Stakes Detail",
        "definition": "Unify non-chronological verse snapshots around a central hook motif and communicate pressure or achievement through concrete obstacles overcome rather than bare status announcements.",
        "intended_effect": "Keeps trap, hip-hop, R&B, and rock verses cohesive and emotionally grounded without forcing a linear three-act plot.",
        "capabilities": ["thematic_montage_hook_coherence", "earned_stakes_agency"],
        "aliases": ["thematic montage", "hook-centered", "non-chronological", "earned stakes", "anecdotal rap", "motif coherence"],
        "applicability": {
            "stages": ["develop", "compose", "critique"],
            "genres_conventional": ["trap", "rap", "hip-hop", "rnb", "soul", "pop", "edm", "alternative-metal"],
            "genres_hybrid_experimental": ["country", "corridos"],
            "languages": ["en", "en-us-southern", "es-mx", "spanglish"],
            "vocal_modes": ["rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["model-independent"],
            "tested_contexts": ["Kyle Adams (2008/2009) hip-hop montage analysis & songwriting concept schema"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": [],
        "incompatibilities": ["Treating non-chronological montage as an excuse for random disconnected filler lines that ignore the hook"],
        "limitations_and_failures": [
            "Not a universal trap rule: story-rap and corridos intentionally use chronological narrative progression.",
            "Generic luxury or cliché prop lists lack emotional weight without obstacle and agency.",
        ],
        "examples": {
            "apply": "Three distinct late-shift pressure snapshots each reframing the same four-word chorus anchor.",
            "avoid": "Random boasts with no shared emotional thread or connection to the chorus hook.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-semantic-concept-map", "songwriting-genre-playbooks", "kb-genre-rap-story-soul-blueprints"],
        "source_provenance": [
            _shared_prov("Kyle Adams (2008, MTO 14.2; 2009, MTO 15.5) hip-hop flow/montage & earned-stakes concept mapping", True),
            _local_prov("src-writing-feature-bleyer", "Bleyer Ch. V-VIII concrete scene action & stakes", True),
        ],
    },
    {
        "id": "tech-narrative-scene-chorus-pivot",
        "revision": 1,
        "domain": "narrative_discourse",
        "title": "Chronological Scene Progression & Chorus Meaning Pivot",
        "definition": "Anchor Verse 1 in a concrete physical room/time, advance time or revelation in Verse 2/Bridge, and hold the central chorus hook wording steady while its dramatic meaning pivots.",
        "intended_effect": "Delivers narrative momentum and emotional payoff in storytelling ballads, country, folk, and corridos.",
        "capabilities": ["chronological_scene_progression", "chorus_meaning_pivot"],
        "aliases": ["three-act story", "narrative progression", "chorus pivot", "storytelling ballad", "scene anchor"],
        "applicability": {
            "stages": ["develop", "compose", "critique", "revise"],
            "genres_conventional": ["country", "folk", "americana", "corridos", "boom-bap", "soul"],
            "genres_hybrid_experimental": ["progressive-metal", "pop"],
            "languages": ["en", "es-mx", "spanglish"],
            "vocal_modes": ["clean_singing", "rap_pocket"],
            "applicable_models": ["model-independent"],
            "tested_contexts": ["Country/Americana and narrative ballad craft"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prosody-melodic-math-stress-groups"],
        "incompatibilities": [
            "tech-prod-short-form-30s-bar-budget",
            "Long conversational multi-clause narrative sentences forced directly onto 190 BPM thrash or guttural death-metal growls without percussive condensation",
        ],
        "limitations_and_failures": [
            "Chatty three-act conversational syntax frequently clashes with extreme-metal guttural vocal affordances unless condensed into stark rhythmic imagery.",
            "Cannot fit inside 30-second short-form clips.",
        ],
        "examples": {
            "apply": "Verse 1: 'Leave the porch bulb on' means waiting up; Verse 3: same chorus line means leaving the house for good.",
            "avoid": "Summarizing three years of abstract biography without a single physical room or chorus turn.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-rap-story-soul-blueprints", "songwriting-genre-playbooks", "songwriting-emotional-direction"],
        "source_provenance": [
            _shared_prov("Narrative country/ballad scene anchoring and identical-hook meaning pivot"),
            _local_prov("src-chillpanic-terra-comparison-20261215", "Country concrete scene vs generic checklist analysis 6:40-8:48", True),
        ],
    },
    # 3. lexicon_register_multilingual
    {
        "id": "tech-lexicon-genre-collocation-register",
        "revision": 1,
        "domain": "lexicon_register_multilingual",
        "title": "Genre-Native Lexical Register, Collocations & Slang Restraint",
        "definition": "Match vocabulary register, habitual word pairings (collocations), and sensory imagery domain to the target musical idiom while avoiding forced dialect spelling or stereotypical topic checklists.",
        "intended_effect": "Aligns lyrical diction with genre expectations so vocal phrasing sounds idiomatic rather than pasted from an unrelated genre.",
        "capabilities": ["genre_conditioned_lexical_vocal_affordance", "metal_percussive_diction", "idiomatic_collocation_register"],
        "aliases": ["lexical patterns", "collocations", "vocabulary register", "slang", "idioms", "extreme metal language", "visceral imagery"],
        "applicability": {
            "stages": ["develop", "compose", "critique", "revise"],
            "genres_conventional": ["metal", "thrash", "deathcore", "trap", "rap", "uk-drill", "country", "rnb", "soul", "corridos"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["en", "en-us-southern", "en-uk-drill", "es-mx", "spanglish"],
            "vocal_modes": ["harsh_scream_growl", "rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Extreme-metal vs conversational register contrast; regional trap lexical restraint"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-vocal-performance-lexical-affordance"],
        "incompatibilities": ["Caricatured eye-dialect respellings or assuming regional accent requires criminal stereotypes"],
        "limitations_and_failures": [
            "Genre lexical alignment is probabilistic craft guidance, not proof of proprietary generator training distributions.",
            "Overloading genre buzzwords without fresh observation creates cliché parody.",
        ],
        "examples": {
            "apply": "Extreme metal: terse concrete physical-force verbs and visceral nouns ('Shear the bolt / Iron splinters in the jaw'); Country: specific tactile domestic/work nouns.",
            "avoid": "Polite conversational office clauses ('Honestly I feel somewhat disappointed by the arrangement') over blast beats and guttural growls.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-genre-playbooks", "songwriting-failure-taxonomy", "kb-genre-metal-sonic-dna-playbook"],
        "source_provenance": [
            _shared_prov("Genre-native diction, collocation specificity, and cliché/stereotype avoidance"),
            _local_prov("src-triple7-lyric-observations-20261130", "Firsthand genre-language and performance interaction observations", False),
        ],
    },
    {
        "id": "tech-lexicon-regional-southern-connected",
        "revision": 1,
        "domain": "lexicon_register_multilingual",
        "title": "Southern / Atlanta Connected Speech & Vowel-Family Continuity",
        "definition": "Favor open/diphthong-friendly vowel families, parallel rhythmic clauses, and natural colloquial contractions (-in', ain't) that glide smoothly in a relaxed Southern drawl without stiff staccato interrogatives.",
        "intended_effect": "Supports natural chest-resonant Southern/Atlanta pocket and connected melodic flow without phonetic caricature.",
        "capabilities": ["regional_atlanta_drawl_pocket", "connected_melodic_rap_flow", "natural_stress_prosody"],
        "aliases": ["Atlanta", "Georgia drawl", "Southern drawl", "Southern English", "regional English", "connected speech", "drawl"],
        "applicability": {
            "stages": ["compose", "style", "package", "revise"],
            "genres_conventional": ["trap", "rap", "hip-hop", "country", "soul"],
            "genres_hybrid_experimental": ["rnb", "rock"],
            "languages": ["en-us-southern", "en"],
            "vocal_modes": ["rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["140 BPM Atlanta pocket trap and 144 BPM connected melodic trap (creator preference, audio_proven=False)"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prosody-melodic-math-stress-groups"],
        "incompatibilities": ["Forced phonetic eye-dialect spelling that distorts TTS intelligibility", "Clipping every syllable with UK-drill staccato stops when legato Southern glide is wanted"],
        "limitations_and_failures": [
            "Awkward clipped consonant-heavy questions can break Southern drawl pocket in context; test phrases aloud in the target cadence.",
            "Apostrophe reductions (-in') cue informal register but do not guarantee regional accent fidelity.",
        ],
        "examples": {
            "apply": "Parallel 9-11 syllable clauses landing on sustained open/nasal vowels ('slow lane rollin' while the rain keeps fallin'').",
            "avoid": "Exaggerated cartoon phonetic spelling or stiff clipped tongue-twisters that fight laid-back half-time pocket.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["shared-atlanta-trap-regional-vocal-direction", "kb-genre-rap-story-soul-blueprints", "songwriting-performed-language"],
        "source_provenance": [
            _shared_prov("Sanitized Atlanta/Southern trap prosody and connected vowel-glide guidance"),
        ],
    },
    {
        "id": "tech-lexicon-spanglish-code-switching",
        "revision": 1,
        "domain": "lexicon_register_multilingual",
        "title": "Bilingual Spanglish Code-Switching & Cross-Language Rhyme/Stress Alignment",
        "definition": "Switch between English and Spanish at natural syntactic constituent boundaries (clause, prepositional phrase, or hook response), matching stressed vowel nuclei (*rima asonante*) and accounting for Spanish *synalepha* vowel linking across word boundaries.",
        "intended_effect": "Produces fluid, natural bilingual Spanglish hooks and verses where meter and rhyme lock across both languages rather than sounding machine-translated.",
        "capabilities": ["bilingual_spanglish_code_switching", "spanish_synalepha_and_asonante_rhyme", "cross_language_stress_compatibility"],
        "aliases": ["Spanglish", "bilingual", "code-switching", "code switching", "Spanish hook", "Latin trap", "Spanish stress", "synalepha", "rima asonante"],
        "applicability": {
            "stages": ["compose", "critique", "revise", "package"],
            "genres_conventional": ["trap", "rap", "hip-hop", "corridos", "trap-corridos", "latin", "pop", "rnb"],
            "genres_hybrid_experimental": ["edm", "metal", "punk"],
            "languages": ["spanglish", "es-mx", "en"],
            "vocal_modes": ["melodic_rap", "rap_pocket", "clean_singing", "duet_multi_vocal"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Spanish/Trap-Corridos prosodic rules; controlled bilingual Suno trial pending"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prosody-vowel-consonant-matching"],
        "incompatibilities": [
            "Splitting a determiner from its noun in a grammatically jarred calque or counting Spanish adjacent cross-word vowels as separate rigid English syllables",
            "Assuming categorical equal-duration syllable timing without checking actual word stress (aguda/llana/esdrújula)",
        ],
        "limitations_and_failures": [
            "English pronunciation dictionaries (CMUdict) do not cover Spanish words; use Spanish orthography-to-stress rules (final consonant except n/s -> aguda; vowel/n/s -> llana; written tilde overrides) and synalepha.",
            "Rapid mid-word code-switches can trigger accent drift across adjacent words in Suno.",
        ],
        "examples": {
            "apply": "Cold steel quiet on the boulevard tonight (stress on 'night' /aɪ/) / Sin mirar atrás, seguimos en el baile (synalepha 'en_el', assonant /a-e/ cadence).",
            "avoid": "Word-by-word literal dictionary translation that forces unstressed Spanish clitics onto heavy musical downbeats.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-rap-story-soul-blueprints", "songwriting-performed-language", "songwriting-genre-playbooks"],
        "source_provenance": [
            _shared_prov("Spanish/Spanglish prosody: aguda/llana/esdrujula lexical stress, synalepha vowel linking, and rima asonante"),
            _local_prov("src-research-20261209-descriptors", "Spanish rap and trap-corridos linguistic/sonic descriptor framework", False),
        ],
    },
    {
        "id": "tech-lexicon-corrido-narrative-ballad",
        "revision": 1,
        "domain": "lexicon_register_multilingual",
        "title": "Corrido / Trap-Corrido Narrative Stanza & String-Sub Separation",
        "definition": "Maintain continuous narrative stanza momentum with concrete place/action idioms in 3/4 or 6/8 waltz/polka-derived phrasing while separating crisp twelve-string bajo quinto / requinto upper-midrange runs from clean sliding 808 sub fundamental.",
        "intended_effect": "Preserves authentic Mexican regional / trap-corrido storytelling cadence and acoustic-string transient clarity.",
        "capabilities": ["corrido_narrative_lexicon_structure", "spanish_synalepha_and_asonante_rhyme"],
        "aliases": ["corrido", "corridos", "narcocorrido", "corridos tumbados", "trap-corridos", "Mexican Spanish", "bajo quinto", "requinto"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package"],
            "genres_conventional": ["corridos", "trap-corridos", "latin", "country"],
            "genres_hybrid_experimental": ["trap", "rap"],
            "languages": ["es-mx", "spanglish"],
            "vocal_modes": ["clean_singing", "duet_multi_vocal", "melodic_rap"],
            "applicable_models": ["suno-v6", "suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Playbook 4.4 Blueprint L1 synthesis; controlled audio test unrun"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prod-low-end-sub-midrange-ownership"],
        "incompatibilities": ["Forcing Anglo teen-pop pre-chorus/drop structures or muddy low-end guitar boom onto 808 sub"],
        "limitations_and_failures": [
            "Gratuitous violent stereotypes are unnecessary for authentic corrido gravity; concrete obligation, loyalty, risk, and regional idioms carry narrative weight cleanly.",
        ],
        "examples": {
            "apply": "Continuous 4- or 6-line octosyllabic/decasyllabic Spanish stanzas with close third-interval vocal harmony and requinto fills between verses.",
            "avoid": "EDM supersaw build-drop inserted into an acoustic bajo quinto narrative ballad.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-rap-story-soul-blueprints", "songwriting-genre-playbooks"],
        "source_provenance": [
            _shared_prov("Corrido / trap-corrido narrative momentum, synalepha meter, and bajo quinto vs sub separation"),
        ],
    },
    # 4. prosody_phonetics
    {
        "id": "tech-prosody-melodic-math-stress-groups",
        "revision": 1,
        "domain": "prosody_phonetics",
        "title": "Melodic Math Stress-Group Matching, Breath Groups & Selective Non-Rhyme",
        "definition": "Match primary lexical stress counts (typically 3–4 stresses per 4/4 bar) and spoken breath-group lengths across parallel melodic slots, breaking established end-rhyme deliberately on line 4 for dramatic spotlight.",
        "intended_effect": "Prevents Suno's rushed syllable-cramming defect and aligns natural word stress with musical downbeats.",
        "capabilities": ["natural_stress_prosody", "breath_group_alignment", "selective_non_rhyme_turn"],
        "aliases": ["melodic math", "natural stress", "stress", "syllables", "breath groups", "prosody", "selective non-rhyme", "rushed lyrics"],
        "applicability": {
            "stages": ["compose", "critique", "revise"],
            "genres_conventional": ["all-lyric-genres", "pop", "rap", "trap", "country", "rnb", "soul", "metal"],
            "genres_hybrid_experimental": ["progressive-metal"],
            "languages": ["en", "en-us-southern", "es-mx", "spanglish"],
            "vocal_modes": ["clean_singing", "rap_pocket", "melodic_rap", "harsh_scream_growl"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Read-aloud BPM checks and comparative prosody diagnostics"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": ["Placing unstressed function words ('of', 'the', 'to') on sustained downbeat peak notes", "Equating written line count with musical bar count without BPM/cadence verification"],
        "limitations_and_failures": [
            "Dictionary stress is a lexical baseline; sung emphasis and regional phrasing shift secondary stresses in context (note: ordinary compounds like 'mugshot' carry initial stress MUG-shot).",
            "Exact syllable-to-beat alignment remains unknown without audio analysis.",
        ],
        "examples": {
            "apply": "Parallel 4-stress lines (8–10 syllables) tested aloud at target BPM, with +/-1 unstressed pickup syllable allowed.",
            "avoid": "Pairing an 8-syllable verse line with an 18-syllable prose sentence in the identical melodic slot.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-performed-language", "songwriting-revision-modes"],
        "source_provenance": [
            _shared_prov("Melodic-math stress group alignment, phrase-boundary lengthening (PubMed 7085988), and selective non-rhyme", True),
            _local_prov("src-chillpanic-hit-song-20261215", "Melodic math stress matching 0:26-3:18", True),
        ],
    },
    {
        "id": "tech-prosody-rap-cadence-alternation",
        "revision": 1,
        "domain": "prosody_phonetics",
        "title": "Rap Cadence Alternation & Internal Vowel-Chain Webs",
        "definition": "Alternate dense 11–14 syllable multisyllabic internal-rhyme bars with compact 6–8 syllable landing bars or rest pickups every 2–4 bars instead of writing uniform wall-of-text syllable counts.",
        "intended_effect": "Eliminates flat, robotic, breathless AI rap delivery and creates audible pocket switches.",
        "capabilities": ["rap_cadence_punchline_payoff", "internal_multisyllabic_rhyme"],
        "aliases": ["rap cadence", "cadence switch", "internal rhyme", "multisyllabic rhyme", "monotonous flow", "pocket switch", "Ben Duinker flow"],
        "applicability": {
            "stages": ["compose", "critique", "revise"],
            "genres_conventional": ["rap", "hip-hop", "boom-bap", "trap", "battle-rap", "uk-drill"],
            "genres_hybrid_experimental": ["nu-metal", "pop"],
            "languages": ["en", "en-us-southern", "en-uk-drill", "es-mx", "spanglish"],
            "vocal_modes": ["rap_pocket", "melodic_rap"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Duinker (2021) hip-hop flow segmentation & creator comparative diagnostics"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prosody-melodic-math-stress-groups"],
        "incompatibilities": ["Uniform 16–18 syllable lines across an entire 16-bar verse"],
        "limitations_and_failures": [
            "Connected melodic trap hooks intentionally favor smoother, longer breath arches over abrupt boom-bap stops.",
        ],
        "examples": {
            "apply": "Two 13-syllable internal-rhyme setup bars -> one 12-syllable escalation bar -> one 7-syllable dry landing bar.",
            "avoid": "Sixteen consecutive 17-syllable bars with zero breath rests or rhythmic contrast.",
        },
        "evidence_classification": "practitioner_consensus",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-rap-story-soul-blueprints", "songwriting-performed-language", "songwriting-genre-playbooks"],
        "source_provenance": [
            _shared_prov("Kyle Adams (2009, MTO 15.5) & Ben Duinker (2021, Music Theory Spectrum doi:10.1093/mts/mtab003) rap flow segmentation", True),
        ],
    },
    {
        "id": "tech-prosody-vowel-consonant-matching",
        "revision": 1,
        "domain": "prosody_phonetics",
        "title": "Phoneme-to-Delivery Matching (Open Sustain Vowels vs Percussive Plosive Attacks)",
        "definition": "Place open resonant vowels (ah, oh, ay, oo, ai) on sustained melodic belts and legatos, and place crisp plosives/affricates (p, b, t, d, k, g, ch) on rapid rhythmic subdivisions in thrash, deathcore, drill, and percussive rap.",
        "intended_effect": "Gives sustained notes acoustic ring without pinched throat closure and locks rapid harsh/rapped attacks to drum/guitar transients.",
        "capabilities": ["vowel_consonant_phonetic_matching", "metal_percussive_diction"],
        "aliases": ["phonemes", "vowel compatibility", "consonant transitions", "open vowels", "plosives", "phonetics", "singability"],
        "applicability": {
            "stages": ["compose", "critique", "revise"],
            "genres_conventional": ["all-lyric-genres", "rnb", "soul", "pop", "metal", "thrash", "deathcore", "trap", "uk-drill", "opera"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["en", "en-us-southern", "es-mx", "spanglish"],
            "vocal_modes": ["clean_singing", "harsh_scream_growl", "rap_pocket", "melodic_rap"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Vocal acoustics literature and firsthand consonant-cluster mutation checks"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": ["Pinched stop clusters (-kt, -pst, -gdth) on multi-beat high soprano/tenor belt sustains"],
        "limitations_and_failures": [
            "Dense cross-word consonant collisions ('sixth street split') can slur intelligibility or trigger rhythmic stutter mutations; evaluate in context.",
            "Aggressive phonemes alone do not create a compelling performance without phrase syntax and semantic motion.",
        ],
        "examples": {
            "apply": "R&B belt peak ending on 'stay / glow'; Thrash bark locking 'CRACK THE PLATE!' to 16th-note chug accents.",
            "avoid": "Holding a 4-beat neo-soul or operatic high climax on 'clutched' or 'strapped'.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-performed-language", "kb-genre-rap-story-soul-blueprints"],
        "source_provenance": [
            _shared_prov("Vowel-formant open sustain vs plosive rhythmic articulation matching"),
            _local_prov("src-singing-information-processing-2022", "Singing acoustics and intelligibility review", False),
        ],
    },
    {
        "id": "tech-prosody-anti-monotony-phrase-contour",
        "revision": 1,
        "domain": "prosody_phonetics",
        "title": "Phrase-Contour Affordance vs Degenerate Single-Word Repetition",
        "definition": "Shape phrases with alternating stressed/unstressed syllables, syntactic tension-release, and vowel-consonant contrast rather than repeating a single harsh syllable endlessly (e.g., 'stop, stop, stop, stop').",
        "intended_effect": "Provides the prosodic and syntactic contour needed for a generator or vocalist to shape phrasing, cadence, and intensity.",
        "capabilities": ["anti_monotony_phrase_contour_affordance", "phonetic_aggression_insufficient_alone"],
        "aliases": ["stop stop stop", "single word repetition", "repetitive harsh word", "phrase contour", "prosodic contour", "degenerate repetition"],
        "applicability": {
            "stages": ["compose", "critique", "revise"],
            "genres_conventional": ["metal", "thrash", "deathcore", "rap", "trap", "punk", "industrial", "edm"],
            "genres_hybrid_experimental": ["all-lyric-genres"],
            "languages": ["all"],
            "vocal_modes": ["harsh_scream_growl", "rap_pocket", "clean_singing", "chopped_sampled_vocal"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Firsthand creator negative-control insight: phonetic harshness without phrase structure fails"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-prosody-vowel-consonant-matching"],
        "incompatibilities": ["Monotonous >50% identical single-word repetition expecting complex vocal phrasing"],
        "limitations_and_failures": [
            "Short 2–3 word rhythmic gang-chant callouts ('(CUT! CUT! CUT!)') work ONLY as brief bounded backing responses anchored by contrasting lead phrases, never as an entire lyric.",
        ],
        "examples": {
            "apply": "RIP THE WELD FROM THE HINGE! / (DEAD STOP!) — combines rhythmic transitive clause with bounded 2-word impact.",
            "avoid": "Stop, stop, stop, stop, stop, stop, stop, stop across an entire verse or chorus.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-performed-language", "songwriting-failure-taxonomy"],
        "source_provenance": [
            _shared_prov("Phrase-contour & syntactic contrast requirement vs degenerate lexical repetition"),
        ],
    },
    # 5. vocal_delivery_affordance
    {
        "id": "tech-vocal-performance-lexical-affordance",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "Performance-Conditioned Linguistic & Vocal Affordance Alignment",
        "definition": "Construct lyrics, syntax, collocations, phonetic attacks, and backing arrangement jointly so the desired vocal delivery is a natural outcome of the text rather than trying to force an incompatible vocal style onto unsuited lyrics via bracket tags alone.",
        "intended_effect": "Resolves the failure mode where 'good lyrics on paper' yield flat or unconvincing vocal generations because the language fights the target genre's performance idiom.",
        "capabilities": ["genre_conditioned_lexical_vocal_affordance", "register_prosody_mismatch_warning"],
        "aliases": ["vocal affordances", "write for the performance", "lyrics vs delivery mismatch", "country story growl", "opera over trap", "interdependent variables"],
        "applicability": {
            "stages": ["develop", "compose", "style", "critique", "revise"],
            "genres_conventional": ["metal", "thrash", "deathcore", "trap", "uk-drill", "battle-rap", "country", "opera", "rnb"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["all"],
            "vocal_modes": ["harsh_scream_growl", "rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6-family", "model-independent"],
            "tested_contexts": ["Extreme-metal lyric-vs-delivery diagnostic & regional Atlanta trap phrasing"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-lexicon-genre-collocation-register", "tech-prosody-vowel-consonant-matching"],
        "incompatibilities": [
            "Bolting [Vocal: Guttural death growl] onto chatty conversational three-act country narrative prose without adapting clause length and phonetic attack",
            "Bolting operatic sustained-legato directives onto clipped 14-syllable rapid trap chatter without open-vowel sustain architecture",
        ],
        "limitations_and_failures": [
            "Deliberate avant-garde contrast (e.g., operatic soprano chorus hook over symphonic metal or dark trap beat) CAN succeed when the operatic lines themselves are written with sustained open vowels and sparse melodic space.",
            "Does not prove internal model training weights; treats language-delivery coupling as an observable black-box conditioning interaction.",
        ],
        "examples": {
            "apply": "Match compact 4–7 word emphatic visceral clauses + plosive attacks with harsh metal growls; match elastic vowels + rhythmic repetition with melodic Atlanta trap.",
            "avoid": "Writing a polite conversational acoustic-folk paragraph and expecting [Vocal: Brutal guttural roar] alone to salvage the performance.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-genre-playbooks", "songwriting-performed-language", "suno-int-cross-field-coordination"],
        "source_provenance": [
            _shared_prov("Cross-field language-to-performance affordance principle: construct linguistic & musical conditions jointly"),
        ],
    },
    {
        "id": "tech-vocal-atlanta-pocket-and-melodic-flow",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "Atlanta Deep Southern Pocket & Connected Melodic Flow Profiles",
        "definition": "Anchor solo chest-resonant warm low baritone rap with thick Southern drawl in either (a) 140 BPM laid-back behind-the-beat pocket shifting into crisp triplet punchlines or (b) 144 BPM connected long-breath melodic rap over sparse nocturnal 808s and shadowy pads.",
        "intended_effect": "Maintains single-vocalist timbre continuity, relaxed Southern vowel glide, and natural stress without choppy unwanted stutters.",
        "capabilities": ["regional_atlanta_drawl_pocket", "connected_melodic_rap_flow"],
        "aliases": ["Atlanta trap", "Atlanta pocket", "Atlanta melodic flow", "deep Southern pocket", "connected melodic flow", "melodic trap", "atlanta-pocket-trap", "atlanta-melodic-trap"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package"],
            "genres_conventional": ["trap", "rap", "hip-hop"],
            "genres_hybrid_experimental": ["rnb", "trap-corridos"],
            "languages": ["en-us-southern", "en"],
            "vocal_modes": ["rap_pocket", "melodic_rap"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Creator-preferred v6.1 halftime 140/144 BPM configurations (audio_proven=False; controlled accent trial pending)"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-lexicon-regional-southern-connected", "tech-groove-halftime-locked-clock"],
        "incompatibilities": [
            "Anonymous Voice A / Voice B duet splitting when one consistent Southern lead persona is intended",
            "Combining connected melodic-flow trap with choppy stop-start stutter exclusions violated by hyphenated chop spam",
        ],
        "limitations_and_failures": [
            "Regional accent cues are probabilistic stylistic targets, never guaranteed dialect reproduction.",
            "Target song durations remain non-deterministic unless strict duration caps are set.",
        ],
        "examples": {
            "apply": "144 BPM halftime nocturnal trap; deep warm male baritone with natural Georgia drawl, connected melodic phrasing, long breath groups, sustained hook, exclude choppy stop-start and vocal chops.",
            "avoid": "Prompting 'Atlanta rapper' with zero BPM/pocket/timbre detail while filling lyrics with choppy UK-drill staccatos.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["shared-atlanta-trap-regional-vocal-direction", "suno-sty-vocal-performer-profile", "kb-genre-rap-story-soul-blueprints"],
        "source_provenance": [
            _shared_prov("Sanitized Atlanta Deep Southern Pocket & Melodic Flow creative preset architecture"),
        ],
    },
    {
        "id": "tech-vocal-four-axis-duet-contrast",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "Four-Axis Multi-Vocal Acoustic Contrast & Triple-Reinforcement Turn-Taking",
        "definition": "Separate two vocalists across >=3 of 4 acoustic axes (register, timbre/grain, vocal action, spatial/expressive delivery) and reinforce turns across global Style, consistent local [Vocal: ...] headers, and (Parenthetical) overlaps without single-voice gender locks or partner-muting Exclude terms.",
        "intended_effect": "Reduces Suno two-voice timbre homogenization when no multi-voice_id slot exists.",
        "capabilities": ["multi_vocal_contrast", "triple_reinforcement_turn_taking"],
        "aliases": ["duet", "two singers", "two vocalists", "call and response", "vocal exchange", "voice separation", "homogenization"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package", "revise"],
            "genres_conventional": ["metalcore", "pop", "country", "rnb", "soul", "rap", "gospel", "rock"],
            "genres_hybrid_experimental": ["edm", "trap"],
            "languages": ["all"],
            "vocal_modes": ["duet_multi_vocal"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild"],
            "tested_contexts": ["v6.1 multi-vocal demonstrations and preregistered controlled duet trial design (audio_proven=False)"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": [
            "Anonymous [Voice A] / [Voice B] labels with identical mid-register timbre",
            "Putting 'male vocals' or 'harsh screams' in global Exclude during a mixed duet",
            "Setting a single global vocal_gender or voice_id lock on a mixed-gender duet",
        ],
        "limitations_and_failures": [
            "Voice swapping and timbral bleed still occur probabilistically across takes; section-by-section handoffs are stabler than rapid 1-line exchanges.",
            "Text-to-audio alignment cannot verify speaker identity without human listening.",
        ],
        "examples": {
            "apply": "Global Style names clear breathy female mezzo-soprano + gritty low male harsh scream; every turn repeats those exact 4-word role cues.",
            "avoid": "[Voice 1] vs [Voice 2] with two mid-register male rappers and 'harsh vocals' in Exclude.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-vocal-direction-taxonomy", "suno-vocal-duet-handoff-method", "suno-sty-vocal-performer-profile"],
        "source_provenance": [
            _shared_prov("Suno v6.1 FAQ single-voice-ID constraint & 4-axis acoustic contrast duet protocol", True),
        ],
    },
    {
        "id": "tech-vocal-metal-clean-harsh-exchange",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "Metal Clean/Harsh Exchange & Low Guttural Reinforcement",
        "definition": "Pair spacious verses supporting intimate clean vocals against down-tuned chug sections with explicit local [Vocal: Deep guttural scream], [Vocal Delivery: Raw, dry, percussive], compact visceral phrases, and targeted UPPERCASE attack words — never globally excluding clean vocals when clean/harsh contrast is intended.",
        "intended_effect": "Sharpens clean-to-harsh dynamic shock and helps elicit low harsh growls (including female extreme-metal harsh vocals that otherwise default toward clean singing).",
        "capabilities": ["clean_harsh_vocal_contrast", "female_low_harsh_metal_reinforcement"],
        "aliases": ["clean/harsh", "clean harsh", "harsh vocals", "guttural", "growl", "fry scream", "false-cord", "female guttural", "metal vocal exchange"],
        "applicability": {
            "stages": ["compose", "style", "package", "revise"],
            "genres_conventional": ["metal", "metalcore", "deathcore", "progressive-metal", "death-metal", "thrash", "alternative-metal"],
            "genres_hybrid_experimental": ["industrial", "electronic-rock"],
            "languages": ["en", "es-mx", "all"],
            "vocal_modes": ["harsh_scream_growl", "duet_multi_vocal", "clean_singing"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild"],
            "tested_contexts": ["Metal Sonic DNA Vol I-III synthesis & firsthand female clean-to-scream refinement"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-vocal-performance-lexical-affordance", "tech-prod-low-end-sub-midrange-ownership"],
        "incompatibilities": [
            "Global Exclude 'clean vocals' on a clean/harsh contrast track (reserve 'clean singing' exclusion strictly for 100% all-harsh tracks)",
            "Conflating low pitch register alone with vocal distortion/growl texture",
        ],
        "limitations_and_failures": [
            "Female low harsh growls remain harder to elicit consistently than clean singing in current models; distinguish solo multi-mode singer from two-person clean/harsh duet in Style.",
        ],
        "examples": {
            "apply": "[Verse 1] [Vocal: Breathy clean singing] -> [Breakdown] [Vocal: Deep guttural scream] + compact plosive ALL CAPS callout + (SCREAMED RESPONSE!).",
            "avoid": "Putting 'clean vocals, melodic singing' in Exclude while asking for a clean-sung Verse 1.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-metal-sonic-dna-playbook", "suno-vocal-direction-taxonomy", "suno-vocal-duet-handoff-method"],
        "source_provenance": [
            _shared_prov("Clean/harsh metalcore & extreme-metal section reinforcement and Exclude non-interference"),
            _local_prov("src-triple7-all-i-see-is-red-refinement-20261201", "Firsthand clean-to-scream & parenthetical call-and-response refinement", False),
        ],
    },
    {
        "id": "tech-vocal-uk-drill-clipped-displacement",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "UK Drill Clipped Articulation, Syncopated Displacement & Backing Accents",
        "definition": "Combine clipped consonant articulation, off-beat rhythmic displacement over 140–144 BPM sliding 808 glides and ghost-snare triplets, compact punchlines, and bounded parenthesized uppercase backing responses.",
        "intended_effect": "Creates crisp percussive drill pocket and audible emphatic backing responses without slurred Southern vowel drawl.",
        "capabilities": ["uk_drill_clipped_displacement", "conditional_parenthesized_uppercase_accents"],
        "aliases": ["UK drill", "drill cadence", "clipped articulation", "rhythmic displacement", "drill ad-libs"],
        "applicability": {
            "stages": ["compose", "style", "package"],
            "genres_conventional": ["uk-drill", "rap", "hip-hop"],
            "genres_hybrid_experimental": ["flamenco", "edm", "grime"],
            "languages": ["en-uk-drill", "en"],
            "vocal_modes": ["rap_pocket"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["UK drill v6.1 parenthesized uppercase vocal accents (creator listening + audio review; transfer to extreme metal unverified)"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": ["tech-vocal-atlanta-pocket-and-melodic-flow"],
        "limitations_and_failures": [
            "Parenthesized uppercase vocal accents produce audible backing responses and emphatic texture in UK drill but do NOT reliably establish a separate lead vocalist, and transferability to extreme metal remains under investigation.",
        ],
        "examples": {
            "apply": "142 BPM UK drill ghost-snare triplets and sliding sub glides; clipped percussive rap bars punctuated by short '(CHECK IT!)' backing accents.",
            "avoid": "Mixing UK drill clipped cadence instructions with relaxed Georgia Southern drawl on the same solo vocal.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-genre-fusion", "suno-lyric-agent-method", "songwriting-genre-playbooks"],
        "source_provenance": [
            _shared_prov("Genre-conditioned UK drill cadence and bounded parenthesized uppercase backing accents"),
        ],
    },
    # 6. microtiming_groove_humanization
    {
        "id": "tech-groove-structured-humanization",
        "revision": 1,
        "domain": "microtiming_groove_humanization",
        "title": "Structured Expressive Humanization & Relational Pocket (Not Random Jitter)",
        "definition": "Specify humanization as systematic beat-relative microtiming (laid-back snare/vocal pocket or urgent pushed ride), inter-performer kick-bass coordination, hierarchical ghost-note/accent velocity, phrase-arch timing, and section-dependent tighten/loosen shifts — never uncorrelated random timing jitter.",
        "intended_effect": "Produces authentic live-ensemble groove in boom-bap, neo-soul, funk, Americana, and organic groove metal without sounding sloppy.",
        "capabilities": ["structured_expressive_humanization_vs_random_jitter", "beat_relative_pocket_coordination"],
        "aliases": ["humanized", "humanization", "live drums", "microtiming", "microrhythm", "groove", "pocket", "behind the beat", "swing", "ghost notes", "random jitter"],
        "applicability": {
            "stages": ["style", "compose", "package", "critique"],
            "genres_conventional": ["boom-bap", "rnb", "soul", "funk", "country", "folk", "groove-metal", "alternative-metal", "rock"],
            "genres_hybrid_experimental": ["trap", "house"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Empirical microrhythm literature (Davies et al. 2013; Madison & Sioros 2014; 2024 Music Perception review)"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": [],
        "incompatibilities": [
            "Uncorrelated random onset jitter ('sloppy / out-of-time drums'), which empirically degrades groove ratings",
            "Applying loose swung live-room drum prompts when crisp quantized industrial or cyber-metal precision is requested",
        ],
        "limitations_and_failures": [
            "Microtiming provides no universal 'groove boost' across all genres; effectiveness depends on systematic pattern, tempo, instrument voicing, and style conventions (2024 Music Perception review).",
            "Prompted microtiming in Suno is qualitative conditioning; exact millisecond onset offsets require post-generation audio/MIDI measurement.",
        ],
        "examples": {
            "apply": "90 BPM unquantized swung pocket with late laid-back rimshot snare on two and four, soft snare ghost notes, and round electric bass locked tightly to kick syncopations.",
            "avoid": "Prompting 'random timing errors, loose messy drums' or applying sloppy swing to an EBM industrial grid.",
        },
        "evidence_classification": "primary_documented",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-pulse-harmony", "suno-sty-producer-brief", "kb-genre-rap-story-soul-blueprints"],
        "source_provenance": [
            _shared_prov("Davies et al. (2013, Music Perception doi:10.1525/mp.2013.30.5.497), Madison & Sioros (2014, PMC4137755), & 2024 Music Perception microrhythm review (41.3.176)", True),
        ],
    },
    {
        "id": "tech-groove-machine-tight-quantization",
        "revision": 1,
        "domain": "microtiming_groove_humanization",
        "title": "Intentional Machine-Tight Grid Quantization & Industrial Precision",
        "definition": "Lock kick, percussion, noise-gated chugs, or sequenced basslines to an ultra-tight quantized 16th/32nd/triplet grid with dry transient cutoffs and zero room wash when mechanical propulsion is idiomatic.",
        "intended_effect": "Delivers razor-sharp industrial percussion, EBM/techno drive, polymetric djent/cyber-metal, and crisp programmed trap hi-hat rolls.",
        "capabilities": ["machine_tight_industrial_quantization", "structured_expressive_humanization_vs_random_jitter"],
        "aliases": ["machine-tight", "quantized", "industrial percussion", "mechanical drums", "drum machine", "sequenced", "tight grid", "polyrhythmic precision"],
        "applicability": {
            "stages": ["style", "package", "critique"],
            "genres_conventional": ["industrial", "edm", "techno", "house", "polyrhythmic-metal", "deathcore", "trap"],
            "genres_hybrid_experimental": ["thrash", "pop", "punk"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Industrial/EDM/polyrhythmic-metal Style descriptor architecture"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prod-low-end-sub-midrange-ownership"],
        "incompatibilities": [
            "Combining 'unquantized loose live acoustic room swing' with 'razor-sharp quantized industrial machine grid' in the same section",
            "Using 'live' descriptor unintentionally (triggers stadium crowd wash and room smear)",
        ],
        "limitations_and_failures": [
            "Suno audio does not lock to sample-accurate DAW clock grid automatically; warp/quantize stems if sample-exact DAW sync is needed.",
        ],
        "examples": {
            "apply": "134 BPM razor-tight quantized industrial percussion, dry gated mechanical kick and metallic anvil snare transients locked to sequenced 16th-note synth-bass pulses, minimal room decay.",
            "avoid": "Adding 'warm loose live acoustic brushed drum swing' to a cold mechanized industrial stomp.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-pulse-harmony", "suno-sty-producer-brief", "kb-genre-metal-sonic-dna-playbook"],
        "source_provenance": [
            _shared_prov("Quantized grid articulation vs acoustic humanization role separation"),
        ],
    },
    {
        "id": "tech-groove-halftime-locked-clock",
        "revision": 1,
        "domain": "microtiming_groove_humanization",
        "title": "Locked-Clock Half-Time Backbeat Disambiguation",
        "definition": "Pair BPM with explicit meter and Beat-3 snare placement ('140 BPM locked clock, heavy half-time snare on beat three') rather than writing 'slow drop/breakdown' when perceived weight double-halving on the same clock is intended.",
        "intended_effect": "Prevents unintended master-clock tempo dragging during dubstep drops, trap pockets, and metalcore breakdowns.",
        "capabilities": ["halftime_locked_clock_disambiguation"],
        "aliases": ["half-time", "halftime", "snare on beat three", "slow breakdown defect", "BPM subdivision"],
        "applicability": {
            "stages": ["style", "compose", "package"],
            "genres_conventional": ["trap", "dubstep", "edm", "deathcore", "metalcore", "beatdown", "metal"],
            "genres_hybrid_experimental": ["pop", "rock"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["suno-v6", "suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Locked-clock half-time pulse & deterministic 4/4 breakdown arrangement verification"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": ["Bare '140 BPM' without backbeat/subdivision feel or writing 'slow tempo breakdown' when fixed-clock half-time is wanted"],
        "limitations_and_failures": [
            "Generated BPM remains approximate; always tap/measure output tempo.",
        ],
        "examples": {
            "apply": "[Breakdown] [Arrangement: Sudden half-time stomp on locked 160 BPM grid, heavy snare on beat three, silence gaps].",
            "avoid": "[Breakdown: Slow down the tempo].",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-pulse-harmony", "suno-short-form-arrangement-recipes", "suno-short-form-breakdown-method"],
        "source_provenance": [
            _shared_prov("Half-time Beat-3 stomp vs ritardando tempo-change disambiguation"),
        ],
    },
    # 7. vocal_chops_sampling_manipulation
    {
        "id": "tech-chops-rhythmic-vocal-stabs-slicing",
        "revision": 1,
        "domain": "vocal_chops_sampling_manipulation",
        "title": "Rhythmic Vocal Stabs, Sampler Slicing, Gates & Exclude Safety",
        "definition": "Distinguish sampler-sliced/retriggered rhythmic vocal stabs and gated vowel hits from ordinary sung verses: specify pitched/percussive sliced vocal fragments in local section cues + short performed vowel/syllable tokens, keep 'vocals' OUT of Exclude, and exclude 'long sung pop verses' instead.",
        "intended_effect": "Produces percussive rhythmic vocal stabs, chops, and trance-gated/sliced hooks in electronic trap, future bass, dubstep, house, and hybrid transitions.",
        "capabilities": ["vocal_chops_stabs_slicing", "electronic_trap_drop_pocket", "exclude_vocal_chop_safety"],
        "aliases": ["vocal stabs", "vocal stab", "vocal chops", "vocal chop", "slicing", "retriggering", "gated vocal", "vocal gate", "trance gate", "granular vocal", "rhythmic vocal sampling"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package", "revise"],
            "genres_conventional": ["edm", "electronic-trap", "trap", "future-bass", "dubstep", "french-house", "house", "industrial", "boom-bap"],
            "genres_hybrid_experimental": ["thrash", "metal", "deathcore", "metalcore", "pop"],
            "languages": ["all"],
            "vocal_modes": ["chopped_sampled_vocal"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild"],
            "tested_contexts": ["Electronic/synth styles show readier chop realization than conventional metal in qualitative creator tests; controlled 4-arm genre comparison pending"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": [
            "Putting 'vocals' or 'singing' in global Exclude or enabling strict zero-voice Instrumental mode when vocal stabs are desired",
            "Writing full 12-word narrative sentences inside a [Drop] expecting them to sound like sliced sampler stabs",
        ],
        "limitations_and_failures": [
            "In conventional guitar-dense metal without electronic/sampler context or rhythmic gaps, bare 'vocal chops' cues often render as normal shouted words or get masked; pair with tech-chops-hybrid-genre-sampler-bridge for non-electronic genres.",
            "Distinguish formant-filtered vowel color from vocoder chord-carrier modulation and from performed vocal stutters.",
        ],
        "examples": {
            "apply": "Electronic trap drop: Style specifies 'pitched percussive sampler-sliced vocal stabs answering 808 gaps'; Exclude lists 'long sung ballad verses'; Lyrics Drop uses '[Vocal: Chopped rhythmic vocal stabs]' + '(eh-eh — CUT!)'.",
            "avoid": "Putting 'vocals' in Exclude while requesting vocal stabs in Style.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-edm-bass-drop-playbook", "kb-bracket-phonetics-and-sample-illusions", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Ableton Simpler slicing mechanics, Native Instruments vocal-chop production guide, & EDM/trap drop field allocation", True),
        ],
    },
    {
        "id": "tech-chops-hybrid-genre-sampler-bridge",
        "revision": 1,
        "domain": "vocal_chops_sampling_manipulation",
        "title": "Cross-Genre Conditioning Bridge for Vocal Stabs in Guitar/Acoustic Genres",
        "definition": "When requesting sampler-style vocal chops or stabs in a genre where they are uncommon (e.g., thrash metal), construct a localized production bridge: carve a brief noise-gated guitar/drum vacuum or industrial-electronic sampler break, use explicit sampler-triggered syllable fragments, and reset full band instrumentation on the following section.",
        "intended_effect": "Provides supporting production and rhythmic context so uncommon vocal-chop requests are not drowned out or reinterpreted as ordinary lyrics in heavy guitar styles.",
        "capabilities": ["cross_genre_hybrid_conditioning_bridge", "vocal_chops_stabs_slicing"],
        "aliases": ["vocal stabs in thrash", "vocal chops in metal", "hybrid vocal chop bridge", "cross-genre conditioning", "uncommon effect bridge"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package"],
            "genres_conventional": ["industrial", "electronic-trap", "edm"],
            "genres_hybrid_experimental": ["thrash", "metal", "deathcore", "metalcore", "country", "rock", "punk"],
            "languages": ["all"],
            "vocal_modes": ["chopped_sampled_vocal", "harsh_scream_growl"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6-wild"],
            "tested_contexts": ["Qualitative electronic-vs-metal vocal stab disparity; 4-arm controlled experiment designed, unrun"],
            "transfer_status": "hybrid_bridge_required",
        },
        "prerequisites": ["tech-chops-rhythmic-vocal-stabs-slicing", "tech-chops-orthographic-stutter-fragmentation"],
        "incompatibilities": [
            "Continuous unbroken 190 BPM wall-of-tremolo-guitars with zero rhythmic gap or sampler cue during the chop bar",
            "Global Exclude 'electronic, synth, industrial' if an electronic sampler transition bridge is chosen (use noise-gated rhythmic break instead for purist guitar tone)",
        ],
        "limitations_and_failures": [
            "Hypothesis only that co-occurring electronic/sampler cues assist chop conditioning; Suno's internal architecture and training distribution are unverified.",
            "May introduce brief industrial/nu-metal flavor; score effect realization and core thrash genre retention separately.",
        ],
        "examples": {
            "apply": "[Transition — Gated Sampler Break]\n[Arrangement: Guitars hard-mute for two bars, dry kick and industrial sampler-sliced vocal stabs]\n[Vocal: Pitch-sliced percussive vocal stab]\n(K-K-KILL — CUT!)\n[Verse 2]\n[Arrangement: Full 190 BPM twin thrash guitars slam back in]",
            "avoid": "Appending 'with vocal stabs' to a pure 1986 thrash prompt with continuous dense lyrics and 'electronic, samples' in Exclude.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "experimental_candidate",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-genre-fusion", "kb-bracket-phonetics-and-sample-illusions", "suno-local-cue-scope"],
        "source_provenance": [
            _shared_prov("Sectional genre-fusion bridge & local cue scope reset for uncommon effect-genre combinations"),
        ],
    },
    {
        "id": "tech-chops-orthographic-stutter-fragmentation",
        "revision": 1,
        "domain": "vocal_chops_sampling_manipulation",
        "title": "Orthographic Syllable Fragmentation & Bounded Onset Stutter",
        "definition": "Trigger performed or sampler-like vocal stutters using comma-spaced vowel/consonant fragments or sparing 1–2 bar hyphenated onset repeats (st-st-static), protected against spellcheck normalization.",
        "intended_effect": "Cues rapid rhythmic consonant/vowel re-attack on focal hook turns or glitch transitions.",
        "capabilities": ["orthographic_stutter_chop", "vocal_chops_stabs_slicing"],
        "aliases": ["stutter", "glitch vocal", "hyphen stutter", "spaced syllables", "phonetic chopping"],
        "applicability": {
            "stages": ["compose", "package", "revise"],
            "genres_conventional": ["edm", "trap", "hip-hop", "boom-bap", "industrial", "hyperpop"],
            "genres_hybrid_experimental": ["metal", "deathcore", "pop"],
            "languages": ["en", "all"],
            "vocal_modes": ["chopped_sampled_vocal", "rap_pocket", "harsh_scream_growl"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Firsthand comma-spaced & repeated-letter chop observations; controlled repeat-count trial pending"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": ["Repeating hyphen stutters on every verse line (risks latching unwanted stutter across rest of verse)", "Clean acoustic ballad or traditional country unless glitch aesthetic requested"],
        "limitations_and_failures": [
            "Single isolated consonant letters can occasionally be sung as alphabet letter names ('tee', 'ee') rather than phonemes; test hyphenation vs spacing.",
        ],
        "examples": {
            "apply": "R-r-river, ri-ver RI-SING! (bounded to 1 focal hook turnaround bar).",
            "avoid": "St-st-stuttering ev-ev-every w-w-word across sixteen consecutive verse bars.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-bracket-phonetics-and-sample-illusions", "suno-lyric-agent-method"],
        "source_provenance": [
            _shared_prov("Bounded orthographic fragmentation and S20 stutter-latch guardrail"),
        ],
    },
    {
        "id": "tech-chops-paired-vintage-sample-framing",
        "revision": 1,
        "domain": "vocal_chops_sampling_manipulation",
        "title": "Paired Sample-Illusion Framing & Next-Section Full-Fidelity Reset",
        "definition": "Synthesize crate-dug vinyl/radio/soul sample illusions from 100% original text by wrapping the short phrase in paired identical tags ([Vintage Sample] ... [Vintage Sample]) followed immediately by a next-section full-fidelity modern mix reset.",
        "intended_effect": "Localizes bandwidth-limited lo-fi sample color to an intro or interlude without muddying the main beat drop or importing copyrighted audio.",
        "capabilities": ["synthetic_sample_illusion_framing"],
        "aliases": ["vintage sample", "soul sample", "radio sample", "lo-fi intro", "paired sample tag", "crate-dug illusion"],
        "applicability": {
            "stages": ["compose", "package", "revise"],
            "genres_conventional": ["boom-bap", "hip-hop", "trap", "edm", "house", "industrial"],
            "genres_hybrid_experimental": ["metal", "deathcore", "rock"],
            "languages": ["all"],
            "vocal_modes": ["chopped_sampled_vocal", "clean_singing"],
            "applicable_models": ["suno-v6", "suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Firsthand paired [Vintage Sample] production sessions; LYR-TEST-02 closing-tag mechanism unrun"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": ["Quoting copyrighted third-party lyrics inside sample blocks", "Omitting the next-section full-fidelity mix reset"],
        "limitations_and_failures": [
            "Whether the closing [Vintage Sample] tag acts as a parser close vs transition cue is unproven; pairing it with an explicit next-section [Arrangement: Full-fidelity studio mix enters] reset prevents lo-fi bleed.",
        ],
        "examples": {
            "apply": "[Intro]\n[Vintage Sample]\nCount your silver while the river's low\n[Vintage Sample]\n[Verse 1]\n[Arrangement: Full-fidelity modern punchy drums and clean deep sub slam in]",
            "avoid": "Opening [Vintage Sample] in Intro with no closing boundary or mix reset before Verse 1.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-bracket-phonetics-and-sample-illusions", "suno-local-cue-scope"],
        "source_provenance": [
            _shared_prov("Synthetic paired-tag sample framing with mandatory full-fidelity next-section reset"),
        ],
    },
    # 8. instrumentation_arrangement_production
    {
        "id": "tech-prod-low-end-sub-midrange-ownership",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Clean Sub-Fundamental vs Midrange Timbre Frequency Ownership",
        "definition": "Assign the deep mono sub fundamental to exactly one low-end owner (clean sub / 808 / articulate bass fundamental) while shaping guitars, Reese/FM synths, or bajo quinto strings with controlled low-end cutoffs and midrange articulation.",
        "intended_effect": "Prevents low-mid frequency sludge in high-gain metal, dubstep/EDM drops, halftime trap, and trap-corridos.",
        "capabilities": ["metal_sonic_dna_low_end_ownership", "thrash_metal_sonic_dna", "sub_vs_midrange_separation"],
        "aliases": ["low-end ownership", "sub bass", "palm-muted guitar", "Reese bass", "frequency separation", "muddy metal", "808 separation"],
        "applicability": {
            "stages": ["style", "package", "critique", "revise"],
            "genres_conventional": ["metal", "thrash", "deathcore", "metalcore", "edm", "dubstep", "trap", "trap-corridos", "industrial"],
            "genres_hybrid_experimental": ["all-genres"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Metal Sonic DNA Vol I-III, EDM Vol V, and relational descriptor playbooks"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": ["Prompting bare 'massive heavy bass and massive low guitars' with no frequency division", "Confusing monophonic/midrange detuned Reese bass with polyphonic supersaw chords"],
        "limitations_and_failures": [
            "Naming commercial VST plugins (Serum, Neural DSP) acts as noisy text tokens rather than actual DSP signal routing; describe audible acoustic relationships.",
        ],
        "examples": {
            "apply": "Wide noise-gated palm-muted rhythm guitars with controlled low end over an articulate clean-fundamental bass and punchy dry kick/snare transients.",
            "avoid": "Heavy guitars, heavy bass, heavy sub, booming drums, stadium live reverb.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-metal-sonic-dna-playbook", "kb-genre-edm-bass-drop-playbook", "suno-sty-producer-brief"],
        "source_provenance": [
            _shared_prov("Relational low-end vs midrange ownership across metal, bass music, and hybrid strings"),
        ],
    },
    {
        "id": "tech-prod-short-form-30s-bar-budget",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Short-Form 30s/60s Bar-Budget Math & Cue-Only Instrumental Discipline",
        "definition": "Budget short clips using exact 4/4 bar arithmetic (e.g., 30s at 160 BPM = 20 bars across 3–4 compact sections: immediate impact -> groove/build -> breakdown/drop -> hard synchronized final hit), omitting all vocal cues and putting 'vocals, singing, spoken word' in Exclude for pure instrumentals.",
        "intended_effect": "Maximizes immediate impact and natural ending resolution inside 30-second and 60-second clips without abrupt mid-riff cutoffs or vocal leakage.",
        "capabilities": ["short_form_30s_bar_budget", "instrumental_cue_only_zero_vocals"],
        "aliases": ["30-second", "30 second", "60-second", "short-form", "instrumental breakdown", "no vocals", "without vocals", "bar budget", "duration cap"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package"],
            "genres_conventional": ["deathcore", "beatdown", "djent", "thrash", "metal", "dubstep", "edm", "trap"],
            "genres_hybrid_experimental": ["all-genres"],
            "languages": ["all"],
            "vocal_modes": ["instrumental_none"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild"],
            "tested_contexts": ["Deterministic 32-combination 4/4 breakdown compiler & Suno strict duration cap contract"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-groove-halftime-locked-clock", "tech-prod-positive-breakdown-chug-role"],
        "incompatibilities": [
            "Pasting a 10-section full-song verse/chorus/bridge outline into a 30-second clip",
            "Including sung words or [Vocal: ...] tags in an instrumental-only breakdown",
        ],
        "limitations_and_failures": [
            "Suno's duration parameter with strict cap sets an upper bound, NOT a guaranteed natural cadence ending; compact bar budgets reduce mid-phrase cutoffs.",
        ],
        "examples": {
            "apply": "30s 160 BPM deathcore instrumental (20 bars): [Intro Impact 4 bars] -> [Tension Build 4 bars] -> [Half-Time Breakdown 8 bars] -> [Final Stomp & Hard Stop 4 bars]; Exclude: vocals, singing, spoken word, fade-out.",
            "avoid": "30-second clip containing Intro, Verse 1, Pre-Chorus, Chorus, Verse 2, Bridge, Guitar Solo, Outro.",
        },
        "evidence_classification": "primary_documented",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-short-form-arrangement-recipes", "suno-short-form-breakdown-method", "suno-v61-model-evidence"],
        "source_provenance": [
            _shared_prov("Suno duration cap documentation & deterministic 4/4 short-form bar-budget math", True),
        ],
    },
    {
        "id": "tech-prod-positive-breakdown-chug-role",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Positive Rhythmic Breakdown Chug Role (Preventing 1980s Shred-Solo Drift)",
        "definition": "Prevent heavy metal breakdowns from drifting into 1980s melodic lead solos by specifying positive rhythmic guitar roles (syncopated palm-muted low-string chugs, stop-start silence gaps, dissonant stabs, half-time drum accents) and excluding narrow 'melodic guitar solo, 80s shred lead' rather than broad 'solo'.",
        "intended_effect": "Keeps metal breakdowns percussive and riff-focused without accidentally suppressing the breakdown section itself.",
        "capabilities": ["positive_breakdown_chug_not_solo", "short_form_30s_bar_budget"],
        "aliases": ["breakdown not solo", "1980s solo", "shred solo drift", "palm-muted chugs", "breakdown guitar role"],
        "applicability": {
            "stages": ["style", "compose", "package", "revise"],
            "genres_conventional": ["metal", "deathcore", "metalcore", "beatdown", "thrash", "groove-metal", "polyrhythmic-metal"],
            "genres_hybrid_experimental": ["industrial"],
            "languages": ["all"],
            "vocal_modes": ["instrumental_none", "harsh_scream_growl", "any"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6-family"],
            "tested_contexts": ["Percussive metal breakdown refinement & deterministic 4/4 chug recipe"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-groove-halftime-locked-clock"],
        "incompatibilities": ["Broad 'solo, guitar' in Exclude, which can suppress instrumental breakdown focus entirely"],
        "limitations_and_failures": [
            "Drop tunings (Drop A, Drop B) describe pitch/timbre target, not verified physical string-count simulation.",
        ],
        "examples": {
            "apply": "Style: syncopated low-tuned palm-muted rhythm guitar chugs with abrupt noise-gated silence rests and half-time China-cymbal snare stomps; Exclude: melodic shred lead, 80s arena guitar solo.",
            "avoid": "Style: heavy metal breakdown; Exclude: solo, lead guitar.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-genre-metal-sonic-dna-playbook", "suno-short-form-arrangement-recipes", "suno-short-form-breakdown-method", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Positive rhythmic chug role assignment and targeted shred-lead exclusion"),
        ],
    },
    {
        "id": "tech-prod-immediate-onset-targeted-exclude",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Immediate Riff/Vocal Onset Without Suppressing Backing Responses",
        "definition": "Eliminate meandering ambient warm-ups by declaring immediate bar-1 riff/vocal entry positively in Style and opening section cues, pairing narrow 'extended ambient intro, nonlexical vocal warm-up' in Exclude while avoiding global 'no ad-libs' whenever parenthetical responses are used.",
        "intended_effect": "Starts tracks immediately with energy while preserving intentional '(Parenthetical)' call-and-response hooks.",
        "capabilities": ["immediate_onset_preserve_adlibs"],
        "aliases": ["no intro keep ad-libs", "long intro", "immediate onset", "vocal warm-up", "instant riff"],
        "applicability": {
            "stages": ["style", "compose", "package"],
            "genres_conventional": ["all-genres", "metal", "thrash", "trap", "rap", "edm", "pop"],
            "genres_hybrid_experimental": [],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["190 BPM thrash immediate-riff prompt & vocal response preservation checks"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": ["Global 'ad-libs, backing vocals' in Exclude on songs containing (Parenthetical) responses"],
        "limitations_and_failures": [
            "First-riff/first-lyric onset latency varies across takes; verify in generated audio.",
        ],
        "examples": {
            "apply": "Style: immediate explosive bar-one riff and upfront vocal entry; Exclude: extended ambient intro, long fade-in.",
            "avoid": "Exclude: intro, ad-libs, backing vocals (on a call-and-response chorus).",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-field-allocation", "suno-local-cue-scope"],
        "source_provenance": [
            _shared_prov("Targeted intro exclusion vs global ad-lib collateral-damage rule"),
        ],
    },
    # 9. prompt_notation_model_behavior
    {
        "id": "tech-notation-house-bracket-parentheses-split",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Separate-Line House Bracket Standard & Square-vs-Parentheses Firewall",
        "definition": "Place one concise 2–7 word unsung meta-direction per [Square Bracket] line ([Section], [Vocal: ...], [Vocal Delivery: ...]) at actual state shifts, and restrict (Parentheses) 100% to performed secondary words/vocables — never stage directions.",
        "intended_effect": "Prevents Suno from singing stage directions aloud ('whispered echoes') and avoids 12+ gimmick-cue coherence collapse.",
        "capabilities": ["house_bracket_vs_parentheses_rule", "cue_density_budgeting"],
        "aliases": ["house bracket standard", "square brackets", "stage directions in parentheses", "sung instructions", "cue density", "bracket grammar"],
        "applicability": {
            "stages": ["compose", "style", "package", "revise"],
            "genres_conventional": ["all-genres"],
            "genres_hybrid_experimental": [],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["suno-v6", "suno-v6-wild", "suno-v6.1", "suno-v6.1-wild"],
            "tested_contexts": ["Project authoring standard & S21 sung-instruction failure prevention; LYR-TEST-01 format A/B unrun"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": [],
        "incompatibilities": [
            "Stage directions inside parentheses such as '(whispered echoes)' or '(softly)'",
            "Stacking 12+ heterogeneous novelty cues across a single short song",
        ],
        "limitations_and_failures": [
            "House convention is an authoring discipline, NOT a published formal Suno parser grammar; preserve working historical prompts during surgical edits unless asked to reformat.",
        ],
        "examples": {
            "apply": "[Chorus]\n[Vocal: Layered harsh scream]\n[Vocal Delivery: Raw, cathartic chest force]\nTEAR THE PLASTER!\n(FROM THE FRAME!)",
            "avoid": "[Chorus: screamed and loud with big drums] Tear the plaster (whispered softly with echo)",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-lyric-agent-method", "suno-local-cue-scope"],
        "source_provenance": [
            _shared_prov("Separate-line [Section]/[Vocal]/[Vocal Delivery] convention and parentheses performed-words firewall"),
        ],
    },
    {
        "id": "tech-notation-parenthetical-secondary-passage",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Full Secondary-Singer Parenthetical Passages vs Short Ad-Lib Responses",
        "definition": "Use (Parentheses) around performed words not only for short 1–3 word ad-libs, but optionally across complete multi-line alternate-singer passages, reinforcing distinct register/timbre in Style and local [Vocal: ...] headers.",
        "intended_effect": "Prompts audible backing/secondary vocal texture or foreground alternate-vocalist passages while preserving exact lyric words through edits.",
        "capabilities": ["parenthetical_secondary_vocal_passage", "multi_vocal_contrast", "house_bracket_vs_parentheses_rule"],
        "aliases": ["parentheses", "parenthetical", "secondary singer", "second singer", "alternate singer", "parenthesized passage", "ad-libs", "backing passage"],
        "applicability": {
            "stages": ["compose", "style", "package", "revise"],
            "genres_conventional": ["rap", "trap", "uk-drill", "rnb", "soul", "metalcore", "pop", "rock", "gospel"],
            "genres_hybrid_experimental": ["country", "edm"],
            "languages": ["all"],
            "vocal_modes": ["duet_multi_vocal", "rap_pocket", "clean_singing", "harsh_scream_growl"],
            "applicable_models": ["suno-v6.1", "suno-v6.1-wild", "suno-v6-family"],
            "tested_contexts": ["Firsthand multi-line parenthetical verse & UK drill uppercase backing trials (foreground vs backing realization varies across takes)"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split", "tech-vocal-four-axis-duet-contrast"],
        "incompatibilities": [
            "Putting non-sung instructions inside parentheses ('(second singer enters here)')",
            "Assuming parentheses alone deterministically guarantee a separate human voice identity without acoustic register/timbre contrast",
            "Global Exclude 'ad-libs, backing vocals'",
        ],
        "limitations_and_failures": [
            "Across takes, a full parenthesized verse may render either as recessed backing layer OR foreground alternate singer, and voice identity may occasionally swap or blend; verify both takes by listening.",
        ],
        "examples": {
            "apply": "[Verse 2]\n[Vocal: Deep coarse bass-baritone response voice]\n[Vocal Delivery: Dry, heavy, behind-the-beat contrast]\n(Sign the receipt while the ink's still wet)\n(Count every promise they plan to forget)",
            "avoid": "(Verse 2 sung by second deeper rapper) Sign the receipt while the ink's still wet",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["suno-lyric-agent-method", "suno-vocal-direction-taxonomy", "suno-vocal-duet-handoff-method"],
        "source_provenance": [
            _shared_prov("Performed-words parenthetical convention extended to full secondary passages with acoustic-contrast reinforcement"),
        ],
    },
    {
        "id": "tech-notation-uppercase-escalation-elongation",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Targeted ALL CAPS Intensity Escalation & Bounded Vowel Elongation",
        "definition": "Use selective ALL CAPS (or 3-step ellipses -> ALL CAPS escalation) on climax/shout words and 3–5 repeated vowel letters (ruuuun, staaay) on held peaks, preserving capitalization verbatim across revisions.",
        "intended_effect": "Biases vocal intensity toward emphatic projection or screamed climax without cluttering brackets.",
        "capabilities": ["uppercase_intensity_escalation", "bounded_vowel_elongation"],
        "aliases": ["ALL CAPS", "uppercase", "capitalization", "shout emphasis", "vowel elongation", "ellipses build"],
        "applicability": {
            "stages": ["compose", "package", "revise"],
            "genres_conventional": ["metal", "metalcore", "deathcore", "rap", "uk-drill", "trap", "rock", "soul", "pop"],
            "genres_hybrid_experimental": ["all-lyric-genres"],
            "languages": ["all"],
            "vocal_modes": ["harsh_scream_growl", "rap_pocket", "clean_singing", "duet_multi_vocal"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Firsthand ellipses-to-CAPS scream builds & 3-5 letter vowel-hold demos"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-prosody-vowel-consonant-matching"],
        "incompatibilities": ["Writing an entire 3-minute soft ballad in ALL CAPS", "15-letter vowel strings ('looooooooooooooove') that garble TTS pronunciation"],
        "limitations_and_failures": [
            "Uppercase is an observed intensity tendency, not a deterministic scream command.",
        ],
        "examples": {
            "apply": "Holding back...\nHolding...\nHOLDING NOTHING!",
            "avoid": "EVERY SINGLE QUIET WHISPERED VERSE LINE WRITTEN IN SOLID ALL CAPS.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["kb-bracket-phonetics-and-sample-illusions", "suno-lyric-agent-method"],
        "source_provenance": [
            _shared_prov("Three-step ellipses-to-CAPS intensity escalation and bounded 3-5 vowel elongation"),
        ],
    },
    {
        "id": "tech-notation-contested-diacritic-hold",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Experimental English Diacritic & IPA Stress Markers (Contested / Hold)",
        "definition": "Experimental insertion of non-native acute/grave/macron diacritics or IPA symbols onto English words in an attempt to steer lexical stress or vowel quality; kept strictly separate from canonical lyrics.",
        "intended_effect": "Hypothesized micro-stress or vowel-color steering on ambiguous English words.",
        "capabilities": ["contested_diacritic_experiment_boundary"],
        "aliases": ["diacritics", "acute accent", "IPA stress", "macron", "diaeresis", "experimental stress marks"],
        "applicability": {
            "stages": ["revise", "feedback"],
            "genres_conventional": ["rap", "trap"],
            "genres_hybrid_experimental": ["all-lyric-genres"],
            "languages": ["en"],
            "vocal_modes": ["rap_pocket", "melodic_rap", "clean_singing"],
            "applicable_models": ["suno-v6.1"],
            "tested_contexts": ["On Paper 777 vs 888 acute-accent comparison (confounded remaster sources; mixed/indistinguishable stress, 'prícey' distorted toward 'prece/priest')"],
            "transfer_status": "contested_experimental",
        },
        "prerequisites": [],
        "incompatibilities": [
            "Never mutate canonical English user lyrics with artificial diacritics or raw IPA symbols by default",
            "Do not confuse native Spanish orthographical tildes (canción, atrás) — which ARE standard Spanish spelling — with artificial diacritics added to English words",
        ],
        "limitations_and_failures": [
            "Contested/mixed evidence: founder could not confidently isolate intended stress shifts on marked English words and observed unwanted vowel-quality distortion ('prícey' -> 'prece/priest').",
            "IPA symbols (ˈ, ː) are NOT supported Suno lyric syntax and risk literal symbol skip or TTS misread.",
        ],
        "examples": {
            "apply": "Keep canonical English spelling clean ('pricey'); if pronunciation fails on a proper noun, test plain phonetic respelling ('Pres-kit') in an isolated experimental branch.",
            "avoid": "Sprinkling acute accents ('prícey', 'gránd') or IPA ('ˈpraɪsi') into English lyrics as an assumed stress rule.",
        },
        "evidence_classification": "contested_or_mixed",
        "audio_proven": False,
        "validation_status": "contested_hold",
        "visibility": "local",
        "canonical_record_ids": ["kb-bracket-phonetics-and-sample-illusions", "songwriting-performed-language"],
        "source_provenance": [
            _local_prov("src-triple7-lyric-observations-20261130", "Founder phonetic experiments & journal/2026-12-16-songcraft-research-supplement-chatgpt.md N05/N06 On Paper 777/888 mixed findings", False),
        ],
    },
    {
        "id": "tech-notation-reference-structural-translation",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Reference-Informed Structural Feature Extraction & Zero-Copy DNA Translation",
        "definition": "Translate reference tracks, artists, or eras into aggregate non-reconstructive structural/prosodic/affordance distributions (section density, stress/syllable variance, rhyme placement, content-word ratio, open-vowel vs plosive affordances) and functional influence slots, then compose 100% original lyrics and sanitized Style descriptors.",
        "intended_effect": "Captures the performable architectural mechanics of an admired reference approach without copying lyrics, melodies, or leaking artist/song names.",
        "capabilities": ["reference_structural_feature_extraction", "stylistic_dna_slot_decomposition", "zero_lyric_imitation_firewall"],
        "aliases": ["reference-informed", "reference song", "reference track", "inspired by", "in the style of", "stylistic DNA", "analyze reference", "LRCLIB", "reference features"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package", "critique"],
            "genres_conventional": ["all-genres"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Authorized LRCLIB/Genius aggregate metadata adapter + Playbook 2.4 Stylistic DNA slot assignment"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-prosody-melodic-math-stress-groups"],
        "incompatibilities": [
            "Copying or closely paraphrasing reference lyric lines, catchphrases, or proper nouns",
            "Leaving reference artist, vocalist, album, or track names in Title, Style, Lyrics, or Exclude",
            "Equating written reference line counts with musical bars or claiming F0/microtiming features from plain text alone",
        ],
        "limitations_and_failures": [
            "Plain lyrics and LRC line timestamps cannot establish sung pitch contour (F0), microtiming pocket, vocal distortion grain, or exact bar-grid alignment without audio analysis.",
        ],
        "examples": {
            "apply": "Extract aggregate cadence profile (e.g., 4-line verses alternating 12-syl internal-rhyme setups with 7-syl open-vowel hooks, 0.58 content-word density) -> write an original scene and sanitized 6-slot Style.",
            "avoid": "Rewriting a famous song's hook with synonyms or putting 'sound like [Artist Name]' in Style.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-stylistic-dna", "songwriting-standalone-translation", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Aggregate structural feature abstraction, text-vs-audio boundary, and zero-copy Stylistic DNA translation"),
        ],
    },
    {
        "id": "tech-vocal-expressive-inflection-and-layering",
        "revision": 1,
        "domain": "vocal_delivery_affordance",
        "title": "Expressive Vocal Inflection, Layering & Three-Axis Descriptor Separation",
        "definition": "Separate arrangement atmosphere/vibe (spatial harmonic environment), vocal delivery emotion (performer conviction), and temporal attack ('explosive' = sudden dynamic burst onset, not steady vocal grain), while specifying concrete expressive vocal mechanics (pitch inflection, vibrato depth, phrase-final lengthening, breath timing, formant color, dry single lead vs tight double-tracking).",
        "intended_effect": "Prevents muddy adjective collisions in Style and Vocal Delivery cues and distinguishes text-prompted vocal articulation from audio-only acoustic parameters.",
        "capabilities": ["expressive_vocal_mechanics_taxonomy", "atmosphere_emotion_attack_separation"],
        "aliases": ["pitch inflection", "vibrato depth", "phrase-final lengthening", "breath timing", "formant shifts", "double-tracking", "atmosphere vs emotion", "explosive attack", "dynamics in delivery"],
        "applicability": {
            "stages": ["compose", "style", "package", "critique", "revise"],
            "genres_conventional": ["all-vocal-genres"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["all"],
            "vocal_modes": ["clean_singing", "harsh_scream_growl", "melodic_rap", "rap_pocket", "duet_multi_vocal"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Vocal production literature & descriptor axis audit; exact vibrato/formant trajectories require audio verification"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-vocal-performance-lexical-affordance"],
        "incompatibilities": [
            "Using temporal burst words ('explosive') as if they described steady vocal timbre or distortion grain",
            "Conflating arrangement atmosphere ('nocturnal cavernous dread') with vocal delivery posture ('restrained dry conviction')",
            "Claiming verified vibrato depth, microtiming offset, or formant shift from lyric text without audio measurement",
        ],
        "limitations_and_failures": [
            "Generative audio models interpret vibrato, formant, and double-tracking descriptors probabilistically rather than as deterministic DSP parameters.",
        ],
        "examples": {
            "apply": "Style atmosphere: nocturnal industrial tension. [Vocal: Dry close-mic baritone lead, tight chorus double-tracking] [Vocal Delivery: Restrained verse breath timing -> sudden explosive chorus downbeat attack, controlled phrase-final lengthening].",
            "avoid": "[Vocal: Explosive dark emotional atmospheric vibe voice]",
        },
        "evidence_classification": "primary_documented",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-vocal-direction-taxonomy", "songwriting-emotional-direction"],
        "source_provenance": [
            _shared_prov("Vocal performance production taxonomy (pitch inflection, vibrato, breath timing, phrase-final lengthening, double-tracking) and atmosphere/emotion/attack separation"),
        ],
    },
    {
        "id": "tech-notation-inline-vs-standalone-parentheses",
        "revision": 1,
        "domain": "prompt_notation_model_behavior",
        "title": "Inline Same-Line vs Standalone Next-Line Parenthetical Vocal Placement",
        "definition": "Distinguish same-line inline parenthetical tails ('Lead phrase here (RESPONSE!)') from standalone next-line parenthetical responses ('(RESPONSE!)'); preserve the author's chosen line placement across revisions rather than silently merging or splitting lines.",
        "intended_effect": "Respects potential differences in vocal phrase continuity, breath gap, and lead-to-backing voice carryover between inline and standalone parenthetical calls.",
        "capabilities": ["inline_vs_standalone_parenthetical_geometry", "house_bracket_vs_parentheses_rule"],
        "aliases": ["inline parentheses", "standalone parentheses", "same-line ad-lib", "next-line backing vocal", "parenthetical carryover"],
        "applicability": {
            "stages": ["compose", "package", "critique", "revise", "feedback"],
            "genres_conventional": ["metal", "metalcore", "rap", "trap", "uk-drill", "rnb", "pop"],
            "genres_hybrid_experimental": ["all-lyric-genres"],
            "languages": ["all"],
            "vocal_modes": ["duet_multi_vocal", "harsh_scream_growl", "rap_pocket", "clean_singing"],
            "applicable_models": ["suno-v6.1", "suno-v6-family"],
            "tested_contexts": ["Live clean-to-harsh & rap ad-lib comparisons observing potential voice carryover differences between inline and standalone lines"],
            "transfer_status": "model_conditioned",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": [
            "Silently collapsing standalone '(RESPONSE!)' lines onto the end of lead lines (or splitting inline tails) during targeted revisions without creator request",
            "Putting unsung stage directions inside inline or standalone parentheses",
        ],
        "limitations_and_failures": [
            "Voice separation between inline and standalone parentheses remains probabilistic across sibling takes and requires listening confirmation.",
        ],
        "examples": {
            "apply": "Use standalone next-line '(SEVER THE WIRE!)' after a clean line when testing distinct call-and-response separation; use inline 'Locked in the pocket (brrt!)' for tight same-breath punctuation.",
            "avoid": "Reformatting a working standalone parenthetical callout into an inline tail during an unrelated verse edit.",
        },
        "evidence_classification": "firsthand_observation",
        "audio_proven": False,
        "validation_status": "conditionally_supported",
        "visibility": "shared",
        "canonical_record_ids": ["suno-lyric-agent-method", "suno-vocal-duet-handoff-method"],
        "source_provenance": [
            _shared_prov("Inline versus standalone parenthetical placement observation and surgical line-geometry preservation rule"),
        ],
    },
    {
        "id": "tech-prod-metal-motif-interlock-and-intervals",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Modern Metal Riff Motif Variation, Kick-Chug Interlock & Interval vs Harmonic Precision",
        "definition": "Anchor modern heavy verses and breakdowns around a recognizable rhythmic/pitched guitar motif with deliberate rests and variation, lock double-kick bursts strictly to palm-muted low-string chug subdivisions against half-time snare contrast, and distinguish harmonic pitch intervals (dissonant tritone, minor second, minor ninth vs consonant octave) from physical guitar harmonics (natural, pinch, or artificial harmonics).",
        "intended_effect": "Produces cohesive modern heavy riff architecture while avoiding twangy ornamented intros, accidental high-register deathcore lead bias, and music-theory terminology confusion.",
        "capabilities": ["metal_riff_motif_and_kick_chug_interlock", "harmonic_interval_vs_guitar_harmonic_precision"],
        "aliases": ["kick-to-chug interlock", "riff motif variation", "tritone", "minor second", "minor ninth", "pinch harmonic", "natural harmonic", "metal half-time snare", "distorted rhythm intro"],
        "applicability": {
            "stages": ["develop", "style", "package", "critique", "revise"],
            "genres_conventional": ["metal", "metalcore", "thrash", "groove-metal", "polyrhythmic-metal"],
            "genres_hybrid_experimental": ["industrial", "deathcore"],
            "languages": ["all"],
            "vocal_modes": ["harsh_scream_growl", "clean_singing", "duet_multi_vocal", "instrumental_none"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Modern heavy guitar/drum arrangement direction and intro/register conditioning reviews"],
            "transfer_status": "genre_conditioned",
        },
        "prerequisites": ["tech-prod-positive-breakdown-chug-role", "tech-prod-low-end-sub-midrange-ownership"],
        "incompatibilities": [
            "Confusing dissonant pitch intervals ('tritone / minor-second dissonance') with right-hand string-node techniques ('pinch harmonics / natural harmonics')",
            "Defaulting automatically to the genre label 'deathcore' when low harsh vocals are requested without deathcore in the brief",
            "Leaving metal intros unspecified so guitars drift into twangy or ornamented clean leads instead of positive tight high-gain rhythm riffing",
        ],
        "limitations_and_failures": [
            "Prompted interval names bias harmonic mood (dissonant vs octave-locked) rather than enforcing exact score-level pitch transcription.",
        ],
        "examples": {
            "apply": "Tight high-gain rhythm guitar intro stating a syncopated low-register riff motif with noise-gated rests, double-kick locked to palm-muted chug subdivisions, half-time snare crack on Beat 3, dissonant minor-second accents.",
            "avoid": "Generic 'deathcore' tag when low groove-metal harsh vocals are wanted, or writing 'consonant tritone harmonics' conflating intervals with pinch harmonics.",
        },
        "evidence_classification": "practitioner_consensus",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["songwriting-genre-playbooks", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Modern heavy guitar motif variation, kick-to-chug rhythmic interlock, and harmonic-interval vs guitar-technique organology"),
        ],
    },
    {
        "id": "tech-prod-bass-synth-envelope-interaction",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Bass & Synthesizer Audible Envelope Interaction and Role Separation",
        "definition": "Translate synth and bass hardware/plugin concepts into audible envelope, register, and rhythmic call-and-response relationships: pair a clean centered mono sub anchor ducking around the kick with a distinct midrange bass/synth reply (short damped pluck, growl, or filtered chord stab) and withhold higher-register synth motifs until impact.",
        "intended_effect": "Replaces vague equipment lists ('Serum bass and synths') with concrete audible groove and frequency interactions across electronic, house, bass music, and hybrid styles.",
        "capabilities": ["bass_synth_envelope_interaction", "gear_to_audible_translation", "sub_vs_midrange_separation"],
        "aliases": ["bass synth interaction", "plucked bass", "bass replies", "filter envelope", "withheld synth", "midrange synth", "sub ducking", "bass stabs", "synth stabs"],
        "applicability": {
            "stages": ["develop", "style", "package", "critique", "revise"],
            "genres_conventional": ["edm", "house", "dubstep", "future-bass", "electronic-trap", "techno", "industrial", "pop", "rnb"],
            "genres_hybrid_experimental": ["all-genres"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Producer-brief gear-to-audible translation & EDM/house bass-interaction audits (controlled audio trials pending)"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-prod-low-end-sub-midrange-ownership"],
        "incompatibilities": [
            "Listing commercial synth/plugin brand names without describing audible envelope, filter, or rhythmic behavior",
            "Stacking competing full-range bass and dense pads continuously across intro, build, and drop with no rests",
        ],
        "limitations_and_failures": [
            "Suno does not execute named DAW plugins or exact millisecond sidechain curves; audible interaction descriptors remain probabilistic until verified in listening trials.",
        ],
        "examples": {
            "apply": "Centered mono sub bass ducking tightly around a short-decay kick, answered in rhythmic rests by a low-passed plucked mid-bass stab while a warm synth lead motif stays withheld until the drop.",
            "avoid": "Massive Serum bass, Vital synths, booming sub, warm lush pads everywhere.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-sty-producer-brief", "kb-genre-edm-bass-drop-playbook", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Relational producer-brief gear-to-audible translation and bass-to-synth frequency/envelope role separation"),
        ],
    },
    {
        "id": "tech-prod-tension-subtraction-release-arc",
        "revision": 1,
        "domain": "instrumentation_arrangement_production",
        "title": "Harmonic/Rhythmic Tension, Pre-Impact Subtraction & Local-to-Global Release Coordination",
        "definition": "Build arrangement contrast through deliberate subtraction and release—filtering or pulling out kick and sub before impact, withholding the primary drop/chorus motif until release, pairing local [Arrangement]/[Vocal Delivery] state shifts with explicit reset cues, and varying the second drop/chorus rhythmically or registrally rather than merely louder.",
        "intended_effect": "Prevents flat unchanging loops and keeps section-local cues synchronized with global Style descriptors and active arrangement plans.",
        "capabilities": ["tension_subtraction_release_arc", "local_cue_global_style_coordination"],
        "aliases": ["pre-drop subtraction", "filtered breakdown", "withheld drop motif", "tension and release", "kick subtraction", "drop contrast", "arrangement release", "filter sweep"],
        "applicability": {
            "stages": ["develop", "compose", "style", "package", "critique", "revise"],
            "genres_conventional": ["all-genres"],
            "genres_hybrid_experimental": ["hybrid"],
            "languages": ["all"],
            "vocal_modes": ["any"],
            "applicable_models": ["model-independent", "suno-v6-family"],
            "tested_contexts": ["Cross-field coordination, local cue scope reset discipline, and EDM/rock build-release audits"],
            "transfer_status": "broadly_applicable",
        },
        "prerequisites": ["tech-notation-house-bracket-parentheses-split"],
        "incompatibilities": [
            "Writing generic 'build and drop' with no concrete subtraction, timbral filter change, or motif contrast",
            "Leaving local section brackets or active creative plan out of sync with revised lyrics or global Style",
        ],
        "limitations_and_failures": [
            "Local cue reset timing and exact drop bar counts remain probabilistic in generative audio and require listening verification.",
        ],
        "examples": {
            "apply": "[Build] [Arrangement: Filter sweeps open while kick and sub drop out for two bars of tension] -> [Drop] [Arrangement: Full mono sub groove and withheld lead motif slam in together].",
            "avoid": "Global Style: 'build and drop' with identical full instrumentation running flat across every section.",
        },
        "evidence_classification": "attributed_inference",
        "audio_proven": False,
        "validation_status": "reviewed_operational",
        "visibility": "shared",
        "canonical_record_ids": ["suno-local-cue-scope", "suno-int-cross-field-coordination", "suno-sty-pulse-harmony", "suno-sty-field-allocation"],
        "source_provenance": [
            _shared_prov("Arrangement subtraction-before-release arc and local-cue-to-global-Style coordination discipline"),
        ],
    },
)


def default_technique_registry():
    """Return a validated deep copy of the canonical versioned technique registry."""
    return validate_technique_registry({
        "schema": TECHNIQUE_REGISTRY_SCHEMA,
        "version": TECHNIQUE_REGISTRY_VERSION,
        "techniques": deepcopy(list(_DEFAULT_TECHNIQUES)),
    })


def list_techniques(*, domain=None, visibility="shared", stage=None, genre=None, include_contested=False):
    """Filter techniques by functional domain, visibility boundary, stage, and genre."""
    reg = default_technique_registry()
    if domain is not None and domain not in FUNCTIONAL_DOMAINS:
        raise TechniqueRegistryError(f"Unknown functional domain: {domain!r}")
    out = []
    for item in reg["techniques"]:
        proj = project_technique_for_visibility(item, visibility)
        if proj is None:
            continue
        if not include_contested and proj["validation_status"] == "contested_hold":
            continue
        if domain is not None and proj["domain"] != domain:
            continue
        if stage is not None and stage not in proj["applicability"]["stages"]:
            continue
        if genre is not None:
            g = genre.strip().casefold()
            conv = {x.casefold() for x in proj["applicability"]["genres_conventional"]}
            hyb = {x.casefold() for x in proj["applicability"]["genres_hybrid_experimental"]}
            universal = {"all-genres", "all-lyric-genres", "all-vocal-genres"}
            if g not in conv and g not in hyb and not (conv & universal):
                continue
        out.append(proj)
    return out


def get_technique(technique_id, *, visibility="shared"):
    """Look up one technique by stable ID respecting visibility isolation."""
    reg = default_technique_registry()
    for item in reg["techniques"]:
        if item["id"] == technique_id:
            return project_technique_for_visibility(item, visibility)
    return None


def bind_registry_to_store(store, *, visibility=None, registry=None):
    """Bind validated techniques to reviewed canonical records actually present in `store`.

    - Automatically infers `visibility='shared'` when the store contains no reviewed
      `local` records (e.g., isolated customer workspaces), preventing any `local`
      founder technique or provenance from ever entering a customer workspace.
    - Resolves exact `id`, `revision`, and `sha256` for every linked canonical record
      present in `store.current()` (excluding `disputed`, `superseded`, `plan`, or
      `creative_retrieval=False` archived records).
    - Drops any technique that has zero active reviewed canonical anchor records in
      `store`, so synthetic negative-control stores with no eligible records emit `[]`.
    """
    reg = validate_technique_registry(registry) if registry is not None else default_technique_registry()
    current = store.current()
    has_local_reviewed = any(
        r.get("status") == "reviewed" and r.get("visibility") == "local"
        for r in current.values()
    )
    effective_vis = visibility if visibility is not None else ("all" if has_local_reviewed else "shared")
    if effective_vis not in ("shared", "all"):
        raise TechniqueRegistryError(f"Invalid visibility: {effective_vis!r}")

    bound = []
    for item in reg["techniques"]:
        proj = project_technique_for_visibility(item, effective_vis)
        if proj is None:
            continue
        resolved_records = []
        for rid in proj["canonical_record_ids"]:
            rec = current.get(rid)
            if not rec or rec.get("type") != "knowledge" or rec.get("status") != "reviewed":
                continue
            if effective_vis == "shared" and rec.get("visibility") != "shared":
                continue
            details = rec.get("details", {})
            if details.get("creative_retrieval") is False or details.get("artifact_status") == "plan":
                continue
            src_ids = rec.get("source_ids") or []
            if not src_ids:
                continue
            if any(
                current.get(sid, {}).get("type") != "source"
                or current[sid].get("status") != "reviewed"
                or (effective_vis == "shared" and current[sid].get("visibility") != "shared")
                for sid in src_ids
            ):
                continue
            resolved_records.append({
                "id": rid,
                "revision": rec["revision"],
                "sha256": sha(rec),
                "visibility": rec.get("visibility", "local"),
            })
        if not resolved_records:
            continue
        resolved_sources = []
        for p in proj["source_provenance"]:
            srec = current.get(p["source_id"])
            entry_p = dict(p)
            if srec and srec.get("type") == "source" and srec.get("status") == "reviewed":
                if effective_vis != "shared" or srec.get("visibility") == "shared":
                    entry_p["store_revision"] = srec["revision"]
                    entry_p["store_sha256"] = sha(srec)
            resolved_sources.append(entry_p)
        proj["resolved_records"] = resolved_records
        proj["source_provenance"] = resolved_sources
        bound.append(proj)
    return {
        "schema": reg["schema"],
        "version": reg["version"],
        "effective_visibility": effective_vis,
        "techniques": bound,
    }
