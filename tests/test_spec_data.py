"""실제 변형 명세(core/spec)와 수집된 모델 능력(model-capabilities.json)에 대한 판정 테스트.

이 파일의 일부 단언은 수집 시점의 공개 메타데이터에 의존한다. 모델 능력을 다시 수집한 뒤 실패하면
데이터가 바뀐 것이므로 명세를 검토하고 기대값을 갱신한다.
"""
import json
import pathlib
import unittest

from core.catalog.build_capabilities import CHANNELS, build, extract_caps, extract_codex_caps
from core.eligibility import Route, Task, evaluate, load_capabilities, routes_from_specs
from core.eligibility import rules as R
from core.selection import PLAN_CHANNELS, fallback_problems

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPECS = ROOT / "core" / "spec" / "variant-specs.json"
CAPS_FILE = ROOT / "core" / "spec" / "model-capabilities.json"

CAPS = load_capabilities(CAPS_FILE)
CAPS_DOC = json.loads(CAPS_FILE.read_text(encoding="utf-8"))["models"]
ROUTES = routes_from_specs(SPECS)
NAMES = [r.name for r in ROUTES]
SPEC_DOCS = {s["name"]: s for s in json.loads(SPECS.read_text(encoding="utf-8"))}

# 구독 경로: (채널, 모델, 강도, 대체 경로). 모델은 정확한 ID 로 고정한다(떠다니는 latest 별칭 금지).
PLAN_ROUTES = {
    "F-Sol-Standard": ("chatgpt-plan", "gpt-6.2-sol", "medium", "F-Sonnet-Code"),
    "F-Astra-Deep": ("chatgpt-plan", "gpt-6.2-astra", "high", "F-Opus-Deep"),
    "F-Sonnet-Code": ("claude-plan", "claude-sonnet-5-5", "medium", "F-Sol-Standard"),
    "F-Sonnet-Debug": ("claude-plan", "claude-sonnet-5-5", "high", "F-Sol-Standard"),
    "F-Opus-Deep": ("claude-plan", "claude-opus-5-5", "high", "F-Astra-Deep"),
    "M-Terra-Quick": ("chatgpt-plan", "gpt-6.1-terra", "low", "M-Haiku-Quick"),
    "M-Terra-Balanced": ("chatgpt-plan", "gpt-6.1-terra", "medium", "M-Haiku-Balanced"),
    "M-Terra-Deep": ("chatgpt-plan", "gpt-6.1-terra", "high", "M-Haiku-Balanced"),
    "M-Haiku-Quick": ("claude-plan", "claude-haiku-5-5", "low", "M-Terra-Quick"),
    "M-Haiku-Balanced": ("claude-plan", "claude-haiku-5-5", "medium", "M-Terra-Balanced"),
    "L-Luna-Extract": ("chatgpt-plan", "gpt-6-luna", "low", "M-Haiku-Quick"),
}
# 구독이 대신할 수 없는 기능만 종량제로 남긴다: 오디오 입력, Gemini 시각 추론, 무료 실험.
METERED_ROUTES = {"Free-Nemotron-Visual", "MM-MiMo-Inspect", "MM-Gemini-Inspect", "MM-Gemini-Reason"}


def decide(task, routes=ROUTES, registered=NAMES):
    return evaluate(task, routes, CAPS, registered=registered)


class SpecIntegrity(unittest.TestCase):
    def test_every_spec_model_has_capabilities(self):
        self.assertEqual({r.model for r in ROUTES} - set(CAPS), set())

    def test_route_names_are_unique(self):
        self.assertEqual(len(NAMES), len(set(NAMES)))

    def test_all_15_variants_pass_the_task_independent_rules(self):
        d = decide(Task("baseline"))
        self.assertEqual(len(ROUTES), 15)
        self.assertEqual(d.rejected, {}, d.rejected)
        self.assertEqual(d.status, R.ELIGIBLE)

    def test_route_set_is_plan_routes_plus_the_kept_metered_routes(self):
        self.assertEqual(set(NAMES), set(PLAN_ROUTES) | METERED_ROUTES)
        for name in METERED_ROUTES:
            self.assertEqual(SPEC_DOCS[name]["channel"], "openrouter", name)

    def test_capabilities_file_records_provenance(self):
        doc = json.loads(CAPS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], 1)
        self.assertRegex(doc["collected_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(doc["source"])

    def test_every_spec_declares_a_known_channel(self):
        for name, s in SPEC_DOCS.items():
            self.assertIn(s.get("channel"), CHANNELS, name)

    def test_taxonomy_lists_every_route_exactly_once(self):
        tax = json.loads((ROOT / "core" / "spec" / "tier-taxonomy.json").read_text(encoding="utf-8"))["subtiers"]
        listed = [n for names in tax.values() for n in names]
        self.assertEqual(sorted(listed), sorted(NAMES))
        self.assertEqual(tax["F3"], ["F-Opus-Deep"])


class PlanRoutes(unittest.TestCase):
    def test_routes_use_the_intended_channel_model_effort_and_fallback(self):
        for name, (channel, model, effort, fallback) in PLAN_ROUTES.items():
            s = SPEC_DOCS[name]
            self.assertEqual((s["channel"], s["model"], s["reasoning_effort"], s["fallback_routes"]),
                             (channel, model, effort, [fallback]), name)

    def test_plan_routes_carry_no_per_token_price(self):
        for name in PLAN_ROUTES:
            self.assertNotIn("input_per_million", SPEC_DOCS[name], name)
            self.assertNotIn("output_per_million", SPEC_DOCS[name], name)

    def test_models_are_pinned_not_floating_aliases(self):
        for name, (_, model, _, _) in PLAN_ROUTES.items():
            self.assertNotIn("latest", model, name)
            self.assertRegex(model, r"\d", name)

    def test_fallbacks_cross_to_the_other_plan_and_support_the_effort(self):
        self.assertEqual(fallback_problems(SPEC_DOCS.values(), CAPS_DOC), [])
        for name, (channel, _, _, fallback) in PLAN_ROUTES.items():
            self.assertNotEqual(SPEC_DOCS[fallback]["channel"], channel, name)
            self.assertIn(SPEC_DOCS[fallback]["channel"], PLAN_CHANNELS, name)

    def test_metered_routes_have_no_fallback(self):
        for name in METERED_ROUTES:
            self.assertFalse(SPEC_DOCS[name].get("fallback_routes"), name)

    def test_routes_from_specs_reads_the_fallback(self):
        by_name = {r.name: r for r in ROUTES}
        self.assertEqual(by_name["F-Sonnet-Code"].fallback_routes, ("F-Sol-Standard",))
        self.assertEqual(by_name["MM-MiMo-Inspect"].fallback_routes, ())

    def test_plan_models_declare_the_plans_that_include_them(self):
        for name, (channel, model, _, _) in PLAN_ROUTES.items():
            plans = CAPS_DOC[model].get("plans") or []
            self.assertTrue(plans, name)
        self.assertIn("plus", CAPS_DOC["gpt-6.2-astra"]["plans"])
        self.assertIn("pro", CAPS_DOC["claude-opus-5-5"]["plans"])

    def test_credit_only_models_are_not_routes(self):
        # Pro 에서 유료 크레딧으로만 도는 Fable 은 플랜에 포함될 때까지 넣지 않는다.
        self.assertFalse([m for m in (r.model for r in ROUTES) if "fable" in m])


class RuleRegression(unittest.TestCase):
    """하드 규칙이 실제 모델 능력에서도 걸리는지 확인한다."""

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

    def test_free_route_has_no_paid_fallback_in_the_specs(self):
        free = [r for r in ROUTES if CAPS[r.model].free]
        self.assertEqual([r.name for r in free], ["Free-Nemotron-Visual"])
        self.assertEqual(free[0].fallback_routes, ())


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
        caps = build(sources, [("openrouter", "a/b-1"), ("claude-plan", "claude-x-1")])
        self.assertEqual(caps["claude-x-1"], {"context_tokens": 5})
        self.assertFalse(caps["a/b-1"]["supports_tools"])
        with self.assertRaises(SystemExit):
            build(sources, [("openrouter", "claude-x-1")])  # 다른 채널의 모델은 찾지 않는다


if __name__ == "__main__":
    unittest.main()
