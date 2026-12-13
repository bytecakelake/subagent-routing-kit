#!/usr/bin/env python3
"""Codex PreToolUse hook entry point. Reads JSON from stdin and checks the spawn_agent call. Standard library only.

Exit code: 0 = done (on a block, deny JSON on stdout), 1 = a hook error such as bad input, which does not block.
If the hook crashes or times out, Codex does not block the call (fail-open). This guard is a safety net, not a security boundary.

With SUBAGENT_ROUTING_UNKNOWN=allow, calls with unknown eligibility are allowed. Any other value means deny (the default).
"""
import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import guard  # noqa: E402


def codex_home() -> pathlib.Path:
    return pathlib.Path(os.environ.get("CODEX_HOME") or pathlib.Path.home() / ".codex")


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read())
    except ValueError as exc:
        print(f"subagent-routing-kit: stdin is not valid JSON: {exc}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("subagent-routing-kit: stdin JSON is not an object", file=sys.stderr)
        return 1
    if payload.get("hook_event_name") != "PreToolUse":
        return 0
    unknown = guard.UNKNOWN_ALLOW if os.environ.get("SUBAGENT_ROUTING_UNKNOWN", "").strip().lower() == "allow" \
        else guard.UNKNOWN_DENY
    message = guard.check(payload, guard.load_capabilities(), codex_home=codex_home(), unknown=unknown)
    if message:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": message,
        }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
