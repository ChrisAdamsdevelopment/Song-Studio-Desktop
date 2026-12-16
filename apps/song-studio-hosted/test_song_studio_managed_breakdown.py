"""End-to-end HTTP, SQLite, and Workspace tests for SWE-129 managed breakdown workflow."""
import copy
import hashlib
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from song_studio import Studio, canonical, sha
from song_studio_background import retrieve
from song_studio_breakdown import PROFILES, TEMPOS, build_breakdown, verify_breakdown
from song_studio_host import OwnerVerifier, Settings, create_app
from song_studio_managed_breakdown import DURATIONS, MODELS
from test_song_creation import Snapshot
from test_song_studio_operational import fixture


class ManagedBreakdownHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "songs.sqlite"
        self.rows = fixture()
        self.store = SimpleNamespace(current=lambda: self.rows)
        self.pins = [{"id": "fixture", "revision": 1, "sha256": "a" * 64}]
        self.studio = Studio(self.db, lambda: self.pins, lambda q, s: retrieve(self.store, q, s))
        self.settings = Settings(
            "https://auth.example.net",
            "https://studio.example.net",
            hashlib.sha256(b"owner").hexdigest(),
            "postgresql://fixture",
            "fixture",
        )
        self.verifier = OwnerVerifier(
            self.settings,
            SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=self.key.public_key())),
        )
        self.client = TestClient(create_app(self.settings, self.studio, self.verifier), base_url=self.settings.origin)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def headers(self, sub="owner"):
        if sub is None:
            return {}
        now_ts = int(time.time())
        token = jwt.encode(
            {
                "sub": sub,
                "iss": self.settings.issuer,
                "aud": self.settings.resource,
                "iat": now_ts - 1,
                "exp": now_ts + 120,
                "scope": "song:studio",
                "azp": "fixture",
            },
            self.key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        )
        return {"Authorization": "Bearer " + token}

    def test_unauthorized_access_rejected_across_all_endpoints(self):
        create_body = {"request_id": "1" * 32, "title": "Heavy riff", "brief": "30s deathcore breakdown", "mode": "instrumental"}
        for sub in (None, "other"):
            hdr = self.headers(sub)
            self.assertEqual(self.client.post("/api/songs/create", json=create_body, headers=hdr).status_code, 401)
            self.assertEqual(self.client.get("/api/songs/breakdown?run_id=" + "a" * 32, headers=hdr).status_code, 401)
            self.assertEqual(
                self.client.post(
                    "/api/songs/breakdown",
                    json={
                        "action": "take",
                        "run_id": "a" * 32,
                        "title": "Heavy riff",
                        "duration": 30,
                        "profile": "deathcore",
                        "bpm": 160,
                        "model": "v6.1",
                        "expected_revision": 1,
                    },
                    headers=hdr,
                ).status_code,
                401,
            )

    def test_complete_lifecycle_saving_reopening_versions_and_manual_edits(self):
        hdr = self.headers("owner")
        req_id = "2" * 32
        created = self.client.post(
            "/api/songs/create",
            json={"request_id": req_id, "title": "Pit Opener", "brief": "30 second deathcore breakdown", "mode": "instrumental"},
            headers=hdr,
        )
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(created.headers["Cache-Control"], "no-store")
        rid = created.json()["run_id"]
        self.assertFalse(created.json()["replayed"])

        # Exact creation replay is idempotent; altered replay or compose conflict fails safely.
        replayed = self.client.post(
            "/api/songs/create",
            json={"request_id": req_id, "title": "Pit Opener", "brief": "30 second deathcore breakdown", "mode": "instrumental"},
            headers=hdr,
        )
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed.json(), {"run_id": rid, "replayed": True, "mode": "instrumental"})
        self.assertEqual(
            self.client.post(
                "/api/songs/create",
                json={"request_id": req_id, "title": "Changed", "brief": "30 second deathcore breakdown", "mode": "instrumental"},
                headers=hdr,
            ).status_code,
            400,
        )

        # Initial breakdown state has no backstage leakage.
        state0 = self.client.get(f"/api/songs/breakdown?run_id={rid}", headers=hdr)
        self.assertEqual(state0.status_code, 200)
        s0 = state0.json()
        self.assertEqual(s0["mode"], "instrumental")
        self.assertEqual(s0["working_revision"], 1)
        self.assertFalse(s0["has_existing_draft"])
        self.assertIsNone(s0["active_take"])

        # Step 1: Build 30s deathcore candidate (working copy stays untouched at rev 1).
        take_resp = self.client.post(
            "/api/songs/breakdown",
            json={
                "action": "take",
                "run_id": rid,
                "title": "Pit Opener",
                "duration": 30,
                "profile": "deathcore",
                "bpm": 160,
                "model": "v6.1",
                "expected_revision": 1,
            },
            headers=hdr,
        )
        self.assertEqual(take_resp.status_code, 200, take_resp.text)
        s1 = take_resp.json()
        self.assertNotIn("PRIVATE SOURCE CANARY", json.dumps(s1))
        self.assertNotIn("Knowledge ", json.dumps(s1))
        take1 = s1["active_take"]
        self.assertEqual(take1["stage"], "needs_review")
        self.assertEqual(take1["planned_seconds"], 30)
        self.assertEqual(take1["bars"], 20)
        self.assertTrue(all(take1["checks"].values()))
        self.assertEqual(self.studio.get_run(rid)["working_copy"]["lyrics"], "")

        cid1 = take1["candidate_id"]
        ph1 = take1["package_sha256"]

        # Cannot approve or prepare Suno handoff before review.
        self.assertEqual(
            self.client.post(
                "/api/songs/breakdown",
                json={"action": "approve", "run_id": rid, "candidate_id": cid1, "package_sha256": ph1, "approved": True},
                headers=hdr,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                "/api/songs/breakdown",
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": cid1,
                    "package_sha256": ph1,
                    "request_id": "3" * 32,
                    "expected_revision": 1,
                },
                headers=hdr,
            ).status_code,
            409,
        )

        # Step 2: Review take -> ready_to_approve.
        rev_resp = self.client.post(
            "/api/songs/breakdown",
            json={"action": "review", "run_id": rid, "candidate_id": cid1, "package_sha256": ph1, "decision": "keep"},
            headers=hdr,
        )
        self.assertEqual(rev_resp.status_code, 200, rev_resp.text)
        self.assertEqual(rev_resp.json()["active_take"]["stage"], "ready_to_approve")

        # Cannot prepare Suno handoff before explicit creator approval.
        self.assertEqual(
            self.client.post(
                "/api/songs/breakdown",
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": cid1,
                    "package_sha256": ph1,
                    "request_id": "3" * 32,
                    "expected_revision": 1,
                },
                headers=hdr,
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                "/api/songs/breakdown",
                json={"action": "approve", "run_id": rid, "candidate_id": cid1, "package_sha256": ph1, "approved": False},
                headers=hdr,
            ).status_code,
            400,
        )

        # Step 3: Explicit creator approval -> approved_unsaved.
        app_resp = self.client.post(
            "/api/songs/breakdown",
            json={"action": "approve", "run_id": rid, "candidate_id": cid1, "package_sha256": ph1, "approved": True},
            headers=hdr,
        )
        self.assertEqual(app_resp.status_code, 200, app_resp.text)
        self.assertEqual(app_resp.json()["active_take"]["stage"], "approved_unsaved")

        # Step 4: Save & prepare Suno package -> persists working copy rev 2 + handoff receipt.
        handoff_req = "3" * 32
        ho_resp = self.client.post(
            "/api/songs/breakdown",
            json={
                "action": "handoff",
                "run_id": rid,
                "candidate_id": cid1,
                "package_sha256": ph1,
                "request_id": handoff_req,
                "expected_revision": 1,
            },
            headers=hdr,
        )
        self.assertEqual(ho_resp.status_code, 200, ho_resp.text)
        ho_data = ho_resp.json()
        expected_pkg = build_breakdown(30, "deathcore", 160)["package"]
        self.assertEqual(ho_data["working_copy"]["revision"], 2)
        self.assertEqual(ho_data["working_copy"]["source_candidate_id"], cid1)
        for field_key in ("lyrics", "style", "exclude", "arrangement_note"):
            self.assertEqual(ho_data["working_copy"][field_key], expected_pkg[field_key])
        self.assertEqual(ho_data["state"]["draft_status"], "suno_ready")
        self.assertEqual(
            ho_data["state"]["saved_package"]["provider_options"],
            {"instrumental": True, "model": "v6.1", "duration": 30, "duration_strict": True},
        )
        self.assertEqual(ho_data["state"]["saved_package"]["handoff_status"], "prepared_not_sent")

        # Idempotent retry of the same save+handoff request returns revision 2 cleanly.
        ho_retry = self.client.post(
            "/api/songs/breakdown",
            json={
                "action": "handoff",
                "run_id": rid,
                "candidate_id": cid1,
                "package_sha256": ph1,
                "request_id": handoff_req,
                "expected_revision": 1,
            },
            headers=hdr,
        )
        self.assertEqual(ho_retry.status_code, 200)
        self.assertEqual(ho_retry.json()["working_copy"]["revision"], 2)

        # Reopen from SQLite in a brand-new Studio + HTTP app and verify persistence.
        reopened_studio = Studio(self.db, lambda: self.pins, lambda q, s: retrieve(self.store, q, s))
        with TestClient(create_app(self.settings, reopened_studio, self.verifier), base_url=self.settings.origin) as client2:
            reopened_state = client2.get(f"/api/songs/breakdown?run_id={rid}", headers=hdr).json()
            self.assertEqual(reopened_state["draft_status"], "suno_ready")
            self.assertEqual(reopened_state["saved_package"]["candidate_id"], cid1)
            self.assertEqual(reopened_state["saved_package"]["fields"]["lyrics"], expected_pkg["lyrics"])

            # Build a second 60s djent breakdown in the same song: nonempty draft is protected unless replace_existing=True.
            take2_resp = client2.post(
                "/api/songs/breakdown",
                json={
                    "action": "take",
                    "run_id": rid,
                    "title": "Pit Opener Extended",
                    "duration": 60,
                    "profile": "djent",
                    "bpm": 144,
                    "model": "v6.1-wild",
                    "expected_revision": 2,
                },
                headers=hdr,
            )
            self.assertEqual(take2_resp.status_code, 200, take2_resp.text)
            t2 = take2_resp.json()["active_take"]
            cid2, ph2 = t2["candidate_id"], t2["package_sha256"]
            self.assertEqual(t2["planned_seconds"], 60)
            self.assertEqual(t2["bars"], 36)
            # Saved package (30s deathcore) remains intact while t2 is under review!
            self.assertEqual(take2_resp.json()["saved_package"]["candidate_id"], cid1)

            client2.post(
                "/api/songs/breakdown",
                json={"action": "review", "run_id": rid, "candidate_id": cid2, "package_sha256": ph2, "decision": "keep"},
                headers=hdr,
            )
            client2.post(
                "/api/songs/breakdown",
                json={"action": "approve", "run_id": rid, "candidate_id": cid2, "package_sha256": ph2, "approved": True},
                headers=hdr,
            )

            # Without replace_existing=True, nonempty working copy is protected (409)!
            blocked = client2.post(
                "/api/songs/breakdown",
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": cid2,
                    "package_sha256": ph2,
                    "request_id": "4" * 32,
                    "expected_revision": 2,
                    "replace_existing": False,
                },
                headers=hdr,
            )
            self.assertEqual(blocked.status_code, 409)
            self.assertEqual(reopened_studio.get_run(rid)["working_copy"]["revision"], 2)
            self.assertEqual(reopened_studio.get_run(rid)["working_copy"]["lyrics"], expected_pkg["lyrics"])

            # With replace_existing=True, saves revision 3 and retains revision 1 & 2 in History!
            ho2 = client2.post(
                "/api/songs/breakdown",
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": cid2,
                    "package_sha256": ph2,
                    "request_id": "4" * 32,
                    "expected_revision": 2,
                    "replace_existing": True,
                },
                headers=hdr,
            )
            self.assertEqual(ho2.status_code, 200, ho2.text)
            self.assertEqual(ho2.json()["working_copy"]["revision"], 3)
            run_full = reopened_studio.get_run(rid)
            saved_revs = [e["data"] for e in run_full["events"] if e["kind"] == "working_copy_saved"]
            self.assertEqual([r["revision"] for r in saved_revs], [1, 2, 3])
            self.assertEqual(saved_revs[1]["lyrics"], expected_pkg["lyrics"])
            self.assertEqual(saved_revs[2]["lyrics"], build_breakdown(60, "djent", 144)["package"]["lyrics"])
            self.assertEqual(len(run_full["candidates"]), 2)

            # Manual editing via /api/songs/save continues working and marks draft_status="draft_edited".
            manual = client2.post(
                "/api/songs/save",
                json={
                    "run_id": rid,
                    "request_id": "5" * 32,
                    "expected_revision": 3,
                    "title": "Pit Opener Custom Edit",
                    "lyrics": saved_revs[2]["lyrics"],
                    "style": saved_revs[2]["style"] + "; extra china cymbal",
                    "exclude": saved_revs[2]["exclude"],
                    "reference_notes": "",
                    "source_candidate_id": cid2,
                    "arrangement_note": saved_revs[2]["arrangement_note"],
                },
                headers=hdr,
            )
            self.assertEqual(manual.status_code, 200, manual.text)
            after_manual = client2.get(f"/api/songs/breakdown?run_id={rid}", headers=hdr).json()
            self.assertEqual(after_manual["draft_status"], "draft_edited")
            self.assertIsNone(after_manual["saved_package"])

    def test_lyric_song_draft_protected_from_breakdown_overwrite(self):
        hdr = self.headers("owner")
        lyric_song = self.client.post(
            "/api/songs/create",
            json={"request_id": "6" * 32, "title": "My Ballad", "brief": "Acoustic story"},
            headers=hdr,
        ).json()
        rid = lyric_song["run_id"]
        self.client.post(
            "/api/songs/save",
            json={
                "run_id": rid,
                "request_id": "7" * 32,
                "expected_revision": 1,
                "title": "My Ballad",
                "lyrics": "[Verse]\nHold the lantern steady",
                "style": "Acoustic folk, 92 BPM",
                "exclude": "",
                "reference_notes": "Keep intimate",
                "source_candidate_id": None,
            },
            headers=hdr,
        )
        attempt = self.client.post(
            "/api/songs/breakdown",
            json={
                "action": "take",
                "run_id": rid,
                "title": "My Ballad",
                "duration": 30,
                "profile": "deathcore",
                "bpm": 160,
                "model": "v6.1",
                "expected_revision": 2,
            },
            headers=hdr,
        )
        self.assertEqual(attempt.status_code, 409)
        wc = self.studio.get_run(rid)["working_copy"]
        self.assertEqual(wc["lyrics"], "[Verse]\nHold the lantern steady")
        self.assertEqual(wc["style"], "Acoustic folk, 92 BPM")

    def test_stale_candidates_negative_reviews_knowledge_refresh_and_tamper_detection(self):
        hdr = self.headers("owner")
        rid = self.client.post(
            "/api/songs/create",
            json={"request_id": "8" * 32, "title": "Stale Check", "brief": "30s thrash breakdown", "mode": "instrumental"},
            headers=hdr,
        ).json()["run_id"]

        # 1. Negative review ("revise") sets take aside and blocks approval.
        t1 = self.client.post(
            "/api/songs/breakdown",
            json={"action": "take", "run_id": rid, "title": "Stale Check", "duration": 30, "profile": "thrash", "bpm": 192, "model": "v6", "expected_revision": 1},
            headers=hdr,
        ).json()["active_take"]
        r1 = self.client.post(
            "/api/songs/breakdown",
            json={"action": "review", "run_id": rid, "candidate_id": t1["candidate_id"], "package_sha256": t1["package_sha256"], "decision": "revise"},
            headers=hdr,
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["active_take"]["stage"], "needs_new_take")
        self.assertEqual(
            self.client.post(
                "/api/songs/breakdown",
                json={"action": "approve", "run_id": rid, "candidate_id": t1["candidate_id"], "package_sha256": t1["package_sha256"], "approved": True},
                headers=hdr,
            ).status_code,
            409,
        )

        # 2. Building take 3 supersedes take 2 -> take 2 becomes stale and cannot be approved.
        t2 = self.client.post(
            "/api/songs/breakdown",
            json={"action": "take", "run_id": rid, "title": "Stale Check", "duration": 30, "profile": "beatdown", "bpm": 120, "model": "v6.1", "expected_revision": 1},
            headers=hdr,
        ).json()["active_take"]
        self.client.post(
            "/api/songs/breakdown",
            json={"action": "review", "run_id": rid, "candidate_id": t2["candidate_id"], "package_sha256": t2["package_sha256"], "decision": "keep"},
            headers=hdr,
        )
        t3 = self.client.post(
            "/api/songs/breakdown",
            json={"action": "take", "run_id": rid, "title": "Stale Check", "duration": 60, "profile": "beatdown", "bpm": 120, "model": "v6.1", "expected_revision": 1},
            headers=hdr,
        ).json()["active_take"]
        self.assertNotEqual(t2["candidate_id"], t3["candidate_id"])
        stale_approve = self.client.post(
            "/api/songs/breakdown",
            json={"action": "approve", "run_id": rid, "candidate_id": t2["candidate_id"], "package_sha256": t2["package_sha256"], "approved": True},
            headers=hdr,
        )
        self.assertEqual(stale_approve.status_code, 409)

        # 3. Knowledge pins advance -> methods_current=False; refresh updates song and marks t3 stale while preserving all 3 candidates.
        self.pins[:] = [{"id": "fixture", "revision": 2, "sha256": "b" * 64}]
        outdated = self.client.get(f"/api/songs/breakdown?run_id={rid}", headers=hdr).json()
        self.assertFalse(outdated["methods_current"])
        self.assertEqual(outdated["active_take"]["stage"], "stale")
        refreshed = self.client.post(
            "/api/songs/breakdown",
            json={"action": "refresh", "run_id": rid, "expected_knowledge_sha256": outdated["knowledge_sha256"]},
            headers=hdr,
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        self.assertTrue(refreshed.json()["methods_current"])
        self.assertEqual(refreshed.json()["take_count"], 3)

        # 4. Exact package validation rejects tampered breakdown_execution payload.
        t4 = self.client.post(
            "/api/songs/breakdown",
            json={"action": "take", "run_id": rid, "title": "Tamper Check", "duration": 30, "profile": "deathcore", "bpm": 160, "model": "v6.1", "expected_revision": 1},
            headers=hdr,
        ).json()["active_take"]
        with closing(sqlite3.connect(self.db)) as conn:
            row = conn.execute("SELECT package FROM candidates WHERE id=?", (t4["candidate_id"],)).fetchone()
            tampered_pkg = json.loads(row[0])
            tampered_pkg["breakdown_execution"]["package"]["style"] += " tampered"
            new_hash = sha(tampered_pkg)
            conn.execute(
                "UPDATE candidates SET package=?, package_hash=? WHERE id=?",
                (canonical(tampered_pkg), new_hash, t4["candidate_id"]),
            )
            conn.commit()
        tampered_review = self.client.post(
            "/api/songs/breakdown",
            json={"action": "review", "run_id": rid, "candidate_id": t4["candidate_id"], "package_sha256": new_hash, "decision": "keep"},
            headers=hdr,
        )
        self.assertEqual(tampered_review.status_code, 409)

    def test_all_duration_profile_tempo_and_model_combinations_and_workspace_snapshot(self):
        hdr = self.headers("owner")
        rid = self.client.post(
            "/api/songs/create",
            json={"request_id": "9" * 32, "title": "Matrix Song", "brief": "All breakdown combinations", "mode": "instrumental"},
            headers=hdr,
        ).json()["run_id"]
        model_cycle = list(MODELS)
        idx = 0
        for duration in DURATIONS:
            for profile in PROFILES:
                for bpm in TEMPOS:
                    model = model_cycle[idx % len(model_cycle)]
                    idx += 1
                    built = self.client.post(
                        "/api/songs/breakdown",
                        json={
                            "action": "take",
                            "run_id": rid,
                            "title": f"{profile}-{duration}-{bpm}",
                            "duration": duration,
                            "profile": profile,
                            "bpm": bpm,
                            "model": model,
                            "expected_revision": 1,
                        },
                        headers=hdr,
                    )
                    self.assertEqual(built.status_code, 200, (duration, profile, bpm, model, built.text))
                    take = built.json()["active_take"]
                    rev = self.client.post(
                        "/api/songs/breakdown",
                        json={"action": "review", "run_id": rid, "candidate_id": take["candidate_id"], "package_sha256": take["package_sha256"], "decision": "keep"},
                        headers=hdr,
                    )
                    self.assertEqual(rev.status_code, 200, (duration, profile, bpm, model, rev.text))
                    self.assertEqual(rev.json()["active_take"]["stage"], "ready_to_approve")
        self.assertEqual(idx, 32)

        # Verify Workspace snapshot compatibility as well (zero song_studio_host_store edits required).
        ws = Snapshot()
        with patch("song_studio_host_store.knowledge_pins", return_value=self.pins), patch(
            "song_studio_background.retrieve", side_effect=lambda store, q, s: retrieve(self.store, q, s)
        ):
            with TestClient(create_app(self.settings, ws, self.verifier), base_url=self.settings.origin) as ws_client:
                c = ws_client.post(
                    "/api/songs/create",
                    json={"request_id": "a" * 32, "title": "Workspace Breakdown", "brief": "60s beatdown breakdown", "mode": "instrumental"},
                    headers=hdr,
                )
                self.assertEqual(c.status_code, 200, c.text)
                ws_rid = c.json()["run_id"]
                t = ws_client.post(
                    "/api/songs/breakdown",
                    json={"action": "take", "run_id": ws_rid, "title": "Workspace Breakdown", "duration": 60, "profile": "beatdown", "bpm": 120, "model": "v6-wild", "expected_revision": 1},
                    headers=hdr,
                ).json()["active_take"]
                ws_client.post(
                    "/api/songs/breakdown",
                    json={"action": "review", "run_id": ws_rid, "candidate_id": t["candidate_id"], "package_sha256": t["package_sha256"], "decision": "keep"},
                    headers=hdr,
                )
                ws_client.post(
                    "/api/songs/breakdown",
                    json={"action": "approve", "run_id": ws_rid, "candidate_id": t["candidate_id"], "package_sha256": t["package_sha256"], "approved": True},
                    headers=hdr,
                )
                done = ws_client.post(
                    "/api/songs/breakdown",
                    json={"action": "handoff", "run_id": ws_rid, "candidate_id": t["candidate_id"], "package_sha256": t["package_sha256"], "request_id": "b" * 32, "expected_revision": 1},
                    headers=hdr,
                )
                self.assertEqual(done.status_code, 200, done.text)
                self.assertEqual(done.json()["state"]["saved_package"]["provider_options"]["duration"], 60)
                self.assertEqual(ws.list_runs(10)[0]["mode"], "instrumental")


if __name__ == "__main__":
    unittest.main()
