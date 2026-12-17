"""Smallest safe update mechanism for reviewed, sanitized shared methods.

Validates versioned shared-method + preset-catalog releases fail-closed and
applies additive-only updates to isolated customer workspace bundles using the
existing `music_kb.Store` propose/promote workflow without replacing customer
projects, mutating song history, or exposing any private `local` research.
"""
from copy import deepcopy

from music_kb import FIELDS, Store, encode, valid_id
from song_studio import GUIDANCE, Studio, knowledge_pins, sha
from song_studio_background import CARD_POLICY, retrieve
from song_studio_host_store import bounded_bundle, export_workspace, materialize
from song_studio_reconcile import audit_bundle_integrity, core_fields
from song_studio_regional_presets import (
    PresetUpdateError,
    PresetValidationError,
    apply_preset_catalog_update,
    assert_sanitized_public_payload,
    validate_preset_catalog,
)

SHARED_RELEASE_SCHEMA = "songwriterengine-shared-methods/1"
_VERIFIED_RELEASE_DIGESTS = set()


class SharedKnowledgeUpdateError(ValueError):
    """Raised when a shared knowledge release or workspace update fails validation."""


class StaleSharedUpdateError(SharedKnowledgeUpdateError):
    """Raised when an incoming shared release is older than a workspace's methods."""


class ConflictingSharedUpdateError(SharedKnowledgeUpdateError):
    """Raised when an incoming shared release conflicts with an existing record revision."""


def extract_sanitized_shared_records(store, *, include_ids=None):
    """Extract only reviewed `visibility='shared'` source/knowledge records from a Store.

    Never reads or exports `visibility='local'` records, `experiment` records,
    pending inbox items, journals, documents, or songs, and rejects any shared
    record that cites a non-shared source or contains unsanitized private markers.
    """
    current = store.current()
    wanted = set(include_ids) if include_ids is not None else None
    shared_sources = {
        rid
        for rid, rec in current.items()
        if rec.get("visibility") == "shared" and rec.get("status") == "reviewed" and rec.get("type") == "source"
    }
    extracted = []
    for rid in sorted(current):
        if wanted is not None and rid not in wanted:
            continue
        rec = current[rid]
        if rec.get("visibility") != "shared":
            if wanted is not None:
                raise SharedKnowledgeUpdateError(f"Private/local record '{rid}' cannot enter a shared release.")
            continue
        if rec.get("status") != "reviewed" or rec.get("type") not in ("source", "knowledge"):
            if wanted is not None:
                raise SharedKnowledgeUpdateError(f"Record '{rid}' must be a reviewed source or knowledge record.")
            continue
        for sid in rec.get("source_ids", ()):
            if sid not in shared_sources:
                raise SharedKnowledgeUpdateError(f"Shared record '{rid}' cites non-shared source '{sid}'.")
        clean_core = {k: deepcopy(rec[k]) for k in FIELDS}
        try:
            assert_sanitized_public_payload(clean_core, context=f"shared-record:{rid}")
        except PresetValidationError as exc:
            raise SharedKnowledgeUpdateError(str(exc)) from exc
        extracted.append({"target_revision": rec["revision"], "record": clean_core})
    if wanted is not None:
        found = {item["record"]["id"] for item in extracted}
        missing = sorted(wanted - found)
        if missing:
            raise SharedKnowledgeUpdateError("Missing requested shared records: " + ", ".join(missing))
    extracted.sort(key=lambda x: (x["record"]["type"] != "source", x["record"]["id"]))
    return extracted


def validate_shared_release(release):
    """Validate a versioned shared-method + preset-catalog release fail-closed."""
    if not isinstance(release, dict):
        raise SharedKnowledgeUpdateError("Shared release must be an object.")
    allowed_keys = {"schema", "release_version", "seed_id", "records", "preset_catalog", "release_sha256"}
    required_keys = {"schema", "release_version", "seed_id", "records", "preset_catalog"}
    if not required_keys <= set(release) or not set(release) <= allowed_keys:
        raise SharedKnowledgeUpdateError("Shared release missing required fields or has unexpected keys.")
    if release.get("schema") != SHARED_RELEASE_SCHEMA:
        raise SharedKnowledgeUpdateError(f"Unsupported shared release schema: {release.get('schema')!r}")
    rver = release.get("release_version")
    if type(rver) is not int or not 1 <= rver <= 100000:
        raise SharedKnowledgeUpdateError("release_version must be a positive integer.")
    seed_id = release.get("seed_id")
    if not isinstance(seed_id, str) or not 1 <= len(seed_id.strip()) <= 80:
        raise SharedKnowledgeUpdateError("seed_id must be a non-empty string <= 80 chars.")
    seed_id = seed_id.strip()

    try:
        validated_catalog = validate_preset_catalog(release.get("preset_catalog"))
    except PresetValidationError as exc:
        raise SharedKnowledgeUpdateError(f"Invalid preset catalog in shared release: {exc}") from exc

    raw_items = release.get("records")
    if not isinstance(raw_items, list) or not len(GUIDANCE) <= len(raw_items) <= 300:
        raise SharedKnowledgeUpdateError("Shared release records must cover GUIDANCE pins within size bounds.")

    seen_ids = set()
    normalized_items = []
    shared_source_ids = set()

    for entry in raw_items:
        if not isinstance(entry, dict) or not {"target_revision", "record"} <= set(entry) or not set(entry) <= {"target_revision", "record", "history"}:
            raise SharedKnowledgeUpdateError("Each release record entry requires target_revision and record.")
        target_rev = entry.get("target_revision")
        if type(target_rev) is not int or not 1 <= target_rev <= 1000:
            raise SharedKnowledgeUpdateError("target_revision must be an integer between 1 and 1000.")
        rec = entry.get("record")
        if not isinstance(rec, dict) or set(rec) != FIELDS:
            raise SharedKnowledgeUpdateError("Release record must define exact music_kb.FIELDS.")
        rid = rec.get("id")
        if not valid_id(rid) or rid in seen_ids:
            raise SharedKnowledgeUpdateError(f"Invalid or duplicate shared record ID: {rid!r}")
        if rec.get("visibility") != "shared" or rec.get("status") != "reviewed" or rec.get("type") not in ("source", "knowledge"):
            raise SharedKnowledgeUpdateError(f"Record '{rid}' must be reviewed shared source or knowledge.")
        if len(encode(rec)) > 24000:
            raise SharedKnowledgeUpdateError(f"Shared record '{rid}' exceeds 24 KB limit.")
        try:
            assert_sanitized_public_payload(rec, context=f"shared-record:{rid}")
        except PresetValidationError as exc:
            raise SharedKnowledgeUpdateError(str(exc)) from exc

        history_in = entry.get("history")
        clean_history = []
        if history_in is not None:
            if not isinstance(history_in, list) or len(history_in) != target_rev - 1:
                raise SharedKnowledgeUpdateError(
                    f"Record '{rid}' history must provide exact {target_rev - 1} prior revisions when specified."
                )
            for idx, hrec in enumerate(history_in, 1):
                if (
                    not isinstance(hrec, dict)
                    or set(hrec) != FIELDS
                    or hrec.get("id") != rid
                    or hrec.get("type") != rec["type"]
                    or hrec.get("visibility") != "shared"
                    or hrec.get("status") != "reviewed"
                ):
                    raise SharedKnowledgeUpdateError(f"Invalid prior revision {idx} in history for '{rid}'.")
                try:
                    assert_sanitized_public_payload(hrec, context=f"shared-record:{rid}@r{idx}")
                except PresetValidationError as exc:
                    raise SharedKnowledgeUpdateError(str(exc)) from exc
                clean_history.append(deepcopy(hrec))
        elif target_rev > 1:
            raise SharedKnowledgeUpdateError(
                f"Record '{rid}' with target_revision={target_rev} requires prior shared revision history for clean workspace provisioning."
            )

        seen_ids.add(rid)
        if rec["type"] == "source":
            shared_source_ids.add(rid)
        item_out = {"target_revision": target_rev, "record": deepcopy(rec)}
        if clean_history:
            item_out["history"] = clean_history
        normalized_items.append(item_out)

    missing_pins = sorted(set(GUIDANCE) - seen_ids)
    if missing_pins:
        raise SharedKnowledgeUpdateError("Shared release missing GUIDANCE pins: " + ", ".join(missing_pins))

    for item in normalized_items:
        rec = item["record"]
        for sid in rec["source_ids"]:
            if sid not in shared_source_ids:
                raise SharedKnowledgeUpdateError(
                    f"Shared record '{rec['id']}' cites missing or non-shared source '{sid}'."
                )

    normalized_items.sort(key=lambda x: (x["record"]["type"] != "source", x["record"]["id"]))

    core = {
        "schema": SHARED_RELEASE_SCHEMA,
        "release_version": rver,
        "seed_id": seed_id,
        "records": normalized_items,
        "preset_catalog": validated_catalog,
    }
    digest = sha(core)
    if "release_sha256" in release and release["release_sha256"] != digest:
        raise SharedKnowledgeUpdateError("Shared release checksum mismatch.")

    if digest not in _VERIFIED_RELEASE_DIGESTS:
        # Ephemeral Store + Studio verification guarantees valid revision chains, GUIDANCE pins, and playbook routing.
        empty_bundle = {
            "format": "triple7-workspace/2",
            "records": [],
            "inbox": {},
            "documents": {},
            "journal": {},
            "songs": {"runs": [], "candidates": [], "events": []},
        }
        try:
            with materialize(empty_bundle) as (root, store, _):
                for item in normalized_items:
                    chain = [*(item.get("history") or ()), item["record"]]
                    for expected_rev, step_rec in enumerate(chain):
                        prop = store.propose(
                            step_rec,
                            expected_rev,
                            "songwriterengine-release-check",
                            f"Validate {seed_id} rev {expected_rev + 1}",
                        )
                        store.promote(
                            prop["proposal_id"],
                            "songwriterengine-maintainer",
                            f"Validated shared release {rver}",
                        )
                pins = knowledge_pins(root)
                if len(pins) != len(GUIDANCE):
                    raise SharedKnowledgeUpdateError("Incomplete GUIDANCE pin coverage.")
                for probe in (
                    "duet chorus and verse lyrics at 120 BPM on Suno v6.1",
                    "30-second heavy deathcore breakdown instrumental only at 160 BPM on v6.1",
                    "Atlanta Southern trap rap verse and hook at 140 BPM on Suno v6.1",
                ):
                    pkt = retrieve(store, probe, "pre_draft")
                    if pkt.get("policy") != CARD_POLICY or not pkt.get("records"):
                        raise SharedKnowledgeUpdateError(f"Playbook routing check failed for probe: {probe}")
                if store.pending() != []:
                    raise SharedKnowledgeUpdateError("Unpromoted proposals remained after release validation.")
        except SharedKnowledgeUpdateError:
            raise
        except Exception as exc:
            raise SharedKnowledgeUpdateError(f"Shared release failed Store verification: {exc}") from exc
        if len(_VERIFIED_RELEASE_DIGESTS) >= 128:
            _VERIFIED_RELEASE_DIGESTS.clear()
        _VERIFIED_RELEASE_DIGESTS.add(digest)

    return {**deepcopy(core), "release_sha256": digest}


def release_already_satisfied(bundle, validated_release):
    """Fast check returning True when `bundle` already has every target revision in `validated_release`."""
    if not isinstance(bundle, dict) or not isinstance(bundle.get("records"), list):
        return False
    by_id = {}
    for r in bundle["records"]:
        rid = r.get("id")
        rev = r.get("revision", 0)
        if rid not in by_id or rev > by_id[rid]["revision"]:
            by_id[rid] = r
    if len(by_id) != len(validated_release["records"]):
        return False
    for item in validated_release["records"]:
        rid = item["record"]["id"]
        cur = by_id.get(rid)
        if cur is None or cur.get("revision") != item["target_revision"]:
            return False
        if core_fields(cur) != item["record"]:
            return False
    return True


def apply_shared_release_to_bundle(bundle, release, *, current_preset_catalog=None):
    """Additively upgrade a customer workspace bundle to a validated shared release.

    Preserves 100% of existing `songs` (`runs`, `candidates`, `events`) and all
    prior immutable record revisions. Rejects stale/downgraded versions, content
    conflicts, private records, or invalid catalog entries fail-closed without
    mutating the input `bundle`.
    """
    validated_release = validate_shared_release(release)
    if current_preset_catalog is not None:
        try:
            apply_preset_catalog_update(current_preset_catalog, validated_release["preset_catalog"])
        except (PresetValidationError, PresetUpdateError) as exc:
            raise StaleSharedUpdateError(str(exc)) from exc

    before = bounded_bundle(deepcopy(bundle))
    before_sha = sha(before)
    if any(r.get("visibility") != "shared" or r.get("status") != "reviewed" for r in before["records"]):
        raise SharedKnowledgeUpdateError("Target customer bundle contains non-shared or unreviewed records.")
    if before.get("journal") not in (None, {}) or before.get("documents") != {}:
        raise SharedKnowledgeUpdateError("Target customer bundle contains unexpected journal or documents state.")

    audit_before = audit_bundle_integrity(before, label="customer_workspace", check_guidance_pins=True)
    if audit_before["failures"] or audit_before["pending_proposals"] or audit_before["rejected_proposals"]:
        raise SharedKnowledgeUpdateError("Target customer bundle failed integrity or clean-inbox audit before update.")

    groups = audit_before["groups"]
    release_by_id = {item["record"]["id"]: item for item in validated_release["records"]}

    # Never drop or orphan a shared record already present in the customer workspace.
    dropped = sorted(set(groups) - set(release_by_id))
    if dropped:
        raise StaleSharedUpdateError(
            "Incoming shared release omits records already present in workspace: " + ", ".join(dropped)
        )

    plan_steps = []
    for item in validated_release["records"]:
        rid = item["record"]["id"]
        target_rev = item["target_revision"]
        chain = [*(item.get("history") or ()), item["record"]]
        existing_chain = groups.get(rid, [])
        cur_rev = len(existing_chain)

        if target_rev < cur_rev:
            raise StaleSharedUpdateError(
                f"Stale shared method '{rid}': incoming revision {target_rev} < workspace revision {cur_rev}."
            )
        for idx, existing_rec in enumerate(existing_chain):
            if core_fields(existing_rec) != chain[idx]:
                raise ConflictingSharedUpdateError(
                    f"Shared method '{rid}' revision {idx + 1} conflicts with existing workspace record."
                )
        for next_idx in range(cur_rev, target_rev):
            plan_steps.append(
                {
                    "id": rid,
                    "type": item["record"]["type"],
                    "expected_revision": next_idx,
                    "new_revision": next_idx + 1,
                    "record": deepcopy(chain[next_idx]),
                }
            )

    if not plan_steps:
        return {
            "status": "already_current",
            "release_version": validated_release["release_version"],
            "seed_id": validated_release["seed_id"],
            "applied": [],
            "songs_preserved": len(before["songs"]["runs"]),
            "before_sha256": before_sha,
            "after_sha256": before_sha,
            "bundle": before,
        }

    plan_steps.sort(key=lambda s: (s["type"] != "source", s["id"], s["new_revision"]))

    applied = []
    with materialize(before, verify_runs=True) as (root, store, studio):
        for step in plan_steps:
            prop = store.propose(
                step["record"],
                step["expected_revision"],
                "songwriterengine-shared-update",
                f"Shared release {validated_release['release_version']} ({validated_release['seed_id']})",
            )
            promoted = store.promote(
                prop["proposal_id"],
                "songwriterengine-maintainer",
                f"Approved sanitized shared method update r{validated_release['release_version']}",
            )
            applied.append({"id": promoted["id"], "revision": promoted["revision"]})

        pins = knowledge_pins(root)
        if len(pins) != len(GUIDANCE):
            raise SharedKnowledgeUpdateError("GUIDANCE pins incomplete after shared method update.")
        # Verify every existing customer song still loads cleanly with intact working copy & candidates.
        for run_row in before["songs"]["runs"]:
            loaded_run = studio.get_run(run_row["id"])
            if loaded_run["run_id"] != run_row["id"]:
                raise SharedKnowledgeUpdateError("Song run verification failed after shared update.")

        after = export_workspace(
            root,
            studio.db,
            include_journal=before["format"] != "triple7-workspace/1",
            format_version=before["format"],
        )
        after = bounded_bundle(after)

    # Hard preservation & cleanliness checks before accepting `after`.
    if after["songs"] != before["songs"]:
        raise SharedKnowledgeUpdateError("Customer songs were altered during shared knowledge update.")
    if after.get("journal", {}) != {} or after["documents"] != {}:
        raise SharedKnowledgeUpdateError("Cleanliness invariant failed on updated customer bundle.")
    if any(r.get("visibility") != "shared" or r.get("status") != "reviewed" for r in after["records"]):
        raise SharedKnowledgeUpdateError("Non-shared or unreviewed record detected after update.")
    if any(after["inbox"].get(k) != v for k, v in before["inbox"].items()):
        raise SharedKnowledgeUpdateError("Existing inbox provenance mutated during shared update.")

    before_revs = {(r["id"], r["revision"]): r for r in before["records"]}
    after_revs = {(r["id"], r["revision"]): r for r in after["records"]}
    if any(after_revs.get(k) != v for k, v in before_revs.items()):
        raise SharedKnowledgeUpdateError("Existing record revision history mutated during shared update.")
    if len(after_revs) != len(before_revs) + len(applied):
        raise SharedKnowledgeUpdateError("Unexpected record count after shared update.")

    audit_after = audit_bundle_integrity(after, label="updated_customer_workspace", check_guidance_pins=True)
    if audit_after["failures"] or audit_after["pending_proposals"] or audit_after["rejected_proposals"]:
        raise SharedKnowledgeUpdateError("Updated customer bundle failed integrity audit.")
    if sha(bundle) != before_sha:
        raise RuntimeError("Input bundle was unexpectedly mutated.")

    return {
        "status": "updated",
        "release_version": validated_release["release_version"],
        "seed_id": validated_release["seed_id"],
        "applied": applied,
        "songs_preserved": len(after["songs"]["runs"]),
        "before_sha256": before_sha,
        "after_sha256": sha(after),
        "bundle": after,
    }
