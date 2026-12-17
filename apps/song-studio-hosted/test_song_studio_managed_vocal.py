"""End-to-end HTTP and native MCP tests for the managed Vocal & Duet Director workflow."""
import copy
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from song_studio import Studio
from song_studio_background import retrieve
from song_studio_host import OwnerVerifier, Settings, create_app
from song_studio_vocal_director import CAST_TYPES, DEFAULT_CASTS, extract_performed_lyrics
from test_song_studio_background import Records


CUED_LYRICS = """[Verse 1]
First line under sodium streetlamps
[Beat: Double kick enters]
Second line cutting through static
[Tempo: Half-time drop]
Third line with (HEY!) and RUUUUN!

[Instrumental Break]
[Guitar: Low syncopated palm-muted riff]
[Transition: Reverse cymbal swell]

[Chorus]
We hold the wire when the sky goes dark (HOLD IT!)
We keep the signal burning after midnight

[Verse 2]
 Concrete echoes down the stairwell
Footsteps racing past the freight door
No turning back before daybreak
Every breath locked to the kick drum

[Outro]
Last flare fading over rusted tracks
[Beat: Final synchronized band hit]
[End]"""


class ManagedVocalHTTPAndMCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "songs.sqlite3"
        self.store = Records()
        self.pins = [{"id": "core", "revision": 1, "sha256": "a" * 64}]
        self.studio = Studio(
            self.db,
            lambda: list(self.pins),
            lambda q, s: retrieve(self.store, q, s),
        )
        self.settings = Settings(
            "https://auth.example.net",
            "https://studio.example.net",
            hashlib.sha256(b"owner").hexdigest(),
            "postgresql://fixture",
            "fixture",
        )
        self.verifier = OwnerVerifier(
            self.settings,
            SimpleNamespace(
                get_signing_key_from_jwt=lambda t: SimpleNamespace(key=self.key.public_key())
            ),
        )
        self.client = TestClient(
            create_app(self.settings, self.studio, self.verifier),
            base_url=self.settings.origin,
        )
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def _auth_headers(self, sub="owner"):
        if sub is None:
            return {}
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
        return {"Authorization": "Bearer " + tok}

    def _mcp_headers(self, sub="owner"):
        h = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-03-26",
        }
        h.update(self._auth_headers(sub))
        return h

    def _create_compose_song(
        self,
        *,
        req_byte="a",
        title="Signal After Midnight",
        lyrics=CUED_LYRICS,
        style="Melodic post-hardcore; 144 BPM, 4/4; drop-tuned guitars, tight bass",
        exclude="kazoo",
        reference_notes="Keep crisp snare transient and dry verse intimacy.",
        arrangement_note="Arrangement plan: 144 BPM, 4/4, target 2:30, lyric sections, Verse 1 8 bars > Chorus 8 bars > Verse 2 8 bars > Outro 4 bars",
    ):
        r = self.client.post(
            "/api/songs/create",
            headers=self._auth_headers(),
            json={"request_id": req_byte * 32, "title": title, "brief": "High-contrast vocal story"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        rid = r.json()["run_id"]
        save = self.client.post(
            "/api/songs/save",
            headers=self._auth_headers(),
            json={
                "run_id": rid,
                "request_id": ("1" if req_byte != "1" else "2") * 32,
                "expected_revision": 1,
                "title": title,
                "lyrics": lyrics,
                "style": style,
                "exclude": exclude,
                "reference_notes": reference_notes,
                "source_candidate_id": None,
                "arrangement_note": arrangement_note,
            },
        )
        self.assertEqual(save.status_code, 200, save.text)
        return rid, save.json()

    def test_unauthorized_access_rejected_across_vocal_http_and_mcp(self):
        for sub in (None, "intruder"):
            self.assertEqual(
                self.client.get(
                    "/api/songs/vocal?run_id=" + "a" * 32,
                    headers=self._auth_headers(sub),
                ).status_code,
                401,
            )
            self.assertEqual(
                self.client.post(
                    "/api/songs/vocal",
                    headers=self._auth_headers(sub),
                    json={"action": "refresh", "run_id": "a" * 32, "expected_knowledge_sha256": "b" * 64},
                ).status_code,
                401,
            )
            self.assertEqual(
                self.client.post(
                    "/mcp",
                    headers=self._mcp_headers(sub),
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {
                            "name": "build_vocal_direction",
                            "arguments": {"title": "Test", "lyrics": CUED_LYRICS},
                        },
                    },
                ).status_code,
                401,
            )

    def test_all_six_cast_configurations_cue_preservation_style_and_arrangement_retention(self):
        rid, initial_saved = self._create_compose_song()
        source_extracted = extract_performed_lyrics(CUED_LYRICS)

        st0 = self.client.get(f"/api/songs/vocal?run_id={rid}", headers=self._auth_headers())
        self.assertEqual(st0.status_code, 200, st0.text)
        state0 = st0.json()
        self.assertEqual(state0["mode"], "compose")
        self.assertTrue(state0["has_lyrics"])
        self.assertEqual([s["label"] for s in state0["parsed_sections"]], ["Verse 1", "Instrumental Break", "Chorus", "Verse 2", "Outro"])

        # Preview + build + review + approve + save across all 6 vocal configurations
        expected_rev = initial_saved["revision"]
        for idx, cast_type in enumerate(CAST_TYPES, 1):
            is_solo = cast_type == "solo"
            voices = copy.deepcopy(DEFAULT_CASTS[cast_type])
            if is_solo:
                voices[0]["gender_hint"] = "female"
                assignments = [{"section": "Verse 1", "pattern": "solo_lead", "primary_voice": "lead"}]
            else:
                patterns_cycle = ["section_handoff", "line_by_line_exchange", "call_and_response", "unison", "harmony"]
                chosen_pattern = patterns_cycle[(idx - 1) % len(patterns_cycle)]
                assignments = [
                    {"section": "Verse 1", "pattern": "section_handoff", "primary_voice": "voice_1"},
                    {
                        "section": "Chorus",
                        "pattern": chosen_pattern,
                        "primary_voice": "voice_1",
                        "secondary_voice": "voice_2",
                        **({"turn_lines": 2} if chosen_pattern == "line_by_line_exchange" else {}),
                    },
                    {"section": "Verse 2", "pattern": "section_handoff", "primary_voice": "voice_2"},
                ]
            single_mode = cast_type == "clean_harsh_contrast"

            prev = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "preview",
                    "run_id": rid,
                    "title": "Signal After Midnight",
                    "lyrics": self.studio.get_run(rid)["working_copy"]["lyrics"],
                    "cast_type": cast_type,
                    "voices": voices,
                    "section_assignments": assignments,
                    "existing_style": self.studio.get_run(rid)["working_copy"]["style"],
                    "exclude": "kazoo",
                    "model": "v6.1",
                    "single_singer_multi_mode": single_mode,
                },
            )
            self.assertEqual(prev.status_code, 200, (cast_type, prev.text))
            prev_lyrics = prev.json()["preview"]["fields"]["lyrics"]
            self.assertEqual(extract_performed_lyrics(prev_lyrics)["performed_lines"], source_extracted["performed_lines"])
            self.assertEqual(extract_performed_lyrics(prev_lyrics)["non_vocal_cues"], source_extracted["non_vocal_cues"])

            take_resp = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "take",
                    "run_id": rid,
                    "title": "Signal After Midnight",
                    "cast_type": cast_type,
                    "voices": voices,
                    "section_assignments": assignments,
                    "exclude": "kazoo",
                    "model": "v6.1",
                    "single_singer_multi_mode": single_mode,
                    "expected_revision": expected_rev,
                },
            )
            self.assertEqual(take_resp.status_code, 200, (cast_type, take_resp.text))
            take_state = take_resp.json()
            take = take_state["active_take"]
            self.assertEqual(take["stage"], "needs_review")
            self.assertTrue(all(take["checks"].values()), take["checks"])

            # Ensure zero internal research or raw schema identifiers leak in HTTP payload.
            raw_json = json.dumps(take_state)
            for forbidden in ("Knowledge ", "compiler_inputs", "background_methods", "ALTERNATIVE_COMPARISONS", "creator_selection_declared"):
                self.assertNotIn(forbidden, raw_json)

            # Cannot handoff before review and explicit creator approval.
            early_handoff = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": f"{idx:032x}",
                    "expected_revision": expected_rev,
                },
            )
            self.assertEqual(early_handoff.status_code, 409)

            rev_resp = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "review",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "decision": "keep",
                },
            )
            self.assertEqual(rev_resp.status_code, 200, rev_resp.text)
            self.assertEqual(rev_resp.json()["active_take"]["stage"], "ready_to_approve")

            app_resp = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "approve",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "approved": True,
                },
            )
            self.assertEqual(app_resp.status_code, 200, app_resp.text)
            self.assertEqual(app_resp.json()["active_take"]["stage"], "approved_unsaved")

            req_id = f"{idx + 100:032x}"
            ho_resp = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": req_id,
                    "expected_revision": expected_rev,
                },
            )
            self.assertEqual(ho_resp.status_code, 200, ho_resp.text)
            ho_data = ho_resp.json()
            self.assertEqual(ho_data["state"]["active_take"]["stage"], "suno_ready")
            self.assertEqual(ho_data["state"]["active_take"]["handoff_status"], "prepared_not_sent")

            # Idempotent replay of exact same handoff request_id succeeds cleanly.
            replay = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": req_id,
                    "expected_revision": expected_rev,
                },
            )
            self.assertEqual(replay.status_code, 200, replay.text)
            self.assertEqual(replay.json()["working_copy"]["revision"], expected_rev + 1)
            expected_rev += 1

            wc = ho_data["working_copy"]
            # Unrelated style, arrangement_note, and reference_notes MUST remain intact across all 6 saves!
            self.assertIn("Melodic post-hardcore", wc["style"])
            self.assertIn("144 BPM, 4/4", wc["style"])
            self.assertIn("drop-tuned guitars, tight bass", wc["style"])
            self.assertEqual(wc["arrangement_note"], initial_saved["arrangement_note"])
            self.assertEqual(wc["reference_notes"], initial_saved["reference_notes"])
            self.assertIn("kazoo", wc["exclude"])

            # Mid-section [Beat: Double kick enters] MUST still sit strictly between First line and Second line!
            lines = [ln.strip() for ln in wc["lyrics"].splitlines() if ln.strip()]
            i_first = lines.index("First line under sodium streetlamps")
            i_beat = lines.index("[Beat: Double kick enters]")
            i_second = lines.index("Second line cutting through static")
            self.assertLess(i_first, i_beat)
            self.assertLess(i_beat, i_second)
            self.assertEqual(lines[-1], "[End]")

        # Verify full version history preserved (initial creation + manual save + 6 vocal versions = 8 saved revisions).
        full_run = self.studio.get_run(rid)
        saved_events = [e for e in full_run["events"] if e["kind"] == "working_copy_saved"]
        self.assertEqual(len(saved_events), 8)
        self.assertEqual(len(full_run["candidates"]), 6)

    def test_stale_revision_edited_lyrics_and_invalid_inputs_rejected_safely(self):
        rid, saved = self._create_compose_song(req_byte="b")

        # 1. Anonymous Vocal A / B rejected with friendly 400 error.
        bad_voices = copy.deepcopy(DEFAULT_CASTS["two_male_voices"])
        bad_voices[0]["anchor"] = "Vocal A"
        r_ab = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": rid,
                "title": "Signal",
                "cast_type": "two_male_voices",
                "voices": bad_voices,
                "section_assignments": None,
                "exclude": "",
                "model": "v6.1",
                "single_singer_multi_mode": False,
                "expected_revision": saved["revision"],
            },
        )
        self.assertEqual(r_ab.status_code, 400)
        self.assertIn("Vocal A / Vocal B", r_ab.json()["error"])

        # 2. Global Exclude muting male vocals on male/female duet rejected with 400.
        r_ex = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": rid,
                "title": "Signal",
                "cast_type": "male_female_duet",
                "voices": None,
                "section_assignments": None,
                "exclude": "male vocals",
                "model": "v6.1",
                "single_singer_multi_mode": False,
                "expected_revision": saved["revision"],
            },
        )
        self.assertEqual(r_ex.status_code, 400)

        # 3. Stale expected_revision rejected with 409.
        r_stale_rev = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": rid,
                "title": "Signal",
                "cast_type": "male_female_duet",
                "voices": None,
                "section_assignments": None,
                "exclude": "",
                "model": "v6.1",
                "single_singer_multi_mode": False,
                "expected_revision": saved["revision"] - 1,
            },
        )
        self.assertEqual(r_stale_rev.status_code, 409)

        # 4. Build, review, and approve a valid take, then edit the song draft BEFORE saving handoff -> take becomes stale (409)!
        take = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": rid,
                "title": "Signal",
                "cast_type": "male_female_duet",
                "voices": None,
                "section_assignments": None,
                "exclude": "",
                "model": "v6.1",
                "single_singer_multi_mode": False,
                "expected_revision": saved["revision"],
            },
        ).json()["active_take"]
        self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "review",
                "run_id": rid,
                "candidate_id": take["candidate_id"],
                "package_sha256": take["package_sha256"],
                "decision": "keep",
            },
        )
        self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "approve",
                "run_id": rid,
                "candidate_id": take["candidate_id"],
                "package_sha256": take["package_sha256"],
                "approved": True,
            },
        )
        # Concurrent manual lyric edit bumps revision from 2 to 3.
        manual_save = self.client.post(
            "/api/songs/save",
            headers=self._auth_headers(),
            json={
                "run_id": rid,
                "request_id": "c" * 32,
                "expected_revision": saved["revision"],
                "title": "Signal",
                "lyrics": CUED_LYRICS + "\nAdded extra line after approval",
                "style": saved["style"],
                "exclude": saved["exclude"],
                "reference_notes": saved["reference_notes"],
                "source_candidate_id": None,
            },
        )
        self.assertEqual(manual_save.status_code, 200)
        new_rev = manual_save.json()["revision"]

        # Handoff with old revision -> 409; handoff even with updated revision -> 409 because lyrics changed!
        self.assertEqual(
            self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": "d" * 32,
                    "expected_revision": saved["revision"],
                },
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": "e" * 32,
                    "expected_revision": new_rev,
                },
            ).status_code,
            409,
        )
        st_after = self.client.get(f"/api/songs/vocal?run_id={rid}", headers=self._auth_headers()).json()
        self.assertEqual(st_after["active_take"]["stage"], "stale")

        # 5. Instrumental breakdown song rejects vocal director takes with 409 so instrumental cues stay untouched.
        inst = self.client.post(
            "/api/songs/create",
            headers=self._auth_headers(),
            json={"request_id": "f" * 32, "title": "Heavy Clip", "brief": "30s breakdown", "mode": "instrumental"},
        ).json()
        r_inst = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": inst["run_id"],
                "title": "Heavy Clip",
                "cast_type": "solo",
                "voices": None,
                "section_assignments": None,
                "exclude": "",
                "model": "v6.1",
                "single_singer_multi_mode": False,
                "expected_revision": 1,
            },
        )
        self.assertEqual(r_inst.status_code, 409)

    def test_native_mcp_vocal_tools_and_method_refresh(self):
        def rpc(method, params):
            r = self.client.post(
                "/mcp",
                headers=self._mcp_headers(),
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            )
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()["result"]

        tools = rpc("tools/list", {})["tools"]
        build_tool = next(t for t in tools if t["name"] == "build_vocal_direction")
        submit_tool = next(t for t in tools if t["name"] == "submit_vocal_direction")
        self.assertTrue(build_tool["annotations"]["readOnlyHint"])
        self.assertFalse(submit_tool["annotations"]["readOnlyHint"])

        res = rpc(
            "tools/call",
            {
                "name": "build_vocal_direction",
                "arguments": {
                    "title": "MCP Preview",
                    "lyrics": CUED_LYRICS,
                    "cast_type": "rap_sung_contrast",
                    "existing_style": "Alt hip-hop rock; 96 BPM, 4/4",
                },
            },
        )
        self.assertFalse(res.get("isError"), res)
        pkg = res["structuredContent"]["result"]
        self.assertIn("Alt hip-hop rock; 96 BPM, 4/4", pkg["fields"]["style"])

        # Same-song knowledge refresh when pins advance preserves history and marks old take stale.
        rid, saved = self._create_compose_song(req_byte="9")
        st = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={
                "action": "take",
                "run_id": rid,
                "title": "Signal",
                "cast_type": "two_female_voices",
                "voices": None,
                "section_assignments": None,
                "exclude": "",
                "model": "v6.1-wild",
                "single_singer_multi_mode": False,
                "expected_revision": saved["revision"],
            },
        ).json()
        old_sha = st["knowledge_sha256"]
        self.pins = [{"id": "core", "revision": 2, "sha256": "b" * 64}]
        st_outdated = self.client.get(f"/api/songs/vocal?run_id={rid}", headers=self._auth_headers()).json()
        self.assertFalse(st_outdated["methods_current"])

        refreshed = self.client.post(
            "/api/songs/vocal",
            headers=self._auth_headers(),
            json={"action": "refresh", "run_id": rid, "expected_knowledge_sha256": old_sha},
        )
        self.assertEqual(refreshed.status_code, 200, refreshed.text)
        self.assertTrue(refreshed.json()["methods_current"])
        self.assertEqual(refreshed.json()["active_take"]["stage"], "stale")

    def test_atlanta_presets_in_owner_vocal_director_and_mcp_preserve_lyrics_cues_and_style(self):
        rid, saved = self._create_compose_song(
            req_byte="7",
            title="Midnight Perimeter",
            style="Custom brass trap; 142 BPM, 4/4; warm analog bass",
            exclude="saxophone",
        )
        st = self.client.get(f"/api/songs/vocal?run_id={rid}", headers=self._auth_headers()).json()
        preset_ids = [p["id"] for p in st["creative_presets"]]
        self.assertIn("atlanta-pocket-trap", preset_ids)
        self.assertIn("atlanta-melodic-trap", preset_ids)

        expected_rev = saved["revision"]
        for idx, preset in enumerate(st["creative_presets"], 1):
            if preset["id"] not in ("atlanta-pocket-trap", "atlanta-melodic-trap"):
                continue
            edited_voices = copy.deepcopy(preset["voices"])
            edited_voices[0]["delivery_cue"] = f"Custom {preset['id']} drawl pocket"
            preset_sel = {
                "id": preset["id"],
                "version": preset["version"],
                "category": preset["category"],
                "label": preset["label"],
                "suggested_controls": preset["suggested_controls"],
            }
            # Preview with preserve_existing_style=True keeps user's Custom brass trap Style & mid-section cues.
            prev = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "preview",
                    "run_id": rid,
                    "title": "Midnight Perimeter",
                    "lyrics": CUED_LYRICS,
                    "cast_type": preset["cast_type"],
                    "voices": edited_voices,
                    "section_assignments": None,
                    "existing_style": saved["style"],
                    "exclude": "saxophone, " + preset["exclude"],
                    "model": "v6.1-wild",
                    "single_singer_multi_mode": False,
                    "musical_style": preset["music"],
                    "preserve_existing_style": True,
                    "preset_selection": preset_sel,
                },
            )
            self.assertEqual(prev.status_code, 200, prev.text)
            pdata = prev.json()["preview"]
            self.assertEqual(pdata["preset"]["id"], preset["id"])
            self.assertIn("Custom brass trap; 142 BPM, 4/4", pdata["fields"]["style"])
            self.assertIn("saxophone", pdata["fields"]["exclude"])
            self.assertEqual(
                extract_performed_lyrics(pdata["fields"]["lyrics"])["interleaved_stream"],
                extract_performed_lyrics(CUED_LYRICS)["interleaved_stream"],
            )

            take = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "take",
                    "run_id": rid,
                    "title": "Midnight Perimeter",
                    "cast_type": preset["cast_type"],
                    "voices": edited_voices,
                    "section_assignments": None,
                    "exclude": "saxophone, " + preset["exclude"],
                    "model": "v6.1-wild",
                    "single_singer_multi_mode": False,
                    "expected_revision": expected_rev,
                    "musical_style": preset["music"],
                    "preserve_existing_style": True,
                    "preset_selection": preset_sel,
                },
            ).json()["active_take"]
            self.assertEqual(take["preset"]["label"], preset["label"])
            self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "review",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "decision": "keep",
                },
            )
            self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "approve",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "approved": True,
                },
            )
            ho = self.client.post(
                "/api/songs/vocal",
                headers=self._auth_headers(),
                json={
                    "action": "handoff",
                    "run_id": rid,
                    "candidate_id": take["candidate_id"],
                    "package_sha256": take["package_sha256"],
                    "request_id": f"{idx + 200:032x}",
                    "expected_revision": expected_rev,
                },
            )
            self.assertEqual(ho.status_code, 200, ho.text)
            expected_rev += 1
            self.assertEqual(ho.json()["working_copy"]["arrangement_note"], saved["arrangement_note"])
            self.assertIn("Custom brass trap; 142 BPM, 4/4", ho.json()["working_copy"]["style"])

        # Native MCP build_vocal_direction supports preset_id directly too.
        mcp_res = self.client.post(
            "/mcp",
            headers=self._mcp_headers(),
            json={
                "jsonrpc": "2.0",
                "id": 9,
                "method": "tools/call",
                "params": {
                    "name": "build_vocal_direction",
                    "arguments": {
                        "title": "MCP Atlanta Check",
                        "lyrics": CUED_LYRICS,
                        "preset_id": "atlanta-melodic-trap",
                    },
                },
            },
        ).json()["result"]["structuredContent"]["result"]
        self.assertEqual(mcp_res["validation_receipt"]["preset_selection"]["id"], "atlanta-melodic-trap")
        self.assertIn("144 BPM", mcp_res["fields"]["style"])


if __name__ == "__main__":
    unittest.main()
