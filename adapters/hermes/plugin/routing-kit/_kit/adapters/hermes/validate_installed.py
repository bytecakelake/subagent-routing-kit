#!/usr/bin/env python3
"""Check offline that the installed Hermes interprets the model map as intended.

Makes no inference calls. Runs the conversion functions of the installed Hermes source unmodified.
Needs the Hermes source location: --hermes-home or the HERMES_HOME environment variable
(uses <hermes-home>/hermes-agent and <hermes-home>/plugins/advanced-delegation/model_map.py)

\b
python adapters/hermes/validate_installed.py --hermes-home /hermes-home [--file map.json] [--out installed-probes.json]
(without --file, the current model map in that home's config.yaml is used)

This check depends on the installed version. Re-run it when the version changes; passing does not mean real calls succeed.
"""
import ast
import json
import logging
import pathlib
import sys
import typing
from types import SimpleNamespace
from typing import Annotated, Optional

import typer
from pydantic import DirectoryPath, FilePath

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # lets core be imported when run directly as a script

from adapters.hermes.model_map import read_map  # noqa: E402
from core import cliutil  # noqa: E402

PLUGIN_NAMES = {"BACKEND", "SETTINGS_PATH", "ROUTE_FIELDS", "_warned"}
PLUGIN_FUNCS = {"_warn_once", "_text", "_entry_problem", "configured_options"}


def load_plugin_parser(model_map_py):
    """Compile only the option parser functions verbatim instead of importing the whole plugin (it has optional dependencies)."""
    tree = ast.parse(pathlib.Path(model_map_py).read_text(encoding="utf-8"))
    body = []
    for n in tree.body:
        if isinstance(n, ast.FunctionDef) and n.name in PLUGIN_FUNCS:
            body.append(n)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id in PLUGIN_NAMES for t in targets):
                body.append(n)
    found = {n.name for n in body if isinstance(n, ast.FunctionDef)}
    if found != PLUGIN_FUNCS:
        raise SystemExit(f"functions not found in the plugin: {sorted(PLUGIN_FUNCS - found)} (the plugin structure may have changed)")
    ns = {"Any": typing.Any, "Mapping": typing.Mapping, "logger": logging.getLogger("probe")}
    exec(compile(ast.Module(body=body, type_ignores=[]), "installed-model-map", "exec"), ns)
    return ns


def load_inheritance(config_py):
    tree = ast.parse(pathlib.Path(config_py).read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))
             and n.name in ("ResolvedReasoning", "_child_reasoning")]
    ns = {"NamedTuple": typing.NamedTuple, "Optional": typing.Optional, "Any": typing.Any,
          "logger": logging.getLogger("probe")}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "installed-inheritance", "exec"), ns)
    return ns["_child_reasoning"]


def run(hermes_home, map_file=None):
    home = pathlib.Path(hermes_home)
    agent_dir = home / "hermes-agent"
    plugin = home / "plugins" / "advanced-delegation" / "model_map.py"
    for p in (agent_dir, plugin):
        if not p.exists():
            raise SystemExit(f"path does not exist: {p}")
    sys.path.insert(0, str(agent_dir))
    from hermes_constants import parse_reasoning_effort  # noqa: E402
    from tools.delegate_tool_tuning import task_service_tier  # noqa: E402

    checks = []

    def check(name, ok):
        checks.append({"name": name, "passed": bool(ok)})

    check("actual-none-means-disabled", parse_reasoning_effort("none") == {"enabled": False})
    pin = task_service_tier("normal", {"provider": "openrouter", "model": "qwen/qwen3.8-flash",
                                       "request_overrides": {"service_tier": "priority",
                                                             "extra_body": {"speed": "fast", "retain": 1}}},
                            SimpleNamespace())
    check("actual-normal-clears-inherited-speed",
          pin["request_overrides"] == {"extra_body": {"retain": 1}} and pin["service_tier"] is None)

    child_reasoning = load_inheritance(agent_dir / "tools" / "delegate_tool_config.py")
    parent = SimpleNamespace(reasoning_config={"enabled": True, "effort": "high"})
    check("actual-missing-route-inherits-global",
          child_reasoning(parent, {"reasoning_effort": "medium"}, None) == {"enabled": True, "effort": "medium"})
    check("actual-missing-route-inherits-parent", child_reasoning(parent, {}, None) == parent.reasoning_config)
    check("actual-explicit-none-blocks-inheritance",
          child_reasoning(parent, {"reasoning_effort": "medium"}, "none") == {"enabled": False})

    # check how the installed plugin's option parser reads the map
    if map_file:
        proposal = json.loads(pathlib.Path(map_file).read_text(encoding="utf-8"))
    else:
        _, options, default = read_map(home / "config.yaml")
        proposal = {"options": options, "default": default}
    parsed = load_plugin_parser(plugin)["configured_options"]({"options": proposal["options"]})
    names = [o["name"] for o in proposal["options"]]
    routes = [parsed[n]["route"] for n in parsed]
    check("installed-parser-keeps-every-option-in-order", list(parsed) == names)
    check("installed-parser-keeps-explicit-effort-and-tier",
          all(r.get("reasoning_effort") and r.get("service_tier") for r in routes))
    check("installed-parser-keeps-declared-fallback",
          [r.get("fallback_providers") for r in routes] == [o["fallback_providers"] for o in proposal["options"]])
    check("map-default-is-an-option", proposal["default"] in parsed)
    return {"kind": "installed Hermes conversion-function probes, NOT inference",
            "checks": checks, "passed": sum(c["passed"] for c in checks), "count": len(checks),
            "routes": len(names), "unique_models": len({o["model"] for o in proposal["options"]})}


class Args(cliutil.Args):
    hermes_home: DirectoryPath
    file: Optional[FilePath] = None
    out: Optional[pathlib.Path] = None


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    hermes_home: Annotated[Optional[pathlib.Path], typer.Option(envvar="HERMES_HOME", help="Hermes home folder. Can also be set with HERMES_HOME")] = None,
    file: Annotated[Optional[pathlib.Path], typer.Option(help="Model map JSON to check. Defaults to the current map in the config")] = None,
    out: Annotated[Optional[pathlib.Path], typer.Option(help="Path to write the result JSON (print only if omitted)")] = None,
):
    if hermes_home is None:
        raise typer.BadParameter("--hermes-home or the HERMES_HOME environment variable is required")
    a = cliutil.parse_args(Args, hermes_home=hermes_home, file=file, out=out)
    result = run(a.hermes_home, a.file)
    for c in result["checks"]:
        print(("PASS " if c["passed"] else "FAIL ") + c["name"])
    print(f"{result['passed']}/{result['count']} passed")
    if a.out:
        a.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result["passed"] != result["count"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
