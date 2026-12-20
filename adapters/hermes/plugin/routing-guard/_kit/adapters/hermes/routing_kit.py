#!/usr/bin/env python3
"""Commands to show, check and write the Hermes model map (delegation.backends.model_map).

The source of truth for the model map is the Hermes config. Whether the user edited config.yaml by hand or an agent
edited it, `check` applies the same rules. An agent exports with `show --json`, edits, and writes with `apply`.

\b
python adapters/hermes/routing_kit.py show                    # summary of the current map
python adapters/hermes/routing_kit.py show --json > map.json  # editable JSON (exported without api_key)
python adapters/hermes/routing_kit.py check                   # check the map in the current config (refreshes capability data)
python adapters/hermes/routing_kit.py apply --file map.json   # check only
python adapters/hermes/routing_kit.py apply --file map.json --apply   # backup -> hermes config set -> read-back
python adapters/hermes/routing_kit.py update --apply          # move pinned models to the newest version in the family
python adapters/hermes/routing_kit.py latest                  # whether newer versions of the pinned models exist
"""
import datetime
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import FilePath, model_validator

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adapters.hermes import apply_model_map as writer  # noqa: E402
from adapters.hermes import model_map as mm  # noqa: E402
from core import cliutil, jsonio  # noqa: E402
from core.catalog import check_latest  # noqa: E402
from core.catalog.build_capabilities import collect  # noqa: E402
from core.routes import CHANNELS, description_fields, wanted_models  # noqa: E402

SECRET_KEYS = ("api_key",)
app = typer.Typer(add_completion=False, pretty_exceptions_enable=False, rich_markup_mode=None,
                  no_args_is_help=True, help=__doc__)


def _load(file, cfg):
    """(options, default). From the JSON file if given, otherwise from the map in the config."""
    if file:
        data = jsonio.load_path(file)
        return list(data.get("options") or []), data.get("default")
    if not cfg.is_file():
        raise typer.BadParameter(f"config.yaml not found: {cfg} (set it with --config)")
    backend, options, default = mm.read_map(cfg)
    if options and backend != "model_map":
        print(f"Note: delegation.backend is {backend!r}, so this map is not in use right now", file=sys.stderr)
    return options, default


def without_secrets(options):
    return [{k: v for k, v in o.items() if k not in SECRET_KEYS} for o in options]


def carry_secrets(options, current):
    """Carry over secret values missing from the edited copy (the ones show --json leaves out) from the current route of the same name."""
    old = {o.get("name"): o for o in current}
    out = []
    for o in options:
        o = dict(o)
        for k in SECRET_KEYS:
            if k not in o and k in (old.get(o.get("name")) or {}):
                o[k] = old[o["name"]][k]
        out.append(o)
    return out


def refresh_caps(options, data):
    """Collect capabilities from the sources for the map's models (fallbacks included) on channels the kit knows, and write
    them to data/capabilities.json. Returns the models missing from the sources (an ID typo or a model the channel does not offer)."""
    wanted = [(c, m) for c, m in wanted_models(mm.to_routes(options)) if c in CHANNELS and m]
    if not wanted:
        return []
    doc, missing = collect(wanted, datetime.date.today().isoformat())
    data.mkdir(parents=True, exist_ok=True)
    (data / mm.COLLECTED).write_text(jsonio.dumps(doc, indent=True, sort_keys=True) + "\n", encoding="utf-8")
    return missing


def verify(options, default, data, offline):
    """List of problems. Unless offline, refresh the capability data first."""
    errs = mm.hermes_problems(options, default)
    if errs:
        return errs
    missing = [] if offline else refresh_caps(options, data)
    errs = [f"{m}: not in the channel's model list (an ID typo, or a model that subscription or provider does not offer)" for m in missing]
    errs += mm.problems(options, default, mm.load_caps_doc(data))
    unknown = sorted({o.get("provider") for o in options if o.get("provider") not in mm.PROVIDER_CHANNELS})
    if unknown:
        print(f"Note: models from providers the kit does not know ({unknown}) are checked only if you write their capabilities in {data / mm.LOCAL}",
              file=sys.stderr)
    return errs


def summary(options, default):
    lines = []
    for o in options:
        f = description_fields(o.get("description") or "")
        fb = ", ".join(f"{x.get('provider')}/{x.get('model')}" for x in o.get("fallback_providers") or ()) or "-"
        mark = "*" if o.get("name") == default else " "
        lines.append(f"{mark} {o.get('name'):<24} {o.get('provider')}/{o.get('model')}  "
                     f"reasoning={o.get('reasoning_effort')}  tier={f.get('tier')}  billing={f.get('billing')}  fallback: {fb}")
    return "\n".join(lines) + f"\n(* default route, {len(options)} routes)"


def write_map(options, default, cfg, profile="", hermes=""):
    """Back up the config, write the map with `hermes config set`, and read it back. Returns the hermes executable."""
    exe = writer.hermes_exe(hermes)
    if not cfg.is_file():
        raise SystemExit(f"config.yaml not found: {cfg}\n  Set it with --config.")
    backup = writer.backup_config(cfg)
    print(f"Backup: {backup}")
    payload = jsonio.dumps({"options": options, "default": default})
    for step in (["config", "set", "delegation.backends.model_map", payload],
                 ["config", "set", "delegation.backend", "model_map"]):
        code, out = writer.run(exe, profile, step)
        if code != 0:
            raise SystemExit(f"Failed: hermes {' '.join(step[:3])} (exit {code})\n{out.strip()[:500]}\n"
                             f"  Restore from the backup: copy \"{backup}\" \"{cfg}\"")
    bad = writer.read_back(exe, profile, cfg, options, default)
    if bad:
        print("read-back mismatch:", *bad, sep="\n  ")
        print(f"  To roll back: copy \"{backup}\" \"{cfg}\"")
        raise typer.Exit(1)
    print(f"Applied: {len(options)} routes and default route {default} are in the config")
    return exe


def planned_updates(report):
    """{(channel, current model): newest model} for rows with a newer version in the same family."""
    return {(r["channel"], r["model"]): r["newer"][0] for r in report if r["status"] == "newer" and r["newer"]}


def replace_models(options, updates):
    """Copy of the options with each (channel, model) in updates swapped, fallback targets included.
    Names, efforts and descriptions stay: a newer version in the same family keeps the route's role."""
    def swap(provider, model):
        return updates.get((mm.PROVIDER_CHANNELS.get(provider), model), model)

    out = []
    for o in options:
        o = dict(o, model=swap(o.get("provider"), o.get("model")))
        o["fallback_providers"] = [dict(f, model=swap(f.get("provider"), f.get("model"))) if isinstance(f, dict) else f
                                   for f in o.get("fallback_providers") or []]
        out.append(o)
    return out


class Common(cliutil.Args):
    file: Optional[FilePath] = None
    config: pathlib.Path
    data_dir: pathlib.Path


def _common(file, config, data_dir):
    cfg = mm.config_path(config)
    return cliutil.parse_args(Common, file=file, config=cfg, data_dir=mm.data_dir(data_dir, cfg))


FileOpt = Annotated[Optional[pathlib.Path], typer.Option(help="Use this JSON ({options, default}) instead of the config")]
ConfigOpt = Annotated[Optional[str], typer.Option(help="Path to config.yaml (default: the config in HERMES_HOME)")]
DataOpt = Annotated[Optional[str], typer.Option(help="Capability data folder (default: <config dir>/plugin-data/routing-guard)")]
OfflineOpt = Annotated[bool, typer.Option("--offline", help="Check with the capability data on hand, without refreshing from the sources")]


@app.command(help="Summarize the current model map. --json prints editable JSON (secrets excluded).")
def show(file: FileOpt = None, config: ConfigOpt = None, data_dir: DataOpt = None,
         as_json: Annotated[bool, typer.Option("--json", help="Print as editable JSON")] = False):
    a = _common(file, config, data_dir)
    options, default = _load(a.file, a.config)
    if as_json:
        print(jsonio.dumps({"options": without_secrets(options), "default": default}, indent=True))
    else:
        print(summary(options, default))


@app.command(help="Check the model map against the rules, including a config you edited by hand. Exit code 1 on problems.")
def check(file: FileOpt = None, config: ConfigOpt = None, data_dir: DataOpt = None, offline: OfflineOpt = False):
    a = _common(file, config, data_dir)
    options, default = _load(a.file, a.config)
    errs = verify(options, default, a.data_dir, offline)
    if errs:
        print("Problems:", *errs, sep="\n  ")
        raise typer.Exit(1)
    print(f"Check passed: {len(options)} routes, default route {default}")


class ApplyArgs(cliutil.Args):
    apply: bool
    restart: bool
    restart_all: bool

    @model_validator(mode="after")
    def _dependent_flags(self):
        if self.restart and not self.apply:
            raise ValueError("use --restart together with --apply (it never restarts without applying)")
        if self.restart_all and not self.restart:
            raise ValueError("use --restart-all together with --restart (it has no effect without a restart)")
        return self


@app.command(help="Check a JSON model map, then write it to the config. Without --apply, only check.")
def apply(
    file: Annotated[pathlib.Path, typer.Option(help="Model map JSON to write ({options, default})")],
    config: ConfigOpt = None, data_dir: DataOpt = None, offline: OfflineOpt = False,
    do_apply: Annotated[bool, typer.Option("--apply", help="Back up, then apply for real with hermes config set")] = False,
    restart: Annotated[bool, typer.Option("--restart", help="Also restart the gateway after applying (cuts off running conversations)")] = False,
    restart_all: Annotated[bool, typer.Option("--restart-all", help="On restart, stop the gateways of every profile")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the restart confirmation prompt")] = False,
    profile: Annotated[str, typer.Option("--profile", "-p", help="Target Hermes profile (default: the active profile)")] = "",
    hermes: Annotated[str, typer.Option(help="Path to the hermes executable")] = "",
):
    a = _common(file, config, data_dir)
    f = cliutil.parse_args(ApplyArgs, apply=do_apply, restart=restart, restart_all=restart_all)
    options, default = _load(a.file, None)
    if a.config.is_file():
        options = carry_secrets(options, mm.read_map(a.config)[1])
    errs = verify(options, default, a.data_dir, offline)
    if errs:
        print("Apply stopped. Fix these problems first:", *errs, sep="\n  ")
        raise typer.Exit(1)
    print(f"Check passed: {len(options)} routes / {len({o['model'] for o in options})} models, default route {default}")
    if not f.apply:
        print("Nothing was written. Use --apply to apply for real.")
        return
    exe = write_map(options, default, a.config, profile, hermes)
    restart_cmd = "hermes gateway " + "restart -y"
    if not f.restart:
        print(f"Next: {restart_cmd} (or restart from the app), then check the route list in a new session")
        return
    if not yes:
        try:
            answer = input("Restart the gateway now? Running conversations, cron jobs and background delegations will be cut off [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print(f"Restart skipped. Later: {restart_cmd}")
            return
    if writer.restart_gateway(exe, profile, f.restart_all) != 0:
        print("Could not confirm the restart. Check with `hermes gateway status`.")
        raise typer.Exit(1)
    print("Restarted. Check the delegate_task option list in a new session.")


@app.command(help="Report newer versions of the map's pinned models or models that disappeared. Exit code 1 if any. Never edits the map.")
def latest(file: FileOpt = None, config: ConfigOpt = None,
           chatgpt_plan: Annotated[str, typer.Option(help="ChatGPT plan name (an available_in_plans value in the Codex catalog)")] = "plus"):
    a = _common(file, config, None)
    options, _ = _load(a.file, a.config)
    report = check_latest.run(mm.to_routes(options), chatgpt_plan)
    if check_latest.needs_attention(report):
        raise typer.Exit(1)


@app.command(help="Move pinned models to the newest version in the same family, check the result, and with --apply "
                  "write it. Missing models and failed checks are only reported. Exit code 1 when something needs a person.")
def update(
    config: ConfigOpt = None, data_dir: DataOpt = None,
    chatgpt_plan: Annotated[str, typer.Option(help="ChatGPT plan name (an available_in_plans value in the Codex catalog)")] = "plus",
    do_apply: Annotated[bool, typer.Option("--apply", help="Back up, then write the updated map with hermes config set")] = False,
    json_out: Annotated[Optional[pathlib.Path], typer.Option(help="Also save the result as JSON")] = None,
    profile: Annotated[str, typer.Option("--profile", "-p", help="Target Hermes profile (default: the active profile)")] = "",
    hermes: Annotated[str, typer.Option(help="Path to the hermes executable")] = "",
):
    a = _common(None, config, data_dir)
    options, default = _load(None, a.config)
    report = check_latest.run(mm.to_routes(options), chatgpt_plan)
    updates = planned_updates(report)
    result = {"updates": [{"channel": c, "from": m, "to": n,
                           "routes": next(r["routes"] for r in report if (r["channel"], r["model"]) == (c, m))}
                          for (c, m), n in updates.items()],
              "missing": [r for r in report if r["status"] == "missing"], "problems": [], "applied": False}
    if updates:
        new_options = replace_models(options, updates)
        result["problems"] = verify(new_options, default, a.data_dir, offline=False)
        print()
        for u in result["updates"]:
            print(f"Update: {u['channel']}:{u['from']} -> {u['to']} ({', '.join(u['routes'])})")
        if result["problems"]:
            print("Not applied. The updated map fails the check:", *result["problems"], sep="\n  ")
        elif do_apply:
            write_map(new_options, default, a.config, profile, hermes)
            result["applied"] = True
        else:
            print("Check passed. Nothing was written. Use --apply to apply.")
    if json_out:
        json_out.write_text(jsonio.dumps(result, indent=True) + "\n", encoding="utf-8")
    if result["missing"] or result["problems"]:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
