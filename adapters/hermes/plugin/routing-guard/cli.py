"""The `hermes routing-kit ...` command. Standard library only (dependencies may not be installed yet when the plugin loads).

Each subcommand runs a repo script from the _kit/ copy in the plugin folder with the same Python as Hermes.
It runs in a separate process so that generic names such as `core` and `adapters` never pollute the Hermes import path.
Arguments after the subcommand are passed to the script unchanged (`--help` included).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

NAME = "routing-kit"
KIT = Path(__file__).resolve().parent / "_kit"
REQUIRED = ("orjson", "httpx", "pydantic", "typer")
PLUGIN_NAME = "routing-guard"
ROUTING_KIT = "adapters/hermes/routing_kit.py"
# subcommand -> (script, subcommand to pass to the script or None, help)
COMMANDS = {
    "show": (ROUTING_KIT, "show", "Summarize the current model map (--json: editable JSON)"),
    "check": (ROUTING_KIT, "check", "Check the model map, also after editing the config by hand"),
    "apply": (ROUTING_KIT, "apply", "Check a JSON model map and write it to the config (--file required; --apply to apply for real)"),
    "latest": (ROUTING_KIT, "latest", "Check for newer versions of the map's pinned models"),
    "update": (ROUTING_KIT, "update",
               "Move pinned models to the newest version in their family after a check (--apply to write)"),
    "catalog": ("core/catalog/list_models.py", None, "List each channel's models and capabilities (for picking routes)"),
    "validate": ("adapters/hermes/validate_installed.py", None,
                 "Check that the installed Hermes reads the model map as intended (no inference calls)"),
}


def _hermes_home() -> str | None:
    try:
        from hermes_constants import get_hermes_home
        return str(get_hermes_home())
    except Exception:
        return os.environ.get("HERMES_HOME")


def data_dir(home: str | None) -> Path | None:
    """Folder for capability data. It survives plugin updates and removal and follows the profile."""
    try:
        from plugins.plugin_storage import plugin_data_dir
        return plugin_data_dir(PLUGIN_NAME)
    except Exception:
        return Path(home) / "plugin-data" / PLUGIN_NAME if home else None


def missing_dependencies() -> list[str]:
    return [m for m in REQUIRED if importlib.util.find_spec(m) is None]


def _given(rest: list[str], flag: str) -> bool:
    return any(a == flag or a.startswith(flag + "=") for a in rest)


def build_argv(command: str, rest: list[str], home: str | None) -> list[str]:
    script, sub, _ = COMMANDS[command]
    argv = [sys.executable, str(KIT / script), *([sub] if sub else []), *rest]
    # validate needs the Hermes home; default to the current profile's home.
    if command == "validate" and home and not _given(rest, "--hermes-home"):
        argv += ["--hermes-home", home]
    return argv


def child_env(home: str | None, data: Path | None = None) -> dict:
    env = dict(os.environ)
    if home:
        env["HERMES_HOME"] = home  # so the script and the `hermes` it calls see the same profile
    if data:
        env["ROUTING_KIT_DATA"] = str(data)  # where capability data is collected and read
    env["PYTHONUTF8"] = "1"  # keep non-ASCII output intact in the Windows console
    return env


SCHEDULE_SCRIPT = "routing-kit-update.py"
# Runs on the Hermes host from a cron job's `script` field. The sandboxed cron agent cannot run hermes.exe
# or write config.yaml, so the update itself happens here and the agent only reports the printed result.
_SCHEDULE_BODY = '''"""Weekly model map update, written by `hermes routing-kit install-schedule`.

Runs `hermes routing-kit update --apply` on the Hermes host and prints the result for the cron agent.
Always exits 0 so that the agent can report a failure instead of the run aborting.
"""
import os
import shutil
import subprocess
from pathlib import Path

exe = shutil.which("hermes") or str(Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / "bin" / "hermes.exe")
try:
    r = subprocess.run([exe, "routing-kit", "update", "--apply"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"), timeout=1800)
    print(r.stdout.strip())
    if r.stderr.strip():
        print("[stderr]", r.stderr.strip()[-3000:])
    print(f"[exit {r.returncode}]  0 = up to date or applied, 1 = needs a person, other = tool failure")
except Exception as e:  # noqa: BLE001 - reported to the agent
    print(f"[failed to run {exe}] {type(e).__name__}: {e}")
'''


def install_schedule() -> int:
    """Write the host-side cron script into <HERMES_HOME>/scripts (the only place cron accepts scripts)."""
    home = _hermes_home()
    if not home:
        print("Hermes home is unknown; cannot place the script.", file=sys.stderr)
        return 1
    target = Path(home) / "scripts" / SCHEDULE_SCRIPT
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.read_text(encoding="utf-8") == _SCHEDULE_BODY:
        print(f"Already up to date: {target}")
    else:
        target.write_text(_SCHEDULE_BODY, encoding="utf-8")
        print(f"Wrote: {target}")
    print(f"Use it as the `script` of a cron job (script: {SCHEDULE_SCRIPT}); the job's agent reports the output.")
    return 0


def doctor() -> int:
    ok = True
    missing = missing_dependencies()
    if missing:
        ok = False
        print(f"Missing dependencies: {', '.join(missing)}")
        print("  Run `hermes plugins enable routing-guard` again and agree to prepare the dependencies.")
    else:
        print(f"Dependencies: {', '.join(REQUIRED)} all present")
    absent = sorted({rel for rel, _, _ in COMMANDS.values() if not (KIT / rel).is_file()})
    if absent:
        ok = False
        print("Missing script copies:", *absent, sep="\n  ")
    else:
        print(f"Script copies: {KIT}")
    home = _hermes_home()
    print(f"Hermes home: {home or '(unknown)'}")
    data = data_dir(home)
    print(f"Capability data folder: {data or '(unknown)'}")
    return 0 if ok else 1


def setup(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="routing_kit_command", metavar="<command>")
    for name, (_, _, help_text) in COMMANDS.items():
        # Pass the arguments to the script (typer) without parsing them. argparse treats a leading argument that starts
        # with '-' as an option and keeps it out of REMAINDER (so --help and --apply would become "unrecognized arguments"),
        # so this level's option prefix is set to an unused character. --help then reaches the script's real option help.
        p = sub.add_parser(name, help=help_text, add_help=False, prefix_chars="\0")
        p.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("doctor", help="Check that the dependencies and script copies are in place")
    sub.add_parser("install-schedule", help=f"Write the host-side cron script {SCHEDULE_SCRIPT} for weekly model updates")
    parser.set_defaults(routing_kit_parser=parser)


def handle(args) -> int:
    command = getattr(args, "routing_kit_command", None)
    if command is None:
        args.routing_kit_parser.print_help()
        return 0
    if command == "doctor":
        return doctor()
    if command == "install-schedule":
        return install_schedule()
    missing = missing_dependencies()
    if missing:
        print(f"Required packages are missing: {', '.join(missing)}. See `hermes {NAME} doctor`.",
              file=sys.stderr)
        return 1
    home = _hermes_home()
    data = data_dir(home)
    return subprocess.run(build_argv(command, list(args.rest), home), env=child_env(home, data)).returncode


def register(ctx) -> None:
    ctx.register_cli_command(
        name=NAME,
        help="subagent-routing-kit: show, check and write the model map, list models, check for newer models, check the install",
        description="Runs subagent-routing-kit's repo scripts as Hermes commands.\n"
                    "Examples: hermes routing-kit show\n"
                    "          hermes routing-kit check                       (also after editing config.yaml by hand)\n"
                    "          hermes routing-kit catalog --channel chatgpt-plan --plan plus\n"
                    "          hermes routing-kit apply --file map.json --apply\n"
                    "          hermes routing-kit latest\n"
                    "          hermes routing-kit update --apply              (newest version in each family, after a check)",
        setup_fn=setup,
        handler_fn=handle,
    )
