#!/usr/bin/env python3
"""List the models each channel offers with their key capabilities, as evidence when curating routes.

This is not a recommendation list. It shows the models in the source as they are; what to pick depends on the user's request and subscriptions.

- openrouter: the public OpenRouter model list (with prices in USD per million tokens).
- chatgpt-plan: list-visible models in the public Codex catalog. With --plan, only models available on that plan.
- claude-plan: core/spec/claude-plan-capabilities.json (transcribed by hand from the docs, since there is no public catalog).

\b
python core/catalog/list_models.py --channel chatgpt-plan --plan plus
python core/catalog/list_models.py --channel openrouter --search gemini --json
"""
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil, jsonio  # noqa: E402
from core.catalog.build_capabilities import EXTRACT, load_sources  # noqa: E402
from core.routes import CHANNELS  # noqa: E402


def _per_million(value):
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def rows(sources, plan=None, search=None):
    """Turn the sources into rows that are easy to compare. plan filters chatgpt-plan and claude-plan entries by their plans value."""
    out = []
    needle = (search or "").lower()
    for channel in CHANNELS:
        if channel not in sources:
            continue
        for model, raw in sorted(sources[channel][0].items()):
            if needle and needle not in model.lower():
                continue
            try:
                caps = EXTRACT[channel](raw)
            except SystemExit:
                continue  # Codex entries without an effort list cannot be checked, so they are left out
            if plan and channel != "openrouter" and plan not in (caps.get("plans") or ()):
                continue
            row = {"channel": channel, "model": model, **caps}
            if channel == "openrouter":
                pricing = raw.get("pricing") or {}
                row["usd_per_m_input"] = _per_million(pricing.get("prompt"))
                row["usd_per_m_output"] = _per_million(pricing.get("completion"))
            out.append(row)
    return out


def render(table, show_plans=True):
    lines = []
    for r in table:
        efforts = ",".join(r.get("supported_efforts") or ()) or "-"
        extra = ""
        if r["channel"] == "openrouter":
            extra = "free" if r.get("free") else f"${r.get('usd_per_m_input')}/${r.get('usd_per_m_output')} per M"
        else:
            extra = "plans=" + ",".join(r.get("plans") or ()) if show_plans and r.get("plans") else ""
        lines.append(f"{r['channel']}:{r['model']}  ctx={r.get('context_tokens')}  "
                     f"in={'+'.join(r.get('input_modalities') or ())}  effort={efforts}  "
                     f"tools={'y' if r.get('supports_tools') else 'n'}  {extra}".rstrip())
    return "\n".join(lines)


class Args(cliutil.Args):
    channel: list[str]
    plan: Optional[str] = None
    search: Optional[str] = None
    as_json: bool
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    channel: Annotated[Optional[list[str]], typer.Option(help="Channel to show (repeatable). All if omitted")] = None,
    plan: Annotated[Optional[str], typer.Option(help="Subscription plan name (plus, pro, max ...). Only subscription models available on that plan")] = None,
    search: Annotated[Optional[str], typer.Option(help="Filter by a substring of the model ID")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Print as JSON")] = False,
    timeout: Annotated[int, typer.Option(help="Request timeout (seconds)")] = 60,
):
    a = cliutil.parse_args(Args, channel=channel or list(CHANNELS), plan=plan, search=search,
                           as_json=as_json, timeout=timeout)
    bad = [c for c in a.channel if c not in CHANNELS]
    if bad:
        raise typer.BadParameter(f"Unknown channel {bad} (channels: {', '.join(CHANNELS)})")
    table = rows(load_sources(a.channel, timeout=a.timeout), a.plan, a.search)
    print(jsonio.dumps(table, indent=True) if a.as_json else render(table, show_plans=not a.plan))


if __name__ == "__main__":
    app()
