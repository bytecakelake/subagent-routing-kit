#!/usr/bin/env python3
"""Collect the capabilities of the given models from each channel's source into one JSON file for the judge.

The judge (core/eligibility) reads only this file. Each channel has its own source:

- openrouter: the public OpenRouter model list API (no API key needed).
- chatgpt-plan: the model catalog in the public Codex repo (models.json). Only models visible to accounts are used.
- claude-plan: core/spec/claude-plan-capabilities.json (transcribed by hand from the docs, since there is no public catalog).

Uses orjson and httpx (requirements.txt).

Examples:

\b
python core/catalog/build_capabilities.py --model chatgpt-plan:gpt-6.2-sol --model claude-plan:claude-opus-5-5 --out caps.json
python core/catalog/build_capabilities.py --routes routes.json --out caps.json   # every model in a route record list (core/routes.py)
"""
import datetime
import hashlib
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import FilePath, Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # lets core be imported when run directly as a script

from core import cliutil, jsonio  # noqa: E402
from core.catalog import _http  # noqa: E402
from core.routes import CHANNELS, wanted_models  # noqa: E402

MODELS_URL = "https://openrouter.ai/api/v1/models"
CODEX_CATALOG_URL = "https://raw.githubusercontent.com/openai/codex/main/codex-rs/models-manager/models.json"
CLAUDE_PLAN_CAPS = ROOT / "core" / "spec" / "claude-plan-capabilities.json"
SCHEMA = 1


def extract_caps(m):
    """Convert one OpenRouter model API entry into a capability dict for the judge."""
    params = m.get("supported_parameters") or []
    reasoning = m.get("reasoning") or {}
    efforts = reasoning.get("supported_efforts")
    pricing = m.get("pricing") or {}
    thresholds = [o["min_prompt_tokens"] for o in (pricing.get("overrides") or []) if "min_prompt_tokens" in o]
    return {
        "context_tokens": m.get("context_length"),
        "input_modalities": sorted((m.get("architecture") or {}).get("input_modalities") or []),
        "supports_tools": "tools" in params,
        "supports_reasoning": "reasoning" in params,
        "reasoning_mandatory": bool(reasoning.get("mandatory")),
        # None means "the list of selectable efforts is not published"; distinct from an empty list.
        "supported_efforts": list(efforts) if isinstance(efforts, list) else None,
        "long_context_surcharge_tokens": min(thresholds) if thresholds else None,
        "free": str(pricing.get("prompt")) == "0" and str(pricing.get("completion")) == "0",
    }


def extract_codex_caps(m):
    """Convert one Codex catalog entry into a capability dict for the judge. Values the catalog lacks are not invented."""
    efforts = [lv["effort"] for lv in m.get("supported_reasoning_levels") or []]
    if not efforts:
        raise SystemExit(f"{m['slug']}: the catalog has no reasoning effort list, so the rules cannot be applied")
    return {
        "context_tokens": m["context_window"],
        "input_modalities": sorted(m.get("input_modalities") or []),
        # Every catalog entry has a shell tool type.
        "supports_tools": True,
        "supports_reasoning": True,
        # The advertised efforts do not include none, so reasoning is treated as mandatory.
        "reasoning_mandatory": "none" not in efforts,
        "supported_efforts": efforts,
        # Billed against the subscription quota; there is no per-token price tier.
        "long_context_surcharge_tokens": None,
        "free": False,
        # ChatGPT plans that include this model; matched against the user's plan when picking routes.
        "plans": sorted(m.get("available_in_plans") or []),
    }


def parse_model_args(items):
    """Split a 'channel:model' string into a (channel, model) pair. Model IDs may contain ':', so split only at the first one."""
    out = []
    for item in items:
        channel, sep, model = item.partition(":")
        if not sep or channel not in CHANNELS or not model:
            raise ValueError(f"{item!r}: must be 'channel:model' (channels: {', '.join(CHANNELS)})")
        if (channel, model) not in out:
            out.append((channel, model))
    return out


def unknown_channels(wanted):
    return [f"{c}:{m}" for c, m in wanted if c not in CHANNELS]


def _fetch(client, url, path):
    if path:
        raw = pathlib.Path(path).read_bytes()
        return raw, {"file": pathlib.Path(path).name, "sha256": hashlib.sha256(raw).hexdigest()}
    return _http.get_bytes(client, url), {"url": url}


def load_sources(channels, models_json=None, codex_catalog=None, claude_caps=CLAUDE_PLAN_CAPS, timeout=60):
    """Read only the sources of the channels needed. {channel: (model dict, source)}"""
    channels = set(channels)
    out = {}
    with _http.new_client(timeout) as client:
        if "openrouter" in channels:
            raw, src = _fetch(client, MODELS_URL, models_json)
            out["openrouter"] = ({m["id"]: m for m in jsonio.loads(raw)["data"]}, src)
        if "chatgpt-plan" in channels:
            raw, src = _fetch(client, CODEX_CATALOG_URL, codex_catalog)
            # Hidden entries (special programs) are not used as routes for regular accounts.
            listed = {m["slug"]: m for m in jsonio.loads(raw)["models"] if m.get("visibility") == "list"}
            out["chatgpt-plan"] = (listed, src)
    if "claude-plan" in channels:
        doc = jsonio.load_path(claude_caps)
        out["claude-plan"] = (doc["models"], {"file": pathlib.Path(claude_caps).name,
                                              "collected_at": doc["collected_at"]})
    return out


EXTRACT = {"openrouter": extract_caps, "chatgpt-plan": extract_codex_caps, "claude-plan": dict}


def build(sources, wanted):
    """(capability dict, list of 'channel:model' entries missing from the source). A missing model is a typo in the ID or a model that channel does not offer."""
    missing = [f"{c}:{m}" for c, m in wanted if m not in sources[c][0]]
    found = [(c, m) for c, m in wanted if m in sources[c][0]]
    return {m: EXTRACT[c](sources[c][0][m]) for c, m in sorted(found, key=lambda x: x[1])}, missing


def collect(wanted, collected_at, **source_args):
    """(capability document, models missing from the source). wanted must hold only (channel, model) pairs of known channels."""
    sources = load_sources({c for c, _ in wanted}, **source_args)
    caps, missing = build(sources, wanted)
    doc = {"schema": SCHEMA, "collected_at": collected_at,
           "source": {c: src for c, (_, src) in sorted(sources.items())}, "models": caps}
    return doc, missing


class Args(cliutil.Args):
    models: list[str]
    routes: Optional[FilePath] = None
    out: pathlib.Path
    models_json: Optional[FilePath] = None
    codex_catalog: Optional[FilePath] = None
    claude_caps: FilePath
    collected_at: datetime.date
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    out: Annotated[pathlib.Path, typer.Option(help="Path to write the result JSON")],
    model: Annotated[Optional[list[str]], typer.Option(help="'channel:model' to collect. Repeatable")] = None,
    routes: Annotated[Optional[pathlib.Path], typer.Option(help="Route record list JSON. Collects every model it uses (fallbacks included)")] = None,
    models_json: Annotated[Optional[pathlib.Path], typer.Option(help="Pre-downloaded OpenRouter /models response. Fetched from the public API if omitted")] = None,
    codex_catalog: Annotated[Optional[pathlib.Path], typer.Option(help="Pre-downloaded Codex models.json. Fetched from the public repo if omitted")] = None,
    claude_caps: Annotated[pathlib.Path, typer.Option(help="Claude plan model capability file", show_default="core/spec/claude-plan-capabilities.json")] = CLAUDE_PLAN_CAPS,
    collected_at: Annotated[Optional[str], typer.Option(help="Collection date YYYY-MM-DD. Default: today")] = None,
    timeout: Annotated[int, typer.Option(help="Request timeout (seconds)")] = 60,
):
    a = cliutil.parse_args(Args, models=model or [], routes=routes, out=out, models_json=models_json,
                           codex_catalog=codex_catalog, claude_caps=claude_caps,
                           collected_at=collected_at or datetime.date.today().isoformat(), timeout=timeout)
    try:
        wanted = parse_model_args(a.models)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from None
    if a.routes:
        wanted += [p for p in wanted_models(jsonio.load_path(a.routes)) if p not in wanted]
    if not wanted:
        raise typer.BadParameter("--model or --routes is required")
    bad = unknown_channels(wanted)
    if bad:
        raise typer.BadParameter("Unknown channel: " + ", ".join(bad))
    doc, missing = collect(wanted, a.collected_at.isoformat(), models_json=a.models_json,
                           codex_catalog=a.codex_catalog, claude_caps=a.claude_caps, timeout=a.timeout)
    if missing:
        print("Models missing from the source: " + ", ".join(missing), file=sys.stderr)
        raise typer.Exit(1)
    a.out.write_text(jsonio.dumps(doc, indent=True, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {a.out}: {len(doc['models'])} models, collected_at={doc['collected_at']}")


if __name__ == "__main__":
    app()
