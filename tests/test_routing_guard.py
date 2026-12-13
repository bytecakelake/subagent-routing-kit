"""Tests for the routing-guard decision logic. Hermes is not started; only pure functions are called."""
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "adapters" / "hermes" / "plugin" / "routing-guard"
sys.path.insert(0, str(PLUGIN))

import guard  # noqa: E402
from guard import rules  # noqa: E402

PROPOSAL = json.loads((ROOT / "tests" / "fixtures" / "model-map.json").read_text(encoding="utf-8"))
CAPS = rules.load_capabilities(ROOT / "core" / "spec" / "model-capabilities.json")
DEFAULT = PROPOSAL["default"]


def config(options=None, default=DEFAULT, backend="model_map"):
    return {"delegation": {"backend": backend, "backends": {"model_map": {
        "options": options if options is not None else PROPOSAL["options"], "default": default}}}}


def variant(name, **changes):
    """A config with one route changed from the fixture copy."""
    options = [dict(o) for o in PROPOSAL["options"]]
    for o in options:
        if o["name"] == name:
            o.update(changes)
            if changes.get("reasoning_effort") is None:
                o.pop("reasoning_effort", None)
    return config(options)


class HappyPathTest(unittest.TestCase):
    def test_every_proposed_route_passes(self):
        for option in PROPOSAL["options"]:
            with self.subTest(route=option["name"]):
                args = {"tasks": [{"goal": "do the thing", "option": option["name"]}]}
                self.assertIsNone(guard.guard_call(args, config(), CAPS))

    def test_default_route_used_when_option_omitted(self):
        args = {"tasks": [{"goal": "do the thing"}]}
        self.assertIsNone(guard.guard_call(args, config(), CAPS))

    def test_legacy_single_goal_is_checked_too(self):
        args = {"goal": "do the thing", "option": "F-Astra-Deep"}
        self.assertIsNone(guard.guard_call(args, config(), CAPS))

    def test_image_task_passes_on_vision_route(self):
        args = {"images": ["chart.png"], "tasks": [{"goal": "read the chart", "option": "MM-Gemini-Inspect"}]}
        self.assertIsNone(guard.guard_call(args, config(), CAPS))


class BlockTest(unittest.TestCase):
    def test_unknown_option_is_blocked(self):
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "F-Missing-Route"}]}, config(), CAPS)
        self.assertIn("is not a registered route", msg)

    def test_implicit_effort_is_blocked(self):
        cfg = variant("M-Terra-Deep", reasoning_effort=None)
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "M-Terra-Deep"}]}, cfg, CAPS)
        self.assertIn(rules.EFFORT_IMPLICIT, msg)

    def test_unadvertised_effort_is_blocked(self):
        cfg = variant("L-Luna-Extract", reasoning_effort="ultra")
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "L-Luna-Extract"}]}, cfg, CAPS)
        self.assertIn(rules.EFFORT_UNADVERTISED, msg)

    def test_disabling_mandatory_reasoning_is_blocked(self):
        cfg = variant("L-Luna-Extract", reasoning_effort="none")
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "L-Luna-Extract"}]}, cfg, CAPS)
        self.assertIn(rules.EFFORT_CANNOT_DISABLE, msg)

    def test_unknown_model_is_blocked_and_message_points_at_check(self):
        cfg = variant("M-Haiku-Quick", model="unknown/model-x")
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "M-Haiku-Quick"}]}, cfg, CAPS)
        self.assertIn(rules.UNKNOWN_MODEL, msg)
        self.assertIn("hermes routing-kit check", msg)

    def test_unknown_model_passes_when_not_strict(self):
        cfg = variant("M-Haiku-Quick", model="unknown/model-x")
        self.assertIsNone(guard.guard_call({"tasks": [{"goal": "x", "option": "M-Haiku-Quick"}]},
                                           cfg, CAPS, strict=False))

    def test_image_task_on_text_only_route_is_blocked(self):
        # Every current route accepts images, so test with a text-only model (a fictional model in the capability copy).
        caps = dict(CAPS, **{"text/only-1": rules.ModelCaps.from_dict("text/only-1", {
            "input_modalities": ["text"], "supports_tools": True, "supports_reasoning": True,
            "supported_efforts": ["low"]})})
        cfg = variant("L-Luna-Extract", model="text/only-1")
        args = {"images": ["chart.png"], "tasks": [{"goal": "read the chart", "option": "L-Luna-Extract"}]}
        msg = guard.guard_call(args, cfg, caps)
        self.assertIn(f"{rules.MODALITY_UNSUPPORTED}:image", msg)

    def test_free_route_with_fallback_is_blocked(self):
        cfg = variant("Free-Nemotron-Visual", fallback_providers=[{"provider": "openrouter", "model": "x"}])
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "Free-Nemotron-Visual"}]}, cfg, CAPS)
        self.assertIn(rules.FREE_TO_PAID_FALLBACK, msg)

    def test_block_message_lists_alternatives(self):
        cfg = variant("L-Luna-Extract", reasoning_effort="none")
        msg = guard.guard_call({"tasks": [{"goal": "x", "option": "L-Luna-Extract"}]}, cfg, CAPS)
        self.assertIn("Alternatives:", msg)
        self.assertIn("M-Haiku-Balanced", msg)


class ScopeTest(unittest.TestCase):
    def test_control_actions_are_ignored(self):
        for action in ("list", "steer", "stop"):
            with self.subTest(action=action):
                self.assertIsNone(guard.guard_call({"action": action}, config(), CAPS))

    def test_other_backend_is_ignored(self):
        cfg = config(backend="default")
        self.assertIsNone(guard.guard_call({"tasks": [{"goal": "x", "option": "nope"}]}, cfg, CAPS))

    def test_empty_config_does_not_block(self):
        self.assertIsNone(guard.guard_call({"tasks": [{"goal": "x"}]}, {}, CAPS))


class SyncedCopyTest(unittest.TestCase):
    def test_plugin_copies_match_core(self):
        pairs = {
            PLUGIN / "eligibility_rules.py": ROOT / "core" / "eligibility" / "rules.py",
            PLUGIN / "capabilities.json": ROOT / "core" / "spec" / "model-capabilities.json",
        }
        for copy_path, source in pairs.items():
            with self.subTest(file=copy_path.name):
                self.assertEqual(source.read_bytes(), copy_path.read_bytes(),
                                 f"{copy_path.name} differs from core. Run sync_plugin.py.")


if __name__ == "__main__":
    unittest.main()
