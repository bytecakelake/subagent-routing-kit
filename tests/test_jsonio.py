"""Safety net for equivalence between core.jsonio (orjson) and the standard json module, and for their known differences."""
import json
import pathlib
import unittest

from core import jsonio

ROOT = pathlib.Path(__file__).resolve().parents[1]
JSON_FILES = sorted((ROOT / "core" / "spec").glob("*.json"))


def walk(v):
    yield v
    if isinstance(v, dict):
        for x in v.values():
            yield from walk(x)
    elif isinstance(v, list):
        for x in v:
            yield from walk(x)


class Equivalence(unittest.TestCase):
    def test_loads_matches_stdlib_for_repo_json(self):
        for p in JSON_FILES:
            self.assertEqual(jsonio.load_path(p), json.loads(p.read_text(encoding="utf-8")), p.name)

    def test_indented_dump_is_byte_identical_to_stdlib(self):
        for p in JSON_FILES:
            obj = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(jsonio.dumps(obj, indent=True), json.dumps(obj, indent=2, ensure_ascii=False), p.name)

    def test_sorted_dump_matches_stdlib(self):
        obj = {"b": 1, "a": {"z": [1, 2], "y": "한글"}, "한": 0, "A": 2}
        self.assertEqual(jsonio.dumps(obj, indent=True, sort_keys=True),
                         json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True))

    def test_generated_capabilities_format_is_stable(self):
        # Rewriting in build_capabilities' format (sorted, 2-space indent, trailing newline) must reproduce the stored file.
        p = ROOT / "core" / "spec" / "model-capabilities.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(jsonio.dumps(doc, indent=True, sort_keys=True) + "\n", p.read_text(encoding="utf-8"))

    def test_compact_dump_has_no_spaces(self):
        self.assertEqual(jsonio.dumps({"a": [1, 2]}), '{"a":[1,2]}')


class KnownDifferences(unittest.TestCase):
    """Where orjson behaves differently from the standard json module. Pinned so that a change (an upgrade, say) gets noticed."""

    def test_huge_integer_is_silently_a_float_on_read(self):
        v = jsonio.loads("123456789012345678901234567890")
        self.assertIsInstance(v, float)

    def test_unrepresentable_values_fail_loudly_on_write(self):
        for bad in (2**70, {1: "a"}, "\ud800"):
            with self.assertRaises(TypeError):
                jsonio.dumps(bad)

    def test_nan_literal_is_rejected_on_read(self):
        with self.assertRaises(json.JSONDecodeError):  # orjson's error is a subclass of the standard json error
            jsonio.loads("[NaN]")


class RepoDataIsSafeForOrjson(unittest.TestCase):
    """Ensures the read-side risk above (silent conversion of large integers) does not occur in the repo data."""

    def test_no_integer_beyond_64_bit_in_repo_json(self):
        for p in JSON_FILES:
            for v in walk(json.loads(p.read_text(encoding="utf-8"))):
                if isinstance(v, int) and not isinstance(v, bool):
                    self.assertLess(abs(v), 2**63, f"{p.name}: {v}")

    def test_no_float_nan_or_infinity_in_repo_json(self):
        for p in JSON_FILES:
            for v in walk(json.loads(p.read_text(encoding="utf-8"))):
                if isinstance(v, float):
                    self.assertEqual(v, v, p.name)
                    self.assertNotIn(v, (float("inf"), float("-inf")), p.name)


if __name__ == "__main__":
    unittest.main()
