# subagent-routing-kit

Route subagent work to the right model for the job, and block bad routes before they run.

When an agent hands work to subagents, it has to choose a model, a reasoning effort and a speed tier for each task. Made ad hoc, that choice either wastes money (a frontier model for a lookup) or quietly fails: the route isn't registered, the effort level isn't supported, or a free model falls back to a paid one. This kit turns the choice into a written policy and backs it with a rule checker that runs before every delegation.

## Features

- **Tiered routes.** Each route is a task-specific variant (model + reasoning effort + speed), grouped into tiers by operating policy rather than by model prestige.
- **Your map, curated for you.** The kit ships no route list. You, or your agent on your behalf, pick routes from what your ChatGPT or Claude plan includes; a bundled skill tells the agent how to curate. Metered (pay-per-token) routes are used only to fill gaps.
- **One check for every edit.** Whether you edit `config.yaml` by hand or the agent writes the map, `check` applies the same rules: valid fields, descriptions that match the actual settings, cross-plan-only fallbacks, and the hard rules below.
- **Pre-flight guard.** A hook checks every delegation against hard rules and blocks violations, listing alternative routes.
- **Pinned models, checked for updates.** Vendors offer no reliable "latest" alias, so models are pinned to exact IDs and `latest` reports newer or retired ones.
- **Agent-neutral core.** Policy, data and the rule checker live in `core/`. Agent-specific packaging lives in `adapters/`.

## Supported agents

| Agent | Status | What you get |
|---|---|---|
| [Hermes](https://hermes-agent.nousresearch.com) | Usable | `routing-guard` plugin: pre-call guard, `hermes routing-kit` CLI, map curation skill |
| Claude Code | Experimental | Plugin with an `Agent`/`Task` PreToolUse hook and a policy skill. See [`adapters/claude-code/`](adapters/claude-code/README.md) |
| Codex | Experimental | Plugin with a `spawn_agent` PreToolUse hook and a policy skill; hook firing not yet verified in a live session. See [`adapters/codex/`](adapters/codex/README.md) |

## Quick start (Hermes)

```powershell
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard
hermes plugins enable routing-guard        # answer y to install the Python dependencies
hermes routing-kit doctor                  # check dependencies and bundled scripts
```

Then ask your agent to build the map, for example: "Set up my subagent model map. I have ChatGPT Plus and Claude Pro; avoid metered models unless nothing else fits." The bundled skill `routing-guard:model-map` tells the agent how to curate routes, check them and apply them. To do it yourself:

```powershell
hermes routing-kit catalog --channel chatgpt-plan --plan plus   # models your plan offers, with capabilities
hermes routing-kit show --json > map.json                       # current map as editable JSON
hermes routing-kit apply --file map.json                        # check only, writes nothing
hermes routing-kit apply --file map.json --apply                # back up config.yaml, apply, read back
hermes routing-kit check                                        # after editing config.yaml by hand
```

Restart the gateway to load a new map (it ends running conversations), then open a **new session** so the delegation tool lists the new routes. `hermes routing-kit latest` reports newer versions of the pinned models; updating the plugin never changes your map. Commands, settings, verification and rollback: [`adapters/hermes/plugin/routing-guard/README.md`](adapters/hermes/plugin/routing-guard/README.md).

## How it works

```text
core/       agent-neutral: routing policy, map checks, rule checker, catalog tools
adapters/   per-agent packaging: Hermes plugin and skill, Claude Code plugin, Codex plugin
```

Every route in your map belongs to a channel: a ChatGPT plan, a Claude plan, or metered OpenRouter. The kit collects each model's capabilities from that channel's source (the OpenRouter API, the public Codex model catalog, or a documented Claude plan file), and the checks judge the map against them. Route descriptions state the model tier, reasoning effort and billing; the parent agent picks a route from those fields, never from its name.

The rule checker (`core/eligibility`) runs before any model-based recommendation and cannot be overridden by one:

| Rule | Rejected when |
|---|---|
| Registration | The route isn't registered with the agent |
| Reasoning effort | Not specified, or a value the model doesn't publish |
| Speed | Not specified, or outside the verified tier |
| Free → paid | A free route could fall back to a paid model |
| Input | Unsupported modality or tools, or context exceeded |

High-risk tasks get an independent-review flag on top of these rules; the flag never relaxes a rule. Tier assignments are operating hypotheses, not measured rankings.

## Limitations

- Model capabilities and prices are snapshots taken on a collection date. Re-collect before relying on them.
- The guard can only check what the delegation call exposes. Input length, approval requirements and write scope are not enforced at runtime.
- How subscription quotas are consumed varies by vendor and account. Check your provider's usage page.
- Claude Code and Codex adapters cannot see every way those agents define subagents. Their READMEs list what is and isn't checked.

## Documentation

| Document | Contents |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | Design goals, core/adapter contract, definition of "agent-neutral" |
| [`docs/status.md`](docs/status.md) | Component status and what has been verified live |
| [`docs/development.md`](docs/development.md) | Repo layout, dev setup, scripts, tests, rule checker API |
| [`docs/validation/`](docs/validation/) | Live probe records |
| [`docs/research-basis.md`](docs/research-basis.md) | Sources behind the policy |

Documents under `docs/` are currently written in Korean.

## License

[Apache-2.0](LICENSE)
