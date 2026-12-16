"""Layered execution and reliability contract validators (synthetic reference).

Status: PROPOSED architecture with an EXECUTED synthetic test suite. Not
integrated into any production application. Python 3.12 standard library plus
``jsonschema`` (Draft 2020-12) when importable; a minimal fallback structural
engine is included and cross-checked against jsonschema by the tests.

Why layers
----------
A record that is *structurally valid* is not thereby true, complete, permitted
or accepted. Each condition below is owned by exactly one primary enforcement
layer, with a stable rule id, and is reported once by that layer. Later layers
skip records that failed structure, and semantic rules skip references that the
referential layer already reported as dangling, so one defect does not cascade
into many rule ids.

Where each kind of condition belongs (production placement)
-----------------------------------------------------------
* Parser (STR-003, STR-004): reject NaN/Infinity tokens and duplicate object
  keys *before* any schema runs; both silently change meaning after parsing.
* JSON Schema (STR-001, STR-002): context-free shape of a single record:
  types, required keys, closed objects (additionalProperties false), enums,
  id / sha256 / timestamp / relative-path patterns, and a root dispatcher on
  ``record_type`` so the root schema never accepts an arbitrary object.
  JSON Schema *can* express static numeric ranges and simple if/then presence
  rules; this reference keeps value ranges in the semantic layer so a single
  rule id owns each condition and the fixtures can show that shape alone
  accepts them. Production schemas should ALSO add ``minimum: 0`` etc. as
  cheap defence in depth.
* Typed models / semantic rules (SEM-*): cross-field invariants inside one
  record or one record plus its resolved parent: end >= start, min <= value
  <= max, "ok" receipts carry content, a compression task has metric, target
  and tolerance, budgets are finite, nonnegative and under a policy cap.
* DB constraints (REF-*): unique ids, foreign keys, no dangling references,
  acyclic parent chains, CHECK (x >= 0), append-only evidence tables,
  UNIQUE(run, stage, attempt_no). A closed-world bundle stands in for the DB.
* Workflow transitions (TRN-*): explicit allowed-transition tables enforced by
  the orchestrator with compare-and-set on the prior state; a capability may
  only be promoted one rung at a time (demotion is always allowed).
* Authorization policy (AUTH-*): who may approve which action; separation of
  duties (approver != requester) for elevated actions; default deny for
  unknown actions. Roles come ONLY from a trusted ``TrustContext`` supplied
  by the caller, never from the payload, so a bundle cannot self-assign roles.
* Evidence verification (EVD-*): evidence must be produced by a principal
  other than the claimant/executor, hold a verification role, carry an
  observed measurement and a hashed raw-output artifact, be about the cited
  subject, and pass. ``EvidenceVerifier`` recomputes sha256 from bytes on disk.
  Self-asserted booleans (validated / verified / tests_passed) are IGNORED as
  evidence; they only produce EVD-SELF-001 when unbacked.
* Requirement compliance (REQ-*) and external acceptance (ACC-*): whether the
  deliverable actually satisfies requirements is decided by external
  acceptance tests and a human acceptor. Validators can only check that the
  claim covers every requirement, cites qualifying evidence, measures metric
  requirements within tolerance, and binds an approved human acceptance to
  the exact deliverable hash.

Limits (also in README): the validator checks the *form, binding and declared
independence* of evidence. It cannot authenticate who really produced a
record; production needs signed attestations and kernel-owned identity.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping
from urllib.parse import urldefrag, urljoin

try:  # jsonschema is optional; the fallback engine covers the keyword subset used.
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    HAVE_JSONSCHEMA = True
except Exception:  # pragma: no cover - exercised only where jsonschema is absent
    HAVE_JSONSCHEMA = False

HERE = Path(__file__).resolve().parent
SCHEMA_DIR = HERE / "schemas"
SCHEMA_BASE = "https://contracts.invalid/aic/v1/"
BUNDLE_URI = SCHEMA_BASE + "bundle.schema.json"

RECORD_TYPES = (
    "task_contract",
    "context_packet",
    "agent_handoff",
    "skill_definition",
    "skill_execution",
    "approval_record",
    "evidence_record",
    "capability_state",
    "completion_claim",
    "provider_call_receipt",
    "workflow_run",
    "artifact",
)

LADDER = (
    "Proposed",
    "Documented",
    "Implemented",
    "Connected",
    "Tested",
    "Exercised_E2E",
    "User_accepted",
    "Deployed",
    "Production_verified",
)

# Evidence kind (and environment) each rung requires; Proposed needs none.
RUNG_EVIDENCE_KINDS = {
    "Documented": {"doc_inspection"},
    "Implemented": {"code_inspection"},
    "Connected": {"integration_probe"},
    "Tested": {"test_run"},
    "Exercised_E2E": {"e2e_run"},
    "User_accepted": {"user_acceptance"},
    "Deployed": {"deployment_probe"},
    "Production_verified": {"production_probe"},
}
RUNG_ENVIRONMENTS = {"Deployed": {"staging", "production"}, "Production_verified": {"production"}}

WORKFLOW_TRANSITIONS: dict[str | None, set[str]] = {
    None: {"pending"},
    "pending": {"running", "cancelled"},
    "running": {"complete", "failed", "cancelled"},
    "failed": {"running", "cancelled"},
    "complete": set(),
    "cancelled": set(),
}

VERIFICATION_ROLES = frozenset({"verifier", "reviewer", "acceptor", "prober", "ci"})
TRUNCATING_FINISH_REASONS = {"length", "max_tokens", "content_filter", "error"}
SENSITIVE_CLASSES = {"personal", "user_media"}

# --------------------------------------------------------------------------
# Rule registry: stable ids, owning layer, and production enforcement placement
# --------------------------------------------------------------------------
P, JS, TM, DB, WF, AZ, EV, AT = (
    "Parser",
    "JSON Schema",
    "Typed model",
    "DB constraint",
    "Workflow transition",
    "Authorization policy",
    "Evidence verifier",
    "External acceptance test",
)
ENFORCEMENT_LAYERS = (P, JS, TM, DB, WF, AZ, EV, AT)
LAYERS = ("structural", "referential", "semantic", "transition", "authorization", "evidence", "requirement", "acceptance")


@dataclass(frozen=True)
class Rule:
    rule_id: str
    layer: str
    primary: str
    also: str
    title: str


_RULE_ROWS = [
    ("STR-001", "structural", JS, "", "Record or bundle violates its JSON Schema (types, required keys, enums, patterns, closed objects)"),
    ("STR-002", "structural", JS, "", "Unknown record_type: no root-dispatcher branch matches"),
    ("STR-003", "structural", P, JS, "Non-finite number (NaN/Infinity/overflow) in payload"),
    ("STR-004", "structural", P, "", "Duplicate JSON object key (silent last-wins overwrite)"),
    ("SEM-BUDGET-001", "semantic", TM, DB + " CHECK >= 0", "Budget limit or spend negative or non-finite"),
    ("SEM-BUDGET-002", "semantic", AZ, TM + "; DB atomic reservation", "Budget above policy cap, or spend above limit"),
    ("SEM-TASK-001", "semantic", TM, "", "Task intent empty: blank objective, no requirements, or blank requirement statement"),
    ("SEM-TASK-002", "semantic", TM, DB + " FK + UNIQUE(task, revision)", "Revision lineage broken: revision > 1 without parent, revision 1 with parent, or parent not revision n-1"),
    ("SEM-TASK-003", "semantic", TM, JS + " (static ranges only)", "Parameter value outside its declared [min, max], or min > max"),
    ("SEM-TASK-004", "semantic", TM, JS + " if/then (presence only)", "Compression task lacks measurable metric name, target in (0,1) and tolerance in (0,1)"),
    ("SEM-CTX-001", "semantic", TM, DB, "Context manifest byte accounting inconsistent (negative bytes or total != sum)"),
    ("SEM-CTX-002", "semantic", TM, AZ, "Delivered context exceeds its byte budget"),
    ("SEM-CTX-003", "semantic", TM, WF + " (refresh before dispatch)", "Context item stale (age > max_age_seconds) or retrieved after assembly"),
    ("SEM-CTX-004", "semantic", TM, DB + " UNIQUE", "Duplicate item_id in context manifest"),
    ("SEM-HANDOFF-001", "semantic", TM, "", "Handoff from an agent to itself"),
    ("SEM-SKILL-001", "semantic", TM, AZ, "Side-effecting skill lacks an approval gate, or skill has no independent validator"),
    ("SEM-SKILL-002", "semantic", TM, "", "Required skill input missing or blank"),
    ("SEM-SKILL-003", "semantic", TM, WF, "Succeeded skill execution lacks outputs or check evidence"),
    ("SEM-TIME-001", "semantic", TM, "", "End timestamp precedes start timestamp"),
    ("SEM-RUN-001", "semantic", TM, WF, "Complete workflow lacks stages or a final output artifact"),
    ("SEM-RUN-002", "semantic", WF, TM, "Complete workflow contains a stage that is neither validated nor waived"),
    ("SEM-RUN-003", "semantic", TM, "", "Final output artifact was not produced by any stage"),
    ("SEM-STAGE-001", "semantic", TM, WF, "Validated or succeeded stage has zero attempts or zero outputs"),
    ("SEM-STAGE-002", "semantic", TM, WF, "Waived stage has no waiver approval reference"),
    ("SEM-RCPT-001", "semantic", TM, "", "Provider receipt classified ok without usable content (non-2xx, empty, no hash, or truncated)"),
    ("SEM-RCPT-002", "semantic", TM, DB + " CHECK >= 0", "Provider receipt latency, tokens or bytes negative or non-finite"),
    ("SEM-CONSENT-001", "semantic", AZ, TM, "Remote processing of personal or user-supplied media without a consent approval reference"),
    ("REF-001", "referential", DB, "", "Dangling reference: id does not resolve inside the bundle"),
    ("REF-002", "referential", DB, "", "Reference resolves to a record of the wrong type"),
    ("REF-003", "referential", DB, "", "Duplicate id within the bundle"),
    ("REF-004", "referential", DB, WF, "Cycle in a parent chain (handoffs or task revisions)"),
    ("REF-005", "referential", TM, DB, "Cross-record inconsistency (task mismatch, skill version mismatch)"),
    ("TRN-RUN-001", "transition", WF, DB, "Illegal workflow status transition"),
    ("TRN-CAP-001", "transition", WF, "", "Illegal capability rung transition (promotion skips a rung)"),
    ("TRN-HIST-001", "transition", WF, "", "Status history discontinuous, out of order, or not ending at the current state"),
    ("AUTH-001", "authorization", AZ, "", "Approver lacks a role permitted for the action"),
    ("AUTH-002", "authorization", AZ, "", "Approver equals requester for an elevated action (separation of duties)"),
    ("AUTH-003", "authorization", AZ, WF, "Approval missing, rejected, expired, or bound to a different action/subject where it is used"),
    ("AUTH-004", "authorization", AZ, "", "Principal not present in the trusted identity registry"),
    ("AUTH-005", "authorization", AZ, "", "Action not covered by the policy table (default deny)"),
    ("EVD-OBS-001", "evidence", EV, "", "Passing evidence lacks an observed measurement or a hashed raw-output artifact"),
    ("EVD-RESULT-001", "evidence", EV, "", "Cited evidence did not pass"),
    ("EVD-INDEP-001", "evidence", EV, AZ, "Evidence produced by the same principal whose work or claim it supports"),
    ("EVD-INDEP-002", "evidence", AZ, EV, "Evidence producer holds no verification role"),
    ("EVD-BIND-001", "evidence", EV, "", "Cited evidence is about a different subject (evidence laundering)"),
    ("EVD-STAGE-001", "evidence", EV, WF, "Validated stage cites no independent observed evidence"),
    ("EVD-SELF-001", "evidence", EV, "", "Self-asserted validated/verified/tests_passed flag not backed by independent evidence"),
    ("EVD-CAP-001", "evidence", EV, WF, "Capability rung lacks qualifying evidence for itself or a lower rung"),
    ("EVD-CAP-002", "evidence", EV, "", "Capability rung evidence has the wrong kind or environment"),
    ("EVD-HASH-001", "evidence", EV, "", "Artifact bytes on disk do not match the declared sha256"),
    ("EVD-HASH-002", "evidence", EV, DB, "Two records disagree about the same artifact's sha256 or bytes"),
    ("EVD-SIZE-001", "evidence", EV, "", "Artifact byte count on disk does not match the declared bytes"),
    ("EVD-FILE-001", "evidence", EV, "", "Artifact file missing where files are required"),
    ("EVD-PATH-001", "evidence", EV, JS, "Artifact path escapes the artifact root"),
    ("REQ-001", "requirement", TM, AT, "Requirement results do not cover the task's requirements exactly once"),
    ("REQ-002", "requirement", AT, WF, "Claim marked complete while a requirement is unmet/not_tested or no deliverable exists"),
    ("REQ-003", "requirement", EV, AT, "Requirement marked met without citing evidence"),
    ("REQ-004", "requirement", AT, EV, "Metric requirement lacks an independent measurement within target +/- tolerance"),
    ("REQ-005", "requirement", AZ, "", "Requirement waived without a waiver approval reference"),
    ("REQ-006", "requirement", WF, "", "Complete claim not bound to a complete run and its final output"),
    ("ACC-001", "acceptance", AT, AZ, "Completion requiring user acceptance lacks an approved acceptance bound to the exact deliverable hash"),
    ("ACC-002", "acceptance", AZ, AT, "Acceptance recorded by a non-human principal or one without the acceptor role"),
]
RULES: dict[str, Rule] = {row[0]: Rule(*row) for row in _RULE_ROWS}


def rules_table_markdown() -> str:
    """Markdown table of every rule (used to build README; tests check sync)."""
    lines = [
        "| Rule id | Layer | Condition | Primary enforcement | Defence in depth |",
        "|---|---|---|---|---|",
    ]
    for r in RULES.values():
        lines.append(f"| {r.rule_id} | {r.layer} | {r.title} | {r.primary} | {r.also or '-'} |")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Violations and reports
# --------------------------------------------------------------------------
@dataclass(frozen=True, order=True)
class Violation:
    rule_id: str
    record_id: str | None
    path: str
    message: str = field(compare=False)

    @property
    def layer(self) -> str:
        return RULES[self.rule_id].layer

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "layer": self.layer, "record_id": self.record_id, "path": self.path, "message": self.message}


@dataclass
class ValidationReport:
    violations: list[Violation]
    structural_ok: bool
    engine: str
    layers_run: tuple[str, ...]
    verified_artifacts: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations

    def rule_ids(self) -> set[str]:
        return {v.rule_id for v in self.violations}

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "structural_ok": self.structural_ok,
            "engine": self.engine,
            "layers_run": list(self.layers_run),
            "rule_ids": sorted(self.rule_ids()),
            "verified_artifacts": self.verified_artifacts,
            "violations": [v.to_dict() for v in self.violations],
        }


# --------------------------------------------------------------------------
# Trusted context: identity registry, policy table, budget caps, clock.
# Supplied by the caller (kernel), never read from the bundle.
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Principal:
    principal_id: str
    kind: str  # human | agent | service | kernel
    roles: frozenset


@dataclass(frozen=True)
class ActionPolicy:
    roles: frozenset
    elevated: bool  # elevated => approver must differ from requester


@dataclass(frozen=True)
class TrustContext:
    principals: Mapping[str, Principal]
    policy: Mapping[str, ActionPolicy]
    budget_caps: Mapping[str, float]
    now: datetime

    def roles(self, pid: str) -> frozenset | None:
        p = self.principals.get(pid)
        return None if p is None else p.roles

    def kind(self, pid: str) -> str | None:
        p = self.principals.get(pid)
        return None if p is None else p.kind


def _principal(pid: str, kind: str, *roles: str) -> tuple[str, Principal]:
    return pid, Principal(pid, kind, frozenset(roles))


SYNTHETIC_TRUST = TrustContext(
    principals=dict(
        [
            _principal("human:owner", "human", "owner", "approver", "acceptor", "data_owner", "release_manager"),
            _principal("human:reviewer", "human", "approver", "reviewer"),
            _principal("agent:planner", "agent", "planner", "executor"),
            _principal("agent:builder", "agent", "executor"),
            _principal("agent:verifier", "agent", "verifier", "executor"),
            _principal("service:ci", "service", "ci", "verifier"),
            _principal("service:prober", "service", "prober", "verifier"),
        ]
    ),
    policy={
        "waive_stage": ActionPolicy(frozenset({"approver"}), True),
        "waive_requirement": ActionPolicy(frozenset({"approver"}), True),
        "deploy": ActionPolicy(frozenset({"release_manager"}), True),
        "spend": ActionPolicy(frozenset({"owner"}), True),
        "external_write": ActionPolicy(frozenset({"owner"}), True),
        "accept_deliverable": ActionPolicy(frozenset({"acceptor"}), True),
        "consent_remote_processing": ActionPolicy(frozenset({"data_owner"}), False),
    },
    budget_caps={"usd": 1000.0, "tokens": 5_000_000, "seconds": 86_400, "calls": 10_000},
    now=datetime(2026, 11, 30, 23, 59, 0, tzinfo=timezone(timedelta(hours=-7))),
)


# --------------------------------------------------------------------------
# Parsing (parser layer): reject non-finite numbers and duplicate keys
# --------------------------------------------------------------------------
class _NonFinite(ValueError):
    pass


class _DuplicateKey(ValueError):
    pass


def _pairs_no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise _DuplicateKey(k)
        out[k] = v
    return out


def _reject_constant(token):
    raise _NonFinite(token)


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise _NonFinite(text)
    return value


def parse_bundle_text(text: str) -> tuple[Any, list[Violation]]:
    """Parse JSON text strictly. Returns (bundle or None, parser violations)."""
    try:
        data = json.loads(text, object_pairs_hook=_pairs_no_dupes, parse_constant=_reject_constant, parse_float=_finite_float)
        return data, []
    except _NonFinite as exc:
        return None, [Violation("STR-003", None, "", f"non-finite number token {exc.args[0]!r}")]
    except _DuplicateKey as exc:
        return None, [Violation("STR-004", None, "", f"duplicate object key {exc.args[0]!r}")]
    except json.JSONDecodeError as exc:
        return None, [Violation("STR-001", None, "", f"not valid JSON: {exc.msg} at line {exc.lineno}")]


# --------------------------------------------------------------------------
# Structural layer (JSON Schema 2020-12 with root dispatcher)
# --------------------------------------------------------------------------
_SCHEMA_STORE: dict[str, dict] | None = None
_JS_VALIDATOR = None


def load_schema_store(schema_dir: Path = SCHEMA_DIR) -> dict[str, dict]:
    global _SCHEMA_STORE
    if _SCHEMA_STORE is None or schema_dir != SCHEMA_DIR:
        store = {}
        for p in sorted(schema_dir.glob("*.schema.json")):
            schema = json.loads(p.read_text(encoding="utf-8"))
            store[schema["$id"]] = schema
        if schema_dir != SCHEMA_DIR:
            return store
        _SCHEMA_STORE = store
    return _SCHEMA_STORE


def _json_eq(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    return a == b


def _type_ok(x, t) -> bool:
    if isinstance(t, list):
        return any(_type_ok(x, one) for one in t)
    if t == "object":
        return isinstance(x, dict)
    if t == "array":
        return isinstance(x, list)
    if t == "string":
        return isinstance(x, str)
    if t == "null":
        return x is None
    if t == "boolean":
        return isinstance(x, bool)
    if t == "number":
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    if t == "integer":
        if isinstance(x, bool):
            return False
        return isinstance(x, int) or (isinstance(x, float) and x.is_integer())
    return False


class MiniSchemaValidator:
    """Fallback for the Draft 2020-12 keyword subset these schemas use.

    Supported: $ref (cross-document via $id store), type, const, enum,
    required, properties, additionalProperties, items, minItems, minLength,
    maxLength, pattern, minimum, maximum, allOf, if/then/else. Formats are
    not asserted (timestamps are constrained by pattern instead). Used only
    when jsonschema is unavailable, and cross-checked against it in tests.
    """

    def __init__(self, store: dict[str, dict]):
        self.store = store

    def iter_errors(self, instance) -> Iterator[tuple[tuple, str, str]]:
        yield from self._v(instance, self.store[BUNDLE_URI], BUNDLE_URI, ())

    def _resolve(self, base: str, ref: str):
        uri, frag = urldefrag(urljoin(base, ref))
        node = self.store[uri]
        if frag:
            for tok in frag.lstrip("/").split("/"):
                node = node[tok.replace("~1", "/").replace("~0", "~")]
        return node, uri

    def _v(self, x, s, base, path):
        if s is True:
            return
        if s is False:
            yield path, "false", "no value is allowed here"
            return
        if "$ref" in s:
            target, tbase = self._resolve(base, s["$ref"])
            yield from self._v(x, target, tbase, path)
        if "type" in s and not _type_ok(x, s["type"]):
            yield path, "type", f"value is not of type {s['type']}"
            return
        if "const" in s and not _json_eq(x, s["const"]):
            yield path, "const", f"value must equal {s['const']!r}"
        if "enum" in s and not any(_json_eq(x, e) for e in s["enum"]):
            yield path, "enum", "value is not one of the allowed enum values"
        if isinstance(x, str):
            if "minLength" in s and len(x) < s["minLength"]:
                yield path, "minLength", "string too short"
            if "maxLength" in s and len(x) > s["maxLength"]:
                yield path, "maxLength", "string too long"
            if "pattern" in s and not re.search(s["pattern"], x):
                yield path, "pattern", f"string does not match {s['pattern']}"
        if _type_ok(x, "number"):
            if "minimum" in s and x < s["minimum"]:
                yield path, "minimum", f"value below minimum {s['minimum']}"
            if "maximum" in s and x > s["maximum"]:
                yield path, "maximum", f"value above maximum {s['maximum']}"
        if isinstance(x, dict):
            for k in s.get("required", []):
                if k not in x:
                    yield path, "required", f"{k!r} is a required property"
            props = s.get("properties", {})
            for k, v in x.items():
                if k in props:
                    yield from self._v(v, props[k], base, path + (k,))
                elif "additionalProperties" in s:
                    ap = s["additionalProperties"]
                    if ap is False:
                        yield path, "additionalProperties", f"additional property {k!r} not allowed"
                    elif isinstance(ap, dict):
                        yield from self._v(v, ap, base, path + (k,))
        if isinstance(x, list):
            if "minItems" in s and len(x) < s["minItems"]:
                yield path, "minItems", "array too short"
            if "items" in s:
                for i, item in enumerate(x):
                    yield from self._v(item, s["items"], base, path + (i,))
        for sub in s.get("allOf", []):
            yield from self._v(x, sub, base, path)
        if "if" in s:
            matched = next(iter(self._v(x, s["if"], base, path)), None) is None
            if matched and "then" in s:
                yield from self._v(x, s["then"], base, path)
            if not matched and "else" in s:
                yield from self._v(x, s["else"], base, path)


def _jsonschema_validator():
    global _JS_VALIDATOR
    if _JS_VALIDATOR is None:
        store = load_schema_store()
        registry = Registry().with_resources([(uri, Resource.from_contents(s)) for uri, s in store.items()])
        # No retrieve function: unknown $refs raise instead of fetching remotely.
        _JS_VALIDATOR = Draft202012Validator(store[BUNDLE_URI], registry=registry)
    return _JS_VALIDATOR


def _schema_errors(bundle, engine: str) -> tuple[list[tuple[tuple, str, str]], str]:
    if engine == "auto":
        engine = "jsonschema" if HAVE_JSONSCHEMA else "mini"
    if engine == "jsonschema":
        if not HAVE_JSONSCHEMA:
            raise RuntimeError("jsonschema is not importable")
        errs = [(tuple(e.absolute_path), str(e.validator), e.message) for e in _jsonschema_validator().iter_errors(bundle)]
    elif engine == "mini":
        errs = list(MiniSchemaValidator(load_schema_store()).iter_errors(bundle))
    else:
        raise ValueError(f"unknown engine {engine!r}")
    return errs, engine


def structural_violations(bundle, engine: str = "auto") -> tuple[list[Violation], set[int], bool, str]:
    """Return (violations, indices of structurally invalid records, envelope_ok, engine)."""
    errs, used = _schema_errors(bundle, engine)
    violations: list[Violation] = []
    bad: set[int] = set()
    envelope_ok = True
    records = bundle.get("records") if isinstance(bundle, dict) else None
    for path, keyword, message in errs:
        if len(path) >= 2 and path[0] == "records" and isinstance(path[1], int) and isinstance(records, list):
            i = path[1]
            rec = records[i]
            rid = rec.get("id") if isinstance(rec, dict) and isinstance(rec.get("id"), str) else f"records[{i}]"
            sub = path[2:]
            rule = "STR-002" if (tuple(sub) == ("record_type",) and keyword == "enum") else "STR-001"
            violations.append(Violation(rule, rid, "/" + "/".join(map(str, sub)), message[:300]))
            bad.add(i)
        else:
            envelope_ok = False
            violations.append(Violation("STR-001", None, "/" + "/".join(map(str, path)), message[:300]))
    return sorted(set(violations)), bad, envelope_ok, used


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _blank(v) -> bool:
    return not isinstance(v, str) or not v.strip()


def _ts(s: str | None) -> datetime | None:
    if s is None:
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt if dt.tzinfo else None


def _iter_path(node, spec: str, ptr: str = ""):
    """Yield (json_pointer, value) for a spec like 'stages[*].attempts[*].receipt_id' or 'rung_evidence.*[*]'."""
    if not spec:
        yield ptr, node
        return
    head, _, rest = spec.partition(".")
    many = head.endswith("[*]")
    key = head[:-3] if many else head
    if not isinstance(node, dict):
        return
    children = list(node.items()) if key == "*" else ([(key, node[key])] if key in node else [])
    for k, child in children:
        p = f"{ptr}/{k}"
        if many:
            if isinstance(child, list):
                for i, item in enumerate(child):
                    yield from _iter_path(item, rest, f"{p}/{i}")
        else:
            yield from _iter_path(child, rest, p)


def _has_observation(ev: dict) -> bool:
    obs = ev.get("observation")
    if not isinstance(obs, dict) or _blank(obs.get("metric")):
        return False
    value = obs.get("value")
    if value is None or (isinstance(value, str) and not value.strip()):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return bool(ev.get("artifact_ids"))


@dataclass
class _Entry:
    rtype: str
    obj: dict
    ok: bool
    owner: str


# Reference fields: (path spec, allowed target types or None for any type)
REF_FIELDS: dict[str, list[tuple[str, tuple[str, ...] | None]]] = {
    "task_contract": [("parent_revision_id", ("task_contract",))],
    "context_packet": [("task_id", ("task_contract",)), ("manifest[*].artifact_id", ("artifact",))],
    "agent_handoff": [("task_id", ("task_contract",)), ("context_packet_id", ("context_packet",)), ("parent_handoff_id", ("agent_handoff",))],
    "skill_definition": [],
    "skill_execution": [
        ("skill_id", ("skill_definition",)),
        ("task_id", ("task_contract",)),
        ("output_artifact_ids[*]", ("artifact",)),
        ("evidence_ids[*]", ("evidence_record",)),
        ("approval_id", ("approval_record",)),
    ],
    "approval_record": [("subject_id", None)],
    "evidence_record": [("subject_id", None), ("artifact_ids[*]", ("artifact",))],
    "capability_state": [("rung_evidence.*[*]", ("evidence_record",))],
    "completion_claim": [
        ("task_id", ("task_contract",)),
        ("workflow_run_id", ("workflow_run",)),
        ("deliverable_artifact_ids[*]", ("artifact",)),
        ("requirement_results[*].evidence_ids[*]", ("evidence_record",)),
        ("requirement_results[*].waiver_approval_id", ("approval_record",)),
        ("acceptance_approval_id", ("approval_record",)),
    ],
    "provider_call_receipt": [("task_id", ("task_contract",)), ("content_artifact_id", ("artifact",)), ("consent_approval_id", ("approval_record",))],
    "workflow_run": [
        ("task_id", ("task_contract",)),
        ("final_output_artifact_id", ("artifact",)),
        ("stages[*].attempts[*].receipt_id", ("provider_call_receipt",)),
        ("stages[*].attempts[*].output_artifact_ids[*]", ("artifact",)),
        ("stages[*].output_artifact_ids[*]", ("artifact",)),
        ("stages[*].evidence_ids[*]", ("evidence_record",)),
        ("stages[*].waiver_approval_id", ("approval_record",)),
    ],
    "artifact": [],
}

PRINCIPAL_FIELDS: dict[str, list[str]] = {
    "task_contract": ["requested_by"],
    "context_packet": ["assembled_by"],
    "agent_handoff": ["from_agent", "to_agent"],
    "skill_execution": ["executor"],
    "approval_record": ["requested_by", "approved_by"],
    "evidence_record": ["produced_by"],
    "capability_state": ["claimed_by", "history[*].by"],
    "completion_claim": ["claimant"],
    "workflow_run": ["stages[*].executor"],
    "artifact": ["produced_by"],
}

PARENT_FIELDS = {"agent_handoff": "parent_handoff_id", "task_contract": "parent_revision_id"}


class _Ctx:
    def __init__(self, records: list, bad: set[int], trust: TrustContext):
        self.trust = trust
        self.violations: list[Violation] = []
        self.index: dict[str, _Entry] = {}
        self.records: list[dict] = []  # structurally valid records only
        self.dupes: list[tuple[str, str]] = []
        for i, r in enumerate(records):
            if not (isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("record_type"), str)):
                continue
            ok = i not in bad
            self._register(r["id"], _Entry(r["record_type"], r, ok, r["id"]))
            if ok:
                self.records.append(r)
                if r["record_type"] == "task_contract":
                    for q in r["intent"]["requirements"]:
                        self._register(q["req_id"], _Entry("requirement", q, ok, r["id"]))
                elif r["record_type"] == "workflow_run":
                    for s in r["stages"]:
                        self._register(s["stage_id"], _Entry("stage", s, ok, r["id"]))

    def _register(self, rid: str, entry: _Entry):
        if rid in self.index:
            self.dupes.append((rid, entry.owner))
        else:
            self.index[rid] = entry

    def add(self, rule_id: str, record_id: str | None, path: str, message: str):
        assert rule_id in RULES, rule_id
        self.violations.append(Violation(rule_id, record_id, path, message))

    def get(self, rid, rtype: str | None = None):
        e = self.index.get(rid) if isinstance(rid, str) else None
        if e is None or not e.ok or (rtype is not None and e.rtype != rtype):
            return None
        return e.obj

    def of_type(self, rtype: str) -> list[dict]:
        return [r for r in self.records if r["record_type"] == rtype]

    def expired(self, approval: dict) -> bool:
        exp = _ts(approval.get("expires_at"))
        return exp is not None and exp < self.trust.now


# --------------------------------------------------------------------------
# Referential layer
# --------------------------------------------------------------------------
def _referential(c: _Ctx):
    for rid, owner in c.dupes:
        c.add("REF-003", owner, "/id", f"id {rid!r} is defined more than once")
    for r in c.records:
        for spec, targets in REF_FIELDS[r["record_type"]]:
            for ptr, val in _iter_path(r, spec):
                if val is None:
                    continue
                e = c.index.get(val)
                if e is None:
                    c.add("REF-001", r["id"], ptr, f"{val!r} does not resolve")
                elif targets is not None and e.rtype not in targets:
                    c.add("REF-002", r["id"], ptr, f"{val!r} is a {e.rtype}, expected {'/'.join(targets)}")
    # cycles in parent chains
    reported: set[frozenset] = set()
    for rtype, fld in PARENT_FIELDS.items():
        for r in c.of_type(rtype):
            seen = [r["id"]]
            cur = c.get(r.get(fld), rtype)
            while cur is not None:
                if cur["id"] in seen:
                    cycle = frozenset(seen[seen.index(cur["id"]):])
                    if cycle not in reported:
                        reported.add(cycle)
                        c.add("REF-004", min(cycle), "/" + fld, f"parent cycle through {sorted(cycle)}")
                    break
                seen.append(cur["id"])
                cur = c.get(cur.get(fld), rtype)
    # cross-record consistency
    for h in c.of_type("agent_handoff"):
        pkt = c.get(h["context_packet_id"], "context_packet")
        if pkt is not None and pkt["task_id"] != h["task_id"]:
            c.add("REF-005", h["id"], "/context_packet_id", "context packet belongs to a different task")
    for x in c.of_type("skill_execution"):
        d = c.get(x["skill_id"], "skill_definition")
        if d is not None and d["version"] != x["skill_version"]:
            c.add("REF-005", x["id"], "/skill_version", f"executed version {x['skill_version']} != definition {d['version']}")
    for cl in c.of_type("completion_claim"):
        run = c.get(cl.get("workflow_run_id"), "workflow_run")
        if run is not None and run["task_id"] != cl["task_id"]:
            c.add("REF-005", cl["id"], "/workflow_run_id", "workflow run belongs to a different task")


# --------------------------------------------------------------------------
# Semantic layer (typed-model invariants)
# --------------------------------------------------------------------------
def _check_time(c: _Ctx, rid: str, ptr: str, start: str | None, end: str | None):
    s, e = _ts(start), _ts(end)
    if s is not None and e is not None and e < s:
        c.add("SEM-TIME-001", rid, ptr, "end precedes start")


def _sem_task(c: _Ctx, r: dict):
    rid, intent = r["id"], r["intent"]
    if _blank(intent["objective"]):
        c.add("SEM-TASK-001", rid, "/intent/objective", "objective is blank")
    if not intent["requirements"]:
        c.add("SEM-TASK-001", rid, "/intent/requirements", "no requirements stated")
    for i, q in enumerate(intent["requirements"]):
        if _blank(q["statement"]):
            c.add("SEM-TASK-001", rid, f"/intent/requirements/{i}/statement", "requirement statement is blank")
    rev, parent = r["revision"], r["parent_revision_id"]
    if rev > 1 and parent is None:
        c.add("SEM-TASK-002", rid, "/parent_revision_id", f"revision {rev} has no parent revision")
    elif rev == 1 and parent is not None:
        c.add("SEM-TASK-002", rid, "/parent_revision_id", "revision 1 must not have a parent")
    elif parent is not None:
        p = c.get(parent, "task_contract")
        if p is not None and p["revision"] != rev - 1:
            c.add("SEM-TASK-002", rid, "/parent_revision_id", f"parent is revision {p['revision']}, expected {rev - 1}")
    for i, p in enumerate(r["parameters"]):
        lo, hi, v = p["min"], p["max"], p["value"]
        if not all(_finite(x) for x in (lo, hi, v)) or lo > hi or not lo <= v <= hi:
            c.add("SEM-TASK-003", rid, f"/parameters/{i}", f"{p['name']}={v} outside declared [{lo}, {hi}]")
    b = r["budget"]
    limit, spent = b["limit"], b.get("spent")
    limit_ok = _finite(limit) and limit >= 0
    if not limit_ok:
        c.add("SEM-BUDGET-001", rid, "/budget/limit", f"budget limit {limit} is negative or non-finite")
    if spent is not None and not (_finite(spent) and spent >= 0):
        c.add("SEM-BUDGET-001", rid, "/budget/spent", f"budget spend {spent} is negative or non-finite")
    if limit_ok:
        cap = c.trust.budget_caps.get(b["unit"])
        if cap is not None and limit > cap:
            c.add("SEM-BUDGET-002", rid, "/budget/limit", f"limit {limit} exceeds policy cap {cap} {b['unit']}")
        if _finite(spent) and spent >= 0 and spent > limit:
            c.add("SEM-BUDGET-002", rid, "/budget/spent", f"spend {spent} exceeds limit {limit}")
    if r["kind"] == "compression":
        m = r["metric"] or {}
        missing = []
        if _blank(m.get("name")):
            missing.append("metric name")
        if not (_finite(m.get("target")) and 0 < m["target"] < 1):
            missing.append("target in (0,1)")
        if not (_finite(m.get("tolerance")) and 0 < m["tolerance"] < 1):
            missing.append("tolerance in (0,1)")
        if missing:
            c.add("SEM-TASK-004", rid, "/metric", "compression task lacks " + ", ".join(missing))


def _sem_context(c: _Ctx, r: dict):
    rid = r["id"]
    assembled = _ts(r["assembled_at"])
    total, negative, seen = 0, False, set()
    for i, it in enumerate(r["manifest"]):
        if it["bytes"] < 0:
            negative = True
        total += it["bytes"]
        if it["item_id"] in seen:
            c.add("SEM-CTX-004", rid, f"/manifest/{i}/item_id", f"duplicate item {it['item_id']!r}")
        seen.add(it["item_id"])
        retrieved = _ts(it["retrieved_at"])
        if assembled is not None and retrieved is not None:
            if retrieved > assembled:
                c.add("SEM-CTX-003", rid, f"/manifest/{i}/retrieved_at", "item retrieved after packet assembly")
            elif it["max_age_seconds"] < 0 or (assembled - retrieved).total_seconds() > it["max_age_seconds"]:
                age = int((assembled - retrieved).total_seconds())
                c.add("SEM-CTX-003", rid, f"/manifest/{i}", f"item is stale: age {age}s > max_age {it['max_age_seconds']}s")
    if negative or total != r["total_bytes"]:
        c.add("SEM-CTX-001", rid, "/total_bytes", f"declared total {r['total_bytes']} != sum of item bytes {total}")
    if r["budget_bytes"] < 0 or r["total_bytes"] > r["budget_bytes"]:
        c.add("SEM-CTX-002", rid, "/total_bytes", f"{r['total_bytes']} bytes exceeds budget {r['budget_bytes']}")


def _sem_handoff(c: _Ctx, r: dict):
    if r["from_agent"] == r["to_agent"]:
        c.add("SEM-HANDOFF-001", r["id"], "/to_agent", "handoff to self")


def _sem_skill_def(c: _Ctx, r: dict):
    if r["side_effects"] in ("write_external", "spend") and not r["required_approval_action"]:
        c.add("SEM-SKILL-001", r["id"], "/required_approval_action", f"side effect {r['side_effects']} has no approval gate")
    if not any(v["independent"] for v in r["validators"]):
        c.add("SEM-SKILL-001", r["id"], "/validators", "no independent validator declared")


def _sem_skill_exec(c: _Ctx, r: dict):
    rid = r["id"]
    d = c.get(r["skill_id"], "skill_definition")
    if d is not None:
        for name in d["required_inputs"]:
            v = r["inputs"].get(name)
            if v is None or (isinstance(v, str) and not v.strip()):
                c.add("SEM-SKILL-002", rid, f"/inputs/{name}", f"required input {name!r} missing or blank")
    if r["status"] == "succeeded":
        if not r["output_artifact_ids"]:
            c.add("SEM-SKILL-003", rid, "/output_artifact_ids", "succeeded without outputs")
        if not r["evidence_ids"]:
            c.add("SEM-SKILL-003", rid, "/evidence_ids", "succeeded without any check evidence")
    _check_time(c, rid, "/ended_at", r["started_at"], r["ended_at"])


def _sem_run(c: _Ctx, r: dict):
    rid, stages = r["id"], r["stages"]
    for i, s in enumerate(stages):
        p = f"/stages/{i}"
        if s["status"] in ("validated", "succeeded") and (not s["attempts"] or not s["output_artifact_ids"]):
            c.add("SEM-STAGE-001", rid, p, f"stage {s['stage_id']} is {s['status']} with {len(s['attempts'])} attempts and {len(s['output_artifact_ids'])} outputs")
        if s["status"] == "waived" and s["waiver_approval_id"] is None:
            c.add("SEM-STAGE-002", rid, p + "/waiver_approval_id", f"stage {s['stage_id']} waived without waiver approval")
        for j, a in enumerate(s["attempts"]):
            _check_time(c, rid, f"{p}/attempts/{j}/ended_at", a["started_at"], a["ended_at"])
    if r["status"] == "complete":
        fo = r["final_output_artifact_id"]
        if not stages or fo is None:
            c.add("SEM-RUN-001", rid, "/final_output_artifact_id", f"complete run with {len(stages)} stages and final output {fo!r}")
        for i, s in enumerate(stages):
            if s["status"] not in ("validated", "waived"):
                c.add("SEM-RUN-002", rid, f"/stages/{i}/status", f"stage {s['stage_id']} is {s['status']} in a complete run")
        if fo is not None and c.get(fo, "artifact") is not None:
            produced = {a for s in stages for a in s["output_artifact_ids"]}
            if fo not in produced:
                c.add("SEM-RUN-003", rid, "/final_output_artifact_id", "final output not produced by any stage")
    spent = r.get("budget_spent")
    if spent is not None:
        if not (_finite(spent) and spent >= 0):
            c.add("SEM-BUDGET-001", rid, "/budget_spent", f"run spend {spent} negative or non-finite")
        else:
            task = c.get(r["task_id"], "task_contract")
            limit = task["budget"]["limit"] if task else None
            if _finite(limit) and limit >= 0 and spent > limit:
                c.add("SEM-BUDGET-002", rid, "/budget_spent", f"run spend {spent} exceeds task limit {limit}")


def _sem_receipt(c: _Ctx, r: dict):
    rid = r["id"]
    if r["outcome"] == "ok":
        reasons = []
        if not 200 <= r["http_status"] < 300:
            reasons.append(f"http {r['http_status']}")
        if not (_finite(r["content_bytes"]) and r["content_bytes"] > 0):
            reasons.append("empty content")
        if r["content_sha256"] is None:
            reasons.append("no content hash")
        if r["finish_reason"] in TRUNCATING_FINISH_REASONS:
            reasons.append(f"finish_reason {r['finish_reason']}")
        if reasons:
            c.add("SEM-RCPT-001", rid, "/outcome", "classified ok but " + ", ".join(reasons))
    for f in ("latency_ms", "tokens_in", "tokens_out", "content_bytes"):
        if not (_finite(r[f]) and r[f] >= 0):
            c.add("SEM-RCPT-002", rid, "/" + f, f"{f}={r[f]} is negative or non-finite")
    if r["data_classification"] in SENSITIVE_CLASSES and r["processing_location"] == "remote" and r["consent_approval_id"] is None:
        c.add("SEM-CONSENT-001", rid, "/consent_approval_id", f"remote processing of {r['data_classification']} without consent")


_SEMANTIC = {
    "task_contract": _sem_task,
    "context_packet": _sem_context,
    "agent_handoff": _sem_handoff,
    "skill_definition": _sem_skill_def,
    "skill_execution": _sem_skill_exec,
    "workflow_run": _sem_run,
    "provider_call_receipt": _sem_receipt,
}


def _semantic(c: _Ctx):
    for r in c.records:
        fn = _SEMANTIC.get(r["record_type"])
        if fn:
            fn(c, r)


# --------------------------------------------------------------------------
# Transition layer
# --------------------------------------------------------------------------
def _cap_step_ok(a: str, b: str) -> bool:
    ia, ib = LADDER.index(a), LADDER.index(b)
    return ib == ia + 1 or ib < ia  # promote one rung, or demote any number


def _transition(c: _Ctx):
    for r in c.of_type("workflow_run"):
        rid, hist = r["id"], r["status_history"]
        if not hist:
            if r["status"] != "pending":
                c.add("TRN-HIST-001", rid, "/status_history", f"no history but status is {r['status']}")
            continue
        prev_to, prev_at = None, None
        for i, h in enumerate(hist):
            if h["from_status"] != prev_to:
                c.add("TRN-HIST-001", rid, f"/status_history/{i}", f"history discontinuous: from {h['from_status']} after {prev_to}")
            if h["to_status"] not in WORKFLOW_TRANSITIONS.get(h["from_status"], set()):
                c.add("TRN-RUN-001", rid, f"/status_history/{i}", f"illegal transition {h['from_status']} -> {h['to_status']}")
            at = _ts(h["at"])
            if prev_at is not None and at is not None and at < prev_at:
                c.add("TRN-HIST-001", rid, f"/status_history/{i}/at", "history out of time order")
            prev_to, prev_at = h["to_status"], at
        if prev_to != r["status"]:
            c.add("TRN-HIST-001", rid, "/status", f"history ends at {prev_to} but status is {r['status']}")
    for r in c.of_type("capability_state"):
        rid, hist = r["id"], r["history"]
        if not hist:
            if r["current_rung"] != "Proposed":
                c.add("TRN-HIST-001", rid, "/history", f"no history but rung is {r['current_rung']}")
            continue
        prev_to, prev_at = "Proposed", None
        for i, h in enumerate(hist):
            if h["from_rung"] != prev_to:
                c.add("TRN-HIST-001", rid, f"/history/{i}", f"history discontinuous: from {h['from_rung']} after {prev_to}")
            if not _cap_step_ok(h["from_rung"], h["to_rung"]):
                c.add("TRN-CAP-001", rid, f"/history/{i}", f"illegal rung transition {h['from_rung']} -> {h['to_rung']}")
            at = _ts(h["at"])
            if prev_at is not None and at is not None and at < prev_at:
                c.add("TRN-HIST-001", rid, f"/history/{i}/at", "history out of time order")
            prev_to, prev_at = h["to_rung"], at
        if prev_to != r["current_rung"]:
            c.add("TRN-HIST-001", rid, "/current_rung", f"history ends at {prev_to} but rung is {r['current_rung']}")


# --------------------------------------------------------------------------
# Authorization layer
# --------------------------------------------------------------------------
def _use_approval(c: _Ctx, rid: str, ptr: str, appr_id, action: str, subjects: set | None):
    a = c.get(appr_id, "approval_record")
    if a is None:
        return  # missing reference is owned by the semantic/referential rule
    problems = []
    if a["action"] != action:
        problems.append(f"action {a['action']!r} != required {action!r}")
    if a["decision"] != "approved":
        problems.append(f"decision is {a['decision']}")
    if subjects is not None and a["subject_id"] not in subjects:
        problems.append(f"subject {a['subject_id']!r} not in {sorted(subjects)}")
    if c.expired(a):
        problems.append("approval expired")
    if problems:
        c.add("AUTH-003", rid, ptr, "; ".join(problems))


def _authorization(c: _Ctx):
    for r in c.records:
        for spec in PRINCIPAL_FIELDS.get(r["record_type"], []):
            for ptr, pid in _iter_path(r, spec):
                if isinstance(pid, str) and c.trust.roles(pid) is None:
                    c.add("AUTH-004", r["id"], ptr, f"principal {pid!r} unknown to the trusted registry")
    for a in c.of_type("approval_record"):
        rid = a["id"]
        pol = c.trust.policy.get(a["action"])
        if pol is None:
            c.add("AUTH-005", rid, "/action", f"action {a['action']!r} has no policy (default deny)")
            continue
        roles = c.trust.roles(a["approved_by"])
        if roles is not None and not (roles & pol.roles):
            c.add("AUTH-001", rid, "/approved_by", f"{a['approved_by']} lacks any of {sorted(pol.roles)} for {a['action']}")
        if pol.elevated and a["approved_by"] == a["requested_by"]:
            c.add("AUTH-002", rid, "/approved_by", f"{a['approved_by']} approved their own elevated {a['action']} request")
    for r in c.of_type("workflow_run"):
        for i, s in enumerate(r["stages"]):
            if s["status"] == "waived" and s["waiver_approval_id"] is not None:
                _use_approval(c, r["id"], f"/stages/{i}/waiver_approval_id", s["waiver_approval_id"], "waive_stage", {s["stage_id"]})
    for cl in c.of_type("completion_claim"):
        for i, x in enumerate(cl["requirement_results"]):
            if x["status"] == "waived" and x["waiver_approval_id"] is not None:
                _use_approval(c, cl["id"], f"/requirement_results/{i}/waiver_approval_id", x["waiver_approval_id"], "waive_requirement", {x["req_id"]})
    for rc in c.of_type("provider_call_receipt"):
        if rc["consent_approval_id"] is not None:
            _use_approval(c, rc["id"], "/consent_approval_id", rc["consent_approval_id"], "consent_remote_processing", {rc["task_id"]})
    for x in c.of_type("skill_execution"):
        d = c.get(x["skill_id"], "skill_definition")
        gate = d["required_approval_action"] if d else None
        if gate and x["status"] in ("running", "succeeded"):
            if x["approval_id"] is None:
                c.add("AUTH-003", x["id"], "/approval_id", f"gated skill executed without {gate!r} approval")
            else:
                _use_approval(c, x["id"], "/approval_id", x["approval_id"], gate, {x["id"], x["task_id"]})


# --------------------------------------------------------------------------
# Evidence layer
# --------------------------------------------------------------------------
class EvidenceVerifier:
    """Recompute artifact sha256 and byte counts from files under ``root``.

    Declared hashes are claims; only recomputed hashes are evidence. Files are
    resolved strictly inside ``root``. With ``require_files`` a missing file is
    a violation; otherwise the artifact is reported as declared-only.
    """

    def __init__(self, root: Path | str | None, require_files: bool = False):
        self.root = Path(root).resolve() if root is not None else None
        self.require_files = require_files

    def verify(self, rec: dict) -> tuple[list[tuple[str, str, str]], bool]:
        """Return ([(rule_id, path, message)], verified_from_bytes)."""
        if self.root is None:
            return ([("EVD-FILE-001", "/path", "no artifact root supplied")] if self.require_files else []), False
        rel = rec["path"]
        target = (self.root / rel).resolve()
        if not target.is_relative_to(self.root):
            return [("EVD-PATH-001", "/path", f"{rel!r} escapes the artifact root")], False
        if not target.is_file():
            return ([("EVD-FILE-001", "/path", f"{rel!r} not found")] if self.require_files else []), False
        data = target.read_bytes()
        out = []
        digest = hashlib.sha256(data).hexdigest()
        if digest != rec["sha256"]:
            out.append(("EVD-HASH-001", "/sha256", f"recomputed {digest} != declared {rec['sha256']}"))
        if len(data) != rec["bytes"]:
            out.append(("EVD-SIZE-001", "/bytes", f"file has {len(data)} bytes, declared {rec['bytes']}"))
        return out, not out


def _evidence_problems(c: _Ctx, ev: dict, actor: str | None) -> list[tuple[str, str]]:
    out = []
    if ev["result"] != "pass":
        out.append(("EVD-RESULT-001", f"{ev['id']} result is {ev['result']}"))
    if actor is not None and ev["produced_by"] == actor:
        out.append(("EVD-INDEP-001", f"{ev['id']} produced by {actor}, who is the claimant/executor"))
    roles = c.trust.roles(ev["produced_by"])
    if roles is not None and not (roles & VERIFICATION_ROLES):
        out.append(("EVD-INDEP-002", f"{ev['id']} producer {ev['produced_by']} holds no verification role"))
    return out


def _qualifies(c: _Ctx, ev: dict, actor: str | None, subjects: set | None) -> bool:
    return not _evidence_problems(c, ev, actor) and _has_observation(ev) and (subjects is None or ev["subject_id"] in subjects)


def _cite(c: _Ctx, rid: str, ptr: str, ev_ids: list, actor: str | None, subjects: set | None) -> int:
    """Check every cited evidence id; report problems; return the qualifying count."""
    n = 0
    for k, eid in enumerate(ev_ids):
        ev = c.get(eid, "evidence_record")
        if ev is None:
            continue
        for rule, msg in _evidence_problems(c, ev, actor):
            c.add(rule, rid, f"{ptr}/{k}", msg)
        if subjects is not None and ev["subject_id"] not in subjects:
            c.add("EVD-BIND-001", rid, f"{ptr}/{k}", f"{eid} is about {ev['subject_id']!r}, not {sorted(subjects)}")
        if _qualifies(c, ev, actor, subjects):
            n += 1
    return n


def _claim_subjects(c: _Ctx, cl: dict, req_id: str) -> set:
    subjects = {req_id, cl["id"], cl["task_id"], *cl["deliverable_artifact_ids"]}
    run = c.get(cl.get("workflow_run_id"), "workflow_run")
    if run is not None:
        subjects.add(run["id"])
        for s in run["stages"]:
            subjects.add(s["stage_id"])
            subjects.update(s["output_artifact_ids"])
    return subjects


def _evidence(c: _Ctx, verifier: EvidenceVerifier, verified: list[str]):
    for ev in c.of_type("evidence_record"):
        if ev["result"] == "pass" and not _has_observation(ev):
            c.add("EVD-OBS-001", ev["id"], "/observation", "passing evidence without observed measurement and hashed artifact")
    arts = {}
    for a in c.of_type("artifact"):
        arts[a["id"]] = a
        problems, ok = verifier.verify(a)
        for rule, ptr, msg in problems:
            c.add(rule, a["id"], ptr, msg)
        if ok:
            verified.append(a["id"])
    for p in c.of_type("context_packet"):
        for i, it in enumerate(p["manifest"]):
            a = arts.get(it.get("artifact_id"))
            if a is not None and (a["sha256"] != it["sha256"] or a["bytes"] != it["bytes"]):
                c.add("EVD-HASH-002", p["id"], f"/manifest/{i}", f"manifest item disagrees with {a['id']}")
    for rc in c.of_type("provider_call_receipt"):
        a = arts.get(rc.get("content_artifact_id"))
        if a is not None and (a["sha256"] != rc["content_sha256"] or a["bytes"] != rc["content_bytes"]):
            c.add("EVD-HASH-002", rc["id"], "/content_sha256", f"receipt content disagrees with {a['id']}")
    for r in c.of_type("workflow_run"):
        for i, s in enumerate(r["stages"]):
            ptr = f"/stages/{i}/evidence_ids"
            before = len(c.violations)
            n = _cite(c, r["id"], ptr, s["evidence_ids"], s["executor"], {s["stage_id"], *s["output_artifact_ids"]})
            if s["status"] == "validated" and n == 0 and (not s["evidence_ids"] or len(c.violations) == before):
                c.add("EVD-STAGE-001", r["id"], ptr, f"validated stage {s['stage_id']} has no independent observed evidence")
    for x in c.of_type("skill_execution"):
        _cite(c, x["id"], "/evidence_ids", x["evidence_ids"], x["executor"], {x["id"], *x["output_artifact_ids"]})
    for cl in c.of_type("completion_claim"):
        backed, met = True, 0
        for i, res in enumerate(cl["requirement_results"]):
            n = _cite(c, cl["id"], f"/requirement_results/{i}/evidence_ids", res["evidence_ids"], cl["claimant"], _claim_subjects(c, cl, res["req_id"]))
            if res["status"] == "met":
                met += 1
                backed = backed and n > 0
        flags = cl.get("self_assessment") or {}
        asserted = [k for k in ("validated", "verified", "tests_passed") if flags.get(k) is True]
        if asserted and (met == 0 or not backed):
            c.add("EVD-SELF-001", cl["id"], "/self_assessment", f"self-asserted {asserted} ignored: not backed by independent evidence")
    for cap in c.of_type("capability_state"):
        rid, cur = cap["id"], LADDER.index(cap["current_rung"])
        for rung in LADDER[1 : cur + 1]:
            ids = cap["rung_evidence"].get(rung, [])
            ptr = f"/rung_evidence/{rung}"
            if not ids:
                c.add("EVD-CAP-001", rid, ptr, f"rung {rung} has no evidence (current rung {cap['current_rung']})")
                continue
            before = len(c.violations)
            n = _cite(c, rid, ptr, ids, cap["claimed_by"], {rid})
            for k, eid in enumerate(ids):
                ev = c.get(eid, "evidence_record")
                if ev is None:
                    continue
                if ev["kind"] not in RUNG_EVIDENCE_KINDS[rung]:
                    c.add("EVD-CAP-002", rid, f"{ptr}/{k}", f"{eid} kind {ev['kind']} cannot evidence {rung}")
                envs = RUNG_ENVIRONMENTS.get(rung)
                if envs and ev["environment"]["kind"] not in envs:
                    c.add("EVD-CAP-002", rid, f"{ptr}/{k}", f"{eid} environment {ev['environment']['kind']} cannot evidence {rung}")
                if rung == "User_accepted":
                    roles = c.trust.roles(ev["produced_by"]) or frozenset()
                    if c.trust.kind(ev["produced_by"]) != "human" or "acceptor" not in roles:
                        c.add("ACC-002", rid, f"{ptr}/{k}", f"{eid} acceptance produced by {ev['produced_by']}, not a human acceptor")
            if n == 0 and len(c.violations) == before:
                c.add("EVD-CAP-001", rid, ptr, f"rung {rung} has no qualifying evidence")


# --------------------------------------------------------------------------
# Requirement-compliance layer
# --------------------------------------------------------------------------
def _requirement(c: _Ctx):
    for cl in c.of_type("completion_claim"):
        rid = cl["id"]
        task = c.get(cl["task_id"], "task_contract")
        if task is None:
            continue
        reqs = {q["req_id"]: q for q in task["intent"]["requirements"]}
        results = cl["requirement_results"]
        counts = Counter(x["req_id"] for x in results)
        for q in reqs:
            if counts[q] == 0:
                c.add("REQ-001", rid, "/requirement_results", f"requirement {q} not reported")
        for q, n in counts.items():
            if n > 1:
                c.add("REQ-001", rid, "/requirement_results", f"requirement {q} reported {n} times")
            if q not in reqs:
                c.add("REQ-001", rid, "/requirement_results", f"{q} is not a requirement of {task['id']}")
        complete = cl["status"] == "complete"
        if complete:
            open_items = [x["req_id"] for x in results if x["status"] in ("unmet", "not_tested")]
            if open_items:
                c.add("REQ-002", rid, "/status", f"complete while {open_items} unmet or not tested")
            if not cl["deliverable_artifact_ids"]:
                c.add("REQ-002", rid, "/deliverable_artifact_ids", "complete without deliverables")
        metric = task.get("metric") or {}
        metric_ok = not _blank(metric.get("name")) and _finite(metric.get("target")) and _finite(metric.get("tolerance"))
        for i, x in enumerate(results):
            p = f"/requirement_results/{i}"
            if x["status"] == "met" and not x["evidence_ids"]:
                c.add("REQ-003", rid, p + "/evidence_ids", f"{x['req_id']} marked met without evidence")
            if x["status"] == "waived" and x["waiver_approval_id"] is None:
                c.add("REQ-005", rid, p + "/waiver_approval_id", f"{x['req_id']} waived without approval")
            q = reqs.get(x["req_id"])
            if x["status"] == "met" and x["evidence_ids"] and q and q.get("verifies_metric") and metric_ok:
                subjects = _claim_subjects(c, cl, x["req_id"])
                good = False
                for eid in x["evidence_ids"]:
                    ev = c.get(eid, "evidence_record")
                    if ev is None or not _qualifies(c, ev, cl["claimant"], subjects):
                        continue
                    obs = ev["observation"]
                    if obs.get("metric") == metric["name"] and _finite(obs.get("value")) and abs(obs["value"] - metric["target"]) <= metric["tolerance"]:
                        good = True
                if not good:
                    c.add("REQ-004", rid, p, f"no independent {metric['name']} measurement within {metric['target']} +/- {metric['tolerance']}")
        if complete and cl.get("workflow_run_id"):
            run = c.get(cl["workflow_run_id"], "workflow_run")
            if run is not None:
                if run["status"] != "complete":
                    c.add("REQ-006", rid, "/workflow_run_id", f"bound run is {run['status']}")
                elif run["final_output_artifact_id"] not in cl["deliverable_artifact_ids"]:
                    c.add("REQ-006", rid, "/deliverable_artifact_ids", "run final output is not among the deliverables")


# --------------------------------------------------------------------------
# Acceptance layer
# --------------------------------------------------------------------------
def _acceptance(c: _Ctx):
    for cl in c.of_type("completion_claim"):
        task = c.get(cl["task_id"], "task_contract")
        if task is None or cl["status"] != "complete" or not task["requires_user_acceptance"]:
            continue
        rid, aid = cl["id"], cl["acceptance_approval_id"]
        if aid is None:
            c.add("ACC-001", rid, "/acceptance_approval_id", "task requires user acceptance; none referenced")
            continue
        a = c.get(aid, "approval_record")
        if a is None:
            continue
        problems = []
        if a["action"] != "accept_deliverable":
            problems.append(f"action {a['action']!r}")
        if a["decision"] != "approved":
            problems.append(f"decision {a['decision']}")
        if c.expired(a):
            problems.append("expired")
        shas = {art["sha256"] for d in cl["deliverable_artifact_ids"] if (art := c.get(d, "artifact"))}
        if a["subject_sha256"] not in shas:
            problems.append("not bound to the exact deliverable sha256")
        if problems:
            c.add("ACC-001", rid, "/acceptance_approval_id", "acceptance invalid: " + ", ".join(problems))
        if c.trust.kind(a["approved_by"]) != "human":
            c.add("ACC-002", rid, "/acceptance_approval_id", f"acceptance approved by non-human {a['approved_by']}")


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------
def validate_bundle(
    bundle,
    *,
    trust: TrustContext = SYNTHETIC_TRUST,
    artifact_root: Path | str | None = None,
    require_artifact_files: bool = False,
    engine: str = "auto",
    layers: tuple[str, ...] = LAYERS,
) -> ValidationReport:
    """Validate a closed-world bundle through the requested layers (default: all)."""
    struct, bad, envelope_ok, used = structural_violations(bundle, engine)
    report = ValidationReport(list(struct), structural_ok=not struct, engine=used, layers_run=("structural",))
    if not envelope_ok or layers == ("structural",):
        return report
    c = _Ctx(bundle["records"], bad, trust)
    verified: list[str] = []
    steps = {
        "referential": lambda: _referential(c),
        "semantic": lambda: _semantic(c),
        "transition": lambda: _transition(c),
        "authorization": lambda: _authorization(c),
        "evidence": lambda: _evidence(c, EvidenceVerifier(artifact_root, require_artifact_files), verified),
        "requirement": lambda: _requirement(c),
        "acceptance": lambda: _acceptance(c),
    }
    ran = ["structural"]
    for name in LAYERS[1:]:
        if name in layers:
            steps[name]()
            ran.append(name)
    report.violations = sorted(set(struct) | set(c.violations))
    report.layers_run = tuple(ran)
    report.verified_artifacts = sorted(verified)
    return report


def validate_file(path: Path | str, **kwargs) -> ValidationReport:
    bundle, parse_violations = parse_bundle_text(Path(path).read_text(encoding="utf-8"))
    if parse_violations:
        return ValidationReport(parse_violations, structural_ok=False, engine="parser", layers_run=("structural",))
    return validate_bundle(bundle, **kwargs)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate contract bundles through all enforcement layers.")
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--artifact-root", type=Path, default=None)
    ap.add_argument("--require-artifact-files", action="store_true")
    ap.add_argument("--engine", choices=("auto", "jsonschema", "mini"), default="auto")
    ap.add_argument("--rules-markdown", action="store_true", help="print the rule table and exit")
    args = ap.parse_args(argv)
    if args.rules_markdown:
        print(rules_table_markdown())
        return 0
    status = 0
    for f in args.files:
        rep = validate_file(f, artifact_root=args.artifact_root, require_artifact_files=args.require_artifact_files, engine=args.engine)
        print(json.dumps({"file": str(f), **rep.to_dict()}, indent=2))
        status |= 0 if rep.ok else 1
    return status


if __name__ == "__main__":
    sys.exit(main())
