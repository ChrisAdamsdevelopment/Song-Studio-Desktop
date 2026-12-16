"""Synthetic dispatch ledger. No network, authentication or paid provider calls."""
import hashlib,json,sqlite3
from durable_workflow import tx,now
def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def init(db,limit):
    if type(limit) is not int or limit<1:raise ValueError("budget")
    with tx(db) as c:
        c.execute("CREATE TABLE budget(id INTEGER PRIMARY KEY CHECK(id=1), cap INTEGER NOT NULL CHECK(cap>0))")
        c.execute("INSERT INTO budget VALUES(1,?)",(limit,))
        c.execute("CREATE TABLE dispatch(op TEXT PRIMARY KEY, fp TEXT NOT NULL, model TEXT NOT NULL, reserved INTEGER NOT NULL CHECK(reserved>0), state TEXT NOT NULL CHECK(state IN ('reserved','in_flight','unknown','success','unusable','rejected')), usage INTEGER, receipt TEXT)")
        c.execute("CREATE TABLE dispatch_events(seq INTEGER PRIMARY KEY, op TEXT NOT NULL REFERENCES dispatch(op), state TEXT NOT NULL, at TEXT NOT NULL, evidence TEXT NOT NULL)")
def event(c,op,state,evidence):
    c.execute("INSERT INTO dispatch_events(op,state,at,evidence) VALUES(?,?,?,?)",(op,state,now(),json.dumps(evidence,sort_keys=True)))
def get(c,op):
    row=c.execute("SELECT * FROM dispatch WHERE op=?",(op,)).fetchone()
    if row is None:raise ValueError("missing dispatch")
    return dict(row)
def reserve(db,op,model,prompt,units):
    if not all(isinstance(x,str) and x.strip() for x in (op,model,prompt)) or type(units) is not int or units<=0:raise ValueError("invalid request")
    fp=fingerprint([model,prompt,units])
    with tx(db) as c:
        row=c.execute("SELECT * FROM dispatch WHERE op=?",(op,)).fetchone()
        if row:
            if row["fp"]!=fp:raise ValueError("operation conflict")
            return dict(row)
        if c.execute("SELECT 1 FROM dispatch WHERE state IN ('in_flight','unknown')").fetchone():raise ValueError("unresolved dispatch")
        cap=c.execute("SELECT cap FROM budget").fetchone()[0]
        used=c.execute("SELECT COALESCE(SUM(CASE WHEN usage IS NULL THEN reserved ELSE MAX(reserved,usage) END),0) FROM dispatch").fetchone()[0]
        if used+units>cap:raise ValueError("budget exhausted")
        c.execute("INSERT INTO dispatch VALUES(?,?,?,?,'reserved',NULL,NULL)",(op,fp,model,units))
        event(c,op,"reserved",{"request_hash":fp,"units":units})
        return get(c,op)
def begin(db,op):
    with tx(db) as c:
        r=get(c,op)
        if r["state"]!="reserved":raise ValueError("dispatch not reserved; reconcile, do not retry")
        if c.execute("SELECT 1 FROM dispatch WHERE state IN ('in_flight','unknown') AND op!=?",(op,)).fetchone():raise ValueError("unresolved dispatch")
        cap=c.execute("SELECT cap FROM budget").fetchone()[0]
        used=c.execute("SELECT COALESCE(SUM(CASE WHEN usage IS NULL THEN reserved ELSE MAX(reserved,usage) END),0) FROM dispatch").fetchone()[0]
        if used>cap:raise ValueError("budget exhausted")
        c.execute("UPDATE dispatch SET state='in_flight' WHERE op=?",(op,))
        event(c,op,"in_flight",{"request_hash":r["fp"]})
        return get(c,op)
def unknown(db,op):
    with tx(db) as c:
        r=get(c,op)
        if r["state"]=="unknown":return r
        if r["state"]!="in_flight":raise ValueError("not in flight")
        c.execute("UPDATE dispatch SET state='unknown' WHERE op=?",(op,))
        event(c,op,"unknown",{"reason":"response absent; execution and cost unknown"})
        return get(c,op)
def finish(db,op,response,*,reconciled=False):
    # Trusted synthetic adapter only. Boolean reconciliation is NOT real authorization.
    if not isinstance(response,dict):raise ValueError("invalid response")
    status=response.get("http");body=response.get("content");usage=response.get("usage")
    if type(status) is not int or not 100<=status<=599:raise ValueError("invalid http")
    if usage is not None and (type(usage) is not int or usage<0):raise ValueError("invalid usage")
    if status==200:state="success" if isinstance(body,str) and body.strip() and response.get("finish_reason")=="stop" else "unusable"
    else:state="rejected"
    receipt={"http":status,"response_sha256":fingerprint(response),"usage":usage,"outcome":state,"reconciled":reconciled}
    with tx(db) as c:
        r=get(c,op)
        if r["state"] not in ("in_flight","unknown"):
            if r["receipt"] and json.loads(r["receipt"])==receipt:return r
            raise ValueError("not awaiting response")
        if r["state"]=="unknown" and reconciled is not True:raise ValueError("requires reconciliation")
        # Transport failures may have side effects; caller must classify ambiguous failures unknown.
        if status>=500:raise ValueError("ambiguous server failure; mark unknown")
        c.execute("UPDATE dispatch SET state=?,usage=?,receipt=? WHERE op=?",(state,usage,json.dumps(receipt,sort_keys=True),op))
        event(c,op,state,receipt)
        return get(c,op)
