"""Regression tests for the bundled model capability snapshot (model-capabilities.json), the collectors and the hard rules.

Some assertions depend on public metadata as of the collection date. If they fail after re-collecting, the data changed:
review it and update the expected values. Example routes come from tests/fixtures/model-map.json (test-only, not shipped).
"""
import json
import pathlib
import unittest

from adapters.hermes.model_map import to_routes
from core.catalog.build_capabilities import build, extract_caps, extract_codex_caps, parse_model_args
from core.eligibility import Route, Task, evaluate, load_capabilities
from core.eligibility import rules as R

ROOT = pathlib.Path(__file__).resolve().parents[1]
CAPS_FILE = ROOT / "core" / "spec" / "model-capabilities.json"
CAPS = load_capabilities(CAPS_FILE)
CAPS_DOC = json.loads(CAPS_FILE.read_text(encoding="utf-8"))["models"]
EXAMPLE = to_routes(json.loads((ROOT / "tests" / "fixtures" / "model-map.json").read_text(encoding="utf-8"))["options"])
ROUTES = [Route(r["name"], r["model"], r["reasoning_effort"], r["service_tier"]) for r in EXAMPLE]
NAMES = [r.name for r in ROUTES]


def decide(task, routes=ROUTES, registered=NAMES):
    return evaluate(task, routes, CAPS, registered=registered)


class Snapshot(unittest.TestCase):
    def test_capabilities_file_records_provenance(self):
        doc = json.loads(CAPS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], 1)
        self.assertRegex(doc["collected_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(doc["source"])

    def test_example_map_models_are_in_the_snapshot(self):
        self.assertEqual({r.model for r in ROUTES} - set(CAPS), set())

    def test_every_example_route_passes_the_task_independent_rules(self):
        d = decide(Task("baseline"))
        self.assertEqual(d.rejected, {}, d.rejected)

    def test_plan_models_declare_the_plans_that_include_them(self):
        for r in EXAMPLE:
            if r["channel"] != "openrouter":
                self.assertTrue(CAPS_DOC[r["model"]].get("plans"), r["name"])


class RuleRegression(unittest.TestCase):
    """Check that the hard rules also trigger on real model capabilities."""

    def violations(self, model, effort, tier="normal"):
        r = Route("probe", model, effort, tier)
        return R.route_violations(r, CAPS, {"probe": r})

    def test_unlisted_effort_is_rejected(self):
        self.assertEqual(self.violations("gpt-6-luna", "ultra"), [R.EFFORT_UNADVERTISED])

    def test_mandatory_reasoning_cannot_be_disabled(self):
        self.assertEqual(self.violations("claude-haiku-5-5", "none"), [R.EFFORT_CANNOT_DISABLE])

    def test_models_with_undisclosed_efforts_reject_invented_efforts(self):
        for model in ("xiaomi/mimo-v2.6-flash", "nvidia/nemotron-3.5-super-vl:free"):
            self.assertEqual(self.violations(model, "high"), [R.EFFORT_UNADVERTISED], model)

    def test_fast_and_ultrafast_are_rejected(self):
        for tier in ("fast", "ultrafast"):
            self.assertEqual(self.violations("gpt-6.1-terra", "low", tier), [R.SERVICE_TIER_UNVERIFIED], tier)

    def test_implicit_effort_is_rejected(self):
        self.assertEqual(self.violations("gpt-6.1-terra", None), [R.EFFORT_IMPLICIT])


class TaskScenarios(unittest.TestCase):
    def test_long_input_excludes_exactly_the_272k_routes(self):
        d = decide(Task("long", input_tokens=300_000))
        self.assertEqual(d.rejected, {"F-Astra-Deep": (R.CONTEXT_EXCEEDED,), "L-Luna-Extract": (R.CONTEXT_EXCEEDED,)})

    def test_no_route_carries_a_long_context_surcharge(self):
        self.assertEqual(dict(decide(Task("unknown", input_tokens=None)).warnings), {})

    def test_image_task_keeps_every_route(self):
        d = decide(Task("img", needs_modalities=frozenset({"text", "image"})))
        self.assertEqual(d.rejected, {})

    def test_direct_audio_is_limited_to_audio_capable_models(self):
        d = decide(Task("audio", needs_modalities=frozenset({"text", "audio"})))
        self.assertEqual(set(d.eligible), {"MM-MiMo-Inspect", "MM-Gemini-Inspect", "MM-Gemini-Reason"})

    def test_registered_subset_limits_candidates(self):
        d = decide(Task("t"), registered=["M-Terra-Quick", "L-Luna-Extract"])
        self.assertEqual(set(d.eligible), {"M-Terra-Quick", "L-Luna-Extract"})
        self.assertTrue(all(v == (R.ROUTE_NOT_REGISTERED,) for v in d.rejected.values()))

    def test_nothing_registered_goes_to_parent(self):
        d = decide(Task("t"), registered=[])
        self.assertEqual((d.status, d.eligible), (R.NEEDS_PARENT, ()))

    def test_only_the_free_tier_route_is_free(self):
        self.assertEqual([r.name for r in ROUTES if CAPS[r.model].free], ["Free-Nemotron-Visual"])


class Collector(unittest.TestCase):
    def test_extract_caps_from_api_shape(self):
        api = {
            "context_length": 262144,
            "architecture": {"input_modalities": ["text", "image"]},
            "supported_parameters": ["tools", "reasoning"],
            "reasoning": {"mandatory": True, "supported_efforts": ["high", "low"]},
            "pricing": {"prompt": "0.000001", "completion": "0.000002",
                        "overrides": [{"min_prompt_tokens": 200000}, {"min_prompt_tokens": 100000}]},
        }
        self.assertEqual(extract_caps(api), {
            "context_tokens": 262144, "input_modalities": ["image", "text"], "supports_tools": True,
            "supports_reasoning": True, "reasoning_mandatory": True, "supported_efforts": ["high", "low"],
            "long_context_surcharge_tokens": 100000, "free": False})

    def test_missing_effort_list_is_none_not_empty(self):
        caps = extract_caps({"supported_parameters": ["reasoning"], "reasoning": {"mandatory": False},
                             "pricing": {"prompt": "0", "completion": "0"}})
        self.assertIsNone(caps["supported_efforts"])
        self.assertTrue(caps["free"])

    def test_model_without_reasoning_field(self):
        caps = extract_caps({"supported_parameters": [], "pricing": {"prompt": "1", "completion": "1"}})
        self.assertFalse(caps["supports_reasoning"])
        self.assertFalse(caps["reasoning_mandatory"])

    def test_extract_codex_caps_from_catalog_shape(self):
        entry = {"slug": "gpt-9-sol", "context_window": 272000, "input_modalities": ["text", "image"],
                 "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}],
                 "available_in_plans": ["pro", "plus"]}
        self.assertEqual(extract_codex_caps(entry), {
            "context_tokens": 272000, "input_modalities": ["image", "text"], "supports_tools": True,
            "supports_reasoning": True, "reasoning_mandatory": True, "supported_efforts": ["low", "high"],
            "long_context_surcharge_tokens": None, "free": False, "plans": ["plus", "pro"]})

    def test_codex_entry_without_efforts_is_refused(self):
        with self.assertRaises(SystemExit):
            extract_codex_caps({"slug": "x", "context_window": 1, "supported_reasoning_levels": []})

    def test_build_reads_each_model_from_its_own_channel(self):
        sources = {"openrouter": ({"a/b-1": {"supported_parameters": [], "pricing": {}}}, {}),
                   "claude-plan": ({"claude-x-1": {"context_tokens": 5}}, {})}
        caps, missing = build(sources, [("openrouter", "a/b-1"), ("claude-plan", "claude-x-1")])
        self.assertEqual((caps["claude-x-1"], missing), ({"context_tokens": 5}, []))
        self.assertFalse(caps["a/b-1"]["supports_tools"])
        # models of other channels are not looked up
        self.assertEqual(build(sources, [("openrouter", "claude-x-1")]), ({}, ["openrouter:claude-x-1"]))

    def test_model_args_split_on_the_first_colon_only(self):
        self.assertEqual(parse_model_args(["openrouter:nvidia/x:free", "openrouter:nvidia/x:free"]),
                         [("openrouter", "nvidia/x:free")])
        with self.assertRaises(ValueError):
            parse_model_args(["mystery:x"])


if __name__ == "__main__":
    unittest.main()


class Catalog(unittest.TestCase):
    """list_models: the model list for curation. It shows the sources as they are, not recommendations."""

    SOURCES = {
        "openrouter": ({"g/gem-4": {"context_length": 10, "supported_parameters": ["tools"],
                                    "pricing": {"prompt": "0.000002", "completion": "0.00001"}}}, {}),
        "chatgpt-plan": ({"gpt-9-sol": {"slug": "gpt-9-sol", "context_window": 5, "available_in_plans": ["pro"],
                                        "supported_reasoning_levels": [{"effort": "low"}]},
                          "gpt-9-luna": {"slug": "gpt-9-luna", "context_window": 5, "available_in_plans": ["plus", "pro"],
                                         "supported_reasoning_levels": [{"effort": "low"}]},
                          "gpt-9-broken": {"slug": "gpt-9-broken", "context_window": 5,
                                           "supported_reasoning_levels": []}}, {}),
    }

    def test_rows_filter_by_plan_and_search_and_show_prices(self):
        from core.catalog.list_models import rows

        all_rows = rows(self.SOURCES)
        self.assertEqual([r["model"] for r in all_rows], ["g/gem-4", "gpt-9-luna", "gpt-9-sol"])  # entries without efforts are left out
        self.assertEqual(all_rows[0]["usd_per_m_input"], 2.0)
        plus = rows(self.SOURCES, plan="plus")
        self.assertEqual([r["model"] for r in plus], ["g/gem-4", "gpt-9-luna"])  # metered models are not filtered by plan
        self.assertEqual([r["model"] for r in rows(self.SOURCES, search="SOL")], ["gpt-9-sol"])
