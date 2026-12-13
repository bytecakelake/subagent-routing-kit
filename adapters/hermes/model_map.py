"""Read and check Hermes' delegation.backends.model_map.

The source of truth for the model map is the user's Hermes config itself. Whether the user edits config.yaml by hand
or an agent edits it with `hermes routing-kit apply` or `hermes config set`, the same check (problems) applies.
Capability data lives in the plugin data folder:

- capabilities.json: written by `hermes routing-kit check`, which collects only the models the map uses from their sources.
- capabilities.local.json: written by the user (or an agent) for models from providers the kit cannot collect.
  Same format ({"models": {model: capabilities}}); takes precedence over collected values.
"""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import jsonio  # noqa: E402
from core.routes import route_problems  # noqa: E402

# Hermes provider -> kit channel. Subscription channels draw on the plan quota through account OAuth.
# claude-plan is the DirectSDK plugin, which uses the Claude plan quota through the official claude CLI.
PROVIDER_CHANNELS = {
    "openrouter": "openrouter",
    "openai-codex": "chatgpt-plan",
    "claude-subscription-directsdk-experimental": "claude-plan",
}
#: Validation rules of the installed advanced-delegation plugin (store.py::validate_route) and the keys model_map.py reads.
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"})
SERVICE_TIERS = frozenset({"", "normal", "fast", "ultrafast"})
KEYS = frozenset({"name", "description", "provider", "model", "base_url", "api_key", "api_mode",
                  "reasoning_effort", "service_tier", "fallback_providers"})
BUNDLED_CAPS = ROOT / "core" / "spec" / "model-capabilities.json"
COLLECTED = "capabilities.json"
LOCAL = "capabilities.local.json"
PLUGIN_NAME = "routing-guard"


def config_path(explicit=None):
    """config.yaml location, in order: --config, HERMES_HOME, %LOCALAPPDATA%\\hermes, ~/.hermes."""
    if explicit:
        return pathlib.Path(explicit)
    home = os.environ.get("HERMES_HOME")
    if home:
        return pathlib.Path(home) / "config.yaml"
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return pathlib.Path(local) / "hermes" / "config.yaml"
    return pathlib.Path.home() / ".hermes" / "config.yaml"


def data_dir(explicit=None, cfg=None):
    """Plugin data folder for capability data. It survives plugin updates and follows the profile."""
    if explicit:
        return pathlib.Path(explicit)
    env = os.environ.get("ROUTING_KIT_DATA")
    if env:
        return pathlib.Path(env)
    return pathlib.Path(cfg or config_path()).parent / "plugin-data" / PLUGIN_NAME


def _yaml_load(text):
    # Inside Hermes use Hermes' YAML module; in the repo dev environment use PyYAML (no new dependency).
    try:
        import hermes_yaml as yaml
    except ImportError:
        import yaml
    return yaml.safe_load(text)


def read_map(cfg):
    """(backend, options, default) from the config file. An empty list if there is no map."""
    doc = _yaml_load(pathlib.Path(cfg).read_text(encoding="utf-8")) or {}
    dep = doc.get("delegation") or {}
    block = (dep.get("backends") or {}).get("model_map") or {}
    return str(dep.get("backend") or ""), list(block.get("options") or []), block.get("default")


def to_routes(options):
    """Hermes options to route records (core/routes.py). The channel of an unknown provider is None."""
    out = []
    for o in options:
        out.append({
            "name": o.get("name"), "channel": PROVIDER_CHANNELS.get(o.get("provider")), "model": o.get("model"),
            "reasoning_effort": o.get("reasoning_effort"), "service_tier": o.get("service_tier"),
            "description": o.get("description") or "",
            "fallbacks": [{"channel": PROVIDER_CHANNELS.get(f.get("provider")), "model": f.get("model")}
                          for f in o.get("fallback_providers") or () if isinstance(f, dict)],
        })
    return out


def hermes_problems(options, default):
    """Options the installed Hermes would silently skip, reject, or read differently than intended."""
    errs = []
    for o in options:
        name = o.get("name")
        if not isinstance(name, str) or not NAME_RE.match(name):
            errs.append(f"{name!r}: a name starts with a letter or digit, uses only letters, digits, '.', '_' and '-', and has at most 64 characters")
        extra = set(o) - KEYS
        if extra:
            errs.append(f"{name}: keys model_map does not read {sorted(extra)}")
        if not str(o.get("model") or "").strip():
            errs.append(f"{name}: no model")
        if not (str(o.get("provider") or "").strip() or str(o.get("base_url") or "").strip()):
            errs.append(f"{name}: provider or base_url is required")
        effort = o.get("reasoning_effort")
        if effort not in (None, "") and effort not in EFFORTS:
            errs.append(f"{name}: reasoning effort {effort!r} is not a Hermes value ({', '.join(sorted(EFFORTS))})")
        tier = o.get("service_tier")
        if tier is not None and tier not in SERVICE_TIERS:
            errs.append(f"{name}: speed tier {tier!r} must be one of normal/fast/ultrafast")
        fb = o.get("fallback_providers", None)
        if fb is None:
            # Without the key the route inherits delegation.fallback_providers, silently adding a fallback nobody chose.
            errs.append(f"{name}: fallback_providers must be set ([] for no fallback); without it the global setting is inherited")
        elif not isinstance(fb, list) or not all(isinstance(f, dict) and f.get("provider") and f.get("model") for f in fb):
            errs.append(f"{name}: fallback_providers must be a list of {{provider, model}} entries")
    if not options:
        errs.append("the model map has no routes")
    return errs


def load_caps_doc(data=None):
    """Capability data for the checks: bundled snapshot < collected values < user-written values. {model: capabilities}"""
    merged = {}
    for path in (BUNDLED_CAPS, *((pathlib.Path(data) / n) for n in (COLLECTED, LOCAL) if data)):
        if pathlib.Path(path).is_file():
            merged.update(jsonio.load_path(path).get("models") or {})
    return merged


def problems(options, default, caps_doc):
    """Whether the map may go into the config. A list of problem messages (empty means it passes)."""
    errs = hermes_problems(options, default)
    if errs:
        return errs  # content rules cannot apply to a malformed map
    return route_problems(to_routes(options), default, caps_doc)
