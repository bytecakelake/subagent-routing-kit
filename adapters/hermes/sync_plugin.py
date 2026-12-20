#!/usr/bin/env python3
"""Copy core's judge, capability data and the orchestration skill into the routing-kit plugin folder.

The plugin is installed as a copy and cannot read core/ outside the repo. This script makes the copies;
--check exits non-zero if a copy differs from its source (without touching files).

  python adapters/hermes/sync_plugin.py          # copy
  python adapters/hermes/sync_plugin.py --check  # only check that the copies match
"""
import pathlib
import sys
from typing import Annotated

import typer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # lets core be imported when run directly as a script

from core import cliutil  # noqa: E402

PLUGIN = ROOT / "adapters" / "hermes" / "plugin" / "routing-kit"
KIT = PLUGIN / "_kit"
# The orchestration skill is authored once, in adapters/hermes/skill; the plugin ships a copy so that one install
# brings it along (registered as `routing-kit:subagent-orchestration`).
SKILL_SRC = ROOT / "adapters" / "hermes" / "skill" / "subagent-orchestration"
SKILL_DST = PLUGIN / "skills" / "subagent-orchestration"


def skill_files():
    """The skill files to ship: the working tree is listed, so leave out editor and OS leftovers."""
    return sorted(f for f in SKILL_SRC.rglob("*")
                  if f.is_file() and "__pycache__" not in f.parts
                  and not f.name.startswith(".") and not f.name.endswith(("~", ".pyc", ".swp")))


# Scripts that `hermes routing-kit ...` runs, and the files they need, kept in _kit/ at their repo-relative paths.
# The scripts find ROOT from their own location, so _kit acts as the repo root.
KIT_FILES = (
    "core/__init__.py", "core/cliutil.py", "core/jsonio.py", "core/routes.py",
    "core/eligibility/__init__.py", "core/eligibility/rules.py",
    "core/catalog/__init__.py", "core/catalog/_http.py", "core/catalog/build_capabilities.py",
    "core/catalog/check_latest.py", "core/catalog/list_models.py",
    "core/spec/model-capabilities.json", "core/spec/claude-plan-capabilities.json",
    "adapters/__init__.py", "adapters/hermes/__init__.py", "adapters/hermes/model_map.py",
    "adapters/hermes/apply_model_map.py", "adapters/hermes/routing_kit.py", "adapters/hermes/validate_installed.py",
)
# (source, copy) pairs. One source feeds both the guard copy and the _kit copy, so this is a list of pairs, not a dict
# (with a dict the duplicate source key would silently drop the guard copy).
MAPPING = (
    (ROOT / "core" / "eligibility" / "rules.py", PLUGIN / "eligibility_rules.py"),
    (ROOT / "core" / "spec" / "model-capabilities.json", PLUGIN / "capabilities.json"),
    *((ROOT / f, KIT / f) for f in KIT_FILES),
    *((f, SKILL_DST / f.relative_to(SKILL_SRC)) for f in skill_files()),
)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    check: Annotated[bool, typer.Option("--check", help="Only check that the copies match; copy nothing")] = False,
):
    drift = []
    for src, dst in MAPPING:
        want = src.read_bytes()
        have = dst.read_bytes() if dst.exists() else None
        if have == want:
            continue
        drift.append(dst.relative_to(ROOT).as_posix())
        if not check:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(want)
    # A file removed from the sources but left in a mirrored folder would make installs ship stale files, so delete it.
    expected = {dst for _, dst in MAPPING}
    for mirror in (KIT, SKILL_DST):
        for stray in sorted(p for p in mirror.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                            and p not in expected) if mirror.exists() else []:
            drift.append(stray.relative_to(ROOT).as_posix() + " (stray)")
            if not check:
                stray.unlink()
    if check:
        if drift:
            print("DRIFT:", *drift, sep="\n  ")
            raise typer.Exit(1)
        print("OK: plugin copies match core")
        return
    print("updated:" if drift else "already in sync", *drift, sep="\n  " if drift else "")


if __name__ == "__main__":
    app()
