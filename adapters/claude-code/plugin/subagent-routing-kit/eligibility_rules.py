"""Hard-rule judge: settles route eligibility and prohibitions in code. Standard library only.

Neither a neural recommendation nor the parent's judgment can bypass this verdict. This module knows no specific agent
framework; adapters and catalogs inject the registered routes and model capabilities.

The verdict stops at filtering candidates. Choosing among the remaining candidates and handling ambiguous cases
is the parent's job (docs/hybrid-routing-design.md).
"""
from __future__ import annotations

import json
import pathlib
import posixpath
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional

# normal is the only speed tier whose support this project has confirmed. Other values must be allowed explicitly, with evidence.
DEFAULT_SERVICE_TIERS = frozenset({"normal"})

# --- Violation codes (codes with a detail value use the "code:value" form) -----------------------------------------
ROUTE_NOT_REGISTERED = "route_not_registered"
UNKNOWN_MODEL = "unknown_model"
EFFORT_IMPLICIT = "effort_implicit"
EFFORT_CANNOT_DISABLE = "effort_cannot_disable"
EFFORT_UNADVERTISED = "effort_unadvertised"
SERVICE_TIER_IMPLICIT = "service_tier_implicit"
SERVICE_TIER_UNVERIFIED = "service_tier_unverified"
FREE_TO_PAID_FALLBACK = "free_to_paid_fallback"
MODALITY_UNSUPPORTED = "modality_unsupported"
TOOLS_UNSUPPORTED = "tools_unsupported"
CONTEXT_EXCEEDED = "context_exceeded"
LONG_CONTEXT_SURCHARGE = "long_context_surcharge"
# --- Warning codes (not rejected; reported to the parent) ----------------------------------------------
WARN_LENGTH_UNKNOWN = "input_length_unknown_surcharge_risk"
# --- Decision states ---------------------------------------------------------------------------
ELIGIBLE = "eligible"
NEEDS_PARENT = "needs_parent"
NEEDS_APPROVAL = "needs_approval"


@dataclass(frozen=True)
class ModelCaps:
    model: str
    context_tokens: Optional[int]
    input_modalities: frozenset
    supports_tools: bool
    supports_reasoning: bool
    reasoning_mandatory: bool
    supported_efforts: Optional[tuple]  # None = selectable effort list not published
    long_context_surcharge_tokens: Optional[int]
    free: bool

    @classmethod
    def from_dict(cls, model: str, d: Mapping) -> "ModelCaps":
        efforts = d.get("supported_efforts")
        return cls(
            model=model,
            context_tokens=d.get("context_tokens"),
            input_modalities=frozenset(d.get("input_modalities") or ()),
            supports_tools=bool(d.get("supports_tools")),
            supports_reasoning=bool(d.get("supports_reasoning")),
            reasoning_mandatory=bool(d.get("reasoning_mandatory")),
            supported_efforts=tuple(efforts) if isinstance(efforts, list) else None,
            long_context_surcharge_tokens=d.get("long_context_surcharge_tokens"),
            free=bool(d.get("free")),
        )


@dataclass(frozen=True)
class Route:
    """A model + reasoning effort + speed combination registered for the parent to call."""
    name: str
    model: str
    reasoning_effort: Optional[str]  # None = not specified (inherited). This policy requires it to be explicit
    service_tier: Optional[str]
    fallback_routes: tuple = ()  # route names to fall back to on failure


@dataclass(frozen=True)
class Task:
    id: str
    input_tokens: Optional[int] = None  # None = unknown
    needs_modalities: frozenset = frozenset({"text"})
    needs_tools: bool = False
    allow_long_context_surcharge: bool = False
    requires_approval: bool = False
    approved: bool = False
    high_risk: bool = False
    write_scope: tuple = ()


@dataclass(frozen=True)
class Decision:
    task_id: str
    status: str
    eligible: tuple
    rejected: Mapping  # route name -> tuple of violation codes
    warnings: Mapping  # route name -> tuple of warning codes
    flags: tuple  # e.g. independent_review


def load_capabilities(path) -> dict:
    doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return {m: ModelCaps.from_dict(m, d) for m, d in doc["models"].items()}


def route_violations(route: Route, caps: Mapping, routes_by_name: Mapping,
                     allowed_service_tiers: Iterable = DEFAULT_SERVICE_TIERS) -> list:
    """Rules the route itself violates, regardless of the task."""
    c = caps.get(route.model)
    if c is None:
        return [UNKNOWN_MODEL]
    out = []
    e = route.reasoning_effort
    if e is None:
        out.append(EFFORT_IMPLICIT)
    elif e == "none":
        if c.reasoning_mandatory or not c.supports_reasoning:
            out.append(EFFORT_CANNOT_DISABLE)
    elif c.supported_efforts is None or e not in c.supported_efforts:
        out.append(EFFORT_UNADVERTISED)
    if route.service_tier is None:
        out.append(SERVICE_TIER_IMPLICIT)
    elif route.service_tier not in set(allowed_service_tiers):
        out.append(SERVICE_TIER_UNVERIFIED)
    if c.free:
        for fb in route.fallback_routes:
            target = routes_by_name.get(fb)
            tc = caps.get(target.model) if target else None
            if tc is None or not tc.free:  # an unknown fallback is treated as paid too
                out.append(FREE_TO_PAID_FALLBACK)
                break
    return out


def task_violations(task: Task, route: Route, caps: Mapping):
    """Conflicts between the task's conditions and the route. Returns (violations, warnings)."""
    c = caps.get(route.model)
    if c is None:
        return [], []
    out, warn = [], []
    for m in sorted(task.needs_modalities - c.input_modalities):
        out.append(f"{MODALITY_UNSUPPORTED}:{m}")
    if task.needs_tools and not c.supports_tools:
        out.append(TOOLS_UNSUPPORTED)
    n = task.input_tokens
    if n is not None and c.context_tokens is not None and n > c.context_tokens:
        out.append(CONTEXT_EXCEEDED)
    t = c.long_context_surcharge_tokens
    if t is not None:
        if n is None:
            warn.append(WARN_LENGTH_UNKNOWN)
        elif n >= t and not task.allow_long_context_surcharge:
            out.append(LONG_CONTEXT_SURCHARGE)
    return out, warn


def evaluate(task: Task, routes: Iterable, caps: Mapping, *, registered: Iterable,
             allowed_service_tiers: Iterable = DEFAULT_SERVICE_TIERS) -> Decision:
    """Filter candidate routes by the hard rules. registered holds the currently registered route names reported by the adapter."""
    routes = list(routes)
    registered = set(registered)
    by_name = {r.name: r for r in routes}
    eligible, rejected, warnings = [], {}, {}
    for r in routes:
        reasons = [] if r.name in registered else [ROUTE_NOT_REGISTERED]
        reasons += route_violations(r, caps, by_name, allowed_service_tiers)
        t_out, t_warn = task_violations(task, r, caps)
        reasons += t_out
        if t_warn:
            warnings[r.name] = tuple(t_warn)
        if reasons:
            rejected[r.name] = tuple(reasons)
        else:
            eligible.append(r.name)
    # A risk signal only adds review; it never lifts a rule.
    flags = ("independent_review",) if task.high_risk else ()
    if task.requires_approval and not task.approved:
        status = NEEDS_APPROVAL
    elif not eligible:
        status = NEEDS_PARENT
    else:
        status = ELIGIBLE
    return Decision(task.id, status, tuple(eligible), rejected, warnings, flags)


def _parts(path: str) -> tuple:
    """Normalize a path and split it into components. The whole repo ('.', '/') is the empty tuple and overlaps every path."""
    p = posixpath.normpath(path.replace("\\", "/"))
    return tuple(x for x in p.split("/") if x not in ("", "."))


def scopes_overlap(a: Iterable, b: Iterable) -> bool:
    """Whether two write scopes overlap: they do if the paths are equal or one is an ancestor directory of the other.

    An empty scope (no writes) overlaps nothing. Pass paths relative to the same base directory.
    """
    pa = [_parts(x) for x in a]
    pb = [_parts(x) for x in b]
    if not pa or not pb:
        return False
    for x in pa:
        for y in pb:
            n = min(len(x), len(y))
            if x[:n] == y[:n]:
                return True
    return False


def plan_write_stages(tasks: Iterable) -> list:
    """Put tasks with overlapping write scopes into different stages. Tasks in the same stage may run in parallel.

    Tasks with an empty write scope never conflict. Input order is preserved, so the result is deterministic.
    """
    stages: list = []
    for t in tasks:
        for stage in stages:
            if not any(scopes_overlap(t.write_scope, o.write_scope) for o in stage):
                stage.append(t)
                break
        else:
            stages.append([t])
    return [[t.id for t in stage] for stage in stages]
