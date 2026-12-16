"""Approved, sanitized songwriting method seed for isolated customer workspaces.

Builds an immutable, original-authored baseline method bundle that satisfies
Studio GUIDANCE pins and operational playbook routing without reading or cloning
any owner workspace, private research archive, transcript, or founder song.
"""
from copy import deepcopy
from functools import lru_cache
import tempfile
from pathlib import Path

from music_kb import Store
from song_studio import GUIDANCE, Studio, knowledge_pins, sha
from song_studio_background import CARD_POLICY, retrieve
from song_studio_host_store import bounded_bundle, export_workspace

SEED_VERSION = "customer-method-seed/1"
BASELINE_SOURCE_ID = "songwriterengine-approved-craft-baseline"


class CustomerSeedUnavailableError(RuntimeError):
    """Raised when the approved customer method seed fails validation."""


def _card_details(pack_id, stages, task_modes, genres, models=("suno-v6-family", "model-independent"), *, activation, acceptance):
    return {
        "domain": "creative_playbook",
        "creative_retrieval": True,
        "seed_version": SEED_VERSION,
        "playbook_card": {
            "pack_id": pack_id,
            "stages": list(stages),
            "task_modes": list(task_modes),
            "genres": list(genres),
            "applicable_models": list(models),
            "activation_condition": activation,
            "evidence_status": "approved_sanitized_craft_method",
            "acceptance_test": acceptance,
        },
    }


def _meta_details():
    return {
        "domain": "engineering_meta",
        "creative_retrieval": False,
        "seed_version": SEED_VERSION,
    }


# Explicitly approved, original-authored, sanitized customer songwriting methods.
# Covers all 23 Studio GUIDANCE pin IDs plus two specialized operational cards
# for short-form instrumental breakdowns and multi-voice duet handoffs.
_PLAYBOOK_SPECS = {
    "suno-sty-field-allocation": (
        "Prompt Field Allocation: Style, Lyrics, and Exclude",
        (
            "Keep global musical identity in Style (genre, tempo, meter, core instruments, vocal character, mix), "
            "place performed words and section-local square-bracket cues in Lyrics, and reserve Exclude for unwanted "
            "sonic traits. Never place global exclusions that mute an active singer in a duet or vocal song, and never "
            "leave internal planning notes inside Style."
        ),
        ["field-allocation", "style", "lyrics", "exclude"],
        _card_details(
            "pack-2-style-architecture",
            ("develop", "compose", "style", "package", "critique", "revise"),
            ("field-allocation",),
            ("all-genres",),
            activation="Every song or instrumental prompt package preparing Style, Lyrics, and Exclude fields.",
            acceptance="Global band and vocal traits appear in Style, local cues stay in Lyrics, and Exclude has zero active-voice contradictions.",
        ),
    ),
    "suno-sty-producer-brief": (
        "Audible Producer Brief Construction",
        (
            "Write Style as a concise, self-contained studio brief ordering genre, rhythmic pulse (BPM and meter), "
            "instrument roles, vocal or lead performance posture, dynamic arc, and mix space. Describe how instruments "
            "interact (for example, bass locking to kick accents while midrange stays open for vocals) instead of "
            "stacking redundant adjectives or chat references."
        ),
        ["style", "producer-brief", "descriptors"],
        _card_details(
            "pack-2-style-architecture",
            ("develop", "style", "compose", "package", "revise"),
            ("descriptor-engineering", "tempo-groove-design"),
            ("all-genres",),
            activation="Whenever assembling or revising a Style prompt.",
            acceptance="Style stays within 1000 characters, states concrete audible roles, and contains zero chat-history references.",
        ),
    ),
    "songwriting-performed-language": (
        "Performed Lyric Prosody, Breath Groups, and Stress",
        (
            "Shape lyric lines for sung or rapped breath groups, natural word stress, open vowels on sustained hooks, "
            "and crisp consonant landings on rhythmic accents. Keep phrase lengths deliberate so lines do not rush "
            "across bar boundaries, and treat dictionary syllable counts as text estimates rather than guaranteed audio timing."
        ),
        ["lyrics", "prosody", "cadence", "rhyme"],
        _card_details(
            "pack-1-lyric-craft",
            ("develop", "compose", "critique", "revise"),
            ("prosody-check", "melody-first"),
            ("all-lyric-genres",),
            activation="Any song with sung or rapped lyrics.",
            acceptance="Lines read naturally aloud with intentional stress, breath space, and preserved creator wording.",
        ),
    ),
    "songwriting-genre-playbooks": (
        "Genre-Responsive Lyric Density and Arrangement Structure",
        (
            "Match line length, syllable density, hook repetition, and section pacing to the chosen musical style: "
            "percussive pocket variety for rap, sensory scene detail for folk/country/rock, open sustained vowels for "
            "melodic choruses, and tight rhythmic syncopation for heavy metal and electronic drops."
        ),
        ["genre", "structure", "hooks"],
        _card_details(
            "pack-4-genre-blueprints",
            ("develop", "compose", "style", "revise"),
            ("genre-routing", "genre-blueprint", "genre-fusion"),
            ("all-lyric-genres", "metal", "edm", "rap", "country", "rnb", "punk"),
            activation="Any lyric or hybrid-genre songwriting workflow.",
            acceptance="Section pacing, hook density, and musical style support the song's intended genre without cliches.",
        ),
    ),
    "suno-lyric-agent-method": (
        "Separate-Line Section and Performance Cues",
        (
            "Open each structural section with a standalone square-bracket header such as [Verse 1], [Chorus], "
            "[Bridge], [Breakdown], or [Outro] on its own line. Place optional vocal or arrangement cues on separate "
            "bracketed lines rather than unbracketed stage notes, and use parentheses only for words meant to be "
            "performed as backing answers or ad-libs."
        ),
        ["cues", "brackets", "lyrics"],
        _card_details(
            "pack-3-bracket-cues",
            ("compose", "package", "critique", "revise"),
            ("cue-density", "phonetic-spelling"),
            ("all-vocal-genres",),
            activation="Formatting lyrics and performance cues for Custom Mode.",
            acceptance="Structural and vocal cues sit on standalone square-bracket lines with zero unbracketed stage directions.",
        ),
    ),
    "suno-sty-vocal-performer-profile": (
        "Multi-Attribute Vocal Character Descriptions",
        (
            "Define vocalists through concrete audible traits: range and register, tone and grit, singing or rap style, "
            "rhythmic phrasing relative to the beat, consonant attack, and mic/room feel. Avoid anonymous speaker labels "
            "and avoid claiming exact real-person voice cloning."
        ),
        ["vocals", "timbre", "register", "delivery"],
        _card_details(
            "pack-5-duets-vocals",
            ("develop", "compose", "style", "package"),
            ("vocal-persona",),
            ("all-vocal-genres",),
            activation="Solo vocal performance direction in Custom Mode.",
            acceptance="Vocal direction specifies concrete register, timbre, phrasing, and delivery traits.",
        ),
    ),
    "suno-local-cue-scope": (
        "Section-Local Production Cue Placement and State Resets",
        (
            "Keep mid-section beat changes, tempo shifts, instrumental breaks, transitions, and ending cues at their "
            "exact position relative to performed lyric lines. When vocal energy or singer identity changes in a new "
            "section, state the positive incoming vocal cue explicitly at the section boundary without assuming formal "
            "closing tags or guaranteed parser commands."
        ),
        ["local-cues", "transitions", "arrangement"],
        _card_details(
            "pack-3-bracket-cues",
            ("compose", "style", "package", "revise"),
            ("drop-disambiguation", "cue-density"),
            ("all-genres",),
            activation="Songs containing mid-section beat shifts, breakdowns, drops, or vocal transitions.",
            acceptance="Non-vocal production cues retain exact relative positions and section transitions state positive incoming cues.",
        ),
    ),
    "suno-int-cross-field-coordination": (
        "Cross-Field Alignment and Payload Limits",
        (
            "Coordinate Lyrics, Style, and Exclude so tempo, meter, vocal setup, and ending cues agree across fields "
            "and remain within Custom Mode character limits (Style <= 1000 characters, Exclude <= 1000 characters, "
            "Lyrics <= 5000 characters for vocal direction packages). Keep Custom Mode fields copy-ready for manual paste."
        ),
        ["cross-field", "validation", "limits"],
        _card_details(
            "pack-7-suno-execution",
            ("compose", "style", "package", "critique"),
            ("mcp-transport-validation", "field-allocation"),
            ("all-genres",),
            models=("suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild", "suno-v6-family", "model-independent"),
            activation="Finalizing Custom Mode prompt fields across Suno v6 and v6.1 model families.",
            acceptance="Lyrics, Style, and Exclude agree without contradictions and stay within field character caps.",
        ),
    ),
    "suno-short-form-breakdown-method": (
        "30- and 60-Second Whole-Bar Instrumental Breakdown Planning",
        (
            "For 30-second and 60-second 4/4 instrumental metal breakdowns, compute exact whole-bar budgets from tempo "
            "(bars = seconds * BPM / 240), open on bar 1 with immediate full-band impact rather than a slow intro, "
            "introduce a mid-clip rhythmic variation, end on a synchronized final hit with short decay, keep Lyrics to "
            "standalone bracketed instrumental cues only, and exclude sung or spoken vocals."
        ),
        ["breakdown", "short-form", "instrumental", "metal"],
        _card_details(
            "pack-6-short-form-breakdowns",
            ("develop", "compose", "style", "package"),
            ("bar-budget-math", "drop-disambiguation", "tempo-groove-design"),
            ("metal", "all-genres"),
            models=("suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild", "suno-v6-family", "model-independent"),
            activation="30-second or 60-second instrumental breakdown planning.",
            acceptance="Whole-bar 4/4 math matches planned duration, cues contain zero sung lyrics, and Exclude blocks vocals.",
        ),
    ),
    "suno-vocal-duet-handoff-method": (
        "Duet and Multi-Voice Contrast, Handoffs, Unison, and Harmony",
        (
            "For duets, two same-gender vocalists, rapper-and-singer pairs, and clean/harsh contrasts, differentiate "
            "partners across at least three audible dimensions (register, tone/grit, vocal action, rhythmic cadence, "
            "delivery, or mic space) rather than anonymous Vocal A / Vocal B labels. Reinforce dual voices in Style, "
            "repeat compact descriptive [Vocal: ...] and [Vocal Delivery: ...] tags at section handoffs or multi-line "
            "exchanges, leave single-voice gender/persona locks unselected for multi-voice songs, and preserve every "
            "performed lyric word verbatim."
        ),
        ["duet", "vocals", "harmony", "call-and-response"],
        _card_details(
            "pack-5-duets-vocals",
            ("develop", "compose", "style", "package", "critique"),
            ("duet",),
            ("all-vocal-genres", "rap", "metal", "rnb", "country"),
            models=("suno-v6.1", "suno-v6.1-wild", "suno-v6", "suno-v6-wild", "suno-v6-family", "model-independent"),
            activation="Multi-voice duet, rap/sung, clean/harsh, unison, harmony, or call-and-response arrangements.",
            acceptance="Voices contrast across >=3 audible axes, anonymous A/B labels are absent, and performed lyrics remain verbatim.",
        ),
    ),
}


def _build_raw_records():
    records = [
        {
            "id": BASELINE_SOURCE_ID,
            "type": "source",
            "title": "Songwriter Engine Approved Customer Method Baseline v1",
            "content": (
                "Approved, sanitized, original-authored songwriting and prompt-engineering baseline for isolated "
                "customer workspaces. Contains zero owner workspace data, zero private research archives, and zero "
                "third-party transcripts."
            ),
            "status": "reviewed",
            "evidence_type": "firsthand",
            "source_ids": [],
            "tags": ["approved-seed", "customer-baseline", "sanitized"],
            "platform": "suno",
            "model_version": "v6-family",
            "confidence_rationale": "Explicitly curated and code-reviewed baseline method specification for customer workspaces.",
            "visibility": "shared",
            "rights": "original",
            "details": {
                "creator": "Songwriter Engine Method Board",
                "locator": "internal://songwriterengine/approved-customer-methods/v1",
                "accessed_at": "2026-12-16",
                "artifact_status": "reviewed_baseline",
            },
            "supersedes": [],
        }
    ]

    for rid, summary in GUIDANCE.items():
        if rid in _PLAYBOOK_SPECS:
            title, body, tags, details = _PLAYBOOK_SPECS[rid]
        else:
            clean_name = rid.replace("-", " ").title()
            title = f"Approved Method: {clean_name}"
            body = f"{summary} Apply strictly to the creator's own song draft within their isolated workspace."
            tags = ["approved-seed", "workflow-guidance", rid.split("-")[0]]
            details = _meta_details()
        records.append(
            {
                "id": rid,
                "type": "knowledge",
                "title": title,
                "content": body,
                "status": "reviewed",
                "evidence_type": "firsthand",
                "source_ids": [BASELINE_SOURCE_ID],
                "tags": tags,
                "platform": "suno",
                "model_version": "v6-family",
                "confidence_rationale": "Approved sanitized songwriting guidance for customer workspaces.",
                "visibility": "shared",
                "rights": "original",
                "details": details,
                "supersedes": [],
            }
        )

    for extra_id in ("suno-short-form-breakdown-method", "suno-vocal-duet-handoff-method"):
        title, body, tags, details = _PLAYBOOK_SPECS[extra_id]
        records.append(
            {
                "id": extra_id,
                "type": "knowledge",
                "title": title,
                "content": body,
                "status": "reviewed",
                "evidence_type": "firsthand",
                "source_ids": [BASELINE_SOURCE_ID],
                "tags": tags,
                "platform": "suno",
                "model_version": "v6-family",
                "confidence_rationale": "Approved sanitized operational playbook for customer workspaces.",
                "visibility": "shared",
                "rights": "original",
                "details": details,
                "supersedes": [],
            }
        )
    return records


@lru_cache(maxsize=1)
def _cached_seed_template():
    try:
        with tempfile.TemporaryDirectory(prefix="swe-customer-seed-") as tmp:
            root = Path(tmp)
            store = Store(root)
            for rec in _build_raw_records():
                prop = store.propose(rec, 0, "songwriterengine-seed", "Approved sanitized customer workspace baseline")
                store.promote(prop["proposal_id"], "songwriterengine-maintainer", "Approved sanitized customer method seed")

            pins = knowledge_pins(root)
            if len(pins) != len(GUIDANCE):
                raise CustomerSeedUnavailableError("Incomplete GUIDANCE pin coverage in customer seed.")

            compose_packet = retrieve(store, "duet chorus and verse lyrics at 120 BPM on Suno v6.1", "pre_draft")
            inst_packet = retrieve(store, "30-second heavy deathcore breakdown instrumental only at 160 BPM on v6.1", "pre_draft")
            if (
                compose_packet.get("policy") != CARD_POLICY
                or not compose_packet.get("records")
                or inst_packet.get("policy") != CARD_POLICY
                or not inst_packet.get("records")
            ):
                raise CustomerSeedUnavailableError("Operational playbook routing unavailable in customer seed.")

            studio = Studio(root / "studio" / "runs.sqlite3", lambda: pins, lambda q, s: retrieve(store, q, s))
            bundle = export_workspace(root, studio.db, format_version="triple7-workspace/2")
            bundle = bounded_bundle(bundle)

            if (
                bundle["songs"] != {"runs": [], "candidates": [], "events": []}
                or bundle.get("journal") != {}
                or bundle.get("documents") != {}
                or any(r.get("visibility") != "shared" or r.get("status") != "reviewed" for r in bundle["records"])
                or store.pending() != []
            ):
                raise CustomerSeedUnavailableError("Sanitized customer seed failed cleanliness invariants.")

            return bundle, sha(bundle)
    except Exception as exc:
        if isinstance(exc, CustomerSeedUnavailableError):
            raise
        raise CustomerSeedUnavailableError("Approved customer songwriting seed is unavailable.") from exc


def build_clean_customer_bundle():
    """Return a fresh deep copy of the verified, song-empty customer workspace seed."""
    bundle, expected_sha = _cached_seed_template()
    fresh = deepcopy(bundle)
    if sha(fresh) != expected_sha:
        raise CustomerSeedUnavailableError("Customer workspace seed integrity check failed.")
    return fresh
