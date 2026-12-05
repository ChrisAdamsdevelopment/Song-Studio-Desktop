"""Offline reference-provider acceptance tests. Synthetic lyrics and dummy token only."""
import json
import unittest
from unittest.mock import patch

import httpx
import song_studio_lyric_reference as ref


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        ref.NEXT.clear()
        self.addCleanup(ref.NEXT.clear)

    def test_aggregate_and_no_text_leak(self):
        record = {"id": 7, "trackName": "Fixture", "artistName": "Fixture Artist",
                  "plainLyrics": "A copper bird waits\nA copper bird waits\n[Bridge]\nAn amber light\n",
                  "syncedLyrics": "[00:01.00]A copper bird waits\n[00:03.20]A copper bird waits\n[00:15.10]An amber light"}
        with patch.object(ref, "_get", return_value=(record, None)):
            result = ref.analyze(7, "Fixture Artist", "Fixture")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["features"]["lyric_line_count"], 3)
            self.assertEqual(result["features"]["word_count"], 11)
            self.assertAlmostEqual(result["features"]["repeated_line_share"], .667)
            self.assertEqual(result["features"]["long_gap_count_over_8_seconds"], 1)
            self.assertTrue(result["reference"]["hasPlainLyrics"])
            self.assertNotIn("copper", json.dumps(result))
            self.assertNotIn("amber", json.dumps(result))
            self.assertEqual(ref.analyze(7, "Wrong Artist", "Fixture")["status"], "identity_mismatch")

    def test_search_metadata_only(self):
        data = [{"id": 1, "trackName": "Fixture", "artistName": "Artist",
                 "hasPlainLyrics": True, "plainLyrics": "PRIVATE CANARY",
                 "duration": {"malformed": "PRIVATE CANARY"}}]
        with patch.object(ref, "_get", return_value=(data, None)) as get:
            result = ref.search("Artist Fixture")
            self.assertEqual(result["results"][0]["id"], 1)
            self.assertNotIn("PRIVATE CANARY", json.dumps(result))
            get.assert_called_once_with("lrclib", "/api/v2/search", {"q": "Artist Fixture"})

    def test_genius_metadata_only(self):
        data = {"response": {"hits": [{"result": {"id": 3, "title": "Fixture",
                 "primary_artist": {"name": "Artist"}, "url": "https://genius.com/fixture",
                 "lyrics": "PRIVATE CANARY"}}]}}
        with patch.object(ref, "_get", return_value=(data, None)):
            result = ref.search("Artist Fixture", "genius")
            self.assertEqual(result["results"][0]["id"], 3)
            self.assertNotIn("PRIVATE CANARY", json.dumps(result))

    def test_missing_genius_configuration(self):
        with patch.dict(ref.os.environ, {"GENIUS_ACCESS_TOKEN": ""}):
            self.assertFalse(ref.status()["genius"]["configured"])
            self.assertEqual(ref.search("Fixture", "genius")["status"], "not_configured")

    def test_rate_limit_and_no_auto_retry(self):
        requests = []
        def fake(request):
            requests.append(request)
            return httpx.Response(429, headers={"Retry-After": "120"})
        original_client = httpx.Client
        with patch.object(ref.httpx, "Client", side_effect=lambda **kw:
                          original_client(transport=httpx.MockTransport(fake), **kw)):
            result = ref.search("Fixture")
            self.assertEqual(result["status"], "provider_busy")
            self.assertGreaterEqual(result["retry_after_seconds"], 120)
            self.assertEqual(ref.search("Fixture")["status"], "cooldown")
            self.assertEqual(len(requests), 1)
            self.assertIn("Triple7 Song Studio", requests[0].headers["User-Agent"])
            self.assertNotIn("Authorization", requests[0].headers)

    def test_input_bounds(self):
        for query, provider, limit in [("", "lrclib", 5), ("x", "other", 5), ("x", "lrclib", 11)]:
            with self.assertRaises(ValueError):
                ref.search(query, provider, limit)
        with self.assertRaises(ValueError):
            ref.analyze(-1, "Artist", "Title")


if __name__ == "__main__":
    unittest.main()
