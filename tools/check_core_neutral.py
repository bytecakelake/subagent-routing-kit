#!/usr/bin/env python3
"""Check that core/ is not tied to a specific agent framework. Standard library only.

Exits non-zero if a banned term appears in any text file under core/.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(r"hermes|delegate_task|model_map|advanced-delegation|/hermes-home|/workspace/", re.I)
TEXT_SUFFIXES = {".md", ".json", ".py", ".txt", ".yaml", ".yml", ".toml"}


def main(core=None):
    core = pathlib.Path(core) if core else ROOT / "core"
    hits = []
    for p in sorted(core.rglob("*")):
        if not p.is_file() or p.suffix not in TEXT_SUFFIXES:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            m = FORBIDDEN.search(line)
            if m:
                hits.append(f"{p.relative_to(core.parent).as_posix()}:{n}: {m.group(0)}")
    if hits:
        print("core/ contains agent-specific terms:", *hits, sep="\n  ")
        return 1
    print("OK: no agent-specific terms in core/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
