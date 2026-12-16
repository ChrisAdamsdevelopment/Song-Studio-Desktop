"""Isolated deterministic continuity experiment, NOT production authorization."""
import sqlite3,json,hashlib,re
from contextlib import contextmanager,closing
from datetime import datetime,timezone
CONTEXT="collapse-whitespace/v1"
def sha(value):return hashlib.sha256(value.encode("utf-8")).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def transform(text,context):
    if context!=CONTEXT:raise ValueError("unknown context")
    return " ".join(text.split())
EXECUTORS={CONTEXT:transform}
def validate(text,output):
    return bool(output) and output==re.sub(r"\s+"," ",text).strip()
@contextmanager
def tx(path):
    with closing(sqlite3.connect(path,timeout=5,isolation_level=None)) as c:
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
def initialize(path,run,text):
    if not isinstance(text,str) or not text.strip():raise ValueError("empty input")
    with tx(path) as c:
        c.execute("CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, state TEXT NOT NULL, input TEXT NOT NULL, input_hash TEXT NOT NULL, context_hash TEXT NOT NULL, output TEXT, output_hash TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS events(run TEXT NOT NULL REFERENCES runs(id), op TEXT NOT NULL, fingerprint TEXT NOT NULL, rev INTEGER NOT NULL, result TEXT NOT NULL, PRIMARY KEY(run,op), UNIQUE(run,rev))")
        c.execute("INSERT INTO runs VALUES(?,0,'pending',?,?,?,NULL,NULL)",(run,text,sha(text),sha(CONTEXT)))
def load(c,run):
    r=c.execute("SELECT * FROM runs WHERE id=?",(run,)).fetchone()
    if r is None:raise ValueError("unknown run")
    return dict(r)
def inspect(path,run):
    with closing(sqlite3.connect(path)) as c:
        c.row_factory=sqlite3.Row
        r=load(c,run)
        r["events"]=[json.loads(x[0]) for x in c.execute("SELECT result FROM events WHERE run=? ORDER BY rev",(run,))]
        return r
def advance(path,run,expected,op,context=CONTEXT,after_write=None):
    if type(expected) is not int or expected<0 or not op:raise ValueError("bad operation")
    fp=sha(json.dumps([run,expected,op,context],ensure_ascii=False,separators=(",",":")))
    with tx(path) as c:
        r=load(c,run)
        old=c.execute("SELECT fingerprint,result FROM events WHERE run=? AND op=?",(run,op)).fetchone()
        if old:
            if old["fingerprint"]!=fp:raise ValueError("operation conflict")
            return {**json.loads(old["result"]),"replayed":True}
        if r["rev"]!=expected:raise ValueError("stale revision")
        if r["context_hash"]!=sha(context) or r["input_hash"]!=sha(r["input"]):raise ValueError("input/context drift")
        output=r["output"]; output_hash=r["output_hash"]; state=r["state"]
        event={"run":run,"operation":op,"rev":expected+1,"timestamp":now(),"context_sha256":sha(context),"input_sha256":r["input_hash"]}
        if state=="pending":
            executor=EXECUTORS.get(context)
            if not executor:raise ValueError("executor disconnected")
            output=executor(r["input"],context)
            if not isinstance(output,str) or not output:raise ValueError("unusable output")
            output_hash=sha(output);next_state="produced"
            event.update({"stage":"transform","executor":context,"output_sha256":output_hash})
        elif state in ("produced","validated"):
            if not isinstance(output,str) or sha(output)!=output_hash:raise ValueError("artifact drift")
            events=[json.loads(x[0]) for x in c.execute("SELECT result FROM events WHERE run=? ORDER BY rev",(run,))]
            if not events or events[0].get("stage")!="transform" or events[0].get("output_sha256")!=output_hash:raise ValueError("missing invocation")
            if not validate(r["input"],output):raise ValueError("domain validation failed")
            if state=="produced":
                next_state="validated";event.update({"stage":"validate","rule":"normalized-whitespace/v1","observed_sha256":output_hash,"passed":True})
            else:
                if len(events)!=2 or events[1].get("stage")!="validate" or events[1].get("passed") is not True or events[1].get("observed_sha256")!=output_hash:raise ValueError("missing validation")
                next_state="complete";event.update({"stage":"finalize","output_sha256":output_hash,"scope":"synthetic; no external action or creator approval"})
        else:raise ValueError("terminal state")
        event["state"]=next_state
        c.execute("UPDATE runs SET rev=?,state=?,output=?,output_hash=? WHERE id=? AND rev=?",(expected+1,next_state,output,output_hash,run,expected))
        c.execute("INSERT INTO events VALUES(?,?,?,?,?)",(run,op,fp,expected+1,json.dumps(event)))
        if after_write:after_write()
        return event
