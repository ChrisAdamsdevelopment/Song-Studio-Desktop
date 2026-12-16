"""Offline additive replay rehearsal. Never writes to a hosted Workspace.

Original source/target bundles must be retained as evidence. A rehearsal
is not owner approval, a production import, or an executable live migration.
"""
from copy import deepcopy
from music_kb import FIELDS, encode
from song_studio import sha
from song_studio_reconcile import audit_bundle_integrity, core_fields, record_sha256
from song_studio_host_store import materialize, export_workspace

def plan_replay(source, target, *, check_guidance_pins=True):
    a = audit_bundle_integrity(source, label="source", check_guidance_pins=check_guidance_pins)
    b = audit_bundle_integrity(target, label="target", check_guidance_pins=check_guidance_pins)
    blockers = list(a["failures"]) + list(b["failures"])
    pending = {p["record"]["id"] for p in b["pending_proposals"].values()}
    actions, preserved, envelope = [], [], []
    for rid in sorted(set(a["groups"]) | set(b["groups"])):
        src, dst = a["groups"].get(rid, []), b["groups"].get(rid, [])
        if any(core_fields(x) != core_fields(y) for x, y in zip(src, dst)):
            blockers.append({"id":rid,"category":"content_conflict"})
            continue
        if any(encode(x) != encode(y) for x, y in zip(src, dst)):
            envelope.append(rid)
        if len(src) <= len(dst):
            preserved.append(rid)
            continue
        if rid in pending:
            blockers.append({"id":rid,"category":"target_pending_review_required"})
            continue
        for r in src[len(dst):]:
            if r["visibility"] != "local" or r["type"] not in ("source","knowledge") or r["status"] != "reviewed":
                blockers.append({"id":rid,"category":"outside_private_reviewed_replay_scope"})
                break
            actions.append({"id":rid,"source_revision":r["revision"],
                            "source_record_sha256":record_sha256(r),
                            "expected_target_revision":r["revision"]-1,
                            "original_source_revisions":deepcopy(r["source_revisions"]),
                            "record":{k:deepcopy(r[k]) for k in FIELDS}})
    # Sources first; within each record preserve revision order. Supersedes
    # and source prerequisites are checked by Store.validate at rehearsal.
    actions.sort(key=lambda x:(x["record"]["type"]!="source",x["id"],x["source_revision"]))
    return {"schema":"songwriterengine-replay-plan/1","mode":"offline_only",
            "source_sha256":sha(source),"target_sha256":sha(target),
            "actions":actions,"preserved_target_records":preserved,
            "envelope_divergences":envelope,"blockers":blockers,
            "target_pending_proposals":sorted(b["pending_proposals"]),
            "source_pending_proposals_not_merged":sorted(a["pending_proposals"]),
            "scope":"knowledge only; target songs, documents, journals and inbox unchanged"}

def rehearse(source, target, plan, *, check_guidance_pins=True):
    """Recompute the plan and apply it only to an ephemeral target copy."""
    if plan != plan_replay(source,target,check_guidance_pins=check_guidance_pins):
        raise ValueError("Plan or input changed")
    if plan["blockers"]:
        raise ValueError("Unresolved replay blockers")
    source_hash,target_hash=sha(source),sha(target)
    receipts=[]
    with materialize(target, verify_runs=True) as (root,store,studio):
        for item in plan["actions"]:
            p=store.propose(item["record"],item["expected_target_revision"],
                            "offline replay rehearsal",item["source_record_sha256"])
            receipt=store.promote(p["proposal_id"],"offline rehearsal only",
                                  "Disposable copy; not production approval")
            saved=store.get(item["id"],receipt["revision"])
            if core_fields(saved)!=item["record"]:
                raise ValueError("Replay readback mismatch")
            receipts.append({"id":item["id"],"source_revision":item["source_revision"],
                             "source_record_sha256":item["source_record_sha256"],
                             "rehearsed_revision":receipt["revision"],
                             "rehearsed_record_sha256":record_sha256(saved),
                             "proposal_id":receipt["proposal_id"],
                             "source_revisions":saved["source_revisions"],
                             "original_source_revisions":item["original_source_revisions"]})
        after=export_workspace(root,studio.db,include_journal=target["format"]!="triple7-workspace/1",
                               format_version=target["format"])
    for key in ("songs","documents","journal","journal_artifacts"):
        if target.get(key)!=after.get(key):
            raise ValueError("Non-knowledge workspace changed: "+key)
    before={(r["id"],r["revision"]):r for r in target["records"]}
    result={(r["id"],r["revision"]):r for r in after["records"]}
    if any(result.get(k)!=v for k,v in before.items()) or any(after["inbox"].get(k)!=v for k,v in target["inbox"].items()):
        raise ValueError("Target history changed")
    if len(result)!=len(before)+len(receipts):
        raise ValueError("Unexpected record count")
    audit=audit_bundle_integrity(after,label="rehearsal",check_guidance_pins=check_guidance_pins)
    if audit["failures"]:
        raise ValueError("Rehearsed integrity failure")
    if sha(source)!=source_hash or sha(target)!=target_hash:
        raise RuntimeError("Input mutated")
    drift=[r["id"] for r in receipts if r["source_revisions"]!=r["original_source_revisions"]]
    return {"mode":"rehearsal_only","target_sha256":target_hash,
            "source_pin_review_required":drift,
            "rehearsed_sha256":sha(after),"receipts":receipts,
            "target_revisions_preserved":len(before),
            "target_inbox_preserved":len(target["inbox"]),
            "target_runs_preserved":len(target["songs"]["runs"]),
            "production_mutated":False}
