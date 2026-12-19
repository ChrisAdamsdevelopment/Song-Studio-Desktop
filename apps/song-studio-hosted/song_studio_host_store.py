"""Owner-scoped durable storage for the existing song and knowledge engines.

PostgreSQL serializes a single creator's small workspace under a row lock.
Materialize only typed records and parameterized rows; never execute uploaded SQL
or unpack arbitrary archives. No provider calls, no public data publication.
"""
import hashlib,json,os,re,shutil,sqlite3,tempfile,zipfile
from contextlib import closing,contextmanager
from pathlib import Path,PurePosixPath
from music_kb import ROOT,Store,KINDS,valid_id,encode,read,atomic,digest
from song_studio import Studio,knowledge_pins,sha

MAX_BYTES=32*1024*1024
MAX_ARTIFACT_BYTES=16*1024*1024
MAX_ARCHIVE_BYTES=128*1024*1024
MAX_ARTIFACTS=2000
WORKSPACE_FORMATS=frozenset(("triple7-workspace/1","triple7-workspace/2","triple7-workspace/3"))
RECOVERY_FORMAT="triple7-recovery-archive/1"
ARTIFACT_INDEX_FILE="journal_artifacts.json"
HEX64=re.compile(r"[0-9a-f]{64}\Z")
TABLES={
 "runs":("id","manifest","manifest_hash","pins","pins_hash","created"),
 "candidates":("id","run_id","package","package_hash","validation","created"),
 "events":("seq","run_id","kind","data","created"),
}
DOCS=("AGENTS.md","README.md","ARCHITECTURE.md","RESEARCH_METHOD.md","CURRENT_HANDOFF.md")
JOURNAL_SUFFIXES=frozenset((".md",".json",".jsonl",".txt",".py"))
JOURNAL_ARTIFACT_SUFFIXES=frozenset((".png",".jpg",".jpeg",".webp",".svg",".pdf",".docx",".js",".b64"))
FORBIDDEN_SECRET_SUFFIXES=frozenset((".pem",".key",".pfx",".p12",".kdbx"))
READS=frozenset(("get_run","compare","package","critique_context","evaluate_candidate"))
WRITES=frozenset(("start","create_song","record_stage","submit","record_review","select","feedback","save_working_copy","set_history_archived","prepare_suno_handoff","submit_breakdown","refresh_knowledge"))

def _check_safe_relpath(name,allowed_suffixes):
    if not isinstance(name,str) or not 1<=len(name)<=300 or "\\" in name or ":" in name or any(ord(ch)<32 for ch in name):
        return False
    parts=name.split("/")
    if any(part in ("",".","..","__pycache__") for part in parts):
        return False
    for part in parts:
        low=part.casefold()
        if low==".env" or low.startswith(".env.") or low in ("id_rsa","id_ed25519") or any(low.endswith(ext) for ext in FORBIDDEN_SECRET_SUFFIXES):
            return False
    return PurePosixPath(name).suffix.lower() in allowed_suffixes

def _valid_artifact_meta(meta):
    return (isinstance(meta,dict) and set(meta)=={"bytes","sha256"}
        and type(meta["bytes"]) is int and 0<=meta["bytes"]<=MAX_ARTIFACT_BYTES
        and isinstance(meta["sha256"],str) and bool(HEX64.fullmatch(meta["sha256"])))

def _reject_symlinks_under(base):
    if base.is_symlink():raise ValueError("symlink path is not exportable: "+base.name)
    if not base.is_dir():return
    for cur,dirs,files in os.walk(base,followlinks=False):
        cur_p=Path(cur)
        dirs[:]=[d for d in dirs if d!="__pycache__"]
        for d in dirs:
            dp=cur_p/d
            if dp.is_symlink():raise ValueError("symlink directory is not exportable: "+d)
        for fn in files:
            fp=cur_p/fn
            if fp.is_symlink():raise ValueError("symlink file is not exportable: "+fn)

def bounded_bundle(data):
    if not isinstance(data,dict):raise ValueError("invalid workspace format")
    version=data.get("format")
    if version not in WORKSPACE_FORMATS:raise ValueError("invalid workspace format")
    expected={"format","records","inbox","documents","songs"}
    if version in ("triple7-workspace/2","triple7-workspace/3"):expected.add("journal")
    if version=="triple7-workspace/3":expected.add("journal_artifacts")
    if set(data)!=expected:raise ValueError("invalid workspace fields")
    if not isinstance(data["songs"],dict):raise ValueError("invalid song tables")
    if version in ("triple7-workspace/2","triple7-workspace/3"):
        if not isinstance(data["journal"],dict):raise ValueError("invalid journal")
        for name,content in data["journal"].items():
            if not _check_safe_relpath(name,JOURNAL_SUFFIXES) or not isinstance(content,str):
                raise ValueError("invalid journal entry")
    if version=="triple7-workspace/3":
        arts=data["journal_artifacts"]
        if not isinstance(arts,dict) or len(arts)>MAX_ARTIFACTS:raise ValueError("invalid journal artifacts")
        if set(arts)&set(data["journal"]):raise ValueError("journal path collision")
        total_art_bytes=0
        for name,meta in arts.items():
            if not _check_safe_relpath(name,JOURNAL_ARTIFACT_SUFFIXES) or not _valid_artifact_meta(meta):
                raise ValueError("invalid journal artifact entry")
            total_art_bytes+=meta["bytes"]
        if total_art_bytes>MAX_ARCHIVE_BYTES:raise ValueError("journal artifacts exceed explicit archive limit")
    if len(encode(data))>MAX_BYTES:raise ValueError("workspace exceeds explicit 32 MiB limit; no truncation")
    if not isinstance(data["records"],list) or not isinstance(data["inbox"],dict) or not isinstance(data["documents"],dict):
        raise ValueError("invalid workspace collections")
    if set(data["songs"])!=set(TABLES):raise ValueError("invalid song tables")
    return data

def _scan_workspace_locked(root,db=None,*,include_journal=True,collect_artifact_bytes=False):
    if root.is_symlink():raise ValueError("workspace root symlink is not exportable")
    for folder in (*KINDS.values(),"inbox"):
        _reject_symlinks_under(root/folder)
    store=Store(root)
    records=[r for rs in store.revisions().values() for r in rs]
    inbox={}
    if (root/"inbox").is_dir():
        for p in sorted((root/"inbox").iterdir()):
            if p.is_symlink():raise ValueError("inbox symlink is not exportable")
            if p.is_file() and re.fullmatch(r"[0-9a-f]{32}\.(json|rejected)",p.name):
                inbox[p.name]=read(p)
    docs={}
    for n in DOCS:
        dp=root/n
        if dp.is_symlink():raise ValueError("document symlink is not exportable")
        if dp.is_file():docs[n]=dp.read_text(encoding="utf-8-sig")
    journal={}
    journal_artifacts={}
    artifact_payloads={}
    persisted_index=root/".index"/ARTIFACT_INDEX_FILE
    has_persisted_v3=False
    if include_journal:
        if persisted_index.is_symlink():raise ValueError("artifact index symlink is not exportable")
        if persisted_index.is_file():
            has_persisted_v3=True
            loaded=read(persisted_index)
            if not isinstance(loaded,dict):raise ValueError("invalid persisted journal artifacts")
            for name,meta in loaded.items():
                if not _check_safe_relpath(name,JOURNAL_ARTIFACT_SUFFIXES) or not _valid_artifact_meta(meta):
                    raise ValueError("invalid persisted journal artifact entry")
                journal_artifacts[name]=dict(meta)
        if (root/"journal").is_symlink():raise ValueError("journal symlink is not exportable")
        if (root/"journal").is_dir():
            _reject_symlinks_under(root/"journal")
            total_art_bytes=0
            for entry in sorted((root/"journal").rglob("*")):
                rel_parts=entry.relative_to(root/"journal").parts
                if "__pycache__" in rel_parts:continue
                if entry.is_symlink():raise ValueError("journal symlink is not exportable")
                if entry.is_dir():continue
                rel=entry.relative_to(root/"journal").as_posix()
                suffix=entry.suffix.lower()
                if suffix in JOURNAL_SUFFIXES:
                    if not _check_safe_relpath(rel,JOURNAL_SUFFIXES):raise ValueError("unsafe journal path: "+rel)
                    journal[rel]=entry.read_text(encoding="utf-8")
                    journal_artifacts.pop(rel,None)
                elif suffix in JOURNAL_ARTIFACT_SUFFIXES:
                    if not _check_safe_relpath(rel,JOURNAL_ARTIFACT_SUFFIXES):raise ValueError("unsafe journal artifact path: "+rel)
                    size=entry.stat().st_size
                    if size>MAX_ARTIFACT_BYTES:raise ValueError("journal artifact exceeds 16 MiB limit: "+rel)
                    raw=entry.read_bytes()
                    if len(raw)>MAX_ARTIFACT_BYTES:raise ValueError("journal artifact exceeds 16 MiB limit: "+rel)
                    total_art_bytes+=len(raw)
                    if total_art_bytes>MAX_ARCHIVE_BYTES:raise ValueError("journal artifacts exceed 128 MiB archive limit")
                    journal_artifacts[rel]={"bytes":len(raw),"sha256":digest(raw)}
                    if collect_artifact_bytes:artifact_payloads[rel]=raw
                else:
                    raise ValueError("unsupported journal file; migration would be incomplete: "+rel)
            if collect_artifact_bytes and set(artifact_payloads)!=set(journal_artifacts):
                missing=sorted(set(journal_artifacts)-set(artifact_payloads))
                raise ValueError("missing binary journal artifact bytes on disk: "+missing[0])
    rows={k:[] for k in TABLES}
    path=Path(db) if db is not None else root/"studio"/"runs.sqlite3"
    if path.is_symlink():raise ValueError("song database symlink is not exportable")
    if path.is_file():
        with closing(sqlite3.connect(path)) as c:
            c.row_factory=sqlite3.Row;c.execute("BEGIN")
            for k,cols in TABLES.items():
                rows[k]=[dict(r) for r in c.execute("SELECT "+",".join(cols)+" FROM "+k+" ORDER BY "+cols[0])]
            c.rollback()
    return records,inbox,docs,rows,journal,dict(sorted(journal_artifacts.items())),has_persisted_v3,artifact_payloads

def export_workspace(root=ROOT,db=None,*,include_journal=True,format_version=None):
    root=Path(root);store=Store(root)
    if format_version is not None and format_version not in WORKSPACE_FORMATS:
        raise ValueError("invalid workspace format")
    if not include_journal and format_version not in (None,"triple7-workspace/1"):
        raise ValueError("journal exclusion requires triple7-workspace/1")
    if include_journal and format_version=="triple7-workspace/1":
        raise ValueError("triple7-workspace/1 excludes journal")
    with store.lock():
        records,inbox,docs,rows,journal,journal_artifacts,has_persisted_v3,_=_scan_workspace_locked(
            root,db,include_journal=include_journal,collect_artifact_bytes=False
        )
    if not include_journal:
        fmt="triple7-workspace/1"
    elif format_version is not None:
        if format_version=="triple7-workspace/2" and journal_artifacts:
            raise ValueError("workspace contains binary journal artifacts; triple7-workspace/3 required to avoid silent omission")
        fmt=format_version
    else:
        fmt="triple7-workspace/3" if (journal_artifacts or has_persisted_v3) else "triple7-workspace/2"
    result={"format":fmt,"records":records,"inbox":inbox,"documents":docs,"songs":rows}
    if include_journal:
        result["journal"]=journal
        if fmt=="triple7-workspace/3":result["journal_artifacts"]=journal_artifacts
    return bounded_bundle(result)

def _populate_directory_from_bundle(root,b,*,artifact_payloads=None,persist_artifact_index=True,verify_runs=False):
    store=Store(root);seen=set()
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
    arts=b.get("journal_artifacts",{})
    if b["format"]=="triple7-workspace/3" and persist_artifact_index:
        atomic(root/".index"/ARTIFACT_INDEX_FILE,encode(arts))
    if artifact_payloads is not None:
        if set(artifact_payloads)!=set(arts):raise ValueError("artifact payload coverage mismatch")
        for name,meta in arts.items():
            raw=artifact_payloads[name]
            if not isinstance(raw,(bytes,bytearray)) or len(raw)!=meta["bytes"] or digest(raw)!=meta["sha256"]:
                raise ValueError("artifact checksum mismatch: "+name)
            atomic(root/"journal"/name,bytes(raw))
    pin_cache=[]
    def pinned_methods():
        if not pin_cache:pin_cache.append(knowledge_pins(root))
        return pin_cache[0]
    try:
        from song_studio_background import retrieve as _retrieve
    except ImportError:
        _retrieve=None
    db=root/"studio"/"runs.sqlite3"
    studio=(Studio(db,pinned_methods,lambda query,stage:_retrieve(store,query,stage))
        if _retrieve is not None else Studio(db,pinned_methods))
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
    return store,studio

@contextmanager
def materialize(bundle,*,verify_runs=False,artifact_payloads=None):
    b=bounded_bundle(bundle)
    with tempfile.TemporaryDirectory(prefix="song-studio-workspace-") as temp:
        root=Path(temp)
        store,studio=_populate_directory_from_bundle(
            root,b,artifact_payloads=artifact_payloads,persist_artifact_index=True,verify_runs=verify_runs
        )
        yield root,store,studio

def _safe_archive_member(name):
    if not isinstance(name,str) or not 1<=len(name)<=340 or "\\" in name or ":" in name or any(ord(ch)<32 for ch in name):
        return False
    if name in ("RECOVERY_MANIFEST.json","WORKSPACE_BUNDLE.json"):
        return True
    if not name.startswith("journal_artifacts/"):
        return False
    rel=name[len("journal_artifacts/"):]
    return _check_safe_relpath(rel,JOURNAL_ARTIFACT_SUFFIXES)

def _read_bounded_zip_member(zf,info,max_len):
    if (info.external_attr>>16)&0o170000==0o120000:
        raise ValueError("archive symlink entry rejected: "+info.filename)
    if info.is_dir():
        raise ValueError("archive directory entry rejected: "+info.filename)
    if info.file_size<0 or info.file_size>max_len:
        raise ValueError("archive member exceeds size limit: "+info.filename)
    with zf.open(info,"r") as fp:
        data=fp.read(max_len+1)
    if len(data)>max_len or len(data)!=info.file_size:
        raise ValueError("archive member size mismatch: "+info.filename)
    return data

def verify_recovery_archive(archive_path,*,expected_workspace_sha256=None):
    path=Path(archive_path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("recovery archive must be a regular file")
    if path.stat().st_size>MAX_ARCHIVE_BYTES+MAX_BYTES:
        raise ValueError("recovery archive file too large")
    with zipfile.ZipFile(path,"r") as zf:
        infos=zf.infolist()
        names=[i.filename for i in infos]
        if len(names)!=len(set(names)):
            raise ValueError("duplicate archive member")
        if "RECOVERY_MANIFEST.json" not in names or "WORKSPACE_BUNDLE.json" not in names:
            raise ValueError("incomplete recovery archive")
        total_uncompressed=0
        info_map={}
        for info in infos:
            if not _safe_archive_member(info.filename):
                raise ValueError("unsafe archive member path: "+info.filename)
            limit=MAX_BYTES if info.filename in ("RECOVERY_MANIFEST.json","WORKSPACE_BUNDLE.json") else MAX_ARTIFACT_BYTES
            if info.file_size<0 or info.file_size>limit:
                raise ValueError("archive member exceeds size limit: "+info.filename)
            total_uncompressed+=info.file_size
            if total_uncompressed>MAX_ARCHIVE_BYTES+MAX_BYTES:
                raise ValueError("recovery archive exceeds uncompressed budget")
            info_map[info.filename]=info
        manifest_raw=_read_bounded_zip_member(zf,info_map["RECOVERY_MANIFEST.json"],MAX_BYTES)
        manifest=json.loads(manifest_raw.decode("utf-8"))
        if not isinstance(manifest,dict) or manifest.get("format")!=RECOVERY_FORMAT:
            raise ValueError("invalid recovery manifest format")
        required_keys={"format","workspace_format","workspace_sha256","workspace_bundle_file_sha256","record_count","revision_count","run_count","journal_text_count","journal_artifact_count","files"}
        if set(manifest)!=required_keys or not isinstance(manifest["files"],dict):
            raise ValueError("invalid recovery manifest fields")
        if not HEX64.fullmatch(str(manifest["workspace_sha256"])) or not HEX64.fullmatch(str(manifest["workspace_bundle_file_sha256"])):
            raise ValueError("invalid recovery manifest checksums")
        if set(names)!=set(manifest["files"])|{"RECOVERY_MANIFEST.json"}:
            raise ValueError("recovery archive manifest member mismatch")
        bundle_raw=_read_bounded_zip_member(zf,info_map["WORKSPACE_BUNDLE.json"],MAX_BYTES)
        bmeta=manifest["files"].get("WORKSPACE_BUNDLE.json")
        if not isinstance(bmeta,dict) or set(bmeta)!={"bytes","sha256"} or bmeta["bytes"]!=len(bundle_raw) or bmeta["sha256"]!=digest(bundle_raw) or manifest["workspace_bundle_file_sha256"]!=digest(bundle_raw):
            raise ValueError("workspace bundle file checksum mismatch")
        bundle=bounded_bundle(json.loads(bundle_raw.decode("utf-8")))
        actual_ws_sha=sha(bundle)
        if bundle["format"]!=manifest["workspace_format"] or actual_ws_sha!=manifest["workspace_sha256"]:
            raise ValueError("workspace bundle logical checksum mismatch")
        if expected_workspace_sha256 is not None and actual_ws_sha!=expected_workspace_sha256:
            raise ValueError("unexpected workspace checksum")
        arts=bundle.get("journal_artifacts",{})
        expected_art_members={"journal_artifacts/"+rel:meta for rel,meta in arts.items()}
        actual_art_members={k:v for k,v in manifest["files"].items() if k!="WORKSPACE_BUNDLE.json"}
        if set(actual_art_members)!=set(expected_art_members):
            raise ValueError("recovery archive journal_artifacts coverage mismatch")
        payloads={}
        for member,expected_meta in sorted(expected_art_members.items()):
            recorded_meta=actual_art_members[member]
            if recorded_meta!=expected_meta:
                raise ValueError("recovery manifest artifact metadata mismatch: "+member)
            raw=_read_bounded_zip_member(zf,info_map[member],MAX_ARTIFACT_BYTES)
            if len(raw)!=expected_meta["bytes"] or digest(raw)!=expected_meta["sha256"]:
                raise ValueError("recovery artifact hash mismatch: "+member)
            payloads[member[len("journal_artifacts/"):]]=raw
        if (manifest["record_count"]!=len({r["id"] for r in bundle["records"]})
            or manifest["revision_count"]!=len(bundle["records"])
            or manifest["run_count"]!=len(bundle["songs"]["runs"])
            or manifest["journal_text_count"]!=len(bundle.get("journal",{}))
            or manifest["journal_artifact_count"]!=len(arts)):
            raise ValueError("recovery manifest count mismatch")
    return {
        "archive":str(path.resolve()),
        "archive_sha256":digest(path.read_bytes()),
        "manifest":manifest,
        "bundle":bundle,
        "artifact_payloads":payloads,
    }

def export_recovery_archive(target,root=ROOT,db=None):
    target=Path(target).resolve()
    root=Path(root).resolve()
    if target.exists():raise ValueError("recovery archive destination already exists")
    if target.is_relative_to(root/"journal"):raise ValueError("recovery archive cannot be written inside journal/")
    target.parent.mkdir(parents=True,exist_ok=True)
    store=Store(root)
    with store.lock():
        records,inbox,docs,rows,journal,journal_artifacts,has_persisted_v3,artifact_payloads=_scan_workspace_locked(
            root,db,include_journal=True,collect_artifact_bytes=True
        )
        fmt="triple7-workspace/3" if (journal_artifacts or has_persisted_v3) else "triple7-workspace/2"
        bundle={"format":fmt,"records":records,"inbox":inbox,"documents":docs,"songs":rows,"journal":journal}
        if fmt=="triple7-workspace/3":bundle["journal_artifacts"]=journal_artifacts
        bundle=bounded_bundle(bundle)
        bundle_bytes=encode(bundle)
        files_manifest={"WORKSPACE_BUNDLE.json":{"bytes":len(bundle_bytes),"sha256":digest(bundle_bytes)}}
        for rel,meta in sorted(journal_artifacts.items()):
            raw=artifact_payloads[rel]
            if len(raw)!=meta["bytes"] or digest(raw)!=meta["sha256"]:
                raise ValueError("artifact changed during export: "+rel)
            files_manifest["journal_artifacts/"+rel]=dict(meta)
        manifest={
            "format":RECOVERY_FORMAT,
            "workspace_format":bundle["format"],
            "workspace_sha256":sha(bundle),
            "workspace_bundle_file_sha256":digest(bundle_bytes),
            "record_count":len({r["id"] for r in bundle["records"]}),
            "revision_count":len(bundle["records"]),
            "run_count":len(bundle["songs"]["runs"]),
            "journal_text_count":len(journal),
            "journal_artifact_count":len(journal_artifacts),
            "files":files_manifest,
        }
        fd,tmp_str=tempfile.mkstemp(prefix=".recovery-",suffix=".zip",dir=target.parent)
        os.close(fd)
        tmp=Path(tmp_str)
        try:
            with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("WORKSPACE_BUNDLE.json",bundle_bytes)
                for rel in sorted(artifact_payloads):
                    zf.writestr("journal_artifacts/"+rel,artifact_payloads[rel])
                zf.writestr("RECOVERY_MANIFEST.json",encode(manifest))
            verified=verify_recovery_archive(tmp,expected_workspace_sha256=manifest["workspace_sha256"])
            if target.exists():raise ValueError("recovery archive destination already exists")
            os.replace(tmp,target)
            return {
                "archive":str(target),
                "archive_sha256":verified["archive_sha256"],
                "format":RECOVERY_FORMAT,
                "workspace_format":bundle["format"],
                "workspace_sha256":manifest["workspace_sha256"],
                "records":manifest["record_count"],
                "revisions":manifest["revision_count"],
                "runs":manifest["run_count"],
                "journal_text_files":manifest["journal_text_count"],
                "journal_artifacts":manifest["journal_artifact_count"],
            }
        finally:
            if tmp.exists():tmp.unlink()

def restore_recovery_archive(archive_path,target_dir):
    target=Path(target_dir).resolve()
    if target.exists():raise ValueError("restore requires a new destination directory")
    verified=verify_recovery_archive(archive_path)
    bundle=verified["bundle"]
    payloads=verified["artifact_payloads"]
    manifest=verified["manifest"]
    target.mkdir(parents=True,exist_ok=False)
    try:
        store,studio=_populate_directory_from_bundle(
            target,bundle,artifact_payloads=payloads,persist_artifact_index=False,verify_runs=True
        )
        # If workspace was v3 with zero binary artifacts, retain index marker so v3 format round-trips
        if bundle["format"]=="triple7-workspace/3" and not payloads:
            atomic(target/".index"/ARTIFACT_INDEX_FILE,encode({}))
        store.search()
        knowledge_pins(target)
        restored_bundle=export_workspace(target,studio.db,include_journal=True,format_version=bundle["format"])
        if sha(restored_bundle)!=manifest["workspace_sha256"]:
            raise ValueError("restored workspace checksum mismatch")
        return {
            "restored":str(target),
            "workspace_format":restored_bundle["format"],
            "workspace_sha256":sha(restored_bundle),
            "records":manifest["record_count"],
            "revisions":manifest["revision_count"],
            "runs":manifest["run_count"],
            "journal_text_files":manifest["journal_text_count"],
            "journal_artifacts":manifest["journal_artifact_count"],
        }
    except BaseException:
        shutil.rmtree(target,ignore_errors=True)
        raise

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
            canonical=export_workspace(root,studio.db,include_journal=b["format"]!="triple7-workspace/1",format_version=b["format"])
            if sha(canonical)!=sha(b):raise ValueError("round-trip mismatch")
            knowledge_pins(root)
            with self.transaction() as c:
                row=c.execute("SELECT sha256 FROM song_studio_workspace WHERE owner=%s",(self.owner,)).fetchone()
                if row and row[0]!=sha(canonical):raise ValueError("workspace already populated; export and reconcile instead of overwriting")
                if not row:self._save(c,canonical)
        return {"records":len({r["id"] for r in b["records"]}),"revisions":len(b["records"]),"runs":len(b["songs"]["runs"]),"sha256":sha(canonical),"state":"imported_or_identical"}
    def export_bundle(self):
        with self.transaction() as c:return self._load(c)
    def reconcile_dry_run(self,incoming_bundle,*,source_label="incoming",target_label="hosted",check_known_hosted_watchlist=True):
        from song_studio_reconcile import reconcile_bundles
        current_bundle=self.export_bundle()
        return reconcile_bundles(
            incoming_bundle,
            current_bundle,
            source_label=source_label,
            target_label=target_label,
            check_known_hosted_watchlist=check_known_hosted_watchlist,
        )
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
        # journal, journal_artifacts, inbox, assets, paths, source locators, owner identity or runs.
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
