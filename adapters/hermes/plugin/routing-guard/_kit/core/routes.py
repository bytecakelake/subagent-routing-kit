"""Checks for the user's route map. Standard library only.

The repo ships no route list. The user (or an agent on the user's behalf) picks routes directly in the host config,
and these checks only judge whether the chosen map runs safely. Adapters turn the host config into route records.

    {"name": str, "channel": "openrouter" | "chatgpt-plan" | "claude-plan" | None,
     "model": str, "reasoning_effort": str | None, "service_tier": str | None,
     "description": str, "fallbacks": [{"channel": ..., "model": ...}, ...]}

A channel of None means a provider the kit does not know. The hard rules still apply, but billing and fallback rules cannot be judged.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping

from core.eligibility import ModelCaps, Route, Task, evaluate

METERED = "openrouter"
PLAN_CHANNELS = ("chatgpt-plan", "claude-plan")
CHANNELS = (METERED, *PLAN_CHANNELS)
# Model tiers a description may state. The routing policy maps task tiers onto these values.
MODEL_TIERS = ("Low", "Mid", "Frontier", "Multimodal", "Free")
# A description ends with "tier=...; reasoning=...; speed=...; billing=...". The parent picks routes by these fields,
# so they must match the settings that actually run.
_FIELD = re.compile(r"\b(tier|reasoning|speed|billing)=([^;]*?)(?=;|\.?\s*$)")
FALLBACK_WORDS = ("fallback", "대체")  # "대체" is the Korean word for fallback; descriptions may be written in Korean


def billing_of(channel):
    if channel == METERED:
        return "metered"
    return "plan quota" if channel in PLAN_CHANNELS else None


def description_fields(description: str) -> dict:
    return {k: v.strip() for k, v in _FIELD.findall(description or "")}


def description_problems(route: Mapping, caps_doc: Mapping) -> list:
    """Problems in one route's description. The description is all the parent sees."""
    name, desc = route["name"], route.get("description") or ""
    errs = []
    fields = description_fields(desc)
    tier = fields.get("tier")
    if tier not in MODEL_TIERS:
        errs.append(f"{name}: description needs tier=<{'|'.join(MODEL_TIERS)}> (now {tier!r})")
    if fields.get("reasoning") != (route.get("reasoning_effort") or None):
        errs.append(f"{name}: description reasoning={fields.get('reasoning')!r} differs from the actual effort "
                    f"{route.get('reasoning_effort')!r}")
    want = billing_of(route.get("channel"))
    if want and fields.get("billing") != want:
        errs.append(f"{name}: description billing={fields.get('billing')!r} differs from the channel's billing ({want})")
    if tier == "Free" and not (caps_doc.get(route["model"]) or {}).get("free"):
        errs.append(f"{name}: tier=Free on a model that is not free")
    if any(w in desc.lower() for w in FALLBACK_WORDS):
        errs.append(f"{name}: do not mention fallback in the description; fallback is only a runtime setting")
    return errs


def fallback_problems(routes: Iterable[Mapping], caps_doc: Mapping) -> list:
    """A subscription route's fallback may point only at a model on the other subscription.

    The same subscription shares one quota, so falling back to it does not help, and falling back to a metered model silently
    spends money the user did not choose. The host keeps the original route's reasoning effort when it falls back, so the
    fallback model must accept that effort.
    """
    errs = []
    for r in routes:
        targets = list(r.get("fallbacks") or ())
        if not targets:
            continue
        name, channel = r["name"], r.get("channel")
        if channel not in PLAN_CHANNELS:
            errs.append(f"{name}: fallbacks belong only on subscription routes (channel {channel!r})")
            continue
        for t in targets:
            tc, tm = t.get("channel"), t.get("model")
            if tc not in PLAN_CHANNELS:
                errs.append(f"{name}: fallback {tm} is not on a subscription channel ({tc!r})")
                continue
            if tc == channel:
                errs.append(f"{name}: fallback {tm} is on the same subscription ({tc}) and shares its quota")
            caps = caps_doc.get(tm)
            if caps is None:
                errs.append(f"{name}: no capability data for fallback model {tm}")
            elif r.get("reasoning_effort") not in (caps.get("supported_efforts") or ()):
                errs.append(f"{name}: fallback model {tm} does not support reasoning effort {r.get('reasoning_effort')!r}")
    return errs


def route_problems(routes: list, default, caps_doc: Mapping) -> list:
    """All problems in the map. Empty means it is safe to run."""
    errs = []
    names = [r["name"] for r in routes]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        errs.append(f"duplicate route names: {', '.join(dupes)}")
    if default not in names:
        errs.append(f"default route {default!r} is not in the map")
    for r in routes:
        errs += description_problems(r, caps_doc)
    errs += fallback_problems(routes, caps_doc)
    caps = {m: ModelCaps.from_dict(m, d) for m, d in caps_doc.items()}
    rule_routes = [Route(r["name"], r["model"], r.get("reasoning_effort"), r.get("service_tier")) for r in routes]
    d = evaluate(Task("map-check", needs_tools=True), rule_routes, caps, registered=names)
    for name, reasons in d.rejected.items():
        errs.append(f"{name}: hard rule violations {list(reasons)}")
    return errs


def wanted_models(routes: Iterable[Mapping]) -> list:
    """(channel, model) pairs the map uses, fallback targets included, in order and without duplicates."""
    out = []
    for r in routes:
        pairs = [(r.get("channel"), r["model"])] + [(t.get("channel"), t.get("model")) for t in r.get("fallbacks") or ()]
        for pair in pairs:
            if pair not in out:
                out.append(pair)
    return out
