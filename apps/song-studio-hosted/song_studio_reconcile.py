"""Non-destructive dry-run knowledge and workspace reconciliation for Songwriter Engine.

Compares two workspace snapshots (or read-only local exports / recovery archives)
without mutating either store or overwriting any populated workspace.
"""
import argparse,json,re,sys
from pathlib import Path
from music_kb import ROOT,KINDS,STATUS,EVIDENCE,FIELDS,PENDING,valid_id,nonempty,encode,digest
from song_studio import GUIDANCE,sha
from song_studio_host_store import TABLES,bounded_bundle,export_workspace,verify_recovery_archive

RECONCILE_SCHEMA="songwriter-engine-reconcile-dry-run/1"
RECORD_META_FIELDS=frozenset(("schema_version","revision","previous_hash","created_at","updated_at","author_or_agent","proposal_id","proposal_reason","reviewer","review_reason","source_revisions"))

# Verified inventory from 2026-12-03 and 2026-12-13 hosted logs requiring preservation before cloud merge.
KNOWN_HOSTED_ONLY_RECORDS=(
 "shared-triple7-remaster-cover-refinement",
 "shared-triple7-extreme-metal-lyric-refinement",
)
KNOWN_HOSTED_ONLY_PROPOSALS={
 "0e8c18035fad498fa5adfbed373d5a14":"src-triple7-native-mcp-repair-20261203",
 "e662a800d07b4678a8e1299155238aa7":"src-triple7-all-i-see-is-red-refinement-20261201",
 "f73d303716cd46eb969a70f394a85c82":"founder-shared-online-instruction-proposal-20261203",
 "73ad60ea89f34a8584999e876f8202fa":"src-triple7-pro-baseline-20261213",
}

def core_fields(record):
    return {k:record[k] for k in FIELDS if k in record}

def core_sha256(record):
    return digest(encode(core_fields(record)))

def record_sha256(record):
    return digest(encode(record))

def _validate_core_record_shape(r):
    errors=[]
    if not isinstance(r,dict):return ["record is not an object"]
    missing=FIELDS-set(r)
    if missing:errors.append("missing required fields: "+", ".join(sorted(missing)));return errors
    extra=set(r)-(FIELDS|RECORD_META_FIELDS)
    if extra:errors.append("unexpected fields: "+", ".join(sorted(extra)))
    if not valid_id(r["id"]) or r["type"] not in KINDS:
        errors.append("invalid record id or type")
    for k in ("title","content","platform","model_version","confidence_rationale","rights"):
        if not nonempty(r[k]):errors.append("empty required string: "+k)
    if isinstance(r["title"],str) and len(r["title"])>200:errors.append("title exceeds 200 chars")
    if isinstance(r["content"],str) and len(r["content"])>50000:errors.append("content exceeds 50000 chars")
    if r["status"] not in STATUS or r["evidence_type"] not in EVIDENCE or r["visibility"] not in ("shared","local"):
        errors.append("invalid status/evidence_type/visibility classification")
    for k in ("source_ids","tags","supersedes"):
        if not isinstance(r[k],list) or any(not nonempty(x) for x in r[k]) or len(set(r[k]))!=len(r[k]):
            errors.append("invalid list field: "+k)
    if not isinstance(r["details"],dict):
        errors.append("details must be an object")
    else:
        if r["type"]=="source":
            if r["source_ids"]:errors.append("source record cannot cite source_ids")
            for k in ("creator","locator","accessed_at"):
                if not nonempty(r["details"].get(k)):errors.append("source details missing "+k)
        elif r["evidence_type"] in ("primary","firsthand") and not r["source_ids"]:
            errors.append("primary/firsthand record requires source_ids")
        if r["type"]=="experiment":
            for k in ("hypothesis","controls","prompt","settings","repetitions","rubric","observations","limitations"):
                if k not in r["details"]:errors.append("experiment details missing "+k)
            if "repetitions" in r["details"] and (type(r["details"]["repetitions"]) is not int or r["details"]["repetitions"]<1):
                errors.append("experiment repetitions must be positive int")
    return errors

def audit_bundle_integrity(bundle,*,label="workspace",check_guidance_pins=True):
    failures=[]
    warnings=[]
    def fail(category,item_id,detail):
        failures.append({"side":label,"category":category,"id":item_id,"detail":detail})
    try:
        bounded_bundle(bundle)
    except ValueError as exc:
        fail("bundle_schema","<bundle>",str(exc))
        if not isinstance(bundle,dict):
            return {"failures":failures,"source_warnings":warnings,"groups":{},"current":{},"promoted_proposals":set(),"rejected_proposals":set(),"pending_proposals":{}}

    groups={}
    seen_keys=set()
    for idx,r in enumerate(bundle.get("records",[])):
        if not isinstance(r,dict):
            fail("record_schema",f"records[{idx}]","record entry is not an object");continue
        rid=r.get("id");rev=r.get("revision")
        if not valid_id(rid) or type(rev) is not int or rev<1:
            fail("record_identity",str(rid or f"records[{idx}]"),f"invalid id or revision: {rev!r}");continue
        key=(rid,rev)
        if key in seen_keys:
            fail("duplicate_revision",rid,f"duplicate revision {rev}");continue
        seen_keys.add(key)
        for err in _validate_core_record_shape(r):
            fail("record_schema",f"{rid}@r{rev}",err)
        if not PENDING.fullmatch(str(r.get("proposal_id",""))):
            fail("record_provenance",f"{rid}@r{rev}","missing or invalid 32-hex proposal_id")
        if not isinstance(r.get("source_revisions"),dict):
            fail("record_provenance",f"{rid}@r{rev}","missing source_revisions map")
        groups.setdefault(rid,[]).append(r)

    for rid,rs in sorted(groups.items()):
        rs.sort(key=lambda x:x["revision"])
        base_type=rs[0].get("type");base_vis=rs[0].get("visibility")
        for i,r in enumerate(rs):
            expected_rev=i+1
            if r["revision"]!=expected_rev:
                fail("revision_gap",rid,f"expected contiguous revision {expected_rev}, found {r['revision']}")
            expected_prev=record_sha256(rs[i-1]) if i>0 else None
            if r.get("previous_hash")!=expected_prev:
                fail("broken_hash_chain",f"{rid}@r{r['revision']}","previous_hash does not match prior revision digest")
            if r.get("type")!=base_type or r.get("visibility")!=base_vis:
                fail("immutable_field_mutated",f"{rid}@r{r['revision']}","type or visibility changed across revisions")

    current={rid:rs[-1] for rid,rs in groups.items()}
    for rid,r in sorted(current.items()):
        srevs=r.get("source_revisions") if isinstance(r.get("source_revisions"),dict) else {}
        for sid in r.get("source_ids",[]) if isinstance(r.get("source_ids"),list) else []:
            src=current.get(sid)
            if not src:
                fail("missing_source_dependency",rid,f"cited source '{sid}' does not exist")
                continue
            if src.get("type")!="source":
                fail("invalid_source_type",rid,f"cited '{sid}' has type '{src.get('type')}', expected 'source'")
            if src.get("status")!="reviewed":
                fail("unreviewed_source_dependency",rid,f"cited source '{sid}' has status '{src.get('status')}'")
            if r.get("visibility")=="shared" and src.get("visibility")!="shared":
                fail("shared_visibility_leak",rid,f"shared record cites local-only source '{sid}'")
            pinned_rev=srevs.get(sid)
            src_revs={x["revision"] for x in groups.get(sid,[])}
            if pinned_rev is not None and pinned_rev not in src_revs:
                fail("nonexistent_source_revision",rid,f"source_revisions['{sid}']={pinned_rev} not in history")
            elif pinned_rev!=src["revision"]:
                warnings.append({"side":label,"id":rid,"source_id":sid,"pinned_revision":pinned_rev,"current_source_revision":src["revision"]})
        for sid in r.get("supersedes",[]) if isinstance(r.get("supersedes"),list) else []:
            sup=current.get(sid)
            if not sup or sid==rid or sup.get("type")!=r.get("type"):
                fail("invalid_supersedes",rid,f"invalid supersedes target '{sid}'")
            elif r.get("visibility")=="shared" and sup.get("visibility")!="shared":
                fail("shared_visibility_leak",rid,f"shared record supersedes local-only '{sid}'")

    if check_guidance_pins and current:
        for gid in GUIDANCE:
            gr=current.get(gid)
            if not gr:
                fail("missing_guidance_pin",gid,"required runtime GUIDANCE record absent")
            elif gr.get("status")!="reviewed":
                fail("unreviewed_guidance_pin",gid,f"required runtime GUIDANCE record has status '{gr.get('status')}'")

    promoted_pids={r.get("proposal_id") for rs in groups.values() for r in rs if isinstance(r.get("proposal_id"),str)}
    inbox=bundle.get("inbox",{}) if isinstance(bundle.get("inbox"),dict) else {}
    json_props={}
    rejected_pids=set()
    for name,doc in sorted(inbox.items()):
        m=re.fullmatch(r"([0-9a-f]{32})\.(json|rejected)",str(name))
        if not m or not isinstance(doc,dict) or doc.get("proposal_id")!=m[1]:
            fail("inbox_schema",str(name),"invalid inbox filename or mismatched proposal_id");continue
        pid,kind=m[1],m[2]
        if kind=="json":
            rec=doc.get("record")
            if type(doc.get("expected_revision")) is not int or doc.get("expected_revision")<0 or not nonempty(doc.get("actor")) or not nonempty(doc.get("reason")):
                fail("inbox_schema",name,"missing expected_revision, actor, or reason")
            for err in _validate_core_record_shape(rec):
                fail("inbox_record_schema",name,err)
            json_props[pid]=doc
        else:
            if not nonempty(doc.get("reviewer")) or not nonempty(doc.get("reason")):
                fail("inbox_schema",name,"rejection marker missing reviewer or reason")
            rejected_pids.add(pid)
    for pid in sorted(rejected_pids):
        if pid not in json_props:
            fail("orphan_rejection",pid,"rejection marker has no matching proposal .json")
        if pid in promoted_pids:
            fail("promoted_and_rejected",pid,"proposal_id is both promoted in revisions and marked .rejected")

    pending_props={pid:doc for pid,doc in sorted(json_props.items()) if pid not in promoted_pids and pid not in rejected_pids}

    songs=bundle.get("songs",{}) if isinstance(bundle.get("songs"),dict) else {}
    run_ids=set()
    for row in songs.get("runs",[]) if isinstance(songs.get("runs"),list) else []:
        if not isinstance(row,dict) or set(row)!=set(TABLES["runs"]):
            fail("song_table_schema","runs","invalid runs row shape");continue
        rid=row["id"]
        if rid in run_ids:fail("duplicate_song_run",rid,"duplicate run id")
        run_ids.add(rid)
        try:
            manifest_obj=json.loads(row["manifest"])
            pins_obj=json.loads(row["pins"])
            if sha(manifest_obj)!=row["manifest_hash"]:
                fail("song_hash_mismatch",rid,"manifest_hash does not match manifest JSON")
            if sha(pins_obj)!=row["pins_hash"]:
                fail("song_hash_mismatch",rid,"pins_hash does not match pins JSON")
        except (ValueError,TypeError):
            fail("song_json_corrupt",rid,"corrupt manifest or pins JSON")
    cand_ids=set()
    for row in songs.get("candidates",[]) if isinstance(songs.get("candidates"),list) else []:
        if not isinstance(row,dict) or set(row)!=set(TABLES["candidates"]):
            fail("song_table_schema","candidates","invalid candidates row shape");continue
        cid=row["id"]
        if cid in cand_ids:fail("duplicate_song_candidate",cid,"duplicate candidate id")
        cand_ids.add(cid)
        if row["run_id"] not in run_ids:
            fail("song_foreign_key",cid,f"candidate references missing run_id '{row['run_id']}'")
        try:
            pkg_obj=json.loads(row["package"])
            json.loads(row["validation"])
            if sha(pkg_obj)!=row["package_hash"]:
                fail("song_hash_mismatch",cid,"package_hash does not match package JSON")
        except (ValueError,TypeError):
            fail("song_json_corrupt",cid,"corrupt candidate package or validation JSON")
    seen_seq=set()
    for row in songs.get("events",[]) if isinstance(songs.get("events"),list) else []:
        if not isinstance(row,dict) or set(row)!=set(TABLES["events"]):
            fail("song_table_schema","events","invalid events row shape");continue
        seq=row["seq"]
        if type(seq) is not int or seq<1 or seq in seen_seq:
            fail("duplicate_or_invalid_event_seq",str(seq),"invalid or duplicate event seq")
        seen_seq.add(seq)
        if row["run_id"] not in run_ids:
            fail("song_foreign_key",f"event:{seq}",f"event references missing run_id '{row['run_id']}'")
        try:
            json.loads(row["data"])
        except (ValueError,TypeError):
            fail("song_json_corrupt",f"event:{seq}","corrupt event data JSON")

    return {
        "failures":failures,
        "source_warnings":warnings,
        "groups":groups,
        "current":current,
        "promoted_proposals":promoted_pids,
        "rejected_proposals":rejected_pids,
        "pending_proposals":pending_props,
    }

def _summarize_record(r):
    return {
        "id":r["id"],
        "type":r["type"],
        "visibility":r["visibility"],
        "status":r["status"],
        "revision":r["revision"],
        "source_ids":list(r["source_ids"]),
        "fields_sha256":core_sha256(r),
        "record_sha256":record_sha256(r),
    }

def _classify_pending_against_side(pid,pdoc,other_groups,other_inbox):
    rec=pdoc["record"]
    rid=rec["id"]
    exp=pdoc["expected_revision"]
    p_core_sha=core_sha256(rec)
    other_rs=other_groups.get(rid,[])
    target_rev_num=exp+1
    matching_rev=next((r for r in other_rs if r["revision"]==target_rev_num),None)
    if f"{pid}.rejected" in other_inbox:
        disposition="rejected_in_other_store"
    elif matching_rev is not None:
        if core_sha256(matching_rev)==p_core_sha:
            disposition="already_promoted_equivalent"
        else:
            disposition="already_promoted_conflicting"
    else:
        other_cur_rev=other_rs[-1]["revision"] if other_rs else 0
        disposition="ready_to_review" if other_cur_rev==exp else "stale_expected_revision"
    return {
        "proposal_id":pid,
        "record_id":rid,
        "type":rec["type"],
        "visibility":rec["visibility"],
        "expected_revision":exp,
        "actor":pdoc["actor"],
        "fields_sha256":p_core_sha,
        "other_current_revision":other_rs[-1]["revision"] if other_rs else 0,
        "disposition":disposition,
        "preserve_inbox_audit":True,
    }

def _reconcile_songs(src_songs,tgt_songs):
    src_runs={r["id"]:r for r in src_songs.get("runs",[])}
    tgt_runs={r["id"]:r for r in tgt_songs.get("runs",[])}
    src_cands={}
    for c in src_songs.get("candidates",[]):src_cands.setdefault(c["run_id"],[]).append(c)
    tgt_cands={}
    for c in tgt_songs.get("candidates",[]):tgt_cands.setdefault(c["run_id"],[]).append(c)
    src_ev={}
    for e in src_songs.get("events",[]):src_ev.setdefault(e["run_id"],[]).append(e)
    tgt_ev={}
    for e in tgt_songs.get("events",[]):tgt_ev.setdefault(e["run_id"],[]).append(e)

    def event_kinds(events):
        counts={}
        for e in events:counts[e["kind"]]=counts.get(e["kind"],0)+1
        return counts

    only_source=[];only_target=[];identical=[];divergent=[]
    for rid in sorted(set(src_runs)|set(tgt_runs)):
        if rid not in tgt_runs:
            only_source.append({"run_id":rid,"candidates":len(src_cands.get(rid,[])),"events":len(src_ev.get(rid,[])),"event_kinds":event_kinds(src_ev.get(rid,[]))})
        elif rid not in src_runs:
            only_target.append({"run_id":rid,"candidates":len(tgt_cands.get(rid,[])),"events":len(tgt_ev.get(rid,[])),"event_kinds":event_kinds(tgt_ev.get(rid,[])),"must_preserve":True})
        else:
            s_tuple=(src_runs[rid],src_cands.get(rid,[]),src_ev.get(rid,[]))
            t_tuple=(tgt_runs[rid],tgt_cands.get(rid,[]),tgt_ev.get(rid,[]))
            if s_tuple==t_tuple:
                identical.append(rid)
            else:
                divergent.append({
                    "run_id":rid,
                    "manifest_matches":src_runs[rid]["manifest_hash"]==tgt_runs[rid]["manifest_hash"],
                    "pins_matches":src_runs[rid]["pins_hash"]==tgt_runs[rid]["pins_hash"],
                    "source_candidates":len(src_cands.get(rid,[])),
                    "target_candidates":len(tgt_cands.get(rid,[])),
                    "source_events":len(src_ev.get(rid,[])),
                    "target_events":len(tgt_ev.get(rid,[])),
                    "source_event_kinds":event_kinds(src_ev.get(rid,[])),
                    "target_event_kinds":event_kinds(tgt_ev.get(rid,[])),
                })
    return {
        "only_in_source_runs":only_source,
        "only_in_target_runs":only_target,
        "identical_runs":identical,
        "divergent_runs":divergent,
    }

def _reconcile_kv_hashes(src_map,tgt_map,hash_fn):
    only_src=[];only_tgt=[];same=[];conflict=[]
    for k in sorted(set(src_map)|set(tgt_map)):
        if k not in tgt_map:only_src.append(k)
        elif k not in src_map:only_tgt.append(k)
        elif hash_fn(src_map[k])==hash_fn(tgt_map[k]):same.append(k)
        else:conflict.append({"path":k,"source_sha256":hash_fn(src_map[k]),"target_sha256":hash_fn(tgt_map[k])})
    return {"only_in_source":only_src,"only_in_target":only_tgt,"identical_count":len(same),"conflicts":conflict}

def reconcile_bundles(
    source_bundle,
    target_bundle,
    *,
    source_label="local",
    target_label="hosted",
    check_guidance_pins=True,
    check_known_hosted_watchlist=False,
):
    src_initial_sha=sha(source_bundle) if isinstance(source_bundle,(dict,list)) else None
    tgt_initial_sha=sha(target_bundle) if isinstance(target_bundle,(dict,list)) else None

    src_audit=audit_bundle_integrity(source_bundle,label=source_label,check_guidance_pins=check_guidance_pins)
    tgt_audit=audit_bundle_integrity(target_bundle,label=target_label,check_guidance_pins=check_guidance_pins)
    integrity_failures=src_audit["failures"]+tgt_audit["failures"]

    src_groups=src_audit["groups"];tgt_groups=tgt_audit["groups"]
    only_in_source=[];only_in_target=[];identical_records=[]
    ahead_in_source=[];ahead_in_target=[]
    conflicting_revisions=[];divergent_histories=[]

    for rid in sorted(set(src_groups)|set(tgt_groups)):
        if rid not in tgt_groups:
            only_in_source.append(_summarize_record(src_groups[rid][-1]))
            continue
        if rid not in src_groups:
            item=_summarize_record(tgt_groups[rid][-1])
            item["must_preserve"]=True
            only_in_target.append(item)
            continue

        s_rs=src_groups[rid];t_rs=tgt_groups[rid]
        ns,nt=len(s_rs),len(t_rs)
        overlap=min(ns,nt)
        first_byte_diff=None
        has_content_conflict=False
        for idx in range(overlap):
            sr,tr=s_rs[idx],t_rs[idx]
            rev_num=idx+1
            byte_eq=encode(sr)==encode(tr)
            core_eq=core_fields(sr)==core_fields(tr)
            if not byte_eq and first_byte_diff is None:
                first_byte_diff=rev_num
            if not core_eq:
                has_content_conflict=True
                diff_keys=sorted(k for k in FIELDS if sr.get(k)!=tr.get(k))
                conflicting_revisions.append({
                    "id":rid,
                    "revision":rev_num,
                    "differing_fields":diff_keys,
                    "source_fields_sha256":core_sha256(sr),
                    "target_fields_sha256":core_sha256(tr),
                    "source_record_sha256":record_sha256(sr),
                    "target_record_sha256":record_sha256(tr),
                })
        if first_byte_diff is None:
            if ns==nt:
                identical_records.append(rid)
            elif ns>nt:
                ahead_in_source.append({
                    "id":rid,
                    "type":s_rs[-1]["type"],
                    "target_revision":nt,
                    "source_revision":ns,
                    "missing_revisions_in_target":list(range(nt+1,ns+1)),
                    "latest_fields_sha256":core_sha256(s_rs[-1]),
                })
            else:
                ahead_in_target.append({
                    "id":rid,
                    "type":t_rs[-1]["type"],
                    "source_revision":ns,
                    "target_revision":nt,
                    "missing_revisions_in_source":list(range(ns+1,nt+1)),
                    "latest_fields_sha256":core_sha256(t_rs[-1]),
                    "must_preserve":True,
                })
        else:
            divergent_histories.append({
                "id":rid,
                "type":s_rs[-1]["type"],
                "kind":"branching_content_conflict" if has_content_conflict else "envelope_or_chain_divergence",
                "common_ancestor_revision":first_byte_diff-1,
                "first_divergent_revision":first_byte_diff,
                "source_max_revision":ns,
                "target_max_revision":nt,
                "same_latest_core_fields":core_fields(s_rs[-1])==core_fields(t_rs[-1]),
                "source_latest_fields_sha256":core_sha256(s_rs[-1]),
                "target_latest_fields_sha256":core_sha256(t_rs[-1]),
            })

    # Cross-side source dependency verification across the prospective union
    merged_latest={}
    for rid in set(src_groups)|set(tgt_groups):
        s_cur=src_audit["current"].get(rid)
        t_cur=tgt_audit["current"].get(rid)
        if s_cur and not t_cur:merged_latest[rid]=s_cur
        elif t_cur and not s_cur:merged_latest[rid]=t_cur
        else:merged_latest[rid]=s_cur if s_cur["revision"]>=t_cur["revision"] else t_cur

    cross_dependency_issues=[]
    for rid,r in sorted(merged_latest.items()):
        for sid in r.get("source_ids",[]) if isinstance(r.get("source_ids"),list) else []:
            for side_name,cur_map in ((source_label,src_audit["current"]),(target_label,tgt_audit["current"])):
                cand_src=cur_map.get(sid)
                if cand_src and cand_src.get("status")!="reviewed":
                    cross_dependency_issues.append({
                        "id":rid,
                        "source_id":sid,
                        "blocking_side":side_name,
                        "source_status":cand_src.get("status"),
                        "detail":f"record '{rid}' requires reviewed source '{sid}', but {side_name} marks '{sid}' as '{cand_src.get('status')}'",
                    })
            union_src=merged_latest.get(sid)
            if not union_src or union_src.get("type")!="source" or union_src.get("status")!="reviewed":
                cross_dependency_issues.append({
                    "id":rid,
                    "source_id":sid,
                    "blocking_side":"merged_union",
                    "source_status":union_src.get("status") if union_src else "missing",
                    "detail":f"merged union lacks reviewed source '{sid}' required by '{rid}'",
                })
            elif r.get("visibility")=="shared" and union_src.get("visibility")!="shared":
                cross_dependency_issues.append({
                    "id":rid,
                    "source_id":sid,
                    "blocking_side":"merged_union",
                    "source_status":"visibility_violation",
                    "detail":f"shared record '{rid}' cites local-only source '{sid}' in merged union",
                })

    # Pending proposals & inbox collisions
    src_inbox=source_bundle.get("inbox",{}) if isinstance(source_bundle,dict) and isinstance(source_bundle.get("inbox"),dict) else {}
    tgt_inbox=target_bundle.get("inbox",{}) if isinstance(target_bundle,dict) and isinstance(target_bundle.get("inbox"),dict) else {}
    inbox_conflicts=[]
    for name in sorted(set(src_inbox)&set(tgt_inbox)):
        if encode(src_inbox[name])!=encode(tgt_inbox[name]):
            inbox_conflicts.append({"entry":name,"reason":"inbox_payload_mismatch"})
    for pid in sorted((src_audit["promoted_proposals"]&tgt_audit["rejected_proposals"])|(tgt_audit["promoted_proposals"]&src_audit["rejected_proposals"])):
        inbox_conflicts.append({"entry":pid,"reason":"promoted_on_one_side_and_rejected_on_other"})

    target_pending_to_preserve=[
        _classify_pending_against_side(pid,doc,src_groups,src_inbox)
        for pid,doc in sorted(tgt_audit["pending_proposals"].items())
        if f"{pid}.json" not in src_inbox
    ]
    source_pending_only=[
        _classify_pending_against_side(pid,doc,tgt_groups,tgt_inbox)
        for pid,doc in sorted(src_audit["pending_proposals"].items())
        if f"{pid}.json" not in tgt_inbox
    ]

    songs_report=_reconcile_songs(
        source_bundle.get("songs",{}) if isinstance(source_bundle,dict) else {},
        target_bundle.get("songs",{}) if isinstance(target_bundle,dict) else {},
    )
    journal_report=_reconcile_kv_hashes(
        source_bundle.get("journal",{}) if isinstance(source_bundle,dict) else {},
        target_bundle.get("journal",{}) if isinstance(target_bundle,dict) else {},
        lambda text:digest(text.encode("utf-8")) if isinstance(text,str) else "",
    )
    artifacts_report=_reconcile_kv_hashes(
        source_bundle.get("journal_artifacts",{}) if isinstance(source_bundle,dict) else {},
        target_bundle.get("journal_artifacts",{}) if isinstance(target_bundle,dict) else {},
        lambda meta:f"{meta.get('bytes')}:{meta.get('sha256')}" if isinstance(meta,dict) else "",
    )

    watchlist_report=None
    if check_known_hosted_watchlist:
        watchlist_report={
            "hosted_only_shared_sources":{
                rid:{
                    "in_source":rid in src_groups,
                    "in_target":rid in tgt_groups,
                    "status":"present_in_target" if rid in tgt_groups else ("already_in_source" if rid in src_groups else "awaiting_authenticated_hosted_export"),
                }
                for rid in KNOWN_HOSTED_ONLY_RECORDS
            },
            "hosted_only_pending_proposals":{
                pid:{
                    "expected_record_id":expected_rid,
                    "in_source_inbox":f"{pid}.json" in src_inbox,
                    "in_target_inbox":f"{pid}.json" in tgt_inbox,
                    "record_promoted_in_source":expected_rid in src_groups,
                    "status":"present_in_target_inbox" if f"{pid}.json" in tgt_inbox else ("present_in_source_inbox" if f"{pid}.json" in src_inbox else "awaiting_authenticated_hosted_export"),
                }
                for pid,expected_rid in KNOWN_HOSTED_ONLY_PROPOSALS.items()
            },
        }

    target_is_populated=bool(
        tgt_groups or tgt_inbox
        or (isinstance(target_bundle,dict) and any(target_bundle.get("songs",{}).values()))
        or (isinstance(target_bundle,dict) and (target_bundle.get("journal") or target_bundle.get("journal_artifacts")))
    )

    has_integrity_block=bool(integrity_failures or cross_dependency_issues)
    has_conflict_block=bool(
        conflicting_revisions
        or divergent_histories
        or inbox_conflicts
        or songs_report["divergent_runs"]
        or journal_report["conflicts"]
        or artifacts_report["conflicts"]
    )
    has_target_preservation=bool(
        only_in_target
        or ahead_in_target
        or target_pending_to_preserve
        or songs_report["only_in_target_runs"]
        or journal_report["only_in_target"]
        or artifacts_report["only_in_target"]
    )

    if not has_integrity_block and src_initial_sha==tgt_initial_sha:
        status="identical"
    elif has_integrity_block:
        status="blocked_integrity"
    elif has_conflict_block:
        status="blocked_conflicts"
    elif has_target_preservation:
        status="preservation_required"
    else:
        status="source_ahead_additive"

    if (isinstance(source_bundle,(dict,list)) and sha(source_bundle)!=src_initial_sha) or (isinstance(target_bundle,(dict,list)) and sha(target_bundle)!=tgt_initial_sha):
        raise RuntimeError("dry-run reconciliation mutated input bundle")

    return {
        "schema":RECONCILE_SCHEMA,
        "mode":"dry_run",
        "mutated":False,
        "source_label":source_label,
        "target_label":target_label,
        "source_sha256":src_initial_sha,
        "target_sha256":tgt_initial_sha,
        "target_populated":target_is_populated,
        "overwrite_permitted":not target_is_populated or src_initial_sha==tgt_initial_sha,
        "status":status,
        "safe_for_additive_fast_forward":status in ("identical","source_ahead_additive"),
        "summary":{
            "source_records":len(src_groups),
            "target_records":len(tgt_groups),
            "identical_records":len(identical_records),
            "only_in_source_records":len(only_in_source),
            "only_in_target_records":len(only_in_target),
            "ahead_in_source_records":len(ahead_in_source),
            "ahead_in_target_records":len(ahead_in_target),
            "conflicting_revisions":len(conflicting_revisions),
            "divergent_histories":len(divergent_histories),
            "target_pending_to_preserve":len(target_pending_to_preserve),
            "source_pending_only":len(source_pending_only),
            "inbox_conflicts":len(inbox_conflicts),
            "integrity_failures":len(integrity_failures),
            "cross_dependency_issues":len(cross_dependency_issues),
            "only_in_target_song_runs":len(songs_report["only_in_target_runs"]),
            "divergent_song_runs":len(songs_report["divergent_runs"]),
        },
        "integrity_failures":integrity_failures,
        "cross_dependency_issues":cross_dependency_issues,
        "source_revision_warnings":src_audit["source_warnings"]+tgt_audit["source_warnings"],
        "records":{
            "identical":identical_records,
            "only_in_source":only_in_source,
            "only_in_target":only_in_target,
            "ahead_in_source":ahead_in_source,
            "ahead_in_target":ahead_in_target,
            "conflicting_revisions":conflicting_revisions,
            "divergent_histories":divergent_histories,
        },
        "inbox":{
            "target_pending_to_preserve":target_pending_to_preserve,
            "source_pending_only":source_pending_only,
            "conflicts":inbox_conflicts,
        },
        "songs":songs_report,
        "journal":journal_report,
        "journal_artifacts":artifacts_report,
        "known_hosted_watchlist":watchlist_report,
    }

def load_snapshot_source(spec):
    p=Path(spec).resolve()
    if p.is_dir():
        return export_workspace(p)
    if p.suffix.lower()==".zip":
        return verify_recovery_archive(p)["bundle"]
    return bounded_bundle(json.loads(p.read_text(encoding="utf-8-sig")))

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",default=str(ROOT),help="Source workspace root directory, bundle JSON, or recovery archive ZIP")
    ap.add_argument("--target",required=True,help="Target workspace root directory, bundle JSON, or recovery archive ZIP")
    ap.add_argument("--source-label",default="local")
    ap.add_argument("--target-label",default="hosted")
    ap.add_argument("--watchlist",action="store_true",help="Include known hosted-only record/proposal watchlist check")
    ap.add_argument("--output",type=Path,help="Optional JSON output file for the dry-run report")
    args=ap.parse_args(argv)
    src=load_snapshot_source(args.source)
    tgt=load_snapshot_source(args.target)
    report=reconcile_bundles(
        src,
        tgt,
        source_label=args.source_label,
        target_label=args.target_label,
        check_known_hosted_watchlist=args.watchlist,
    )
    rendered=(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)+"\n").encode("utf-8")
    if args.output is not None:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_bytes(rendered)
    sys.stdout.buffer.write(rendered)
    return 0

if __name__=="__main__":
    raise SystemExit(main())
