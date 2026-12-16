"""Managed creator workflow adapter for short-form instrumental metal breakdowns.

Composes existing Studio/Workspace methods without exposing raw research records,
internal method IDs, or unverified audio claims to the browser.
"""
import re
import sqlite3
from contextlib import closing
from threading import Lock
from song_studio import bounded, canonical, sha, validate
from song_studio_breakdown import PROFILES, TEMPOS, build_breakdown, verify_breakdown
from song_studio_workflow import TOPICS, required_reviews, required_stages

DURATIONS = (30, 60)
MODELS = ("v6.1", "v6.1-wild", "v6", "v6-wild")
HEX32 = re.compile(r"^[a-f0-9]{32}$")
_CREATE_LOCK = Lock()


class BreakdownInputError(ValueError):
    """Invalid caller input (HTTP 400)."""


class BreakdownConflictError(ValueError):
    """Stale candidate, concurrent edit, or nonempty draft conflict (HTTP 409)."""


def _invoke(ws, op, *args, **kwargs):
    if hasattr(ws, "call"):
        return ws.call(op, *args, **kwargs)
    return getattr(ws, op)(*args, **kwargs)


def _iter_run_ids(ws):
    if hasattr(ws, "list_runs"):
        return [(row["run_id"], row.get("mode")) for row in ws.list_runs(100)]
    if hasattr(ws, "db"):
        with closing(sqlite3.connect(ws.db)) as conn:
            rows = conn.execute("SELECT id FROM runs ORDER BY created DESC LIMIT 200").fetchall()
        return [(r[0], None) for r in rows]
    return []


def _valid_hex(value, label="identifier"):
    if not isinstance(value, str) or not HEX32.fullmatch(value):
        raise BreakdownInputError(f"Invalid {label}.")
    return value


def create_breakdown_song(ws, request_id, title, brief):
    """Atomically create or replay an initialized instrumental-mode song draft."""
    _valid_hex(request_id, "creation request")
    if not isinstance(title, str) or not isinstance(brief, str):
        raise BreakdownInputError("Invalid song details.")
    clean_title = bounded(title, 200, "title").strip()
    clean_brief = bounded(brief, 8000, "brief").strip()
    save_payload = {
        "revision": 0,
        "title": clean_title,
        "lyrics": "",
        "style": "",
        "exclude": "",
        "reference_notes": "",
        "source_candidate_id": None,
    }
    expected_save_sha = sha(save_payload)
    with _CREATE_LOCK:
        for rid, hinted_mode in _iter_run_ids(ws):
            run = _invoke(ws, "get_run", rid)
            for event in run["events"]:
                kind = event["kind"]
                data = event["data"]
                if kind == "song_creation_receipt" and data.get("request_id") == request_id:
                    raise BreakdownConflictError("Creation request conflict.")
                if kind == "working_copy_save_receipt" and data.get("request_id") == request_id:
                    if (
                        run["manifest"].get("mode") != "instrumental"
                        or data.get("revision") != 1
                        or data.get("request_sha256") != expected_save_sha
                        or run["manifest"].get("brief") != clean_brief
                        or run["working_copy"].get("revision", 0) < 1
                    ):
                        raise BreakdownConflictError("Creation request conflict.")
                    return {"run_id": rid, "replayed": True, "mode": "instrumental"}
        started = _invoke(ws, "start", clean_brief, mode="instrumental")
        rid = started["run_id"]
        _invoke(
            ws,
            "save_working_copy",
            rid,
            0,
            clean_title,
            "",
            "",
            "",
            "",
            None,
            request_id=request_id,
        )
        return {"run_id": rid, "replayed": False, "mode": "instrumental"}


def _candidate_is_current_context(run, candidate):
    """Check whether a breakdown candidate is still eligible in the active run context."""
    if not run.get("current"):
        return False
    manifest = run["manifest"]
    if manifest.get("mode") != "instrumental":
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
    order = required_stages("instrumental")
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
        for key in ("lyrics", "style", "exclude", "arrangement_note")
    )


def _format_checks(compiled, validation):
    valid_recipe = verify_breakdown(compiled)
    checks_list = set(compiled.get("receipt", {}).get("checks") or ())
    passed = bool(validation.get("pass")) and valid_recipe
    return {
        "valid_package": passed,
        "whole_bar_timing": valid_recipe and "whole_bar_duration" in checks_list,
        "immediate_impact": valid_recipe and "immediate_impact" in checks_list,
        "instrumental_cues_only": passed and "instrumental_cues_only" in checks_list,
        "tempo_meter_aligned": valid_recipe and "consistent_tempo_meter" in checks_list,
        "within_style_limit": passed and "style_limit" in checks_list,
        "hard_ending": valid_recipe and "final_hit_and_decay" in checks_list,
    }


def _serialize_take(candidate, *, take_number, stage, approved=False, handoff_receipt=None):
    draft = candidate["draft"]
    compiled = draft["breakdown_execution"]
    inputs = compiled["receipt"]["inputs"]
    checks = _format_checks(compiled, candidate["validation"])
    payload = {
        "take_number": take_number,
        "candidate_id": candidate["candidate_id"],
        "package_sha256": candidate["package_sha256"],
        "stage": stage,
        "approved": approved,
        "title": draft["title"],
        "duration": inputs["duration"],
        "planned_seconds": compiled["planned_seconds"],
        "bars": compiled["bars"],
        "profile": inputs["profile"],
        "bpm": inputs["bpm"],
        "meter": "4/4",
        "model": draft.get("model", "v6.1"),
        "rows": [{"label": r["label"], "bars": r["bars"]} for r in compiled["rows"]],
        "fields": {
            "title": draft["title"],
            "lyrics": draft["lyrics"],
            "style": draft["style"],
            "exclude": draft["exclude"],
            "arrangement_note": draft.get("arrangement_note", compiled["package"]["arrangement_note"]),
        },
        "checks": checks,
    }
    if handoff_receipt is not None:
        payload["provider_options"] = {
            "instrumental": True,
            "model": draft.get("model", "v6.1"),
            "duration": compiled["planned_seconds"],
            "duration_strict": True,
        }
        payload["handoff_status"] = "prepared_not_sent"
    return payload


def summarize_run_breakdown(run):
    """Produce a musician-facing breakdown state without exposing backstage records."""
    manifest = run["manifest"]
    working = run["working_copy"]
    events = run["events"]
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

    breakdown_candidates = [
        c for c in run["candidates"]
        if isinstance(c.get("draft"), dict) and "breakdown_execution" in c["draft"]
    ]
    by_id = {c["candidate_id"]: (idx + 1, c) for idx, c in enumerate(breakdown_candidates)}

    saved_package = None
    draft_status = "empty" if not has_existing_draft else "manual_draft"
    src_cid = working.get("source_candidate_id")
    if src_cid and src_cid in by_id:
        take_num, src_cand = by_id[src_cid]
        src_draft = src_cand["draft"]
        src_compiled = src_draft["breakdown_execution"]
        src_handoff = handoffs.get(src_cid)
        if (
            src_handoff
            and src_handoff.get("package_sha256") == src_cand["package_sha256"]
            and verify_breakdown(src_compiled)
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
    if breakdown_candidates:
        latest_num = len(breakdown_candidates)
        latest = breakdown_candidates[-1]
        cid = latest["candidate_id"]
        ph = latest["package_sha256"]
        if saved_package and saved_package["candidate_id"] == cid:
            active_take = saved_package
        else:
            compiled = latest["draft"]["breakdown_execution"]
            valid_pkg = bool(latest["validation"].get("pass")) and verify_breakdown(compiled)
            reviews = latest.get("reviews") or {}
            req_reviews = required_reviews("instrumental")
            any_revise = any(reviews.get(dim, {}).get("recommendation") == "revise" for dim in req_reviews)
            all_retained = all(reviews.get(dim, {}).get("recommendation") == "retain" for dim in req_reviews)
            is_approved = (cid, ph) in selections
            is_current_ctx = valid_pkg and _candidate_is_current_context(run, latest)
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
        "has_existing_draft": has_existing_draft,
        "draft_status": draft_status,
        "take_count": len(breakdown_candidates),
        "saved_package": saved_package,
        "active_take": active_take,
    }


def breakdown_state(ws, run_id):
    _valid_hex(run_id, "song ID")
    try:
        run = _invoke(ws, "get_run", run_id)
    except ValueError as exc:
        raise BreakdownInputError("Song not found.") from exc
    return summarize_run_breakdown(run)


def _stage_payloads(title, duration, profile, bpm, model, compiled):
    profile_data = PROFILES[profile]
    intent = {
        "objective": f"Build a {duration}-second {profile_data['genre'].lower()} instrumental clip at {bpm} BPM in 4/4 for Suno {model}",
        "audience": "Heavy music creators preparing a short-form instrumental breakdown clip",
        "emotional_posture": "Heavy, rhythmic, high-impact and tightly controlled",
        "keep": [
            f"{duration}-second 4/4 whole-bar breakdown target",
            f"{bpm} BPM half-time feel",
            "Instrumental-only performance with zero sung lyrics",
        ],
        "avoid": [
            "Sung vocals, spoken narration, or rap",
            "Long atmospheric intro or fade-out",
        ],
        "assumptions": [
            "Suno duration remains an approximate target rather than a guaranteed render length",
        ],
    }
    identity = {
        "voice": "Instrumental ensemble without vocals",
        "diction": "Bracketed production cues only; zero sung words",
        "perspective": "Direct full-band rhythmic impact",
        "time": f"Compact {duration}-second clip ({compiled['bars']} bars at {bpm} BPM in 4/4)",
        "imagery": profile_data["genre"],
        "rhythm": f"{bpm} BPM in 4/4 with half-time snare feel and synchronized rests",
        "influences": [
            {
                "function": "Rhythmic lock and low-end punch",
                "traits": profile_data["performance"],
                "source": profile_data["genre"],
            }
        ],
    }
    sections = []
    for idx, row in enumerate(compiled["rows"]):
        purpose = (
            "Establish immediate heavy riff impact"
            if idx == 0
            else "Deliver synchronized final hit and short decay"
            if row["label"] == "Outro"
            else "Introduce rhythmic accent variation without losing groove"
        )
        sections.append(
            {
                "label": row["label"],
                "purpose": f"{purpose} ({row['bars']} bars)",
                "energy": "Peak heavy impact" if idx == 0 or row["label"] == "Outro" else "Heavy syncopated groove",
                "delivery": row["cue"],
            }
        )
    plan = {
        "sections": sections,
        "hook_strategy": "Immediate low-riff rhythmic motif on bar 1 reinforced by kick and bass lock",
        "rhyme_strategy": "Not applicable; instrumental breakdown cues only",
        "performance": profile_data["performance"],
        "contrast": profile_data["variation"],
        "branches": [
            {
                "name": f"{profile}-{duration}s-{bpm}bpm",
                "direction": f"{profile_data['genre']} at {bpm} BPM ({compiled['bars']} bars, {duration}s target)",
            }
        ],
        "single_branch_reason": "Creator selected an explicit duration, breakdown sound, tempo, and target model.",
    }
    return ("intent", intent), ("identity", identity), ("plan", plan)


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
        "compiled breakdown changed",
    )
    if any(marker in msg for marker in conflict_markers):
        if "workflow/knowledge revision changed" in msg or "knowledge changed elsewhere" in msg:
            raise BreakdownConflictError("Song methods were updated. Refresh this song's methods before continuing.") from exc
        if "Explicit creator selection required" in msg:
            raise BreakdownConflictError("Approve this prompt package before preparing the final Suno fields.") from exc
        if "required reviews missing" in msg:
            raise BreakdownConflictError("Complete the take check and keep this take before approving it.") from exc
        raise BreakdownConflictError("This breakdown take is out of date because the song changed. Build a fresh take to continue.") from exc
    raise BreakdownInputError(msg or "Could not complete that breakdown step.") from exc


def create_breakdown_take(ws, run_id, *, title, duration, profile, bpm, model, expected_revision):
    """Compile and persist a managed breakdown candidate without overwriting the working draft."""
    _valid_hex(run_id, "song ID")
    if type(expected_revision) is not int or expected_revision < 0:
        raise BreakdownInputError("Invalid song revision.")
    if type(duration) is not int or duration not in DURATIONS:
        raise BreakdownInputError("Choose 30 or 60 seconds.")
    if not isinstance(profile, str) or profile not in PROFILES:
        raise BreakdownInputError("Choose a supported breakdown sound.")
    if type(bpm) is not int or bpm not in TEMPOS:
        raise BreakdownInputError("Choose a supported tempo.")
    if not isinstance(model, str) or model not in MODELS:
        raise BreakdownInputError("Choose a supported Suno model.")
    if not isinstance(title, str):
        raise BreakdownInputError("Enter a song title.")
    clean_title = bounded(title, 200, "title").strip()

    run = _invoke(ws, "get_run", run_id)
    if run["manifest"].get("mode") != "instrumental":
        raise BreakdownConflictError(
            "This song is a lyric project. Start a separate instrumental breakdown song so your lyrics stay untouched."
        )
    if run["working_copy"].get("revision", 0) != expected_revision:
        raise BreakdownConflictError("Song changed elsewhere. Reload before building a new take.")
    if not run.get("current"):
        raise BreakdownConflictError("Song methods were updated. Update this song's methods before building a new take.")

    compiled = build_breakdown(duration, profile, bpm)
    try:
        for stage_name, payload in _stage_payloads(clean_title, duration, profile, bpm, model, compiled):
            _invoke(ws, "record_stage", run_id, stage_name, payload, actor="songwriterengine-ui", model=model)
        submitted = _invoke(ws, "submit_breakdown", run_id, clean_title, duration, profile, bpm, model)
    except ValueError as exc:
        _map_studio_error(exc)

    if not submitted["validation"].get("pass") or not verify_breakdown(submitted["draft"].get("breakdown_execution")):
        raise BreakdownInputError("Breakdown validation did not pass.")
    return breakdown_state(ws, run_id)


def _select_anchor_method_id(run):
    bg_events = [e["data"] for e in run["events"] if e["kind"] == "background_retrieved"]
    if not bg_events:
        return None
    records = bg_events[-1].get("records") or []
    if not records:
        return None
    for preferred in ("short", "breakdown", "field-allocation", "metal", "cue"):
        for rec in records:
            if preferred in rec["id"]:
                return rec["id"]
    return records[0]["id"]


def review_breakdown_take(ws, run_id, *, candidate_id, package_sha256, decision):
    """Record required originality and cross-field verification for a breakdown take."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "take ID")
    if not isinstance(package_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", package_sha256):
        raise BreakdownInputError("Invalid package digest.")
    if decision not in ("keep", "revise"):
        raise BreakdownInputError("Choose whether to keep this take or try another.")

    run = _invoke(ws, "get_run", run_id)
    if run["manifest"].get("mode") != "instrumental":
        raise BreakdownConflictError("This song is not an instrumental breakdown project.")
    cand = next((c for c in run["candidates"] if c["candidate_id"] == candidate_id), None)
    if cand is None or "breakdown_execution" not in cand["draft"]:
        raise BreakdownInputError("Breakdown take not found.")
    if cand["package_sha256"] != package_sha256:
        raise BreakdownConflictError("Breakdown package digest changed. Reload and review the current take.")
    draft = cand["draft"]
    compiled = draft["breakdown_execution"]
    if not verify_breakdown(compiled) or not cand["validation"].get("pass"):
        raise BreakdownConflictError("Breakdown take failed exact recipe verification.")

    recommendation = "retain" if decision == "keep" else "revise"
    bpm = compiled["receipt"]["inputs"]["bpm"]
    duration = compiled["receipt"]["inputs"]["duration"]
    profile_genre = PROFILES[compiled["receipt"]["inputs"]["profile"]]["genre"]
    action_text = (
        "Retain this verified instrumental breakdown take"
        if recommendation == "retain"
        else "Build a revised breakdown take with updated musical settings"
    )
    anchor_id = _select_anchor_method_id(run)
    if draft.get("background_receipt") is not None:
        if anchor_id:
            cross_action = (
                f"Knowledge {anchor_id}: keep global band direction in Style, "
                "bar-counted cues in Lyrics, and vocal exclusions in Exclude"
            )
        else:
            cross_action = (
                "Knowledge override: deterministic instrumental breakdown compiler separates "
                "global Style, bar-timed cues, and vocal exclusions"
            )
    else:
        cross_action = action_text

    originality_findings = [
        {
            "topic": "specificity",
            "quote": "Immediate full-band impact",
            "observation": "Bar-counted opening and section cues specify concrete instrumental phrasing.",
            "action": action_text,
        },
        {
            "topic": "cliche",
            "quote": f"compact {duration}-second target",
            "observation": "Direct structural pacing replaces filler intros and generic lyric tropes.",
            "action": action_text,
        },
        {
            "topic": "reference_leakage",
            "quote": profile_genre,
            "observation": "Uses genre-level instrumentation traits without artist name-dropping or copied lyrics.",
            "action": action_text,
        },
    ]
    cross_field_findings = [
        {
            "topic": "field_allocation",
            "quote": f"{bpm} BPM, 4/4, instrumental only, half-time feel",
            "observation": "Global tempo, meter, and band roles stay in Style while bar cues stay in Lyrics.",
            "action": cross_action,
        },
        {
            "topic": "audible_direction",
            "quote": "hard ending",
            "observation": "Outro cue specifies a synchronized final hit and short decay inside the bar budget.",
            "action": action_text,
        },
        {
            "topic": "contradictions",
            "quote": "sung vocals, spoken narration",
            "observation": "Exclude reinforces instrumental-only cues with no conflicting vocal prompts.",
            "action": action_text,
        },
    ]
    assert {f["topic"] for f in originality_findings} == set(TOPICS["originality"])
    assert {f["topic"] for f in cross_field_findings} == set(TOPICS["cross_field"])

    existing_reviews = cand.get("reviews") or {}
    try:
        if "originality" not in existing_reviews:
            _invoke(
                ws,
                "record_review",
                run_id,
                candidate_id,
                package_sha256,
                "originality",
                originality_findings,
                recommendation,
                reviewer="creator-review",
                model="songwriterengine-ui",
                independent=False,
            )
        if "cross_field" not in existing_reviews:
            _invoke(
                ws,
                "record_review",
                run_id,
                candidate_id,
                package_sha256,
                "cross_field",
                cross_field_findings,
                recommendation,
                reviewer="creator-review",
                model="songwriterengine-ui",
                independent=False,
            )
    except ValueError as exc:
        _map_studio_error(exc)

    return breakdown_state(ws, run_id)


def approve_breakdown_take(ws, run_id, *, candidate_id, package_sha256, approved):
    """Record explicit creator approval for a reviewed breakdown take."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "take ID")
    if not isinstance(package_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", package_sha256):
        raise BreakdownInputError("Invalid package digest.")
    if approved is not True:
        raise BreakdownInputError("Confirm approval of this exact prompt package first.")

    try:
        _invoke(ws, "select", run_id, candidate_id, package_sha256, "I approve this exact package")
    except ValueError as exc:
        _map_studio_error(exc)
    return breakdown_state(ws, run_id)


def prepare_and_save_breakdown(
    ws,
    run_id,
    *,
    candidate_id,
    package_sha256,
    request_id,
    expected_revision,
    replace_existing=False,
):
    """Prepare the verified Suno package and save it to the song working copy."""
    _valid_hex(run_id, "song ID")
    _valid_hex(candidate_id, "take ID")
    _valid_hex(request_id, "save request")
    if not isinstance(package_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", package_sha256):
        raise BreakdownInputError("Invalid package digest.")
    if type(expected_revision) is not int or expected_revision < 0:
        raise BreakdownInputError("Invalid song revision.")
    if type(replace_existing) is not bool:
        raise BreakdownInputError("Invalid draft replacement flag.")

    run = _invoke(ws, "get_run", run_id)
    if run["manifest"].get("mode") != "instrumental":
        raise BreakdownConflictError("This song is not an instrumental breakdown project.")

    cand = next((c for c in run["candidates"] if c["candidate_id"] == candidate_id), None)
    if cand is None or "breakdown_execution" not in cand["draft"]:
        raise BreakdownInputError("Breakdown take not found.")
    draft = cand["draft"]
    compiled = draft["breakdown_execution"]
    if cand["package_sha256"] != package_sha256 or not verify_breakdown(compiled):
        raise BreakdownConflictError("Breakdown package failed exact verification.")

    # Support idempotent retry if the exact save request already succeeded after handoff.
    save_receipts = [
        e["data"] for e in run["events"]
        if e["kind"] == "working_copy_save_receipt" and e["data"].get("request_id") == request_id
    ]
    handoff_receipts = [
        e["data"] for e in run["events"]
        if e["kind"] == "suno_handoff_prepared" and e["data"].get("candidate_id") == candidate_id
    ]
    if save_receipts and handoff_receipts:
        working = run["working_copy"]
        expected_fp = sha(
            {
                "revision": expected_revision,
                "title": draft["title"],
                "lyrics": draft["lyrics"],
                "style": draft["style"],
                "exclude": draft["exclude"],
                "reference_notes": working.get("reference_notes", ""),
                "source_candidate_id": candidate_id,
                "arrangement_note": draft["arrangement_note"],
            }
        )
        if (
            len(save_receipts) == 1
            and save_receipts[0] == {
                "request_id": request_id,
                "request_sha256": expected_fp,
                "revision": expected_revision + 1,
            }
            and working.get("revision") == expected_revision + 1
        ):
            return {"state": summarize_run_breakdown(run), "working_copy": working}
        raise BreakdownConflictError("Save request conflict.")

    working = run["working_copy"]
    if working.get("revision", 0) != expected_revision:
        raise BreakdownConflictError("Song changed elsewhere. Reload before saving.")

    has_existing = any(
        bool(str(working.get(k) or "").strip())
        for k in ("lyrics", "style", "exclude", "arrangement_note")
    )
    if has_existing and not replace_existing:
        raise BreakdownConflictError(
            "This song already has a saved draft. Confirm saving as a new version so your earlier draft stays in History."
        )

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
            arrangement_note=draft["arrangement_note"],
        )
    except ValueError as exc:
        _map_studio_error(exc)

    return {"state": breakdown_state(ws, run_id), "working_copy": saved}


def refresh_breakdown_methods(ws, run_id, *, expected_knowledge_sha256):
    """Adopt current music methods in an instrumental song while retaining all history."""
    _valid_hex(run_id, "song ID")
    if not isinstance(expected_knowledge_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_knowledge_sha256):
        raise BreakdownInputError("Invalid method version token.")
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
    return breakdown_state(ws, run_id)


def dispatch_breakdown_action(ws, payload):
    """Validate and execute one bounded breakdown HTTP action."""
    if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
        raise BreakdownInputError("Invalid breakdown request.")
    action = payload["action"]
    if action == "take":
        required = {"action", "run_id", "title", "duration", "profile", "bpm", "model", "expected_revision"}
        if set(payload) != required:
            raise BreakdownInputError("Invalid breakdown build request.")
        return create_breakdown_take(
            ws,
            payload["run_id"],
            title=payload["title"],
            duration=payload["duration"],
            profile=payload["profile"],
            bpm=payload["bpm"],
            model=payload["model"],
            expected_revision=payload["expected_revision"],
        )
    if action == "review":
        required = {"action", "run_id", "candidate_id", "package_sha256", "decision"}
        if set(payload) != required:
            raise BreakdownInputError("Invalid breakdown review request.")
        return review_breakdown_take(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            decision=payload["decision"],
        )
    if action == "approve":
        required = {"action", "run_id", "candidate_id", "package_sha256", "approved"}
        if set(payload) != required:
            raise BreakdownInputError("Invalid breakdown approval request.")
        return approve_breakdown_take(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            approved=payload["approved"],
        )
    if action == "handoff":
        required = {"action", "run_id", "candidate_id", "package_sha256", "request_id", "expected_revision"}
        if set(payload) - {"replace_existing"} != required:
            raise BreakdownInputError("Invalid Suno package request.")
        return prepare_and_save_breakdown(
            ws,
            payload["run_id"],
            candidate_id=payload["candidate_id"],
            package_sha256=payload["package_sha256"],
            request_id=payload["request_id"],
            expected_revision=payload["expected_revision"],
            replace_existing=payload.get("replace_existing", False),
        )
    if action == "refresh":
        required = {"action", "run_id", "expected_knowledge_sha256"}
        if set(payload) != required:
            raise BreakdownInputError("Invalid method update request.")
        return refresh_breakdown_methods(
            ws,
            payload["run_id"],
            expected_knowledge_sha256=payload["expected_knowledge_sha256"],
        )
    raise BreakdownInputError("Unsupported breakdown action.")
