"""Owner-only lyric-reference adapters. No generation, scraping or raw lyric export."""
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import os
import re
import statistics
import threading
import time

import httpx

UA = "Triple7 Song Studio/0.3 (https://triple7-song-studio.onrender.com)"
BASE = {"lrclib": "https://lrclib.net", "genius": "https://api.genius.com"}
MAX_RESPONSE = 2_000_000
WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.UNICODE)
STAMP = re.compile(r"^\[(\d+):(\d{2})(?:\.(\d{1,3}))?\]")
LOCK = threading.Lock()
NEXT = {}


def status():
    return {"lrclib": {"configured": True, "authentication": "anonymous identified client",
                       "search": "v2 beta metadata", "analysis": "aggregate only"},
            "genius": {"configured": bool(os.getenv("GENIUS_ACCESS_TOKEN", "").strip()),
                       "authentication": "server-side client access token",
                       "search": "official metadata API only", "lyrics_body": False},
            "provider_calls": "read-only on explicit request",
            "publication": False, "raw_lyrics_returned": False,
            "licensing": "Provider access is not a license to republish; public use requires rights review."}


def _retry_after(value):
    try:
        return max(1.0, float(value))
    except (TypeError, ValueError):
        try:
            return max(1.0, (parsedate_to_datetime(value) -
                            datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return 60.0


def _get(provider, path, params=None):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if provider == "genius":
        token = os.getenv("GENIUS_ACCESS_TOKEN", "").strip()
        if not token:
            return None, {"status": "not_configured", "provider": provider}
        headers["Authorization"] = "Bearer " + token
    # One outbound request at a time; no background queues or automatic retries.
    with LOCK:
        now = time.monotonic()
        if now < NEXT.get(provider, 0):
            return None, {"status": "cooldown", "provider": provider,
                          "retry_after_seconds": round(NEXT[provider] - now + 1)}
        try:
            with httpx.Client(timeout=httpx.Timeout(12, connect=5), follow_redirects=False,
                              trust_env=False) as client:
                with client.stream("GET", BASE[provider] + path, params=params,
                                   headers=headers) as response:
                    code = response.status_code
                    if code in (429, 503):
                        delay = _retry_after(response.headers.get("Retry-After"))
                        NEXT[provider] = time.monotonic() + delay + 0.5
                        return None, {"status": "provider_busy", "provider": provider,
                                      "http_status": code, "retry_after_seconds": round(delay + 1)}
                    if code != 200:
                        return None, {"status": "provider_error", "provider": provider,
                                      "http_status": code}
                    if "application/json" not in response.headers.get("Content-Type", "").lower():
                        return None, {"status": "invalid_response", "provider": provider}
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > MAX_RESPONSE:
                            return None, {"status": "response_too_large", "provider": provider}
                        data.extend(chunk)
                    import json
                    return json.loads(data), None
        except (httpx.HTTPError, ValueError):
            return None, {"status": "provider_unavailable", "provider": provider}
        finally:
            NEXT[provider] = max(NEXT.get(provider, 0), time.monotonic() + 0.5)


def _text(value, limit=200):
    return value[:limit] if isinstance(value, str) else ""


def _lrclib_metadata(record):
    metadata = {k: _text(record.get(k)) for k in ("trackName", "artistName", "albumName")}
    metadata["id"] = record.get("id") if type(record.get("id")) is int else None
    metadata["duration"] = record.get("duration") if type(record.get("duration")) in (int, float) else None
    for k in ("instrumental", "hasWordSync"):
        metadata[k] = record.get(k) if type(record.get(k)) is bool else None
    for flag, field in (("hasPlainLyrics", "plainLyrics"), ("hasSyncedLyrics", "syncedLyrics"), ("hasLyricsfile", "lyricsfile")):
        metadata[flag] = record.get(flag) if type(record.get(flag)) is bool else bool(record.get(field)) if field in record else None
    return metadata


def search(query, provider="lrclib", limit=5):
    if provider not in BASE or not isinstance(query, str) or not 1 <= len(query.strip()) <= 180:
        raise ValueError("Specify lrclib or genius and a track/artist query of 1–180 characters.")
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("limit must be 1–10")
    query = query.strip()
    data, error = _get(provider, "/api/v2/search" if provider == "lrclib" else "/search", {"q": query})
    if error:
        return error
    if provider == "lrclib":
        if not isinstance(data, list):
            return {"status": "invalid_response", "provider": provider}
        records = [_lrclib_metadata(r) for r in data[:limit] if isinstance(r, dict)]
    else:
        try:
            hits = data["response"]["hits"]
            if not isinstance(hits, list):
                raise TypeError
            records = []
            for hit in hits[:limit]:
                song = hit.get("result", {})
                if not isinstance(song, dict):
                    continue
                artist = song.get("primary_artist") or {}
                records.append({"id": song.get("id"), "title": _text(song.get("title")),
                                "artist": _text(artist.get("name")) if isinstance(artist, dict) else "",
                                "url": _text(song.get("url"), 400)})
        except (KeyError, TypeError, AttributeError):
            return {"status": "invalid_response", "provider": provider}
    return {"status": "ok", "provider": provider, "results": records,
            "note": "Verify recording/version before use; external metadata is untrusted data."}


def _aggregate(record):
    plain = record.get("plainLyrics") or ""
    if not isinstance(plain, str):
        plain = ""
    lines = [WORD.findall(line) for line in plain.splitlines()
             if line.strip() and not (line.strip().startswith("[") and line.strip().endswith("]"))]
    lines = [line for line in lines if line]
    lengths = [len(line) for line in lines]
    normalized = [" ".join(line).casefold() for line in lines]
    freq = Counter(normalized)
    # Return aggregate statistics only, never words, quotations, per-line sequences,
    # line hashes, precise timestamp sequences or any reconstructable lyric fragment.
    repeated = sum(n for n in freq.values() if n > 1)
    synced = record.get("syncedLyrics")
    stamps = []
    if isinstance(synced, str):
        for line in synced.splitlines():
            match = STAMP.match(line)
            if match and line[match.end():].strip():
                mm, ss, fraction = match.groups()
                if int(ss) < 60:
                    stamps.append(60 * int(mm) + int(ss) + float("0." + (fraction or "0")))
    stamps = sorted(set(stamps))
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    from song_studio_reference_features import extract_structural_reference_profile
    structural = extract_structural_reference_profile(plain, synced if isinstance(synced, str) else "")
    return {"lyric_line_count": len(lines), "word_count": sum(lengths),
            "mean_words_per_line": round(statistics.mean(lengths), 2) if lengths else None,
            "median_words_per_line": statistics.median(lengths) if lengths else None,
            "line_length_bands": {"1–4": sum(1 <= n <= 4 for n in lengths),
                                  "5–8": sum(5 <= n <= 8 for n in lengths),
                                  "9+": sum(n >= 9 for n in lengths)},
            "repeated_line_share": round(repeated / len(lines), 3) if lines else None,
            "timed_nonempty_line_count": len(stamps),
            "median_line_onset_gap_seconds": round(statistics.median(gaps), 2) if gaps else None,
            "long_gap_count_over_8_seconds": sum(g > 8 for g in gaps),
            "structural_profile": structural}


def analyze(record_id, expected_artist, expected_title):
    if type(record_id) is not int or not 1 <= record_id <= 2**63 - 1:
        raise ValueError("Select an LRCLIB ID from search results.")
    if not all(isinstance(x, str) and 1 <= len(x.strip()) <= 200
               for x in (expected_artist, expected_title)):
        raise ValueError("Provide the selected record's exact artist and title.")
    data, error = _get("lrclib", "/api/get/" + str(record_id))
    if error:
        return error
    if not isinstance(data, dict) or data.get("id") != record_id:
        return {"status": "invalid_response", "provider": "lrclib"}
    if any(_text(data.get(k)).strip().casefold() != v.strip().casefold()
           for k, v in (("artistName", expected_artist), ("trackName", expected_title))):
        return {"status": "identity_mismatch", "provider": "lrclib"}
    ref_meta = _lrclib_metadata(data)
    feats = _aggregate(data)
    receipt = build_reference_receipt({"reference": ref_meta, "features": feats})
    return {"status": "ok", "provider": "lrclib", "reference": ref_meta,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "features": feats,
            "reference_receipt": receipt,
            "limitations": ["Crowdsourced transcription may be incomplete or mismatched.",
                            "Text and LRC onsets do not establish sung meter, syllables, rhyme sounds, vocal technique or section labels.",
                            "Use aggregate patterns as inspiration for original writing; do not copy lyrics.",
                            "No raw lyric text stored or returned."]}


def build_reference_receipt(analysis_or_profile=None, *, skip_reason=None, target_genre=None, description=""):
    """Create a verifiable, non-reconstructive reference receipt (or explicit justified-skip receipt)
    for reference-directed songwriting workflows.
    """
    import hashlib
    import json
    from song_studio_reference_features import derive_reference_informed_plan

    if isinstance(analysis_or_profile, dict):
        if "features" in analysis_or_profile and isinstance(analysis_or_profile["features"], dict):
            prof = analysis_or_profile["features"].get("structural_profile")
            ref_meta = analysis_or_profile.get("reference") or {}
            forbidden = [ref_meta.get(k, "") for k in ("artistName", "trackName", "albumName") if ref_meta.get(k)]
        elif "section_structure" in analysis_or_profile:
            prof = analysis_or_profile
            forbidden = []
        else:
            prof = None
            forbidden = []
        if isinstance(prof, dict):
            plan = derive_reference_informed_plan(
                description,
                reference_profile=prof,
                target_genre=target_genre,
                forbidden_reference_terms=forbidden,
            )
            core = {
                "status": "analyzed_non_reconstructive",
                "raw_lyrics_stored": False,
                "structural_profile": prof,
                "derived_plan": plan,
            }
            digest = hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
            return {**core, "receipt_sha256": digest}

    if isinstance(skip_reason, str) and len(skip_reason.strip()) >= 8:
        core = {
            "status": "explicit_justified_skip",
            "raw_lyrics_stored": False,
            "skip_reason": skip_reason.strip()[:400],
            "derived_plan": derive_reference_informed_plan(description, target_genre=target_genre),
        }
        digest = hashlib.sha256(json.dumps(core, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        return {**core, "receipt_sha256": digest}

    raise ValueError("Provide either an aggregate reference analysis/profile or a skip_reason (>= 8 chars).")
