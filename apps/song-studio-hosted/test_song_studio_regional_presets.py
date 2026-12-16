"""Deterministic regression checks; no claim of measured audio fidelity."""
import json,unittest
from song_studio_regional_presets import regional_presets,get_regional_preset,compile_regional_preset
from song_studio_vocal_director import extract_performed_lyrics,verify_vocal_package

LYRICS="[Verse 1]\nStreetlights flicker through the rain\n[Beat: Double kick enters]\nI count the hours on the train\n\n[Hook]\nKeep that rhythm in my stride"
class RegionalPresetsTests(unittest.TestCase):
    def test_both_profiles_compile_and_preserve_lyrics(self):
        for p in regional_presets():
            with self.subTest(preset=p["id"]):
                out=compile_regional_preset(p["id"],title="Fixture",lyrics=LYRICS)
                self.assertTrue(verify_vocal_package(out,source_lyrics=LYRICS))
                fields=out["fields"]
                self.assertEqual(extract_performed_lyrics(fields["lyrics"]),extract_performed_lyrics(LYRICS))
                self.assertIn("Streetlights flicker through the rain\n[Beat: Double kick enters]\nI count the hours",fields["lyrics"])
                self.assertIn("Georgia",fields["style"])
                self.assertLessEqual(len(fields["style"]),1000)
                self.assertEqual(fields["lyrics"].count("[Vocal: Deep Georgia drawl male rap]"),2)
                self.assertIn("duet",fields["exclude"])
                self.assertFalse(p["audio_proven"])
    def test_existing_backing_and_exclude_retained(self):
        for p in regional_presets():
            style="Dark trap; 142 BPM, 4/4; detuned bells and sliding 808"
            out=compile_regional_preset(p["id"],title="Fixture",lyrics=LYRICS,existing_style=style,exclude="bright synth brass")
            self.assertTrue(out["fields"]["style"].startswith(style+";"))
            self.assertIn("bright synth brass",out["fields"]["exclude"])
            self.assertNotIn(p["music"]["pulse"],out["fields"]["style"])
    def test_public_catalog_is_independent_and_private_free(self):
        catalog=regional_presets()
        self.assertEqual(len(catalog),2)
        self.assertTrue(all(p["cast_type"]=="solo" for p in catalog))
        self.assertNotIn("weirdness",get_regional_preset("atlanta-melodic-trap")["suggested_controls"])
        catalog[0]["voice"]["label"]="mutated"
        self.assertNotEqual(regional_presets()[0]["voice"]["label"],"mutated")
        serialized=json.dumps(regional_presets()).casefold()
        for private in ("don't cut it off","neither do we","iamtriple7","suno.com/song","e8df7c86","989f3dd1"):
            self.assertNotIn(private,serialized)
        with self.assertRaises(ValueError):get_regional_preset("not-a-preset")
if __name__=="__main__":unittest.main()
