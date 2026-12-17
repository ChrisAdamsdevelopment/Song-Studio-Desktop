"""Tests for reviewed, sanitized shared knowledge updates and customer project preservation."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from music_kb import Store
from song_studio_customer_accounts import CustomerAccounts
from song_studio_customer_policy import CUSTOMER_SCOPE, CustomerAuth, CustomerVerifier
from song_studio_customer_seed import (
    ATLANTA_SHARED_METHOD_ID,
    BASELINE_SOURCE_ID,
    CustomerSeedUnavailableError,
    build_current_shared_release,
    build_shared_release_v1,
)
from song_studio_customer_workspace import CustomerWorkspaces
from song_studio_knowledge_updates import (
    ConflictingSharedUpdateError,
    SHARED_RELEASE_SCHEMA,
    SharedKnowledgeUpdateError,
    StaleSharedUpdateError,
    apply_shared_release_to_bundle,
    extract_sanitized_shared_records,
    validate_shared_release,
)
from song_studio_regional_presets import CATALOG_SCHEMA, get_creative_preset, preset_catalog
from song_studio_vocal_director import extract_performed_lyrics


SAMPLE_LYRICS = """[Verse 1]
Raindrops drum across the boulevard
[Beat: 808 sub slide enters]
Count every mile on the dashboard card

[Hook]
Hold my ground when the night runs cold
Keep every promise that I ever told"""


class SharedKnowledgeUpdatesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.owner_hash = hashlib.sha256(b"google-oauth2|founder-owner").hexdigest()
        self.auth = CustomerAuth(
            "https://auth.example.net",
            "https://studio.example.net/customer-api",
            "customer-client",
            "https://studio.example.net/mcp",
            self.owner_hash,
        )
        self.verifier = CustomerVerifier(
            self.auth,
            SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=self.key.public_key())),
        )

    def _principal(self, sub):
        now_ts = int(time.time())
        tok = jwt.encode(
            {
                "sub": sub,
                "iss": "https://auth.example.net/",
                "aud": self.auth.audience,
                "iat": now_ts - 1,
                "exp": now_ts + 300,
                "scope": CUSTOMER_SCOPE,
                "azp": self.auth.client_id,
            },
            self.key,
            algorithm="RS256",
            headers={"kid": "fixture"},
        )
        return self.verifier.verify(tok)

    def _build_release_v3(self, base_v2):
        """Construct a valid Release v3 that upgrades one GUIDANCE pin to rev 2 and Atlanta Pocket preset to v2."""
        rel3 = deepcopy(base_v2)
        rel3.pop("release_sha256", None)
        rel3["release_version"] = 3
        rel3["seed_id"] = "customer-method-seed/3"
        for item in rel3["records"]:
            if item["record"]["id"] == "suno-sty-vocal-performer-profile":
                prior_rec = deepcopy(item["record"])
                item["history"] = [prior_rec]
                item["target_revision"] = 2
                item["record"]["content"] = (
                    prior_rec["content"]
                    + " Keep regional phrasing consistent across sections without forcing phonetic dialect spelling."
                )
                break
        cat3 = deepcopy(preset_catalog())
        cat3.pop("catalog_sha256", None)
        cat3["catalog_version"] = 2
        for p in cat3["presets"]:
            if p["id"] == "atlanta-pocket-trap":
                p["version"] = 2
                p["music"]["pulse"] = "136 BPM, 4/4, deeper 68 BPM half-time pocket"
                p["voices"][0]["delivery_cue"] = "Updated v2 drawl pocket, crisp punchlines"
                p["voice"]["delivery_cue"] = "Updated v2 drawl pocket, crisp punchlines"
        rel3["preset_catalog"] = cat3
        return validate_shared_release(rel3)

    def test_private_corpus_and_experiment_separation_during_shared_extraction(self):
        store_dir = Path(self.tmp.name) / "mixed_corpus"
        store = Store(store_dir)

        shared_src = {
            "id": "approved-public-craft-source",
            "type": "source",
            "title": "Approved Sanitized Craft Source",
            "content": "Sanitized craft specification for public customer methods.",
            "status": "reviewed",
            "evidence_type": "firsthand",
            "source_ids": [],
            "tags": ["sanitized"],
            "platform": "suno",
            "model_version": "v6.1",
            "confidence_rationale": "Reviewed baseline source.",
            "visibility": "shared",
            "rights": "original",
            "details": {
                "creator": "Songwriter Engine",
                "locator": "https://songwriterengine.com/methods/craft-v1",
                "accessed_at": "2026-12-16",
            },
            "supersedes": [],
        }
        local_src = {
            "id": "founder-private-session-notes",
            "type": "source",
            "title": "Founder Private Session Notes",
            "content": "PRIVATE FOUNDER TAKE SECRET_CANARY_777",
            "status": "reviewed",
            "evidence_type": "firsthand",
            "source_ids": [],
            "tags": ["private"],
            "platform": "suno",
            "model_version": "v6.1",
            "confidence_rationale": "Private note.",
            "visibility": "local",
            "rights": "private",
            "details": {
                "creator": "owner",
                "locator": "private-archive",
                "accessed_at": "2026-12-16",
            },
            "supersedes": [],
        }
        shared_method = {
            "id": "shared-clean-cadence-method",
            "type": "knowledge",
            "title": "Clean Pocket Cadence Guidance",
            "content": "Leave breath space between internal rhymes and end punchlines on crisp consonants.",
            "status": "reviewed",
            "evidence_type": "inference",
            "source_ids": ["approved-public-craft-source"],
            "tags": ["rap", "cadence"],
            "platform": "suno",
            "model_version": "v6.1",
            "confidence_rationale": "Sanitized method.",
            "visibility": "shared",
            "rights": "original",
            "details": {"domain": "creative_playbook", "creative_retrieval": False},
            "supersedes": [],
        }
        private_exp = {
            "id": "founder-private-accent-experiment",
            "type": "experiment",
            "title": "Private Founder Experiment",
            "content": "PRIVATE EXPERIMENT SECRET_CANARY_888",
            "status": "reviewed",
            "evidence_type": "hypothesis",
            "source_ids": ["founder-private-session-notes"],
            "tags": ["private-exp"],
            "platform": "suno",
            "model_version": "v6.1",
            "confidence_rationale": "Planned only.",
            "visibility": "local",
            "rights": "private",
            "details": {
                "hypothesis": "h",
                "controls": "c",
                "prompt": "p",
                "settings": "s",
                "repetitions": 2,
                "rubric": "r",
                "observations": "none",
                "limitations": "unrun",
            },
            "supersedes": [],
        }
        pending_unreviewed = {
            "id": "shared-unpromoted-draft-method",
            "type": "knowledge",
            "title": "Unpromoted Draft",
            "content": "UNPROMOTED_DRAFT_999",
            "status": "reviewed",
            "evidence_type": "hypothesis",
            "source_ids": [],
            "tags": ["draft"],
            "platform": "suno",
            "model_version": "v6.1",
            "confidence_rationale": "Pending review.",
            "visibility": "shared",
            "rights": "original",
            "details": {},
            "supersedes": [],
        }

        for rec in (shared_src, local_src, shared_method, private_exp):
            pid = store.propose(rec, 0, "tester", "fixture")["proposal_id"]
            store.promote(pid, "maintainer", "fixture")
        # Leave pending_unreviewed in inbox without promoting!
        store.propose(pending_unreviewed, 0, "tester", "pending only")

        extracted = extract_sanitized_shared_records(store)
        extracted_ids = [x["record"]["id"] for x in extracted]
        self.assertEqual(extracted_ids, ["approved-public-craft-source", "shared-clean-cadence-method"])
        blob = json.dumps(extracted)
        for secret in ("SECRET_CANARY_777", "SECRET_CANARY_888", "UNPROMOTED_DRAFT_999"):
            self.assertNotIn(secret, blob)

        # Requesting a private/local or experiment record explicitly fails closed!
        with self.assertRaises(SharedKnowledgeUpdateError):
            extract_sanitized_shared_records(store, include_ids=["founder-private-session-notes"])
        with self.assertRaises(SharedKnowledgeUpdateError):
            extract_sanitized_shared_records(store, include_ids=["founder-private-accent-experiment"])

        # Shared record containing a raw clip UUID fails sanitization!
        leaked_shared = dict(
            shared_method,
            id="shared-leaked-uuid-method",
            content="Derived from take e8df7c86-0e58-49ec-a232-288f84fb5778 in studio.",
        )
        pid_leak = store.propose(leaked_shared, 0, "tester", "fixture")["proposal_id"]
        store.promote(pid_leak, "maintainer", "fixture")
        with self.assertRaises(SharedKnowledgeUpdateError):
            extract_sanitized_shared_records(store)

    def test_upgrades_project_preservation_stale_versions_invalid_entries_and_rejected_recovery(self):
        alice = self._principal("google-oauth2|alice-upgrade")
        bob = self._principal("google-oauth2|bob-upgrade")
        db_path = Path(self.tmp.name) / "customer_upgrades.sqlite3"

        rel_v1 = build_shared_release_v1()
        rel_v2 = build_current_shared_release()
        rel_v3 = self._build_release_v3(rel_v2)

        # 1. Start customer workspace on Release v1 (26 records) and build real projects for Alice & Bob.
        cw = CustomerWorkspaces(db_path, self.owner_hash, shared_release=rel_v1)
        cw.initialize()
        self.assertEqual(cw.ensure_workspace(alice)["release_version"], 1)

        alice_song = cw.create_song(alice, "1" * 32, "Atlanta Rain", "Southern pocket story")["run_id"]
        arr_note = "Arrangement plan: 140 BPM, 4/4, target 2:00, lyric sections, Verse 1 8 bars > Hook 8 bars"
        cw.save_working_copy(
            alice,
            alice_song,
            request_id="2" * 32,
            expected_revision=1,
            title="Atlanta Rain",
            lyrics=SAMPLE_LYRICS,
            style="Custom smoky brass intro; 140 BPM, 4/4",
            exclude="kazoo",
            reference_notes="Keep 808 slide clean",
            arrangement_note=arr_note,
        )

        # Alice selects Atlanta Deep Southern Pocket (v1), customizes voice delivery_cue, builds, approves, saves.
        p1 = get_creative_preset("atlanta-pocket-trap")
        alice_voices = deepcopy(p1["voices"])
        alice_voices[0]["delivery_cue"] = "Alice v1 custom Southern pocket drawl"
        preset_sel_v1 = {
            "id": p1["id"],
            "version": p1["version"],
            "category": p1["category"],
            "label": p1["label"],
            "suggested_controls": deepcopy(p1["suggested_controls"]),
        }
        take_state = cw.dispatch_vocal(
            alice,
            {
                "action": "take",
                "run_id": alice_song,
                "title": "Atlanta Rain",
                "cast_type": "solo",
                "voices": alice_voices,
                "section_assignments": None,
                "exclude": "kazoo, " + p1["exclude"],
                "model": "v6.1-wild",
                "single_singer_multi_mode": False,
                "expected_revision": 2,
                "musical_style": p1["music"],
                "preserve_existing_style": True,
                "preset_selection": preset_sel_v1,
            },
        )
        cand = take_state["active_take"]
        cw.dispatch_vocal(
            alice,
            {
                "action": "review",
                "run_id": alice_song,
                "candidate_id": cand["candidate_id"],
                "package_sha256": cand["package_sha256"],
                "decision": "keep",
            },
        )
        cw.dispatch_vocal(
            alice,
            {
                "action": "approve",
                "run_id": alice_song,
                "candidate_id": cand["candidate_id"],
                "package_sha256": cand["package_sha256"],
                "approved": True,
            },
        )
        saved_v1 = cw.dispatch_vocal(
            alice,
            {
                "action": "handoff",
                "run_id": alice_song,
                "candidate_id": cand["candidate_id"],
                "package_sha256": cand["package_sha256"],
                "request_id": "3" * 32,
                "expected_revision": 2,
            },
        )
        wc_before_upgrades = deepcopy(saved_v1["working_copy"])
        self.assertIn("Custom smoky brass intro; 140 BPM, 4/4", wc_before_upgrades["style"])
        self.assertIn("Alice v1 custom Southern pocket drawl", wc_before_upgrades["lyrics"])
        self.assertEqual(wc_before_upgrades["arrangement_note"], arr_note)

        # Bob creates an instrumental breakdown project on v1.
        bob_song = cw.create_song(bob, "4" * 32, "Bob Heavy Riff", "30s djent breakdown", mode="instrumental")["run_id"]

        # 2. Upgrade server to Release v2 (adds shared-atlanta-trap-regional-vocal-direction).
        cw_v2 = CustomerWorkspaces(db_path, self.owner_hash, shared_release=rel_v2)
        cw_v2.initialize()
        ensured = cw_v2.ensure_workspace(alice)
        self.assertFalse(ensured["created"])
        self.assertTrue(ensured["upgraded"])
        self.assertEqual(ensured["release_version"], 2)
        # Second ensure_workspace is an idempotent no-op.
        self.assertFalse(cw_v2.ensure_workspace(alice)["upgraded"])

        # Alice's song and v1 vocal package are 100% intact after v1 -> v2 upgrade!
        alice_run_v2 = cw_v2.get_customer_run(alice, alice_song)
        self.assertEqual(alice_run_v2["working_copy"], wc_before_upgrades)
        self.assertTrue(alice_run_v2["current"])

        # 3. Attempt REJECTED updates (invalid catalog entry, private record, conflicting revision) -> must fail closed!
        bad_private_rel = deepcopy(rel_v2)
        bad_private_rel.pop("release_sha256", None)
        bad_private_rel["release_version"] = 99
        bad_private_rel["records"][1]["record"]["visibility"] = "local"
        with self.assertRaises(SharedKnowledgeUpdateError):
            cw_v2.apply_shared_update(alice, bad_private_rel)

        bad_catalog_rel = deepcopy(rel_v2)
        bad_catalog_rel.pop("release_sha256", None)
        bad_catalog_rel["release_version"] = 99
        bad_catalog_rel["preset_catalog"].pop("catalog_sha256", None)
        bad_catalog_rel["preset_catalog"]["catalog_version"] = 99
        bad_catalog_rel["preset_catalog"]["presets"][0]["audio_proven"] = True
        with self.assertRaises(SharedKnowledgeUpdateError):
            cw_v2.apply_shared_update(alice, bad_catalog_rel)

        # Conflicting content at existing rev 1 is rejected without touching Alice's stored snapshot.
        conflict_rel = deepcopy(rel_v2)
        conflict_rel.pop("release_sha256", None)
        conflict_rel["release_version"] = 3
        for item in conflict_rel["records"]:
            if item["record"]["id"] == ATLANTA_SHARED_METHOD_ID:
                item["record"]["content"] += " Mutated rev 1 without incrementing target_revision."
        conflict_rel = validate_shared_release(conflict_rel)
        with self.assertRaises(ConflictingSharedUpdateError):
            cw_v2.apply_shared_update(alice, conflict_rel)

        # Verify complete recovery after all 3 rejected updates: Alice's song & vocal state are untouched!
        st_recovered = cw_v2.vocal_state(alice, alice_song)
        self.assertEqual(st_recovered["draft_status"], "suno_ready")
        self.assertEqual(st_recovered["saved_package"]["preset"]["version"], 1)
        self.assertEqual(st_recovered["preset_catalog_version"], 1)

        # 4. Apply valid Release v3 (GUIDANCE pin rev 2 + Atlanta Pocket preset v2).
        up3 = cw_v2.apply_shared_update(alice, rel_v3)
        self.assertEqual(up3["status"], "updated")
        self.assertEqual(up3["release_version"], 3)
        self.assertEqual(up3["preset_catalog_version"], 2)
        self.assertEqual(up3["songs_preserved"], 1)
        self.assertEqual(cw_v2.apply_shared_update(alice, rel_v3)["status"], "already_current")

        # Stale downgrade back to v2 or v1 is rejected!
        with self.assertRaises(StaleSharedUpdateError):
            cw_v2.apply_shared_update(alice, rel_v2)
        with self.assertRaises(StaleSharedUpdateError):
            cw_v2.apply_shared_update(alice, rel_v1)

        # Alice's project STILL retains her exact saved v1 settings & lyrics even though catalog is now at v2!
        st_v3 = cw_v2.vocal_state(alice, alice_song)
        self.assertEqual(st_v3["preset_catalog_version"], 2)
        cat_pocket_v2 = next(p for p in st_v3["creative_presets"] if p["id"] == "atlanta-pocket-trap")
        self.assertEqual(cat_pocket_v2["version"], 2)
        self.assertEqual(st_v3["saved_package"]["preset"]["version"], 1)
        self.assertEqual(st_v3["saved_package"]["voices"][0]["delivery_cue"], "Alice v1 custom Southern pocket drawl")
        self.assertEqual(
            extract_performed_lyrics(cw_v2.get_customer_run(alice, alice_song)["working_copy"]["lyrics"]),
            extract_performed_lyrics(SAMPLE_LYRICS),
        )

        # Because a GUIDANCE pin advanced in v3, Alice can adopt v3 methods in-place while retaining History!
        self.assertFalse(st_v3["methods_current"])
        refreshed = cw_v2.dispatch_vocal(
            alice,
            {
                "action": "refresh",
                "run_id": alice_song,
                "expected_knowledge_sha256": st_v3["knowledge_sha256"],
            },
        )
        self.assertTrue(refreshed["methods_current"])
        self.assertEqual(cw_v2.get_customer_run(alice, alice_song)["working_copy"], wc_before_upgrades)

        # Bob's workspace upgrades cleanly too without touching Bob's song or leaking Alice's song.
        self.assertEqual(cw_v2.ensure_workspace(bob)["release_version"], 3)
        self.assertEqual([r["run_id"] for r in cw_v2.list_runs(bob)], [bob_song])

        # Invalid startup seed fails closed on initialize().
        with self.assertRaises(CustomerSeedUnavailableError):
            CustomerWorkspaces(
                Path(self.tmp.name) / "bad_init.sqlite3",
                self.owner_hash,
                shared_release={"schema": SHARED_RELEASE_SCHEMA, "release_version": 1},
            ).initialize()


DSN = os.getenv("SWE_CREDIT_TEST_DSN", "")


@unittest.skipUnless(DSN, "Disposable PostgreSQL required")
class PostgresSharedKnowledgeUpdatesTests(unittest.TestCase):
    def test_postgres_shared_update_and_rejected_rollback(self):
        owner_hash = hashlib.sha256(b"google-oauth2|pg-update-owner").hexdigest()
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
        now_ts = int(time.time())
        tok = jwt.encode(
            {
                "sub": "google-oauth2|pg-upgrade-customer",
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
        principal = verifier.verify(tok)

        accounts = CustomerAccounts(DSN, owner_hash)
        accounts.initialize()
        rel1 = build_shared_release_v1()
        rel2 = build_current_shared_release()

        cw1 = CustomerWorkspaces(DSN, owner_hash, accounts=accounts, shared_release=rel1)
        cw1.initialize()
        rid = cw1.create_song(principal, "a" * 32, "PG Upgrade Song", "Southern groove")["run_id"]
        cw1.save_working_copy(
            principal,
            rid,
            request_id="b" * 32,
            expected_revision=1,
            title="PG Upgrade Song",
            lyrics=SAMPLE_LYRICS,
            style="Dark trap; 140 BPM, 4/4",
            exclude="",
            reference_notes="",
        )

        # Upgrade to v2 on PG, verify song preserved, then verify stale v1 rejection leaves PG state intact.
        res = cw1.apply_shared_update(principal, rel2)
        self.assertEqual(res["status"], "updated")
        self.assertEqual(res["songs_preserved"], 1)
        with self.assertRaises(StaleSharedUpdateError):
            cw1.apply_shared_update(principal, rel1)
        self.assertEqual(cw1.get_customer_run(principal, rid)["working_copy"]["lyrics"], SAMPLE_LYRICS)


if __name__ == "__main__":
    unittest.main()
