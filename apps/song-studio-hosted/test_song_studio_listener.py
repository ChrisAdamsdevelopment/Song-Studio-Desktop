import unittest
from song_studio_production_path import listener_methods, listener_application


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.rows = {
            "ref": dict(type="source", revision=2, status="reviewed"),
            "record": dict(id="record", type="knowledge", status="reviewed",
                           revision=3, visibility="local", source_ids=["ref"],
                           source_revisions={"ref": 2}, details={"listener_methods": [
                               dict(route=route, dimension_id="rhythmic_pocket_and_groove",
                                    method_id=route, technique_id="test", source_id="ref",
                                    decision="test decision", listen_for="test prediction")
                               for route in ("electronic", "house", "festival", "chops", "soul",
                                             "battle", "freestyle", "metal", "dubstep", "melodic")
                           ]}),
        }

    def select(self, brief, instrumental=False, effects=()):
        from song_studio_genre_conditioning import parse_genre_polarity
        positive = parse_genre_polarity(brief)["positive_text"]
        return {x["route"] for x in listener_methods(
            self.rows, {"test"}, positive, instrumental, effects, "pre_draft")}

    def test_negative_and_positive_genres(self):
        self.assertEqual(self.select("bass house stabs. Avoid deathcore breakdown and dubstep", True),
                         {"house", "electronic"})
        self.assertIn("metal", self.select("deathcore breakdown fused with bass house"))
        self.assertEqual(self.select("festival trap with rapid rap"),
                         {"festival", "electronic", "freestyle"})
        self.assertEqual(self.select("battle rap"), {"battle"})
        self.assertEqual(self.select("competitive freestyle rap"), {"battle","freestyle"})
        self.assertEqual(self.select("reflective freestyle rap"), {"freestyle"})
        self.assertEqual(self.select("dubstep with melodic bass"), {"electronic","dubstep","melodic"})

    def test_instrumental_and_source(self):
        brief = "deep house with raspy solo alto and vocal chops"
        self.assertIn("chops", self.select(brief, False, ["vocal_chops_stabs"]))
        self.assertEqual(self.select(brief, True, ["vocal_chops_stabs"]), {"house", "electronic"})
        self.rows["ref"]["revision"] += 1
        self.assertFalse(self.select(brief))

    def test_text_evidence_is_limited(self):
        path = dict(listener_methods=[dict(route=x, method_id=x, listen_for="test")
                                      for x in ("electronic", "chops")],
                    identity_routing={"instrumental": False})
        p = dict(style="Contemporary house. Bass. Vocal chops. Huge drop.", lyrics="Hold on")
        self.assertEqual(len(listener_application(p, path)["needs_review"]), 3)
        p["style"] = "Bass replies after the kick. Pull the lows. Slice HOLD into the gaps."
        result = listener_application(p, path)
        self.assertFalse(result["needs_review"])
        self.assertFalse(result["audio_proven"])
        p["lyrics"] = "Wait here"
        self.assertIn("phrase_reply", listener_application(p, path)["needs_review"])

    def test_punchy_kick_is_not_rap_landing_or_artistic_payoff(self):
        path=dict(listener_methods=[dict(route="freestyle",method_id="freestyle",listen_for="test")],
                  identity_routing={"instrumental":False})
        p=dict(style="Deep centered mono sub, punchy kick and crisp dry drums",
               lyrics="[Verse]\nLoose coins clatter in a cup\nHold the door")
        result=listener_application(p,path)
        self.assertIn("landing", result["needs_review"])
        self.assertIsNone(result["evidence"]["landing"])
        self.assertEqual(result["lyric_payoff_review"]["closing_line"],"Hold the door")
        self.assertFalse(result["lyric_payoff_review"]["artistic_impact_verified"])
        p["lyrics"]="[Verse]\n[Vocal Delivery: rapid connected flow, stress the last word against the snare]\nLoose coins clatter in a cup\nHold the door\n[Hard stop]"
        result=listener_application(p,path)
        self.assertNotIn("landing",result["needs_review"])
        self.assertIn("Vocal Delivery",result["evidence"]["landing"])
        self.assertEqual(result["lyric_payoff_review"]["closing_line"],"Hold the door")
        self.assertFalse(result["lyric_payoff_review"]["artistic_impact_verified"])

    def test_return_and_reply_are_production_evidence(self):
        from song_studio_production_path import evaluate_production_decision_coverage
        result = evaluate_production_decision_coverage(
            "Bass house. Bass answers between kick tails. Omit the bass, then restore the sub.",
            instrumental=True)
        self.assertTrue({"musical_identity_and_subgenre", "bass_and_synthesizer_interaction",
                         "arrangement_and_release", "harmonic_and_rhythmic_tension"}
                        <= set(result["covered_dimensions"]))

    def test_specialists_require_positive_support(self):
        from song_studio_retrieval import _specialist_matches as matches
        contrast = "tech-vocal-metal-clean-harsh-exchange"
        self.assertFalse(matches(contrast, "deathcore breakdown, growls only", ()))
        self.assertTrue(matches(contrast, "metal clean verses and harsh screams", ()))
        self.assertFalse(matches("tech-vocal-uk-drill-clipped-displacement", "Atlanta freestyle", ()))
        self.assertTrue(matches("tech-vocal-atlanta-pocket-and-melodic-flow", "Atlanta freestyle", ()))
        self.assertFalse(matches("tech-chops-orthographic-stutter-fragmentation", "synth stabs", ()))
