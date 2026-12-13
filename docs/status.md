# Status by component

This document summarizes how far each part of the repository has been implemented and verified. For design background and the progress log, see `architecture.md`. For live-call evidence, see `validation/live-probe-plan.md`.

## Current: v0.6 (high-performance route moved to subscription plans, latest-model check added)

| Area | Status |
|---|---|
| Tier taxonomy and variant specs | `core/spec/variant-specs.json` is the **full candidate set**. `configure` selects only the routes that match the user's subscriptions and plans. There are three channels: ChatGPT plan, Claude plan, and OpenRouter pay-per-use. Pay-per-use is kept only for routes that a subscription cannot replace (audio input, some vision models, free experiments) |
| Cross-subscription fallback | Off by default. Enabled only with `configure --fallback`, which exports same-tier models from other subscriptions as `fallback_providers`. When off, each route gets `fallback_providers: []` so it does not inherit fallbacks from the parent setting either. Fallback entries contain only the provider and model. Reasoning intensity uses the value of the original route, and the fallback model's context window may be smaller |
| Latest-model check (`core/catalog/check_latest.py`) | Pins models to exact IDs and reports newer versions in the same family and removed models. Does not fix the spec automatically |
| Neutral policy (`core/policy`) | Written. `tools/check_core_neutral.py` checks that no dependent terms are present |
| Hard-rule checker (`core/eligibility`) | Implemented. In Hermes, the `routing-guard` plugin blocks violating routes before delegation |
| Hermes adapter | Thin skill; `model_map` export and apply; inspection of the installed Hermes (`validate_installed.py`, not an inference call); `hermes routing-kit` command |
| Live verification of routes | The four high-performance subscription routes (Sol, Astra, Sonnet Code/Debug) passed a tool round trip (2026-12-09; provider confirmed via `agent.log`). The remaining subscription routes and actual fallback switching are **not verified** |
| Claude Code adapter | Implemented. `claude plugin validate` passes (plugin and marketplace). Does not judge built-in, managed, `--agents`, or plugin agents that the hook cannot see, or inherited models. Details in `adapters/claude-code/README.md` |
| Codex adapter | Implemented. Confirmed in an isolated HOME up to marketplace add, plugin add, and hook discovery. **Actual hook firing is not verified.** Unknown eligibility is blocked by default. Details in `adapters/codex/README.md` |
| Both adapters | Added without changes to `core/`, which demonstrates generality criterion 3 in `architecture.md`. However, no case yet applies the full hard rules in all three environments without trust assumptions, so the "general" definition of done is not yet met |
| Decision-model hybrid routing | Design only (`hybrid-routing-design.md`). Accuracy and savings **not measured** |

Role assignments are operating hypotheses, not measured performance rankings. OpenRouter prices and external evaluation metrics are public metadata as of 2026-10-30.

## Preparing subscription routes

- ChatGPT plan: in Hermes, run `hermes auth add openai-codex` (or `hermes model` → ChatGPT or Codex Subscription). Which models are available on which plan follows `available_in_plans` in the Codex catalog.
- Claude plan: requires the `claude-subscription-directsdk-experimental` plugin and the official `claude` CLI (`claude auth login`). Models that run only on prepaid usage credits are excluded from candidates until they are included in the plan. Credits are prepaid, so when the balance is zero such requests are rejected and not charged. Model access per plan may vary by account, so confirm with live calls.

## Known limitations (details)

- `core/spec/variant-specs.json` is the source of the variants (roles, prohibition conditions, and prices are maintained by hand). The old generator `build_variants.py` was removed and is in git history. `openrouter-subagent-rebuild-plan.md` is a manually maintained document, and some figures reflect the time it was written.
- Prices (`input_per_million`, etc.) exist only for the OpenRouter channel and are not updated automatically. Subscription channels use plan limits instead of per-token rates.
- How plan limits are actually deducted is either not disclosed by the providers or varies by account. Check each service's usage page after live calls.
- The Claude comparison in `check_latest.py` borrows the `anthropic/claude-*` list from OpenRouter. Whether that model is actually available on a Claude plan must be checked separately.
- Hermes `model_map` passes only provider, model, base_url, api_key, api_mode, reasoning_effort, service_tier, and fallback_providers. We assume other router options cannot be used on subagent routes.
- `validate_installed.py` runs the conversion and parser functions of the installed Hermes source. It must be rerun when the Hermes version changes, and passing does not mean an actual call succeeded.
