"""Isolated customer songwriting workspace storage and execution boundary.

Derives workspace identity strictly from a server-verified customer Principal,
provisions clean song-empty workspaces in separate customer storage from the
approved sanitized method seed, and never accesses or clones owner data.
"""
from contextlib import closing, contextmanager
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading

from song_studio import bounded, now, sha
from song_studio_customer_policy import ID, Principal
from song_studio_customer_seed import (
    CustomerSeedUnavailableError,
    build_clean_customer_bundle,
    build_current_shared_release,
    build_customer_bundle_from_release,
)
from song_studio_host_store import READS, WRITES, bounded_bundle, export_workspace, materialize
from song_studio_knowledge_updates import (
    SharedKnowledgeUpdateError,
    apply_shared_release_to_bundle,
    release_already_satisfied,
    validate_shared_release,
)
from song_studio_managed_breakdown import (
    BreakdownConflictError,
    BreakdownInputError,
    dispatch_breakdown_action,
    summarize_run_breakdown,
)
from song_studio_managed_vocal import (
    VocalConflictError,
    VocalInputError,
    dispatch_vocal_action,
    summarize_run_vocal,
)

HEX32 = re.compile(r"^[a-f0-9]{32}$")
ALLOWED_STUDIO_OPS = READS | WRITES


class CustomerInputError(ValueError):
    """Invalid customer request payload (HTTP 400)."""


class CustomerNotFoundError(LookupError):
    """Requested song does not exist in this customer's workspace (HTTP 404)."""


class CustomerConflictError(ValueError):
    """Stale revision, request conflict, or out-of-date take (HTTP 409)."""


def _derive_expected_workspace_key(account_id):
    return hashlib.sha256(("songwriterengine:workspace:v1\0" + account_id).encode("utf-8")).hexdigest()


def _sanitize_candidate_for_customer(cand):
    """Strip backstage stage hashes, background receipts, and raw review actions."""
    draft = cand.get("draft") or {}
    clean_draft = {
        k: draft.get(k, "")
        for k in ("title", "lyrics", "style", "exclude", "revision_note", "branch", "model")
    }
    clean_draft["parent_candidate_id"] = draft.get("parent_candidate_id")
    if "arrangement_note" in draft:
        clean_draft["arrangement_note"] = draft["arrangement_note"]
    if isinstance(draft.get("breakdown_execution"), dict):
        bd = draft["breakdown_execution"]
        clean_draft["breakdown_execution"] = {
            "planned_seconds": bd.get("planned_seconds"),
            "bars": bd.get("bars"),
            "receipt": {"inputs": deepcopy(bd.get("receipt", {}).get("inputs", {}))},
        }
    if isinstance(draft.get("vocal_execution"), dict):
        vd = draft["vocal_execution"]
        vr = vd.get("validation_receipt", {})
        clean_receipt = {
            "cast_type": vr.get("cast_type"),
            "single_singer_multi_mode": bool(vr.get("single_singer_multi_mode")),
        }
        if isinstance(vr.get("preset_selection"), dict):
            clean_receipt["preset_selection"] = deepcopy(vr["preset_selection"])
        clean_draft["vocal_execution"] = {"validation_receipt": clean_receipt}
    return {
        "candidate_id": cand["candidate_id"],
        "package_sha256": cand["package_sha256"],
        "draft": clean_draft,
    }


def _sanitize_run_for_customer(raw_run):
    """Return strictly creator-facing song state with zero internal method records."""
    manifest = raw_run["manifest"]
    allowed_event_kinds = {"working_copy_saved", "candidate_checked", "history_visibility"}
    clean_events = []
    for ev in raw_run.get("events") or ():
        kind = ev.get("kind")
        if kind not in allowed_event_kinds:
            continue
        data = ev.get("data") or {}
        if kind == "candidate_checked":
            data = {
                "candidate_id": data.get("candidate_id"),
                "package_sha256": data.get("package_sha256"),
                "pass": bool(data.get("pass")),
            }
        else:
            data = deepcopy(data)
        clean_events.append({"seq": ev["seq"], "kind": kind, "data": data, "at": ev.get("at", "")})

    return {
        "run_id": raw_run["run_id"],
        "manifest": {
            "mode": manifest.get("mode", "compose"),
            "brief": manifest.get("brief", ""),
        },
        "current": bool(raw_run.get("current")),
        "working_copy": deepcopy(raw_run["working_copy"]),
        "events": clean_events,
        "candidates": [_sanitize_candidate_for_customer(c) for c in (raw_run.get("candidates") or ())],
    }


class _TransactionalStudioView:
    """Adapter exposing bounded Studio operations within one locked customer transaction."""

    def __init__(self, studio):
        self._studio = studio

    def call(self, op, *args, **kwargs):
        if op not in ALLOWED_STUDIO_OPS:
            raise ValueError("Unsupported studio operation.")
        return getattr(self._studio, op)(*args, **kwargs)


class CustomerWorkspaces:
    """Separate multi-tenant customer workspace store keyed strictly by verified Principal."""

    def __init__(self, dsn_or_path, owner_hash, *, accounts=None, shared_release=None):
        if not dsn_or_path or not isinstance(owner_hash, str) or not ID.fullmatch(owner_hash):
            raise ValueError("Separate customer workspace storage and owner boundary required")
        self.owner_hash = owner_hash
        self.accounts = accounts
        self._custom_release = deepcopy(shared_release) if shared_release is not None else None
        self._validated_release = None
        self._sqlite_locks_guard = threading.Lock()
        self._sqlite_locks = {}

        if isinstance(dsn_or_path, Path):
            self._backend = "sqlite"
            self.sqlite_path = dsn_or_path.resolve()
            self.dsn = "sqlite:///" + self.sqlite_path.as_posix()
        elif isinstance(dsn_or_path, str) and dsn_or_path.startswith("sqlite:///"):
            raw_path = dsn_or_path[len("sqlite:///"):]
            if not raw_path or raw_path == ":memory:":
                raise ValueError("Durable customer workspace database file required")
            self._backend = "sqlite"
            self.sqlite_path = Path(raw_path).resolve()
            self.dsn = "sqlite:///" + self.sqlite_path.as_posix()
        elif isinstance(dsn_or_path, str) and dsn_or_path.startswith(("postgresql://", "postgres://")):
            self._backend = "postgres"
            self.sqlite_path = None
            self.dsn = dsn_or_path
        else:
            raise ValueError("Unsupported customer workspace storage target")

    def _verify_principal(self, principal):
        if (
            not isinstance(principal, Principal)
            or not isinstance(principal.account_id, str)
            or not isinstance(principal.workspace_key, str)
            or not ID.fullmatch(principal.account_id)
            or not ID.fullmatch(principal.workspace_key)
            or self.owner_hash in (principal.account_id, principal.workspace_key)
            or _derive_expected_workspace_key(principal.account_id) != principal.workspace_key
        ):
            raise PermissionError("Customer workspace access denied.")
        return principal

    def _account_lock(self, workspace_key):
        with self._sqlite_locks_guard:
            lock = self._sqlite_locks.get(workspace_key)
            if lock is None:
                lock = threading.RLock()
                self._sqlite_locks[workspace_key] = lock
            return lock

    def _active_release(self):
        if self._validated_release is not None:
            return self._validated_release
        if self._custom_release is not None:
            try:
                self._validated_release = validate_shared_release(self._custom_release)
            except SharedKnowledgeUpdateError as exc:
                raise CustomerSeedUnavailableError(str(exc)) from exc
            return self._validated_release
        self._validated_release = build_current_shared_release()
        return self._validated_release

    def _new_seed_bundle(self):
        if self._custom_release is None:
            return build_clean_customer_bundle()
        return build_customer_bundle_from_release(self._active_release())

    def preset_catalog(self):
        return deepcopy(self._active_release()["preset_catalog"])

    def initialize(self):
        # Fail closed early if the approved sanitized seed or custom shared release cannot be constructed.
        self._new_seed_bundle()
        if self._backend == "postgres":
            import psycopg
            with psycopg.connect(self.dsn, connect_timeout=5) as c:
                c.execute("SET LOCAL statement_timeout = '15s'")
                self._ensure_pg_schema(c)
        else:
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.sqlite_path, timeout=15)) as c:
                self._ensure_sqlite_schema(c)
                c.commit()

    @staticmethod
    def _ensure_pg_schema(c):
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('swe:customer-workspace-schema:v1', 0))")
        c.execute(
            """CREATE TABLE IF NOT EXISTS swe_customer_workspace (
                account_id text PRIMARY KEY CHECK(account_id ~ '^[a-f0-9]{64}$'),
                workspace_key text UNIQUE NOT NULL CHECK(workspace_key ~ '^[a-f0-9]{64}$'),
                snapshot jsonb NOT NULL,
                sha256 text NOT NULL CHECK(sha256 ~ '^[a-f0-9]{64}$'),
                created_at timestamptz NOT NULL DEFAULT now(),
                updated_at timestamptz NOT NULL DEFAULT now()
            )"""
        )

    @staticmethod
    def _ensure_sqlite_schema(c):
        c.execute("PRAGMA journal_mode=WAL")
        c.execute(
            """CREATE TABLE IF NOT EXISTS swe_customer_workspace (
                account_id TEXT PRIMARY KEY,
                workspace_key TEXT UNIQUE NOT NULL,
                snapshot TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )

    @contextmanager
    def _workspace_bundle_tx(self, principal, *, write=False):
        p = self._verify_principal(principal)
        if self.accounts is not None:
            reg = self.accounts.register(p)
            if (reg.account_id, reg.workspace_key) != (p.account_id, p.workspace_key):
                raise PermissionError("Customer account binding mismatch.")

        if self._backend == "postgres":
            import psycopg
            from psycopg.types.json import Jsonb

            with psycopg.connect(self.dsn, connect_timeout=5) as c:
                c.execute("SET LOCAL statement_timeout = '30s'")
                self._ensure_pg_schema(c)
                c.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                    ("swe:customer-ws:v1:" + p.workspace_key,),
                )
                row = c.execute(
                    "SELECT account_id, workspace_key, snapshot, sha256 FROM swe_customer_workspace WHERE account_id = %s FOR UPDATE",
                    (p.account_id,),
                ).fetchone()
                created = False
                if row is None:
                    seed = self._new_seed_bundle()
                    seed_sha = sha(seed)
                    c.execute(
                        "INSERT INTO swe_customer_workspace(account_id, workspace_key, snapshot, sha256) VALUES(%s, %s, %s, %s)",
                        (p.account_id, p.workspace_key, Jsonb(seed), seed_sha),
                    )
                    bundle = seed
                    created = True
                else:
                    if (row[0], row[1]) != (p.account_id, p.workspace_key):
                        raise PermissionError("Customer workspace binding mismatch.")
                    if sha(row[2]) != row[3]:
                        raise RuntimeError("Customer workspace checksum mismatch.")
                    bundle = bounded_bundle(row[2])

                holder = {"bundle": bundle, "created": created}
                yield holder

                if write and holder["bundle"] is not bundle:
                    updated = bounded_bundle(holder["bundle"])
                    c.execute(
                        "UPDATE swe_customer_workspace SET snapshot = %s, sha256 = %s, updated_at = now() WHERE account_id = %s AND workspace_key = %s",
                        (Jsonb(updated), sha(updated), p.account_id, p.workspace_key),
                    )
        else:
            with self._account_lock(p.workspace_key):
                self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(self.sqlite_path, timeout=15, isolation_level=None)) as c:
                    c.row_factory = sqlite3.Row
                    self._ensure_sqlite_schema(c)
                    c.execute("BEGIN IMMEDIATE")
                    try:
                        row = c.execute(
                            "SELECT account_id, workspace_key, snapshot, sha256 FROM swe_customer_workspace WHERE account_id = ?",
                            (p.account_id,),
                        ).fetchone()
                        created = False
                        if row is None:
                            seed = self._new_seed_bundle()
                            seed_sha = sha(seed)
                            ts = now()
                            c.execute(
                                "INSERT INTO swe_customer_workspace VALUES(?, ?, ?, ?, ?, ?)",
                                (
                                    p.account_id,
                                    p.workspace_key,
                                    json.dumps(seed, ensure_ascii=False, separators=(",", ":")),
                                    seed_sha,
                                    ts,
                                    ts,
                                ),
                            )
                            bundle = seed
                            created = True
                        else:
                            if (row["account_id"], row["workspace_key"]) != (p.account_id, p.workspace_key):
                                raise PermissionError("Customer workspace binding mismatch.")
                            parsed = json.loads(row["snapshot"])
                            if sha(parsed) != row["sha256"]:
                                raise RuntimeError("Customer workspace checksum mismatch.")
                            bundle = bounded_bundle(parsed)

                        holder = {"bundle": bundle, "created": created}
                        yield holder

                        if write and holder["bundle"] is not bundle:
                            updated = bounded_bundle(holder["bundle"])
                            c.execute(
                                "UPDATE swe_customer_workspace SET snapshot = ?, sha256 = ?, updated_at = ? WHERE account_id = ? AND workspace_key = ?",
                                (
                                    json.dumps(updated, ensure_ascii=False, separators=(",", ":")),
                                    sha(updated),
                                    now(),
                                    p.account_id,
                                    p.workspace_key,
                                ),
                            )
                        c.commit()
                    except BaseException:
                        c.rollback()
                        raise

    @contextmanager
    def _locked_studio(self, principal, *, write=False):
        with self._workspace_bundle_tx(principal, write=write) as holder:
            with materialize(holder["bundle"]) as (root, store, studio):
                yield studio, holder
                if write:
                    holder["bundle"] = export_workspace(
                        root,
                        studio.db,
                        format_version="triple7-workspace/2",
                    )

    def ensure_workspace(self, principal):
        rel = self._active_release()
        with self._workspace_bundle_tx(principal, write=True) as holder:
            upgraded = False
            if not holder["created"] and not release_already_satisfied(holder["bundle"], rel):
                outcome = apply_shared_release_to_bundle(holder["bundle"], rel)
                if outcome["status"] == "updated":
                    holder["bundle"] = outcome["bundle"]
                    upgraded = True
            return {
                "created": holder["created"],
                "upgraded": upgraded,
                "release_version": rel["release_version"],
                "workspace_ready": True,
            }

    def apply_shared_update(self, principal, release):
        """Validate and apply a reviewed shared-method + preset-catalog release to one customer workspace.

        Rejects invalid, unsanitized, stale, or conflicting releases fail-closed
        without modifying existing songs, preset selections, or workspace history.
        """
        current_cat = self.preset_catalog()
        validated = validate_shared_release(release)
        with self._workspace_bundle_tx(principal, write=True) as holder:
            outcome = apply_shared_release_to_bundle(
                holder["bundle"],
                validated,
                current_preset_catalog=current_cat,
            )
            if outcome["status"] == "updated":
                holder["bundle"] = outcome["bundle"]
            self._custom_release = deepcopy(validated)
            self._validated_release = deepcopy(validated)
            return {
                "status": outcome["status"],
                "release_version": outcome["release_version"],
                "seed_id": outcome["seed_id"],
                "applied": outcome["applied"],
                "songs_preserved": outcome["songs_preserved"],
                "preset_catalog_version": validated["preset_catalog"]["catalog_version"],
            }

    def list_runs(self, principal, limit=100):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise CustomerInputError("Invalid song list limit.")
        with self._workspace_bundle_tx(principal, write=False) as holder:
            b = holder["bundle"]
            rows = sorted(b["songs"]["runs"], key=lambda r: r["created"], reverse=True)
            projects = {}
            for e in sorted(b["songs"]["events"], key=lambda e: e["seq"]):
                if e["kind"] == "working_copy_saved":
                    projects[e["run_id"]] = json.loads(e["data"])
            candidates = {}
            for c in sorted(b["songs"]["candidates"], key=lambda c: (c["created"], c["id"])):
                candidates[c["run_id"]] = json.loads(c["package"])
            result = []
            for r in rows[:limit]:
                m = json.loads(r["manifest"])
                proj = projects.get(r["id"], candidates.get(r["id"], {}))
                result.append(
                    {
                        "run_id": r["id"],
                        "created": r["created"],
                        "mode": m["mode"],
                        "brief": m["brief"][:160],
                        "title": proj.get("title", "Untitled song"),
                        "has_lyrics": bool(proj.get("lyrics", m.get("source", "")).strip()),
                        "has_style": bool(proj.get("style", "").strip()),
                        "updated_at": proj.get("updated_at") or r["created"],
                        "test_project": False,
                    }
                )
            return sorted(result, key=lambda r: r["updated_at"], reverse=True)

    @staticmethod
    def _require_run_exists(studio, run_id):
        if not isinstance(run_id, str) or not HEX32.fullmatch(run_id):
            raise CustomerInputError("Invalid song ID.")
        try:
            return studio.get_run(run_id)
        except ValueError as exc:
            if "unknown run" in str(exc):
                raise CustomerNotFoundError("Song not found.") from None
            raise

    def create_song(self, principal, request_id, title, brief, mode="compose"):
        if not isinstance(request_id, str) or not HEX32.fullmatch(request_id):
            raise CustomerInputError("Invalid song creation request.")
        if not isinstance(title, str) or not isinstance(brief, str):
            raise CustomerInputError("Invalid song details.")
        if mode not in ("compose", "instrumental"):
            raise CustomerInputError("Unsupported song mode.")
        clean_title = bounded(title, 200, "title").strip()
        clean_brief = bounded(brief, 8000, "brief").strip()

        with self._locked_studio(principal, write=True) as (studio, _):
            if mode == "compose":
                try:
                    out = studio.create_song(request_id, clean_title, clean_brief)
                except ValueError as exc:
                    if "conflict" in str(exc):
                        raise CustomerConflictError("Song creation request conflict.") from None
                    raise CustomerInputError("Invalid song creation request.") from None
                return {**out, "mode": "compose"}

            # Atomic instrumental breakdown song creation / idempotent replay inside the locked transaction.
            expected_save_sha = sha(
                {
                    "revision": 0,
                    "title": clean_title,
                    "lyrics": "",
                    "style": "",
                    "exclude": "",
                    "reference_notes": "",
                    "source_candidate_id": None,
                }
            )
            with closing(sqlite3.connect(studio.db)) as conn:
                run_ids = [r[0] for r in conn.execute("SELECT id FROM runs ORDER BY created DESC").fetchall()]
            for rid in run_ids:
                existing = studio.get_run(rid)
                for ev in existing["events"]:
                    kind = ev["kind"]
                    data = ev["data"]
                    if kind == "song_creation_receipt" and data.get("request_id") == request_id:
                        raise CustomerConflictError("Song creation request conflict.")
                    if kind == "working_copy_save_receipt" and data.get("request_id") == request_id:
                        if (
                            existing["manifest"].get("mode") != "instrumental"
                            or data.get("revision") != 1
                            or data.get("request_sha256") != expected_save_sha
                            or existing["manifest"].get("brief") != clean_brief
                            or existing["working_copy"].get("revision", 0) < 1
                        ):
                            raise CustomerConflictError("Song creation request conflict.")
                        return {"run_id": rid, "replayed": True, "mode": "instrumental"}

            started = studio.start(clean_brief, mode="instrumental")
            rid = started["run_id"]
            studio.save_working_copy(rid, 0, clean_title, "", "", "", "", None, request_id=request_id)
            return {"run_id": rid, "replayed": False, "mode": "instrumental"}

    def get_customer_run(self, principal, run_id):
        with self._locked_studio(principal, write=False) as (studio, _):
            raw = self._require_run_exists(studio, run_id)
            return _sanitize_run_for_customer(raw)

    def save_working_copy(
        self,
        principal,
        run_id,
        *,
        request_id,
        expected_revision,
        title,
        lyrics,
        style,
        exclude="",
        reference_notes="",
        source_candidate_id=None,
        arrangement_note=None,
    ):
        with self._locked_studio(principal, write=True) as (studio, _):
            self._require_run_exists(studio, run_id)
            try:
                kwargs = {"request_id": request_id}
                if arrangement_note is not None:
                    kwargs["arrangement_note"] = arrangement_note
                return studio.save_working_copy(
                    run_id,
                    expected_revision,
                    title,
                    lyrics,
                    style,
                    exclude,
                    reference_notes,
                    source_candidate_id,
                    **kwargs,
                )
            except ValueError as exc:
                msg = str(exc)
                if msg.startswith("Song changed elsewhere") or msg == "save request conflict":
                    raise CustomerConflictError("save conflict") from None
                raise CustomerInputError("invalid save request") from None

    def set_history_archived(self, principal, run_id, entry_ids, archived):
        with self._locked_studio(principal, write=True) as (studio, _):
            self._require_run_exists(studio, run_id)
            try:
                return studio.set_history_archived(run_id, entry_ids, archived)
            except ValueError as exc:
                raise CustomerInputError(str(exc) or "Invalid history selection.") from None

    def breakdown_state(self, principal, run_id):
        with self._locked_studio(principal, write=False) as (studio, _):
            raw = self._require_run_exists(studio, run_id)
            return summarize_run_breakdown(raw)

    def dispatch_breakdown(self, principal, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("run_id"), str):
            raise CustomerInputError("Invalid breakdown request.")
        with self._locked_studio(principal, write=True) as (studio, _):
            self._require_run_exists(studio, payload["run_id"])
            try:
                return dispatch_breakdown_action(_TransactionalStudioView(studio), payload)
            except BreakdownConflictError as exc:
                raise CustomerConflictError(str(exc)) from None
            except BreakdownInputError as exc:
                raise CustomerInputError(str(exc)) from None

    def vocal_state(self, principal, run_id):
        cat = self.preset_catalog()
        with self._locked_studio(principal, write=False) as (studio, _):
            raw = self._require_run_exists(studio, run_id)
            return summarize_run_vocal(raw, preset_catalog_data=cat)

    def dispatch_vocal(self, principal, payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("run_id"), str):
            raise CustomerInputError("Invalid vocal director request.")
        cat = self.preset_catalog()
        action = payload.get("action")
        is_write = action != "preview"
        with self._locked_studio(principal, write=is_write) as (studio, _):
            self._require_run_exists(studio, payload["run_id"])
            try:
                return dispatch_vocal_action(
                    _TransactionalStudioView(studio),
                    payload,
                    preset_catalog_data=cat,
                )
            except VocalConflictError as exc:
                raise CustomerConflictError(str(exc)) from None
            except VocalInputError as exc:
                raise CustomerInputError(str(exc)) from None
