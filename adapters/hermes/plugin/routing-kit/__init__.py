"""routing-kit: checks route eligibility against the hard rules before delegate_task runs.

The `pre_tool_call` hook intercepts delegate_task calls, checks that the selected route passes the core/eligibility
rules, and blocks a violating call with ``{"action": "block", "message": ...}``.
The decision logic lives in guard.py (pure logic); this file only wires it into Hermes.

Model capability data is layered from three files (later wins): the capabilities.json bundled with the plugin, the
capabilities.json in the plugin data folder (collected by `hermes routing-kit check` for the current map's models), and
capabilities.local.json in the same folder (hand-written entries for providers the kit cannot collect).

Settings go under ``plugins.entries.routing-kit.settings``.
  strict_unknown_model: true   # also block models without capability data (default). false: log a warning and let it through
  capabilities_path: ""        # if set, use this file as the base instead of the bundled one
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CAPS = {"key": None, "data": {}}
PLUGIN_NAME = "routing-kit"


def _load_caps(paths):
    """Layer the files that exist, in order (later wins), into ModelCaps. Re-read whenever any of them changes."""
    from . import eligibility_rules as rules

    present = [p for p in paths if p.is_file()]
    key = tuple((str(p), p.stat().st_mtime) for p in present)
    if _CAPS["key"] != key:
        merged = {}
        for p in present:
            merged.update(json.loads(p.read_text(encoding="utf-8")).get("models") or {})
        _CAPS["data"] = {m: rules.ModelCaps.from_dict(m, d) for m, d in merged.items()}
        _CAPS["key"] = key
    return _CAPS["data"]


def _data_dir():
    try:
        from plugins.plugin_storage import plugin_data_dir

        return Path(plugin_data_dir(PLUGIN_NAME))
    except Exception:  # on a Hermes without a data folder, use only the bundled file
        return None


def register(ctx) -> None:
    from .guard import TOOL, guard_call

    try:
        strict = bool(ctx.get_config("strict_unknown_model", True))
        configured = str(ctx.get_config("capabilities_path", "") or "").strip()
    except Exception:  # fall back to defaults if reading the settings fails
        strict, configured = True, ""
    base = Path(configured) if configured and Path(configured).is_file() else _DIR / "capabilities.json"
    data = _data_dir()
    caps_paths = [base] + ([data / "capabilities.json", data / "capabilities.local.json"] if data else [])

    def _caps():
        return _load_caps(caps_paths)

    def _pre_tool_call(tool_name, args=None, **kwargs):
        if tool_name != TOOL:
            return None
        try:
            from hermes_cli.config import load_config_readonly

            config = load_config_readonly() or {}
            message = guard_call(args or {}, config, _caps(), strict=strict)
        except Exception:
            # A guard bug that blocks every delegation is the greater risk, so let the call through and log loudly.
            logger.warning("routing-kit: check failed; letting this call through", exc_info=True)
            return None
        if message:
            logger.warning("routing-kit: delegate_task blocked\n%s", message)
            return {"action": "block", "message": message}
        return None

    ctx.register_hook("pre_tool_call", _pre_tool_call)
    logger.info("routing-kit active (strict_unknown_model=%s, capabilities=%s)", strict, caps_paths)
    # The `hermes routing-kit ...` command. The guard must keep working on a Hermes without this feature.
    if hasattr(ctx, "register_cli_command"):
        from .cli import register as register_cli

        register_cli(ctx)
    # Read-only skills, loaded as `routing-kit:<name>`: map curation and the delegation policy.
    skills = (
        ("model-map", "Use when building or changing the subagent model map. Curate, check, apply."),
        ("subagent-orchestration", "Use when delegating tasks with routing-kit. Route, brief, verify."),
    )
    if hasattr(ctx, "register_skill"):
        for name, description in skills:
            skill = _DIR / "skills" / name / "SKILL.md"
            if skill.is_file():
                ctx.register_skill(name, skill, description=description)
