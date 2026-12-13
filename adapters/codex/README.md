# Codex adapter

A plugin that runs part of the `core/eligibility` hard rules before Codex's `spawn_agent` call (as a PreToolUse hook) and ships `core/policy` as a Codex skill. The reference CLI is `@openai/codex@0.169.0`.

## Layout

```text
adapters/codex/
  collect_capabilities.py     codex debug models --bundled output -> model-capabilities.json
  model-capabilities.json     Capability snapshot (the 9 list-visible models in the CLI 0.169.0 bundled catalog)
  sync_plugin.py              Copies the core judge, policy and snapshot into the plugin folder (--check to verify)
  marketplace/                Local marketplace root (target of codex plugin marketplace add)
    .agents/plugins/marketplace.json
    plugins/subagent-routing-kit/
      .codex-plugin/plugin.json
      hooks/hooks.json        PreToolUse inside the top-level "hooks" wrapper, matcher "spawn_agent|Agent"
      scripts/                guard_hook.py (entry point) guard.py (logic) eligibility_rules.py (core copy) capabilities.json (snapshot copy)
      skills/subagent-orchestration/   SKILL.md (hand-written) + copies of core/policy
```

## Install (local marketplace)

```bash
codex plugin marketplace add ./adapters/codex/marketplace     # the path must start with ./ to be treated as local
codex plugin add subagent-routing-kit@subagent-routing-kit
```

Installing alone does not run the hook. Plugin hooks are unmanaged hooks, so they run only after **you review and trust them in `/hooks`** (Review hooks in the desktop app), and you must review them again when a plugin update changes the scripts. The hook works only when `python3` is on PATH and is 3.11 or later (`tomllib`).

## What it checks

It looks only at the call arguments (`model`, `reasoning_effort`, `agent_type`, `items`) and at custom agent files in the project (`.codex/agents/*.toml`, from cwd up to the git root) and the user directory (`$CODEX_HOME/agents`).

| Result | Condition |
|---|---|
| Block | Any candidate setting (the call value or a matching custom agent's value) names a model missing from the snapshot, an effort the model does not advertise, `none`, or an image input for a model without image support |
| **Eligibility unknown** | `model` or `reasoning_effort` appears neither in the call nor in any readable custom agent, or `agent_type` is a role the hook cannot read (built-in roles, `config.toml` roles) |
| Pass | Every candidate passes the rules and both model and effort are confirmed |

- Eligibility unknown **blocks** by default (fail-closed). Set `SUBAGENT_ROUTING_UNKNOWN=allow` to let it through; any other value is treated as block.
- **A pass means "the requested settings are in the snapshot", not that the model the subagent finally uses is confirmed.** When call arguments are omitted, the parent, the `[agents]` defaults (`default_subagent_model` and so on) or the role decide, and a custom agent can later override the call arguments. The hook cannot tell which one wins, so it checks both values. It does not read `config.toml`.
- `spawn_agent` V1 (`message`/`items`, `fork_context`) and V2 (`task_name` + `message`, `fork_turns`) have different fields, and `model`/`reasoning_effort` can be hidden from the schema. When hidden, they cannot be set through call arguments and must be set through a custom agent.
- There is a report that in V2 the hook may see the tool name joined as `collaborationspawn_agent` ([openai/codex#57539](https://github.com/openai/codex/issues/57539)), so the matcher is `spawn_agent|Agent` (an unanchored regex). How the name actually appears in this CLI version was not confirmed, because it requires a model call.
- If the hook crashes, times out or exits with code 1, Codex does not block the call (fail-open). It is not a security boundary.

## How much of core/eligibility is reused

Not a single line of `core/` was changed, and `eligibility_rules.py` is a byte-for-byte copy of `core/eligibility/rules.py`.

- **Rules that actually run**: `unknown_model`, `effort_unadvertised`, `effort_cannot_disable`, `modality_unsupported`.
- **Rules that run but are neutralized**: `service_tier_*` (`spawn_agent` has no service_tier argument, so it is fixed to `normal`), `route_not_registered` (the hook registers its single candidate itself).
- **Rules that cannot apply**: `effort_implicit` (omission is handled separately as "eligibility unknown" above), `context_exceeded` and `long_context_surcharge` (the hook input has no input token count, and the catalog has no surcharge figures), `tools_unsupported` (no per-task tool requirements), `free_to_paid_fallback` (Codex has no such concept), write scope and approval requirements (not in the hook input).
- That this adapter attached without changing core is one piece of evidence for neutrality. Until the completion definition in `docs/architecture.md` is met, do not call it "general-purpose".

## Capability snapshot

`model-capabilities.json` is a copy of `codex debug models --bundled` (no login or network needed); the CLI version and command are recorded in `source`. It is not guaranteed to match the models exposed to a given account or server-side changes. The 3 models not exposed through `list` are moved to `excluded_hidden` and therefore resolve to `unknown_model`. Values the catalog does not state were not invented: `long_context_surcharge_tokens` is `null` (unknown), and `reasoning_mandatory` is `true` because the catalog does not advertise a `none` effort (so `none` is rejected; a derived value). `context_tokens` is `context_window` (for example 272000); `max_context_window` (for example 872000) is kept for reference only. To refresh:

```bash
python adapters/codex/collect_capabilities.py --codex-bin <path to codex>   # or --catalog models.json --codex-version X
python adapters/codex/sync_plugin.py
```

The earlier plan (`docs/claude-codex-adapter-plan.md`) assumed a single model, `gpt-5.1-codex-max`. That assumption was dropped because the model is not in this bundled catalog.

## Verification levels

| Level | What | Status |
|---|---|---|
| Unit | `tests/test_codex_routing_guard.py`: hook logic (candidates, unknowns, role lookup, V1/V2 shapes) | Pass |
| Subprocess | Entry-point tests in the same file: stdin JSON -> stdout deny JSON and exit code | Pass |
| Package | `tests/test_codex_plugin_package.py`: manifests, `hooks` wrapper, matcher, marketplace, sync, stdlib boundary | Pass |
| Real CLI install | Optional checks in the same file with `CODEX_BIN=<path to codex>`: in an isolated HOME/CODEX_HOME, `marketplace add`, `plugin add`, cache files, hook discovery through app-server `hooks/list` (`source=plugin`, `trustStatus=untrusted`, `${PLUGIN_ROOT}` expanded), and running the expanded command directly | Pass on 0.169.0 |
| **Real hook firing** | Whether the hook actually blocks when a model calls `spawn_agent` after trust is granted | **Not verified** (needs model calls and authentication, not used) |
| Windows | Only `python3 "${PLUGIN_ROOT}/..."` is set, without `commandWindows`. Execution in a Windows shell | **Not verified** |

Until the hook has been seen firing, do not claim that the rules are enforced in Codex.
