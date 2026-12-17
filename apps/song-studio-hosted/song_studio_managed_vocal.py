"""Managed creator workflow adapter for the Vocal and Duet Director.

Composes existing Studio/Workspace methods and the verified vocal-direction
compiler without exposing raw research records, internal method IDs, or
unverified audio claims to the browser.
"""
from copy import deepcopy
import re
from song_studio import STYLE_KEYS, bounded, sha
from song_studio_regional_presets import (
    PresetValidationError,
    _validate_music_params,
    assert_sanitized_public_payload,
    creative_presets,
    merge_exclusions,
    preset_catalog,
    validate_preset_catalog,
)
from song_studio_vocal_director import (
    CAST_TYPES,
    DEFAULT_CASTS,
    MODELS,
    PERFORMANCE_PATTERNS,
    _strip_existing_vocal_clauses,
    advise_vocal_phrasing_and_language,
    compile_vocal_direction,
    extract_performed_lyrics,
    normalize_preset_selection,
    parse_lyric_sections,
    verify_vocal_package,
)
from song_studio_workflow import TOPICS, required_reviews, required_stages

HEX32 = re.compile(r"^[a-f0-9]{32}$")
HEX64 = re.compile(r"^[a-f0-9]{64}$")

VOICE_FIELDS = (
    "id",
    "label",
    "gender_hint",
    "register",
    "timbre",
    "action",
    "cadence",
    "delivery",
    "spatial",
    "anchor",
    "delivery_cue",
)


class VocalInputError(ValueError):
    """Invalid caller input (HTTP 400)."""


class VocalConflictError(ValueError):
    """Stale candidate, concurrent edit, or song-mode conflict (HTTP 409)."""


def _invoke(ws, op, *args, **kwargs):
    if hasattr(ws, "call"):
        return ws.call(op, *args, **kwargs)
    return getattr(ws, op)(*args, **kwargs)


def _valid_hex(value, label="identifier"):
    if not isinstance(value, str) or not HEX32.fullmatch(value):
        raise VocalInputError(f"Invalid {label}.")
    return value


def _valid_sha256(value, label="package digest"):
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        raise VocalInputError(f"Invalid {label}.")
    return value


def _clean_user_error(exc):
    msg = str(exc) or "Check your vocal settings and lyrics, then try again."
    if "Anonymous A/B" in msg:
        return "Describe each voice's tone, range, and delivery instead of using Vocal A / Vocal B labels."
    if "insufficient acoustic separation" in msg:
        return "Give your two voices clearer contrast in range, tone, vocal style, rhythm, or delivery so they do not sound alike."
    if "Parenthetical stage direction" in msg:
        return "Move stage directions like (whispered) or (softly) onto a separate [Vocal Delivery: ...] line so Suno does not sing them aloud."
    if "Inline speaker prefix" in msg:
        return "Replace inline speaker prefixes like 'Voice 1:' with section assignments so Suno does not sing the label aloud."
    if "Global Exclude" in msg:
        return msg
    return msg


def _public_cast_presets():
    out = {}
    for cast_key, voices in DEFAULT_CASTS.items():
        out[cast_key] = [{k: v[k] for k in VOICE_FIELDS} for v in voices]
    return out


def _safe_parse_sections(lyrics_text):
    if not isinstance(lyrics_text, str) or not lyrics_text.strip():
        return []
    try:
        parsed = parse_lyric_sections(lyrics_text)
    except ValueError:
        return []
    return [
        {
            "index": sec["index"],
            "label": sec["label"],
            "line_count": len(sec["lyric_lines"]),
            "cue_count": sum(1 for item in sec["items"] if item["kind"] == "cue"),
        }
        for sec in parsed
    ]


def _candidate_is_current_context(run, candidate):
    """Check whether a vocal candidate is still eligible in the active compose run context."""
    if not run.get("current"):
        return False
    manifest = run["manifest"]
    if manifest.get("mode") != "compose":
        return False
    draft = candidate["draft"]
    if draft.get("manifest_sha256") != sha(manifest):
        return False
    events = run["events"]
    refreshes = [e for e in events if e["kind"] == "knowledge_refreshed"]
    if refreshes:
        checked = [
            e for e in events
            if e["kind"] == "candidate_checked" and e["data"].get("candidate_id") == candidate["candidate_id"]
        ]
        if len(checked) != 1 or checked[0]["seq"] <= refreshes[-1]["seq"]:
            return False
    order = required_stages("compose")
    active = run.get("active_stages") or {}
    if any(stage not in active for stage in order):
        return False
    if draft.get("stage_refs") != {stage: active[stage]["sha256"] for stage in order}:
        return False
    if draft.get("background_receipt") is not None:
        bg_events = [e for e in events if e["kind"] == "background_retrieved"]
        if not bg_events:
            return False
        if refreshes and bg_events[-1]["seq"] <= refreshes[-1]["seq"]:
            return False
        latest_bg = bg_events[-1]["data"]
        if latest_bg.get("receipt_sha256") != draft["background_receipt"]:
            return False
        saved_events = [e for e in events if e["kind"] == "working_copy_saved"]
        work = saved_events[-1]["data"] if saved_events else {"revision": 0, "style": "", "reference_notes": ""}
        work_context = [work["style"], work["reference_notes"]]
        if work.get("arrangement_note"):
            work_context.append(work["arrangement_note"])
        expected_ctx = {
            "manifest": sha(manifest),
            "stages": {k: v["sha256"] for k, v in active.items()},
            "working_revision": work["revision"],
            "working_context": sha(work_context),
        }
        if latest_bg.get("context") != expected_ctx:
            return False
    return True


def _working_copy_matches_candidate(working_copy, draft):
    return all(
        (working_copy.get(key) or "") == (draft.get(key) or "")
        for key in ("lyrics", "style", "exclude")
    )


def _format_checks(compiled, validation_passed=True):
    valid_pkg = bool(validation_passed) and verify_vocal_package(compiled)
    raw = compiled.get("validation_receipt", {}).get("checks") or {}
    return {
        "valid_package": valid_pkg,
        "lyrics_preserved": valid_pkg and bool(raw.get("lyric_words_preserved")) and bool(raw.get("lyric_lines_preserved")),
        "production_cues_preserved": valid_pkg and bool(raw.get("non_vocal_cue_positions_preserved")),
        "separate_line_cues": valid_pkg and bool(raw.get("separate_line_brackets")),
        "no_sung_stage_directions": (
            valid_pkg
            and bool(raw.get("no_parenthetical_stage_directions"))
            and bool(raw.get("no_inline_speaker_prefixes"))
            and bool(raw.get("no_anonymous_ab_labels"))
        ),
        "voice_contrast_ready": valid_pkg and bool(raw.get("acoustic_contrast_sufficient")),
        "within_suno_limits": valid_pkg and bool(raw.get("within_field_limits")) and bool(raw.get("within_cue_density_cap")),
    }


def _serialize_sections(compiled):
    inputs = compiled["validation_receipt"].get("compiler_inputs", {})
    raw_assignments = inputs.get("section_assignments") or []
    by_idx = {}
    by_name = {}
    for item in raw_assignments:
        if isinstance(item, dict):
            if type(item.get("section_index")) is int:
                by_idx[item["section_index"]] = item
            elif isinstance(item.get("section"), str):
                by_name[item["section"].strip().casefold()] = item
    rows = []
    for sec in compiled["section_manifest"]:
        spec = by_idx.get(sec["section_index"]) or by_name.get(sec["section_label"].casefold()) or {}
        turn_lines = spec.get("turn_lines", 2) if sec["pattern"] == "line_by_line_exchange" else None
        harmony_interval = spec.get("harmony_interval", "third and fifth") if sec["pattern"] == "harmony" else None
        rows.append(
            {
                "section_index": sec["section_index"],
                "section_label": sec["section_label"],
                "pattern": sec["pattern"],
                "primary_voice": sec["primary_voice"],
                "secondary_voice": sec["secondary_voice"],
                "line_count": sec["line_count"],
                "turn_count": sec["turn_count"],
                "turn_lines": turn_lines,
                "harmony_interval": harmony_interval,
            }
        )
    return rows


def _serialize_voices(compiled):
    voices = compiled["validation_receipt"].get("voices") or []
    return [{k: v[k] for k in VOICE_FIELDS if k in v} for v in voices]


def _serialize_compiled_preview(compiled):
    receipt = compiled["validation_receipt"]
    inputs = receipt.get("compiler_inputs") or {}
    ms = inputs.get("musical_style")
    return {
        "cast_type": receipt["cast_type"],
        "single_singer_multi_mode": bool(receipt["single_singer_multi_mode"]),
        "model": receipt["model"],
        "preset": deepcopy(receipt.get("preset_selection")),
        "musical_style": deepcopy(ms) if isinstance(ms, dict) and set(ms) == set(STYLE_KEYS) else None,
        "voices": _serialize_voices(compiled),
        "sections": _serialize_sections(compiled),
        "fields": deepcopy(compiled["fields"]),
        "checks": _format_checks(compiled, True),
        "warnings": list(compiled.get("warnings") or ()),
        "phrasing_guidance": advise_vocal_phrasing_and_language(
            compiled["fields"]["lyrics"],
            cast_type=receipt["cast_type"],
            voices=receipt.get("voices"),
            style=compiled["fields"]["style"],
            preset_selection=receipt.get("preset_selection"),
        ),
        "provider_options": deepcopy(compiled["provider_options"]),
    }


def _serialize_take(candidate, *, take_number, stage, approved=False, handoff_receipt=None):
    draft = candidate["draft"]
    compiled = draft["vocal_execution"]
    receipt = compiled["validation_receipt"]
    inputs = receipt.get("compiler_inputs") or {}
    ms = inputs.get("musical_style")
    checks = _format_checks(compiled, bool(candidate["validation"].get("pass")))
    payload = {
        "take_number": take_number,
        "candidate_id": candidate["candidate_id"],
        "package_sha256": candidate["package_sha256"],
        "stage": stage,
        "approved": approved,
        "title": draft["title"],
        "cast_type": receipt["cast_type"],
        "single_singer_multi_mode": bool(receipt["single_singer_multi_mode"]),
        "model": draft.get("model", receipt.get("model", "v6.1")),
        "preset": deepcopy(receipt.get("preset_selection")),
        "musical_style": deepcopy(ms) if isinstance(ms, dict) and set(ms) == set(STYLE_KEYS) else None,
        "voices": _serialize_voices(compiled),
        "sections": _serialize_sections(compiled),
        "fields": {
            "title": draft["title"],
            "lyrics": draft["lyrics"],
            "style": draft["style"],
            "exclude": draft["exclude"],
        },
        "checks": checks,
        "warnings": list(compiled.get("warnings") or ()),
        "phrasing_guidance": advise_vocal_phrasing_and_language(
            draft["lyrics"],
            cast_type=receipt["cast_type"],
            voices=receipt.get("voices"),
            style=draft["style"],
            preset_selection=receipt.get("preset_selection"),
        ),
    }
    if handoff_receipt is not None:
        payload["provider_options"] = deepcopy(compiled["provider_options"])
        payload["handoff_status"] = "prepared_not_sent"
    return payload


def summarize_run_vocal(run, *, preset_catalog_data=None):
    """Produce a musician-facing vocal-direction state with zero backstage records."""
    active_catalog = (
        validate_preset_catalog(preset_catalog_data)
        if preset_catalog_data is not None
        else preset_catalog()
    )
    manifest = run["manifest"]
    working = run["working_copy"]
    events = run["events"]
    lyrics_text = working.get("lyrics") or ""
    parsed_sections = _safe_parse_sections(lyrics_text)
    has_lyrics = bool(parsed_sections)
    has_existing_draft = any(
        bool(str(working.get(k) or "").strip())
        for k in ("lyrics", "style", "exclude", "arrangement_note")
    )

    selections = {
        (e["data"].get("candidate_id"), e["data"].get("package_sha256"))
        for e in events
        if e["kind"] == "creator_selection_declared"
    }
    handoffs = {}
    for e in events:
        if e["kind"] == "suno_handoff_prepared":
            cid = e["data"].get("candidate_id")
            if cid:
                handoffs[cid] = e["data"]

    vocal_candidates = [
        c for c in run["candidates"]
        if isinstance(c.get("draft"), dict) and "vocal_execution" in c["draft"]
    ]
    by_id = {c["candidate_id"]: (idx + 1, c) for idx, c in enumerate(vocal_candidates)}

    saved_package = None
    draft_status = "empty" if not has_existing_draft else "manual_draft"
    src_cid = working.get("source_candidate_id")
    if src_cid and src_cid in by_id:
        take_num, src_cand = by_id[src_cid]
        src_draft = src_cand["draft"]
        src_compiled = src_draft["vocal_execution"]
        src_handoff = handoffs.get(src_cid)
        if (
            src_handoff
            and src_handoff.get("package_sha256") == src_cand["package_sha256"]
            and verify_vocal_package(src_compiled)
            and _working_copy_matches_candidate(working, src_draft)
        ):
            saved_package = _serialize_take(
                src_cand,
                take_number=take_num,
                stage="suno_ready",
                approved=True,
                handoff_receipt=src_handoff,
            )
            draft_status = "suno_ready"
        elif has_existing_draft:
            draft_status = "draft_edited"

    active_take = None
    if vocal_candidates:
        latest_num = len(vocal_candidates)
        latest = vocal_candidates[-1]
        cid = latest["candidate_id"]
        ph = latest["package_sha256"]
        if saved_package and saved_package["candidate_id"] == cid:
            active_take = saved_package
        else:
            compiled = latest["draft"]["vocal_execution"]
            valid_pkg = bool(latest["validation"].get("pass")) and verify_vocal_package(compiled)
            reviews = latest.get("reviews") or {}
            req_reviews = required_reviews("compose")
            any_revise = any(reviews.get(dim, {}).get("recommendation") == "revise" for dim in req_reviews)
            all_retained = all(reviews.get(dim, {}).get("recommendation") == "retain" for dim in req_reviews)
            is_approved = (cid, ph) in selections
            is_current_ctx = (
                valid_pkg
                and _candidate_is_current_context(run, latest)
                and verify_vocal_package(compiled, source_lyrics=lyrics_text)
            )
            if not valid_pkg:
                stage = "invalid"
            elif any_revise:
                stage = "needs_new_take"
            elif not is_current_ctx:
                stage = "draft_edited" if (cid == src_cid and draft_status == "draft_edited") else "stale"
            elif is_approved:
                stage = "approved_unsaved"
            elif all_retained:
                stage = "ready_to_approve"
            else:
                stage = "needs_review"
            active_take = _serialize_take(
                latest,
                take_number=latest_num,
                stage=stage,
                approved=is_approved,
                handoff_receipt=handoffs.get(cid) if stage == "suno_ready" else None,
            )

    return {
        "run_id": run["run_id"],
        "mode": manifest.get("mode"),
        "methods_current": bool(run.get("current")),
        "knowledge_sha256": run.get("knowledge_sha256"),
        "working_revision": working.get("revision", 0),
        "has_lyrics": has_lyrics,
        "parsed_sections": parsed_sections,
        "cast_presets": _public_cast_presets(),
        "creative_presets": creative_presets(catalog=active_catalog),
        "preset_catalog_version": active_catalog["catalog_version"],
        "draft_status": draft_status,
        "take_count": len(vocal_candidates),
        "saved_package": saved_package,
        "active_take": active_take,
    }


def vocal_state(ws, run_id, *, preset_catalog_data=None):
    _valid_hex(run_id, "song ID")
    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise VocalInputError("Song not found.") from exc
    return summarize_run_vocal(run, preset_catalog_data=preset_catalog_data)


def _validate_vocal_inputs(
    *,
    title,
    cast_type,
    voices,
    section_assignments,
    exclude,
    model,
    single_singer_multi_mode,
):
    if not isinstance(title, str):
        raise VocalInputError("Enter a song title.")
    clean_title = bounded(title, 200, "title").strip() or "Untitled song"
    if not isinstance(cast_type, str) or cast_type not in CAST_TYPES:
        raise VocalInputError("Choose a supported vocal setup.")
    if not isinstance(model, str) or model not in MODELS:
        raise VocalInputError("Choose a supported Suno model.")
    if type(single_singer_multi_mode) is not bool:
        raise VocalInputError("Invalid single-singer dynamic setting.")
    if not isinstance(exclude, str):
        raise VocalInputError("Invalid exclusion text.")
    clean_exclude = bounded(exclude, 1000, "exclude", False)
    if voices is not None:
        if not isinstance(voices, list) or not 1 <= len(voices) <= 2 or any(not isinstance(v, dict) for v in voices):
            raise VocalInputError("Invalid vocal character definitions.")
    if section_assignments is not None:
        if not isinstance(section_assignments, list) or len(section_assignments) > 40:
            raise VocalInputError("Invalid section vocal assignments.")
        for row in section_assignments:
            if not isinstance(row, dict) or row.get("pattern") not in PERFORMANCE_PATTERNS:
                raise VocalInputError("Choose a supported vocal performance style for each section.")
    return clean_title, clean_exclude


def _resolve_preset_and_style_inputs(
    *,
    existing_style,
    clean_exclude,
    musical_style=None,
    preserve_existing_style=True,
    preset_exclude="",
    preset_selection=None,
):
    if type(preserve_existing_style) is not bool:
        raise VocalInputError("Invalid style preservation setting.")
    if not isinstance(preset_exclude, str) or len(preset_exclude) > 1000:
        raise VocalInputError("Invalid preset exclusion text.")
    try:
        norm_preset = normalize_preset_selection(preset_selection)
        if norm_preset is not None:
            assert_sanitized_public_payload(norm_preset, context="preset_selection")
    except (ValueError, PresetValidationError) as exc:
        raise VocalInputError("Invalid creative preset selection.") from exc

    clean_music = None
    if musical_style is not None:
        try:
            clean_music = _validate_music_params(musical_style)
            assert_sanitized_public_payload(clean_music, context="musical_style")
        except (ValueError, PresetValidationError) as exc:
            raise VocalInputError(_clean_user_error(exc)) from exc

    merged_exclude = merge_exclusions(clean_exclude, preset_exclude) if preset_exclude.strip() else clean_exclude
    if len(merged_exclude) > 1000:
        raise VocalInputError("Combined exclusions exceed the 1000-character Suno limit.")

    has_existing_non_vocal = bool(_strip_existing_vocal_clauses(existing_style))
    if clean_music is not None and not (preserve_existing_style and has_existing_non_vocal):
        effective_music = clean_music
        effective_existing = ""
    else:
        effective_music = None
        effective_existing = existing_style

    return effective_music, effective_existing, merged_exclude, norm_preset


def preview_vocal_take(
    ws,
    run_id,
    *,
    title,
    lyrics,
    cast_type,
    voices=None,
    section_assignments=None,
    existing_style="",
    exclude="",
    model="v6.1",
    single_singer_multi_mode=False,
    musical_style=None,
    preserve_existing_style=True,
    preset_exclude="",
    preset_selection=None,
):
    """Build a read-only vocal preview without mutating song state."""
    _valid_hex(run_id, "song ID")
    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise VocalInputError("Song not found.") from exc
    if run["manifest"].get("mode") != "compose":
        raise VocalConflictError("Vocal setups apply to lyric songs. Instrumental breakdown songs keep vocals excluded.")
    clean_title, clean_exclude = _validate_vocal_inputs(
        title=title,
        cast_type=cast_type,
        voices=voices,
        section_assignments=section_assignments,
        exclude=exclude,
        model=model,
        single_singer_multi_mode=single_singer_multi_mode,
    )
    if not isinstance(lyrics, str) or not lyrics.strip():
        raise VocalInputError("Write or paste your lyrics before previewing vocal prompts.")
    if not isinstance(existing_style, str):
        raise VocalInputError("Invalid style text.")
    effective_music, effective_existing, merged_exclude, norm_preset = _resolve_preset_and_style_inputs(
        existing_style=existing_style,
        clean_exclude=clean_exclude,
        musical_style=musical_style,
        preserve_existing_style=preserve_existing_style,
        preset_exclude=preset_exclude,
        preset_selection=preset_selection,
    )
    try:
        compiled = compile_vocal_direction(
            title=clean_title,
            lyrics=lyrics,
            cast_type=cast_type,
            voices=voices,
            section_assignments=section_assignments,
            musical_style=effective_music,
            existing_style=effective_existing,
            exclude=merged_exclude,
            model=model,
            single_singer_multi_mode=single_singer_multi_mode,
            preset_selection=norm_preset,
        )
    except ValueError as exc:
        raise VocalInputError(_clean_user_error(exc)) from exc
    if not verify_vocal_package(compiled, source_lyrics=lyrics):
        raise VocalInputError("Vocal package verification did not pass.")
    return {"preview": _serialize_compiled_preview(compiled)}


def _stage_payloads(title, brief, cast_type, model, compiled):
    voices = compiled["validation_receipt"]["voices"]
    extracted = extract_performed_lyrics(compiled["fields"]["lyrics"])
    first_line = extracted["performed_lines"][0]
    last_line = extracted["performed_lines"][-1]
    voice_summary = "; ".join(f"{v['label']} ({v['register']}, {v['timbre']}, {v['action']})" for v in voices)
    intent = {
        "objective": f"Arrange {cast_type.replace('_', ' ')} vocal direction for '{title}' on Suno {model} while preserving every performed lyric word and production cue",
        "audience": "Songwriters and producers preparing a vocal or duet prompt package for Suno Custom mode",
        "emotional_posture": "Clear vocal identity, natural phrasing, and faithful lyric delivery",
        "keep": [
            "Every performed lyric word, line order, and ad-lib verbatim",
            "All existing non-vocal production cues and musical style details",
        ],
        "avoid": [
            "Anonymous Vocal A / Vocal B speaker labels",
            "Parenthetical stage directions or inline speaker prefixes that could be sung aloud",
        ],
        "assumptions": [
            "Suno vocal separation remains probabilistic and is conditioned through distinct voice descriptions and section cues rather than guaranteed speaker IDs",
        ],
    }
    concept = {
        "premise": (brief.strip() or f"Vocal performance arrangement for '{title}'")[:4000],
        "narrator": f"{len(voices)}-voice performance cast: {voice_summary}"[:4000],
        "belief": "Distinct acoustic, timbral, and rhythmic phrasing cues clarify who performs each section",
        "evidence": [first_line[:1000], last_line[:1000]] if first_line != last_line else [first_line[:1000]],
        "contradiction": "Maintaining distinct vocal identities without cluttering lyrics with sung stage directions",
        "stakes": "Listener clarity across section handoffs, harmonies, and call-and-response hooks",
        "turn": f"Structured across {len(compiled['section_manifest'])} sections with explicit handoff cues",
        "subtext": "Performance contrast supports the existing lyric meaning without rewriting a word",
        "resolution": "Clean ending cue and copy-ready Custom Mode fields",
    }
    identity = {
        "voice": voice_summary[:4000],
        "diction": "Verbatim creator lyrics with separate-line square-bracket performance headers",
        "perspective": "Section-assigned vocal performance",
        "time": f"Suno {model} Custom Mode arrangement across {len(compiled['section_manifest'])} sections",
        "imagery": compiled["style_parts"]["genre"],
        "rhythm": compiled["style_parts"]["pulse"],
        "influences": [
            {
                "function": "Vocal separation and midrange intelligibility",
                "traits": v["anchor"] + " — " + v["delivery_cue"],
                "source": v["register"],
            }
            for v in voices
        ],
    }
    voice_by_id = {v["id"]: v for v in voices}
    sections = []
    for sec in compiled["section_manifest"]:
        lead = voice_by_id.get(sec["primary_voice"], voices[0])
        partner = voice_by_id.get(sec["secondary_voice"]) if sec.get("secondary_voice") else None
        who = f"{lead['label']} + {partner['label']}" if partner else lead["label"]
        sections.append(
            {
                "label": sec["section_label"],
                "purpose": f"{sec['pattern'].replace('_', ' ')} ({sec['line_count']} lyric lines)",
                "energy": "Dual-voice interplay" if partner else "Focused lead vocal",
                "delivery": f"{who}: {lead['delivery_cue']}",
            }
        )
    plan = {
        "sections": sections,
        "hook_strategy": "Reinforce chorus/hook sections with clear vocal contrast, unison, harmony, or call-and-response",
        "rhyme_strategy": "Preserve creator rhyme, punctuation, and prosody verbatim",
        "performance": compiled["style_parts"]["performance"][:4000],
        "contrast": (
            f"{compiled['validation_receipt']['acoustic_contrast']['min_contrasting_axes']} contrasting vocal dimensions"
            if len(voices) > 1
            else "Dynamic solo register and delivery phrasing"
        ),
        "branches": [
            {
                "name": f"{cast_type}-{model}",
                "direction": f"{voice_summary} across {len(sections)} sections"[:4000],
            }
        ],
        "single_branch_reason": "Creator configured an explicit vocal setup, voice profile, and section-by-section performance plan.",
    }
    return ("intent", intent), ("concept", concept), ("identity", identity), ("plan", plan)


def _map_studio_error(exc):
    msg = str(exc)
    conflict_markers = (
        "Song changed elsewhere",
        "stale",
        "Refresh the song plan",
        "historical candidate",
        "workflow/knowledge revision changed",
        "knowledge changed elsewhere",
        "Explicit creator selection required",
        "required reviews missing",
        "review immutable",
        "compiled vocal direction changed",
    )
    if any(marker in msg for marker in conflict_markers):
        if "workflow/knowledge revision changed" in msg or "knowledge changed elsewhere" in msg:
            raise VocalConflictError("Song methods were updated. Update this song's methods before continuing.") from exc
        if "Explicit creator selection required" in msg:
            raise VocalConflictError("Approve this vocal setup before saving the final Suno prompts.") from exc
        if "required reviews missing" in msg:
            raise VocalConflictError("Review and keep this vocal setup before approving it.") from exc
        raise VocalConflictError("This vocal version is out of date because the song changed. Build a fresh vocal plan to continue.") from exc
    raise VocalInputError(_clean_user_error(exc)) from exc


def create_vocal_take(
    ws,
    run_id,
    *,
    title,
    cast_type,
    voices=None,
    section_assignments=None,
    exclude="",
    model="v6.1",
    single_singer_multi_mode=False,
    expected_revision=0,
    musical_style=None,
    preserve_existing_style=True,
    preset_exclude="",
    preset_selection=None,
    preset_catalog_data=None,
):
    """Compile and persist a managed vocal-direction candidate from the saved song draft."""
    _valid_hex(run_id, "song ID")
    if type(expected_revision) is not int or expected_revision < 0:
        raise VocalInputError("Invalid song revision.")
    clean_title, clean_exclude = _validate_vocal_inputs(
        title=title,
        cast_type=cast_type,
        voices=voices,
        section_assignments=section_assignments,
        exclude=exclude,
        model=model,
        single_singer_multi_mode=single_singer_multi_mode,
    )

    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise VocalInputError("Song not found.") from exc

    if run["manifest"].get("mode") != "compose":
        raise VocalConflictError(
            "This song is an instrumental breakdown project. Open or create a lyric song to arrange vocals."
        )
    working = run["working_copy"]
    if working.get("revision", 0) != expected_revision:
        raise VocalConflictError("Song changed elsewhere. Reload before building a new vocal plan.")
    if not run.get("current"):
        raise VocalConflictError("Song methods were updated. Update this song's methods before building a new vocal plan.")

    source_lyrics = working.get("lyrics") or ""
    if not source_lyrics.strip():
        raise VocalInputError("Write or paste your lyrics and save the song before building vocal prompts.")
    existing_style = working.get("style") or ""
    forbidden_terms = run["manifest"].get("forbidden") or []
    effective_music, effective_existing, merged_exclude, norm_preset = _resolve_preset_and_style_inputs(
        existing_style=existing_style,
        clean_exclude=clean_exclude,
        musical_style=musical_style,
        preserve_existing_style=preserve_existing_style,
        preset_exclude=preset_exclude,
        preset_selection=preset_selection,
    )

    try:
        compiled = compile_vocal_direction(
            title=clean_title,
            lyrics=source_lyrics,
            cast_type=cast_type,
            voices=voices,
            section_assignments=section_assignments,
            musical_style=effective_music,
            existing_style=effective_existing,
            exclude=merged_exclude,
            forbidden_style_terms=forbidden_terms,
            model=model,
            single_singer_multi_mode=single_singer_multi_mode,
            preset_selection=norm_preset,
        )
    except ValueError as exc:
        raise VocalInputError(_clean_user_error(exc)) from exc

    if not verify_vocal_package(compiled, source_lyrics=source_lyrics):
        raise VocalInputError("Vocal package verification did not pass.")

    try:
        for stage_name, payload in _stage_payloads(
            clean_title,
            run["manifest"].get("brief", ""),
            cast_type,
            model,
            compiled,
        ):
            _invoke(ws, "record_stage", run_id, stage_name, payload, actor="songwriterengine-ui", model=model)
        fields = compiled["fields"]
        submitted = _invoke(
            ws,
            "submit",
            run_id,
            fields["title"],
            fields["lyrics"],
            compiled["style_parts"],
            fields["exclude"],
            model=model,
            vocal_direction=compiled,
        )
    except ValueError as exc:
        _map_studio_error(exc)

    if not submitted["validation"].get("pass") or not verify_vocal_package(
        submitted["draft"].get("vocal_execution"), source_lyrics=source_lyrics
    ):
        raise VocalInputError("Vocal package validation did not pass.")
    return vocal_state(ws, run_id, preset_catalog_data=preset_catalog_data)


def _select_anchor_method_id(run):
    bg_events = [e["data"] for e in run["events"] if e["kind"] == "background_retrieved"]
    if not bg_events:
        return None
    records = bg_events[-1].get("records") or []
    if not records:
        return None
    for preferred in ("vocal", "duet", "performer", "field-allocation", "cue"):
        for rec in records:
            if preferred in rec["id"]:
                return rec["id"]
    return records[0]["id"]


def review_vocal_take(ws, run_id, *, candidate_id, package_sha256, decision, preset_catalog_data=None):
    """Record required compose-mode verification reviews for a vocal-direction take."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "vocal version ID")
    _valid_sha256(package_sha256)
    if decision not in ("keep", "revise"):
        raise VocalInputError("Choose whether to keep this vocal setup or try another.")

    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise VocalInputError("Song not found.") from exc
    if run["manifest"].get("mode") != "compose":
        raise VocalConflictError("This song is not a lyric project.")

    cand = next((c for c in run["candidates"] if c["candidate_id"] == candidate_id), None)
    if cand is None or "vocal_execution" not in cand["draft"]:
        raise VocalInputError("Vocal version not found.")
    if cand["package_sha256"] != package_sha256:
        raise VocalConflictError("Vocal package digest changed. Reload and review the current version.")
    draft = cand["draft"]
    compiled = draft["vocal_execution"]
    if not verify_vocal_package(compiled) or not cand["validation"].get("pass"):
        raise VocalConflictError("Vocal version failed exact package verification.")

    recommendation = "retain" if decision == "keep" else "revise"
    action_text = (
        "Retain this verified vocal arrangement package"
        if recommendation == "retain"
        else "Revise vocal cast or section assignments and build a new version"
    )
    anchor_id = _select_anchor_method_id(run)
    if draft.get("background_receipt") is not None:
        if anchor_id:
            cross_action = (
                f"Knowledge {anchor_id}: pair global vocal persona contrast in Style with "
                "separate-line section vocal cues in Lyrics and conflict-checked exclusions"
            )
        else:
            cross_action = (
                "Knowledge override: deterministic vocal director preserves verbatim lyrics "
                "and separates global voice traits, section cues, and exclusions"
            )
    else:
        cross_action = action_text

    extracted = extract_performed_lyrics(draft["lyrics"])
    first_line = extracted["performed_lines"][0]
    last_line = extracted["performed_lines"][-1]
    section_quote = f"[{compiled['section_manifest'][0]['section_label']}]"
    style_parts = [s.strip() for s in draft["style"].split(";") if s.strip()]
    first_style_clause = style_parts[0]
    last_style_clause = style_parts[-1]
    exclude_quote = "sung stage directions" if "sung stage directions" in draft["exclude"] else draft["exclude"].split(",")[0].strip()

    findings_by_dim = {
        "semantic": [
            {
                "topic": "meaning",
                "quote": first_line,
                "observation": "Performed lyric words and line order remain verbatim from the creator's draft.",
                "action": action_text,
            },
            {
                "topic": "narrator",
                "quote": section_quote,
                "observation": "Section vocal headers clarify speaker roles without altering narrator wording.",
                "action": action_text,
            },
            {
                "topic": "emotion",
                "quote": last_line,
                "observation": "Closing lyric phrasing and emotional trajectory stay intact alongside delivery cues.",
                "action": action_text,
            },
        ],
        "originality": [
            {
                "topic": "specificity",
                "quote": last_style_clause,
                "observation": "Concrete register, timbre, cadence, and delivery traits replace generic voice labels.",
                "action": action_text,
            },
            {
                "topic": "cliche",
                "quote": first_line,
                "observation": "Preserves the creator's original lyric phrasing without inserting stock filler words.",
                "action": action_text,
            },
            {
                "topic": "reference_leakage",
                "quote": first_style_clause,
                "observation": "Describes acoustic and musical traits directly without artist name-dropping.",
                "action": action_text,
            },
        ],
        "prosody": [
            {
                "topic": "stress",
                "quote": first_line,
                "observation": "Exact syllable sequence, spelling, and stress anchors are preserved verbatim.",
                "action": action_text,
            },
            {
                "topic": "breath",
                "quote": section_quote,
                "observation": "Standalone bracket headers sit on separate lines so phrasing and breath breaks remain clean.",
                "action": action_text,
            },
            {
                "topic": "rhyme",
                "quote": last_line,
                "observation": "Line endings, punctuation, and intentional ad-libs remain untouched.",
                "action": action_text,
            },
        ],
        "cross_field": [
            {
                "topic": "field_allocation",
                "quote": first_style_clause,
                "observation": "Global band and vocal persona direction stay in Style while section handoffs stay in Lyrics.",
                "action": cross_action,
            },
            {
                "topic": "audible_direction",
                "quote": last_style_clause,
                "observation": "Audible vocal register, tone, and interaction style are specified within character limits.",
                "action": action_text,
            },
            {
                "topic": "contradictions",
                "quote": exclude_quote,
                "observation": "Exclude blocks sung stage directions without muting any active vocalist in the cast.",
                "action": action_text,
            },
        ],
    }

    existing_reviews = cand.get("reviews") or {}
    try:
        for dim in required_reviews("compose"):
            assert {f["topic"] for f in findings_by_dim[dim]} == set(TOPICS[dim])
            if dim not in existing_reviews:
                _invoke(
                    ws,
                    "record_review",
                    run_id,
                    candidate_id,
                    package_sha256,
                    dim,
                    findings_by_dim[dim],
                    recommendation,
                    reviewer="creator-review",
                    model="songwriterengine-ui",
                    independent=False,
                )
    except ValueError as exc:
        _map_studio_error(exc)

    return vocal_state(ws, run_id, preset_catalog_data=preset_catalog_data)


def approve_vocal_take(ws, run_id, *, candidate_id, package_sha256, approved, preset_catalog_data=None):
    """Record explicit creator approval for a reviewed vocal-direction take."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "vocal version ID")
    _valid_sha256(package_sha256)
    if approved is not True:
        raise VocalInputError("Check the confirmation box before approving this vocal setup.")

    try:
        _invoke(ws, "select", run_id, candidate_id, package_sha256, "I approve this exact package")
    except ValueError as exc:
        _map_studio_error(exc)
    return vocal_state(ws, run_id, preset_catalog_data=preset_catalog_data)


def prepare_and_save_vocal(
    ws,
    run_id,
    *,
    candidate_id,
    package_sha256,
    request_id,
    expected_revision,
    preset_catalog_data=None,
):
    """Prepare the verified Suno vocal package and save it to the song working copy, preserving history and arrangement."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "vocal version ID")
    _valid_hex(request_id, "save request")
    _valid_sha256(package_sha256)
    if type(expected_revision) is not int or expected_revision < 0:
        raise VocalInputError("Invalid song revision.")

    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise VocalInputError("Song not found.") from exc
    if run["manifest"].get("mode") != "compose":
        raise VocalConflictError("This song is not a lyric project.")

    cand = next((c for c in run["candidates"] if c["candidate_id"] == candidate_id), None)
    if cand is None or "vocal_execution" not in cand["draft"]:
        raise VocalInputError("Vocal version not found.")
    draft = cand["draft"]
    compiled = draft["vocal_execution"]
    if cand["package_sha256"] != package_sha256 or not verify_vocal_package(compiled):
        raise VocalConflictError("Vocal package failed exact verification.")

    working = run["working_copy"]
    extra_save_kwargs = {"arrangement_note": working["arrangement_note"]} if "arrangement_note" in working else {}

    save_receipts = [
        e["data"] for e in run["events"]
        if e["kind"] == "working_copy_save_receipt" and e["data"].get("request_id") == request_id
    ]
    handoff_receipts = [
        e["data"] for e in run["events"]
        if e["kind"] == "suno_handoff_prepared" and e["data"].get("candidate_id") == candidate_id
    ]
    if save_receipts and handoff_receipts:
        expected_payload = {
            "revision": expected_revision,
            "title": draft["title"],
            "lyrics": draft["lyrics"],
            "style": draft["style"],
            "exclude": draft["exclude"],
            "reference_notes": working.get("reference_notes", ""),
            "source_candidate_id": candidate_id,
            **extra_save_kwargs,
        }
        if (
            len(save_receipts) == 1
            and save_receipts[0]
            == {
                "request_id": request_id,
                "request_sha256": sha(expected_payload),
                "revision": expected_revision + 1,
            }
            and working.get("revision") == expected_revision + 1
        ):
            return {"state": summarize_run_vocal(run, preset_catalog_data=preset_catalog_data), "working_copy": working}
        raise VocalConflictError("Save request conflict.")

    if working.get("revision", 0) != expected_revision:
        raise VocalConflictError("Song changed elsewhere. Reload before saving.")
    if not verify_vocal_package(compiled, source_lyrics=working.get("lyrics") or ""):
        raise VocalConflictError("Your lyrics changed after this vocal plan was built. Build a fresh vocal plan to continue.")

    try:
        handoff = _invoke(ws, "prepare_suno_handoff", run_id, candidate_id, package_sha256)
        saved = _invoke(
            ws,
            "save_working_copy",
            run_id,
            expected_revision,
            handoff["fields"]["title"],
            handoff["fields"]["lyrics"],
            handoff["fields"]["style"],
            handoff["fields"]["exclude"],
            working.get("reference_notes", ""),
            candidate_id,
            request_id=request_id,
            **extra_save_kwargs,
        )
    except ValueError as exc:
        _map_studio_error(exc)

    return {"state": vocal_state(ws, run_id, preset_catalog_data=preset_catalog_data), "working_copy": saved}


def refresh_vocal_methods(ws, run_id, *, expected_knowledge_sha256, preset_catalog_data=None):
    """Adopt current music methods in a lyric song while retaining all history."""
    _valid_hex(run_id, "song ID")
    _valid_sha256(expected_knowledge_sha256, "method version token")
    try:
        _invoke(
            ws,
            "refresh_knowledge",
            run_id,
            expected_knowledge_sha256,
            "Refresh methods, preserve history",
        )
    except ValueError as exc:
        _map_studio_error(exc)
    return vocal_state(ws, run_id, preset_catalog_data=preset_catalog_data)


def dispatch_vocal_action(ws, payload, *, preset_catalog_data=None):
    """Validate and execute one bounded Vocal Director HTTP action."""
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        raise VocalInputError("Invalid vocal director request.")
    action = payload["action"]
    optional_preset_keys = {"musical_style", "preserve_existing_style", "preset_exclude", "preset_selection"}
    if action == "preview":
        required = {
            "action",
            "run_id",
            "title",
            "lyrics",
            "cast_type",
            "voices",
            "section_assignments",
            "existing_style",
            "exclude",
            "model",
            "single_singer_multi_mode",
        }
        if not required <= set(payload) or not set(payload) <= required | optional_preset_keys:
            raise VocalInputError("Invalid vocal preview request.")
        return preview_vocal_take(
            ws,
            payload["run_id"],
            title=payload["title"],
            lyrics=payload["lyrics"],
            cast_type=payload["cast_type"],
            voices=payload["voices"],
            section_assignments=payload["section_assignments"],
            existing_style=payload["existing_style"],
            exclude=payload["exclude"],
            model=payload["model"],
            single_singer_multi_mode=payload["single_singer_multi_mode"],
            musical_style=payload.get("musical_style"),
            preserve_existing_style=payload.get("preserve_existing_style", True),
            preset_exclude=payload.get("preset_exclude", ""),
            preset_selection=payload.get("preset_selection"),
        )
    if action == "take":
        required = {
            "action",
            "run_id",
            "title",
            "cast_type",
            "voices",
            "section_assignments",
            "exclude",
            "model",
            "single_singer_multi_mode",
            "expected_revision",
        }
        if not required <= set(payload) or not set(payload) <= required | optional_preset_keys:
            raise VocalInputError("Invalid vocal build request.")
        return create_vocal_take(
            ws,
            payload["run_id"],
            title=payload["title"],
            cast_type=payload["cast_type"],
            voices=payload["voices"],
            section_assignments=payload["section_assignments"],
            exclude=payload["exclude"],
            model=payload["model"],
            single_singer_multi_mode=payload["single_singer_multi_mode"],
            expected_revision=payload["expected_revision"],
            musical_style=payload.get("musical_style"),
            preserve_existing_style=payload.get("preserve_existing_style", True),
            preset_exclude=payload.get("preset_exclude", ""),
            preset_selection=payload.get("preset_selection"),
            preset_catalog_data=preset_catalog_data,
        )
    if action == "review":
        required = {"action", "run_id", "candidate_id", "package_sha256", "decision"}
        if set(payload) != required:
            raise VocalInputError("Invalid vocal review request.")
        return review_vocal_take(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            decision=payload["decision"],
            preset_catalog_data=preset_catalog_data,
        )
    if action == "approve":
        required = {"action", "run_id", "candidate_id", "package_sha256", "approved"}
        if set(payload) != required:
            raise VocalInputError("Invalid vocal approval request.")
        return approve_vocal_take(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            approved=payload["approved"],
            preset_catalog_data=preset_catalog_data,
        )
    if action == "handoff":
        required = {"action", "run_id", "candidate_id", "package_sha256", "request_id", "expected_revision"}
        if set(payload) != required:
            raise VocalInputError("Invalid Suno vocal package request.")
        return prepare_and_save_vocal(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            request_id=payload["request_id"],
            expected_revision=payload["expected_revision"],
            preset_catalog_data=preset_catalog_data,
        )
    if action == "refresh":
        required = {"action", "run_id", "expected_knowledge_sha256"}
        if set(payload) != required:
            raise VocalInputError("Invalid method update request.")
        return refresh_vocal_methods(
            ws,
            payload["run_id"],
            expected_knowledge_sha256=payload["expected_knowledge_sha256"],
            preset_catalog_data=preset_catalog_data,
        )
    raise VocalInputError("Unsupported vocal director action.")
