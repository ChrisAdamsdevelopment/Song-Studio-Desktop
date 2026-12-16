"""Owner-authorized private research ingestion, distinct from full workspace restore."""
from song_studio_host_store import materialize,export_workspace
from music_kb import FIELDS,encode,digest
from song_studio import sha

def merge_research(ws,batch):
    if not isinstance(batch,dict) or set(batch)!={"format","records","journal"} or batch["format"]!="triple7-research/1":
        raise ValueError("Invalid research batch")
    if not isinstance(batch["records"],list) or not 1<=len(batch["records"])<=200 or not isinstance(batch["journal"],dict) or len(batch["journal"])>40:
        raise ValueError("Invalid research collections")
    if len(encode(batch))>2*1024*1024:raise ValueError("Research batch too large")
    ids=set()
    for r in batch["records"]:
        if not isinstance(r,dict) or set(r)!=FIELDS or r["visibility"]!="local" or r["type"] not in ("source","knowledge") or r["status"]!="reviewed" or r["id"] in ids:
            raise ValueError("Private new research records only")
        ids.add(r["id"])
    for name,body in batch["journal"].items():
        if not isinstance(name,str) or not name.startswith("research-import/") or any(x in name for x in ("..","\\",":")) or not name.endswith((".md",".json")) or not isinstance(body,str):
            raise ValueError("Invalid research archive")
    with ws.transaction() as c:
        before=ws._load(c)
        with materialize(before) as (root,store,studio):
            current=store.current(); added=[]; skipped=[]
            for r in sorted(batch["records"],key=lambda r:r["type"]!="source"):
                old=current.get(r["id"])
                if old:
                    if any(old[k]!=v for k,v in r.items()):raise ValueError("Research revision conflict: "+r["id"])
                    skipped.append(r["id"]);continue
                p=store.propose(r,0,"Triple7 research ingestion","Owner requested private hosted knowledge consolidation")
                receipt=store.promote(p["proposal_id"],"owner-authorized-import","Artifact scope and evidence labels reviewed; not generation verification")
                saved=store.get(r["id"],receipt["revision"])
                if any(saved[k]!=v for k,v in r.items()):raise ValueError("Research readback mismatch")
                current[r["id"]]=saved;added.append(r["id"])
            for name,body in batch["journal"].items():
                from music_kb import atomic
                path=root/"journal"/name
                if path.exists():
                    if path.read_bytes()!=body.encode("utf-8"):raise ValueError("Research archive conflict")
                else:atomic(path,body.encode("utf-8"))
            after=export_workspace(root,studio.db)
            if after["songs"]!=before["songs"] or after["documents"]!=before["documents"]:raise ValueError("Non-research workspace changed")
            oldrevs={(r["id"],r["revision"]):r for r in before["records"]}
            newrevs={(r["id"],r["revision"]):r for r in after["records"]}
            if any(newrevs.get(k)!=v for k,v in oldrevs.items()):raise ValueError("Existing record changed")
            if any(after["inbox"].get(k)!=v for k,v in before["inbox"].items()) or any(after["journal"].get(k)!=v for k,v in before.get("journal",{}).items()) or after.get("journal_artifacts",{})!=before.get("journal_artifacts",{}):raise ValueError("Existing history changed")
            if sha(after)!=sha(before):ws._save(c,after)
            return {"added":len(added),"identical":len(skipped),"records":len(current),"ids":added+skipped,"archived_files":len(batch["journal"]),"songs_preserved":len(after["songs"]["runs"]),"sha256":sha(after)}
