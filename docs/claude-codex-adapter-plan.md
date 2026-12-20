# Plan: Claude Code / Codex plugin adapters (second and third adapters)

This performs the "previous work order 5" in `docs/architecture.md` (pick one second-adapter candidate,
check its format, and verify that neutrality actually holds) for two targets: Claude Code and Codex.
Scope is confirmed as a **full port** (decided by the user on 2026-11-16): research and write a fresh
snapshot of each CLI's native per-model capabilities, then port the entire `core/eligibility` rule set.
There is one PR per target, two in total (`adapters/claude-code/`, `adapters/codex/`). Each PR contains
that target's capability-snapshot collection commit and its plugin implementation commit.

## Facts confirmed from official docs (researched 2026-11-16)

### Plugin format (both confirmed in official docs)

- **Claude Code**: manifest `.claude-plugin/plugin.json` (optional; without it, the standard layout is scanned).
  Components: `skills/`, `agents/`, `hooks/hooks.json`, `.mcp.json`, etc. Marketplace is
  `.claude-plugin/marketplace.json`. Session-only testing uses `--plugin-dir <path>`.
- **Codex**: manifest `.codex-plugin/plugin.json`. Marketplace is `.agents/plugins/marketplace.json`
  (the legacy `.claude-plugin/marketplace.json` location is also recognized). Hooks load automatically when
  the plugin is enabled, but **do not run until trust is confirmed**: the user must approve them in `/hooks`
  (admin-deployed hooks excepted).
- **The hook schema is effectively identical in both CLIs**: in `hooks/hooks.json`, events (such as `PreToolUse`)
  map to a matcher array, then to `{"type": "command", "command": "...", "timeout": N}`. Hooks receive JSON on
  stdin (`hook_event_name`, `tool_name`, `tool_input`). To block, either exit with code 2 and write to stderr, or
  exit 0 and write stdout JSON `{"hookSpecificOutput": {"hookEventName": "PreToolUse",
  "permissionDecision": "deny", "permissionDecisionReason": "..."}}`.
  For Claude compatibility, Codex also passes `CLAUDE_PLUGIN_ROOT`/`CLAUDE_PLUGIN_DATA` as environment
  variables alongside `PLUGIN_ROOT`/`PLUGIN_DATA`.
- **The subagent spawn tool name is `Agent` in both CLIs.** Claude Code renamed the `Task` tool to `Agent` in
  v2.1.63 and keeps `Task(...)` as an alias. Codex's local function tool `spawn_agent` also matches the matcher
  alias `Agent`. Therefore both hooks install `Agent` as the matcher (Claude Code uses `Agent|Task`).
- **Skills (`SKILL.md`) are read in the same format by all three environments (Hermes/Claude Code/Codex).**
  This is the component with the lowest porting risk.

### Axis differences in native subagent settings (important asymmetry)

| Axis | Claude Code `.claude/agents/*.md` frontmatter | Codex `.codex/agents/*.toml` |
|---|---|---|
| Model | `model:` (alias opus/sonnet/haiku/fable or full ID) | `model` |
| Reasoning effort | `effort:` field (`low`/`medium`/`high`/`xhigh`/`max`; the allowed steps differ by model) + per-call `effort` parameter (v2.1.292+). The `CLAUDE_CODE_EFFORT_LEVEL` environment variable overrides both | `model_reasoning_effort` (can be pinned per agent) |
| Service tier | No concept | No concept |
| Free-to-paid fallback | No concept (subscription/API billing; no free models like OpenRouter's) | No concept |

**Conclusion (corrected on re-check 2026-11-16)**: Both CLIs support per-agent reasoning effort. The Claude Code
adapter checks only the `effort` it **observes** in the hook (the agent file's `effort:` or the call parameter)
against `supported_efforts` (`effort_unadvertised`). When effort is **not specified** (`effort_implicit`), it falls
back to the session level, so it is not blocked (an adapter-specific exemption; the core rule is unchanged).
The environment variable `CLAUDE_CODE_EFFORT_LEVEL` and the session `/effort` are not visible to the hook, so the
effective effort is not guaranteed. Neither CLI has a service tier or free-fallback axis, so `service_tier` is
pinned to `"normal"` on all native paths, which makes those rules harmless. Length-based rules are skipped because
`tool_input` has no input length (the same limitation as the Hermes routing-kit guard).

**Observability (corrected)**: Built-in agents (`Explore`/`Plan`/`general-purpose`, etc.), managed agents,
`--agents`, and plugin agents cannot be located as files by the hook. Therefore, "unregistered → block" is not
done. The effective model of an omitted `model` or `inherit` also depends on the session, `CLAUDE_CODE_SUBAGENT_MODEL`,
and the provider, so it is not judged. The `opus`/`sonnet`/`haiku` aliases resolve to different models depending on the
provider (the snapshot is approximate, based on the Anthropic API). The hook file `hooks/hooks.json` must have a
top-level `"hooks"` wrapper (confirmed with `claude plugin validate` 2.1.325), and the marketplace root is
`adapters/claude-code/` (`.claude-plugin/marketplace.json`).

### Native model capability snapshot (collected, sources noted)

**Claude Code** (sources: code.claude.com/docs/en/model-config, platform.claude.com/docs/en/models/overview,
platform.claude.com/docs/en/build-with-claude/effort — accessed 2026-11-16):

| Alias/ID | context_tokens | supported_efforts | reasoning_mandatory |
|---|---|---|---|
| opus / claude-opus-5-5 | 1,000,000 | low,medium,high,xhigh,max | true (always adaptive) |
| sonnet / claude-sonnet-5-5 | 1,000,000 | low,medium,high,xhigh,max | true |
| haiku / claude-haiku-5-5 | 1,000,000 | low,medium,high,xhigh,max | true |
| fable / claude-fable-5-2 | 1,000,000 | low,medium,high,xhigh,max | true |

`long_context_surcharge_tokens` is set to `null` (unknown) because this research did not find an official figure.
The core rules treat unknown as a warning only, so this is safe. `input_modalities={text,image}`,
`supports_tools=true`, and `free=false` are all confirmed in official docs.

**Codex** (sources: github.com/openai/codex docs/config.md, developers.openai.com model pages,
openai.com/index/gpt-5-1-codex-max — accessed 2026-11-16):

| Model | context_tokens | supported_efforts |
|---|---|---|
| gpt-5.1-codex-max | 400,000 | minimal,low,medium,high,xhigh |

Scope is limited to one model (the exact context/effort combinations of other Codex models were not confirmed in this
research). A model not in the list is intentionally rejected as `unknown_model`. To use a new model, the snapshot must
be updated first (the same operational cost as updating `capabilities_path` in the Hermes routing-kit plugin).

## Design

Each adapter follows the same three-stage structure as `adapters/hermes/`: raw data (snapshot) → sync script →
installed plugin copy. The difference: instead of "read from app settings" as in Hermes, the path registry is built by
**scanning the project's native agent definition files directly at hook execution time** (`.claude/agents/*.md` +
`~/.claude/agents/*.md`, or `.codex/agents/*.toml` + `~/.codex/agents/*.toml`). This is the single source of truth on each
platform that actually exists, corresponding to Hermes's "currently registered model_map".

```text
adapters/claude-code/
  model-capabilities.json       # raw native snapshot (includes collection date and sources)
  sync_plugin.py                # copies core/eligibility/rules.py + snapshot + skills into the plugin copy
  plugin/subagent-routing-kit/
    .claude-plugin/plugin.json
    hooks/hooks.json            # {"hooks": {"PreToolUse": ...}}, matcher "Agent|Task"
    guard_hook.py                # hook entry point (reads JSON from stdin, outputs exit code/JSON)
    guard.py                     # pure logic (scan agent files -> Route list -> core judgment)
    agent_frontmatter.py         # minimal YAML frontmatter parser (standard library only, scalar key: value only)
    eligibility_rules.py         # copy of core/eligibility/rules.py
    capabilities.json            # copy of model-capabilities.json
    skills/subagent-orchestration/SKILL.md
    README.md
  README.md
adapters/codex/
  (same structure; .codex-plugin/plugin.json; agent_toml.py uses the standard tomllib)
```

## Unsupported items (to be listed in the README)

- Claude Code: all reasoning-effort rules (no native axis), long-context surcharge (figure unconfirmed), input-token-length
  rules (no length information in `tool_input`), modality/tool requirements (per-task requirements are not in the hook arguments).
- Codex: long-context surcharge (no confirmed official figure), input-token-length rules, modality/tool requirements
  (same reason). Project directory detection assumes the CWD (no official "current project path" environment variable was
  found), and it has **not been verified with an actual Codex installation**.
- Both adapters: the `claude`/`codex` CLI binaries are not in this sandbox (global npm installation was blocked by the
  approval policy), so **actual installation and hook firing have not been verified.** Only pure-logic unit tests were
  confirmed to pass. Final confirmation is needed in the user's real environment with `claude plugin validate` /
  `codex plugin validate` (or a `--plugin-dir` session test). This is the same limitation as the existing precedent of
  `apply_model_map.py --apply`.

## Work order

1. [x] Official docs research and scope confirmation (this document).
2. [ ] PR 1 (`feature/claude-code-plugin-adapter`): full implementation of `adapters/claude-code/` + unit tests +
   README + expansion of `tools/check_core_neutral.py` targets + updates to the root README/architecture.md.
3. [ ] PR 2 (`feature/codex-plugin-adapter`): full implementation of `adapters/codex/` (same pattern, TOML parser).
4. [ ] For both PRs, get the results of `claude plugin validate` / `codex plugin validate` from the user's environment and
   update the "Unsupported items" in this document (promote verified items).

## Progress log

- 2026-11-16: Scope confirmed as full port. Official docs research completed (plugin format, hook schema, subagent spawn
  tool name, axis differences in native settings, model capability snapshot). PR 1 started.
- 2026-11-16 (Codex implementation corrections): Among the research above, the following were corrected during
  implementation against the actual CLI (`@openai/codex@0.169.0`) and official docs.
  (1) The model snapshot is not the single model `gpt-5.1-codex-max` but the 9 exposed models from
  `codex debug models --bundled` (`adapters/codex/model-capabilities.json`).
  (2) Even in this sandbox, the CLI was fetched with `npm exec @openai/codex@0.169.0`, and marketplace add, plugin add,
  and hook discovery were actually performed (the "no binary" limitation was resolved). Hook firing still unverified, as it
  requires a model call.
  (3) The hook config requires a top-level `hooks` wrapper, and installed non-managed hooks do not run until trusted in `/hooks`.
  (4) `spawn_agent` has different fields in V1 (`fork_context`) and V2 (`task_name`, `fork_turns`), and `model`/`reasoning_effort`
  may be hidden. A custom agent can overwrite the model later, so the final model is not determined. Both values are checked.
  (5) Project detection uses the `cwd` from the hook input.
