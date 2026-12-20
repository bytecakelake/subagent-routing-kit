"""Model map checks (core/routes.py, adapters/hermes/model_map.py) and routing_kit's show and check.

Checks that a config.yaml edited by hand and a map an agent rewrites as JSON go through the same rules.
No network (check runs with --offline or with the collector faked).
"""
import copy
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from typer.testing import CliRunner

from adapters.hermes import model_map as mm
from adapters.hermes import routing_kit as rk
from core import routes as R

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAP = json.loads((ROOT / "tests" / "fixtures" / "model-map.json").read_text(encoding="utf-8"))
CAPS = mm.load_caps_doc()
SOL = {"provider": "openai-codex", "model": "gpt-6.2-sol"}


def options():
    return copy.deepcopy(MAP["options"])


def problems(opts, default=MAP["default"]):
    return mm.problems(opts, default, CAPS)


def by_name(opts, name):
    return next(o for o in opts if o["name"] == name)


class ExampleMap(unittest.TestCase):
    def test_example_map_passes(self):
        self.assertEqual(problems(options()), [])

    def test_routes_carry_channel_and_fallback_targets(self):
        opts = options()
        by_name(opts, "F-Sonnet-Code")["fallback_providers"] = [SOL]
        r = {x["name"]: x for x in mm.to_routes(opts)}
        self.assertEqual(r["F-Sonnet-Code"]["channel"], "claude-plan")
        self.assertEqual(r["F-Sonnet-Code"]["fallbacks"], [{"channel": "chatgpt-plan", "model": "gpt-6.2-sol"}])
        self.assertEqual(r["MM-Gemini-Reason"]["channel"], "openrouter")


class PluginName(unittest.TestCase):
    def test_data_folder_name_matches_the_plugin_manifest(self):
        # model_map locates <config dir>/plugin-data/<name>; the plugin reads the same folder.
        manifest = (ROOT / "adapters" / "hermes" / "plugin" / "routing-kit" / "plugin.yaml").read_text(encoding="utf-8")
        self.assertIn(f"name: {mm.PLUGIN_NAME}\n", manifest)


class PolicyText(unittest.TestCase):
    def test_policy_lists_exactly_the_checked_model_tiers(self):
        text = (ROOT / "core" / "policy" / "routing-policy.md").read_text(encoding="utf-8")
        line = next(ln for ln in text.splitlines() if ln.startswith("Model tiers a description may declare"))
        self.assertEqual(line.split(": ", 1)[1], ", ".join(f"`{t}`" for t in R.MODEL_TIERS) + ".")


class HermesShape(unittest.TestCase):
    def test_missing_fallback_key_is_rejected_because_it_inherits(self):
        opts = options()
        del opts[0]["fallback_providers"]
        self.assertTrue(any("is inherited" in e for e in problems(opts)))

    def test_bad_name_unknown_key_and_effort(self):
        opts = options()
        opts[0]["name"] = "has space"
        opts[1]["extra_body"] = {}
        opts[2]["reasoning_effort"] = "turbo"
        errs = problems(opts)
        self.assertTrue(any("a name starts" in e for e in errs))
        self.assertTrue(any("extra_body" in e for e in errs))
        self.assertTrue(any("turbo" in e for e in errs))

    def test_fallback_entries_need_provider_and_model(self):
        opts = options()
        opts[0]["fallback_providers"] = ["openai-codex"]
        self.assertTrue(any("{provider, model}" in e for e in problems(opts)))

    def test_empty_map_is_rejected(self):
        self.assertTrue(problems([], "x"))


class Content(unittest.TestCase):
    def test_default_must_exist(self):
        self.assertTrue(any("Ghost" in e for e in problems(options(), "Ghost")))

    def test_duplicate_names(self):
        opts = options()
        opts.append(dict(opts[0]))
        self.assertTrue(any("duplicate" in e for e in problems(opts)))

    def test_description_must_state_tier_effort_and_billing_truthfully(self):
        opts = options()
        o = by_name(opts, "F-Sol-Standard")
        o["reasoning_effort"] = "high"  # the description still says medium
        errs = problems(opts)
        self.assertTrue(any("F-Sol-Standard" in e and "reasoning" in e for e in errs), errs)
        o = by_name(opts, "M-Terra-Quick")
        o["description"] = o["description"].replace("billing=plan quota", "billing=metered")
        o2 = by_name(opts, "L-Luna-Extract")
        o2["description"] = o2["description"].replace("tier=Low", "tier=Cheap")
        errs = problems(opts)
        self.assertTrue(any("M-Terra-Quick" in e and "billing" in e for e in errs), errs)
        self.assertTrue(any("L-Luna-Extract" in e and "tier=" in e for e in errs), errs)

    def test_description_never_mentions_a_fallback(self):
        opts = options()
        by_name(opts, "F-Sol-Standard")["description"] = "Sonnet fallback. " + by_name(opts, "F-Sol-Standard")["description"]
        self.assertTrue(any("do not mention fallback" in e for e in problems(opts)))

    def test_free_tier_needs_a_free_model(self):
        opts = options()
        o = by_name(opts, "MM-MiMo-Inspect")
        o["description"] = o["description"].replace("tier=Multimodal", "tier=Free")
        self.assertTrue(any("tier=Free" in e for e in problems(opts)))

    def test_hard_rules_apply_to_hand_edits(self):
        opts = options()
        by_name(opts, "L-Luna-Extract")["reasoning_effort"] = "none"
        o = by_name(opts, "L-Luna-Extract")
        o["description"] = o["description"].replace("reasoning=low", "reasoning=none")
        self.assertTrue(any("effort_cannot_disable" in e for e in problems(opts)))

    def test_unknown_model_is_rejected_until_described(self):
        opts = options()
        o = by_name(opts, "L-Luna-Extract")
        o["model"] = "gpt-9-mystery"
        self.assertTrue(any("unknown_model" in e for e in problems(opts)))


class Fallbacks(unittest.TestCase):
    def with_fallback(self, route, target):
        opts = options()
        by_name(opts, route)["fallback_providers"] = [target]
        return problems(opts)

    def test_cross_plan_fallback_passes(self):
        self.assertEqual(self.with_fallback("F-Sonnet-Code", SOL), [])

    def test_same_plan_fallback_is_rejected(self):
        errs = self.with_fallback("F-Astra-Deep", SOL)
        self.assertTrue(any("same subscription" in e for e in errs), errs)

    def test_plan_to_metered_fallback_is_rejected(self):
        errs = self.with_fallback("F-Sol-Standard", {"provider": "openrouter", "model": "google/gemini-4-argon"})
        self.assertTrue(any("is not on a subscription channel" in e for e in errs), errs)

    def test_metered_route_cannot_declare_a_fallback(self):
        errs = self.with_fallback("MM-Gemini-Reason", {"provider": "openrouter", "model": "xiaomi/mimo-v2.6-flash"})
        self.assertTrue(any("only on subscription routes" in e for e in errs), errs)

    def test_fallback_model_must_take_the_effort(self):
        # Sonnet does not accept ultra.
        opts = options()
        o = by_name(opts, "F-Sol-Standard")
        o["reasoning_effort"] = "ultra"
        o["description"] = o["description"].replace("reasoning=medium", "reasoning=ultra")
        o["fallback_providers"] = [{"provider": "claude-subscription-directsdk-experimental", "model": "claude-sonnet-5-5"}]
        self.assertTrue(any("ultra" in e and "fallback model" in e for e in problems(opts)))

    def test_wanted_models_include_fallback_targets(self):
        opts = options()
        by_name(opts, "F-Sonnet-Code")["fallback_providers"] = [{"provider": "openai-codex", "model": "gpt-9-new"}]
        self.assertIn(("chatgpt-plan", "gpt-9-new"), R.wanted_models(mm.to_routes(opts)))


class Caps(unittest.TestCase):
    def test_collected_and_local_files_override_the_bundled_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / mm.COLLECTED).write_text(json.dumps({"models": {"gpt-6-luna": {"context_tokens": 1}}}), encoding="utf-8")
            (d / mm.LOCAL).write_text(json.dumps({"models": {"gpt-6-luna": {"context_tokens": 2},
                                                             "custom/x": {"context_tokens": 3}}}), encoding="utf-8")
            doc = mm.load_caps_doc(d)
        self.assertEqual((doc["gpt-6-luna"]["context_tokens"], doc["custom/x"]["context_tokens"]), (2, 3))
        self.assertIn("claude-opus-5-5", doc)


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = pathlib.Path(self._tmp.name)
        opts = options()
        opts[0]["api_key"] = "sk-secret"
        self.cfg = self.dir / "config.yaml"
        self.cfg.write_text(json.dumps({"delegation": {"backend": "model_map", "backends": {"model_map": {
            "options": opts, "default": MAP["default"]}}}}), encoding="utf-8")  # JSON is valid YAML

    def invoke(self, *args):
        return CliRunner().invoke(rk.app, [*args, "--config", str(self.cfg), "--data-dir", str(self.dir / "d")])

    def test_show_summarises_and_json_export_drops_secrets(self):
        r = self.invoke("show")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("* M-Haiku-Balanced", r.output)
        r = self.invoke("show", "--json")
        self.assertNotIn("sk-secret", r.output)
        self.assertEqual(len(json.loads(r.output)["options"]), len(MAP["options"]))

    def test_check_reads_the_hand_edited_config(self):
        self.assertEqual(self.invoke("check", "--offline").exit_code, 0)
        text = self.cfg.read_text(encoding="utf-8").replace('"reasoning_effort": "low"', '"reasoning_effort": "ultra"', 1)
        self.cfg.write_text(text, encoding="utf-8")
        r = self.invoke("check", "--offline")
        self.assertEqual(r.exit_code, 1)
        self.assertIn("Problems", r.output)

    def test_check_collects_capabilities_for_the_map(self):
        doc = {"schema": 1, "collected_at": "2026-01-01", "source": {}, "models": {}}
        with mock.patch.object(rk, "collect", return_value=(doc, ["chatgpt-plan:gpt-6.2-sol"])) as m:
            r = self.invoke("check")
        self.assertEqual(r.exit_code, 1)
        self.assertIn("gpt-6.2-sol", r.output)
        self.assertIn(("claude-plan", "claude-opus-5-5"), m.call_args.args[0])
        self.assertTrue((self.dir / "d" / mm.COLLECTED).is_file())

    def test_apply_keeps_secrets_the_export_dropped(self):
        exported = json.loads(self.invoke("show", "--json").output)["options"]
        current = mm.read_map(self.cfg)[1]
        self.assertEqual(rk.carry_secrets(exported, current)[0]["api_key"], "sk-secret")


class Update(unittest.TestCase):
    """update: newest version in the family, checked, and written only with --apply."""

    REPORT = [{"routes": ["F-Astra-Deep"], "channel": "chatgpt-plan", "model": "gpt-6.2-astra",
               "status": "newer", "newer": ["gpt-6.3-astra"]},
              {"routes": ["F-Sol-Standard"], "channel": "chatgpt-plan", "model": "gpt-6.2-sol",
               "status": "latest", "newer": []}]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = pathlib.Path(self._tmp.name)
        opts = options()
        by_name(opts, "F-Sonnet-Code")["fallback_providers"] = [{"provider": "openai-codex", "model": "gpt-6.2-astra"}]
        by_name(opts, "F-Sonnet-Code")["reasoning_effort"] = "medium"
        self.opts = opts
        self.cfg = self.dir / "config.yaml"
        self.cfg.write_text(json.dumps({"delegation": {"backend": "model_map", "backends": {"model_map": {
            "options": opts, "default": MAP["default"]}}}}), encoding="utf-8")

    def test_planned_updates_take_the_newest_version_only_for_newer_rows(self):
        self.assertEqual(rk.planned_updates(self.REPORT), {("chatgpt-plan", "gpt-6.2-astra"): "gpt-6.3-astra"})

    def test_replace_swaps_routes_and_fallback_targets_on_the_same_channel(self):
        new = rk.replace_models(self.opts, {("chatgpt-plan", "gpt-6.2-astra"): "gpt-6.3-astra"})
        self.assertEqual(by_name(new, "F-Astra-Deep")["model"], "gpt-6.3-astra")
        self.assertEqual(by_name(new, "F-Sonnet-Code")["fallback_providers"][0]["model"], "gpt-6.3-astra")
        self.assertEqual(by_name(self.opts, "F-Astra-Deep")["model"], "gpt-6.2-astra")  # input untouched
        same_id_elsewhere = rk.replace_models(self.opts, {("openrouter", "gpt-6.2-astra"): "x"})
        self.assertEqual(by_name(same_id_elsewhere, "F-Astra-Deep")["model"], "gpt-6.2-astra")

    def invoke(self, *args, problems=()):
        with mock.patch.object(rk.check_latest, "run", return_value=self.REPORT), \
                mock.patch.object(rk, "verify", return_value=list(problems)) as verify, \
                mock.patch.object(rk, "write_map") as write:
            r = CliRunner().invoke(rk.app, ["update", "--config", str(self.cfg), "--data-dir", str(self.dir / "d"),
                                            "--json-out", str(self.dir / "r.json"), *args])
        return r, verify, write, json.loads((self.dir / "r.json").read_text(encoding="utf-8"))

    def test_without_apply_it_checks_and_writes_nothing(self):
        r, verify, write, result = self.invoke()
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(by_name(verify.call_args.args[0], "F-Astra-Deep")["model"], "gpt-6.3-astra")
        write.assert_not_called()
        self.assertEqual((result["updates"][0]["to"], result["applied"]), ("gpt-6.3-astra", False))

    def test_apply_writes_the_updated_map(self):
        r, _, write, result = self.invoke("--apply")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(by_name(write.call_args.args[0], "F-Astra-Deep")["model"], "gpt-6.3-astra")
        self.assertTrue(result["applied"])

    def test_a_failed_check_blocks_the_write_and_exits_1(self):
        r, _, write, result = self.invoke("--apply", problems=["gpt-6.3-astra: not in the channel's model list"])
        self.assertEqual(r.exit_code, 1)
        write.assert_not_called()
        self.assertFalse(result["applied"])


if __name__ == "__main__":
    unittest.main()
