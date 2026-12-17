"""Owner-only append-only research synchronization, distinct from restore.

The prepared bundle is data, not executable instructions. Compare-and-swap
preserves the entire existing hosted history and all song tables.
"""
import json,re
from song_studio import sha
from song_studio_host_store import bounded_bundle,materialize,export_workspace,Workspace
from song_studio_reconcile import audit_bundle_integrity,core_fields

PREFIX="research-sync/"
SCHEMA="songwriterengine-additive-sync/1"

def validate_sync(before,package,*,check_guidance_pins=True):
    if not isinstance(package,dict) or set(package)!={"format","expected_target_sha256","merged"} or package["format"]!=SCHEMA:
        raise ValueError("Invalid private research sync package")
    expected=package["expected_target_sha256"]
    if not isinstance(expected,str) or not re.fullmatch(r"[0-9a-f]{64}",expected) or sha(before)!=expected:
        raise ValueError("Hosted workspace changed. Prepare a fresh additive update.")
    after=bounded_bundle(package["merged"])
    if before["format"]!=after["format"] or any(before.get(k)!=after.get(k) for k in ("songs","documents","journal_artifacts")):
        raise ValueError("Private sync cannot alter songs, documents or artifacts")
    prior={(r["id"],r["revision"]):r for r in before["records"]}
    result={(r["id"],r["revision"]):r for r in after["records"]}
    if len(result)!=len(after["records"]) or any(result.get(k)!=v for k,v in prior.items()):
        raise ValueError("Existing immutable revision changed")
    for name in ("inbox","journal"):
        if any(after.get(name,{}).get(k)!=v for k,v in before.get(name,{}).items()):
            raise ValueError("Existing "+name+" changed")
    new_journal=set(after.get("journal",{}))-set(before.get("journal",{}))
    if any(not n.startswith(PREFIX) for n in new_journal):
        raise ValueError("Research archive path not permitted")
    new_records=[r for k,r in result.items() if k not in prior]
    if not new_records:
        raise ValueError("No reviewed research revisions to synchronize")
    for r in new_records:
        if r["visibility"]!="local" or r["status"]!="reviewed" or r["type"] not in ("source","knowledge"):
            raise ValueError("Only private reviewed research revisions can be added")
    # Require exact matching original reviewed content and pinned revision numbers
    # from a preserved provenance archive, not simply a client assertion.
    archives=[n for n in new_journal if n.endswith("/local-record-provenance.json")]
    if len(archives)!=1:raise ValueError("Original local provenance required")
    provenance=json.loads(after["journal"][archives[0]])
    original={(r["id"],r["revision"]):r for r in provenance["records"]}
    for r in new_records:
        old=original.get((r["id"],r["revision"]))
        if old is None or core_fields(old)!=core_fields(r) or old["source_revisions"]!=r["source_revisions"]:
            raise ValueError("Reviewed source content or pin mismatch")
    audit=audit_bundle_integrity(after,label="owner-private-sync",check_guidance_pins=check_guidance_pins)
    if audit["failures"]:raise ValueError("Research integrity validation failed")
    return {"added_revisions":len(new_records),"records":len(audit["current"]),"songs_preserved":len(after["songs"]["runs"]),"archived_files":len(new_journal),"sha256":sha(after)}

def synchronize(ws,package):
    if not isinstance(ws,Workspace):raise ValueError("Hosted owner workspace required")
    before=ws.export_bundle()
    receipt=validate_sync(before,package)
    after=package["merged"]
    # Validate complete immutable bundle and actual song history before taking
    # the write lock. Never install a snapshot whose round trip changes data.
    with materialize(after,verify_runs=True) as (root,store,studio):
        rebuilt=export_workspace(root,studio.db,include_journal=after["format"]!="triple7-workspace/1",format_version=after["format"])
        if sha(rebuilt)!=receipt["sha256"]:raise ValueError("Private sync round trip mismatch")
    with ws.transaction() as c:
        live=ws._load(c)
        if sha(live)!=package["expected_target_sha256"]:raise ValueError("Hosted workspace changed during verification")
        ws._save(c,after)
        if sha(ws._load(c))!=receipt["sha256"]:raise RuntimeError("Synchronization readback mismatch")
    return {**receipt,"status":"synchronized"}
