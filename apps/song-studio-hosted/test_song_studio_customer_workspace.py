"""Multi-tenant isolation, restart persistence, and boundary tests for customer workspaces."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from song_studio_customer_accounts import CustomerAccounts
from song_studio_customer_policy import CUSTOMER_SCOPE, CustomerAuth, CustomerVerifier
from song_studio_customer_seed import CustomerSeedUnavailableError, build_clean_customer_bundle
from song_studio_customer_workspace import CustomerWorkspaces
from song_studio_host import OwnerVerifier, Settings, create_app
from song_studio_host_store import export_workspace, materialize
from test_song_creation import Snapshot
from test_song_studio_customer_registration import FakeAccounts


CUED_LYRICS = """[Verse 1]
Lantern light across the harbor wall
[Beat: Double kick enters]
Waves break hard against the iron pier

[Chorus]
Hold the line until the morning clears (HOLD IT!)
Keep the beacon burning through the squall"""


class CustomerWorkspaceIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.customer_db = Path(self.tmp.name) / "customer_workspaces.sqlite3"

        self.owner_sub = "google-oauth2|owner-account"
        self.owner_hash = hashlib.sha256(self.owner_sub.encode("utf-8")).hexdigest()
        self.settings = Settings(
            "https://auth.example.net",
            "https://studio.example.net",
            self.owner_hash,
            "postgresql://owner-fixture-db",
            "owner-client",
        )
        self.customer_auth = CustomerAuth(
            self.settings.issuer,
            self.settings.origin + "/customer-api",
            "customer-client",
            self.settings.resource,
            self.settings.owner,
        )
        keys = SimpleNamespace(
            get_signing_key_from_jwt=lambda t: SimpleNamespace(key=self.key.public_key())
        )
        self.owner_verifier = OwnerVerifier(self.settings, keys)
        self.customer_verifier = CustomerVerifier(self.customer_auth, keys)
        self.accounts = FakeAccounts()

        # Owner workspace holds private research records ("PRIVATE CANARY") and an owner-only song.
        self.owner_ws = Snapshot()
        base = build_clean_customer_bundle()
        with materialize(base) as (root, store, studio):
            priv = {
                "id": "owner-private-canary-source",
                "type": "source",
                "title": "Owner Private Research",
                "content": "PRIVATE CANARY owner-only research note",
                "status": "reviewed",
                "evidence_type": "hypothesis",
                "source_ids": [],
                "tags": ["private"],
                "platform": "suno",
                "model_version": "unknown",
                "confidence_rationale": "fixture",
                "visibility": "local",
                "rights": "synthetic",
                "details": {"creator": "owner", "locator": "private", "accessed_at": "2026-12-16"},
                "supersedes": [],
            }
            store.promote(store.propose(priv, 0, "owner", "fixture")["proposal_id"], "owner", "fixture")
            self.owner_song = studio.create_song(
                "0" * 32, "OWNER_PRIVATE_SONG_CANARY", "Private founder concept"
            )["run_id"]
            self.owner_ws.bundle = export_workspace(root, studio.db, format_version="triple7-workspace/2")

    def _owner_headers(self):
        now_ts = int(time.time())
        tok = jwt.encode(
            {
                "sub": self.owner_sub,
                "iss": self.settings.issuer,
                "aud": self.settings.resource,
                "iat": now_ts - 1,
                "exp": now_ts + 300,
                "scope": "song:studio",
                "azp": self.settings.client_id,
            },
            self.key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        )
        return {"Authorization": "Bearer " + tok}

    def _customer_headers(self, sub="google-oauth2|alice", **overrides):
        now_ts = int(time.time())
        claims = {
            "sub": sub,
            "iss": self.settings.issuer,
            "aud": self.customer_auth.audience,
            "iat": now_ts - 1,
            "exp": now_ts + 300,
            "scope": CUSTOMER_SCOPE,
            "azp": self.customer_auth.client_id,
        }
        claims.update(overrides)
        tok = jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": "fixture"})
        return {"Authorization": "Bearer " + tok}

    def _make_client(self, customer_workspaces=None):
        cw = customer_workspaces or CustomerWorkspaces(
            self.customer_db, self.owner_hash, accounts=self.accounts
        )
        app = create_app(
            self.settings,
            self.owner_ws,
            self.owner_verifier,
            customer_auth=self.customer_auth,
            customer_accounts=self.accounts,
            customer_verifier=self.customer_verifier,
            customer_workspaces=cw,
        )
        return TestClient(app, base_url=self.settings.origin)

    def test_separate_storage_boundary_and_fail_closed_seed_guard(self):
        # 1. Disabled by default when customer_workspaces is omitted.
        with patch.dict("os.environ", {"SONG_STUDIO_CUSTOMER_WORKSPACE_DSN": ""}):
            app_no_ws = create_app(
                self.settings,
                self.owner_ws,
                self.owner_verifier,
                customer_auth=self.customer_auth,
                customer_accounts=self.accounts,
                customer_verifier=self.customer_verifier,
            )
            with TestClient(app_no_ws, base_url=self.settings.origin) as c:
                self.assertEqual(c.get("/customer/workspace").status_code, 404)
                self.assertEqual(c.get("/api/customer/workspace/config").status_code, 404)
                self.assertEqual(
                    c.post("/api/customer/workspace/session", headers=self._customer_headers()).status_code,
                    404,
                )

        # 2. Cannot share the owner's database DSN.
        shared_dsn_ws = CustomerWorkspaces(self.settings.dsn, self.owner_hash)
        with self.assertRaisesRegex(ValueError, "separate customer authentication and storage"):
            create_app(
                self.settings,
                self.owner_ws,
                self.owner_verifier,
                customer_auth=self.customer_auth,
                customer_accounts=self.accounts,
                customer_verifier=self.customer_verifier,
                customer_workspaces=shared_dsn_ws,
            )

        # 3. Cannot mount customer workspaces without customer_auth.
        cw = CustomerWorkspaces(self.customer_db, self.owner_hash)
        with self.assertRaisesRegex(ValueError, "separate customer authentication and storage"):
            create_app(self.settings, self.owner_ws, self.owner_verifier, customer_workspaces=cw)

        # 4. Sanitized seed has zero local records, zero songs, zero journal/documents, and fails closed if unavailable.
        clean = build_clean_customer_bundle()
        self.assertEqual(clean["songs"], {"runs": [], "candidates": [], "events": []})
        self.assertEqual(clean["journal"], {})
        self.assertEqual(clean["documents"], {})
        self.assertNotIn("PRIVATE CANARY", json.dumps(clean))
        self.assertTrue(all(r["visibility"] == "shared" and r["status"] == "reviewed" for r in clean["records"]))

        with patch(
            "song_studio_customer_workspace.build_clean_customer_bundle",
            side_effect=CustomerSeedUnavailableError("seed broken"),
        ):
            bad_cw = CustomerWorkspaces(Path(self.tmp.name) / "bad.sqlite3", self.owner_hash)
            with self.assertRaises(CustomerSeedUnavailableError):
                bad_cw.initialize()

    def test_two_customers_strict_cross_tenant_owner_backup_mcp_and_research_isolation(self):
        alice = self._customer_headers("google-oauth2|customer-alice")
        bob = self._customer_headers("google-oauth2|customer-bob")
        owner = self._owner_headers()

        with self._make_client() as c:
            # Shell & public config
            shell = c.get("/customer/workspace")
            self.assertEqual(shell.status_code, 200)
            self.assertIn("script-src 'self'", shell.headers["Content-Security-Policy"])
            cfg = c.get("/api/customer/workspace/config").json()
            self.assertEqual(cfg["surface"], "customer")
            self.assertFalse(cfg["ai_assistant_enabled"])

            # Session bootstrap rejects spoofed body/query and owner/unauthenticated tokens
            self.assertEqual(c.post("/api/customer/workspace/session").status_code, 401)
            self.assertEqual(c.post("/api/customer/workspace/session", headers=owner).status_code, 401)
            self.assertEqual(
                c.post("/api/customer/workspace/session?account_id=spoof", headers=alice).status_code,
                400,
            )
            self.assertEqual(
                c.post(
                    "/api/customer/workspace/session",
                    headers=alice,
                    json={"workspace_key": self.owner_hash},
                ).status_code,
                400,
            )

            s_alice = c.post("/api/customer/workspace/session", headers=alice)
            self.assertEqual(s_alice.status_code, 200, s_alice.text)
            self.assertTrue(s_alice.json()["created"])
            self.assertFalse(c.post("/api/customer/workspace/session", headers=alice).json()["created"])

            s_bob = c.post("/api/customer/workspace/session", headers=bob)
            self.assertEqual(s_bob.status_code, 200, s_bob.text)
            self.assertTrue(s_bob.json()["created"])

            # Neither customer can access ANY owner route, backup, private research, or MCP operation!
            for cust in (alice, bob):
                for owner_get in (
                    "/api/account",
                    "/api/export",
                    f"/api/songs/breakdown?run_id={self.owner_song}",
                    f"/api/songs/vocal?run_id={self.owner_song}",
                ):
                    r = c.get(owner_get, headers=cust)
                    self.assertEqual(r.status_code, 401, owner_get)
                    self.assertNotIn("PRIVATE CANARY", r.text)
                    self.assertNotIn("OWNER_PRIVATE_SONG_CANARY", r.text)
                for owner_post, body in (
                    ("/api/songs/create", {"request_id": "1" * 32, "title": "X", "brief": "Y"}),
                    (
                        "/api/songs/save",
                        {
                            "run_id": self.owner_song,
                            "request_id": "2" * 32,
                            "expected_revision": 1,
                            "title": "X",
                            "lyrics": "",
                            "style": "",
                            "exclude": "",
                            "reference_notes": "",
                            "source_candidate_id": None,
                        },
                    ),
                    ("/api/songs/breakdown", {"action": "refresh", "run_id": self.owner_song, "expected_knowledge_sha256": "a" * 64}),
                    ("/api/songs/vocal", {"action": "refresh", "run_id": self.owner_song, "expected_knowledge_sha256": "a" * 64}),
                    ("/api/lyric-analysis", {"line": "Hold the lantern"}),
                    ("/api/import", build_clean_customer_bundle()),
                ):
                    self.assertEqual(c.post(owner_post, headers=cust, json=body).status_code, 401, owner_post)

                for mcp_call in (
                    {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": "search_knowledge", "arguments": {"query": "EDM"}},
                    },
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "suggest_song_edit", "arguments": {}},
                    },
                ):
                    r_mcp = c.post(
                        "/mcp",
                        headers={**cust, "Accept": "application/json, text/event-stream"},
                        json=mcp_call,
                    )
                    self.assertEqual(r_mcp.status_code, 401)
                    self.assertNotIn("PRIVATE CANARY", r_mcp.text)

                for nonexistent_backup in (
                    "/api/customer/export",
                    "/api/customer/import",
                    "/api/customer/workspace/export",
                    "/api/customer/workspace/import",
                    "/api/customer/workspace/knowledge",
                    "/api/customer/workspace/suggest",
                ):
                    self.assertEqual(c.get(nonexistent_backup, headers=cust).status_code, 404)
                    self.assertEqual(c.post(nonexistent_backup, headers=cust, json={}).status_code, 404)

            # Alice creates a lyric song, saves arrangement & lyrics, runs Line craft + Vocal Director
            alice_song = c.post(
                "/api/customer/workspace/songs/create",
                headers=alice,
                json={"request_id": "a" * 32, "title": "Alice Harbor Neon", "brief": "Storm duet"},
            ).json()["run_id"]
            arr_note = "Arrangement plan: 136 BPM, 4/4, target 2:00, lyric sections, Verse 1 8 bars > Chorus 8 bars"
            saved_alice = c.post(
                "/api/customer/workspace/songs/save",
                headers=alice,
                json={
                    "run_id": alice_song,
                    "request_id": "b" * 32,
                    "expected_revision": 1,
                    "title": "Alice Harbor Neon",
                    "lyrics": CUED_LYRICS,
                    "style": "Post-hardcore rock; 136 BPM, 4/4; wide guitars",
                    "exclude": "kazoo",
                    "reference_notes": "Alice private studio note",
                    "source_candidate_id": None,
                    "arrangement_note": arr_note,
                },
            )
            self.assertEqual(saved_alice.status_code, 200, saved_alice.text)

            # Deterministic lyric line analysis works for Alice
            la = c.post(
                "/api/customer/workspace/lyric-analysis",
                headers=alice,
                json={"line": "Lantern light across the harbor wall"},
            )
            self.assertEqual(la.status_code, 200, la.text)
            self.assertGreater(la.json()["known_syllables_min"], 0)

            # Alice builds, reviews, approves, and saves a Vocal Director duet package
            vt = c.post(
                "/api/customer/workspace/songs/vocal",
                headers=alice,
                json={
                    "action": "take",
                    "run_id": alice_song,
                    "title": "Alice Harbor Neon",
                    "cast_type": "male_female_duet",
                    "voices": None,
                    "section_assignments": None,
                    "exclude": "kazoo",
                    "model": "v6.1",
                    "single_singer_multi_mode": False,
                    "expected_revision": 2,
                },
            ).json()["active_take"]
            c.post(
                "/api/customer/workspace/songs/vocal",
                headers=alice,
                json={
                    "action": "review",
                    "run_id": alice_song,
                    "candidate_id": vt["candidate_id"],
                    "package_sha256": vt["package_sha256"],
                    "decision": "keep",
                },
            )
            c.post(
                "/api/customer/workspace/songs/vocal",
                headers=alice,
                json={
                    "action": "approve",
                    "run_id": alice_song,
                    "candidate_id": vt["candidate_id"],
                    "package_sha256": vt["package_sha256"],
                    "approved": True,
                },
            )
            vh = c.post(
                "/api/customer/workspace/songs/vocal",
                headers=alice,
                json={
                    "action": "handoff",
                    "run_id": alice_song,
                    "candidate_id": vt["candidate_id"],
                    "package_sha256": vt["package_sha256"],
                    "request_id": "c" * 32,
                    "expected_revision": 2,
                },
            )
            self.assertEqual(vh.status_code, 200, vh.text)
            self.assertEqual(vh.json()["working_copy"]["arrangement_note"], arr_note)

            # Both Atlanta regional presets are available and editable in Alice's customer workspace
            cust_vstate = c.get(
                f"/api/customer/workspace/songs/vocal?run_id={alice_song}", headers=alice
            ).json()
            atlanta_presets = {p["id"]: p for p in cust_vstate["creative_presets"]}
            self.assertIn("atlanta-pocket-trap", atlanta_presets)
            self.assertIn("atlanta-melodic-trap", atlanta_presets)
            melodic = atlanta_presets["atlanta-melodic-trap"]
            mel_sel = {
                "id": melodic["id"],
                "version": melodic["version"],
                "category": melodic["category"],
                "label": melodic["label"],
                "suggested_controls": melodic["suggested_controls"],
            }
            mel_prev = c.post(
                "/api/customer/workspace/songs/vocal",
                headers=alice,
                json={
                    "action": "preview",
                    "run_id": alice_song,
                    "title": "Alice Harbor Neon",
                    "lyrics": vh.json()["working_copy"]["lyrics"],
                    "cast_type": melodic["cast_type"],
                    "voices": melodic["voices"],
                    "section_assignments": None,
                    "existing_style": vh.json()["working_copy"]["style"],
                    "exclude": "kazoo, " + melodic["exclude"],
                    "model": "v6.1",
                    "single_singer_multi_mode": False,
                    "musical_style": melodic["music"],
                    "preserve_existing_style": True,
                    "preset_selection": mel_sel,
                },
            )
            self.assertEqual(mel_prev.status_code, 200, mel_prev.text)
            self.assertIn("Post-hardcore rock; 136 BPM, 4/4", mel_prev.json()["preview"]["fields"]["style"])
            self.assertIn("kazoo", mel_prev.json()["preview"]["fields"]["exclude"])

            # Alice also builds, reviews, approves, and saves a 30s Instrumental Breakdown song
            alice_bd = c.post(
                "/api/customer/workspace/songs/create",
                headers=alice,
                json={
                    "request_id": "d" * 32,
                    "title": "Alice Breakdown",
                    "brief": "30s deathcore clip",
                    "mode": "instrumental",
                },
            ).json()["run_id"]
            bt = c.post(
                "/api/customer/workspace/songs/breakdown",
                headers=alice,
                json={
                    "action": "take",
                    "run_id": alice_bd,
                    "title": "Alice Breakdown",
                    "duration": 30,
                    "profile": "deathcore",
                    "bpm": 160,
                    "model": "v6.1",
                    "expected_revision": 1,
                },
            ).json()["active_take"]
            c.post(
                "/api/customer/workspace/songs/breakdown",
                headers=alice,
                json={
                    "action": "review",
                    "run_id": alice_bd,
                    "candidate_id": bt["candidate_id"],
                    "package_sha256": bt["package_sha256"],
                    "decision": "keep",
                },
            )
            c.post(
                "/api/customer/workspace/songs/breakdown",
                headers=alice,
                json={
                    "action": "approve",
                    "run_id": alice_bd,
                    "candidate_id": bt["candidate_id"],
                    "package_sha256": bt["package_sha256"],
                    "approved": True,
                },
            )
            bh = c.post(
                "/api/customer/workspace/songs/breakdown",
                headers=alice,
                json={
                    "action": "handoff",
                    "run_id": alice_bd,
                    "candidate_id": bt["candidate_id"],
                    "package_sha256": bt["package_sha256"],
                    "request_id": "e" * 32,
                    "expected_revision": 1,
                    "replace_existing": True,
                },
            )
            self.assertEqual(bh.status_code, 200, bh.text)

            # Bob creates his own independent song
            bob_song = c.post(
                "/api/customer/workspace/songs/create",
                headers=bob,
                json={"request_id": "f" * 32, "title": "Bob Desert Highway", "brief": "Acoustic drive"},
            ).json()["run_id"]

            # Verify strict cross-customer isolation: Bob sees ONLY Bob's song; Alice sees ONLY Alice's 2 songs
            alice_list = c.get("/api/customer/workspace/songs", headers=alice).json()["songs"]
            bob_list = c.get("/api/customer/workspace/songs", headers=bob).json()["songs"]
            self.assertEqual({r["run_id"] for r in alice_list}, {alice_song, alice_bd})
            self.assertEqual({r["run_id"] for r in bob_list}, {bob_song})

            # Bob cannot read or mutate Alice's songs or Owner's song across ANY endpoint
            for target_rid in (alice_song, alice_bd, self.owner_song):
                self.assertEqual(
                    c.get(f"/api/customer/workspace/songs/run?run_id={target_rid}", headers=bob).status_code,
                    404,
                )
                self.assertEqual(
                    c.get(f"/api/customer/workspace/songs/vocal?run_id={target_rid}", headers=bob).status_code,
                    404,
                )
                self.assertEqual(
                    c.get(f"/api/customer/workspace/songs/breakdown?run_id={target_rid}", headers=bob).status_code,
                    404,
                )
                self.assertEqual(
                    c.post(
                        "/api/customer/workspace/songs/save",
                        headers=bob,
                        json={
                            "run_id": target_rid,
                            "request_id": "9" * 32,
                            "expected_revision": 1,
                            "title": "Tamper",
                            "lyrics": "Tamper",
                            "style": "",
                            "exclude": "",
                            "reference_notes": "",
                            "source_candidate_id": None,
                        },
                    ).status_code,
                    404,
                )
                self.assertEqual(
                    c.post(
                        "/api/customer/workspace/songs/history",
                        headers=bob,
                        json={"run_id": target_rid, "entry_ids": ["saved:1"], "archived": True},
                    ).status_code,
                    404,
                )

            # Verify sanitized run payload exposes zero internal method records or owner canaries
            alice_run_payload = c.get(
                f"/api/customer/workspace/songs/run?run_id={alice_song}", headers=alice
            ).json()
            serialized = json.dumps(alice_run_payload)
            for forbidden in (
                "PRIVATE CANARY",
                "OWNER_PRIVATE_SONG_CANARY",
                "background_methods",
                "knowledge",
                "Knowledge ",
                "compiler_inputs",
            ):
                self.assertNotIn(forbidden, serialized)

    def test_restart_persistence_duplicate_creation_concurrent_requests_and_stale_revisions(self):
        alice = self._customer_headers("google-oauth2|alice-persist")
        bob = self._customer_headers("google-oauth2|bob-persist")

        with self._make_client() as c:
            # 1. Concurrent duplicate creation requests (same request_id across 6 threads)
            req_id = "1" * 32
            payload = {"request_id": req_id, "title": "Idempotent Song", "brief": "First creation"}
            with ThreadPoolExecutor(max_workers=6) as pool:
                responses = list(
                    pool.map(
                        lambda _: c.post("/api/customer/workspace/songs/create", headers=alice, json=payload),
                        range(6),
                    )
                )
            self.assertTrue(all(r.status_code == 200 for r in responses), [r.text for r in responses])
            rids = {r.json()["run_id"] for r in responses}
            self.assertEqual(len(rids), 1)
            rid = next(iter(rids))
            self.assertEqual(sum(1 for r in responses if not r.json()["replayed"]), 1)
            self.assertEqual(sum(1 for r in responses if r.json()["replayed"]), 5)

            # Conflicting payload with same request_id fails with 409
            conflict_create = c.post(
                "/api/customer/workspace/songs/create",
                headers=alice,
                json={"request_id": req_id, "title": "Different Title", "brief": "First creation"},
            )
            self.assertEqual(conflict_create.status_code, 409)

            # 2. Save revision 2 and revision 3, test stale revision 409, and archive revision 1
            for rev, line_txt, req_ch in ((1, "[Verse]\nDraft one", "2"), (2, "[Verse]\nDraft two", "3")):
                r_save = c.post(
                    "/api/customer/workspace/songs/save",
                    headers=alice,
                    json={
                        "run_id": rid,
                        "request_id": req_ch * 32,
                        "expected_revision": rev,
                        "title": "Idempotent Song",
                        "lyrics": line_txt,
                        "style": "Rock; 120 BPM",
                        "exclude": "",
                        "reference_notes": "",
                        "source_candidate_id": None,
                    },
                )
                self.assertEqual(r_save.status_code, 200)

            stale_save = c.post(
                "/api/customer/workspace/songs/save",
                headers=alice,
                json={
                    "run_id": rid,
                    "request_id": "4" * 32,
                    "expected_revision": 1,
                    "title": "Idempotent Song",
                    "lyrics": "[Verse]\nStale overwrite attempt",
                    "style": "",
                    "exclude": "",
                    "reference_notes": "",
                    "source_candidate_id": None,
                },
            )
            self.assertEqual(stale_save.status_code, 409)

            arch = c.post(
                "/api/customer/workspace/songs/history",
                headers=alice,
                json={"run_id": rid, "entry_ids": ["saved:1"], "archived": True},
            )
            self.assertEqual(arch.status_code, 200)

            # Bob saves one song before restart
            bob_rid = c.post(
                "/api/customer/workspace/songs/create",
                headers=bob,
                json={"request_id": "5" * 32, "title": "Bob Persistent Track", "brief": "Synthwave"},
            ).json()["run_id"]

        # 3. Simulated full process/server restart on the same disk SQLite database
        restarted_cw = CustomerWorkspaces(self.customer_db, self.owner_hash, accounts=self.accounts)
        with self._make_client(customer_workspaces=restarted_cw) as c2:
            alice_run = c2.get(f"/api/customer/workspace/songs/run?run_id={rid}", headers=alice)
            self.assertEqual(alice_run.status_code, 200)
            data = alice_run.json()
            self.assertEqual(data["working_copy"]["revision"], 3)
            self.assertEqual(data["working_copy"]["lyrics"], "[Verse]\nDraft two")
            self.assertTrue(any(e["kind"] == "history_visibility" for e in data["events"]))

            bob_songs = c2.get("/api/customer/workspace/songs", headers=bob).json()["songs"]
            self.assertEqual([s["run_id"] for s in bob_songs], [bob_rid])
            self.assertEqual(
                c2.get(f"/api/customer/workspace/songs/run?run_id={rid}", headers=bob).status_code,
                404,
            )


DSN = os.getenv("SWE_CREDIT_TEST_DSN", "")


@unittest.skipUnless(DSN, "Disposable PostgreSQL required")
class PostgresCustomerWorkspaceTests(unittest.TestCase):
    def test_postgres_multi_tenant_isolation_concurrency_and_restart(self):
        owner_hash = hashlib.sha256(b"google-oauth2|pg-owner").hexdigest()
        auth = CustomerAuth(
            "https://auth.example.net",
            "https://studio.example.net/customer-api",
            "customer-client",
            "https://studio.example.net/mcp",
            owner_hash,
        )
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        verifier = CustomerVerifier(
            auth,
            SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=key.public_key())),
        )

        def make_p(sub):
            now_ts = int(time.time())
            tok = jwt.encode(
                {
                    "sub": sub,
                    "iss": "https://auth.example.net/",
                    "aud": auth.audience,
                    "iat": now_ts - 1,
                    "exp": now_ts + 300,
                    "scope": CUSTOMER_SCOPE,
                    "azp": auth.client_id,
                },
                key,
                algorithm="RS256",
                headers={"kid": "k"},
            )
            return verifier.verify(tok)

        p1 = make_p("google-oauth2|pg-alice")
        p2 = make_p("google-oauth2|pg-bob")

        accounts = CustomerAccounts(DSN, owner_hash)
        accounts.initialize()
        cw = CustomerWorkspaces(DSN, owner_hash, accounts=accounts)
        cw.initialize()

        with ThreadPoolExecutor(max_workers=4) as pool:
            created = list(
                pool.map(lambda _: cw.create_song(p1, "7" * 32, "PG Song", "PG brief"), range(4))
            )
        self.assertEqual(len({x["run_id"] for x in created}), 1)
        rid = created[0]["run_id"]

        cw.save_working_copy(
            p1,
            rid,
            request_id="8" * 32,
            expected_revision=1,
            title="PG Song",
            lyrics=CUED_LYRICS,
            style="Rock; 128 BPM, 4/4",
            exclude="",
            reference_notes="",
        )
        self.assertEqual(cw.list_runs(p2), [])

        # Reconnect fresh CustomerWorkspaces instance (restart persistence)
        cw_restarted = CustomerWorkspaces(DSN, owner_hash, accounts=accounts)
        loaded = cw_restarted.get_customer_run(p1, rid)
        self.assertEqual(loaded["working_copy"]["revision"], 2)
        self.assertEqual(loaded["working_copy"]["lyrics"], CUED_LYRICS)


if __name__ == "__main__":
    unittest.main()
