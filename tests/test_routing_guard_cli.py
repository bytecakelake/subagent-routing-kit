"""Tests the wiring of the routing-kit plugin's `hermes routing-kit` command.

Hermes is not started; the test mimics exactly how Hermes attaches plugin commands (in hermes_cli/main.py,
_attach_plugin_cli_command: add_parser -> setup_fn -> set_defaults(func=handler)).
"""
import argparse
import importlib.util
import pathlib
import re
import subprocess
import sys
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "adapters" / "hermes" / "plugin" / "routing-kit"


def load_plugin():
    spec = importlib.util.spec_from_file_location(
        "routing_guard_cli_plugin", PLUGIN / "__init__.py", submodule_search_locations=[str(PLUGIN)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["routing_guard_cli_plugin"] = module
    spec.loader.exec_module(module)
    return module


class Ctx:
    def __init__(self, with_cli=True):
        self.hooks, self.cli = {}, {}
        if with_cli:
            self.register_cli_command = lambda **kw: self.cli.__setitem__(kw["name"], kw)

    def get_config(self, key, default=None):
        return default

    def register_hook(self, name, fn):
        self.hooks[name] = fn


PLUGIN_MODULE = load_plugin()
CLI = importlib.import_module("routing_guard_cli_plugin.cli")


def hermes_parser():
    ctx = Ctx()
    PLUGIN_MODULE.register(ctx)
    info = ctx.cli["routing-kit"]
    top = argparse.ArgumentParser(prog="hermes")
    subs = top.add_subparsers(dest="command")
    p = subs.add_parser(info["name"], help=info["help"], description=info["description"])
    info["setup_fn"](p)
    p.set_defaults(func=info["handler_fn"])
    return top


class Registration(unittest.TestCase):
    def test_registers_hook_and_cli_command(self):
        ctx = Ctx()
        PLUGIN_MODULE.register(ctx)
        self.assertIn("pre_tool_call", ctx.hooks)
        self.assertEqual(list(ctx.cli), ["routing-kit"])

    def _registered_skills(self):
        ctx = Ctx()
        ctx.skills = {}
        ctx.register_skill = lambda name, path, description="": ctx.skills.__setitem__(name, (path, description))
        PLUGIN_MODULE.register(ctx)
        return ctx.skills

    def test_bundles_the_model_map_and_orchestration_skills(self):
        skills = self._registered_skills()
        self.assertEqual(sorted(skills), ["model-map", "subagent-orchestration"])
        for path, description in skills.values():
            self.assertTrue(pathlib.Path(path).is_file())
            self.assertTrue(description.startswith("Use when"))
            self.assertLessEqual(len(description), 90)

    def test_bundled_orchestration_skill_ships_its_references(self):
        path, _ = self._registered_skills()["subagent-orchestration"]
        folder = pathlib.Path(path).parent
        for rel in ("references/orchestration-policy.md", "references/routing-policy.md",
                    "templates/task-contract.md", "templates/output-contract.schema.json"):
            self.assertTrue((folder / rel).is_file(), rel)

    def test_plugin_identity_is_one_name(self):
        # Folder, manifest name and PLUGIN_NAME must agree, or settings and data land under different names.
        manifest = (PLUGIN / "plugin.yaml").read_text(encoding="utf-8")
        self.assertIn("name: routing-kit\n", manifest)
        self.assertEqual(PLUGIN.name, "routing-kit")
        self.assertEqual(PLUGIN_MODULE.PLUGIN_NAME, "routing-kit")
        # cli decides where `check` stores capability data; the guard reads it from the same folder.
        self.assertEqual(CLI.PLUGIN_NAME, PLUGIN_MODULE.PLUGIN_NAME)

    def test_guard_still_loads_on_a_hermes_without_cli_commands(self):
        ctx = Ctx(with_cli=False)
        PLUGIN_MODULE.register(ctx)
        self.assertIn("pre_tool_call", ctx.hooks)


class Parsing(unittest.TestCase):
    def parse(self, *argv):
        return hermes_parser().parse_args(list(argv))

    def test_script_options_pass_through_untouched(self):
        a = self.parse("routing-kit", "apply", "--apply", "--restart")
        self.assertEqual((a.routing_kit_command, a.rest), ("apply", ["--apply", "--restart"]))

    def test_help_goes_to_the_script_not_argparse(self):
        a = self.parse("routing-kit", "latest", "--help")
        self.assertEqual(a.rest, ["--help"])

    def test_no_arguments_pass_nothing(self):
        self.assertEqual(self.parse("routing-kit", "check").rest, [])

    def test_doctor_takes_no_passthrough(self):
        self.assertEqual(self.parse("routing-kit", "doctor").routing_kit_command, "doctor")


class Dispatch(unittest.TestCase):
    def test_each_command_runs_its_kit_script_with_this_python(self):
        for name, (rel, sub, _) in CLI.COMMANDS.items():
            argv = CLI.build_argv(name, ["--x"], None)
            self.assertEqual(argv[:2], [sys.executable, str(CLI.KIT / rel)], name)
            self.assertEqual(argv[2:], ([sub] if sub else []) + ["--x"], name)
            self.assertTrue((CLI.KIT / rel).is_file(), f"{rel} copy missing: run sync_plugin.py")

    @unittest.skipUnless(importlib.util.find_spec("typer"), "typer not installed (a run that checks the plugin path only)")
    def test_map_commands_reach_the_matching_routing_kit_subcommand(self):
        from typer.main import get_command

        rk = CLI.KIT / CLI.ROUTING_KIT
        sys.path.insert(0, str(CLI.KIT))
        try:
            spec = importlib.util.spec_from_file_location("kit_routing_kit", rk)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        finally:
            sys.path.remove(str(CLI.KIT))
        subs = set(get_command(mod.app).commands)
        self.assertEqual({sub for rel, sub, _ in CLI.COMMANDS.values() if rel == CLI.ROUTING_KIT}, subs)

    def test_validate_defaults_to_the_current_hermes_home(self):
        self.assertEqual(CLI.build_argv("validate", [], "/h")[-2:], ["--hermes-home", "/h"])
        self.assertNotIn("/h", CLI.build_argv("validate", ["--hermes-home", "/other"], "/h"))
        self.assertNotIn("/h", CLI.build_argv("validate", ["--hermes-home=/other"], "/h"))

    def test_child_sees_the_same_profile_and_utf8(self):
        env = CLI.child_env("/h", pathlib.Path("/d"))
        self.assertEqual((env["HERMES_HOME"], env["PYTHONUTF8"], env["ROUTING_KIT_DATA"]), ("/h", "1", str(pathlib.Path("/d"))))

    def test_install_schedule_writes_the_host_script_once(self):
        import contextlib
        import io
        import tempfile

        with tempfile.TemporaryDirectory() as d, mock.patch.object(CLI, "_hermes_home", return_value=d), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(CLI.install_schedule(), 0)
            script = pathlib.Path(d) / "scripts" / CLI.SCHEDULE_SCRIPT
            body = script.read_text(encoding="utf-8")
            self.assertIn('"routing-kit", "update", "--apply"', body)
            compile(body, str(script), "exec")  # the written script is valid Python
            self.assertEqual(CLI.install_schedule(), 0)  # idempotent
            self.assertEqual(script.read_text(encoding="utf-8"), body)

    def test_missing_dependencies_stop_before_running(self):
        a = hermes_parser().parse_args(["routing-kit", "apply"])
        with mock.patch.object(CLI, "missing_dependencies", return_value=["orjson"]), \
                mock.patch.object(CLI.subprocess, "run") as run:
            self.assertEqual(a.func(a), 1)
        run.assert_not_called()

    def test_exit_code_of_the_script_is_returned(self):
        a = hermes_parser().parse_args(["routing-kit", "apply", "--bogus"])
        with mock.patch.object(CLI, "missing_dependencies", return_value=[]), \
                mock.patch.object(CLI.subprocess, "run", return_value=subprocess.CompletedProcess([], 2)) as run:
            self.assertEqual(a.func(a), 2)
        self.assertEqual(run.call_args.args[0][2:], ["apply", "--bogus"])


class Manifest(unittest.TestCase):
    def test_declared_dependencies_match_requirements_txt(self):
        reqs = [ln.strip() for ln in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]
        manifest = (PLUGIN / "plugin.yaml").read_text(encoding="utf-8")
        declared = re.findall(r'^\s+- "([^"]+)"\s*$', manifest.split("python_dependencies:", 1)[1], re.M)
        self.assertEqual(declared, reqs)
        self.assertEqual(sorted(CLI.REQUIRED), sorted(re.split(r"[<>=!]", r, maxsplit=1)[0] for r in reqs))


if __name__ == "__main__":
    unittest.main()
