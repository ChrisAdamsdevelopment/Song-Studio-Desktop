"""Short-form instrumental breakdown skill. Pure deterministic package builder; no provider calls."""
import hashlib
import json

SKILL_ID = "instrumental-breakdown"
VERSION = "1.0.0"
METHODS = {
    "producer-brief": {"source": "suno-sty-producer-brief@1", "application": "global genre, pulse, instrument roles, performance, arc and mix"},
    "field-allocation": {"source": "suno-sty-field-allocation@1", "application": "separate global style, local instrumental cues and exclusions"},
    "local-cues": {"source": "suno-local-cue-scope@1", "application": "short section-specific contrast and ending cues; not a guaranteed parser"},
    "cross-field": {"source": "suno-int-cross-field-coordination@1", "application": "consistent tempo, meter, instrumental scope, arc and exclusions"},
    "short-form": {"source": "SWE-118; SWE-120; SWE-122", "application": "whole-bar budget, immediate impact, repeated riff with variation, final hit and decay"},
}
TEMPOS = (120, 144, 160, 192)
PROFILES = {
    "deathcore": {
        "genre": "Extreme deathcore breakdown",
        "players": "down-tuned distorted rhythm guitars, bass doubling the low riff, kick accents locked to guitar attacks, huge half-time snare",
        "performance": "palm-muted low-string chugs, short dissonant stabs, abrupt synchronized rests",
        "variation": "alternate the chug rhythm with dissonant stabs and short stop-start gaps",
        "mix": "wide rhythm guitars, centered bass and kick, dry punchy drums, controlled sub and tight low end",
    },
    "beatdown": {
        "genre": "Heavy beatdown hardcore breakdown",
        "players": "low distorted guitars and bass locked to hard kick hits, thick half-time snare, sparse crash accents",
        "performance": "short low power-chord punches, stomping syncopated groove, deliberate space between hits",
        "variation": "shift the accent pattern, leave a beat of space, return to the stomping riff",
        "mix": "raw close drum sound, dense guitars, clear kick attack, minimal room wash",
    },
    "djent": {
        "genre": "Progressive djent breakdown",
        "players": "low extended-range guitars, precise bass doubling, kick matching guitar subdivisions, deep half-time snare",
        "performance": "tight percussive palm muting, displaced accents over a steady four-beat pulse, clipped rests",
        "variation": "re-group the syncopated attacks against the same steady pulse, then repeat the main motif",
        "mix": "dry tight transients, wide guitars, focused low-mid weight, defined bass and kick",
    },
    "thrash": {
        "genre": "Aggressive thrash metal breakdown",
        "players": "wide distorted rhythm guitars, bass following the riff, kick locked to guitar accents, hard snare and tom hits",
        "performance": "chromatic palm-muted chugs, sharp downpicked attacks, brief galloping fills against a half-time groove",
        "variation": "alternate galloping bursts with heavy open power-chord hits and synchronized rests",
        "mix": "raw live-band attack, saturated guitars, dry punchy drums, tight low end",
    },
}
EXCLUDE = "sung vocals, spoken narration, rap, clean vocal hooks, long atmospheric intro, extended solo, pop chorus, fade-out"

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()

def _build(duration, profile, bpm):
    if type(duration) is not int or duration not in (30, 60):
        raise ValueError("Choose 30 or 60 seconds.")
    if type(bpm) is not int or bpm not in TEMPOS:
        raise ValueError("Choose a supported tempo.")
    if not isinstance(profile, str) or profile not in PROFILES:
        raise ValueError("Choose a supported breakdown sound.")
    p = PROFILES[profile]
    total = duration * bpm // 240
    # All supported tempos yield exact whole-bar plans in 4/4 at both durations.
    final = max(2, total // 5) if duration == 30 else max(2, total // 10)
    main = (total - final) // (2 if duration == 30 else 3)
    variation = main
    rows = [
        {"label": "Breakdown", "bars": main, "cue": "Immediate full-band impact; " + p["performance"] + "; kick and guitar attacks align; half-time snare"},
        {"label": "Breakdown B", "bars": variation if duration == 60 else total-final-main, "cue": p["variation"] + "; keep the heavy groove"},
    ]
    if duration == 60:
        rows.append({"label": "Breakdown C", "bars": total-final-main-variation, "cue": "Brief synchronized rest within the riff; return at full weight with the main rhythmic motif"})
    rows.append({"label": "Outro", "bars": final, "cue": "Heavy final riff; one synchronized guitar, bass and drum hit; short chord decay inside the final bar; hard ending"})
    style = (f"{p['genre']}, {bpm} BPM, 4/4, instrumental only, half-time feel; "
             f"{p['players']}; {p['performance']}; immediate heavy riff, rhythmic variation without a verse or chorus, "
             f"final synchronized hit and short decay; {p['mix']}; compact {duration}-second target")
    lyrics = "\n\n".join(f"[{r['label']}]\n[{r['bars']} bars; {r['cue']}]" for r in rows)
    note = f"Arrangement plan: {bpm} BPM, 4/4, target {duration//60}:{duration%60:02d}, lyric sections, " + " > ".join(f"{r['label']} {r['bars']} bars" for r in rows)
    package = {"style": style, "lyrics": lyrics, "exclude": EXCLUDE, "arrangement_note": note}
    if sum(r["bars"] for r in rows) * 240 != duration * bpm or min(r["bars"] for r in rows) < 1:
        raise RuntimeError("Invalid duration plan")
    if len(style) > 1000 or any(not line.startswith("[") or not line.endswith("]") for line in lyrics.splitlines() if line):
        raise RuntimeError("Invalid instrumental package")
    receipt = {
        "skill": SKILL_ID, "version": VERSION, "recipe_sha256": digest({"profiles": PROFILES, "methods": METHODS, "exclude": EXCLUDE, "tempos": TEMPOS}),
        "method_applications": METHODS, "inputs": {"duration": duration, "profile": profile, "bpm": bpm},
        "package_sha256": digest(package), "checks": ["whole_bar_duration", "immediate_impact", "instrumental_cues_only", "field_allocation", "consistent_tempo_meter", "style_limit", "final_hit_and_decay"],
        "status": "package_validated", "audio_verified": False,
    }
    return {"package": package, "rows": rows, "planned_seconds": duration, "bars": total, "duration_target_seconds": duration, "receipt": receipt}

def build_breakdown(duration=30, profile="deathcore", bpm=160):
    """Build a new package; never mutates a song, spends credits, or guarantees generated audio."""
    return _build(duration, profile, bpm)

def verify_breakdown(result):
    """Re-execute the current compiled recipe and compare the entire result; reject changed payloads or old revisions."""
    try:
        inputs = result["receipt"]["inputs"]
        return result == _build(**inputs)
    except (KeyError, TypeError, ValueError):
        return False
