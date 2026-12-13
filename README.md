# subagent-routing-kit

Route subagent work to the right model for the job, and block bad routes before they run.

When an agent hands work to subagents, it has to choose a model, a reasoning effort and a speed tier for each task. Made ad hoc, that choice either wastes money (a frontier model for a lookup) or quietly fails: the route isn't registered, the effort level isn't supported, or a free model falls back to a paid one. This kit turns the choice into a written policy and backs it with a rule checker that runs before every delegation.

## Features

- **Tiered routes.** Each route is a task-specific variant (model + reasoning effort + speed), grouped into tiers by operating policy rather than by model prestige.
- **Fits your subscriptions.** `configure` picks the routes your ChatGPT or Claude plan actually includes. Metered (pay-per-token) routes are opt-in.
- **Pre-flight guard.** A hook checks every delegation against hard rules and blocks violations, listing alternative routes.
- **Pinned models, checked for updates.** Vendors offer no reliable "latest" alias, so models are pinned to exact IDs and `check-latest` reports newer or retired ones.
- **Agent-neutral core.** Policy, data and the rule checker live in `core/`. Agent-specific packaging lives in `adapters/`.

## Supported agents

| Agent | Status | What you get |
|---|---|---|
| [Hermes](https://hermes-agent.nousresearch.com) | Usable | `routing-guard` plugin: pre-call guard, `hermes routing-kit` CLI, setup skill |
| Claude Code | Experimental | Plugin with an `Agent`/`Task` PreToolUse hook and a policy skill. See [`adapters/claude-code/`](adapters/claude-code/README.md) |
| Codex | Experimental | Plugin with a `spawn_agent` PreToolUse hook and a policy skill; hook firing not yet verified in a live session. See [`adapters/codex/`](adapters/codex/README.md) |

## Quick start (Hermes)

```powershell
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard
hermes plugins enable routing-guard        # answer y to install the Python dependencies
hermes routing-kit doctor                  # check dependencies and bundled scripts
hermes routing-kit configure --chatgpt-plan plus --claude-plan pro   # build a proposal for your plans
hermes routing-kit apply                   # dry run, writes nothing
hermes routing-kit apply --apply           # back up config.yaml, apply, read back
hermes gateway restart -y                  # load the new routes and the guard
```

Restarting the gateway ends running conversations. After it, open a **new session** so the delegation tool lists the new routes. To update later, run `hermes plugins update routing-guard`, then `hermes routing-kit configure` (with no arguments it reuses your saved answers) and `hermes routing-kit apply --apply`.

`configure` options: `--no-metered` drops pay-per-token routes, `--fallback` enables cross-subscription fallback (off by default), `--exclude <route>` and `--default <route>` adjust the set, and `--show` previews the result. The bundled skill `routing-guard:model-map-setup` can walk an agent through the whole setup. Commands, settings, verification and rollback: [`adapters/hermes/plugin/routing-guard/README.md`](adapters/hermes/plugin/routing-guard/README.md).

## How it works

```text
core/       agent-neutral: route specs, tiers, routing policy, rule checker, catalog tools
adapters/   per-agent packaging: Hermes plugin and skill, Claude Code plugin, Codex plugin
```

The candidate routes are defined in [`core/spec/variant-specs.json`](core/spec/variant-specs.json), and each one belongs to a channel: a ChatGPT plan, a Claude plan, or metered OpenRouter. Metered routes cover only what the subscriptions can't, such as audio input and some vision models. `configure` selects the subset your account can use.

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
