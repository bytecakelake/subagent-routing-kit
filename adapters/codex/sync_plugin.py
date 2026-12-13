#!/usr/bin/env python3
"""Copy core's judge and policy and the Codex capability snapshot into the Codex plugin folder.

The plugin is installed as a copy and cannot read core/ outside the repo. This script makes the copies;
--check exits non-zero if a copy differs from its source (without touching files).

  python adapters/codex/sync_plugin.py          # copy
  python adapters/codex/sync_plugin.py --check  # only check that the copies match
"""
import pathlib
import sys
from typing import Annotated

import typer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # lets core be imported when run directly as a script

from core import cliutil  # noqa: E402

PLUGIN = ROOT / "adapters" / "codex" / "marketplace" / "plugins" / "subagent-routing-kit"
SKILL = PLUGIN / "skills" / "subagent-orchestration"
MAPPING = {
    ROOT / "core" / "eligibility" / "rules.py": PLUGIN / "scripts" / "eligibility_rules.py",
    ROOT / "adapters" / "codex" / "model-capabilities.json": PLUGIN / "scripts" / "capabilities.json",
    ROOT / "core" / "policy" / "orchestration-policy.md": SKILL / "references" / "orchestration-policy.md",
    ROOT / "core" / "policy" / "routing-policy.md": SKILL / "references" / "routing-policy.md",
    ROOT / "core" / "policy" / "task-contract.md": SKILL / "templates" / "task-contract.md",
    ROOT / "core" / "spec" / "output-contract.schema.json": SKILL / "templates" / "output-contract.schema.json",
}


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    check: Annotated[bool, typer.Option("--check", help="Only check that the copies match; copy nothing")] = False,
):
    drift = []
    for src, dst in MAPPING.items():
        want = src.read_bytes()
        have = dst.read_bytes() if dst.exists() else None
        if have == want:
            continue
        drift.append(dst.relative_to(ROOT).as_posix())
        if not check:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(want)
    if check:
        if drift:
            print("DRIFT:", *drift, sep="\n  ")
            raise typer.Exit(1)
        print("OK: Codex plugin copies match their sources")
        return
    print("updated:" if drift else "already in sync", *drift, sep="\n  " if drift else "")


if __name__ == "__main__":
    app()
