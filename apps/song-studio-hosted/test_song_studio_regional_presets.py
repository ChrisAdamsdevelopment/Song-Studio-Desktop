"""Deterministic regression checks; no claim of measured audio fidelity."""
import json,unittest
from copy import deepcopy
from song_studio_regional_presets import (
    CATALOG_SCHEMA,
    PresetCatalogRegistry,
    PresetUpdateError,
    PresetValidationError,
    apply_preset_catalog_update,
    compile_creative_preset,
    compile_regional_preset,
    creative_presets,
    get_creative_preset,
    get_regional_preset,
    preset_catalog,
    regional_presets,
    validate_preset_catalog,
    validate_preset_entry,
)
from song_studio_vocal_director import DEFAULT_CASTS, extract_performed_lyrics, verify_vocal_package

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

    def test_extensible_catalog_supports_all_four_categories_and_editable_params(self):
        base = preset_catalog()
        self.assertEqual(base["schema"], CATALOG_SCHEMA)
        self.assertEqual(base["catalog_version"], 1)

        # Extend catalog v2 with vocal_delivery, genre_technique, and production_profile entries
        # plus an upgraded v2 of atlanta-pocket-trap.
        upgraded_pocket = dict(get_creative_preset("atlanta-pocket-trap"), version=2)
        upgraded_pocket["music"] = dict(upgraded_pocket["music"], pulse="138 BPM, 4/4, deep 69 BPM half-time pocket")

        extra_entries = [
            {
                "id": "intimate-whisper-to-belt-delivery",
                "version": 1,
                "category": "vocal_delivery",
                "label": "Close whisper to chorus belt",
                "description": "Hushed close-mic verses opening into a wide chest-voice chorus lift.",
                "cast_type": "solo",
                "voices": deepcopy(DEFAULT_CASTS["solo"]),
                "music": {
                    "genre": "Dark alternative pop, moody cinematic tension",
                    "pulse": "116 BPM, 4/4, restrained verse pulse",
                    "players": "Felt piano, warm sub bass, brushed rimshot verse opening to wide drums",
                    "performance": "Hold verse instruments sparse around breathy consonants",
                    "arc": "Quiet intimate opening building to wide chorus release and clean decay",
                    "mix": "Upfront close-mic vocal detail, deep low end, controlled plate bloom",
                },
                "writing": ["Keep verse lines sparse so quiet consonants stay clear before open chorus vowels."],
                "exclude": "duet, harsh scream, vocal chops",
                "suggested_controls": {"style_influence": 0.75, "variety": 0},
                "recommended_model": "v6.1",
                "evidence_tier": "community_reported",
                "evidence": "practitioner dynamic contrast pattern; not a guaranteed vocal transition",
                "audio_proven": False,
            },
            {
                "id": "rap-sung-hook-contrast-technique",
                "version": 1,
                "category": "genre_technique",
                "label": "Percussive rap verse & soaring hook duet",
                "description": "Pairs dry pocket-locked rap verses with a sustained melodic chorus singer.",
                "cast_type": "rap_sung_contrast",
                "voices": deepcopy(DEFAULT_CASTS["rap_sung_contrast"]),
                "music": {
                    "genre": "Modern cinematic hip-hop with melodic chorus lift",
                    "pulse": "94 BPM, 4/4, crisp boom-bap pocket",
                    "players": "Dusty Rhodes chords, punchy kick, crisp snare, deep bassline, subtle strings",
                    "performance": "Dry verse space opening into wide harmonic chorus",
                    "arc": "Focused narrative verses rising to anthemic sung hooks and clean ending",
                    "mix": "Centered dry rap lead, wide airy chorus vocals, punchy drums",
                },
                "writing": ["Contrast dense internal-rhyme verse bars against long open vowels in the chorus."],
                "exclude": "mumbled diction, chipmunk vocal sample, fade-out",
                "suggested_controls": {"style_influence": 0.8, "variety": 0},
                "recommended_model": "v6.1",
                "evidence_tier": "inference",
                "evidence": "synthesized from multi-mode vocal contrast guidance; audio separation varies",
                "audio_proven": False,
            },
            {
                "id": "tape-warm-soul-production",
                "version": 1,
                "category": "production_profile",
                "label": "Warm analog soul room",
                "description": "Dry ribbon-mic room warmth with live bass, Rhodes, and restrained pocket drums.",
                "cast_type": "solo",
                "voices": deepcopy(DEFAULT_CASTS["solo"]),
                "music": {
                    "genre": "Warm analog neo-soul, late-night studio groove",
                    "pulse": "86 BPM, 4/4, laid-back behind-the-beat swing",
                    "players": "Warm Rhodes electric piano, round fingerstyle bass, tight dry kit, muted guitar",
                    "performance": "Pocket instruments breathe around vocal phrases",
                    "arc": "Steady groove with subtle bridge lift and clean resolved final chord",
                    "mix": "Warm tape saturation, dry upfront lead, natural room reflections",
                },
                "writing": [],
                "exclude": "harsh distortion, EDM drop, vocal chops",
                "suggested_controls": {"style_influence": 0.8},
                "recommended_model": "v6.1",
                "evidence_tier": "untested_hypothesis",
                "evidence": "configurable backing profile starting point; untested in controlled trials",
                "audio_proven": False,
            },
        ]

        # Compile v1 package BEFORE catalog upgrade to prove historical project retention.
        custom_music = dict(get_creative_preset("atlanta-pocket-trap")["music"], pulse="134 BPM, 4/4, custom pocket")
        custom_voices = deepcopy(get_creative_preset("atlanta-pocket-trap")["voices"])
        custom_voices[0]["delivery_cue"] = "Custom laid-back Southern drawl, dry punchlines"
        v1_pkg = compile_creative_preset(
            "atlanta-pocket-trap",
            title="Retained Customer Song",
            lyrics=LYRICS,
            voices=custom_voices,
            musical_style=custom_music,
            preserve_existing_style=False,
            exclude="kazoo",
            model="v6.1-wild",
        )
        self.assertTrue(verify_vocal_package(v1_pkg, source_lyrics=LYRICS))
        self.assertEqual(v1_pkg["validation_receipt"]["preset_selection"]["version"], 1)
        self.assertIn("134 BPM, 4/4, custom pocket", v1_pkg["fields"]["style"])
        self.assertIn("Custom laid-back Southern drawl", v1_pkg["fields"]["lyrics"])

        reg = PresetCatalogRegistry(base)
        v2_catalog = {
            "schema": CATALOG_SCHEMA,
            "catalog_version": 2,
            "presets": [
                upgraded_pocket,
                get_creative_preset("atlanta-melodic-trap"),
                *extra_entries,
            ],
        }
        res = reg.apply_update(v2_catalog)
        self.assertEqual(res["status"], "updated")
        self.assertEqual(res["upgraded"], ["atlanta-pocket-trap"])
        self.assertEqual(set(res["added"]), {e["id"] for e in extra_entries})
        self.assertEqual(reg.version, 2)
        self.assertEqual(len(reg.presets()), 5)
        for cat in ("regional_accent", "vocal_delivery", "genre_technique", "production_profile"):
            self.assertGreaterEqual(len(reg.presets(category=cat)), 1)

        # Existing v1 customer project package remains 100% valid and retains its v1 settings!
        self.assertTrue(verify_vocal_package(v1_pkg, source_lyrics=LYRICS))
        self.assertEqual(v1_pkg["validation_receipt"]["preset_selection"]["version"], 1)
        self.assertIn("134 BPM, 4/4, custom pocket", v1_pkg["fields"]["style"])

        # Multi-voice genre_technique preset compiles cleanly from v2 catalog.
        duet_pkg = compile_creative_preset(
            "rap-sung-hook-contrast-technique",
            title="Duet Preset Test",
            lyrics=LYRICS,
            catalog=reg.catalog(),
        )
        self.assertTrue(verify_vocal_package(duet_pkg, source_lyrics=LYRICS))
        self.assertIsNone(duet_pkg["provider_options"]["vocal_gender"])

    def test_invalid_entries_stale_versions_and_rejected_update_recovery(self):
        reg = PresetCatalogRegistry(preset_catalog())
        initial_sha = reg.sha256
        valid_entry = get_creative_preset("atlanta-pocket-trap")

        # 1. audio_proven=True without controlled audio_evidence_id & verified tier is rejected.
        bad_proven = dict(valid_entry, audio_proven=True)
        with self.assertRaises(PresetValidationError):
            validate_preset_entry(bad_proven)

        # 2. Claiming guaranteed/proven accent fidelity while audio_proven=False is rejected.
        bad_claim = dict(valid_entry, description="Guaranteed accent reproduction on every take.")
        with self.assertRaises(PresetValidationError):
            validate_preset_entry(bad_claim)

        # 3. Private founder strings or raw clip UUIDs are rejected.
        for leaked in (
            dict(valid_entry, evidence="From e8df7c86-0e58-49ec-a232-288f84fb5778 clip"),
            dict(valid_entry, description="Inspired by iamtriple7 session"),
        ):
            with self.assertRaises(PresetValidationError):
                validate_preset_entry(leaked)

        # 4. Self-muting exclude ('male vocals' on a male lead preset) is rejected.
        bad_exclude = dict(valid_entry, exclude="male vocals, pop chorus")
        with self.assertRaises(PresetValidationError):
            validate_preset_entry(bad_exclude)

        # 5. Duplicate IDs in catalog are rejected.
        with self.assertRaises(PresetValidationError):
            validate_preset_catalog(
                {"schema": CATALOG_SCHEMA, "catalog_version": 2, "presets": [valid_entry, deepcopy(valid_entry)]}
            )

        # 6. Mutating preset parameters without incrementing preset version is rejected, and registry recovers intact.
        unversioned_mutation = {
            "schema": CATALOG_SCHEMA,
            "catalog_version": 2,
            "presets": [
                dict(valid_entry, description="Changed description without bumping version"),
                get_creative_preset("atlanta-melodic-trap"),
            ],
        }
        with self.assertRaises(PresetUpdateError):
            reg.apply_update(unversioned_mutation)
        self.assertEqual(reg.sha256, initial_sha)
        self.assertEqual(reg.version, 1)

        # 7. Dropping an existing preset without allow_removals is rejected, and registry recovers intact.
        dropped_catalog = {
            "schema": CATALOG_SCHEMA,
            "catalog_version": 2,
            "presets": [valid_entry],
        }
        with self.assertRaises(PresetUpdateError):
            reg.apply_update(dropped_catalog)
        self.assertEqual(reg.sha256, initial_sha)

        # 8. Valid v2 upgrade succeeds after rejected updates, and stale v1 downgrade is rejected.
        v2_valid = {
            "schema": CATALOG_SCHEMA,
            "catalog_version": 2,
            "presets": [
                dict(valid_entry, version=2, description="Updated Southern pocket description."),
                get_creative_preset("atlanta-melodic-trap"),
            ],
        }
        applied = reg.apply_update(v2_valid)
        self.assertEqual(applied["status"], "updated")
        self.assertEqual(reg.apply_update(v2_valid)["status"], "already_current")
        with self.assertRaises(PresetUpdateError):
            reg.apply_update(preset_catalog())
        self.assertEqual(reg.version, 2)
        self.assertEqual(reg.get("atlanta-pocket-trap")["version"], 2)

if __name__=="__main__":unittest.main()
