"""Reusable regional rap starting points, separate from private founder songs.

These are configurable creative defaults, not verified accent guarantees or
voice-cloning instructions. No provider calls, user data, or private source IDs.
"""
from copy import deepcopy
from song_studio_vocal_director import compile_vocal_direction

PRESET_VERSION=1
_VOICE={
    "id":"lead","label":"Deep Southern rapper","gender_hint":"male",
    "register":"low male baritone","timbre":"warm chest resonance, slight grain",
    "action":"single lead rap, natural thick Georgia Southern English drawl",
    "cadence":"laid-back pocket, connected phrasing, relaxed elongated vowels",
    "delivery":"conversational emphasis, natural word stress, same-voice ad-libs",
    "spatial":"close dry lead, selective pitch correction, short ad-lib delay",
    "anchor":"Deep Georgia drawl male rap",
    "delivery_cue":"Connected Southern drawl, laid-back pocket, natural stress",
}
_EXCLUDE="duet, guest rapper, high tenor, falsetto, vocal chops, stutter effects, long outro"
_PROFILES={
    "atlanta-pocket-trap":{
        "label":"Atlanta trap - deep Southern pocket",
        "description":"Low, drawled rap with a loose pocket and sharp punchlines.",
        "voice":dict(_VOICE, cadence="behind-beat drawl alternating with rolling triplets and clipped punchlines",
                     delivery="dry conversational emphasis, stretched endings, sparse same-voice ad-libs",
                     delivery_cue="Drawled pocket, rolling triplets, clipped punchlines"),
        "music":{"genre":"Dark Atlanta Southern trap, minor-key nocturnal mood",
                 "pulse":"140 BPM, 4/4, relaxed 70 BPM half-time pocket",
                 "players":"Detuned bells, muted piano, shadowy pad, sliding saturated 808s, short kicks, dry snare, sharp claps, skipping hats",
                 "performance":"Leave rhythmic space for the lead",
                 "arc":"Immediate entry, compact verses, memorable hook, clean hard ending",
                 "mix":"Centered deep sub, crisp drums, wide sparse atmosphere"},
        "writing":["Build punchlines from a concrete situation and an unexpected second meaning.",
                   "Use conversational phrasing, internal rhymes and pauses; avoid forced dialect spelling.",
                   "Choose slang and explicitness to match the user's requested voice."],
        "exclude":_EXCLUDE+", UK drill cadence, bright pop chorus, washed-out lead",
        "suggested_controls":{"style_influence":0.85,"weirdness":0.4,"variety":0},
    },
    "atlanta-melodic-trap":{
        "label":"Atlanta trap - connected melodic flow",
        "description":"Warm low rap, a Georgia drawl and a sustained melodic hook.",
        "voice":dict(_VOICE,action="single male melodic rap with natural thick Georgia drawl",
                     cadence="steady rolling pocket, continuous vowel transitions, long breath groups",
                     delivery="fluid conversational verses, sustained hook melody, same-voice ad-libs",
                     delivery_cue="Connected melodic rap, steady rolling pocket, same voice"),
        "music":{"genre":"Dark melodic Atlanta trap with minor-key alternative R&B undertones",
                 "pulse":"144 BPM, 4/4, 72 BPM half-time feel",
                 "players":"Deep pitched 808 slides, detuned bell motif, low pad, sparse syncopated kick, dry snare, restrained triplet hats",
                 "performance":"Keep vocal phrases flowing continuously over the beat",
                 "arc":"Brief intro, immediate hook, compact verses, short final hook, resolved ending",
                 "mix":"Huge centered sub, crisp transients, wide dark ambience"},
        "writing":["Write singable vowels and natural stresses, with room to breathe.",
                   "Keep one performer across hook and verses; avoid stop-start syllable repetition.",
                   "Use specific details, internal rhyme and unexpected punchline endings."],
        "exclude":_EXCLUDE+", choppy stop-start delivery, bright pop, EDM drops",
        # No weirdness was returned in the source receipts; do not invent it.
        "suggested_controls":{"style_influence":0.8,"variety":0},
    },
}

def regional_presets():
    """Public-safe catalog. Caller may display and apply on explicit selection."""
    return [{"id":k,"version":PRESET_VERSION,**deepcopy(v),"cast_type":"solo",
             "recommended_model":"v6.1","evidence":"creator-reported preference; not a controlled accent test",
             "audio_proven":False} for k,v in _PROFILES.items()]

def get_regional_preset(preset_id):
    for p in regional_presets():
        if p["id"]==preset_id:return p
    raise ValueError("Unknown regional preset")

def compile_regional_preset(preset_id,*,title,lyrics,existing_style="",exclude="",model="v6.1",duration=None):
    """Apply only after explicit selection. Preserve existing non-vocal Style
    when present; use the backing defaults only for an empty Style field.
    Never rewrite performed lyrics, or auto-dispatch an audio generation.
    """
    p=get_regional_preset(preset_id)
    if not isinstance(existing_style,str) or not isinstance(exclude,str):
        raise ValueError("Invalid style or exclusions")
    merged=", ".join(dict.fromkeys(x.strip() for x in (exclude+","+p["exclude"]).split(",") if x.strip()))
    return compile_vocal_direction(title=title,lyrics=lyrics,cast_type="solo",
        voices=[p["voice"]],musical_style=None if existing_style.strip() else p["music"],
        existing_style=existing_style,exclude=merged,model=model,duration=duration)
