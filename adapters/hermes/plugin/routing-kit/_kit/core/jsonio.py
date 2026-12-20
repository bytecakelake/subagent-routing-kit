"""JSON read/write wrapper (orjson). Kept in one place so the differences are managed only here.

Differences from the standard `json` module (confirmed by experiment):
- Integers wider than 64 bits are read as float without an error. The repo data has none, and
  tests/test_jsonio.py checks the data files for such values. Take care when reading external input.
- NaN/Infinity: an error on read, null on write.
- Writing integer keys, lone surrogates or integers wider than 64 bits raises TypeError.
Indented output is byte-identical to json.dumps(indent=2, ensure_ascii=False).
Code copied into and run inside the agent host (core/eligibility/rules.py and its copies) does not use this module, so it depends on no third-party package.
"""
import pathlib

import orjson

def loads(data):
    """Parse str or bytes."""
    return orjson.loads(data)


def load_path(path):
    return orjson.loads(pathlib.Path(path).read_bytes())


def dumps(obj, *, indent=False, sort_keys=False) -> str:
    """JSON string. indent=True means 2-space indentation. No trailing newline."""
    option = 0
    if indent:
        option |= orjson.OPT_INDENT_2
    if sort_keys:
        option |= orjson.OPT_SORT_KEYS
    return orjson.dumps(obj, option=option or None).decode("utf-8")
