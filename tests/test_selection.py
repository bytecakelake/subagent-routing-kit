"""사용자 맞춤 경로 선택(core/selection)과 configure 명령. 네트워크 없이 실행된다."""
import json
import pathlib
import tempfile
import unittest

from typer.testing import CliRunner

from adapters.hermes import apply_model_map as am
from adapters.hermes import configure_model_map as C
from core import jsonio
from core.selection import fallback_problems, select

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPECS = jsonio.load_path(ROOT / "core" / "spec" / "variant-specs.json")
CAPS = jsonio.load_path(ROOT / "core" / "spec" / "model-capabilities.json")["models"]
BOTH = {"chatgpt": "plus", "claude": "pro", "metered": True, "fallback": True}


def names(chosen):
    return [s["name"] for s in chosen]


class Select(unittest.TestCase):
    def test_both_plans_with_metered_keep_every_route(self):
        chosen, default, dropped = select(SPECS, CAPS, BOTH)
        self.assertEqual(names(chosen), [s["name"] for s in SPECS])
        self.assertEqual((default, dropped), ("M-Haiku-Balanced", {}))
        self.assertEqual(fallback_problems(chosen, CAPS), [])

    def test_missing_plan_drops_its_routes_and_the_fallbacks_into_them(self):
        chosen, default, dropped = select(SPECS, CAPS, dict(BOTH, claude=None))
        self.assertFalse([s for s in chosen if s["channel"] == "claude-plan"])
        self.assertFalse([s for s in chosen if s.get("fallback_routes")])
        self.assertEqual(dropped["F-Opus-Deep"], "claude 구독 없음")
        self.assertEqual(default, "M-Terra-Balanced")

    def test_plan_tier_limits_models(self):
        # ChatGPT free 플랜에는 Terra·Luna 만 있고 Sol·Astra 는 없다(카탈로그의 available_in_plans).
        chosen, _, dropped = select(SPECS, CAPS, dict(BOTH, chatgpt="free"))
        self.assertIn("M-Terra-Quick", names(chosen))
        self.assertEqual(dropped["F-Sol-Standard"], "chatgpt free 플랜에서 쓸 수 없는 모델")
        sonnet = next(s for s in chosen if s["name"] == "F-Sonnet-Code")
        self.assertNotIn("fallback_routes", sonnet)  # 대체 대상(Sol)이 빠졌다

    def test_no_metered_and_exclusions(self):
        chosen, _, dropped = select(SPECS, CAPS, dict(BOTH, metered=False, exclude=["F-Opus-Deep"]))
        self.assertFalse([s for s in chosen if s["channel"] == "openrouter"])
        self.assertEqual(dropped["F-Opus-Deep"], "사용자가 제외함")
        astra = next(s for s in chosen if s["name"] == "F-Astra-Deep")
        self.assertNotIn("fallback_routes", astra)

    def test_fallback_can_be_turned_off(self):
        chosen, _, _ = select(SPECS, CAPS, dict(BOTH, fallback=False))
        self.assertFalse([s for s in chosen if s.get("fallback_routes")])

    def test_fallback_is_off_unless_asked_for(self):
        profile = {k: v for k, v in BOTH.items() if k != "fallback"}
        chosen, _, _ = select(SPECS, CAPS, profile)
        self.assertFalse([s for s in chosen if s.get("fallback_routes")])

    def test_unavailable_default_is_an_error(self):
        with self.assertRaises(ValueError):
            select(SPECS, CAPS, dict(BOTH, claude=None, default="M-Haiku-Balanced"))
        with self.assertRaises(ValueError):
            select(SPECS, CAPS, {"chatgpt": None, "claude": None, "metered": False})

    def test_selection_does_not_mutate_the_specs(self):
        before = json.dumps(SPECS, sort_keys=True)
        select(SPECS, CAPS, dict(BOTH, claude=None))
        self.assertEqual(json.dumps(SPECS, sort_keys=True), before)


class ConfigureCli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        return CliRunner().invoke(C.app, ["--data-dir", str(self.dir), *args])

    def test_writes_profile_and_a_proposal_that_apply_accepts(self):
        r = self.run_cli("--chatgpt-plan", "plus", "--claude-plan", "none", "--no-metered")
        self.assertEqual(r.exit_code, 0, r.output)
        profile = jsonio.load_path(self.dir / C.PROFILE)
        self.assertEqual((profile["chatgpt"], profile["claude"], profile["metered"]), ("plus", None, False))
        data = jsonio.load_path(self.dir / C.PROPOSAL)
        self.assertEqual({o["provider"] for o in data["options"]}, {"openai-codex"})
        am.check(data["options"], data["default"])  # 적용 검사를 통과해야 한다

    def test_rerun_without_arguments_reuses_the_saved_profile(self):
        self.assertEqual(self.run_cli("--chatgpt-plan", "plus", "--claude-plan", "pro",
                                      "--exclude", "F-Opus-Deep").exit_code, 0)
        r = self.run_cli()
        self.assertEqual(r.exit_code, 0, r.output)
        data = jsonio.load_path(self.dir / C.PROPOSAL)
        self.assertNotIn("F-Opus-Deep", [o["name"] for o in data["options"]])
        self.assertEqual(len(data["options"]), 14)

    def test_show_writes_nothing(self):
        r = self.run_cli("--chatgpt-plan", "plus", "--show")
        self.assertEqual(r.exit_code, 0, r.output)
        self.assertIn("F-Sol-Standard", r.output)
        self.assertFalse((self.dir / C.PROFILE).exists())

    def test_impossible_selection_is_a_usage_error(self):
        r = self.run_cli("--chatgpt-plan", "none", "--claude-plan", "none", "--no-metered")
        self.assertEqual(r.exit_code, 2)


if __name__ == "__main__":
    unittest.main()
