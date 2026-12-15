"""Research-only parent completion gate. Trusted review records must be supplied by
a separate authorized reviewer; this module does not authenticate that reviewer."""
import hashlib,json,re
from pathlib import Path
REQUIRED=frozenset("ABCDEFGHIJKLMN")
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def artifact_ok(root,ref):
    if not isinstance(ref,dict) or set(ref)!={"path","sha256"}:return False
    rel=ref["path"]
    if not isinstance(rel,str) or not rel or ":" in rel or "\\" in rel or any(x in ("",".","..") for x in rel.split("/")):return False
    if not isinstance(ref["sha256"],str) or not re.fullmatch("[a-f0-9]{64}",ref["sha256"]):return False
    try:
        p=(root/rel).resolve(strict=True)
        if not p.is_relative_to(root.resolve(strict=True)) or not p.is_file():return False
        return p.stat().st_size>0 and hashlib.sha256(p.read_bytes()).hexdigest()==ref["sha256"]
    except (OSError,ValueError):return False
def evaluate(root,mission,approved_scope,trusted_reviews,*,required=REQUIRED):
    """No model-written status or side task is sufficient to close the parent.
    approved_scope and trusted_reviews are separate inputs controlled by the caller.
    Real identity, storage ACLs and review authorization remain outside this prototype.
    """
    if not isinstance(required,(set,frozenset)) or not required or any(not isinstance(k,str) or not k for k in required):
        return {"complete":False,"errors":["invalid required scope"],"pending":[]}
    errors=[];pending=[]
    if not isinstance(mission,dict) or not isinstance(approved_scope,dict) or not isinstance(trusted_reviews,dict):
        return {"complete":False,"errors":["invalid inputs"],"pending":sorted(required)}
    rows=mission.get("deliverables")
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        return {"complete":False,"errors":["invalid deliverables"],"pending":sorted(required)}
    ids=[r.get("id") for r in rows]
    if any(not isinstance(x,str) for x in ids) or len(ids)!=len(required) or set(ids)!=required:
        return {"complete":False,"errors":["scope coverage"],"pending":sorted(required)}
    if mission.get("mission_id")!=approved_scope.get("mission_id") or mission.get("objective")!=approved_scope.get("objective"):
        errors.append("parent scope changed")
    criteria=approved_scope.get("criteria")
    if not isinstance(criteria,dict) or set(criteria)!=required:
        return {"complete":False,"errors":["invalid approved scope"],"pending":sorted(required)}
    for row in rows:
        k=row["id"];r=trusted_reviews.get(k)
        if row.get("acceptance")!=criteria[k]:
            errors.append("criterion drift:"+k)
        if not isinstance(r,dict) or r.get("decision")!="accept" or r.get("mission_id")!=mission.get("mission_id") or r.get("deliverable")!=k or r.get("criterion_sha256")!=digest(criteria[k]) or not r.get("reviewer"):
            pending.append(k);continue
        refs=r.get("artifacts")
        if not isinstance(refs,list) or not refs or not all(artifact_ok(Path(root),ref) for ref in refs):
            errors.append("missing or changed evidence:"+k);pending.append(k)
    return {"complete":not errors and not pending,"errors":errors,"pending":sorted(pending)}

def evaluate_dependencies(root,mission,approved_scope,trusted_reviews,*,required=REQUIRED):
    """Version 2 gate: reviewer must bind every declared input dependency.
    Approved scope and dependency declarations are external authority, not inferred
    from agent output. Dependency lists must be complete; no live freshness implied.
    """
    result=evaluate(root,mission,approved_scope,trusted_reviews,required=required)
    if result['errors'] and 'invalid required scope' in result['errors']:return result
    deps=approved_scope.get("dependencies") if isinstance(approved_scope,dict) else None
    if not isinstance(deps,dict) or set(deps)!=required:
        return {"complete":False,"errors":result["errors"]+["missing dependency policy"],"pending":sorted(required)}
    pending=set(result["pending"]);errors=list(result["errors"])
    for k in sorted(required):
        paths=deps[k]
        if not isinstance(paths,list) or any(not isinstance(x,str) for x in paths) or len(set(paths))!=len(paths):
            errors.append("invalid dependency declaration:"+k);pending.add(k);continue
        r=trusted_reviews.get(k) if isinstance(trusted_reviews,dict) else None
        if not isinstance(r,dict):pending.add(k);continue
        refs=r.get("dependencies")
        if not isinstance(refs,list) or any(not isinstance(x,dict) or not isinstance(x.get("path"),str) for x in refs):
            errors.append("missing dependency receipts:"+k);pending.add(k);continue
        actual=[x["path"] for x in refs]
        if len(actual)!=len(paths) or set(actual)!=set(paths) or not all(artifact_ok(Path(root),x) for x in refs):
            errors.append("dependency coverage or freshness:"+k);pending.add(k)
    return {"complete":not errors and not pending,"errors":errors,"pending":sorted(pending)}
