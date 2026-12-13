"""Checks route eligibility in code before delegate_task runs. Standard library only.

This module is pure logic. It does not import Hermes, so tests can call it directly.
The rules come from the copy of core/eligibility/rules.py (eligibility_rules.py). Refresh the copy with
`python adapters/hermes/sync_plugin.py`; tests check that it matches the source.
"""
from __future__ import annotations

import logging
from typing import Mapping, Optional

try:  # when loaded as a plugin
    from . import eligibility_rules as rules
except ImportError:  # standalone runs and tests that put the plugin folder on sys.path
    import eligibility_rules as rules  # type: ignore[no-redef]

logger = logging.getLogger(__name__)

TOOL = "delegate_task"
CONTROL_ACTIONS = frozenset({"list", "steer", "stop"})
BACKEND = "model_map"
FALLBACK_VIOLATION = rules.FREE_TO_PAID_FALLBACK


def _block(config: Mapping) -> Mapping:
    dep = config.get("delegation") or {}
    return ((dep.get("backends") or {}).get(BACKEND) or {}) if isinstance(dep, Mapping) else {}


def backend(config: Mapping) -> str:
    dep = config.get("delegation") or {}
    return str(dep.get("backend") or "").strip() if isinstance(dep, Mapping) else ""


def routes_from_config(config: Mapping) -> list:
    """Build the registered route list from the model_map config. An empty list if the backend is not model_map."""
    if backend(config) != BACKEND:
        return []
    out = []
    for entry in _block(config).get("options") or []:
        if not isinstance(entry, Mapping):
            continue
        name = str(entry.get("name") or "").strip()
        model = str(entry.get("model") or "").strip()
        if not name or not model:
            continue
        out.append(rules.Route(name, model, entry.get("reasoning_effort"), entry.get("service_tier")))
    return out


def entries_by_name(config: Mapping) -> dict:
    return {str(e.get("name") or "").strip(): e
            for e in (_block(config).get("options") or []) if isinstance(e, Mapping)}


def default_route(config: Mapping) -> str:
    return str(_block(config).get("default") or "").strip()


def task_list(args: Mapping) -> list:
    tasks = args.get("tasks")
    if isinstance(tasks, list):
        return [t for t in tasks if isinstance(t, Mapping)]
    goal = args.get("goal")
    if isinstance(goal, str) and goal.strip():
        return [{"goal": goal, "context": args.get("context")}]
    return []


def _has_images(args: Mapping, task: Mapping) -> bool:
    for holder in (args, task):
        images = holder.get("images")
        if isinstance(images, list) and images:
            return True
    return False


def guard_call(args: Mapping, config: Mapping, caps: Mapping, *, strict: bool = True) -> Optional[str]:
    """Return a message if there is a reason to block, otherwise None."""
    if not isinstance(args, Mapping):
        return None
    if str(args.get("action") or "").strip().lower() in CONTROL_ACTIONS:
        return None
    routes = routes_from_config(config)
    if not routes:
        return None  # this guard stays out unless the backend is model_map
    tasks = task_list(args)
    if not tasks:
        return None
    names = [r.name for r in routes]
    entries = entries_by_name(config)
    fallback_default = default_route(config)
    blocks = []
    for i, task in enumerate(tasks):
        chosen = str(task.get("option") or "").strip() or fallback_default
        if not chosen:
            blocks.append(f"task {i}: no option given and the default route is empty.")
            continue
        if chosen not in entries:
            blocks.append(f"task {i}: '{chosen}' is not a registered route. Available: {', '.join(names)}")
            continue
        probe = rules.Task(
            id=f"task{i}",
            input_tokens=None,
            needs_modalities=frozenset({"text", "image"} if _has_images(args, task) else {"text"}),
            needs_tools=True,
        )
        decision = rules.evaluate(probe, routes, caps, registered=names)
        reasons = list(decision.rejected.get(chosen) or ())
        entry = entries.get(chosen) or {}
        model = str(entry.get("model") or "").strip()
        c = caps.get(model)
        if c is not None and c.free and entry.get("fallback_providers"):
            reasons.append(FALLBACK_VIOLATION)
        if not reasons:
            continue
        if not strict and set(reasons) == {rules.UNKNOWN_MODEL}:
            logger.warning("routing-guard: route %s model %s has no capability data; letting it through", chosen, model)
            continue
        alternatives = [n for n in decision.eligible if n != chosen]
        if fallback_default in alternatives:  # list the default route first
            alternatives.remove(fallback_default)
            alternatives.insert(0, fallback_default)
        lines = [f"task {i}: route '{chosen}' violates hard rules: {', '.join(reasons)}"]
        if reasons == [rules.UNKNOWN_MODEL]:
            lines.append("  Model has no capability record. Run `hermes routing-kit check` to collect it, or describe it in "
                         "capabilities.local.json in the plugin data folder if the kit cannot collect that provider.")
        lines.append("  Alternatives: " + (", ".join(alternatives[:6]) if alternatives
                                   else "none; do the work directly as the parent or change the conditions"))
        blocks.append("\n".join(lines))
    if not blocks:
        return None
    return ("delegate_task blocked by routing hard rules (routing-guard)\n- " + "\n- ".join(blocks)
            + "\nChange the route or do the work directly as the parent. Model recommendations cannot override this verdict.")
