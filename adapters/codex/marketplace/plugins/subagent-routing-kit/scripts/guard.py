"""Check spawn_agent calls against the core/eligibility hard rules. Standard library only (Python 3.11+).

Pure logic; does not import Codex. The rules are the copy of core/eligibility/rules.py (eligibility_rules.py).

What it knows: only the call arguments (model, reasoning_effort, agent_type, items) and project/user custom agent TOML.
What it does not know: the final model and effort. When arguments are omitted, the parent, the config
(agents.default_subagent_*) or the role decides, and a custom agent may later override the call arguments. Hence three outcomes:
  1. If any possible combination of settings breaks a rule, block (both call arguments and role values are candidates).
  2. If every candidate passes but the model or effort is unknown, the result is "eligibility unknown", handled by the unknown policy (default deny).
  3. If everything is known and passes, allow. This means "the requested values are eligible", not "the final model is confirmed".
"""
from __future__ import annotations

import json
import pathlib
from typing import Mapping, Optional

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None  # type: ignore[assignment]

try:  # when run from the plugin's scripts/
    import eligibility_rules as rules
except ImportError:  # pragma: no cover - when imported as a package
    from . import eligibility_rules as rules  # type: ignore[no-redef]

SPAWN_SUFFIX = "spawn_agent"  # V1: spawn_agent, V2: collaborationspawn_agent (when reported with the joined name)
SPAWN_ALIAS = "Agent"
IMAGE_ITEM_TYPES = frozenset({"image", "local_image"})
UNKNOWN_DENY, UNKNOWN_ALLOW = "deny", "allow"
HERE = pathlib.Path(__file__).resolve().parent


def is_spawn_tool(name) -> bool:
    if not isinstance(name, str) or not name:
        return False
    return name == SPAWN_ALIAS or name.endswith(SPAWN_SUFFIX)


def load_capabilities(path=None) -> dict:
    return rules.load_capabilities(path or HERE / "capabilities.json")


def _agent_dirs(cwd: Optional[str], codex_home: pathlib.Path) -> list:
    """Order: project > user. Collect .codex/agents walking up from cwd, stopping at the git root (.git)."""
    dirs = []
    if cwd:
        cur = pathlib.Path(cwd)
        for d in (cur, *cur.parents):
            if (d / ".codex" / "agents").is_dir():
                dirs.append(d / ".codex" / "agents")
            if (d / ".git").exists():
                break
    dirs.append(codex_home / "agents")
    return dirs


def find_role(name: str, cwd: Optional[str], codex_home: pathlib.Path):
    """Find the custom agent TOML whose name field matches. None if not found or unreadable."""
    if tomllib is None:
        return None
    for directory in _agent_dirs(cwd, codex_home):
        for path in sorted(directory.glob("*.toml")):
            try:
                doc = tomllib.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) and doc.get("name") == name:
                return {"path": path, "model": doc.get("model"),
                        "reasoning_effort": doc.get("model_reasoning_effort")}
    return None


def _text(value) -> Optional[str]:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _needs_image(tool_input: Mapping) -> bool:
    items = tool_input.get("items")
    return isinstance(items, list) and any(
        isinstance(i, Mapping) and i.get("type") in IMAGE_ITEM_TYPES for i in items)


def check(payload: Mapping, caps: Mapping, *, codex_home, unknown: str = UNKNOWN_DENY) -> Optional[str]:
    """Return a message if there is a reason to block, otherwise None."""
    if not isinstance(payload, Mapping) or not is_spawn_tool(payload.get("tool_name")):
        return None
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, str):
        try:
            tool_input = json.loads(tool_input)
        except ValueError:
            tool_input = None
    if not isinstance(tool_input, Mapping):
        return _unknown_msg(["tool_input is not an object"], unknown)

    models, efforts, notes = [], [], []
    role = None
    role_name = _text(tool_input.get("agent_type"))
    unresolved = False
    if role_name:
        role = find_role(role_name, payload.get("cwd"), pathlib.Path(codex_home))
        if role is None:
            unresolved = True
            notes.append(f"agent_type '{role_name}' is not a custom agent file found under .codex/agents "
                         f"(built-in or config.toml roles are not visible to this hook)")
    call_model, call_effort = _text(tool_input.get("model")), _text(tool_input.get("reasoning_effort"))
    role_model = _text(role and role["model"])
    role_effort = _text(role and role["reasoning_effort"])
    for source, value, bucket in (("call", call_model, models), ("custom agent", role_model, models),
                                  ("call", call_effort, efforts), ("custom agent", role_effort, efforts)):
        if value and value not in [v for _, v in bucket]:
            bucket.append((source, value))

    # 1) Block if any possible combination violates a rule; this hook cannot tell whether the call argument or the role value wins.
    task = rules.Task(id="spawn", needs_modalities=frozenset({"text", "image"} if _needs_image(tool_input)
                                                             else {"text"}))
    violations = []
    for m_src, model in models:
        for e_src, effort in (efforts or [("omitted", None)]):
            # With an unknown effort, check only the model itself (known model, modality). effort_implicit is handled below as "eligibility unknown".
            route = rules.Route("spawn", model, effort or _any_effort(caps, model), "normal")
            decision = rules.evaluate(task, [route], caps, registered=["spawn"])
            for code in decision.rejected.get("spawn", ()):
                violations.append((code, model, effort, m_src, e_src))
    if violations:
        return _violation_msg(violations, role_name if role else None)

    # 2) Eligibility unknown
    missing = []
    if not models:
        missing.append("model")
    if not efforts:
        missing.append("reasoning_effort")
    if missing or unresolved:
        reasons = ([f"{' and '.join(missing)} not specified by the call or a resolvable custom agent"]
                   if missing else []) + notes
        return _unknown_msg(reasons, unknown)
    return None


def _any_effort(caps: Mapping, model: str):
    """Stand-in effort used to check only the model when the effort is unknown. None for an unknown model (the rules reject it as unknown_model)."""
    c = caps.get(model)
    return c.supported_efforts[0] if c is not None and c.supported_efforts else None


def _violation_msg(violations, role_name) -> str:
    seen, lines = set(), []
    for code, model, effort, m_src, e_src in violations:
        key = (code, model, effort)
        if key in seen:
            continue
        seen.add(key)
        where = f"model '{model}' (from {m_src})"
        if effort is not None:
            where += f", reasoning_effort '{effort}' (from {e_src})"
        lines.append(f"- {code}: {where}")
    head = "spawn_agent blocked by routing hard rules (subagent-routing-kit)"
    tail = ["Use a model/effort listed in the plugin's capability snapshot (scripts/capabilities.json), or do the work directly."]
    if role_name:
        tail.insert(0, f"Both the call arguments and custom agent '{role_name}' are checked because a custom agent may "
                       "override the call's model settings; the hook cannot tell which wins.")
    tail.append("This checks requested settings only; it does not prove the final model a subagent runs with.")
    return "\n".join([head, *lines, *tail])


def _unknown_msg(reasons, unknown) -> Optional[str]:
    if unknown == UNKNOWN_ALLOW:
        return None
    return "\n".join([
        "spawn_agent blocked: eligibility unknown (subagent-routing-kit)",
        *[f"- {r}" for r in reasons],
        "The final model and reasoning effort cannot be determined from this call, so the hard rules cannot be applied.",
        "Pass explicit `model` and `reasoning_effort`, or use `agent_type` naming a custom agent in .codex/agents/*.toml "
        "that sets both `model` and `model_reasoning_effort`. "
        "To let unknown cases through, set SUBAGENT_ROUTING_UNKNOWN=allow in the Codex environment.",
    ])
