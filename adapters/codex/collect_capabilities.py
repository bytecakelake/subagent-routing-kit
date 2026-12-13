#!/usr/bin/env python3
"""Build a capability snapshot from the model catalog bundled with the Codex CLI (`codex debug models --bundled`).

No network or login needed. The snapshot is only a copy of "the catalog bundled with that CLI version"; it is not
guaranteed to match the models an account actually sees or values the server changes later.

  python adapters/codex/collect_capabilities.py --catalog models.json --codex-version 0.169.0
  python adapters/codex/collect_capabilities.py --codex-bin /path/to/codex      # run it and read the output
"""
import datetime
import json
import pathlib
import subprocess
import sys
from typing import Annotated, Optional

import typer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil  # noqa: E402

OUT = ROOT / "adapters" / "codex" / "model-capabilities.json"
COMMAND = "codex debug models --bundled"


def build_snapshot(catalog: dict, *, codex_version: str, collected_at: str) -> dict:
    """Convert the catalog into the format core/eligibility reads. Values the catalog lacks are not invented."""
    models, hidden = {}, []
    for m in catalog["models"]:
        slug = m["slug"]
        if m.get("visibility") != "list":
            hidden.append(slug)
            continue
        efforts = [lv["effort"] for lv in m.get("supported_reasoning_levels") or []]
        if not efforts:
            raise ValueError(f"{slug}: the catalog has no reasoning effort list, so the rules cannot be applied")
        models[slug] = {
            "context_tokens": m["context_window"],
            "max_context_window": m.get("max_context_window"),
            "free": False,
            "input_modalities": sorted(m.get("input_modalities") or []),
            "long_context_surcharge_tokens": None,  # not in the catalog -> unknown
            # The catalog's advertised efforts do not include none, so reasoning is treated as mandatory (the rules reject none).
            "reasoning_mandatory": True,
            "supported_efforts": efforts,
            "supports_reasoning": True,
            "supports_tools": True,  # every entry in the bundled catalog has the shell tool type
            "multi_agent_version": m.get("multi_agent_version"),
        }
    return {
        "collected_at": collected_at,
        "source": {"codex_version": codex_version, "command": COMMAND,
                   "note": "Copy of the catalog bundled with the CLI. Not guaranteed to match what an account sees or later server-side changes."},
        "excluded_hidden": sorted(hidden),
        "models": dict(sorted(models.items())),
    }


def _run(codex_bin, *args) -> str:
    return subprocess.run([str(codex_bin), *args], capture_output=True, text=True, check=True).stdout


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    catalog: Annotated[Optional[pathlib.Path], typer.Option("--catalog", help="JSON file with the debug models output", exists=True)] = None,
    codex_bin: Annotated[Optional[pathlib.Path], typer.Option("--codex-bin", help="codex executable")] = None,
    codex_version: Annotated[Optional[str], typer.Option("--codex-version", help="CLI version that produced the catalog")] = None,
    out: Annotated[pathlib.Path, typer.Option("--out", show_default="adapters/codex/model-capabilities.json")] = OUT,
):
    if bool(catalog) == bool(codex_bin):
        raise typer.BadParameter("give exactly one of --catalog and --codex-bin")
    if codex_bin:
        data = json.loads(_run(codex_bin, "debug", "models", "--bundled"))
        codex_version = codex_version or _run(codex_bin, "--version").split()[-1]
    else:
        if not codex_version:
            raise typer.BadParameter("--codex-version is required with --catalog")
        data = json.loads(catalog.read_text(encoding="utf-8"))
    snap = build_snapshot(data, codex_version=codex_version, collected_at=datetime.date.today().isoformat())
    out.write_text(json.dumps(snap, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(snap['models'])} models, {len(snap['excluded_hidden'])} hidden excluded)")


if __name__ == "__main__":
    app()
