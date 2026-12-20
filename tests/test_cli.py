"""CLI (typer) behavior tests. pydantic models validate the values, so check that violating input is rejected with exit code 2.

No external network and no real Hermes config (the --apply path is not executed).
"""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from typer.testing import CliRunner

from adapters.hermes import apply_model_map, routing_kit, sync_plugin, sync_skill, validate_installed
from core.catalog import build_capabilities, inspect_endpoints, list_models

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAP = ROOT / "tests" / "fixtures" / "model-map.json"
RUNNER = CliRunner()


def run(app, *args, **kw):
    return RUNNER.invoke(app, list(args), **kw)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = pathlib.Path(self._tmp.name)

    def write(self, name, text):
        p = self.tmp / name
        p.write_text(text, encoding="utf-8")
        return p


class Help(unittest.TestCase):
    def test_every_cli_has_help(self):
        for mod in (build_capabilities, inspect_endpoints, list_models, routing_kit,
                    sync_plugin, sync_skill, validate_installed):
            r = run(mod.app, "--help")
            self.assertEqual(r.exit_code, 0, mod.__name__)
            self.assertIn("Usage", r.output, mod.__name__)

    def test_no_completion_install_options(self):
        self.assertNotIn("--install-completion", run(inspect_endpoints.app, "--help").output)


class InspectEndpointsValidation(TempDirCase):
    def call(self, *args):
        return run(inspect_endpoints.app, *args)

    def test_requires_exactly_one_source(self):
        out = str(self.tmp / "o.json")
        specs = self.write("s.json", "[]")
        none = self.call("--out", out)
        both = self.call("--ids", "a/b", "--from-routes", str(specs), "--out", out)
        for r in (none, both):
            self.assertEqual(r.exit_code, 2, r.output)
            self.assertIn("exactly one", r.output)

    def test_ids_must_not_contain_whitespace(self):
        r = self.call("--ids", "a b", "--out", str(self.tmp / "o.json"))
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--ids[0]", r.output)

    def test_positive_numbers_required(self):
        for flag in ("--timeout", "--workers"):
            r = self.call("--ids", "a/b", "--out", str(self.tmp / "o.json"), flag, "0")
            self.assertEqual(r.exit_code, 2, flag)
            self.assertIn(flag, r.output)

    def test_missing_routes_file_is_rejected_with_the_path(self):
        missing = self.tmp / "nope.json"
        r = self.call("--from-routes", str(missing), "--out", str(self.tmp / "o.json"))
        self.assertEqual(r.exit_code, 2)
        self.assertIn(str(missing), r.output)

    def test_space_separated_ids_are_not_supported(self):
        # Before (argparse), --ids a b c passed. Now the option must be repeated.
        r = self.call("--ids", "a/b", "c/d", "--out", str(self.tmp / "o.json"))
        self.assertEqual(r.exit_code, 2)
        self.assertIn("c/d", r.output)

    def test_out_is_required(self):
        self.assertEqual(self.call("--ids", "a/b").exit_code, 2)


class BuildCapabilitiesCli(TempDirCase):
    def files(self):
        specs = self.write("specs.json", json.dumps([{"name": "r1", "channel": "openrouter", "model": "x/y"},
                                                     {"name": "r2", "channel": "openrouter", "model": "x/y"}]))
        models = self.write("models.json", json.dumps({"data": [{"id": "x/y", "context_length": 1000, "other": 1}]}))
        return specs, models

    def test_offline_build_writes_sorted_capabilities(self):
        specs, models = self.files()
        out = self.tmp / "caps.json"
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--out", str(out),
                "--collected-at", "2026-01-02")
        self.assertEqual(r.exit_code, 0, r.output)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(doc["collected_at"], "2026-01-02")
        self.assertEqual(doc["source"]["openrouter"]["file"], "models.json")
        self.assertEqual(list(doc["models"]), ["x/y"])
        self.assertEqual(doc["models"]["x/y"]["context_tokens"], 1000)
        self.assertTrue(out.read_text(encoding="utf-8").endswith("}\n"))

    def test_default_collected_at_is_today(self):
        import datetime

        specs, models = self.files()
        out = self.tmp / "caps.json"
        run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--out", str(out))
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["collected_at"], datetime.date.today().isoformat())

    def test_invalid_date_is_rejected(self):
        specs, models = self.files()
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models),
                "--out", str(self.tmp / "o.json"), "--collected-at", "2026-13-45")
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--collected-at", r.output)

    def test_missing_input_files_and_bad_timeout_are_rejected(self):
        specs, models = self.files()
        out = str(self.tmp / "o.json")
        self.assertEqual(run(build_capabilities.app, "--routes", str(self.tmp / "x"), "--out", out).exit_code, 2)
        self.assertEqual(run(build_capabilities.app, "--routes", str(specs), "--models-json", str(self.tmp / "x"),
                             "--out", out).exit_code, 2)
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--out", out,
                "--timeout", "0")
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--timeout", r.output)

    def test_model_missing_from_listing_fails(self):
        specs, _ = self.files()
        models = self.write("m2.json", json.dumps({"data": [{"id": "other/model"}]}))
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--out", str(self.tmp / "o.json"))
        self.assertEqual(r.exit_code, 1)
        self.assertIn("x/y", r.output)


    def test_offline_build_merges_plan_channels(self):
        specs = self.write("specs.json", json.dumps([
            {"name": "a", "channel": "openrouter", "model": "x/y"},
            {"name": "b", "channel": "chatgpt-plan", "model": "gpt-9-sol"},
            {"name": "c", "channel": "claude-plan", "model": "claude-z-9"}]))
        models = self.write("models.json", json.dumps({"data": [{"id": "x/y", "context_length": 1000}]}))
        codex = self.write("codex.json", json.dumps({"models": [
            {"slug": "gpt-9-sol", "visibility": "list", "context_window": 272000, "input_modalities": ["text"],
             "supported_reasoning_levels": [{"effort": "low"}]}]}))
        claude = self.write("claude.json", json.dumps({"collected_at": "2026-01-01", "models": {
            "claude-z-9": {"context_tokens": 7}}}))
        out = self.tmp / "caps.json"
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--codex-catalog",
                str(codex), "--claude-caps", str(claude), "--out", str(out), "--collected-at", "2026-01-02")
        self.assertEqual(r.exit_code, 0, r.output)
        doc = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(sorted(doc["source"]), ["chatgpt-plan", "claude-plan", "openrouter"])
        self.assertEqual(doc["models"]["gpt-9-sol"]["supported_efforts"], ["low"])
        self.assertEqual(doc["models"]["claude-z-9"], {"context_tokens": 7})

    def test_route_without_a_known_channel_is_rejected(self):
        _, models = self.files()
        specs = self.write("bare.json", json.dumps([{"name": "r1", "model": "x/y"}]))
        r = run(build_capabilities.app, "--routes", str(specs), "--models-json", str(models), "--out", str(self.tmp / "o.json"))
        self.assertEqual(r.exit_code, 2)
        self.assertIn("x/y", r.output)

    def test_model_option_takes_channel_and_id(self):
        _, models = self.files()
        out = self.tmp / "caps.json"
        r = run(build_capabilities.app, "--model", "openrouter:x/y", "--models-json", str(models), "--out", str(out))
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(list(json.loads(out.read_text(encoding="utf-8"))["models"]), ["x/y"])
        for bad in ("x/y", "nowhere:x/y", "openrouter:"):
            self.assertEqual(run(build_capabilities.app, "--model", bad, "--out", str(out)).exit_code, 2, bad)

    def test_nothing_to_collect_is_a_usage_error(self):
        self.assertEqual(run(build_capabilities.app, "--out", str(self.tmp / "o.json")).exit_code, 2)


class SyncCli(TempDirCase):
    def test_checks_pass_on_the_repo(self):
        for mod in (sync_plugin, sync_skill):
            r = run(mod.app, "--check")
            self.assertEqual(r.exit_code, 0, f"{mod.__name__}: {r.output}")

    def sandbox(self, mod):
        src, dst = self.write("src.txt", "new"), self.tmp / "out" / "dst.txt"
        if mod is sync_plugin:
            return mock.patch.multiple(mod, ROOT=self.tmp, MAPPING=((src, dst),), KIT=self.tmp / "kit",
                                       SKILL_DST=self.tmp / "skill"), src, dst
        return mock.patch.multiple(mod, ROOT=self.tmp, MAPPING={src: dst}), src, dst

    def test_check_detects_drift_without_writing_then_sync_fixes_it(self):
        for mod in (sync_plugin, sync_skill):
            patch, src, dst = self.sandbox(mod)
            with patch:
                r = run(mod.app, "--check")
                self.assertEqual(r.exit_code, 1, mod.__name__)
                self.assertIn("DRIFT", r.output)
                self.assertFalse(dst.exists())
                self.assertEqual(run(mod.app).exit_code, 0)
                self.assertEqual(dst.read_text(encoding="utf-8"), "new")
                self.assertEqual(run(mod.app, "--check").exit_code, 0)
            dst.unlink()
            dst.parent.rmdir()


    def test_one_source_feeds_both_the_guard_and_the_kit(self):
        # Regression: as a dict, the duplicate source key dropped the guard copy from the sync.
        dsts = [dst for _, dst in sync_plugin.MAPPING]
        for name in ("capabilities.json", "eligibility_rules.py"):
            self.assertIn(sync_plugin.PLUGIN / name, dsts)
        self.assertIn(sync_plugin.KIT / "core" / "spec" / "model-capabilities.json", dsts)

    def test_stray_kit_file_is_reported_then_removed(self):
        (self.tmp / "kit").mkdir()
        src, dst = self.write("src.txt", "new"), self.write("kit/dst.txt", "new")
        stray = self.write("kit/old.py", "x")
        with mock.patch.multiple(sync_plugin, ROOT=self.tmp, KIT=self.tmp / "kit", MAPPING=((src, dst),),
                                 SKILL_DST=self.tmp / "skill"):
            r = run(sync_plugin.app, "--check")
            self.assertEqual(r.exit_code, 1)
            self.assertIn("kit/old.py (stray)", r.output)
            self.assertTrue(stray.exists())
            self.assertEqual(run(sync_plugin.app).exit_code, 0)
            self.assertFalse(stray.exists())
            self.assertEqual(run(sync_plugin.app, "--check").exit_code, 0)

    def test_stray_file_in_the_bundled_skill_is_reported_then_removed(self):
        (self.tmp / "skill" / "references").mkdir(parents=True)
        src, dst = self.write("src.txt", "new"), self.write("skill/SKILL.md", "new")
        stray = self.write("skill/references/old.md", "x")
        with mock.patch.multiple(sync_plugin, ROOT=self.tmp, KIT=self.tmp / "kit", MAPPING=((src, dst),),
                                 SKILL_DST=self.tmp / "skill"):
            r = run(sync_plugin.app, "--check")
            self.assertEqual(r.exit_code, 1)
            self.assertIn("skill/references/old.md (stray)", r.output)
            self.assertTrue(stray.exists())
            self.assertEqual(run(sync_plugin.app).exit_code, 0)
            self.assertFalse(stray.exists())
            self.assertTrue(dst.exists())

    def test_the_orchestration_skill_copy_covers_every_source_file(self):
        copied = {dst.relative_to(sync_plugin.SKILL_DST).as_posix()
                  for _, dst in sync_plugin.MAPPING if sync_plugin.SKILL_DST in dst.parents}
        source = {f.relative_to(sync_plugin.SKILL_SRC).as_posix()
                  for f in sync_plugin.SKILL_SRC.rglob("*")
                  if f.is_file() and "__pycache__" not in f.parts and not f.name.startswith(".")}
        self.assertEqual(copied, source)
        self.assertIn("SKILL.md", copied)

    def test_editor_leftovers_in_the_skill_source_are_not_shipped(self):
        src = self.tmp / "skill-src"
        (src / "references").mkdir(parents=True)
        for name in ("SKILL.md", "references/a.md", ".DS_Store", "SKILL.md~", "references/.a.md.swp"):
            self.write("skill-src/" + name, "x")
        with mock.patch.object(sync_plugin, "SKILL_SRC", src):
            shipped = [f.relative_to(src).as_posix() for f in sync_plugin.skill_files()]
        self.assertEqual(shipped, ["SKILL.md", "references/a.md"])


class ValidateInstalledCli(TempDirCase):
    def test_hermes_home_is_required(self):
        r = run(validate_installed.app, env={"HERMES_HOME": ""})
        self.assertEqual(r.exit_code, 2)
        self.assertIn("HERMES_HOME", r.output)

    def test_hermes_home_must_be_a_directory(self):
        r = run(validate_installed.app, "--hermes-home", str(self.tmp / "missing"))
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--hermes-home", r.output)

    def test_env_var_is_used_when_the_option_is_absent(self):
        with mock.patch.object(validate_installed, "run", return_value={"checks": [], "passed": 0, "count": 0}) as m:
            r = run(validate_installed.app, env={"HERMES_HOME": str(self.tmp)})
        self.assertEqual(r.exit_code, 0, r.output)
        m.assert_called_once_with(self.tmp, None)

    def test_failed_probe_exits_nonzero_and_writes_result(self):
        result = {"checks": [{"name": "a", "passed": False}], "passed": 0, "count": 1}
        out = self.tmp / "r.json"
        with mock.patch.object(validate_installed, "run", return_value=result):
            r = run(validate_installed.app, "--hermes-home", str(self.tmp), "--out", str(out))
        self.assertEqual(r.exit_code, 1)
        self.assertIn("FAIL a", r.output)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["count"], 1)


class ApplyCli(TempDirCase):
    def call(self, *args):
        return run(routing_kit.app, "apply", "--file", str(MAP), "--offline", "--data-dir", str(self.tmp),
                   "--config", str(self.tmp / "config.yaml"), *args)

    def test_restart_requires_apply(self):
        r = self.call("--restart")
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--apply", r.output)

    def test_restart_all_requires_restart(self):
        r = self.call("--apply", "--restart-all")
        self.assertEqual(r.exit_code, 2)
        self.assertIn("--restart", r.output)

    def test_default_run_checks_and_writes_nothing(self):
        with mock.patch.object(apply_model_map, "hermes_exe", side_effect=AssertionError("must not run")):
            r = self.call()
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("Check passed", r.output)
        self.assertIn("Nothing was written", r.output)

    def test_short_flags_are_accepted(self):
        self.assertEqual(self.call("-p", "biser", "-y").exit_code, 0)

    def test_file_is_required_and_must_exist(self):
        self.assertEqual(run(routing_kit.app, "apply").exit_code, 2)
        self.assertEqual(run(routing_kit.app, "apply", "--file", "/nonexistent/p.json").exit_code, 2)

    def test_a_broken_map_is_refused(self):
        data = json.loads(MAP.read_text(encoding="utf-8"))
        data["default"] = "Ghost"
        bad = self.write("bad.json", json.dumps(data))
        r = run(routing_kit.app, "apply", "--file", str(bad), "--offline", "--data-dir", str(self.tmp),
                "--config", str(self.tmp / "config.yaml"), "--apply")
        self.assertEqual(r.exit_code, 1)
        self.assertIn("Ghost", r.output)


class ApplyModelMapApplyPath(TempDirCase):
    """Test the --apply path with the hermes calls faked (the real config and executable are never touched)."""

    def setUp(self):
        super().setUp()
        self.cfg = self.write("config.yaml", "existing: true\n")
        self.calls = []

    def fake_run(self, *, fail_set=False, readback=True, fail_restart=False):
        def run_(exe, profile, args, timeout=180):
            self.calls.append((profile, tuple(args[:2])))
            if args[:2] == ["config", "set"]:
                return (3, "boom") if fail_set else (0, "")
            if args[:2] == ["config", "get"]:
                text = "model_map " + " ".join(o["name"] for o in json.loads(MAP.read_text(encoding="utf-8"))["options"])
                return 0, (text + " M-Haiku-Balanced") if readback else ""
            if args[:2] == ["gateway", "restart"]:
                return (4, "restart failed") if fail_restart else (0, "restarted")
            return 0, "running"
        return run_

    def apply(self, *flags, **fake):
        patches = [mock.patch.object(apply_model_map, "hermes_exe", return_value="hermes"),
                   mock.patch.object(apply_model_map, "run", self.fake_run(**fake)),
                   mock.patch.object(apply_model_map.time, "sleep")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return run(routing_kit.app, "apply", "--file", str(MAP), "--offline", "--data-dir", str(self.tmp / "data"),
                   "--apply", "--config", str(self.cfg), *flags, input="")

    def backups(self):
        root = self.tmp / "backups" / "config"
        return sorted(root.glob("config.yaml.model-map.*"), reverse=True) if root.is_dir() else []

    def test_success_backs_up_sets_twice_and_verifies(self):
        r = self.apply(readback=True)
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.backups()[0].read_text(encoding="utf-8"), "existing: true\n")
        self.assertEqual([c[1] for c in self.calls].count(("config", "set")), 2)
        self.assertIn("Applied:", r.output)

    def test_backup_follows_the_hermes_layout_and_leaves_nothing_beside_config(self):
        self.assertEqual(self.apply().exit_code, 0)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.name != "data"), ["backups", "config.yaml"])

    def test_unchanged_config_reuses_the_newest_backup(self):
        with mock.patch.object(apply_model_map.time, "strftime", return_value="20260101-000001"):
            self.apply()
        with mock.patch.object(apply_model_map.time, "strftime", return_value="20260101-000002"):
            r = self.apply()
        self.assertEqual(len(self.backups()), 1)
        self.assertIn(str(self.backups()[0]), r.output)

    def test_only_the_newest_backups_survive(self):
        root = self.tmp / "backups" / "config"
        root.mkdir(parents=True)
        for i in range(apply_model_map.BACKUP_KEEP + 2):
            (root / f"config.yaml.model-map.20260101-00000{i}").write_text(f"old {i}\n", encoding="utf-8")
        (root / "config.yaml.good.20260101-000000").write_text("hermes\n", encoding="utf-8")
        self.apply()
        self.assertEqual(len(self.backups()), apply_model_map.BACKUP_KEEP)
        self.assertEqual(self.backups()[0].read_text(encoding="utf-8"), "existing: true\n")
        self.assertTrue((root / "config.yaml.good.20260101-000000").exists())  # Hermes' own backups are left alone

    def test_legacy_sibling_backups_move_into_the_backup_dir(self):
        self.write("config.yaml.before-model-map-20261102-190801", "legacy\n")
        self.write("config.yaml.bak-my-note", "mine\n")
        self.apply()
        self.assertFalse((self.tmp / "config.yaml.before-model-map-20261102-190801").exists())
        self.assertIn("config.yaml.model-map.20261102-190801", [p.name for p in self.backups()])
        self.assertTrue((self.tmp / "config.yaml.bak-my-note").exists())  # copies the user made by hand stay as they are

    def test_set_failure_stops_after_the_first_call_and_points_to_the_backup(self):
        r = self.apply(fail_set=True)
        self.assertEqual(r.exit_code, 1)
        self.assertEqual([c[1] for c in self.calls].count(("config", "set")), 1)
        self.assertIn("Restore from the backup", r.output)

    def test_readback_mismatch_exits_nonzero(self):
        r = self.apply(readback=False)
        self.assertEqual(r.exit_code, 1)
        self.assertIn("read-back mismatch", r.output)

    def test_restart_with_yes_runs_and_reports(self):
        r = self.apply("--restart", "-y")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn(("", ("gateway", "restart")), self.calls)

    def test_restart_failure_exits_nonzero(self):
        r = self.apply("--restart", "-y", fail_restart=True)
        self.assertEqual(r.exit_code, 1)
        self.assertIn("Could not confirm the restart", r.output)

    def test_restart_without_confirmation_is_skipped(self):
        r = self.apply("--restart")  # empty input (EOF) means no restart
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertNotIn(("", ("gateway", "restart")), self.calls)
        self.assertIn("Restart skipped", r.output)

    def test_profile_is_passed_to_every_hermes_call(self):
        self.apply("-p", "biser")
        self.assertTrue(self.calls)
        self.assertEqual({c[0] for c in self.calls}, {"biser"})


if __name__ == "__main__":
    unittest.main()
