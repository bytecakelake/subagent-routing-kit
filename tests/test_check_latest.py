"""check_latest: detects newer versions and disappearance of pinned model IDs. Runs without network."""
import json
import pathlib
import tempfile
import unittest

from typer.testing import CliRunner

from core.catalog import check_latest as C

OPENROUTER = ["openai/gpt-6.1-terra", "openai/gpt-6.2-terra", "openai/gpt-6.2-terra-mini",
              "anthropic/claude-sonnet-5", "anthropic/claude-sonnet-5.5", "anthropic/claude-sonnet-6",
              "anthropic/claude-fable-5.2", "z-ai/glm-5.3-flash"]
CODEX = {"models": [
    {"slug": "gpt-6.2-sol", "visibility": "list", "available_in_plans": ["plus", "pro"]},
    {"slug": "gpt-6.3-sol", "visibility": "list", "available_in_plans": ["pro"]},
    {"slug": "gpt-7-astra", "visibility": "list", "available_in_plans": ["plus"]},
    {"slug": "gpt-6.2-astra", "visibility": "list", "available_in_plans": ["plus"]},
    {"slug": "gpt-daybreak-blue-latest", "visibility": "hide", "available_in_plans": ["plus"]},
]}


def spec(name, channel, model):
    return {"name": name, "channel": channel, "model": model}


class Family(unittest.TestCase):
    def test_version_is_the_only_varying_part(self):
        self.assertEqual(C.family("gpt-6.2-sol"), ("gpt-{v}-sol", (6, 2)))
        self.assertEqual(C.family("openai/gpt-6.1-terra"), ("openai/gpt-{v}-terra", (6, 1)))
        self.assertEqual(C.family("qwen/qwen3.8-flash"), ("qwen/qwen{v}-flash", (3, 8)))
        self.assertEqual(C.family("nvidia/nemotron-3.5-super-vl:free"), ("nvidia/nemotron-{v}-super-vl:free", (3, 5)))
        self.assertEqual(C.family("claude-sonnet-5-5"), ("claude-sonnet-{v}", (5, 5)))
        self.assertEqual(C.family("claude-sonnet-6"), ("claude-sonnet-{v}", (6,)))
        self.assertIsNone(C.family("openrouter/auto"))

    def test_gateway_claude_ids_become_native_ids(self):
        self.assertEqual(C.claude_native_ids(OPENROUTER),
                         ["claude-sonnet-5", "claude-sonnet-5-5", "claude-sonnet-6", "claude-fable-5-2"])


class Check(unittest.TestCase):
    def report(self, specs, plan="plus"):
        return {r["model"]: r for r in C.check(specs, C.candidates(OPENROUTER, CODEX, plan))}

    def test_newer_versions_in_the_same_family_only(self):
        r = self.report([spec("a", "openrouter", "openai/gpt-6.1-terra")])["openai/gpt-6.1-terra"]
        self.assertEqual((r["status"], r["newer"]), ("newer", ["openai/gpt-6.2-terra"]))  # -mini is a different family

    def test_plan_availability_limits_chatgpt_candidates(self):
        self.assertEqual(self.report([spec("a", "chatgpt-plan", "gpt-6.2-sol")])["gpt-6.2-sol"]["status"], "latest")
        r = self.report([spec("a", "chatgpt-plan", "gpt-6.2-sol")], plan="pro")["gpt-6.2-sol"]
        self.assertEqual(r["newer"], ["gpt-6.3-sol"])

    def test_major_version_bump_is_detected(self):
        r = self.report([spec("a", "chatgpt-plan", "gpt-6.2-astra")])["gpt-6.2-astra"]
        self.assertEqual(r["newer"], ["gpt-7-astra"])

    def test_claude_plan_compares_against_gateway_listing(self):
        r = self.report([spec("a", "claude-plan", "claude-sonnet-5-5")])["claude-sonnet-5-5"]
        self.assertEqual((r["status"], r["newer"]), ("newer", ["claude-sonnet-6"]))

    def test_retired_model_is_reported_missing(self):
        r = self.report([spec("a", "chatgpt-plan", "gpt-5.6-sol")])["gpt-5.6-sol"]
        self.assertEqual(r["status"], "missing")
        self.assertEqual(r["newer"], ["gpt-6.2-sol"])

    def test_hidden_latest_slug_is_never_a_candidate(self):
        pool = C.candidates(OPENROUTER, CODEX, "plus")
        self.assertNotIn("gpt-daybreak-blue-latest", pool["chatgpt-plan"])

    def test_routes_sharing_a_model_are_grouped(self):
        rows = C.check([spec("a", "openrouter", "z-ai/glm-5.3-flash"), spec("b", "openrouter", "z-ai/glm-5.3-flash")],
                       C.candidates(OPENROUTER, CODEX, "plus"))
        self.assertEqual([(r["routes"], r["status"]) for r in rows], [(["a", "b"], "latest")])


class Cli(unittest.TestCase):
    def run_cli(self, specs):
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            (d / "s.json").write_text(json.dumps(specs), encoding="utf-8")
            (d / "or.json").write_text(json.dumps({"data": [{"id": i} for i in OPENROUTER]}), encoding="utf-8")
            (d / "cx.json").write_text(json.dumps(CODEX), encoding="utf-8")
            r = CliRunner().invoke(C.app, ["--routes", str(d / "s.json"), "--models-json", str(d / "or.json"),
                                           "--codex-catalog", str(d / "cx.json"), "--json-out", str(d / "r.json")])
            report = json.loads((d / "r.json").read_text(encoding="utf-8")) if (d / "r.json").exists() else None
        return r, report

    def test_exit_zero_when_everything_is_latest(self):
        r, report = self.run_cli([spec("a", "chatgpt-plan", "gpt-6.2-sol")])
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertEqual(report[0]["status"], "latest")

    def test_exit_one_when_an_update_is_available(self):
        r, _ = self.run_cli([spec("a", "openrouter", "openai/gpt-6.1-terra")])
        self.assertEqual(r.exit_code, 1, r.output)
        self.assertIn("openai/gpt-6.2-terra", r.output)


if __name__ == "__main__":
    unittest.main()
