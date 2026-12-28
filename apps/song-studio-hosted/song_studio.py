"""Local creator workbench 0.2. Persistent, staged writing and review.
Creative decisions are attributed to the caller, not deterministic artistic truth.
No external provider requests, private knowledge export or publication."""
import argparse,hashlib,json,re,sqlite3,unicodedata,uuid,math
from contextlib import contextmanager,closing
from datetime import datetime,timezone
from pathlib import Path
from music_kb import ROOT,Store
from song_studio_workflow import (SCHEMAS,TOPICS,FINDING_SCHEMA,FEEDBACK_SCHEMA,OUTCOME_SCHEMA,
    REVISION_MODES,check_schema,required_stages,required_reviews,workflow_contract,
    revision_diff,scope_check,lyric_observations)

VERSION="song-studio/0.2"
GUIDANCE={
 "songwriting-staged-method":"Use applicable stages; separate raw material, planning, writing, critique, revision, selection and translation.",
 "songwriting-semantic-concept-map":"Develop narrator belief, lived evidence, contradiction, behavior, uncertainty and listener inference. Use concrete sensory actions; don't force moral closure.",
 "songwriting-emotional-direction":"Set intensity, restraint, directness, vulnerability, ambivalence and resolution independently; avoid flattening contradictions or forcing optimism.",
 "songwriting-stylistic-dna":"Specify functions of influences: rhythm, narrative, performance, emotion and production. Create original expression; translate references into audible traits.",
 "music-artist-profile":"Separate stable preferences, explicit task instructions, observations and experiments. Allow deliberate departure; don't homogenize the catalog.",
 "songwriting-independent-candidates":"Explore materially distinct concepts, viewpoints or structures rather than synonym substitutions; compare actual drafts.",
 "songwriting-metaphor-validation":"Check intended relationship between image and meaning, context, perspective, novelty and performability; allow purposeful surrealism.",
 "songwriting-isolated-pattern-validation":"Keep negative-example corpus isolated; provide concise specific findings, respect intentional language. No recovered corpus is claimed.",
 "songwriting-failure-taxonomy":"Diagnose concrete problems rather than vague quality labels; distinguish constraint defects from artistic judgments.",
 "songwriting-performed-language":"Shape breath groups, stress, vowels, cadence and rhyme for delivery. Exact melody fit is unknown without analyzed timing evidence.",
 "songwriting-genre-playbooks":"Adapt density, rhyme, narrative, hooks, emotional posture and performance to intended genre or hybrid; no rigid stereotypes.",
 "songwriting-revision-modes":"Preserve exact protected lines and authorized scope; specify metric and target for compression. Measure actual change.",
 "songwriting-standalone-translation":"Style: genre, pulse, players, performance, arc, mix. Lyrics: words and local cues. Exclude: negatives. No chat-dependent references.",
 "suno-lyric-agent-method":"Start with singable words and appropriate section labels; use local cues deliberately and test changes; cues aren't guaranteed commands.",
 "suno-sty-producer-brief":"Describe audible relationships, priorities, grooves and instrument functions rather than keyword piles.",
 "suno-sty-vocal-performer-profile":"Specify register, texture, resonance, attack, articulation, dynamics, phrasing and section contrast without claiming exact voice identity.",
 "suno-sty-field-allocation":"Place global traits in Style, words/local cues in Lyrics, unwanted traits in Exclude; reference audio requires explicit rights and authorization.",
 "suno-int-cross-field-coordination":"Use complementary fields, avoid contradictory cues, log effective settings and compare controlled changes; precedence unproven.",
 "suno-local-cue-scope":"Local cue placement and carryover are experimental; avoid promising exact stop/reset behavior.",
 "songwriting-enforceable-workflow":"Record actual artifacts and stage dependencies; hard checks block packaging; creative quality is separately assessed.",
 "songwriting-execution-receipt":"Preserve artifact hashes, pinned revisions, failed checks, creator choice and limitations.",
 "songwriting-evaluation-benchmark":"Separate adherence, artistic judgment and creator preference; preserve rejected variants; no implied completed benchmark.",
 "songwriting-cross-model-portability":"Use explicit portable intent and observable descriptors; verify actual model behavior before recommending provider roles."
}
STYLE_KEYS=("genre","pulse","players","performance","arc","mix")
WORD=re.compile(r"[^\W_]+(?:['’][^\W_]+)*",re.UNICODE)
LABEL=re.compile(r"^\s*\[[^\]\r\n]+\]\s*$")
def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def sha(x):return hashlib.sha256(canonical(x).encode("utf-8")).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def lyric_lines(s):return [x for x in s.splitlines() if x.strip() and not LABEL.fullmatch(x)]
def words(s):return len(WORD.findall("\n".join(lyric_lines(s))))
def measure(s,metric):return words(s) if metric=="words" else len(lyric_lines(s))
def normalized(s):return "".join(x for x in unicodedata.normalize("NFKC",s).casefold() if unicodedata.category(x)!="Cf")
def bounded(s,n,name,required=True):
    if not isinstance(s,str) or len(s)>n or (required and not s.strip()):raise ValueError("invalid "+name)
    return s
def validate_arrangement_note(note):
    bounded(note,2400,"arrangement",False)
    if not note:return
    m=re.fullmatch(r"Arrangement plan: (\d+) BPM, (2/4|3/4|4/4|5/4|7/4|6/8|9/8|12/8)( \(dotted-quarter pulse\))?, target (\d+):([0-5]\d), (lyric|manual) sections, (.+)",note)
    if not m or not 20<=int(m[1])<=400 or not 15<=60*int(m[4])+int(m[5])<=900 or bool(m[3])!=m[2].endswith("/8"):
        raise ValueError("invalid arrangement")
    rows=m[7].split(" > ")
    if not 1<=len(rows)<=40:raise ValueError("invalid arrangement")
    for row in rows:
        r=re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{0,31} (\d+) bars",row)
        if not r or not 1<=int(r[1])<=128:raise ValueError("invalid arrangement")
def string_list(xs,n,name):
    if not isinstance(xs,list) or len(xs)>n:raise ValueError("invalid "+name)
    return [bounded(x,500,name) for x in xs]
def knowledge_pins(root=ROOT):
    s=Store(root);out=[]
    for rid,g in GUIDANCE.items():
        r=s.get(rid)
        if r["status"]!="reviewed":raise ValueError("unreviewed knowledge: "+rid)
        out.append({"id":rid,"revision":r["revision"],"sha256":sha(r),"guidance":g})
    return out
def make_manifest(brief,mode,source,protected,ratio,tolerance,forbidden,editable_lines=None,compression_metric="words",revision_mode=None):
    if mode not in ("compose","revise","compress","style","instrumental"):raise ValueError("invalid mode")
    bounded(brief,8000,"brief");bounded(source,50000,"source",mode in ("revise","compress"))
    protected=string_list(protected,100,"protected lines");forbidden=string_list(forbidden,100,"forbidden terms")
    if len(set(protected))!=len(protected) or any(x not in source.splitlines() for x in protected):raise ValueError("protected lines must be distinct exact source lines")
    if mode in ("compose","style","instrumental") and (source or protected or editable_lines is not None):raise ValueError("source/scope only for revision")
    if compression_metric not in ("words","lines"):raise ValueError("unsupported compression metric; audio duration not measured")
    if editable_lines is not None:
        if not isinstance(editable_lines,list) or not editable_lines or any(type(i) is not int or not 1<=i<=len(source.splitlines()) for i in editable_lines) or len(set(editable_lines))!=len(editable_lines):raise ValueError("invalid editable lines")
    if mode=="compress":
        if type(ratio) not in (int,float) or not math.isfinite(ratio) or not 0<ratio<1:raise ValueError("compression target required")
        if type(tolerance) not in (int,float) or not math.isfinite(tolerance) or not 0<=tolerance<=.15 or measure(source,compression_metric)==0:raise ValueError("invalid tolerance/source")
    elif ratio is not None:raise ValueError("ratio only for compression")
    if revision_mode is not None and (revision_mode not in REVISION_MODES or mode not in ("revise","compress")):raise ValueError("invalid revision mode")
    if revision_mode=="compression" and mode!="compress":raise ValueError("use compress with a target")
    return {"brief":brief,"mode":mode,"source":source,"protected":protected,"ratio":ratio,"tolerance":tolerance,"forbidden":forbidden,"editable_lines":editable_lines,"compression_metric":compression_metric,"revision_mode":revision_mode or ("compression" if mode=="compress" else "meaning-preserving" if mode=="revise" else None),"metric":compression_metric+"-excluding-pure-section-labels/v1","workflow":VERSION}
def validate(m,p):
    lyrics,style,exclude,title=(p[k] for k in ("lyrics","style","exclude","title"))
    checks=[]
    def check(id,ok,observed,expected):checks.append({"id":id,"passed":bool(ok),"observed":observed,"expected":expected})
    count=words(lyrics);base=words(m["source"])
    if m["mode"]=="instrumental":
        cues=[line.strip() for line in lyrics.splitlines() if line.strip()]
        check("instrumental_cues",count==0 and all(re.fullmatch(r"\[[^\[\]\r\n]+\]",line) for line in cues),count,"only standalone bracketed production cues; no sung words")
    else:
        check("nonempty_lyrics",lyrics=="" if m["mode"]=="style" else count>0,count,"zero for style-only; otherwise >0")
    check("style_length",0<len(style)<=1000,len(style),"1-1000 characters (local policy)")
    check("standalone_style",not re.search(r"\b(same as above|as discussed|previous version|prior chat|see above)\b",normalized(style)),style,"self-contained description")
    old=[x for x in m["source"].splitlines() if x in m["protected"]];new=[x for x in lyrics.splitlines() if x in m["protected"]]
    check("protected_lines",old==new,new,old)
    ok,bad=scope_check(m["source"],lyrics,m.get("editable_lines"));check("editable_scope",ok,bad,[])
    if m["mode"]=="compress":
        metric=m.get("compression_metric","words");a=measure(lyrics,metric);b=measure(m["source"],metric);actual=a/b
        check("compression",abs(actual-m["ratio"])<=m["tolerance"]+1e-12,actual,{"target":m["ratio"],"tolerance":m["tolerance"],"metric":metric,"source_count":b,"candidate_count":a})
    hay=normalized("\n".join((title,lyrics,style,exclude)))
    leaks=[x for x in m["forbidden"] if re.search(r"(?<!\w)"+re.escape(normalized(x))+r"(?!\w)",hay)]
    check("forbidden_terms",not leaks,leaks,[])
    return {"checks":checks,"pass":all(x["passed"] for x in checks),"word_count":count,"source_words":base,"observations":lyric_observations(lyrics),"advisory":"Text-only checks. Meaning, originality, rhyme, musical fit and artistry remain attributed judgments; no audio alignment or Suno result tested."}
@contextmanager
def transaction(db):
    with closing(sqlite3.connect(db,timeout=10,isolation_level=None)) as c:
        c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON");c.execute("BEGIN IMMEDIATE")
        try:yield c;c.commit()
        except BaseException:c.rollback();raise

class Studio:
    def __init__(self,db,pin_loader=knowledge_pins,background_loader=None):
        self.db=Path(db);self.db.parent.mkdir(parents=True,exist_ok=True);self.pin_loader=pin_loader;self.background_loader=background_loader
        with transaction(self.db) as c:
            c.execute("CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,manifest TEXT NOT NULL,manifest_hash TEXT NOT NULL,pins TEXT NOT NULL,pins_hash TEXT NOT NULL,created TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),package TEXT NOT NULL,package_hash TEXT NOT NULL,validation TEXT NOT NULL,created TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(id),kind TEXT NOT NULL,data TEXT NOT NULL,created TEXT NOT NULL)")
    def event(self,c,r,kind,data):
        c.execute("INSERT INTO events(run_id,kind,data,created) VALUES(?,?,?,?)",(r,kind,canonical(data),now()))
    def _events(self,c,rid,kind=None):
        q="SELECT * FROM events WHERE run_id=?";args=[rid]
        if kind:q+=" AND kind=?";args.append(kind)
        return [{"seq":r["seq"],"kind":r["kind"],"data":json.loads(r["data"]),"at":r["created"]} for r in c.execute(q+" ORDER BY seq",args)]
    def _stage_query_text(self,active):
        parts=[]
        avoids=[]
        for stage_name,entry in active.items():
            payload=entry.get("payload") or {}
            if not isinstance(payload,dict):continue
            if stage_name=="intent":
                for k in ("objective","audience","emotional_posture"):
                    if payload.get(k):parts.append(str(payload[k]))
                for item in payload.get("keep") or ():
                    if item:parts.append(str(item))
                for item in payload.get("avoid") or ():
                    if item:avoids.append(f"avoid {item}")
            elif stage_name=="concept":
                for k in ("premise","narrator","belief","contradiction","stakes","turn","subtext","resolution"):
                    if payload.get(k):parts.append(str(payload[k]))
                for item in payload.get("evidence") or ():
                    if item:parts.append(str(item))
            elif stage_name=="identity":
                for k in ("voice","diction","perspective","time","imagery","rhythm"):
                    if payload.get(k):parts.append(str(payload[k]))
                for inf in payload.get("influences") or ():
                    if isinstance(inf,dict):
                        for ik in ("function","traits"):
                            if inf.get(ik):parts.append(str(inf[ik]))
            elif stage_name=="plan":
                for k in ("hook_strategy","rhyme_strategy","performance","contrast"):
                    if payload.get(k):parts.append(str(payload[k]))
                for sec in payload.get("sections") or ():
                    if isinstance(sec,dict):
                        for sk in ("label","purpose","delivery"):
                            if sec.get(sk):parts.append(str(sec[sk]))
                for br in payload.get("branches") or ():
                    if isinstance(br,dict) and br.get("direction"):
                        parts.append(str(br["direction"]))
        out=". ".join(p.strip() for p in parts if isinstance(p,str) and p.strip())
        if avoids:
            out=(out+"; " if out else "")+", ".join(avoids)
        return out
    def _background(self,c,rid,m,active,stage):
        if self.background_loader is None:return None
        saved=self._events(c,rid,"working_copy_saved")
        work=saved[-1]["data"] if saved else {"revision":0,"style":"","reference_notes":""}
        work_context=[work["style"],work["reference_notes"]]
        if work.get("arrangement_note"):work_context.append(work["arrangement_note"])
        context={"manifest":sha(m),"stages":{k:v["sha256"] for k,v in active.items()},"working_revision":work["revision"],"working_context":sha(work_context)}
        # No private lyric text sent to a provider; this is local server retrieval only.
        # Extract semantic values only (never raw JSON keys like 'subtext' or un-negated intent.avoid).
        stage_text=self._stage_query_text(active)
        query_parts=[m["brief"]]+(["instrumental only"] if m["mode"]=="instrumental" else [])+[w for w in work_context if w]+([stage_text] if stage_text else [])
        query="; ".join(p.strip() for p in query_parts if isinstance(p,str) and p.strip())
        packet=self.background_loader(query,stage)
        if not packet["records"]:raise ValueError("background music methods unavailable")
        # Expose the intent-conditioned drafting posture on the real managed
        # writer path. Use immutable creator intent, not an agent-invented
        # theme or excluded style term, and pin the decision in the receipt.
        if m["mode"] not in ("style","instrumental"):
            from song_studio_method_enforcement import build_drafting_method_plan
            drafting=build_drafting_method_plan(m["brief"],mode=m["mode"])
            if drafting.get("composition_posture"):
                packet={**packet,"composition_posture":drafting["composition_posture"]}
        return {**packet,"run_id":rid,"context":context,"receipt_sha256":sha({"run_id":rid,"context":context,"packet":packet})}
    def _background_receipt(self,c,rid,m,active):
        packet=self._background(c,rid,m,active,"pre_draft")
        receipts=self._events(c,rid,"background_retrieved")
        refresh=self._events(c,rid,"knowledge_refreshed")
        if not packet or not receipts or (refresh and receipts[-1]["seq"]<=refresh[-1]["seq"]) or receipts[-1]["data"]!=packet:
            raise ValueError("Refresh the song plan to retrieve current music methods before submitting")
        return packet
    def start(self,brief,mode="compose",source="",protected=None,ratio=None,tolerance=.03,forbidden=None,editable_lines=None,compression_metric="words",revision_mode=None):
        m=make_manifest(brief,mode,source,protected if protected is not None else [],ratio,tolerance,forbidden if forbidden is not None else [],editable_lines,compression_metric,revision_mode)
        pins=self.pin_loader()
        if not pins:raise ValueError("knowledge unavailable")
        with transaction(self.db) as c:
            rid=self._insert_run(c,m,pins)
            background=self._background(c,rid,m,{},"intent")
        return {"background_methods":background,"run_id":rid,"workflow":VERSION,"manifest":m,"manifest_sha256":sha(m),"knowledge":pins,"required_stages":required_stages(mode),"required_reviews":required_reviews(mode),"next":"Record applicable creative stages in dependency order."}
    def _insert_run(self,c,m,pins):
        rid=uuid.uuid4().hex
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?)",(rid,canonical(m),sha(m),canonical(pins),sha(pins),now()))
        self.event(c,rid,"intent_created",{"manifest_hash":sha(m),"pins_hash":sha(pins)})
        return rid
    def create_song(self,request_id,title,brief):
        """Atomically create one initialized draft per immutable request in this workspace.
        Replays return the existing run, never overwrite its working revision.
        Receipts use the existing event table, so export/restore retains them.
        """
        if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
            raise ValueError("invalid creation request")
        title=bounded(title,200,"title").strip()
        brief=bounded(brief,8000,"brief").strip()
        m=make_manifest(brief,"compose","",[],None,.03,[])
        fingerprint=sha({"version":1,"title":title,"brief":brief})
        with transaction(self.db) as c:
            matches=[]
            for row in c.execute("SELECT run_id,data FROM events WHERE kind=?",("song_creation_receipt",)):
                receipt=json.loads(row["data"])
                if receipt.get("request_id")==request_id:
                    matches.append((row["run_id"],receipt))
            if matches:
                if len(matches)!=1 or matches[0][1]!={"request_id":request_id,"request_sha256":fingerprint}:
                    raise ValueError("creation request conflict")
                rid=matches[0][0]
                manifest,_,_=self._load(c,rid,False)
                if self._working_copy(c,rid,manifest)["revision"]<1:
                    raise ValueError("creation receipt has no initialized draft")
                return {"run_id":rid,"replayed":True}
            pins=self.pin_loader()
            if not pins:raise ValueError("knowledge unavailable")
            rid=self._insert_run(c,m,pins)
            self._background(c,rid,m,{},"intent")
            self.event(c,rid,"working_copy_saved",{"revision":1,"title":title,"lyrics":"","style":"","exclude":"","reference_notes":"","updated_at":now(),"source_candidate_id":None})
            self.event(c,rid,"song_creation_receipt",{"request_id":request_id,"request_sha256":fingerprint})
        return {"run_id":rid,"replayed":False}
    def _load(self,c,rid,current=True):
        r=c.execute("SELECT * FROM runs WHERE id=?",(rid,)).fetchone()
        if r is None:raise ValueError("unknown run")
        m=json.loads(r["manifest"]);pins=json.loads(r["pins"])
        if sha(m)!=r["manifest_hash"] or sha(pins)!=r["pins_hash"]:raise ValueError("stored manifest integrity")
        if current and (m.get("workflow")!=VERSION or sha(self.pin_loader())!=r["pins_hash"]):raise ValueError("workflow/knowledge revision changed; history retained; start new run")
        return m,pins,r["manifest_hash"]
    def refresh_knowledge(self,rid,expected_sha256,confirmation):
        """Explicitly adopt current methods in the same song; preserve all historical artifacts."""
        if confirmation!="Refresh methods, preserve history":raise ValueError("explicit refresh confirmation required")
        with transaction(self.db) as c:
            m,old,_=self._load(c,rid,False)
            if m.get("workflow")!=VERSION:raise ValueError("workflow migration required")
            if sha(old)!=expected_sha256:raise ValueError("knowledge changed elsewhere; reopen song")
            fresh=self.pin_loader()
            if not fresh:raise ValueError("current knowledge unavailable")
            if sha(fresh)==sha(old):return {"run_id":rid,"status":"already_current","knowledge_sha256":sha(old)}
            # The immutable event keeps the previous full pin set, not merely its digest.
            receipt={"prior_pins":old,"prior_sha256":sha(old),"new_pins":fresh,"new_sha256":sha(fresh)}
            receipt["receipt_sha256"]=sha(receipt)
            self.event(c,rid,"knowledge_refreshed",receipt)
            c.execute("UPDATE runs SET pins=?,pins_hash=? WHERE id=?",(canonical(fresh),sha(fresh),rid))
        return {"run_id":rid,"status":"refreshed","knowledge_sha256":sha(fresh),"next":"Record the plan again, submit and review a new candidate. Historical versions are retained."}
    def _stages(self,c,rid,m):
        order=required_stages(m["mode"]);active={}
        for e in self._events(c,rid,"creative_stage"):
            d=e["data"];stage=d["stage"]
            if stage not in order:raise ValueError("invalid stage history")
            payload=d["payload"];check_schema(payload,SCHEMAS[stage])
            prev={k:active[k]["sha256"] for k in order[:order.index(stage)] if k in active}
            if len(prev)!=order.index(stage) or d["dependencies"]!=prev or sha({k:v for k,v in d.items() if k!="sha256"})!=d["sha256"]:raise ValueError("stage history integrity")
            for k in order[order.index(stage):]:active.pop(k,None)
            active[stage]=d
        return active
    def record_stage(self,rid,stage,payload,actor="conversation-assistant",model="unknown"):
        bounded(actor,200,"actor");bounded(model,200,"model")
        if stage not in SCHEMAS:raise ValueError("invalid stage")
        check_schema(payload,SCHEMAS[stage])
        if stage=="plan" and len(payload["branches"])==1 and not payload["single_branch_reason"].strip():raise ValueError("single branch requires reason")
        with transaction(self.db) as c:
            m,_,_=self._load(c,rid);order=required_stages(m["mode"]);active=self._stages(c,rid,m)
            if stage not in order:raise ValueError("stage not applicable")
            prior=order[:order.index(stage)]
            if any(k not in active for k in prior):raise ValueError("required prior stage missing")
            d={"stage":stage,"payload":payload,"dependencies":{k:active[k]["sha256"] for k in prior},"actor":actor,"model":model,"receipt_id":uuid.uuid4().hex}
            d["sha256"]=sha(d);self.event(c,rid,"creative_stage",d)
            background=self._background(c,rid,m,self._stages(c,rid,m),"pre_draft" if stage=="plan" else stage)
            if background is not None and stage=="plan":self.event(c,rid,"background_retrieved",background)
        return {"background_methods":background,"run_id":rid,"stage":stage,"artifact_sha256":d["sha256"],"state":"recorded","provenance":"caller-declared creative artifact"}
    def _raw_candidate(self,c,rid,cid):
        r=c.execute("SELECT * FROM candidates WHERE run_id=? AND id=?",(rid,cid)).fetchone()
        if not r:raise ValueError("unknown candidate for run")
        p=json.loads(r["package"])
        if sha(p)!=r["package_hash"]:raise ValueError("candidate integrity")
        return p,json.loads(r["validation"]),r["package_hash"]
    def _evaluate_candidate_methods(self,c,rid,m,active,p,cid=None,ph=None):
        from song_studio_method_enforcement import evaluate_candidate_method_application
        retrieved_tids=[]
        bg_events=self._events(c,rid,"background_retrieved")
        pinned=next((e["data"] for e in reversed(bg_events)
                     if p.get("background_receipt") and e["data"].get("receipt_sha256")==p["background_receipt"]),{})
        op_intel=pinned.get("operational_intelligence") or {}
        if op_intel:
            retrieved_tids=[t["id"] for t in op_intel.get("techniques",[]) if isinstance(t,dict) and "id" in t]
        decls=p.get("method_declarations") or {}
        reviews_list=list(self._reviews(c,rid,cid,ph).values()) if (cid and ph) else []
        listening_ev=None
        if cid:
            for fev in reversed(self._events(c,rid,"creator_feedback")):
                fdata=fev["data"]
                if fdata.get("candidate_id")==cid and isinstance(fdata.get("outcome"),dict):
                    listening_ev=fdata["outcome"]
                    break
        parent_lyrics=None
        if p.get("parent_candidate_id"):
            try:
                parent_pkg,_,_=self._raw_candidate(c,rid,p["parent_candidate_id"])
                parent_lyrics=parent_pkg.get("lyrics","")
            except Exception:
                parent_lyrics=None
        saved_wc=self._events(c,rid,"working_copy_saved")
        arr_note=p.get("arrangement_note") or (saved_wc[-1]["data"].get("arrangement_note") if saved_wc else None)
        active_plan=active.get("plan",{}).get("payload") if isinstance(active,dict) else None
        return evaluate_candidate_method_application(
            {"request":m["brief"],"mode":m["mode"],"source_text":m["source"],"protected":m["protected"],"forbidden":m["forbidden"]},
            {k:p[k] for k in ("title","lyrics","style","exclude")},
            production_path=op_intel.get("production_decision_path"),
            retrieved_technique_ids=retrieved_tids,
            declared_applied_techniques=decls.get("applied_techniques") or (),
            declared_overrides=decls.get("technique_overrides") or (),
            reference_receipt=decls.get("reference_receipt"),
            reference_skip_reason=decls.get("reference_skip_reason"),
            model_critique_reviews=reviews_list,
            listening_evidence=listening_ev,
            active_plan=active_plan,
            parent_lyrics=parent_lyrics,
            arrangement_note=arr_note,
        )
    def submit(self,rid,title,lyrics,style_parts,exclude="",writer="declared_external",parent_candidate_id=None,revision_note="",branch=None,model="unknown",breakdown=None,vocal_direction=None,applied_techniques=None,technique_overrides=None,reference_receipt=None,reference_skip_reason=None):
        bounded(title,200,"title");bounded(lyrics,50000,"lyrics",False);bounded(exclude,2000,"exclude",False);bounded(model,200,"model")
        if writer not in ("declared_external","synthetic_fixture"):raise ValueError("invalid writer provenance")
        if breakdown is not None and vocal_direction is not None:raise ValueError("cannot combine instrumental breakdown and vocal direction")
        if not isinstance(style_parts,dict) or set(style_parts)!=set(STYLE_KEYS):raise ValueError("six style fields required")
        style="; ".join(bounded(style_parts[k],1000,k).strip() for k in STYLE_KEYS)
        with transaction(self.db) as c:
            m,pins,mh=self._load(c,rid);active=self._stages(c,rid,m);order=required_stages(m["mode"])
            if any(k not in active for k in order):raise ValueError("creative planning incomplete")
            if m["mode"]=="style" and lyrics:raise ValueError("style-only must not invent lyrics")
            if breakdown is not None:
                from song_studio_breakdown import verify_breakdown
                if m["mode"]!="instrumental" or not verify_breakdown(breakdown):raise ValueError("invalid compiled breakdown or song mode")
                pkg=breakdown["package"]
                if lyrics!=pkg["lyrics"] or exclude!=pkg["exclude"]:raise ValueError("compiled breakdown fields changed")
                style=pkg["style"]
            if vocal_direction is not None:
                from song_studio_vocal_director import verify_vocal_package
                if m["mode"]!="compose" or not verify_vocal_package(vocal_direction):raise ValueError("invalid compiled vocal direction or song mode")
                vf=vocal_direction["fields"]
                if title!=vf["title"] or lyrics!=vf["lyrics"] or exclude!=vf["exclude"]:raise ValueError("compiled vocal direction fields changed")
                style=vf["style"]
            branches=[x["name"] for x in active["plan"]["payload"]["branches"]]
            if branch is not None and branch not in branches:raise ValueError("unknown branch")
            p={"title":title,"lyrics":lyrics,"style":style,"exclude":exclude,"style_parts":style_parts,"writer":writer,"model":model,"manifest_sha256":mh,"workflow":VERSION,"stage_refs":{k:active[k]["sha256"] for k in order},"branch":branch or branches[0],"parent_candidate_id":parent_candidate_id,"revision_note":revision_note}
            if breakdown is not None:
                p["breakdown_execution"]=breakdown
                p["arrangement_note"]=breakdown["package"]["arrangement_note"]
            if vocal_direction is not None:
                p["vocal_execution"]=vocal_direction
            if any(x is not None for x in (applied_techniques,technique_overrides,reference_receipt,reference_skip_reason)):
                clean_applied=string_list(list(applied_techniques),40,"applied techniques") if applied_techniques is not None else []
                clean_overrides=string_list(list(technique_overrides),20,"technique overrides") if technique_overrides is not None else []
                clean_skip=bounded(reference_skip_reason,500,"reference skip reason",False) if reference_skip_reason is not None else None
                if reference_receipt is not None and not isinstance(reference_receipt,dict):
                    raise ValueError("invalid reference receipt")
                p["method_declarations"]={"applied_techniques":clean_applied,"technique_overrides":clean_overrides,"reference_receipt":reference_receipt,"reference_skip_reason":clean_skip}
            if parent_candidate_id is not None:
                bounded(revision_note,8000,"revision note")
                parent,_,_=self._raw_candidate(c,rid,parent_candidate_id)
                if all(parent.get(k)==p[k] for k in ("title","lyrics","style","exclude")):raise ValueError("identical revision")
                p["diff"]=revision_diff(parent["lyrics"],lyrics)
            else:p["diff"]=revision_diff(m["source"],lyrics) if m["source"] else None
            if self.background_loader is not None:
                p["background_receipt"]=self._background_receipt(c,rid,m,active)["receipt_sha256"]
            v=validate(m,p);cid=uuid.uuid4().hex;ph=sha(p)
            c.execute("INSERT INTO candidates VALUES(?,?,?,?,?,?)",(cid,rid,canonical(p),ph,canonical(v),now()))
            self.event(c,rid,"candidate_checked",{"candidate_id":cid,"package_sha256":ph,"pass":v["pass"],"writer":writer})
            method_enf=self._evaluate_candidate_methods(c,rid,m,active,p,cid,ph)
        return {"run_id":rid,"candidate_id":cid,"package_sha256":ph,"validation":v,"method_enforcement":method_enf,"draft":p,"package":None}
    def submit_breakdown(self,rid,title,duration=30,profile="deathcore",bpm=160,model="v6.1"):
        from song_studio_breakdown import build_breakdown,PROFILES
        if model not in ("v6.1","v6.1-wild","v6","v6-wild"):raise ValueError("unsupported model")
        result=build_breakdown(duration,profile,bpm)
        pkg=result["package"];profile_data=PROFILES[profile]
        style_parts={"genre":profile_data["genre"],"pulse":f"{bpm} BPM, 4/4, half-time feel","players":profile_data["players"],"performance":profile_data["performance"],"arc":"Immediate heavy riff; variation; final synchronized hit and short decay","mix":profile_data["mix"]}
        return self.submit(rid,title,pkg["lyrics"],style_parts,pkg["exclude"],model=model,breakdown=result)
    def _candidate(self,c,rid,cid):
        m,pins,mh=self._load(c,rid);p,stored,ph=self._raw_candidate(c,rid,cid)
        refresh=self._events(c,rid,"knowledge_refreshed")
        if refresh:
            created=[e for e in self._events(c,rid,"candidate_checked") if e["data"].get("candidate_id")==cid]
            if len(created)!=1 or created[0]["seq"]<=refresh[-1]["seq"]:raise ValueError("historical candidate; review a new revision with current methods")
        active=self._stages(c,rid,m);order=required_stages(m["mode"])
        if p.get("manifest_sha256")!=mh or any(k not in active for k in order) or p.get("stage_refs")!={k:active[k]["sha256"] for k in order}:raise ValueError("candidate context stale")
        if p.get("background_receipt") is not None:
            if self._background_receipt(c,rid,m,active)["receipt_sha256"]!=p["background_receipt"]:raise ValueError("candidate research context stale")
        v=validate(m,p)
        if v!=stored:raise ValueError("validation drift")
        if not v["pass"]:raise ValueError("hard constraints failed")
        return p,v,ph,pins,m
    def _reviews(self,c,rid,cid,ph):
        out={}
        for e in self._events(c,rid,"candidate_review"):
            d=e["data"]
            if d.get("candidate_id")!=cid:continue
            if d.get("package_sha256")!=ph or sha({k:v for k,v in d.items() if k!="sha256"})!=d.get("sha256") or d["dimension"] in out:raise ValueError("review integrity")
            out[d["dimension"]]=d
        return out
    def critique_context(self,rid,cid,dimension):
        with transaction(self.db) as c:
            p,v,ph,pins,m=self._candidate(c,rid,cid)
            if dimension not in required_reviews(m["mode"]):raise ValueError("dimension not applicable")
            stages=self._stages(c,rid,m)
            method_enf=self._evaluate_candidate_methods(c,rid,m,stages,p,cid,ph)
            instruction="Review this exact text and brief; literal quote anchors, concrete effect/action for each topic; retain or revise. Declare independence truthfully."
            from song_studio_production_path import rap_payoff_review
            payoff=rap_payoff_review(m["brief"],p["lyrics"])
            if dimension=="semantic" and payoff:
                instruction+=" For the meaning finding, quote performed language and assess independent local payoff units. For narrator, judge the intended stance; no imposed moral or plot. For emotion, quote the exact closing line and judge its actual impact as an ending. Do not accept on rhyme, profanity or contrast alone. Recommend revise when the local payoff or ending fails."
            return {"run_id":rid,"candidate_id":cid,"package_sha256":ph,"dimension":dimension,"topics":TOPICS[dimension],"brief":m["brief"],"intent":stages["intent"]["payload"],"concept":stages.get("concept",{}).get("payload"),"candidate":{k:p[k] for k in ("title","lyrics","style","exclude")},"hard_checks":v,"method_enforcement":method_enf,"lyric_payoff_review":payoff if dimension=="semantic" else None,"instruction":instruction}
    def record_review(self,rid,cid,package_sha256,dimension,findings,recommendation,reviewer="conversation-assistant",model="unknown",independent=False):
        bounded(reviewer,200,"reviewer");bounded(model,200,"model")
        if recommendation not in ("retain","revise") or type(independent) is not bool:raise ValueError("invalid review")
        if not isinstance(findings,list) or not findings:raise ValueError("findings required")
        for f in findings:check_schema(f,FINDING_SCHEMA)
        with transaction(self.db) as c:
            p,v,ph,pins,m=self._candidate(c,rid,cid)
            if ph!=package_sha256 or dimension not in required_reviews(m["mode"]):raise ValueError("review target mismatch")
            if len(findings)!=len(TOPICS[dimension]) or {f["topic"] for f in findings}!=set(TOPICS[dimension]):raise ValueError("incomplete review topics")
            if any(not any(f["quote"] in p[k] for k in ("title","lyrics","style","exclude")) for f in findings):raise ValueError("unanchored review")
            if dimension=="semantic" and recommendation=="retain":
                from song_studio_production_path import rap_payoff_review
                payoff=rap_payoff_review(m["brief"],p["lyrics"])
                if payoff:
                    closing=payoff["closing_line"]
                    final=next(f for f in findings if f["topic"]=="emotion")
                    meaning=next(f for f in findings if f["topic"]=="meaning")
                    performed_text=re.sub(r"\[[^\]]*\]","",p["lyrics"])
                    if final["quote"]!=closing:
                        raise ValueError("Anchor the emotion review to the exact performed closing line for the rap payoff review")
                    if meaning["quote"] not in performed_text:
                        raise ValueError("Anchor the meaning review to performed lyric language, not production cues")
            if dimension=="cross_field" and p.get("background_receipt") is not None:
                packet=self._background_receipt(c,rid,m,self._stages(c,rid,m))
                valid_ids={r["id"] for r in packet["records"]}
                actions=[f["action"] for f in findings]
                applied=any(any(a.startswith("Knowledge "+rid+": ") and len(a.split(": ",1)[1].strip())>=12 for rid in valid_ids) for a in actions)
                override=any(a.startswith("Knowledge override: ") and len(a.split(": ",1)[1].strip())>=20 for a in actions)
                path=(packet.get("operational_intelligence") or {}).get("production_decision_path") or {}
                if recommendation=="retain" and path.get("listener_methods"):
                    from song_studio_production_path import listener_application
                    audit=listener_application(p,path)
                    if audit["needs_review"] and not override:
                        raise ValueError("Revise missing production relationships or explain a Knowledge override: "+", ".join(audit["needs_review"]))
                    if not any(len(f["quote"].split())>=3 and f["quote"] in p["style"] for f in findings):
                        raise ValueError("Anchor the listener prediction to a specific production phrase in Style")
                if not (applied or override):raise ValueError("Cross-field review requires an anchored Knowledge <retrieved ID>: rationale or Knowledge override: reason")
            if dimension in self._reviews(c,rid,cid,ph):raise ValueError("review immutable; revise candidate instead")
            d={"candidate_id":cid,"package_sha256":ph,"dimension":dimension,"findings":findings,"recommendation":recommendation,"reviewer":reviewer,"model":model,"independence":"caller-declared independent; not verified" if independent else "self-review or unspecified; not independent"}
            d["sha256"]=sha(d);self.event(c,rid,"candidate_review",d)
        return d
    def _eligible(self,c,rid,cid):
        p,v,ph,pins,m=self._candidate(c,rid,cid);reviews=self._reviews(c,rid,cid,ph)
        if any(k not in reviews or reviews[k]["recommendation"]!="retain" for k in required_reviews(m["mode"])):raise ValueError("required reviews missing or request revision")
        return p,v,ph,pins,m,reviews
    def package(self,rid,cid):
        with transaction(self.db) as c:
            p,v,ph,pins,m,reviews=self._eligible(c,rid,cid)
            selected=any(e["data"].get("package_sha256")==ph and e["data"].get("candidate_id")==cid for e in self._events(c,rid,"creator_selection_declared"))
            return {"run_id":rid,"candidate_id":cid,"package_sha256":ph,"status":"creator_selection_declared" if selected else "validated_draft","package":p,"validation":v,"reviews":reviews,"knowledge":[{"id":x["id"],"revision":x["revision"],"sha256":x["sha256"]} for x in pins],"generation":"not_sent_to_Suno"}
    def select(self,rid,cid,package_sha256,confirmation):
        if confirmation!="I approve this exact package":raise ValueError("explicit creator approval required")
        with transaction(self.db) as c:
            p,v,ph,pins,m,reviews=self._eligible(c,rid,cid)
            if ph!=package_sha256:raise ValueError("approval hash mismatch")
            if not any(e["data"].get("candidate_id")==cid and e["data"].get("package_sha256")==ph for e in self._events(c,rid,"creator_selection_declared")):self.event(c,rid,"creator_selection_declared",{"candidate_id":cid,"package_sha256":ph,"authority":"local caller declaration, not authenticated identity"})
        return self.package(rid,cid)
    def prepare_suno_handoff(self,rid,cid,package_sha256):
        """Prepare only the exact approved and still eligible candidate, never dispatch it."""
        with transaction(self.db) as c:
            p,v,ph,pins,m,reviews=self._eligible(c,rid,cid)
            if ph!=package_sha256:raise ValueError("handoff hash mismatch")
            approvals=[e for e in self._events(c,rid,"creator_selection_declared") if e["data"].get("candidate_id")==cid and e["data"].get("package_sha256")==ph]
            if len(approvals)!=1:raise ValueError("Explicit creator selection required for Suno handoff")
            if re.search(r"(?:^|;)\s*Arrangement plan:",p["style"],re.I):
                raise ValueError("Remove planner metadata and review the revised Style before handoff")
            fields={k:p[k] for k in ("title","lyrics","style","exclude")}
            binding={"candidate_id":cid,"package_sha256":ph,"fields_sha256":sha(fields),"selection_seq":approvals[0]["seq"],"review_hashes":{k:r["sha256"] for k,r in reviews.items()},"target":"Suno","status":"prepared_not_sent"}
            provider_options=None
            if m["mode"]=="instrumental":
                provider_options={"instrumental":True}
                if "breakdown_execution" in p:
                    from song_studio_breakdown import verify_breakdown
                    compiled=p["breakdown_execution"]
                    if not verify_breakdown(compiled) or any(p[k]!=compiled["package"][k] for k in ("lyrics","style","exclude","arrangement_note")):raise ValueError("compiled breakdown changed; review a new candidate")
                    provider_options.update({"model":p["model"],"duration":compiled["planned_seconds"],"duration_strict":True})
                binding["provider_options_sha256"]=sha(provider_options)
            elif "vocal_execution" in p:
                from song_studio_vocal_director import verify_vocal_package
                compiled=p["vocal_execution"]
                if m["mode"]!="compose" or not verify_vocal_package(compiled) or any(p[k]!=compiled["fields"][k] for k in ("title","lyrics","style","exclude")):
                    raise ValueError("compiled vocal direction changed; review a new candidate")
                provider_options=dict(compiled["provider_options"])
                binding["provider_options_sha256"]=sha(provider_options)
            receipts=[e["data"] for e in self._events(c,rid,"suno_handoff_prepared") if e["data"].get("candidate_id")==cid]
            if receipts:
                if len(receipts)!=1 or {k:v for k,v in receipts[0].items() if k!="receipt_sha256"}!=binding or receipts[0].get("receipt_sha256")!=sha(binding):
                    raise ValueError("handoff receipt integrity")
                receipt=receipts[0]
            else:
                receipt={**binding,"receipt_sha256":sha(binding)}
                self.event(c,rid,"suno_handoff_prepared",receipt)
            result={"run_id":rid,"candidate_id":cid,"package_sha256":ph,"fields":fields,"receipt_sha256":receipt["receipt_sha256"],"status":"prepared_not_sent"}
            if provider_options is not None:result["provider_options"]=provider_options
            return result
    def feedback(self,rid,cid,package_sha256,payload,outcome=None,scope="song"):
        if scope!="song":raise ValueError("canonical learning requires existing reviewed proposal workflow")
        check_schema(payload,FEEDBACK_SCHEMA)
        if outcome is not None:check_schema(outcome,OUTCOME_SCHEMA)
        with transaction(self.db) as c:
            self._load(c,rid,False);p,v,ph=self._raw_candidate(c,rid,cid)
            if ph!=package_sha256:raise ValueError("feedback hash mismatch")
            d={"candidate_id":cid,"package_sha256":ph,"feedback":payload,"outcome":outcome,"scope":scope,"authority":"caller-declared"}
            self.event(c,rid,"creator_feedback",d)
        return d
    def _working_copy(self,c,rid,manifest):
        events=self._events(c,rid,"working_copy_saved")
        if events:return events[-1]["data"]
        row=c.execute("SELECT id,package FROM candidates WHERE run_id=? ORDER BY created DESC,id DESC LIMIT 1",(rid,)).fetchone()
        draft=json.loads(row["package"]) if row else {}
        return {"revision":0,"title":draft.get("title","Untitled song"),"lyrics":draft.get("lyrics",manifest.get("source","")),"style":draft.get("style",""),"exclude":draft.get("exclude",""),"reference_notes":"","updated_at":None,"source_candidate_id":row["id"] if row else None}
    def save_working_copy(self,rid,expected_revision,title,lyrics,style,exclude="",reference_notes="",source_candidate_id=None,request_id=None,arrangement_note=None):
        bounded(title,200,"title");bounded(lyrics,50000,"lyrics",False);bounded(style,1000,"style",False);bounded(exclude,2000,"exclude",False);bounded(reference_notes,16000,"reference notes",False)
        if type(expected_revision) is not int or expected_revision<0:raise ValueError("invalid working-copy revision")
        if request_id is not None and (not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id)):
            raise ValueError("invalid save request")
        payload={"revision":expected_revision,"title":title,"lyrics":lyrics,"style":style,"exclude":exclude,"reference_notes":reference_notes,"source_candidate_id":source_candidate_id}
        if arrangement_note is not None:
            validate_arrangement_note(arrangement_note)
            payload["arrangement_note"]=arrangement_note
        fingerprint=sha(payload) if request_id is not None else None
        with transaction(self.db) as c:
            m,_,_=self._load(c,rid,False)
            previous=self._working_copy(c,rid,m)
            if request_id is not None:
                receipts=[e["data"] for e in self._events(c,rid,"working_copy_save_receipt") if e["data"].get("request_id")==request_id]
                if receipts:
                    if receipts!=[{"request_id":request_id,"request_sha256":fingerprint,"revision":expected_revision+1}]:
                        raise ValueError("save request conflict")
                    if previous["revision"]!=expected_revision+1:
                        raise ValueError("Song changed elsewhere. Reload before saving.")
                    return previous
            if previous["revision"]!=expected_revision:raise ValueError("Song changed elsewhere. Reload before saving.")
            if source_candidate_id is not None:self._raw_candidate(c,rid,source_candidate_id)
            data={"revision":expected_revision+1,"title":title,"lyrics":lyrics,"style":style,"exclude":exclude,"reference_notes":reference_notes,"updated_at":now(),"source_candidate_id":source_candidate_id if source_candidate_id is not None else previous.get("source_candidate_id")}
            if arrangement_note is not None or "arrangement_note" in previous:
                data["arrangement_note"]=previous.get("arrangement_note","") if arrangement_note is None else arrangement_note
            self.event(c,rid,"working_copy_saved",data)
            if request_id is not None:
                self.event(c,rid,"working_copy_save_receipt",{"request_id":request_id,"request_sha256":fingerprint,"revision":data["revision"]})
        return data
    def set_history_archived(self,rid,entry_ids,archived):
        if type(archived) is not bool or not isinstance(entry_ids,list) or not 1<=len(entry_ids)<=200 or any(not isinstance(x,str) for x in entry_ids) or len(set(entry_ids))!=len(entry_ids):
            raise ValueError("invalid history selection")
        with transaction(self.db) as c:
            m,_,_=self._load(c,rid,False)
            current=self._working_copy(c,rid,m)
            ids={"saved:"+str(e["data"]["revision"]) for e in self._events(c,rid,"working_copy_saved")}
            ids.update("candidate:"+r["id"] for r in c.execute("SELECT id FROM candidates WHERE run_id=?",(rid,)))
            active="saved:"+str(current["revision"]) if current["revision"] else "candidate:"+str(current.get("source_candidate_id"))
            if not set(entry_ids)<=ids or (archived and active in entry_ids):
                raise ValueError("unknown history entry or current version selected")
            self.event(c,rid,"history_visibility",{"entry_ids":entry_ids,"archived":archived})
        return {"run_id":rid,"entry_ids":entry_ids,"archived":archived}
    def get_run(self,rid):
        with transaction(self.db) as c:
            m,pins,mh=self._load(c,rid,False);events=self._events(c,rid);rows=[]
            for r in c.execute("SELECT id FROM candidates WHERE run_id=? ORDER BY created,id",(rid,)):
                p,v,ph=self._raw_candidate(c,rid,r["id"]);rows.append({"candidate_id":r["id"],"package_sha256":ph,"draft":p,"validation":v,"reviews":self._reviews(c,rid,r["id"],ph)})
            try:current=m.get("workflow")==VERSION and sha(self.pin_loader())==sha(pins)
            except Exception:current=False
            active=self._stages(c,rid,m) if m.get("workflow")==VERSION else {}
            background=self._background(c,rid,m,active,"resume") if current else None
            return {"background_methods":background,"run_id":rid,"manifest":m,"knowledge":pins,"knowledge_sha256":sha(pins),"current":current,"active_stages":active,"next_stage":next((k for k in required_stages(m["mode"]) if k not in active),None),"events":events,"candidates":rows,"working_copy":self._working_copy(c,rid,m)}
    def evaluate_candidate(self,rid,cid):
        with transaction(self.db) as c:
            m,_,_=self._load(c,rid,False);p,_,ph=self._raw_candidate(c,rid,cid)
            active=self._stages(c,rid,m) if m.get("workflow")==VERSION else {}
            return self._evaluate_candidate_methods(c,rid,m,active,p,cid,ph)
    def compare(self,rid):
        run=self.get_run(rid)
        enriched=[]
        with transaction(self.db) as c:
            m,_,_=self._load(c,rid,False)
            active=self._stages(c,rid,m) if m.get("workflow")==VERSION else {}
            for row in run["candidates"]:
                enf=self._evaluate_candidate_methods(c,rid,m,active,row["draft"],row["candidate_id"],row["package_sha256"])
                enriched.append({**row,"method_enforcement":enf})
        return {"run_id":rid,"current":run["current"],"candidates":enriched,"note":"Compare actual drafts, hard checks, method enforcement receipts, and attributed reviews; no automatic artistic ranking."}

def main():
    parser=argparse.ArgumentParser(description="Local songwriting studio; JSON requests, no provider calls.")
    parser.add_argument("operation",choices=["start","record_stage","submit","critique_context","record_review","package","select","feedback","get_run","compare"]);parser.add_argument("request",type=Path)
    args=parser.parse_args();s=Studio(ROOT/"studio"/"runs.sqlite3")
    print(json.dumps(getattr(s,args.operation)(**json.loads(args.request.read_text(encoding="utf-8"))),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
