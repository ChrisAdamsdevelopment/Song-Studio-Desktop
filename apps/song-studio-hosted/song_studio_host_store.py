"""Owner-scoped durable storage for the existing song and knowledge engines.

PostgreSQL serializes a single creator's small workspace under a row lock.
Materialize only typed records and parameterized rows; never execute uploaded SQL
or unpack arbitrary archives. No provider calls, no public data publication.
"""
import hashlib,json,re,sqlite3,tempfile
from contextlib import closing,contextmanager
from pathlib import Path
from music_kb import ROOT,Store,KINDS,valid_id,encode,read,atomic,PENDING
from song_studio import Studio,knowledge_pins,sha

MAX_BYTES=32*1024*1024
TABLES={
 "runs":("id","manifest","manifest_hash","pins","pins_hash","created"),
 "candidates":("id","run_id","package","package_hash","validation","created"),
 "events":("seq","run_id","kind","data","created"),
}
DOCS=("AGENTS.md","README.md","ARCHITECTURE.md","RESEARCH_METHOD.md","CURRENT_HANDOFF.md")
JOURNAL_SUFFIXES=frozenset((".md",".json",".jsonl",".txt",".py"))
READS=frozenset(("get_run","compare","package","critique_context"))
WRITES=frozenset(("start","create_song","record_stage","submit","record_review","select","feedback","save_working_copy","set_history_archived","prepare_suno_handoff","submit_breakdown","refresh_knowledge"))

def bounded_bundle(data):
    if not isinstance(data,dict):raise ValueError("invalid workspace format")
    version=data.get("format")
    expected={"format","records","inbox","documents","songs"}
    if version=="triple7-workspace/2":expected.add("journal")
    elif version!="triple7-workspace/1":raise ValueError("invalid workspace format")
    if set(data)!=expected:raise ValueError("invalid workspace fields")
    if not isinstance(data["songs"],dict):raise ValueError("invalid song tables")
    if version=="triple7-workspace/2":
        if not isinstance(data["journal"],dict):raise ValueError("invalid journal")
        for name,content in data["journal"].items():
            if not isinstance(name,str) or not name or "\\" in name or ":" in name or any(part in ("",".","..") for part in name.split("/")) or Path(name).suffix.lower() not in JOURNAL_SUFFIXES or not isinstance(content,str):
                raise ValueError("invalid journal entry")
    if len(encode(data))>MAX_BYTES:raise ValueError("workspace exceeds explicit 32 MiB limit; no truncation")
    if not isinstance(data["records"],list) or not isinstance(data["inbox"],dict) or not isinstance(data["documents"],dict):
        raise ValueError("invalid workspace collections")
    if set(data["songs"])!=set(TABLES):raise ValueError("invalid song tables")
    return data

def export_workspace(root=ROOT,db=None,*,include_journal=True):
    root=Path(root);store=Store(root)
    with store.lock():
        records=[r for rs in store.revisions().values() for r in rs]
        inbox={p.name:read(p) for p in sorted((root/"inbox").iterdir()) if p.is_file() and re.fullmatch(r"[0-9a-f]{32}\.(json|rejected)",p.name)}
        docs={n:(root/n).read_text(encoding="utf-8-sig") for n in DOCS if (root/n).is_file()}
        journal={}
        if include_journal and (root/"journal").is_dir():
            for entry in sorted((root/"journal").rglob("*")):
                if "__pycache__" in entry.relative_to(root/"journal").parts:continue
                if entry.is_symlink():raise ValueError("journal symlink is not exportable")
                if entry.is_dir():continue
                if entry.suffix.lower() not in JOURNAL_SUFFIXES:raise ValueError("unsupported journal file; migration would be incomplete")
                journal[entry.relative_to(root/"journal").as_posix()]=entry.read_text(encoding="utf-8")
        rows={k:[] for k in TABLES}
        path=Path(db) if db is not None else root/"studio"/"runs.sqlite3"
        if path.is_file():
            with closing(sqlite3.connect(path)) as c:
                c.row_factory=sqlite3.Row;c.execute("BEGIN")
                for k,cols in TABLES.items():
                    rows[k]=[dict(r) for r in c.execute("SELECT "+",".join(cols)+" FROM "+k+" ORDER BY "+cols[0])]
                c.rollback()
    result={"format":"triple7-workspace/2" if include_journal else "triple7-workspace/1","records":records,"inbox":inbox,"documents":docs,"songs":rows}
    if include_journal:result["journal"]=journal
    return bounded_bundle(result)

@contextmanager
def materialize(bundle,*,verify_runs=False):
    b=bounded_bundle(bundle)
    with tempfile.TemporaryDirectory(prefix="song-studio-workspace-") as temp:
        root=Path(temp);store=Store(root);seen=set()
        for r in b["records"]:
            if not isinstance(r,dict) or r.get("type") not in KINDS or not valid_id(r.get("id")) or type(r.get("revision")) is not int or not 1<=r["revision"]<=99999999:
                raise ValueError("invalid record identity")
            key=(r["id"],r["revision"])
            if key in seen:raise ValueError("duplicate record revision")
            seen.add(key);atomic(root/KINDS[r["type"]]/r["id"]/f'{r["revision"]:08d}.json',encode(r))
        groups=store.revisions()
        if sum(map(len,groups.values()))!=len(b["records"]):raise ValueError("record coverage mismatch")
        for name,record in b["inbox"].items():
            if not re.fullmatch(r"[0-9a-f]{32}\.(json|rejected)",name) or not isinstance(record,dict) or record.get("proposal_id")!=name.split(".")[0]:
                raise ValueError("invalid proposal file")
            atomic(root/"inbox"/name,encode(record))
        for name,content in b["documents"].items():
            if name not in DOCS or not isinstance(content,str):raise ValueError("invalid method document")
            atomic(root/name,content.encode("utf-8"))
        for name,content in b.get("journal",{}).items():
            atomic(root/"journal"/name,content.encode("utf-8"))
        pin_cache=[]
        def pinned_methods():
            if not pin_cache:pin_cache.append(knowledge_pins(root))
            return pin_cache[0]
        from song_studio_background import retrieve
        db=root/"studio"/"runs.sqlite3";studio=Studio(db,pinned_methods,lambda query,stage:retrieve(store,query,stage))
        with closing(sqlite3.connect(db)) as c:
            c.execute("PRAGMA foreign_keys=ON")
            for table,cols in TABLES.items():
                rows=b["songs"][table]
                if not isinstance(rows,list):raise ValueError("invalid rows")
                for row in rows:
                    if not isinstance(row,dict) or set(row)!=set(cols):raise ValueError("invalid row shape")
                    if any(not isinstance(row[k],str) for k in cols if k!="seq") or (table=="events" and (type(row["seq"]) is not int or row["seq"]<1)):
                        raise ValueError("invalid row type")
                    c.execute("INSERT INTO "+table+"("+",".join(cols)+") VALUES ("+",".join("?" for _ in cols)+")",tuple(row[k] for k in cols))
            if c.execute("PRAGMA foreign_key_check").fetchall() or c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ValueError("invalid song data")
            c.commit()
        if verify_runs:
            for row in b["songs"]["runs"]:studio.get_run(row["id"])
        yield root,store,studio

class Workspace:
    def __init__(self,dsn,owner):
        if not dsn or not re.fullmatch(r"[0-9a-f]{64}",owner):raise ValueError("database and verified owner required")
        self.dsn=dsn;self.owner=owner
    @contextmanager
    def transaction(self):
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=5) as c:
            c.execute("SET LOCAL statement_timeout = '30s'")
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(self.owner,))
            c.execute("CREATE TABLE IF NOT EXISTS song_studio_workspace (owner text PRIMARY KEY, snapshot jsonb NOT NULL, sha256 text NOT NULL, updated timestamptz NOT NULL DEFAULT now())")
            yield c
    def _load(self,c):
        row=c.execute("SELECT snapshot,sha256 FROM song_studio_workspace WHERE owner=%s FOR UPDATE",(self.owner,)).fetchone()
        if row is None:raise ValueError("import the creator workspace before using Song Studio")
        if sha(row[0])!=row[1]:raise ValueError("workspace checksum mismatch")
        return bounded_bundle(row[0])
    def _save(self,c,b):
        from psycopg.types.json import Jsonb
        c.execute("INSERT INTO song_studio_workspace(owner,snapshot,sha256) VALUES(%s,%s,%s) ON CONFLICT(owner) DO UPDATE SET snapshot=excluded.snapshot,sha256=excluded.sha256,updated=now()",(self.owner,Jsonb(bounded_bundle(b)),sha(b)))
    def import_bundle(self,b):
        with materialize(b,verify_runs=True) as (root,store,studio):
            canonical=export_workspace(root,studio.db,include_journal=b["format"]=="triple7-workspace/2")
            if sha(canonical)!=sha(b):raise ValueError("round-trip mismatch")
            knowledge_pins(root)
            with self.transaction() as c:
                row=c.execute("SELECT sha256 FROM song_studio_workspace WHERE owner=%s",(self.owner,)).fetchone()
                if row and row[0]!=sha(canonical):raise ValueError("workspace already populated; export and reconcile instead of overwriting")
                if not row:self._save(c,canonical)
        return {"records":len({r["id"] for r in b["records"]}),"revisions":len(b["records"]),"runs":len(b["songs"]["runs"]),"sha256":sha(canonical),"state":"imported_or_identical"}
    def export_bundle(self):
        with self.transaction() as c:return self._load(c)
    def call(self,operation,*args,**kwargs):
        if operation not in READS|WRITES:raise ValueError("unsupported studio operation")
        with self.transaction() as c:
            with materialize(self._load(c)) as (root,store,studio):
                result=getattr(studio,operation)(*args,**kwargs)
                if operation in WRITES:self._save(c,export_workspace(root,studio.db))
                return result
    def __getattr__(self,name):
        if name not in READS|WRITES:raise AttributeError(name)
        return lambda *args,**kwargs:self.call(name,*args,**kwargs)
    def knowledge(self,op,*args,**kwargs):
        if op not in ("state","context","search","get","propose","pending","pins"):raise ValueError("unsupported knowledge operation")
        with self.transaction() as c:
            with materialize(self._load(c)) as (root,store,studio):
                if op=="pins":return studio.pin_loader()
                result=getattr(store,op)(*args,**kwargs)
                if op=="propose":self._save(c,export_workspace(root,studio.db))
                return result
    def publish_shared_method(self,record,expected,actor,reason):
        # Explicit founder-authorized, sanitized reusable records only.
        if not isinstance(record,dict) or record.get("visibility")!="shared" or record.get("type") not in ("source","knowledge") or record.get("status")!="reviewed":
            raise ValueError("explicit shared source or method required")
        if len(encode(record))>24000:raise ValueError("shared record too large")
        with self.transaction() as c:
            with materialize(self._load(c)) as (root,store,studio):
                proposal=store.propose(record,expected,actor,reason)
                receipt=store.promote(proposal["proposal_id"],"authenticated-founder","Explicit founder-authorized shared contribution; evidence class retained")
                saved=store.get(receipt["id"],receipt["revision"],shared_only=True)
                self._save(c,export_workspace(root,studio.db))
                return {**receipt,"state":"published","sha256":hashlib.sha256(encode(saved)).hexdigest()}
    def shared_methods(self,query="",limit=20):
        if not isinstance(query,str) or len(query)>300 or type(limit) is not int or not 1<=limit<=50:
            raise ValueError("invalid shared search")
        # Only explicitly shared current records. Never serialize private details,
        # journal, inbox, assets, paths, source locators, owner identity or runs.
        with self.transaction() as c:
            bundle=self._load(c)
            latest={}
            for r in bundle["records"]:
                if r["id"] not in latest or r["revision"]>latest[r["id"]]["revision"]:latest[r["id"]]=r
            result=[]
            words=query.casefold().split()
            for r in latest.values():
                if r["visibility"]!="shared" or r["status"]!="reviewed" or r["type"] not in ("source","knowledge"):continue
                hay=(r["title"]+" "+r["content"]+" "+" ".join(r["tags"])).casefold()
                if not all(w in hay for w in words):continue
                result.append({k:r[k] for k in ("id","revision","title","content","evidence_type","platform","model_version","confidence_rationale","updated_at")})
            return sorted(result,key=lambda r:r["id"])[:limit]
    def list_runs(self,limit=100):
        if type(limit) is not int or not 1<=limit<=100:raise ValueError("invalid limit")
        b=self.export_bundle()
        rows=sorted(b["songs"]["runs"],key=lambda r:r["created"],reverse=True)
        projects={}
        for e in sorted(b["songs"]["events"],key=lambda e:e["seq"]):
            if e["kind"]=="working_copy_saved":projects[e["run_id"]]=json.loads(e["data"])
        candidates={}
        for c in sorted(b["songs"]["candidates"],key=lambda c:(c["created"],c["id"])):
            candidates[c["run_id"]]=json.loads(c["package"])
        result=[]
        for r in rows[:limit]:
            m=json.loads(r["manifest"]); p=projects.get(r["id"],candidates.get(r["id"],{}))
            result.append({"run_id":r["id"],"created":r["created"],"mode":m["mode"],"brief":m["brief"][:160],"title":p.get("title","Untitled song"),"has_lyrics":bool(p.get("lyrics",m.get("source","")).strip()),"has_style":bool(p.get("style","").strip()),"updated_at":p.get("updated_at") or r["created"]})
        # Keep the two known legacy QA fixtures out of the normal creator library.
        # Exact IDs, not user-entered titles or broad keyword matching.
        fixtures={"9e45e7247ae34861b258e131023ea70b","1212b4b1e1de4e558706625de22b0d3c"}
        for item in result:item["test_project"]=item["run_id"] in fixtures
        return sorted(result,key=lambda r:r["updated_at"],reverse=True)
