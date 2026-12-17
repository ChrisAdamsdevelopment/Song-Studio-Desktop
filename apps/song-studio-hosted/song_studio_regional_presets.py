"""Versioned, validated creative and regional preset catalog for Songwriter Engine.

Supports regional accents, vocal deliveries, genre-specific techniques, and
production profiles while keeping private founder songs, experiments, and
research archives strictly separate from customer-facing methods.

These are configurable creative starting points, never verified accent
guarantees or voice-cloning instructions. No provider calls or private IDs.
"""
from copy import deepcopy
import json
import math
import re

from music_kb import valid_id
from song_studio import STYLE_KEYS, normalized, sha
from song_studio_vocal_director import (
    CAST_TYPES,
    MODELS,
    PRESET_CATEGORIES,
    _check_exclude_conflicts,
    _strip_existing_vocal_clauses,
    compile_vocal_direction,
    measure_cast_contrast,
    normalize_preset_selection,
    normalize_voice_profile,
    verify_vocal_package,
)

CATALOG_SCHEMA = "songwriterengine-creative-presets/1"
CATALOG_VERSION = 1
PRESET_VERSION = 1

PRESET_EVIDENCE_TIERS = (
    "official_documented",
    "community_reported",
    "creator_preference",
    "inference",
    "untested_hypothesis",
)

_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_CHAT_DEPENDENCY_RE = re.compile(
    r"\b(?:same as above|as discussed|previous version|prior chat|see above)\b",
    re.I,
)
_UNPROVEN_CLAIM_RE = re.compile(
    r"\b(?:guaranteed\s+accent|proven\s+accent|verified\s+accent\s+fidelity|exact\s+voice\s+clone|100%\s+authentic\s+accent)\b",
    re.I,
)
_PRIVATE_FORBIDDEN_SUBSTRINGS = (
    "iamtriple7",
    "triple7",
    "suno.com/song",
    "don't cut it off",
    "neither do we",
    "all i see is red",
    "out of my mouth",
    "chillpanic",
    "src-triple7-",
    "shared-triple7-",
    "private canary",
    "private_owner",
    "e8df7c86",
    "989f3dd1",
    "9a810fc5",
    "a71c5c6a",
    "d:\\ai music",
    "c:\\users\\",
    ".env",
    "nvidia_api_key",
    "genius_access_token",
)

_VALIDATION_FIXTURE_LYRICS = (
    "[Verse 1]\n"
    "Streetlights flicker through the rain\n"
    "[Beat: Sparse snare rim enters]\n"
    "I count the hours on the train\n\n"
    "[Hook]\n"
    "Keep that rhythm in my stride\n"
    "Let the midnight skyline glide"
)


class PresetValidationError(ValueError):
    """Raised when a preset entry or catalog fails schema, evidence, or privacy checks."""


class PresetUpdateError(ValueError):
    """Raised when a preset catalog update is stale, conflicting, or downgrades versions."""


def assert_sanitized_public_payload(payload, *, context="catalog"):
    """Reject any payload containing founder song text, clip UUIDs, local paths, or secrets."""
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    low = serialized.casefold()
    for token in _PRIVATE_FORBIDDEN_SUBSTRINGS:
        if token in low:
            raise PresetValidationError(f"Unsanitized private marker '{token}' rejected in {context}.")
    if _UUID_RE.search(serialized):
        raise PresetValidationError(f"Raw provider/clip UUID rejected in {context}.")


def _validate_controls(raw_controls):
    if raw_controls is None:
        return {}
    if not isinstance(raw_controls, dict):
        raise PresetValidationError("suggested_controls must be an object.")
    unknown = set(raw_controls) - {"style_influence", "weirdness", "variety"}
    if unknown:
        raise PresetValidationError("Unsupported suggested_controls field: " + ", ".join(sorted(unknown)))
    out = {}
    for key in ("style_influence", "weirdness"):
        if key in raw_controls:
            val = raw_controls[key]
            if type(val) not in (int, float) or not math.isfinite(val) or not 0.0 <= float(val) <= 1.0:
                raise PresetValidationError(f"suggested_controls.{key} must be a finite number in 0.0..1.0.")
            out[key] = round(float(val), 4)
    if "variety" in raw_controls:
        val = raw_controls["variety"]
        if type(val) is not int or not 0 <= val <= 100:
            raise PresetValidationError("suggested_controls.variety must be an integer in 0..100.")
        out["variety"] = val
    return out


def _validate_music_params(music):
    if not isinstance(music, dict) or set(music) != set(STYLE_KEYS):
        raise PresetValidationError("music must define exact keys: " + ", ".join(STYLE_KEYS))
    limits = {"genre": 220, "pulse": 180, "players": 260, "performance": 160, "arc": 220, "mix": 220}
    clean = {}
    for key in STYLE_KEYS:
        val = music.get(key)
        if not isinstance(val, str) or not val.strip():
            raise PresetValidationError(f"music.{key} must be a non-empty string.")
        stripped = val.strip()
        if len(stripped) > limits[key]:
            raise PresetValidationError(f"music.{key} exceeds {limits[key]} characters.")
        if "arrangement plan:" in stripped.casefold():
            raise PresetValidationError(f"music.{key} cannot contain internal Arrangement plan metadata.")
        if _CHAT_DEPENDENCY_RE.search(normalized(stripped)):
            raise PresetValidationError(f"music.{key} must be standalone without chat references.")
        clean[key] = stripped
    return clean


def validate_preset_entry(entry):
    """Validate and normalize a single creative preset entry."""
    if not isinstance(entry, dict):
        raise PresetValidationError("Preset entry must be an object.")
    allowed = {
        "id",
        "version",
        "category",
        "label",
        "description",
        "cast_type",
        "single_singer_multi_mode",
        "voice",
        "voices",
        "music",
        "writing",
        "exclude",
        "suggested_controls",
        "recommended_model",
        "evidence_tier",
        "evidence",
        "audio_proven",
        "audio_evidence_id",
    }
    extra = set(entry) - allowed
    if extra:
        raise PresetValidationError("Unexpected preset fields: " + ", ".join(sorted(extra)))

    pid = entry.get("id")
    if not valid_id(pid):
        raise PresetValidationError(f"Invalid preset id: {pid!r}")
    version = entry.get("version")
    if type(version) is not int or not 1 <= version <= 100000:
        raise PresetValidationError(f"Preset '{pid}' version must be a positive integer.")
    category = entry.get("category")
    if not isinstance(category, str) or category not in PRESET_CATEGORIES:
        raise PresetValidationError(f"Preset '{pid}' has unsupported category: {category!r}")

    label = entry.get("label")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 120:
        raise PresetValidationError(f"Preset '{pid}' requires a label (1..120 chars).")
    label = label.strip()

    description = entry.get("description")
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 240:
        raise PresetValidationError(f"Preset '{pid}' requires a description (1..240 chars).")
    description = description.strip()

    cast_type = entry.get("cast_type")
    if not isinstance(cast_type, str) or cast_type not in CAST_TYPES:
        raise PresetValidationError(f"Preset '{pid}' has unsupported cast_type: {cast_type!r}")
    single_mode = entry.get("single_singer_multi_mode", False)
    if type(single_mode) is not bool:
        raise PresetValidationError(f"Preset '{pid}' single_singer_multi_mode must be boolean.")
    if single_mode and cast_type == "solo":
        raise PresetValidationError(f"Preset '{pid}' cannot set single_singer_multi_mode on solo cast_type.")

    raw_voices = entry.get("voices")
    raw_voice = entry.get("voice")
    if raw_voices is None and raw_voice is not None:
        if not isinstance(raw_voice, dict):
            raise PresetValidationError(f"Preset '{pid}' voice must be an object.")
        raw_voices = [raw_voice]
    if not isinstance(raw_voices, list) or not 1 <= len(raw_voices) <= 2:
        raise PresetValidationError(f"Preset '{pid}' requires 1 or 2 voice profiles.")
    if cast_type == "solo" and len(raw_voices) != 1:
        raise PresetValidationError(f"Solo preset '{pid}' requires exactly 1 voice profile.")
    if cast_type != "solo" and not single_mode and len(raw_voices) < 2:
        raise PresetValidationError(f"Multi-voice preset '{pid}' requires 2 voice profiles.")

    try:
        norm_voices = [normalize_voice_profile(v) for v in raw_voices]
    except ValueError as exc:
        raise PresetValidationError(f"Preset '{pid}' invalid voice profile: {exc}") from exc
    if len({v["id"] for v in norm_voices}) != len(norm_voices):
        raise PresetValidationError(f"Preset '{pid}' contains duplicate voice IDs.")
    if raw_voice is not None and normalize_voice_profile(raw_voice) != norm_voices[0]:
        raise PresetValidationError(f"Preset '{pid}' voice and voices[0] do not match.")

    contrast = measure_cast_contrast(norm_voices)
    if contrast["multi_voice"] and not single_mode and contrast["min_contrasting_axes"] < 3:
        raise PresetValidationError(f"Preset '{pid}' multi-voice cast lacks >=3 contrasting axes.")

    clean_music = _validate_music_params(entry.get("music"))

    exclude = entry.get("exclude")
    if not isinstance(exclude, str) or len(exclude.strip()) > 600:
        raise PresetValidationError(f"Preset '{pid}' exclude must be a string <= 600 chars.")
    clean_exclude = ", ".join(dict.fromkeys(x.strip() for x in exclude.split(",") if x.strip()))
    try:
        _check_exclude_conflicts(clean_exclude, norm_voices, cast_type)
    except ValueError as exc:
        raise PresetValidationError(f"Preset '{pid}' exclude conflicts with active voice: {exc}") from exc

    writing_in = entry.get("writing", [])
    if not isinstance(writing_in, list) or len(writing_in) > 8:
        raise PresetValidationError(f"Preset '{pid}' writing guidance must be a list of <= 8 tips.")
    clean_writing = []
    for tip in writing_in:
        if not isinstance(tip, str) or not 1 <= len(tip.strip()) <= 240:
            raise PresetValidationError(f"Preset '{pid}' writing tip must be 1..240 chars.")
        clean_writing.append(tip.strip())

    rec_model = entry.get("recommended_model")
    if not isinstance(rec_model, str) or rec_model not in MODELS:
        raise PresetValidationError(f"Preset '{pid}' recommended_model must be one of {MODELS}.")

    controls = _validate_controls(entry.get("suggested_controls"))

    evidence_tier = entry.get("evidence_tier")
    if not isinstance(evidence_tier, str) or evidence_tier not in PRESET_EVIDENCE_TIERS:
        raise PresetValidationError(f"Preset '{pid}' requires a valid evidence_tier.")
    evidence = entry.get("evidence")
    if not isinstance(evidence, str) or not 1 <= len(evidence.strip()) <= 240:
        raise PresetValidationError(f"Preset '{pid}' requires a non-empty evidence summary (<= 240 chars).")
    evidence = evidence.strip()

    audio_proven = entry.get("audio_proven")
    if type(audio_proven) is not bool:
        raise PresetValidationError(f"Preset '{pid}' audio_proven must be boolean.")
    audio_evidence_id = entry.get("audio_evidence_id")
    if audio_proven:
        if not valid_id(audio_evidence_id) or evidence_tier in ("untested_hypothesis", "inference", "creator_preference"):
            raise PresetValidationError(
                f"Preset '{pid}' cannot set audio_proven=True without controlled audio_evidence_id and verified tier."
            )
    else:
        if audio_evidence_id is not None:
            raise PresetValidationError(f"Preset '{pid}' audio_evidence_id must be omitted when audio_proven=False.")
        text_blob = " ".join((label, description, evidence, *clean_writing))
        if _UNPROVEN_CLAIM_RE.search(text_blob):
            raise PresetValidationError(
                f"Preset '{pid}' claims proven/guaranteed accent fidelity without audio evidence."
            )

    normalized_entry = {
        "id": pid,
        "version": version,
        "category": category,
        "label": label,
        "description": description,
        "cast_type": cast_type,
        "single_singer_multi_mode": single_mode,
        "voices": deepcopy(norm_voices),
        "music": clean_music,
        "writing": clean_writing,
        "exclude": clean_exclude,
        "suggested_controls": controls,
        "recommended_model": rec_model,
        "evidence_tier": evidence_tier,
        "evidence": evidence,
        "audio_proven": audio_proven,
    }
    if len(norm_voices) == 1:
        normalized_entry["voice"] = deepcopy(norm_voices[0])
    if audio_proven:
        normalized_entry["audio_evidence_id"] = audio_evidence_id

    assert_sanitized_public_payload(normalized_entry, context=f"preset:{pid}")

    # Compiler dry-run verification guarantees every catalog preset compiles within Suno limits.
    preset_meta = normalize_preset_selection(
        {
            "id": pid,
            "version": version,
            "category": category,
            "label": label,
            "suggested_controls": controls,
        }
    )
    try:
        compiled = compile_vocal_direction(
            title="Catalog Validation Fixture",
            lyrics=_VALIDATION_FIXTURE_LYRICS,
            cast_type=cast_type,
            voices=deepcopy(norm_voices),
            musical_style=deepcopy(clean_music),
            exclude=clean_exclude,
            model=rec_model,
            single_singer_multi_mode=single_mode,
            preset_selection=preset_meta,
        )
    except ValueError as exc:
        raise PresetValidationError(f"Preset '{pid}' failed vocal compiler check: {exc}") from exc
    if not verify_vocal_package(compiled, source_lyrics=_VALIDATION_FIXTURE_LYRICS):
        raise PresetValidationError(f"Preset '{pid}' failed vocal package verification.")

    return normalized_entry


def validate_preset_catalog(catalog):
    """Validate an entire versioned creative preset catalog fail-closed."""
    if not isinstance(catalog, dict):
        raise PresetValidationError("Preset catalog must be an object.")
    allowed_top = {"schema", "catalog_version", "presets", "catalog_sha256"}
    if not {"schema", "catalog_version", "presets"} <= set(catalog) or not set(catalog) <= allowed_top:
        raise PresetValidationError("Preset catalog requires schema, catalog_version, and presets.")
    if catalog.get("schema") != CATALOG_SCHEMA:
        raise PresetValidationError(f"Unsupported preset catalog schema: {catalog.get('schema')!r}")
    cver = catalog.get("catalog_version")
    if type(cver) is not int or not 1 <= cver <= 100000:
        raise PresetValidationError("catalog_version must be a positive integer.")
    raw_presets = catalog.get("presets")
    if not isinstance(raw_presets, list) or not 1 <= len(raw_presets) <= 200:
        raise PresetValidationError("presets must be a non-empty list of <= 200 entries.")

    seen = set()
    validated = []
    for item in raw_presets:
        norm = validate_preset_entry(item)
        if norm["id"] in seen:
            raise PresetValidationError(f"Duplicate preset ID in catalog: {norm['id']}")
        seen.add(norm["id"])
        validated.append(norm)

    core = {
        "schema": CATALOG_SCHEMA,
        "catalog_version": cver,
        "presets": validated,
    }
    digest = sha(core)
    if "catalog_sha256" in catalog and catalog["catalog_sha256"] != digest:
        raise PresetValidationError("Preset catalog checksum mismatch.")
    return {**core, "catalog_sha256": digest}


def _preset_core_definition(entry):
    return {k: v for k, v in entry.items() if k != "version"}


def apply_preset_catalog_update(current_catalog, incoming_catalog, *, allow_removals=False):
    """Validate and apply an atomic upgrade to a versioned preset catalog.

    Rejects invalid entries, stale/downgraded catalog versions, unversioned
    in-place preset mutations, per-preset version regressions, and accidental
    preset deletions without mutating `current_catalog`.
    """
    base = validate_preset_catalog(current_catalog)
    candidate = validate_preset_catalog(incoming_catalog)

    if candidate["catalog_version"] < base["catalog_version"]:
        raise PresetUpdateError(
            f"Stale preset catalog version {candidate['catalog_version']} (current is {base['catalog_version']})."
        )
    if candidate["catalog_version"] == base["catalog_version"]:
        if candidate["catalog_sha256"] == base["catalog_sha256"]:
            return {
                "status": "already_current",
                "catalog_version": base["catalog_version"],
                "catalog_sha256": base["catalog_sha256"],
                "added": [],
                "upgraded": [],
                "unchanged": [p["id"] for p in base["presets"]],
                "catalog": base,
            }
        raise PresetUpdateError(
            "Preset catalog content changed without incrementing catalog_version."
        )

    old_by_id = {p["id"]: p for p in base["presets"]}
    new_by_id = {p["id"]: p for p in candidate["presets"]}

    removed = sorted(set(old_by_id) - set(new_by_id))
    if removed and not allow_removals:
        raise PresetUpdateError(
            "Preset catalog update cannot silently drop existing presets: " + ", ".join(removed)
        )

    added, upgraded, unchanged = [], [], []
    for pid, new_p in new_by_id.items():
        old_p = old_by_id.get(pid)
        if old_p is None:
            added.append(pid)
            continue
        if new_p["version"] < old_p["version"]:
            raise PresetUpdateError(
                f"Preset '{pid}' version regressed from {old_p['version']} to {new_p['version']}."
            )
        same_content = _preset_core_definition(new_p) == _preset_core_definition(old_p)
        if new_p["version"] == old_p["version"]:
            if not same_content:
                raise PresetUpdateError(
                    f"Preset '{pid}' parameters changed without incrementing preset version ({old_p['version']})."
                )
            unchanged.append(pid)
        else:
            upgraded.append(pid)

    return {
        "status": "updated",
        "previous_catalog_version": base["catalog_version"],
        "catalog_version": candidate["catalog_version"],
        "catalog_sha256": candidate["catalog_sha256"],
        "added": added,
        "upgraded": upgraded,
        "unchanged": unchanged,
        "catalog": candidate,
    }


class PresetCatalogRegistry:
    """Fail-closed in-memory holder for a validated creative preset catalog."""

    def __init__(self, initial_catalog):
        self._catalog = validate_preset_catalog(initial_catalog)

    @property
    def version(self):
        return self._catalog["catalog_version"]

    @property
    def sha256(self):
        return self._catalog["catalog_sha256"]

    def catalog(self):
        return deepcopy(self._catalog)

    def presets(self, *, category=None):
        if category is not None and category not in PRESET_CATEGORIES:
            raise PresetValidationError(f"Unsupported preset category: {category!r}")
        items = self._catalog["presets"]
        if category is not None:
            items = [p for p in items if p["category"] == category]
        return deepcopy(items)

    def get(self, preset_id):
        for p in self._catalog["presets"]:
            if p["id"] == preset_id:
                return deepcopy(p)
        raise ValueError(f"Unknown creative preset: {preset_id}")

    def apply_update(self, incoming_catalog, *, allow_removals=False):
        outcome = apply_preset_catalog_update(
            self._catalog, incoming_catalog, allow_removals=allow_removals
        )
        self._catalog = deepcopy(outcome["catalog"])
        return deepcopy(outcome)


_VOICE = {
    "id": "lead",
    "label": "Deep Southern rapper",
    "gender_hint": "male",
    "register": "low male baritone",
    "timbre": "warm chest resonance, slight grain",
    "action": "single lead rap, natural thick Georgia Southern English drawl",
    "cadence": "laid-back pocket, connected phrasing, relaxed elongated vowels",
    "delivery": "conversational emphasis, natural word stress, same-voice ad-libs",
    "spatial": "close dry lead, selective pitch correction, short ad-lib delay",
    "anchor": "Deep Georgia drawl male rap",
    "delivery_cue": "Connected Southern drawl, laid-back pocket, natural stress",
}
_EXCLUDE = "duet, guest rapper, high tenor, falsetto, vocal chops, stutter effects, long outro"

_DEFAULT_CATALOG_SPEC = {
    "schema": CATALOG_SCHEMA,
    "catalog_version": CATALOG_VERSION,
    "presets": [
        {
            "id": "atlanta-pocket-trap",
            "version": PRESET_VERSION,
            "category": "regional_accent",
            "label": "Atlanta Deep Southern Pocket",
            "description": "Low, unhurried Southern rap delivery with a laid-back groove and crisp end-of-line emphasis.",
            "cast_type": "solo",
            "single_singer_multi_mode": False,
            "voices": [
                dict(
                    _VOICE,
                    cadence="behind-beat drawl alternating with rolling triplets and clipped punchlines",
                    delivery="dry conversational emphasis, stretched endings, sparse same-voice ad-libs",
                    delivery_cue="Drawled pocket, rolling triplets, clipped punchlines",
                )
            ],
            "music": {
                "genre": "Dark Atlanta Southern trap, minor-key nocturnal mood",
                "pulse": "140 BPM, 4/4, relaxed 70 BPM half-time pocket",
                "players": "Detuned bells, muted piano, shadowy pad, sliding saturated 808s, short kicks, dry snare, sharp claps, skipping hats",
                "performance": "Leave rhythmic space for the lead",
                "arc": "Immediate entry, compact verses, memorable hook, clean hard ending",
                "mix": "Centered deep sub, crisp drums, wide sparse atmosphere",
            },
            "writing": [
                "Anchor punchlines in a specific real-life detail with an unexpected double meaning.",
                "Conversational phrasing, internal rhymes, and natural pauses let the groove breathe — standard spelling usually pronounces more cleanly in Suno than phonetic dialect spelling.",
                "Keep the slang, perspective, and tone true to your own voice and story.",
            ],
            "exclude": _EXCLUDE + ", UK drill cadence, bright pop chorus, washed-out lead",
            "suggested_controls": {"style_influence": 0.85, "weirdness": 0.4, "variety": 0},
            "recommended_model": "v6.1",
            "evidence_tier": "creator_preference",
            "evidence": "creator-reported preference; not a controlled accent test",
            "audio_proven": False,
        },
        {
            "id": "atlanta-melodic-trap",
            "version": PRESET_VERSION,
            "category": "regional_accent",
            "label": "Atlanta Melodic Flow",
            "description": "Warm, low rap verses with relaxed Southern drawl cues that open into a smooth, sung hook.",
            "cast_type": "solo",
            "single_singer_multi_mode": False,
            "voices": [
                dict(
                    _VOICE,
                    action="single male melodic rap with natural thick Georgia drawl",
                    cadence="steady rolling pocket, continuous vowel transitions, long breath groups",
                    delivery="fluid conversational verses, sustained hook melody, same-voice ad-libs",
                    delivery_cue="Connected melodic rap, steady rolling pocket, same voice",
                )
            ],
            "music": {
                "genre": "Dark melodic Atlanta trap with minor-key alternative R&B undertones",
                "pulse": "144 BPM, 4/4, 72 BPM half-time feel",
                "players": "Deep pitched 808 slides, detuned bell motif, low pad, sparse syncopated kick, dry snare, restrained triplet hats",
                "performance": "Keep vocal phrases flowing continuously over the beat",
                "arc": "Brief intro, immediate hook, compact verses, short final hook, resolved ending",
                "mix": "Huge centered sub, crisp transients, wide dark ambience",
            },
            "writing": [
                "Open, singable vowels and natural word stresses give melodic lines room to breathe.",
                "Flowing phrases carry a sung hook more smoothly than rapid, choppy syllable repeats, especially when one voice leads both verse and chorus.",
                "Pair specific story details and internal rhymes with an unexpected turn on the last line.",
            ],
            "exclude": _EXCLUDE + ", choppy stop-start delivery, bright pop, EDM drops",
            # No weirdness was returned in the source receipts; do not invent it.
            "suggested_controls": {"style_influence": 0.8, "variety": 0},
            "recommended_model": "v6.1",
            "evidence_tier": "creator_preference",
            "evidence": "creator-reported preference; not a controlled accent test",
            "audio_proven": False,
        },
    ],
}

_DEFAULT_REGISTRY = PresetCatalogRegistry(_DEFAULT_CATALOG_SPEC)


def preset_catalog():
    """Return a fresh deep copy of the active validated creative preset catalog."""
    return _DEFAULT_REGISTRY.catalog()


def creative_presets(*, category=None, catalog=None):
    """Return validated public-safe creative presets, optionally filtered by category."""
    if catalog is not None:
        validated = validate_preset_catalog(catalog)
        items = validated["presets"]
        if category is not None:
            if category not in PRESET_CATEGORIES:
                raise PresetValidationError(f"Unsupported preset category: {category!r}")
            items = [p for p in items if p["category"] == category]
        return deepcopy(items)
    return _DEFAULT_REGISTRY.presets(category=category)


def get_creative_preset(preset_id, *, catalog=None):
    for p in creative_presets(catalog=catalog):
        if p["id"] == preset_id:
            return p
    raise ValueError("Unknown creative preset")


def regional_presets():
    """Public-safe regional vocal preset catalog. Caller applies only on explicit selection."""
    return _DEFAULT_REGISTRY.presets(category="regional_accent")


def get_regional_preset(preset_id):
    for p in regional_presets():
        if p["id"] == preset_id:
            return p
    raise ValueError("Unknown regional preset")


def merge_exclusions(*exclude_strings):
    """Merge comma-separated exclusion lists preserving order without duplicates."""
    items = []
    for raw in exclude_strings:
        if not isinstance(raw, str):
            raise ValueError("Invalid exclusions")
        for part in raw.split(","):
            clean = part.strip()
            if clean:
                items.append(clean)
    return ", ".join(dict.fromkeys(items))


def compile_creative_preset(
    preset_id,
    *,
    title,
    lyrics,
    voices=None,
    musical_style=None,
    preserve_existing_style=True,
    existing_style="",
    exclude="",
    preset_exclude=None,
    section_assignments=None,
    model=None,
    single_singer_multi_mode=None,
    duration=None,
    catalog=None,
):
    """Compile an explicitly selected creative preset with optional creator customizations.

    Preserves existing non-vocal Style clauses by default when present; uses the
    preset's (or creator-edited) backing music parameters when Style is empty or
    when `preserve_existing_style=False`. Never rewrites performed lyrics or
    auto-dispatches audio generation.
    """
    p = get_creative_preset(preset_id, catalog=catalog)
    if not isinstance(existing_style, str) or not isinstance(exclude, str):
        raise ValueError("Invalid style or exclusions")
    if preset_exclude is not None and not isinstance(preset_exclude, str):
        raise ValueError("Invalid preset exclusions")
    if type(preserve_existing_style) is not bool:
        raise ValueError("Invalid style preservation flag")

    chosen_voices = deepcopy(p["voices"]) if voices is None else deepcopy(voices)
    chosen_music = _validate_music_params(p["music"] if musical_style is None else musical_style)
    active_preset_exclude = p["exclude"] if preset_exclude is None else preset_exclude
    merged_exclude = merge_exclusions(exclude, active_preset_exclude)
    chosen_model = p["recommended_model"] if model is None else model
    chosen_single_mode = p["single_singer_multi_mode"] if single_singer_multi_mode is None else bool(single_singer_multi_mode)

    has_existing_non_vocal = bool(_strip_existing_vocal_clauses(existing_style))
    keep_existing = preserve_existing_style and has_existing_non_vocal
    effective_music = None if keep_existing else chosen_music
    effective_existing = existing_style if keep_existing else ""

    preset_meta = {
        "id": p["id"],
        "version": p["version"],
        "category": p["category"],
        "label": p["label"],
        "suggested_controls": deepcopy(p["suggested_controls"]),
    }
    return compile_vocal_direction(
        title=title,
        lyrics=lyrics,
        cast_type=p["cast_type"],
        voices=chosen_voices,
        section_assignments=section_assignments,
        musical_style=effective_music,
        existing_style=effective_existing,
        exclude=merged_exclude,
        model=chosen_model,
        duration=duration,
        single_singer_multi_mode=chosen_single_mode,
        preset_selection=preset_meta,
    )


def compile_regional_preset(
    preset_id,
    *,
    title,
    lyrics,
    existing_style="",
    exclude="",
    model="v6.1",
    duration=None,
):
    """Apply a regional preset only after explicit selection, preserving existing Style & lyrics."""
    # Verify preset_id is specifically a regional preset for backward-compatible contract.
    get_regional_preset(preset_id)
    return compile_creative_preset(
        preset_id,
        title=title,
        lyrics=lyrics,
        existing_style=existing_style,
        exclude=exclude,
        model=model,
        duration=duration,
    )
