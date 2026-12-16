"""Regression tests for versioned workspace export/restoration (v1/v2/v3 + verified recovery archive)
and non-destructive dry-run knowledge/workspace reconciliation."""
import copy,contextlib,hashlib,io,json,os,tempfile,time,unittest,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from music_kb import ROOT,Store,FIELDS,encode,digest,atomic
from song_studio import Studio,GUIDANCE,knowledge_pins,sha
from song_studio_workflow import TOPICS
from song_studio_host import Settings,OwnerVerifier,create_app
from song_studio_host_store import (
 Workspace,bounded_bundle,export_workspace,materialize,
 export_recovery_archive,verify_recovery_archive,restore_recovery_archive,
 MAX_ARTIFACT_BYTES,RECOVERY_FORMAT,
)
from song_studio_research_import import merge_research
from song_studio_reconcile import (
 reconcile_bundles,audit_bundle_integrity,load_snapshot_source,
 KNOWN_HOSTED_ONLY_RECORDS,KNOWN_HOSTED_ONLY_PROPOSALS,
)

def _make_source(rid,content="Synthetic primary source",visibility="local",status="reviewed"):
    return {
        "id":rid,"type":"source","title":"Source "+rid,"content":content,
        "status":status,"evidence_type":"firsthand","source_ids":[],
        "tags":["test","source"],"platform":"Suno","model_version":"v6.1",
        "confidence_rationale":"Synthetic fixture","visibility":visibility,
        "rights":"Synthetic test fixture","details":{"creator":"Fixture","locator":"local:test","accessed_at":"2026-12-16"},
        "supersedes":[],
    }

def _make_knowledge(rid,source_ids=("src-base",),content=None,visibility="local",status="reviewed",creative=False):
    det={"domain":"creative_playbook" if creative else "engineering_meta","creative_retrieval":bool(creative)}
    if creative:
        det["playbook_pack"]="pack-2-style-descriptors"
        det["playbook_card"]={
            "pack_id":"pack-2-style-descriptors","pack_title":"Style","card_order":1,
            "activation_condition":"always","stages":["develop","compose","style","package","critique","revise"],
            "genres":["all-genres","metal"],"task_modes":["field-allocation","descriptor-engineering","genre-routing","prosody-check"],
            "applicable_models":["model-independent"],"evidence_status":"synthetic",
            "acceptance_test":"synthetic check","house_bracket_compliant":True,
        }
    return {
        "id":rid,"type":"knowledge","title":"Knowledge "+rid,
        "content":content or ("Operational synthetic guidance for "+rid),
        "status":status,"evidence_type":"inference","source_ids":list(source_ids),
        "tags":["test","method"],"platform":"Suno","model_version":"v6.1",
        "confidence_rationale":"Synthetic fixture","visibility":visibility,
        "rights":"Synthetic test fixture","details":det,"supersedes":[],
    }

def _seed_complete_fixture_root(root:Path,*,include_binaries=True,include_song_lifecycle=True):
    store=Store(root)
    p0=store.propose(_make_source("src-base","Foundational synthetic source"),0,"tester","seed")
    store.promote(p0["proposal_id"],"maintainer","approved")
    for idx,gid in enumerate(sorted(GUIDANCE)):
        p=store.propose(
            _make_knowledge(gid,("src-base",),f"Unique operational guidance {idx} for {gid}",creative=(idx<4)),
            0,"tester","seed guidance pin",
        )
        store.promote(p["proposal_id"],"maintainer","approved")
    # Add one pending and one rejected proposal in inbox
    store.propose(_make_source("src-pending-item","Pending source body"),0,"tester","pending check")
    rej=store.propose(_make_source("src-rejected-item","Rejected source body"),0,"tester","reject check")
    store.reject(rej["proposal_id"],"maintainer","not needed")

    for doc_name in ("AGENTS.md","README.md","ARCHITECTURE.md","RESEARCH_METHOD.md","CURRENT_HANDOFF.md"):
        atomic(root/doc_name,f"# {doc_name}\nSynthetic document.\n".encode("utf-8"))

    atomic(root/"journal"/"2026-12-16-notes.md",b"# Sprint note\n Verified synthetic note.\n")
    atomic(root/"journal"/"sub"/"trace.json",b'{"ok": true}\n')
    if include_binaries:
        atomic(root/"journal"/"previews"/"desktop.png",b"\x89PNG\r\n\x1a\nsynthetic-png-payload")
        atomic(root/"journal"/"sources"/"paper.pdf",b"%PDF-1.4\nsynthetic-pdf-bytes\n%%EOF\n")
        atomic(root/"journal"/"sources"/"brief.docx",b"PK\x03\x04synthetic-docx-payload")
        atomic(root/"journal"/"transfer"/"script.js",b"const ok = true;\n")
        atomic(root/"journal"/"transfer"/"blob.b64",b"c3ludGhldGlj\n")

    db=root/"studio"/"runs.sqlite3"
    try:
        from song_studio_background import retrieve
        studio=Studio(db,lambda:knowledge_pins(root),lambda q,s:retrieve(store,q,s))
    except TypeError:
        studio=Studio(db,lambda:knowledge_pins(root))

    run_info=None
    if include_song_lifecycle:
        started=studio.start("Write a gritty metal song about a stalled freight elevator",mode="compose")
        rid=started["run_id"]
        studio.record_stage(rid,"intent",{
            "objective":"Gritty atmospheric metal song about indecision",
            "audience":"Rock and metal listeners",
            "emotional_posture":"Restrained verse tension into cathartic chorus",
            "keep":["elevator motif"],"avoid":["cliches"],"assumptions":["124 BPM"],
        })
        studio.record_stage(rid,"concept",{
            "premise":"Freight elevator stalled between floors",
            "narrator":"First-person operator",
            "belief":"Waiting feels safer than choosing",
            "evidence":["Thumb hovers on the stop switch"],
            "contradiction":"Holds the switch while blaming the cable",
            "stakes":"Isolation and lost time",
            "turn":"Counterweight drops",
            "subtext":"Fear of commitment",
            "resolution":"Unresolved open door",
        })
        studio.record_stage(rid,"identity",{
            "voice":"Contralto chest-to-scream","diction":"Concrete industrial nouns",
            "perspective":"First person","time":"Present tense","imagery":"Mechanical shaft",
            "rhythm":"Syncopated four-stress bars",
            "influences":[{"function":"groove","traits":"Low syncopated chugs","source":"original synthesis"}],
        })
        studio.record_stage(rid,"plan",{
            "sections":[
                {"label":"Verse 1","purpose":"Establish stalled car","energy":"low","delivery":"clean hushed"},
                {"label":"Chorus","purpose":"Release tension","energy":"high","delivery":"harsh scream"},
            ],
            "hook_strategy":"Blunt physical command","rhyme_strategy":"Slant and open vowel",
            "performance":"Clean to harsh contrast","contrast":"Sparse verse vs dense chorus",
            "branches":[{"name":"lift","direction":"Mechanical shaft motif"},{"name":"stairwell","direction":"Locked fire exit"}],
            "single_branch_reason":"",
        })
        cand=studio.submit(
            rid,"Between Floors",
            "[Verse 1]\n[Vocal: Clean mid-register singing]\n[Vocal Delivery: Hushed tension]\n\nCable hums inside the shaft\n\n[Chorus]\n[Vocal: Harsh scream]\n[Vocal Delivery: Cathartic release]\n\nPRY THE DOORS!\n",
            dict(genre="Atmospheric metal",pulse="124 BPM pocket",players="Low chugs and clean sub",performance="Clean to scream",arc="Quiet verse to huge chorus",mix="Crisp low-end separation"),
            "crowd noise, pop brass",
            branch="lift",
        )
        cid,ph=cand["candidate_id"],cand["package_hash"] if "package_hash" in cand else cand["package_sha256"]
        run_state=studio.get_run(rid)
        bg_events=[e["data"] for e in run_state["events"] if e["kind"]=="background_retrieved"]
        retrieved_ids=[r["id"] for r in bg_events[-1]["records"]] if bg_events and bg_events[-1].get("records") else []
        anchor=(f"Knowledge {retrieved_ids[0]}: global mix kept in Style"
                if retrieved_ids else "Knowledge override: synthetic fixture review")
        for dim,topics in TOPICS.items():
            act=anchor if dim=="cross_field" else "Retain concrete elevator image"
            findings=[{"topic":t,"quote":"Cable hums inside the shaft","observation":"Concrete action","action":act} for t in topics]
            studio.record_review(rid,cid,ph,dim,findings,"retain")
        studio.select(rid,cid,ph,"I approve this exact package")
        if hasattr(studio,"prepare_suno_handoff"):
            studio.prepare_suno_handoff(rid,cid,ph)
        try:
            studio.save_working_copy(
                rid,0,"Between Floors (Working)","[Verse 1]\nCable hums inside the shaft","Atmospheric metal, 124 BPM",
                "crowd noise","Keep dry snare",cid,
                arrangement_note="Arrangement plan: 124 BPM, 4/4, target 1:02, lyric sections, Verse 1 16 bars > Chorus 16 bars",
            )
        except TypeError:
            studio.save_working_copy(
                rid,0,"Between Floors (Working)","[Verse 1]\nCable hums inside the shaft","Atmospheric metal, 124 BPM",
                "crowd noise","Keep dry snare",cid,
            )
        run_info={"run_id":rid,"candidate_id":cid,"package_sha256":ph}
    return store,studio,run_info

class MemoryWorkspace(Workspace):
    def __init__(self,bundle=None):
        self.owner="a"*64
        self.dsn="postgresql://memory"
        self.bundle=copy.deepcopy(bundle)
    def _conn(self):
        ws=self
        class Conn:
            def execute(self,sql,params=()):
                row=(sha(ws.bundle),) if ws.bundle is not None else None
                return SimpleNamespace(fetchone=lambda:row)
        return Conn()
    @contextlib.contextmanager
    def transaction(self):yield self._conn()
    def _load(self,c):
        if self.bundle is None:raise ValueError("import the creator workspace before using Song Studio")
        return bounded_bundle(copy.deepcopy(self.bundle))
    def _save(self,c,b):
        self.bundle=copy.deepcopy(bounded_bundle(b))

class WorkspaceExportAndRecoveryTests(unittest.TestCase):
    def test_v1_v2_v3_backward_and_forward_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            root_v2=Path(tmp)/"v2"
            _seed_complete_fixture_root(root_v2,include_binaries=False)
            b1=export_workspace(root_v2,include_journal=False)
            self.assertEqual(b1["format"],"triple7-workspace/1")
            self.assertNotIn("journal",b1)
            with materialize(b1,verify_runs=True) as (mroot,_,mstudio):
                self.assertEqual(sha(export_workspace(mroot,mstudio.db,include_journal=False)),sha(b1))

            b2=export_workspace(root_v2,include_journal=True)
            self.assertEqual(b2["format"],"triple7-workspace/2")
            self.assertIn("sub/trace.json",b2["journal"])
            self.assertNotIn("journal_artifacts",b2)
            with materialize(b2,verify_runs=True) as (mroot,_,mstudio):
                self.assertEqual(sha(export_workspace(mroot,mstudio.db)),sha(b2))

            root_v3=Path(tmp)/"v3"
            _,_,run_info=_seed_complete_fixture_root(root_v3,include_binaries=True)
            b3=export_workspace(root_v3)
            self.assertEqual(b3["format"],"triple7-workspace/3")
            self.assertEqual(set(b3["journal_artifacts"]),{
                "previews/desktop.png","sources/paper.pdf","sources/brief.docx","transfer/script.js","transfer/blob.b64"
            })
            expected_png=b"\x89PNG\r\n\x1a\nsynthetic-png-payload"
            self.assertEqual(b3["journal_artifacts"]["previews/desktop.png"],{"bytes":len(expected_png),"sha256":digest(expected_png)})

            # Refuses silent downgrade from v3 to v2 when binary artifacts exist
            with self.assertRaisesRegex(ValueError,"silent omission"):
                export_workspace(root_v3,format_version="triple7-workspace/2")

            # v3 round-trips identically through materialize and Workspace operations without losing journal_artifacts
            with materialize(b3,verify_runs=True) as (mroot,_,mstudio):
                self.assertEqual(sha(export_workspace(mroot,mstudio.db)),sha(b3))

            ws=MemoryWorkspace(b3)
            # Additive research import preserves v3 journal_artifacts and song runs
            res=merge_research(ws,{
                "format":"triple7-research/1",
                "records":[_make_source("src-new-research","Private research note")],
                "journal":{"research-import/note.md":"imported text"},
            })
            self.assertEqual(res["added"],1)
            self.assertEqual(ws.bundle["format"],"triple7-workspace/3")
            self.assertEqual(ws.bundle["journal_artifacts"],b3["journal_artifacts"])
            self.assertEqual(len(ws.bundle["songs"]["runs"]),1)
            self.assertEqual(ws.bundle["songs"]["runs"][0]["id"],run_info["run_id"])

    def test_security_boundaries_symlinks_secrets_and_unsupported_files(self):
        base={"format":"triple7-workspace/3","records":[],"inbox":{},"documents":{},"songs":{"runs":[],"candidates":[],"events":[]},"journal":{},"journal_artifacts":{}}
        for bad_path in ("../escape.png","/abs.pdf","a/../../x.png","C:/x.png","a\\b.png","a//b.png",".env",".env.prod","keys/id_rsa","certs/server.pem","secrets/api.key","__pycache__/x.png","bad\x00.png"):
            b=copy.deepcopy(base)
            b["journal_artifacts"][bad_path]={"bytes":4,"sha256":"a"*64}
            with self.subTest(bad_artifact=bad_path),self.assertRaises(ValueError):
                bounded_bundle(b)

        for bad_j in ("../x.md",".env.md","keys/secret.pem","bad:path.md"):
            b=copy.deepcopy(base)
            b["journal"][bad_j]="text"
            with self.subTest(bad_journal=bad_j),self.assertRaises(ValueError):
                bounded_bundle(b)

        # Oversized artifact metadata rejected
        b_over=copy.deepcopy(base)
        b_over["journal_artifacts"]["previews/huge.png"]={"bytes":MAX_ARTIFACT_BYTES+1,"sha256":"b"*64}
        with self.assertRaises(ValueError):bounded_bundle(b_over)

        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"ws"
            _seed_complete_fixture_root(root,include_binaries=False,include_song_lifecycle=False)
            # Unsupported binary extension in journal/ fails closed (never silently omitted)
            bad_file=root/"journal"/"unexpected.exe"
            atomic(bad_file,b"MZ-forbidden")
            with self.assertRaisesRegex(ValueError,"unsupported journal file"):
                export_workspace(root)
            bad_file.unlink()

            # Secret filename inside journal/ fails closed even if text-like or unknown
            env_file=root/"journal"/".env"
            atomic(env_file,b"DO_NOT_EXPORT=1")
            with self.assertRaises(ValueError):
                export_workspace(root)
            env_file.unlink()

            # Symlink detection in journal/ fails closed (deterministic mock guarantees execution without Windows elevation)
            target_md=root/"journal"/"2026-12-16-notes.md"
            orig_is_symlink=Path.is_symlink
            def fake_symlink(p):
                if Path(p)==target_md:return True
                return orig_is_symlink(p)
            with mock.patch.object(Path,"is_symlink",fake_symlink):
                with self.assertRaisesRegex(ValueError,"symlink"):
                    export_workspace(root)

    def test_recovery_archive_export_tamper_detection_and_full_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_root=Path(tmp)/"src"
            _,_,run_info=_seed_complete_fixture_root(src_root,include_binaries=True,include_song_lifecycle=True)
            expected_bundle=export_workspace(src_root)
            archive_path=Path(tmp)/"backups"/"full-recovery.zip"

            # Cannot export archive inside journal/
            with self.assertRaisesRegex(ValueError,"inside journal"):
                export_recovery_archive(src_root/"journal"/"bad.zip",src_root)

            receipt=export_recovery_archive(archive_path,src_root)
            self.assertEqual(receipt["format"],RECOVERY_FORMAT)
            self.assertEqual(receipt["workspace_format"],"triple7-workspace/3")
            self.assertEqual(receipt["workspace_sha256"],sha(expected_bundle))
            self.assertEqual(receipt["journal_artifacts"],5)
            self.assertEqual(receipt["runs"],1)

            # Tamper Case 1: flip 1 byte in a binary PNG inside the ZIP
            tampered_bin=Path(tmp)/"backups"/"tampered-bin.zip"
            with zipfile.ZipFile(archive_path,"r") as zin,zipfile.ZipFile(tampered_bin,"w") as zout:
                for info in zin.infolist():
                    raw=zin.read(info.filename)
                    if info.filename=="journal_artifacts/previews/desktop.png":
                        raw=raw[:-1]+bytes([raw[-1]^0xff])
                    zout.writestr(info.filename,raw)
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                verify_recovery_archive(tampered_bin)

            # Tamper Case 2: inject undeclared extra file into ZIP
            tampered_extra=Path(tmp)/"backups"/"tampered-extra.zip"
            with zipfile.ZipFile(archive_path,"r") as zin,zipfile.ZipFile(tampered_extra,"w") as zout:
                for info in zin.infolist():
                    zout.writestr(info.filename,zin.read(info.filename))
                zout.writestr("journal_artifacts/previews/injected.png",b"untracked")
            with self.assertRaisesRegex(ValueError,"member mismatch"):
                verify_recovery_archive(tampered_extra)

            # Tamper Case 3: inject symlink external_attr into ZIP
            tampered_sym=Path(tmp)/"backups"/"tampered-sym.zip"
            with zipfile.ZipFile(archive_path,"r") as zin,zipfile.ZipFile(tampered_sym,"w") as zout:
                for info in zin.infolist():
                    zi=zipfile.ZipInfo(info.filename)
                    if info.filename=="journal_artifacts/previews/desktop.png":
                        zi.external_attr=(0o120777<<16)
                    zout.writestr(zi,zin.read(info.filename))
            with self.assertRaisesRegex(ValueError,"symlink"):
                verify_recovery_archive(tampered_sym)

            # Cannot restore over an already-existing directory
            with self.assertRaisesRegex(ValueError,"new destination"):
                restore_recovery_archive(archive_path,src_root)

            # Restore to fresh directory and verify binary bytes, knowledge pins, FTS, and full song history
            restored_dir=Path(tmp)/"restored"
            res=restore_recovery_archive(archive_path,restored_dir)
            self.assertEqual(res["workspace_sha256"],sha(expected_bundle))
            for rel,meta in expected_bundle["journal_artifacts"].items():
                disk_bytes=(restored_dir/"journal"/rel).read_bytes()
                self.assertEqual(len(disk_bytes),meta["bytes"])
                self.assertEqual(digest(disk_bytes),meta["sha256"])

            restored_store=Store(restored_dir)
            self.assertEqual(restored_store.state()["records"],24)
            self.assertEqual(len(restored_store.pending()),1)
            restored_studio=Studio(restored_dir/"studio"/"runs.sqlite3",lambda:knowledge_pins(restored_dir))
            recovered_run=restored_studio.get_run(run_info["run_id"])
            sel_events=[e["data"] for e in recovered_run["events"] if e["kind"]=="creator_selection_declared"]
            self.assertEqual(sel_events[-1]["candidate_id"],run_info["candidate_id"])
            self.assertEqual(len(recovered_run["candidates"]),1)
            self.assertEqual(len(recovered_run["candidates"][0]["reviews"]),len(TOPICS))
            self.assertEqual(recovered_run["working_copy"]["title"],"Between Floors (Working)")
            event_kinds={e["kind"] for e in recovered_run["events"]}
            self.assertTrue({"creative_stage","candidate_checked","candidate_review","creator_selection_declared","working_copy_saved"}<=event_kinds)
            if hasattr(restored_studio,"prepare_suno_handoff"):
                self.assertIn("suno_handoff_prepared",event_kinds)

    def test_private_research_and_artifacts_isolated_from_shared_and_customer_surfaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"ws"
            store,_,_=_seed_complete_fixture_root(root,include_binaries=True,include_song_lifecycle=True)
            # Add one shared and one private canary record
            p_priv=store.propose(_make_source("src-private-canary","ULTRA_SECRET_PRIVATE_RESEARCH","local"),0,"tester","priv")
            store.promote(p_priv["proposal_id"],"maintainer","ok")
            p_pub=store.propose(_make_source("src-shared-public","Sanitized public method summary","shared"),0,"tester","pub")
            store.promote(p_pub["proposal_id"],"maintainer","ok")
            atomic(root/"journal"/"canary.md",b"JOURNAL_PRIVATE_CANARY")
            b=export_workspace(root)

            ws=MemoryWorkspace(b)
            shared=ws.shared_methods("",50)
            self.assertEqual([r["id"] for r in shared],["src-shared-public"])
            serialized=json.dumps(shared)
            for forbidden in ("ULTRA_SECRET_PRIVATE_RESEARCH","JOURNAL_PRIVATE_CANARY","desktop.png","journal_artifacts","details"):
                self.assertNotIn(forbidden,serialized)

            key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
            s=Settings("https://auth.example.net","https://studio.example.net",hashlib.sha256(b"owner-1").hexdigest(),"postgresql://fixture","owner-client")
            v=OwnerVerifier(s,SimpleNamespace(get_signing_key_from_jwt=lambda t:SimpleNamespace(key=key.public_key())))
            n=int(time.time())
            customer_tok=jwt.encode(dict(sub="customer-99",iss=s.issuer,aud="https://studio.example.net/customer-api",iat=n-1,exp=n+120,scope="song:customer",azp="cust-client"),key,algorithm="RS256",headers={"kid":"k"})
            with TestClient(create_app(s,ws,v),base_url=s.origin) as client:
                self.assertEqual(client.get("/api/export").status_code,401)
                self.assertEqual(client.get("/api/export",headers={"Authorization":"Bearer "+customer_tok}).status_code,401)
                self.assertEqual(client.post("/api/import",json=b,headers={"Authorization":"Bearer "+customer_tok}).status_code,401)
                self.assertEqual(client.get("/api/shared-knowledge").status_code,404)

    def test_real_local_301_corpus_readonly_export_and_disposable_restore(self):
        corpus_root=next(
            (p for p in (ROOT,*Path(__file__).resolve().parents)
             if (p/"CURRENT_HANDOFF.md").is_file() and (p/"knowledge").is_dir() and any((p/"knowledge").iterdir())),
            None,
        )
        if corpus_root is None:
            self.skipTest("Private local knowledge corpus root not mounted in this test environment")
        live_store=Store(corpus_root)
        before_state=live_store.state()
        self.assertGreaterEqual(before_state["records"],301)

        bundle=export_workspace(corpus_root)
        self.assertEqual(bundle["format"],"triple7-workspace/3")
        self.assertEqual(len({r["id"] for r in bundle["records"]}),before_state["records"])
        self.assertGreaterEqual(len(bundle["records"]),477)
        self.assertGreaterEqual(len(bundle["journal"]),227)
        self.assertGreaterEqual(len(bundle["journal_artifacts"]),44)
        # Verify the 25 operational playbook cards are intact in the exported bundle
        latest={}
        for r in bundle["records"]:
            if r["id"] not in latest or r["revision"]>latest[r["id"]]["revision"]:latest[r["id"]]=r
        cards=[r for r in latest.values() if r["type"]=="knowledge" and r.get("details",{}).get("creative_retrieval") is True]
        self.assertGreaterEqual(len(cards),25)

        with tempfile.TemporaryDirectory() as tmp:
            arc=Path(tmp)/"real-corpus-recovery.zip"
            exp_receipt=export_recovery_archive(arc,corpus_root)
            self.assertEqual(exp_receipt["records"],before_state["records"])
            self.assertEqual(exp_receipt["workspace_sha256"],sha(bundle))

            restored=Path(tmp)/"restored-real-corpus"
            res_receipt=restore_recovery_archive(arc,restored)
            self.assertEqual(res_receipt["workspace_sha256"],sha(bundle))
            self.assertEqual(len(knowledge_pins(restored)),23)
            # Confirm binary PDF and PNG artifacts restored byte-identically
            sample_pdf="2026-12-15-chillpanic-source-intake/writing-source/249898283-group-final-how-to-write-a-technical-article.pdf"
            self.assertIn(sample_pdf,bundle["journal_artifacts"])
            self.assertEqual(
                digest((restored/"journal"/sample_pdf).read_bytes()),
                bundle["journal_artifacts"][sample_pdf]["sha256"],
            )

        # Verify live corpus_root store was 100% read-only and unmodified
        self.assertEqual(live_store.state(),before_state)

class KnowledgeReconciliationTests(unittest.TestCase):
    def test_reconcile_hosted_preservation_divergence_conflicts_and_non_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Build shared Dec 1 base workspace
            base_dir=Path(tmp)/"base"
            _seed_complete_fixture_root(base_dir,include_binaries=False,include_song_lifecycle=True)
            base_bundle=export_workspace(base_dir)

            # Materialize two independent forks: local_dir and hosted_dir
            local_dir=Path(tmp)/"local"
            hosted_dir=Path(tmp)/"hosted"
            arc=Path(tmp)/"seed.zip"
            export_recovery_archive(arc,base_dir)
            restore_recovery_archive(arc,local_dir)
            restore_recovery_archive(arc,hosted_dir)

            local_store=Store(local_dir)
            hosted_store=Store(hosted_dir)

            # 1. Identical baseline check
            rep_same=reconcile_bundles(export_workspace(local_dir),export_workspace(hosted_dir))
            self.assertEqual(rep_same["status"],"identical")
            self.assertTrue(rep_same["safe_for_additive_fast_forward"])

            # 2. Local-only new record + Local fast-forward rev 2 on existing GUIDANCE record
            p_loc=local_store.propose(_make_source("src-local-phase1-new","Local Phase 1 source"),0,"carbon","phase1")
            local_store.promote(p_loc["proposal_id"],"maintainer","ok")
            old_pin={k:local_store.get("suno-sty-producer-brief")[k] for k in FIELDS}
            old_pin["content"]=old_pin["content"]+"\n\n## Playbook rev 2 upgrade"
            p_up=local_store.propose(old_pin,1,"carbon","upgrade to playbook card")
            local_store.promote(p_up["proposal_id"],"maintainer","ok")

            rep_ff=reconcile_bundles(export_workspace(local_dir),export_workspace(hosted_dir))
            self.assertEqual(rep_ff["status"],"source_ahead_additive")
            self.assertTrue(rep_ff["safe_for_additive_fast_forward"])
            self.assertFalse(rep_ff["overwrite_permitted"])
            self.assertEqual([r["id"] for r in rep_ff["records"]["only_in_source"]],["src-local-phase1-new"])
            self.assertEqual([r["id"] for r in rep_ff["records"]["ahead_in_source"]],["suno-sty-producer-brief"])

            # 3. Populate hosted-only shared records, hosted-only pending proposals, and hosted-only song run!
            for hid in KNOWN_HOSTED_ONLY_RECORDS:
                ph=hosted_store.propose(_make_source(hid,"Generalized founder shared method for "+hid,"shared"),0,"founder","shared publish")
                hosted_store.promote(ph["proposal_id"],"authenticated-founder","published")

            # Equivalence case: record promoted locally, still pending on hosted under different proposal UUID
            red_rec=_make_source("src-triple7-all-i-see-is-red-refinement-20261201","Exact All I See Is Red refinement")
            pl_red=local_store.propose(red_rec,0,"chatgpt","local pending")
            local_store.promote(pl_red["proposal_id"],"carbon","promoted in phase 1")
            hosted_store.propose(red_rec,0,"chatgpt","transferred to hosted pending")
            # Unique unpromoted proposal on hosted
            hosted_store.propose(_make_source("src-triple7-pro-baseline-20261213","Pro 2500 credits baseline"),0,"chatgpt","pro baseline")

            # Hosted-only creator song run
            hosted_studio=Studio(hosted_dir/"studio"/"runs.sqlite3",lambda:knowledge_pins(hosted_dir))
            h_run=hosted_studio.start("Hosted creator song out of my mouth",mode="compose")["run_id"]
            hosted_studio.save_working_copy(h_run,0,"Out of My Mouth","[Verse]\nReal hosted draft","Alt metal")

            local_b=export_workspace(local_dir)
            hosted_b=export_workspace(hosted_dir)
            local_sha_before,hosted_sha_before=sha(local_b),sha(hosted_b)

            rep_pres=reconcile_bundles(local_b,hosted_b,check_known_hosted_watchlist=True)
            self.assertEqual(rep_pres["status"],"preservation_required")
            self.assertFalse(rep_pres["safe_for_additive_fast_forward"])
            self.assertFalse(rep_pres["overwrite_permitted"])
            self.assertEqual({r["id"] for r in rep_pres["records"]["only_in_target"]},set(KNOWN_HOSTED_ONLY_RECORDS))
            dispositions={p["record_id"]:p["disposition"] for p in rep_pres["inbox"]["target_pending_to_preserve"]}
            self.assertEqual(dispositions["src-triple7-all-i-see-is-red-refinement-20261201"],"already_promoted_equivalent")
            self.assertEqual(dispositions["src-triple7-pro-baseline-20261213"],"ready_to_review")
            self.assertEqual([r["run_id"] for r in rep_pres["songs"]["only_in_target_runs"]],[h_run])
            # Zero mutation of input bundles
            self.assertEqual(sha(local_b),local_sha_before)
            self.assertEqual(sha(hosted_b),hosted_sha_before)

            # Never overwrite a populated workspace!
            ws=MemoryWorkspace(hosted_b)
            with self.assertRaisesRegex(ValueError,"workspace already populated"):
                ws.import_bundle(local_b)
            self.assertEqual(sha(ws.bundle),hosted_sha_before)
            ws_rep=ws.reconcile_dry_run(local_b)
            self.assertEqual(ws_rep["status"],"preservation_required")
            self.assertEqual(sha(ws.bundle),hosted_sha_before)

            # 4. Envelope divergence (same 15 core fields promoted independently in both stores -> different proposal_id/timestamps)
            shared_batch_rec=_make_source("src-dec9-independent","Identical 15 fields promoted separately")
            local_store.promote(local_store.propose(shared_batch_rec,0,"ingest","dec9")["proposal_id"],"import","ok")
            hosted_store.promote(hosted_store.propose(shared_batch_rec,0,"ingest","dec9")["proposal_id"],"import","ok")
            rep_div=reconcile_bundles(export_workspace(local_dir),export_workspace(hosted_dir))
            self.assertEqual(rep_div["status"],"blocked_conflicts")
            div_map={d["id"]:d for d in rep_div["records"]["divergent_histories"]}
            self.assertIn("src-dec9-independent",div_map)
            self.assertEqual(div_map["src-dec9-independent"]["kind"],"envelope_or_chain_divergence")
            self.assertTrue(div_map["src-dec9-independent"]["same_latest_core_fields"])
            self.assertEqual(rep_div["records"]["conflicting_revisions"],[])

            # 5. Same-revision content conflict (rev 2 edited differently on local vs hosted)
            host_pin={k:hosted_store.get("suno-sty-producer-brief")[k] for k in FIELDS}
            host_pin["content"]="Competing conflicting hosted edit at rev 2"
            hosted_store.promote(hosted_store.propose(host_pin,1,"other","conflicting rev 2")["proposal_id"],"maintainer","ok")
            rep_conf=reconcile_bundles(export_workspace(local_dir),export_workspace(hosted_dir))
            self.assertEqual(rep_conf["status"],"blocked_conflicts")
            conflicts={c["id"]:c for c in rep_conf["records"]["conflicting_revisions"]}
            self.assertIn("suno-sty-producer-brief",conflicts)
            self.assertEqual(conflicts["suno-sty-producer-brief"]["revision"],2)
            self.assertIn("content",conflicts["suno-sty-producer-brief"]["differing_fields"])

    def test_reconcile_detects_chain_source_visibility_inbox_and_song_integrity_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"ws"
            _seed_complete_fixture_root(root,include_binaries=False,include_song_lifecycle=True)
            good=export_workspace(root)

            # Corrupt 1: broken previous_hash & missing source dependency & shared citing local source
            bad=copy.deepcopy(good)
            # Mutate visibility of a knowledge record citing local src-base to 'shared' -> shared_visibility_leak
            for r in bad["records"]:
                if r["id"]=="suno-sty-field-allocation":
                    r["visibility"]="shared"
                    r["source_ids"]=["src-nonexistent"]
                    r["previous_hash"]="f"*64
            # Add orphan .rejected marker in inbox
            bad["inbox"]["1"*32+".rejected"]={"proposal_id":"1"*32,"reviewer":"m","reason":"orphan","at":"2026-12-16"}
            # Corrupt song candidate package_hash and foreign key
            bad["songs"]["candidates"][0]["package_hash"]="0"*64
            bad["songs"]["events"].append({"seq":999,"run_id":"missing-run","kind":"test","data":"{}","created":"2026-12-16"})

            rep=reconcile_bundles(bad,good)
            self.assertEqual(rep["status"],"blocked_integrity")
            cats={f["category"] for f in rep["integrity_failures"]}
            self.assertTrue({
                "broken_hash_chain",
                "missing_source_dependency",
                "orphan_rejection",
                "song_hash_mismatch",
                "song_foreign_key",
            }<=cats)

            # Corrupt 2: cross-store dependency conflict (local adds new card citing src-base; hosted marks src-base disputed at rev 2!)
            fork_local=Path(tmp)/"fl"
            fork_hosted=Path(tmp)/"fh"
            arc=Path(tmp)/"good.zip"
            export_recovery_archive(arc,root)
            restore_recovery_archive(arc,fork_local)
            restore_recovery_archive(arc,fork_hosted)

            ls=Store(fork_local);hs=Store(fork_hosted)
            ls.promote(ls.propose(_make_knowledge("kb-new-card",("src-base",),"Depends on src-base"),0,"a","new")["proposal_id"],"m","ok")
            # Add a second independent source on hosted so only one non-pinned source gets disputed
            p_s2=ls.propose(_make_source("src-fragile","Fragile source"),0,"a","s2")
            # Instead, test disputing a newly added shared source cited on local
            src_sh=_make_source("src-cross","Cross source")
            b_common_dir=Path(tmp)/"common"
            restore_recovery_archive(arc,b_common_dir)
            cs=Store(b_common_dir)
            cs.promote(cs.propose(src_sh,0,"a","seed")["proposal_id"],"m","ok")
            arc2=Path(tmp)/"common2.zip"
            export_recovery_archive(arc2,b_common_dir)
            fl2,fh2=Path(tmp)/"fl2",Path(tmp)/"fh2"
            restore_recovery_archive(arc2,fl2);restore_recovery_archive(arc2,fh2)
            Store(fl2).promote(Store(fl2).propose(_make_knowledge("kb-depends-cross",("src-cross",),"Uses src-cross"),0,"a","use")["proposal_id"],"m","ok")
            disputed_src=dict(src_sh,status="disputed",content="Source later disputed on target")
            Store(fh2).promote(Store(fh2).propose(disputed_src,1,"a","dispute")["proposal_id"],"m","ok")

            cross_rep=reconcile_bundles(export_workspace(fl2),export_workspace(fh2))
            self.assertEqual(cross_rep["status"],"blocked_integrity")
            self.assertTrue(any(x["id"]=="kb-depends-cross" and x["source_id"]=="src-cross" for x in cross_rep["cross_dependency_issues"]))

if __name__=="__main__":
    unittest.main()
