#!/usr/bin/env python3
"""Check whether a newer version in the same family exists for each pinned model ID, or whether a pinned model has disappeared.

Vendors offer no "always latest" alias (Claude IDs are all pinned snapshots, and Codex latest slugs are hidden
entries for special programs), so routes pin exact IDs and this check tells when to update. It never edits routes.
The input is a route record list (core/routes.py).

A family is the model ID with the version number taken out (prefix and suffix). Example: gpt-6.2-sol -> gpt-{v}-sol.
What each channel is compared against:
- openrouter: the public OpenRouter model list.
- chatgpt-plan: models in the public Codex catalog that are list-visible and available on the --chatgpt-plan plan.
- claude-plan: OpenRouter's anthropic/claude-* list, converted to the pinned Claude ID format.

Exit code: 0 = all current, 1 = a newer version or a missing model exists (the alert condition for scheduled runs).

\b
python core/catalog/check_latest.py --routes routes.json
python core/catalog/check_latest.py --routes routes.json --models-json models.json --codex-catalog codex.json --json-out report.json
"""
import pathlib
import re
import sys
from typing import Annotated, Optional

import typer
from pydantic import Field, FilePath

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil, jsonio  # noqa: E402
from core.catalog import _http  # noqa: E402
from core.catalog.build_capabilities import CODEX_CATALOG_URL, MODELS_URL  # noqa: E402

_VERSIONED = re.compile(r"^(?P<pre>.*?)(?P<ver>\d+(?:\.\d+)*)(?P<suf>(?:-[a-z][a-z0-9-]*)?(?::[a-z]+)?)$")
_CLAUDE_NATIVE = re.compile(r"^claude-(?P<fam>[a-z]+)-(?P<major>\d+)(?:-(?P<minor>\d+))?$")
_CLAUDE_GATEWAY = re.compile(r"^anthropic/claude-(?P<fam>[a-z]+)-(?P<major>\d+)(?:\.(?P<minor>\d+))?$")


def family(model):
    """(family key, version tuple). None if no version is found."""
    m = _CLAUDE_NATIVE.match(model)
    if m:
        ver = (int(m["major"]),) + ((int(m["minor"]),) if m["minor"] else ())
        return f"claude-{m['fam']}-{{v}}", ver
    m = _VERSIONED.match(model)
    if not m:
        return None
    return m["pre"] + "{v}" + m["suf"], tuple(int(x) for x in m["ver"].split("."))


def claude_native_ids(gateway_ids):
    """anthropic/claude-sonnet-5.5 -> claude-sonnet-5-5. Non-Claude IDs are dropped."""
    out = []
    for i in gateway_ids:
        m = _CLAUDE_GATEWAY.match(i)
        if m:
            out.append(f"claude-{m['fam']}-{m['major']}" + (f"-{m['minor']}" if m["minor"] else ""))
    return out


def candidates(openrouter_ids, codex_catalog, chatgpt_plan):
    """Set of IDs to compare against, per channel."""
    codex = {m["slug"] for m in codex_catalog["models"]
             if m.get("visibility") == "list" and chatgpt_plan in (m.get("available_in_plans") or [chatgpt_plan])}
    return {"openrouter": set(openrouter_ids), "chatgpt-plan": codex,
            "claude-plan": set(claude_native_ids(openrouter_ids))}


def check(routes, pool):
    """Assign a status per model: latest / newer / missing / unparsed. Channels the kit does not know are skipped."""
    report, seen = [], set()
    for s in routes:
        key = (s.get("channel"), s["model"])
        if key in seen or s.get("channel") not in pool:
            continue
        seen.add(key)
        names = [x["name"] for x in routes if (x.get("channel"), x["model"]) == key]
        ids = pool[s["channel"]]
        row = {"routes": names, "channel": s["channel"], "model": s["model"], "newer": []}
        fam = family(s["model"])
        if fam is None:
            row["status"] = "unparsed"
        else:
            row["newer"] = sorted((i for i in ids if (f := family(i)) and f[0] == fam[0] and f[1] > fam[1]),
                                  key=lambda i: family(i)[1], reverse=True)
            # claude-plan presence is only inferred from a gateway list, so disappearance is not judged.
            if s["channel"] != "claude-plan" and s["model"] not in ids:
                row["status"] = "missing"
            else:
                row["status"] = "newer" if row["newer"] else "latest"
        report.append(row)
    return report


def render(report):
    lines = []
    for r in report:
        head = f"[{r['status']}] {r['channel']}:{r['model']} ({', '.join(r['routes'])})"
        if r["newer"]:
            head += " -> " + ", ".join(r["newer"])
        lines.append(head)
    return "\n".join(lines)


def run(routes, chatgpt_plan="plus", models_json=None, codex_catalog=None, timeout=60):
    """Fetch the sources, run the check, print the result and return the report."""
    with _http.new_client(timeout) as client:
        raw_or = pathlib.Path(models_json).read_bytes() if models_json else _http.get_bytes(client, MODELS_URL)
        raw_cx = pathlib.Path(codex_catalog).read_bytes() if codex_catalog else _http.get_bytes(client, CODEX_CATALOG_URL)
    pool = candidates([m["id"] for m in jsonio.loads(raw_or)["data"]], jsonio.loads(raw_cx), chatgpt_plan)
    report = check(routes, pool)
    print(render(report))
    print(f"\n{len(report)} models checked, {len(needs_attention(report))} need attention")
    return report


def needs_attention(report):
    return [r for r in report if r["status"] in ("newer", "missing")]


class Args(cliutil.Args):
    routes: FilePath
    models_json: Optional[FilePath] = None
    codex_catalog: Optional[FilePath] = None
    chatgpt_plan: str = Field(min_length=1)
    json_out: Optional[pathlib.Path] = None
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    routes: Annotated[pathlib.Path, typer.Option(help="Route record list JSON")],
    models_json: Annotated[Optional[pathlib.Path], typer.Option(help="Pre-downloaded OpenRouter /models response")] = None,
    codex_catalog: Annotated[Optional[pathlib.Path], typer.Option(help="Pre-downloaded Codex models.json")] = None,
    chatgpt_plan: Annotated[str, typer.Option(help="ChatGPT plan name (an available_in_plans value in the Codex catalog)")] = "plus",
    json_out: Annotated[Optional[pathlib.Path], typer.Option(help="Also save the report as JSON")] = None,
    timeout: Annotated[int, typer.Option(help="Request timeout (seconds)")] = 60,
):
    a = cliutil.parse_args(Args, routes=routes, models_json=models_json, codex_catalog=codex_catalog,
                           chatgpt_plan=chatgpt_plan, json_out=json_out, timeout=timeout)
    report = run(jsonio.load_path(a.routes), a.chatgpt_plan, a.models_json, a.codex_catalog, a.timeout)
    if a.json_out:
        a.json_out.write_text(jsonio.dumps(report, indent=True) + "\n", encoding="utf-8")
    if needs_attention(report):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
