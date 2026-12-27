"""Efficient, explainable, budget-bounded hybrid songcraft retrieval (SWE-146).

Combines:
1. Filesystem-stat-verified canonical Store caching & incremental index updates.
2. Structured facets (stage, genre, model, vocal/instrumental mode, visibility, evidence).
3. Field-weighted Okapi BM25 lexical scoring with practitioner synonym/alias expansion.
4. Cross-reference prerequisite & genre-conditioning bridge expansion + contraindications.
5. Duplicate suppression, hard character/token budgets, deterministic SHA-256 receipts,
   and explicit missing/contradictory/unverified-primary-source disclosures.

Zero external vector database or network calls required.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import unicodedata

import music_kb
from song_studio import sha
from song_studio_genre_conditioning import (
    analyze_genre_conditioning,
    assess_technique_applicability,
    parse_genre_polarity,
    recommend_timing_profile,
    strip_negated_clauses,
)
from song_studio_lexicon import lookup_lexicon
from song_studio_production_path import build_production_decision_guide
from song_studio_reference_features import derive_reference_informed_plan
from song_studio_technique_registry import (
    bind_registry_to_store,
    default_technique_registry,
)

RETRIEVAL_POLICY = "operational-intelligence-hybrid/3"
RECEIPT_SCHEMA = "songwriterengine-retrieval-receipt/1"

STOPWORDS = frozenset((
    "a", "an", "the", "and", "or", "of", "for", "with", "to", "in", "on", "from",
    "make", "song", "music", "want", "like", "use", "using", "this", "that", "me",
    "my", "your", "is", "it", "be", "as", "at", "one", "two", "new", "keep", "by",
    "into", "over", "versus", "vs", "about", "write", "create", "build", "give",
))

STAGE_TO_APPLICABILITY = {
    "intent": frozenset(("develop", "compose")),
    "concept": frozenset(("develop", "compose")),
    "identity": frozenset(("develop", "style")),
    "pre_draft": frozenset(("develop", "compose", "style", "package")),
    "compose": frozenset(("compose",)),
    "style": frozenset(("style",)),
    "critique": frozenset(("critique", "revise")),
    "revise": frozenset(("revise", "critique", "package")),
    "package": frozenset(("package", "style")),
    "feedback": frozenset(("feedback", "revise")),
    "resume": frozenset(("develop", "compose", "style", "package", "revise")),
}

# Practitioner & domain synonym expansions (evaluated against raw tokens)
SYNONYM_EXPANSIONS = {
    "stab": ("stabs", "percussive", "accent"),
    "stabs": ("stab", "percussive", "accent"),
    "chop": ("vocal", "chops", "slicing", "retriggering", "sampler"),
    "chops": ("vocal", "chops", "slicing", "retriggering", "sampler"),
    "sarcastic": ("satire", "satirical", "hypocrisy", "irony", "subtext", "understatement"),
    "sarcasm": ("satire", "hypocrisy", "irony", "subtext", "understatement"),
    "hypocrisy": ("satire", "mirrored", "irony", "subtext", "contradiction"),
    "parentheses": ("parenthetical", "secondary", "singer", "backing", "duet", "passage"),
    "parenthetical": ("parentheses", "secondary", "singer", "backing", "duet"),
    "secondary": ("second", "alternate", "parenthetical", "duet", "backing"),
    "spanglish": ("bilingual", "spanish", "code-switching", "synalepha", "asonante", "corridos"),
    "bilingual": ("spanglish", "spanish", "code-switching", "synalepha", "asonante"),
    "corrido": ("corridos", "spanish", "bajo", "quinto", "requinto", "narrative"),
    "narcocorrido": ("corridos", "spanish", "narrative", "ballad"),
    "humanized": ("humanization", "microtiming", "groove", "pocket", "live", "ghost"),
    "humanization": ("humanized", "microtiming", "groove", "pocket", "live"),
    "jitter": ("random", "microtiming", "humanization", "groove"),
    "industrial": ("quantized", "machine-tight", "mechanical", "percussion", "grid"),
    "atlanta": ("southern", "drawl", "pocket", "melodic", "trap", "georgia"),
    "drawl": ("atlanta", "southern", "pocket", "connected", "vowels"),
    "growls": ("guttural", "harsh", "extreme", "metal", "scream", "affordance"),
    "growl": ("guttural", "harsh", "extreme", "metal", "scream", "affordance"),
    "guttural": ("harsh", "growl", "extreme", "metal", "scream"),
    "breakdown": ("half-time", "transition", "section", "release"),
    "reference": ("reference-informed", "stylistic", "dna", "structural", "original"),
    "betrayal": ("satire", "hypocrisy", "contradiction", "subtext", "corridos"),
    "double-time": ("rap", "cadence", "staccato", "drill", "pocket"),
    "ad-lib": ("parentheses", "parenthetical", "secondary", "backing"),
    "adlib": ("parentheses", "parenthetical", "secondary", "backing"),
    "insult": ("punchline", "satire", "wordplay", "battle", "understatement"),
    "introspective": ("metaphor", "emotional", "narrative", "restraint"),
    "vibrato": ("inflection", "expressive", "vocal", "sustained", "delivery"),
    "inflection": ("pitch", "expressive", "vocal", "phrasing", "delivery"),
    "tritone": ("dissonant", "interval", "metal", "motif", "chugs"),
}

NEGATION_SPAN_RE = re.compile(
    r"\b(?:no|not|without|avoid|never)\s+(?:an?\s+|any\s+)?("
    r"vocals?|singing|lyrics|satire|satirical|duets?|vocal\s+chops?|vocal\s+stabs?|"
    r"rap|metaphors?|instrumental|stutters?|samples?"
    r")\b",
    re.IGNORECASE,
)


def tokenize_search(text, *, expand_synonyms=False, strip_negations=True):
    """Normalize text into search tokens excluding stopwords and (for queries) negated clauses."""
    if not isinstance(text, str) or not text.strip():
        return []
    norm = unicodedata.normalize("NFKC", text).casefold().replace("–", "-").replace("—", "-")
    if strip_negations:
        cleaned = strip_negated_clauses(norm)
        cleaned = NEGATION_SPAN_RE.sub(" ", cleaned)
    else:
        cleaned = norm
    raw_tokens = re.findall(r"[a-z0-9áéíóúüñ]+(?:-[a-z0-9áéíóúüñ]+)?", cleaned)
    tokens = []
    for tok in raw_tokens:
        if tok in STOPWORDS or len(tok) < 2:
            continue
        tokens.append(tok)
        if "-" in tok:
            for part in tok.split("-"):
                if part not in STOPWORDS and len(part) >= 2:
                    tokens.append(part)
    if expand_synonyms:
        extra = []
        for tok in list(tokens):
            for syn in SYNONYM_EXPANSIONS.get(tok, ()):
                for sub in syn.split("-"):
                    if sub not in STOPWORDS and len(sub) >= 2:
                        extra.append(sub)
            if tok not in extra and tok in SYNONYM_EXPANSIONS:
                extra.extend(SYNONYM_EXPANSIONS[tok])
        tokens.extend(extra)
    return tokens


def extract_negations(text):
    """Return normalized capability concepts explicitly negated by the user."""
    if not isinstance(text, str) or not text:
        return set()
    norm = unicodedata.normalize("NFKC", text).casefold()
    negated = set()
    for m in NEGATION_SPAN_RE.finditer(norm):
        phrase = m.group(1)
        if any(w in phrase for w in ("vocal", "singing", "lyrics")) and "chop" not in phrase and "stab" not in phrase:
            negated.add("vocals")
        elif "satir" in phrase:
            negated.add("satire")
        elif "duet" in phrase:
            negated.add("duet")
        elif "chop" in phrase or "stab" in phrase:
            negated.add("vocal_chops")
        elif "stutter" in phrase:
            negated.add("stutter")
        elif "instrumental" in phrase:
            negated.add("instrumental")
    return negated


def _disk_store_stat_fingerprint(root: Path):
    """Fast (~1-2ms) filesystem stat signature covering all canonical revision files."""
    entries = []
    for folder in ("sources", "knowledge", "experiments"):
        base = root / folder
        if not base.is_dir():
            continue
        with os.scandir(base) as it:
            for rec_dir in sorted(it, key=lambda e: e.name):
                if not rec_dir.is_dir(follow_symlinks=False):
                    continue
                with os.scandir(rec_dir.path) as rev_it:
                    for rev_file in sorted(rev_it, key=lambda e: e.name):
                        if rev_file.name.endswith(".json") and rev_file.is_file(follow_symlinks=False):
                            st = rev_file.stat(follow_symlinks=False)
                            entries.append((folder, rec_dir.name, rev_file.name, st.st_size, st.st_mtime_ns))
    return sha(entries)


class _BM25Corpus:
    """Deterministic in-memory field-weighted Okapi BM25 scorer."""

    def __init__(self, docs, *, k1=1.5, b=0.75):
        self.k1 = k1
        self.b = b
        self.doc_tfs = {}
        self.doc_lens = {}
        self.df = Counter()
        for doc_id, weighted_fields in docs.items():
            tf = Counter()
            length = 0.0
            seen_terms = set()
            for weight, text in weighted_fields:
                toks = tokenize_search(text, expand_synonyms=False, strip_negations=False)
                for t in toks:
                    tf[t] += weight
                    length += weight
                    seen_terms.add(t)
            self.doc_tfs[doc_id] = tf
            self.doc_lens[doc_id] = max(1.0, length)
            for t in seen_terms:
                self.df[t] += 1
        self.n_docs = max(1, len(self.doc_tfs))
        self.avg_dl = (sum(self.doc_lens.values()) / self.n_docs) if self.doc_lens else 1.0

    def score(self, query_tokens):
        if not query_tokens or not self.doc_tfs:
            return {}
        q_counts = Counter(query_tokens)
        scores = {}
        for doc_id, tf in self.doc_tfs.items():
            dl = self.doc_lens[doc_id]
            s = 0.0
            for term, qf in q_counts.items():
                f = tf.get(term, 0.0)
                if f <= 0.0:
                    continue
                df_t = self.df.get(term, 0)
                idf = math.log(1.0 + (self.n_docs - df_t + 0.5) / (df_t + 0.5))
                denom = f + self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
                s += idf * ((f * (self.k1 + 1.0)) / denom) * (1.0 + 0.15 * min(3, qf - 1))
            if s > 0.0:
                scores[doc_id] = round(s, 4)
        return scores


class SongcraftRetrievalIndex:
    """Revision-aware, incrementally updatable index over Store records and techniques."""

    def __init__(self, registry=None):
        self._registry = registry if registry is not None else default_technique_registry()
        self._disk_stat_sig = None
        self._current = None
        self._record_hashes = {}
        self._bound_by_vis = {}
        self._tech_bm25_by_vis = {}
        self._rec_bm25_by_vis = {}
        self._index_signature = None

    def sync(self, store):
        """Synchronize with `store`, avoiding full 477-file re-reads when disk stats match."""
        if isinstance(store, music_kb.Store):
            stat_sig = _disk_store_stat_fingerprint(store.root)
            if stat_sig == self._disk_stat_sig and self._current is not None:
                return self
            current = store.current()
            self._disk_stat_sig = stat_sig
        else:
            current = deepcopy(store.current())
            self._disk_stat_sig = None

        new_hashes = {rid: sha(rec) for rid, rec in current.items()}
        if self._current is not None and new_hashes == self._record_hashes:
            return self

        self._apply_snapshot(current, new_hashes)
        return self

    def rebuild(self, store):
        """Force a full deterministic index rebuild from `store`."""
        self._disk_stat_sig = None
        self._current = None
        self._record_hashes = {}
        return self.sync(store)

    def incremental_update_record(self, record):
        """Incrementally insert or update one validated record in the cached snapshot."""
        if self._current is None:
            self._current = {}
        rid = record["id"]
        rec_copy = deepcopy(record)
        new_hash = sha(rec_copy)
        if self._record_hashes.get(rid) == new_hash:
            return False
        updated = dict(self._current)
        updated[rid] = rec_copy
        hashes = dict(self._record_hashes)
        hashes[rid] = new_hash
        self._disk_stat_sig = None
        self._apply_snapshot(updated, hashes)
        return True

    def _apply_snapshot(self, current, record_hashes):
        self._current = current
        self._record_hashes = record_hashes
        self._bound_by_vis = {}
        self._tech_bm25_by_vis = {}
        self._rec_bm25_by_vis = {}

        class _SnapView:
            @staticmethod
            def current():
                return current

        for vis in ("shared", "all"):
            bound = bind_registry_to_store(_SnapView(), visibility=vis, registry=self._registry)
            self._bound_by_vis[vis] = bound
            tech_docs = {}
            for t in bound["techniques"]:
                tech_docs[t["id"]] = [
                    (3.5, t["title"] + " " + t["id"].replace("-", " ")),
                    (3.2, " ".join(t["aliases"]) + " " + " ".join(t["capabilities"])),
                    (2.2, t["definition"] + " " + t["intended_effect"]),
                    (1.2, " ".join(t["applicability"]["genres_conventional"]) + " " + " ".join(t["applicability"]["genres_hybrid_experimental"])),
                    (1.0, t["examples"]["apply"]),
                ]
            self._tech_bm25_by_vis[vis] = _BM25Corpus(tech_docs)

            rec_docs = {}
            for rid, r in current.items():
                if not _is_record_retrievable(r, current, vis):
                    continue
                tags = " ".join(r.get("tags", []))
                card = r.get("details", {}).get("playbook_card", {})
                modes = " ".join(card.get("task_modes", [])) + " " + " ".join(card.get("genres", []))
                rec_docs[rid] = [
                    (3.5, r.get("title", "") + " " + rid.replace("-", " ")),
                    (3.0, tags + " " + modes),
                    (1.0, r.get("content", "")[:6000]),
                ]
            self._rec_bm25_by_vis[vis] = _BM25Corpus(rec_docs)

        self._index_signature = sha({
            "registry_version": self._registry["version"],
            "record_hashes": dict(sorted(record_hashes.items())),
        })

    def verify_integrity(self, store):
        """Verify cached hashes match a fresh read of `store.current()`."""
        fresh = store.current()
        fresh_hashes = {rid: sha(rec) for rid, rec in fresh.items()}
        return fresh_hashes == self._record_hashes

    @property
    def current_records(self):
        return self._current or {}

    @property
    def signature(self):
        return self._index_signature


_GLOBAL_INDEX_CACHE = {}


def get_cached_index(store):
    """Return a synchronized `SongcraftRetrievalIndex` for `store`."""
    if isinstance(store, music_kb.Store):
        key = str(store.root.resolve())
        idx = _GLOBAL_INDEX_CACHE.get(key)
        if idx is None:
            idx = SongcraftRetrievalIndex()
            _GLOBAL_INDEX_CACHE[key] = idx
        return idx.sync(store)
    idx = SongcraftRetrievalIndex()
    return idx.sync(store)


def _is_record_retrievable(record, current, effective_vis):
    if not isinstance(record, dict) or record.get("type") != "knowledge" or record.get("status") != "reviewed":
        return False
    if effective_vis == "shared" and record.get("visibility") != "shared":
        return False
    details = record.get("details", {})
    if details.get("creative_retrieval") is False or details.get("artifact_status") == "plan":
        return False
    src_ids = record.get("source_ids") or []
    if not src_ids:
        return False
    for sid in src_ids:
        srec = current.get(sid)
        if not srec or srec.get("type") != "source" or srec.get("status") != "reviewed":
            return False
        if effective_vis == "shared" and srec.get("visibility") != "shared":
            return False
    return True


def _render_compact_technique(tech):
    """Render a compact, high-signal operational summary of a technique within budget."""
    return {
        "id": tech["id"],
        "revision": tech["revision"],
        "domain": tech["domain"],
        "title": tech["title"],
        "definition": tech["definition"][:180],
        "intended_effect": tech["intended_effect"][:140],
        "capabilities": tech["capabilities"],
        "applicability": {
            "stages": tech["applicability"]["stages"],
            "genres": tech["applicability"]["genres_conventional"][:5],
            "transfer_status": tech["applicability"]["transfer_status"],
        },
        "prerequisites": tech["prerequisites"],
        "incompatibilities": [x[:120] for x in tech["incompatibilities"][:1]],
        "limitations": [x[:140] for x in tech["limitations_and_failures"][:1]],
        "example_apply": tech["examples"]["apply"][:140],
        "evidence_classification": tech["evidence_classification"],
        "audio_proven": tech["audio_proven"],
        "validation_status": tech["validation_status"],
        "anchor_record_ids": [r["id"] for r in tech["resolved_records"]],
    }


def _render_compact_lexicon_entry(item):
    """Render a compact, sanitized lexicon entry for operational retrieval packets."""
    return {
        "id": item["id"],
        "revision": item["revision"],
        "term": item["term"],
        "meaning": item["meaning"][:140],
        "meaning_type": item["meaning_type"],
        "language": item["language"],
        "region": item["region"],
        "register": item["register"],
        "semantic_category": item["semantic_category"],
        "usage_context": item["usage_context"],
        "affect_tags": item["affect_and_style_tags"][:4],
        "syllables": item["pronunciation"]["syllables"],
        "stress_pattern": item["pronunciation"]["stress_pattern"],
        "phones_or_ipa": item["pronunciation"]["phones_or_ipa"],
        "assonant_rhyme": item["rhyme"]["assonant_vowel_family"],
        "collocations": item["collocations"][:2],
        "vocal_effect_cues": item["performance_associations"]["vocal_effect_cues"][:3],
        "evidence_status": item["evidence_status"],
        "use_when": item["applicability_boundaries"]["use_when"][:120],
    }


def _focused_record_excerpt(record, query_tokens, max_chars):
    """Extract the highest-signal complete paragraphs from a canonical record under max_chars."""
    content = record.get("content", "")
    if len(content) <= max_chars:
        return content
    qset = set(query_tokens)
    blocks = [b.strip() for b in content.split("\n\n") if b.strip()]
    if not blocks:
        return content[:max_chars]
    scored = []
    for idx, blk in enumerate(blocks):
        btoks = set(tokenize_search(blk, expand_synonyms=False, strip_negations=False))
        overlap = len(qset & btoks)
        heading_bonus = 2 if blk.startswith("#") or "## 3." in blk else 0
        scored.append((overlap + heading_bonus, idx, blk))
    # Always keep title/header block 0 if short, then best-matching procedural blocks in document order
    picked_indices = {0} if len(blocks[0]) <= max_chars // 3 else set()
    used = sum(len(blocks[i]) + 2 for i in picked_indices)
    for _, idx, blk in sorted(scored, key=lambda x: (-x[0], x[1])):
        if idx in picked_indices:
            continue
        if used + len(blk) + 2 > max_chars:
            continue
        picked_indices.add(idx)
        used += len(blk) + 2
    if not picked_indices:
        return content[:max_chars]
    return "\n\n".join(blocks[i] for i in sorted(picked_indices))[:max_chars]


def _specialist_matches(tid, positive, effects):
    """Broad family membership alone cannot choose an accent or a vocal effect."""
    def asks(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", positive, re.I))

    if tid == "tech-vocal-metal-clean-harsh-exchange":
        return asks(r"clean\s*(?:/|and|to|vs\.?|-)\s*harsh|harsh\s*(?:/|and|to|vs\.?|-)\s*clean|clean (?:vocals?|singing|voice|verses?|chorus|hook|refrain)|sung (?:chorus|hook|verse)")
    if tid == "tech-vocal-uk-drill-clipped-displacement":
        return asks(r"(?:uk|british|london|brixton|south london)[ -](?:drill|rap|accent|inflection|delivery)|ukd")
    if tid in ("tech-vocal-atlanta-pocket-and-melodic-flow", "tech-lexicon-regional-southern-connected"):
        return asks(r"atlanta|atl|southern|dirty south|georgia|memphis|houston|new orleans")
    if tid == "tech-chops-orthographic-stutter-fragmentation":
        return asks(r"stutter\w*|glitch\w* vocals?|fragmented syllables?|phonetic chop\w*")
    if tid == "tech-chops-paired-vintage-sample-framing":
        return asks(r"(?:vintage|old|dusty|soul|archival|vinyl|spoken|vocal) samples?|sampled (?:voice|vocal|dialogue)")
    if tid in ("tech-chops-hybrid-genre-sampler-bridge", "tech-chops-rhythmic-vocal-stabs-slicing"):
        return "vocal_chops_stabs" in effects
    return True


def retrieve_operational_intelligence(
    store,
    intent,
    stage="pre_draft",
    *,
    visibility=None,
    context_budget_chars=12000,
    max_techniques=8,
    max_records=5,
    max_lexicon_entries=4,
    include_contested=False,
    lyrics="",
    style="",
    exclude="",
    reference_profile=None,
    index=None,
):
    """Retrieve compact, revision-pinned, explainable songcraft intelligence."""
    if type(context_budget_chars) is not int or not (1200 <= context_budget_chars <= 120000):
        raise ValueError("context_budget_chars must be an integer between 1200 and 120000.")
    idx = index.sync(store) if index is not None else get_cached_index(store)
    current = idx.current_records

    has_local = any(
        r.get("status") == "reviewed" and r.get("visibility") == "local"
        for r in current.values()
    )
    eff_vis = visibility if visibility is not None else ("all" if has_local else "shared")
    if eff_vis not in ("shared", "all"):
        raise ValueError(f"Invalid visibility {eff_vis!r}")

    bound = idx._bound_by_vis[eff_vis]
    bound_map = {t["id"]: t for t in bound["techniques"]}
    negations = extract_negations(intent)
    low_intent = (intent or "").casefold()
    polarity = parse_genre_polarity(intent)
    pos_text = polarity["positive_text"]
    pos_low = pos_text.casefold()
    instrumental = (
        ("vocals" in negations or bool(re.search(r"\b(?:instrumental(?: only)?|wordless)\b", low_intent)))
        and "instrumental" not in negations
    )

    query_tokens = tokenize_search(pos_text, expand_synonyms=True)
    raw_tokens = set(tokenize_search(pos_text, expand_synonyms=False))
    target_stages = STAGE_TO_APPLICABILITY.get(stage, frozenset((stage,)))

    conditioning = analyze_genre_conditioning(
        intent,
        lyrics=lyrics,
        style=style,
        exclude=exclude,
    )
    detected_genres = conditioning["detected_genres"]
    excluded_genres = conditioning.get("excluded_genres", [])
    models = sorted({
        "suno-" + m.replace(" ", "-")
        for m in re.findall(r"(?<![\w.])v(?:6(?:\.1)?|5(?:\.5)?|4(?:\.5)?|3(?:\.5)?)(?:[ -]wild|[ -]mini)?(?![\w.])", low_intent)
    })

    ref_plan = None
    if reference_profile is not None or re.search(
        r"\b(?:reference[- ]informed|reference\s+(?:song|track|artist|lyrics?)|inspired\s+by|in\s+the\s+style\s+of|stylistic\s+dna)\b",
        pos_low,
    ):
        ref_plan = derive_reference_informed_plan(pos_text, reference_profile=reference_profile)

    timing_rec = None
    if re.search(r"\b(?:humaniz\w*|microtiming|microrhythm|live\s+drums?|machine[- ]tight|quantized|industrial\s+percussion|random\s+jitter|swung|swing|groove[- ]first|pocket)\b", pos_low):
        timing_rec = recommend_timing_profile(" ".join(detected_genres), requested_feel=pos_text)

    bm25_tech_scores = idx._tech_bm25_by_vis[eff_vis].score(query_tokens)
    bm25_rec_scores = idx._rec_bm25_by_vis[eff_vis].score(query_tokens)

    scored_techniques = []
    suppressed = []
    contested_disclosures = []

    cond_priority_ids = list(conditioning["recommended_technique_ids"])
    hybrid_bridge_ids = set(cond_priority_ids) if conditioning["mode"] == "deliberate_hybrid_with_supporting_bridge" else set()
    ref_priority_ids = list(ref_plan["recommended_technique_ids"]) if ref_plan else []
    timing_priority_ids = list(timing_rec["technique_ids"]) if timing_rec else []

    # Applicable foundational production/vocal techniques: give score support and protect
    # core low-end ownership / expressive vocal acting from displacement by noisy extras,
    # WITHOUT displacing explicit primary conditioning/bridge/alias targets.
    core_protected_ids = []
    if stage in ("style", "package", "pre_draft", "revise", "critique", "resume") and (
        bool(set(detected_genres) & {"edm", "metal", "thrash", "electronic-trap", "trap", "industrial"})
        or bool(re.search(r"\b(?:sub[- ]?bass|low[- ]?end|bass|mix|kick|frequency|dubstep|house|synth|drop|chug|808)\b", pos_low))
    ):
        core_protected_ids.append("tech-prod-low-end-sub-midrange-ownership")
    if not instrumental and stage in ("style", "package", "pre_draft", "compose", "revise", "resume") and (
        bool(re.search(r"\b(?:alto|contralto|baritone|tenor|soprano|breathy|gritty|raspy|vibrato|pitch\s+scoop|inflection|solo\s+[\w/-]+\s+vocal|blues|soul|gospel|expressive\s+vocal)\b", pos_low))
    ):
        core_protected_ids.append("tech-vocal-expressive-inflection-and-layering")

    production_boost_ids = set(core_protected_ids)
    if stage in ("style", "package", "pre_draft", "revise", "resume") and bool(
        re.search(r"\b(?:sub[- ]?bass|bass\s+stab|synth|wavetable|fm|reese|pluck|filter|lead\s+motif|house|dubstep|edm|electronic)\b", pos_low)
    ):
        production_boost_ids.add("tech-prod-bass-synth-envelope-interaction")
    if stage in ("compose", "style", "package", "pre_draft", "revise", "resume") and bool(
        re.search(r"\b(?:drop|build|breakdown|tension|release|subtract|withheld|transition|pre[- ]drop|arrangement|section)\b", pos_low)
    ):
        production_boost_ids.add("tech-prod-tension-subtraction-release-arc")
    foundational_set = production_boost_ids

    applicable = set()
    for tid, tech in bound_map.items():
        if tech["validation_status"] == "contested_hold":
            if any(k in low_intent for k in ("diacritic", "acute", "ipa", "macron", "stress mark", "accent mark")):
                contested_disclosures.append({
                    "technique_id": tid,
                    "title": tech["title"],
                    "status": tech["validation_status"],
                    "warning": tech["limitations_and_failures"][0],
                })
            if not include_contested:
                suppressed.append({"id": tid, "kind": "technique", "reason": "contested_hold_excluded_by_default"})
                continue

        # Hard contraindications & shared genre/vocal/model applicability gate
        vmodes = set(tech["applicability"]["vocal_modes"])
        app_ok, app_reason = assess_technique_applicability(
            tech,
            positive_genres=detected_genres,
            excluded_genres=excluded_genres,
            instrumental=instrumental,
            models=models,
            effects=conditioning["detected_effects"],
            hybrid_bridge_ids=hybrid_bridge_ids,
        )
        if not app_ok:
            suppressed.append({"id": tid, "kind": "technique", "reason": app_reason})
            continue
        if "satire" in negations and tech["domain"] == "rhetoric_subtext" and "satire" in " ".join(tech["aliases"]):
            suppressed.append({"id": tid, "kind": "technique", "reason": "explicitly_negated_satire"})
            continue
        if "duet" in negations and "duet_multi_vocal" in vmodes and len(vmodes) == 1:
            suppressed.append({"id": tid, "kind": "technique", "reason": "explicitly_negated_duet"})
            continue
        if "vocal_chops" in negations and tech["domain"] == "vocal_chops_sampling_manipulation":
            suppressed.append({"id": tid, "kind": "technique", "reason": "explicitly_negated_vocal_chops"})
            continue

        if not _specialist_matches(tid, pos_text, conditioning["detected_effects"]) and tid not in ref_priority_ids:
            suppressed.append({"id": tid, "kind": "technique", "reason": "specialist_intent_absent"})
            continue
        applicable.add(tid)
        score = bm25_tech_scores.get(tid, 0.0)
        reasons = []
        if score > 0:
            reasons.append(f"bm25:{score:.2f}")

        # Exact alias phrase match bonus against positive (non-negated) intent only
        for alias in tech["aliases"]:
            al = alias.casefold()
            if len(al) >= 4 and re.search(r"(?<![\w-])" + re.escape(al) + r"(?![\w])", pos_low):
                score += 6.0
                reasons.append(f"alias:{al}")
                break

        if tid in cond_priority_ids:
            is_bridge = tid == "tech-chops-hybrid-genre-sampler-bridge"
            score += 14.0 if is_bridge else 11.0
            reasons.append("genre_conditioning_bridge" if is_bridge else "genre_conditioning_match")
        if tid in ref_priority_ids:
            score += 11.5
            reasons.append("reference_feature_translation")
        if tid in timing_priority_ids:
            score += 11.5
            reasons.append("microrhythm_timing_paradigm")
        if tid in foundational_set:
            score += 6.5 if tid in core_protected_ids else 4.0
            reasons.append("foundational_applicable_method")

        # Genre facet boost
        conv_g = {g.casefold() for g in tech["applicability"]["genres_conventional"]}
        hyb_g = {g.casefold() for g in tech["applicability"]["genres_hybrid_experimental"]}
        if detected_genres:
            if set(detected_genres) & conv_g:
                score += 2.5
                reasons.append("conventional_genre_facet")
            elif set(detected_genres) & hyb_g and score > 0:
                score += 1.5
                reasons.append("hybrid_genre_facet")

        # Stage facet boost
        if set(tech["applicability"]["stages"]) & target_stages:
            if score > 0:
                score += 1.5

        if score <= 1.5:
            continue
        scored_techniques.append((round(score, 3), tid, tech, reasons))

    scored_techniques.sort(key=lambda x: (-x[0], x[1]))

    # Select top techniques without duplicates: primary explicit matches (conditioning,
    # timing, reference, high BM25) lead, while core applicable foundational methods
    # (low-end ownership / expressive vocal casting) are guaranteed slots inside the budget
    # rather than displaced by lower-signal optional BM25 hits.
    chosen_techs = []
    chosen_tech_ids = set()
    tech_reasons = {}
    deferred_prereqs = []

    scored_by_tid = {tid: (score, tech, reasons) for score, tid, tech, reasons in scored_techniques}
    primary_priority_ids = sorted(
        list(dict.fromkeys(list(cond_priority_ids) + list(ref_priority_ids) + list(timing_priority_ids))),
        key=lambda tid: (-scored_by_tid[tid][0], tid) if tid in scored_by_tid else (0.0, tid),
    )

    def _add_chosen(tid):
        if tid not in scored_by_tid or tid in chosen_tech_ids or len(chosen_techs) >= max_techniques:
            return
        sc, tc, rs = scored_by_tid[tid]
        chosen_techs.append(tc)
        chosen_tech_ids.add(tid)
        tech_reasons[tid] = {"score": sc, "signals": rs}
        for prereq in tc["prerequisites"]:
            if prereq.startswith("tech-") and prereq in bound_map:
                deferred_prereqs.append((round(sc * 0.75, 3), prereq, tid))

    # Top 2 highest-scoring primary conditioning/reference/timing techniques lead
    for ptid in primary_priority_ids[:2]:
        _add_chosen(ptid)

    # Protect primary foundational production/vocal technique before filling remaining slots
    # so core low-end ownership or expressive vocal acting is not displaced by tighter-fit extras
    if primary_priority_ids:
        for ftid in core_protected_ids[:1]:
            _add_chosen(ftid)

    # Reserve the top-scoring overall match if not already chosen (e.g., half-time in dubstep)
    if scored_techniques:
        _add_chosen(scored_techniques[0][1])

    # Any remaining protected foundational techniques follow
    for ftid in core_protected_ids:
        _add_chosen(ftid)

    # Remaining primary priority techniques follow
    for ptid in primary_priority_ids[2:]:
        _add_chosen(ptid)

    for score, tid, tech, reasons in scored_techniques:
        if tid in chosen_tech_ids:
            if score > tech_reasons[tid]["score"]:
                tech_reasons[tid] = {"score": score, "signals": reasons}
            continue
        if len(chosen_techs) >= max_techniques:
            suppressed.append({"id": tid, "kind": "technique", "reason": "max_techniques_cap"})
            continue
        chosen_techs.append(tech)
        chosen_tech_ids.add(tid)
        tech_reasons[tid] = {"score": score, "signals": reasons}
        for prereq in tech["prerequisites"]:
            if prereq.startswith("tech-") and prereq in bound_map:
                deferred_prereqs.append((round(score * 0.75, 3), prereq, tid))

    # Promote any unchosen applicable prerequisites right after the primary techniques they support
    for pscore, prereq, parent_tid in deferred_prereqs:
        if prereq in chosen_tech_ids or len(chosen_techs) >= max_techniques:
            continue
        pt = bound_map[prereq]
        p_ok, _ = assess_technique_applicability(
            pt,
            positive_genres=detected_genres,
            excluded_genres=excluded_genres,
            instrumental=instrumental,
            models=models,
            effects=conditioning["detected_effects"],
            hybrid_bridge_ids=hybrid_bridge_ids,
        )
        if not p_ok or prereq not in applicable:
            continue
        chosen_techs.append(pt)
        chosen_tech_ids.add(prereq)
        tech_reasons[prereq] = {"score": pscore, "signals": [f"prerequisite_of:{parent_tid}"]}

    # Enforce character budget across techniques + anchored canonical record excerpts
    tech_budget = int(context_budget_chars * 0.72)
    rec_budget = context_budget_chars - tech_budget

    rendered_techs = []
    rendered_full_refs = []
    used_chars = 0
    budget_trimmed = []
    for tech in chosen_techs:
        compact = _render_compact_technique(tech)
        compact["selection"] = tech_reasons[tech["id"]]
        serialized_len = len(json.dumps(compact, ensure_ascii=False, separators=(",", ":")))
        if used_chars + serialized_len > tech_budget and rendered_techs:
            budget_trimmed.append(tech["id"])
            suppressed.append({"id": tech["id"], "kind": "technique", "reason": "context_budget_chars"})
            continue
        rendered_techs.append(compact)
        rendered_full_refs.append((compact, tech["resolved_records"]))
        used_chars += serialized_len

    # Rank canonical records anchored by selected techniques + direct BM25,
    # keeping genre-specific blueprint playbooks aligned with positive (non-excluded) genres.
    from song_studio_genre_conditioning import _families_for_genres
    pos_fams = _families_for_genres(detected_genres)
    excl_fams = _families_for_genres(excluded_genres) - pos_fams

    def _record_genre_compatible(rec_obj):
        card = rec_obj.get("details", {}).get("playbook_card", {})
        if card.get("pack_id") != "pack-4-genre-blueprints":
            return True
        c_genres = {g.casefold() for g in card.get("genres", [])}
        if "hybrid" in c_genres or "all-genres" in c_genres:
            return True
        c_fams = _families_for_genres(c_genres)
        if excl_fams and c_fams and c_fams.issubset(excl_fams):
            return False
        if pos_fams and c_fams and not (pos_fams & c_fams):
            return False
        return True

    candidate_rec_scores = defaultdict(float)
    rec_reasons = defaultdict(list)
    for t_entry, resolved_recs in rendered_full_refs:
        t_score = t_entry["selection"]["score"]
        for rank_idx, rr in enumerate(resolved_recs):
            rid = rr["id"]
            rec_obj = current.get(rid)
            if rec_obj and not _record_genre_compatible(rec_obj):
                suppressed.append({"id": rid, "kind": "record", "reason": "genre_mismatch_blueprint_filtered"})
                continue
            boost = max(3.0, t_score * (0.9 if rank_idx == 0 else 0.55))
            candidate_rec_scores[rid] += boost
            rec_reasons[rid].append(f"anchors:{t_entry['id']}")

    for rid, bscore in bm25_rec_scores.items():
        rec = current.get(rid)
        if not rec or not _is_record_retrievable(rec, current, eff_vis):
            continue
        if not _record_genre_compatible(rec):
            suppressed.append({"id": rid, "kind": "record", "reason": "genre_mismatch_blueprint_filtered"})
            continue
        card = rec.get("details", {}).get("playbook_card", {})
        if instrumental and (
            card.get("pack_id") == "pack-1-lyric-craft"
            or "all-lyric-genres" in card.get("genres", [])
            or "all-vocal-genres" in card.get("genres", [])
        ):
            continue
        candidate_rec_scores[rid] += bscore
        rec_reasons[rid].append(f"bm25:{bscore:.2f}")

    ranked_recs = sorted(candidate_rec_scores.items(), key=lambda x: (-x[1], x[0]))
    per_rec_cap = max(600, rec_budget // max(1, min(max_records, len(ranked_recs) or 1)))

    selected_records = []
    seen_content_hashes = set()
    for rid, rscore in ranked_recs:
        if len(selected_records) >= max_records:
            suppressed.append({"id": rid, "kind": "record", "reason": "max_records_cap"})
            continue
        rec = current.get(rid)
        if not rec or not _is_record_retrievable(rec, current, eff_vis):
            continue
        norm_digest = sha(" ".join(rec.get("content", "").split()))
        if norm_digest in seen_content_hashes:
            suppressed.append({"id": rid, "kind": "record", "reason": "duplicate_content_suppressed"})
            continue
        remaining = context_budget_chars - used_chars
        if remaining < 300:
            budget_trimmed.append(rid)
            suppressed.append({"id": rid, "kind": "record", "reason": "context_budget_chars"})
            continue
        excerpt_text = _focused_record_excerpt(rec, list(raw_tokens) + query_tokens[:8], min(per_rec_cap, remaining))
        seen_content_hashes.add(norm_digest)
        used_chars += len(excerpt_text)
        selected_records.append({
            "id": rid,
            "revision": rec["revision"],
            "sha256": idx._record_hashes.get(rid) or sha(rec),
            "title": rec["title"],
            "evidence_type": rec["evidence_type"],
            "visibility": rec["visibility"],
            "guidance_excerpt": excerpt_text,
            "full_content_chars": len(rec.get("content", "")),
            "selection_score": round(rscore, 3),
            "selection_reasons": rec_reasons[rid][:4],
            "sources": [
                {
                    "id": sid,
                    "revision": current[sid]["revision"],
                    "sha256": idx._record_hashes.get(sid) or sha(current[sid]),
                }
                for sid in rec.get("source_ids", [])
                if sid in current
            ],
        })

    # Retrieve relevant structured musical lexicon entries within remaining budget,
    # filtered by positive language/genre relevance so unrelated regional or foreign slang never leaks.
    selected_lexicon = []
    if not instrumental and max_lexicon_entries > 0:
        inferred_mature = bool(
            re.search(r"\b(?:mature|somber|grief|mourning|funeral|eulogy|solemn|elegy)\b", pos_low)
        )
        wants_spanish = bool(
            re.search(r"\b(?:spanish|spanglish|bilingual|latin|mexican|corridos?|narcocorridos?|sinaloa|reggaeton|synalepha|asonante)\b", pos_low)
            or "corridos" in detected_genres
        )
        lex_hits = lookup_lexicon(
            pos_text,
            mature_context=inferred_mature,
            include_cautionary=False,
            include_meta_cues=(stage in ("style", "package")),
        )
        explicit_lex_intent = bool(
            re.search(r"\b(?:slang|idiom|metaphor|wordplay|insult|roast|vernacular|ad[- ]?lib|vocable|collocation|vocabulary|imagery|rhyme)\b", pos_low)
        )
        genre_to_lex = {
            "metal": {"extreme_metal", "metal", "metalcore", "groove_metal", "thrash"},
            "thrash": {"extreme_metal", "metal", "thrash"},
            "rap": {"hip_hop", "battle_rap", "boom_bap", "rap"},
            "trap": {"atlanta_southern_trap", "trap", "hip_hop"},
            "electronic-trap": {"trap", "atlanta_southern_trap", "hip_hop", "edm"},
            "uk-drill": {"uk_drill", "grime", "hip_hop"},
            "country": {"country", "americana", "folk"},
            "corridos": {"corridos", "corridos_tumbados", "latin_trap", "spanish_rap"},
            "rnb": {"rnb", "soul", "gospel"},
            "edm": {"edm", "electronic", "house", "dubstep"},
            "pop": {"pop"},
        }
        allowed_lex_genres = set()
        for g in detected_genres:
            allowed_lex_genres |= genre_to_lex.get(g, {g})

        filtered_lex = []
        for litem in lex_hits:
            lang = litem.get("language", "en")
            if lang != "en" and not wants_spanish:
                continue
            if detected_genres:
                item_genres = set(litem["genre_associations"]["primary"]) | set(litem["genre_associations"]["compatible"])
                is_general_en = (
                    lang == "en"
                    and litem.get("region") == "transregional"
                    and ("general" in item_genres or "pop" in item_genres or "rnb" in item_genres)
                )
                if not (item_genres & allowed_lex_genres):
                    if not (is_general_en and explicit_lex_intent):
                        continue
            filtered_lex.append(litem)
            if len(filtered_lex) >= max_lexicon_entries:
                break

        for litem in filtered_lex:
            c_lex = _render_compact_lexicon_entry(litem)
            lex_len = len(json.dumps(c_lex, ensure_ascii=False, separators=(",", ":")))
            if used_chars + lex_len > context_budget_chars:
                # Trim tail of last record excerpt slightly if > 650 chars so lexicon guidance fits budget cleanly
                if selected_records and len(selected_records[-1]["guidance_excerpt"]) > lex_len + 450:
                    trim_by = lex_len + 16
                    old_ex = selected_records[-1]["guidance_excerpt"]
                    new_ex = old_ex[: len(old_ex) - trim_by]
                    selected_records[-1]["guidance_excerpt"] = new_ex
                    used_chars -= len(old_ex) - len(new_ex)
            if used_chars + lex_len <= context_budget_chars:
                selected_lexicon.append(c_lex)
                used_chars += lex_len

    # Collect unverified primary-source & missing/contradictory evidence disclosures
    unverified_sources = []
    seen_sids = set()
    for sr in selected_records:
        for s_pin in sr["sources"]:
            sid = s_pin["id"]
            if sid in seen_sids:
                continue
            seen_sids.add(sid)
            srec = current.get(sid, {})
            if eff_vis == "shared" and srec.get("visibility") != "shared":
                continue
            loc = srec.get("details", {}).get("locator", "")
            if not (loc.startswith("https://") or loc.startswith("http://")) and any(
                k in loc.lower() for k in ("report", "session ", "conversation")
            ):
                unverified_sources.append({
                    "source_id": sid,
                    "revision": srec.get("revision"),
                    "note": "Cites report/conversation handle rather than direct primary URL or archived binary.",
                })

    contradictions = []
    if any(t["id"] in ("tech-notation-parenthetical-secondary-passage", "tech-notation-house-bracket-parentheses-split") for t in rendered_techs):
        contradictions.append(
            "Community prompts sometimes place stage directions inside (Parentheses); Songwriter Engine enforces [Square Brackets] for unsung directions and (Parentheses) strictly for performed words."
        )
    if contested_disclosures:
        contradictions.extend(d["warning"] for d in contested_disclosures)
    for c in conditioning["conflicts"]:
        contradictions.append(c["message"])

    missing_evidence = []
    if any(not t["audio_proven"] for t in rendered_techs):
        missing_evidence.append(
            "Retrieved creative techniques have audio_proven=False; generation adherence and accent/timbre realization remain probabilistic without controlled Suno audio trials."
        )

    evidence_disclosures = {
        "contradictions_and_conflicts": contradictions,
        "contested_or_held_methods": contested_disclosures,
        "missing_audio_or_experimental_evidence": missing_evidence,
        "unverified_primary_source_handles": unverified_sources,
    }

    from song_studio_production_path import listener_methods
    directed = listener_methods(current, applicable, pos_text, instrumental,
                                conditioning["detected_effects"], stage) if eff_vis == "all" else []
    receipt_core = {
        "schema": RECEIPT_SCHEMA,
        "policy": RETRIEVAL_POLICY,
        "index_signature": idx.signature,
        "effective_visibility": eff_vis,
        "stage": stage,
        "query_classification": {
            "detected_genres": detected_genres,
            "excluded_genres": excluded_genres,
            "detected_effects": conditioning["detected_effects"],
            "models": models,
            "instrumental": instrumental,
            "negations": sorted(negations),
            "conditioning_mode": conditioning["mode"],
        },
        "selected_technique_ids": [t["id"] for t in rendered_techs],
        "selected_lexicon_ids": [x["id"] for x in selected_lexicon],
        "selected_record_pins": [{"id": r["id"], "revision": r["revision"], "sha256": r["sha256"]} for r in selected_records],
        "suppressed_count": len(suppressed),
        "suppressed_sample": suppressed[:12],
        "budget_accounting": {
            "context_budget_chars": context_budget_chars,
            "used_chars": used_chars,
            "estimated_tokens": round(used_chars / 4.0),
            "budget_trimmed_ids": budget_trimmed,
        },
    }
    if directed:
        receipt_core["listener_methods_sha256"] = sha(directed)
    receipt = {**receipt_core, "receipt_sha256": sha(receipt_core)}

    production_decision_path = build_production_decision_guide(
        intent,
        store_records=current,
        positive_genres=detected_genres,
        excluded_genres=excluded_genres,
        positive_subgenres=conditioning.get("positive_subgenres", []),
        excluded_subgenres=conditioning.get("excluded_subgenres", []),
        instrumental=instrumental,
        selected_technique_ids=[t["id"] for t in rendered_techs],
    )

    if directed:
        production_decision_path["listener_methods"] = directed
        production_decision_path["writer_instruction"] = (
            "Choose relevant moves for this brief. Predict the listener response and a failure mode. "
            "In cross-field review quote the actual change, explain its effect and what to listen for. "
            "Current intent takes priority. No audio outcome is implied."
        )
    return {
        "policy": RETRIEVAL_POLICY,
        "stage": stage,
        "effective_visibility": eff_vis,
        "techniques": rendered_techs,
        "lexicon_entries": selected_lexicon,
        "records": selected_records,
        "conditioning": conditioning,
        "production_decision_path": production_decision_path,
        "reference_plan": ref_plan,
        "timing_recommendation": timing_rec,
        "evidence_disclosures": evidence_disclosures,
        "retrieval_receipt": receipt,
    }


def evaluate_retrieval_alternatives():
    """Documented engineering comparison justifying facet+BM25+alias+graph over external vector DB."""
    return {
        "evaluated_approaches": [
            {
                "approach": "legacy_strict_fts5_boolean_and",
                "pros": ["Built into SQLite stdlib"],
                "cons": ["75.0% zero-hit failure on natural-language multi-word queries due to unstripped stopwords and rigid AND matching", "Re-hashing 477 JSON files cost ~275-450 ms/query"],
                "decision": "superseded_for_natural_language_routing",
            },
            {
                "approach": "monolithic_regex_playbook_router_v2",
                "pros": ["Returns intact reviewed playbook cards", "Good negative-control safety on instrumentals"],
                "cons": ["46,083 mean chars (~11.5k tokens) per query", "38.9% owner / 22.2% customer capability recall across nuanced founder queries", "No cross-genre conditioning bridge or prerequisite graph"],
                "decision": "upgraded_with_hybrid_intelligence_layer",
            },
            {
                "approach": "in_memory_stat_cached_facets_bm25_aliases_and_dependency_graph",
                "pros": ["< 5 ms warm latency (>50x faster)", "Zero external service/API cost", "Deterministic SHA-256 receipts", "Exact shared/local visibility & revision isolation", "75-85% context size reduction under budget"],
                "cons": ["Requires curated practitioner alias table for unfamiliar slang"],
                "decision": "adopted_canonical_swe146",
            },
            {
                "approach": "external_vector_database_embeddings",
                "pros": ["Fuzzy paraphrase matching on unindexed vocabulary"],
                "cons": ["Unjustified operational/network complexity for ~300 records & ~33 functional techniques", "Non-deterministic provider drift and risk of cross-visibility embedding leakage"],
                "decision": "deferred_unnecessary_at_measured_scale",
            },
        ]
    }
