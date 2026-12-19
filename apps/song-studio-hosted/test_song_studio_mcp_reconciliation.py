"""End-to-end native MCP JSON-RPC & hosted Workspace reconciliation tests for SWE-152.

Verifies that all SWE-152 method-enforcement parameters (`applied_techniques`,
`technique_overrides`, `reference_receipt`, `reference_skip_reason`), non-destructive
lyric/lexicon assistance (`assist_song_lyrics`), non-reconstructive reference
profiling (`extract_structural_reference_profile`), and candidate evaluation
(`evaluate_song_candidate` via `Workspace.READS`) are exposed, OAuth-protected, and
functional through the actual hosted `/mcp` protocol surface.
"""
import contextlib
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from starlette.testclient import TestClient

import music_kb
from song_studio import GUIDANCE
from song_studio_host import OwnerVerifier, Settings, create_app
from song_studio_host_store import Workspace, export_workspace, materialize
import song_studio_lyric_reference as lyric_ref
from song_studio_workflow import TOPICS


class MemoryHostedWorkspace(Workspace):
    """In-memory Workspace subclass exercising the exact `Workspace.call` -> `materialize`
    -> `Studio` -> `export_workspace` hosted persistence path.
    """

    def __init__(self):
        self.owner = hashlib.sha256(b"fixture-owner").hexdigest()
        self.dsn = "postgresql://fixture"
        empty = {
            "format": "triple7-workspace/2",
            "records": [],
            "inbox": {},
            "documents": {},
            "songs": {"runs": [], "candidates": [], "events": []},
            "journal": {},
        }
        with materialize(empty) as (root, store, studio):
            src = {
                "id": "src-reconcile-fixture",
                "type": "source",
                "title": "Synthetic source",
                "content": "Synthetic music source",
                "status": "reviewed",
                "evidence_type": "hypothesis",
                "source_ids": [],
                "tags": ["rap", "satire"],
                "platform": "suno",
                "model_version": "v6.1",
                "confidence_rationale": "Synthetic test",
                "visibility": "shared",
                "rights": "synthetic",
                "details": {"creator": "test", "locator": "fixture:1", "accessed_at": "2026-12-19"},
                "supersedes": [],
            }
            store.promote(store.propose(src, 0, "test", "seed")["proposal_id"], "reviewer", "ok")
            for idx, rid in enumerate(GUIDANCE):
                rec = {
                    "id": rid,
                    "type": "knowledge",
                    "title": f"Fixture {rid}",
                    "content": f"Guidance for {rid} ({idx}) covering rap cadence, prosody, satire, and field allocation.",
                    "status": "reviewed",
                    "evidence_type": "inference",
                    "source_ids": ["src-reconcile-fixture"],
                    "tags": ["rap", "prosody", "satire"],
                    "platform": "suno",
                    "model_version": "v6.1",
                    "confidence_rationale": "Synthetic test",
                    "visibility": "shared",
                    "rights": "synthetic",
                    "details": {
                        "creative_retrieval": True,
                        "domain": "creative_playbook",
                        "playbook_card": {
                            "pack_id": "pack-1-lyric-craft",
                            "stages": ["develop", "compose", "style", "package", "critique", "revise"],
                            "task_modes": [
                                "field-allocation",
                                "descriptor-engineering",
                                "genre-routing",
                                "prosody-check",
                                "satire-subtext",
                                "genre-blueprint",
                                "reference-decomposition",
                                "vocal-persona",
                                "cue-density",
                            ],
                            "genres": ["all-lyric-genres", "all-vocal-genres", "rap"],
                            "applicable_models": ["model-independent", "suno-v6-family"],
                            "acceptance_test": "Verify applied method.",
                            "evidence_status": "reviewed",
                            "activation_condition": "Always active in fixture.",
                        },
                    },
                    "supersedes": [],
                }
                store.promote(store.propose(rec, 0, "test", "seed")["proposal_id"], "reviewer", "ok")
            self.bundle = export_workspace(root, studio.db)

    @contextlib.contextmanager
    def transaction(self):
        yield None

    def _load(self, _c):
        return copy.deepcopy(self.bundle)

    def _save(self, _c, b):
        self.bundle = copy.deepcopy(b)


class MCPReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.ws = MemoryHostedWorkspace()
        self.settings = Settings(
            "https://auth.example.net",
            "https://studio.example.net",
            self.ws.owner,
            self.ws.dsn,
            "fixture",
        )
        self.verifier = OwnerVerifier(
            self.settings,
            SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=self.key.public_key())),
        )
        self.client = TestClient(create_app(self.settings, self.ws, self.verifier), base_url=self.settings.origin)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def _headers(self, sub="fixture-owner"):
        h = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-03-26"}
        if sub is not None:
            now = int(time.time())
            tok = jwt.encode(
                {
                    "sub": sub,
                    "iss": self.settings.issuer,
                    "aud": self.settings.resource,
                    "iat": now - 1,
                    "exp": now + 120,
                    "scope": "song:studio",
                    "azp": "fixture",
                },
                self.key,
                algorithm="RS256",
                headers={"kid": "fixture"},
            )
            h["Authorization"] = "Bearer " + tok
        return h

    def _rpc_raw(self, method, params, sub="fixture-owner"):
        return self.client.post(
            "/mcp",
            headers=self._headers(sub),
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )

    def _call_tool(self, name, arguments=None, expect_error=False):
        resp = self._rpc_raw("tools/call", {"name": name, "arguments": arguments or {}})
        self.assertEqual(resp.status_code, 200, resp.text)
        res = resp.json()["result"]
        if expect_error:
            self.assertTrue(res.get("isError"), res)
            return res
        self.assertFalse(res.get("isError"), res)
        sc = res.get("structuredContent")
        if sc is not None:
            return sc.get("result", sc)
        return json.loads(next(c["text"] for c in res["content"] if c["type"] == "text"))

    def test_mcp_schema_advertises_swe152_fields_and_enforces_oauth_on_new_tools(self):
        tools_resp = self._rpc_raw("tools/list", {}, sub=None)
        self.assertEqual(tools_resp.status_code, 200, tools_resp.text)
        by_name = {t["name"]: t for t in tools_resp.json()["result"]["tools"]}

        for submit_tool_name in ("submit_song_candidate", "submit_vocal_direction"):
            props = by_name[submit_tool_name]["inputSchema"]["properties"]
            for field in ("applied_techniques", "technique_overrides", "reference_receipt", "reference_skip_reason"):
                self.assertIn(field, props, f"{submit_tool_name} missing {field}")

        for ro_tool in ("evaluate_song_candidate", "assist_song_lyrics", "extract_structural_reference_profile"):
            self.assertIn(ro_tool, by_name)
            self.assertTrue(by_name[ro_tool]["annotations"]["readOnlyHint"])
            for unauth in (None, "other-user"):
                r = self._rpc_raw("tools/call", {"name": ro_tool, "arguments": {}}, sub=unauth)
                self.assertEqual(r.status_code, 401, f"{ro_tool} failed auth check for {unauth}")

    def test_complete_native_mcp_workflow_forwards_method_declarations_and_reference_receipts(self):
        # 1. Non-reconstructive reference profile & receipt via MCP (zero raw lyric words leaked)
        ref_out = self._call_tool(
            "extract_structural_reference_profile",
            {
                "reference_lyrics": "[Verse 1]\nVelvet lanterns flicker down the alley\nSilent footsteps echo by the pier",
                "target_genre": "hip_hop",
                "description": "Tight two-line setup and dry punch cadence",
            },
        )
        self.assertEqual(ref_out["status"], "analyzed_non_reconstructive")
        self.assertFalse(ref_out["raw_lyrics_stored"])
        self.assertNotIn("lanterns", json.dumps(ref_out).casefold())
        ref_receipt = ref_out["reference_receipt"]
        self.assertEqual(len(ref_receipt["receipt_sha256"]), 64)

        # 2. Non-destructive lyric & musical-lexicon assistance via MCP (including Spanish 'feria' 2-syl override)
        assist_out = self._call_tool(
            "assist_song_lyrics",
            {
                "lyrics": "[Verse 1]\nContando la feria en el jale\nFirmando el recibo sin hablar",
                "line": "Contando la feria en el jale",
                "genre": "corridos_tumbados",
                "language": "es-mx",
            },
        )
        self.assertTrue(assist_out["lyrics_preserved_unchanged"])
        word_counts = {w["word"]: w["counts"] for w in assist_out["line"]["words"]}
        self.assertEqual(word_counts["feria"], [2])
        self.assertIn("contextual_assistance", assist_out["line"])

        # 3. Full managed MCP run exercising reference-directed brief + applied_techniques + reference_receipt
        status = self._call_tool("studio_status")
        self.assertFalse(status["local"])
        self.assertEqual(len(status["knowledge"]), 23)

        started = self._call_tool(
            "start_song",
            {
                "brief": "Reference-informed sarcastic battle rap exposing hypocrisy through concrete actions with humor",
                "mode": "compose",
            },
        )
        rid = started["run_id"]
        self._call_tool(
            "record_song_stage",
            {
                "run_id": rid,
                "stage": "intent",
                "payload": {
                    "objective": "Expose fake tough-talk hypocrisy through concrete action",
                    "audience": "Competitive rap fans",
                    "emotional_posture": "Dry composed humor and competitive disdain",
                    "keep": ["Concrete behavioral contrast"],
                    "avoid": ["Didactic moralizing"],
                    "assumptions": ["96 BPM dry pocket"],
                },
            },
        )
        self._call_tool(
            "record_song_stage",
            {
                "run_id": rid,
                "stage": "concept",
                "payload": {
                    "premise": "Opponent schedules his street beef around his friend's retail shift",
                    "narrator": "Next-door observer in the driveway",
                    "belief": "Real presence needs no chaperone",
                    "evidence": ["Checked Brian's closing shift before acting tough"],
                    "contradiction": "'On sight' claim vs Friday calendar check",
                    "stakes": "Public competitive credibility",
                    "turn": "Quiet driveway reveal",
                    "subtext": "Listener sees cowardice without a sermon",
                    "resolution": "Clipped final undercut",
                },
            },
        )
        self._call_tool(
            "record_song_stage",
            {
                "run_id": rid,
                "stage": "identity",
                "payload": {
                    "voice": "Dry conversational baritone MC",
                    "diction": "Plainspoken street-level detail",
                    "perspective": "Second-person direct address",
                    "time": "Immediate present",
                    "imagery": "Driveway, shift schedule, parking lot",
                    "rhythm": "96 BPM pocket with short landing lines",
                    "influences": [],
                },
            },
        )
        plan_res = self._call_tool(
            "record_song_stage",
            {
                "run_id": rid,
                "stage": "plan",
                "payload": {
                    "sections": [{"label": "Verse 1", "purpose": "Setup and undercut", "energy": "Controlled", "delivery": "Dry pocket rap"}],
                    "hook_strategy": "No sung hook; closing punch",
                    "rhyme_strategy": "Conversational internal and end rhyme",
                    "performance": "Upfront dry single MC",
                    "contrast": "Quoted dialogue into blunt 4-word landing",
                    "branches": [{"name": "driveway-receipt", "direction": "Shift-check behavioral undercut"}],
                    "single_branch_reason": "End-to-end native MCP verification",
                },
            },
        )
        retrieved_card_id = plan_res["background_methods"]["records"][0]["id"]

        lyrics = (
            "[Verse 1]\n"
            "You yelled out 'On sight' while checking your phone in the lot\n"
            "Asked your co-worker what time he clocks out of the spot\n"
            "Pushed the beef til Friday.\n"
        )
        sub = self._call_tool(
            "submit_song_candidate",
            {
                "run_id": rid,
                "title": "Friday Shift",
                "lyrics": lyrics,
                "genre": "90s East Coast competitive hip-hop",
                "pulse": "96 BPM, 4/4, dry boom-bap snare pocket",
                "players": "Muted upright bass locked to kick, sparse dusty sample chop",
                "performance": "Upfront dry baritone rap, composed conversational timing",
                "arc": "Measured setup dropping instruments on final three-word punch",
                "mix": "Dead-dry center vocal, crisp drum transients, tight sub",
                "exclude": "sung pop chorus, heavy vocal reverb",
                "model": "v6.1",
                "applied_techniques": [
                    "tech-rhetoric-mirrored-hypocrisy-satire",
                    "tech-rhetoric-punchline-polysemy-callback",
                ],
                "technique_overrides": ["single_verse_battle_round"],
                "reference_receipt": ref_receipt,
            },
        )
        cid = sub["candidate_id"]
        ph = sub["package_sha256"]
        self.assertTrue(sub["validation"]["pass"])
        self.assertEqual(
            sub["draft"]["method_declarations"]["applied_techniques"],
            ["tech-rhetoric-mirrored-hypocrisy-satire", "tech-rhetoric-punchline-polysemy-callback"],
        )
        self.assertEqual(sub["draft"]["method_declarations"]["technique_overrides"], ["single_verse_battle_round"])
        self.assertEqual(
            sub["method_enforcement"]["founder_method_results"]["method-10-reference-informed-zero-copy"]["status"],
            "satisfied",
        )
        self.assertIn(
            "tech-rhetoric-mirrored-hypocrisy-satire",
            sub["method_enforcement"]["retrieved_vs_applied_audit"]["deterministically_corroborated_technique_ids"],
        )

        # 4. Complete reviews, evaluate_song_candidate over Workspace, package, select, handoff, feedback
        for dim, topics in TOPICS.items():
            ctx = self._call_tool("get_song_critique_context", {"run_id": rid, "candidate_id": cid, "dimension": dim})
            self.assertIn("method_enforcement", ctx)
            act = (
                f"Knowledge {retrieved_card_id}: keep vocal dry and separate from sparse drum pocket"
                if dim == "cross_field"
                else "Retain behavioral contrast and dry cadence"
            )
            self._call_tool(
                "record_song_review",
                {
                    "run_id": rid,
                    "candidate_id": cid,
                    "package_sha256": ph,
                    "dimension": dim,
                    "findings": [{"topic": t, "quote": "Pushed the beef til Friday.", "observation": "Anchored quote", "action": act} for t in topics],
                    "recommendation": "retain",
                    "reviewer": "mcp-reconciliation-test",
                    "model": "no-model",
                },
            )

        eval_mid = self._call_tool("evaluate_song_candidate", {"run_id": rid, "candidate_id": cid})
        self.assertTrue(eval_mid["validation_layers"]["model_critique"]["all_recorded_reviews_retain"])
        self.assertEqual(eval_mid["validation_layers"]["listening_evidence"]["status"], "untested_no_audio")

        pkg = self._call_tool("get_song_package", {"run_id": rid, "candidate_id": cid})
        self.assertEqual(pkg["status"], "validated_draft")
        sel = self._call_tool(
            "record_creator_selection",
            {"run_id": rid, "candidate_id": cid, "package_sha256": ph, "confirmation": "I approve this exact package"},
        )
        self.assertEqual(sel["status"], "creator_selection_declared")
        handoff = self._call_tool("prepare_suno_handoff", {"run_id": rid, "candidate_id": cid, "package_sha256": ph})
        self.assertEqual(handoff["status"], "prepared_not_sent")

        self._call_tool(
            "record_song_feedback",
            {
                "run_id": rid,
                "candidate_id": cid,
                "package_sha256": ph,
                "payload": {"liked": ["Pushed the beef til Friday."], "change": [], "keep": ["Pushed the beef til Friday."], "notes": "Auditioned"},
                "outcome": {"status": "creator_reported", "description": "Clean dry pocket on take 1", "reference": "audition-01"},
            },
        )
        eval_after = self._call_tool("evaluate_song_candidate", {"run_id": rid, "candidate_id": cid})
        self.assertEqual(eval_after["validation_layers"]["listening_evidence"]["status"], "creator_reported")
        self.assertFalse(eval_after["validation_layers"]["listening_evidence"]["better_audio_claimed"])

        # 5. Also verify analyze_lrclib_reference includes reference_receipt & submit_vocal_direction forwards method declarations
        fake_lrc = {
            "id": 42,
            "trackName": "Synthetic Reference",
            "artistName": "Synthetic Artist",
            "plainLyrics": "Concrete footsteps on the stairs\nLocked the ledger in the drawer\n",
            "syncedLyrics": "[00:01.00]Concrete footsteps on the stairs\n[00:03.50]Locked the ledger in the drawer",
        }
        with patch.object(lyric_ref, "_get", return_value=(fake_lrc, None)):
            lrclib_res = self._call_tool(
                "analyze_lrclib_reference",
                {"record_id": 42, "expected_artist": "Synthetic Artist", "expected_title": "Synthetic Reference"},
            )
        self.assertEqual(lrclib_res["status"], "ok")
        self.assertIn("reference_receipt", lrclib_res)
        self.assertNotIn("footsteps", json.dumps(lrclib_res).casefold())

        vocal_sub = self._call_tool(
            "submit_vocal_direction",
            {
                "run_id": rid,
                "title": "Friday Shift (Atlanta Preset)",
                "lyrics": lyrics,
                "preset_id": "atlanta-pocket-trap",
                "parent_candidate_id": cid,
                "revision_note": "Test Atlanta preset vocal direction with method declarations",
                "applied_techniques": ["tech-rhetoric-mirrored-hypocrisy-satire"],
                "reference_receipt": lrclib_res,
            },
        )
        self.assertTrue(vocal_sub["validation"]["pass"])
        self.assertEqual(
            vocal_sub["draft"]["method_declarations"]["applied_techniques"],
            ["tech-rhetoric-mirrored-hypocrisy-satire"],
        )
        self.assertEqual(
            vocal_sub["method_enforcement"]["founder_method_results"]["method-10-reference-informed-zero-copy"]["status"],
            "satisfied",
        )

    def test_music_kb_ignores_non_ledger_experiment_pilots_but_catches_canonical_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = music_kb.Store(Path(tmp) / "kb")
            # Non-ledger pilot workspace under experiments/ with zero 8-digit revision files must not crash Store
            pilot_dir = store.root / "experiments" / "pilot-workspace-20261219"
            pilot_dir.mkdir(parents=True)
            (pilot_dir / "preflight-scan.json").write_text('{"files": 200}', encoding="utf-8")
            self.assertEqual(store.state()["records"], 0)

            # Canonical experiment directory WITH 00000001.json MUST still fail closed if a stray .json is injected!
            exp_rec = {
                "id": "exp-canonical-001",
                "type": "experiment",
                "title": "Canonical experiment",
                "content": "Controlled protocol",
                "status": "reviewed",
                "evidence_type": "hypothesis",
                "source_ids": [],
                "tags": ["rap"],
                "platform": "suno",
                "model_version": "v6.1",
                "confidence_rationale": "Test",
                "visibility": "local",
                "rights": "synthetic",
                "details": {
                    "hypothesis": "h",
                    "controls": "c",
                    "prompt": "p",
                    "settings": {},
                    "repetitions": 1,
                    "rubric": "r",
                    "observations": "o",
                    "limitations": "l",
                },
                "supersedes": [],
            }
            pid = store.propose(exp_rec, 0, "tester", "seed")["proposal_id"]
            store.promote(pid, "reviewer", "ok")
            self.assertEqual(store.state()["records"], 1)

            (store.root / "experiments" / "exp-canonical-001" / "rogue.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid revision path"):
                store.state()


if __name__ == "__main__":
    unittest.main(verbosity=2)
