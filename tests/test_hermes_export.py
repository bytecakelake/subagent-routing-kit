"""Hermes 어댑터의 model_map 내보내기 테스트. Hermes 설치 없이 실행된다(설치본 검사는 validate_installed.py)."""
import copy
import json
import unittest

from adapters.hermes import export_model_map as E

SPECS = json.loads(E.SPECS.read_text(encoding="utf-8"))


class Export(unittest.TestCase):
    def test_committed_proposal_matches_the_specs_byte_for_byte(self):
        self.assertEqual(E.OUT.read_text(encoding="utf-8"), E.render(E.without_fallbacks(SPECS)))

    def test_committed_proposal_sets_no_fallback(self):
        # 사용자가 켜지 않은 대체가 기본 제안으로 들어가면 안 된다. 빈 리스트는 상속도 막는다.
        options = json.loads(E.OUT.read_text(encoding="utf-8"))["options"]
        self.assertEqual([o["fallback_providers"] for o in options], [[] for _ in options])

    def test_one_option_per_spec_in_order_with_only_allowed_keys(self):
        options = E.build_options(SPECS)
        self.assertEqual([o["name"] for o in options], [s["name"] for s in SPECS])
        for o in options:
            self.assertLessEqual(set(o), E.ALLOWED_KEYS)

    def test_fallback_becomes_provider_and_model_of_the_target_route(self):
        by_name = {o["name"]: o for o in E.build_options(SPECS)}
        self.assertEqual(by_name["F-Sonnet-Code"]["fallback_providers"],
                         [{"provider": "openai-codex", "model": "gpt-6.2-sol"}])
        self.assertEqual(by_name["MM-MiMo-Inspect"]["fallback_providers"], [])

    def test_description_never_mentions_the_fallback(self):
        for o in E.build_options(SPECS):
            for word in ("fallback", "Fallback", "대체"):
                self.assertNotIn(word, o["description"], o["name"])

    def test_provider_follows_the_spec_channel(self):
        by_name = {o["name"]: o["provider"] for o in E.build_options(SPECS)}
        for s in SPECS:
            self.assertEqual(by_name[s["name"]], E.PROVIDERS[s["channel"]], s["name"])
        # 구독 채널은 플랜 한도를 쓰는 공급자로 간다.
        self.assertEqual(E.PROVIDERS["chatgpt-plan"], "openai-codex")
        self.assertEqual(E.PROVIDERS["claude-plan"], "claude-subscription-directsdk-experimental")
        self.assertNotIn("anthropic", E.PROVIDERS.values())

    def test_description_states_billing(self):
        plan = next(s for s in SPECS if s["channel"] != "openrouter")
        metered = next(s for s in SPECS if s["channel"] == "openrouter")
        self.assertIn("billing=plan quota", E.describe(plan))
        self.assertIn("billing=metered", E.describe(metered))

    def test_description_states_effort_speed_and_prohibitions(self):
        s = SPECS[0]
        d = E.describe(s)
        self.assertIn(f"reasoning={s['reasoning_effort']}", d)
        self.assertIn(f"speed={s['service_tier']}", d)
        self.assertIn("Avoid:", d)
        self.assertIn("unmeasured", d)

    def test_description_states_tier_without_the_route_name(self):
        # 정책은 경로 이름이 아니라 설명으로 고르므로, 모든 경로 설명이 티어를 밝히고 이름에 기대지 않는다.
        for s in SPECS:
            d = E.describe(s)
            self.assertIn(f"tier={s['tier']};", d, s["name"])
            self.assertNotIn(s["name"], d, s["name"])

    def test_measured_latency_is_reported_as_measured(self):
        s = dict(SPECS[0], latency_measured=True)
        self.assertNotIn("unmeasured", E.describe(s))

    def test_default_route_is_declared(self):
        self.assertIn(E.DEFAULT_ROUTE, [s["name"] for s in SPECS])


class Problems(unittest.TestCase):
    def options(self):
        return E.build_options(SPECS)

    def problems(self, options, default=E.DEFAULT_ROUTE, specs=None):
        return E.problems(options, default, specs if specs is not None else SPECS)

    def test_clean_proposal_has_no_problems(self):
        self.assertEqual(self.problems(self.options()), [])

    def test_unreadable_extra_key_is_rejected(self):
        o = self.options()
        o[0]["extra_body"] = {"provider": {"sort": "latency"}}
        self.assertTrue(any("extra_body" in e for e in self.problems(o)))

    def test_fallback_that_drifts_from_the_spec_is_rejected(self):
        o = self.options()
        o[0]["fallback_providers"] = [{"provider": "openrouter", "model": "x/y"}]
        self.assertTrue(any("대체 설정" in e for e in self.problems(o)))

    def test_plan_route_falling_back_to_a_metered_route_is_rejected(self):
        specs = copy.deepcopy(SPECS)
        next(s for s in specs if s["name"] == "F-Sol-Standard")["fallback_routes"] = ["MM-Gemini-Reason"]
        errs = self.problems(E.build_options(specs), specs=specs)
        self.assertTrue(any("종량제" in e for e in errs), errs)

    def test_fallback_within_the_same_plan_is_rejected(self):
        specs = copy.deepcopy(SPECS)
        next(s for s in specs if s["name"] == "F-Sol-Standard")["fallback_routes"] = ["F-Astra-Deep"]
        errs = self.problems(E.build_options(specs), specs=specs)
        self.assertTrue(any("같은 구독" in e for e in errs), errs)

    def test_fallback_model_must_support_the_effort(self):
        specs = copy.deepcopy(SPECS)
        sol = next(s for s in specs if s["name"] == "F-Sol-Standard")
        sol["reasoning_effort"] = "ultra"  # Sol 은 ultra 를 받지만 대체 모델 Sonnet 은 받지 않는다
        errs = self.problems(E.build_options(specs), specs=specs)
        self.assertTrue(any("추론 강도 ultra" in e for e in errs), errs)

    def test_missing_default_is_rejected(self):
        self.assertTrue(any("기본 경로" in e for e in self.problems(self.options(), "Ghost")))

    def test_duplicate_names_are_rejected(self):
        o = self.options()
        o.append(copy.deepcopy(o[0]))
        self.assertTrue(any("중복" in e for e in self.problems(o)))

    def test_option_that_drifts_from_the_spec_is_rejected(self):
        o = self.options()
        o[0]["reasoning_effort"] = "low"
        self.assertTrue(any("명세와 다른" in e for e in self.problems(o)))

    def test_option_on_the_wrong_provider_is_rejected(self):
        o = self.options()
        plan = next(x for x in o if x["provider"] != "openrouter")
        plan["provider"] = "openrouter"
        self.assertTrue(any(plan["name"] in e and "provider" in e for e in self.problems(o)))

    def test_core_hard_rules_apply_to_exported_routes(self):
        # 명세와 옵션을 함께 바꿔도 core 규칙이 잡는다: Luna 는 추론 필수라 none 이 불가능
        specs = copy.deepcopy(SPECS)
        luna = next(s for s in specs if s["model"] == "gpt-6-luna")
        luna["reasoning_effort"] = "none"
        errs = self.problems(E.build_options(specs), specs=specs)
        self.assertTrue(any("effort_cannot_disable" in e for e in errs), errs)

    def test_user_subset_with_pruned_fallbacks_passes(self):
        # 사용자 맞춤 제안: Claude 플랜이 없으면 ChatGPT 경로의 대체가 없어진다.
        options = [o for o in self.options() if o["provider"] != "claude-subscription-directsdk-experimental"]
        for o in options:
            o["fallback_providers"] = []
        specs = E.specs_for_options(options, SPECS)
        self.assertEqual(self.problems(options, "M-Terra-Balanced", specs), [])

    def test_render_refuses_to_write_an_invalid_proposal(self):
        specs = copy.deepcopy(SPECS)
        specs[0]["service_tier"] = "fast"
        with self.assertRaises(SystemExit):
            E.render(specs)


if __name__ == "__main__":
    unittest.main()
