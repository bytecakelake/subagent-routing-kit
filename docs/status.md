# Status by component

This document summarizes how far each part of the repository has been implemented and verified. For design background and the progress log, see `architecture.md`. For live-call evidence, see `validation/live-probe-plan.md`.

## Current: v0.7 (user-curated model map; the shipped route catalog was removed)

| Area | Status |
|---|---|
| Model map | The kit ships **no route list**. The map lives only in the user's Hermes config, curated by the user or by an agent following the bundled skill `routing-kit:model-map`. Routes belong to one of three channels: ChatGPT plan, Claude plan, or OpenRouter pay-per-use |
| Map checks (`core/routes.py`, `adapters/hermes/model_map.py`) | Implemented. The same check covers hand edits (`hermes routing-kit check`) and agent edits (`apply --file`): description fields must match the settings and never mention a fallback, fallbacks only cross to the other plan with a supported effort, `fallback_providers` must be present, plus the hard rules |
| Cross-subscription fallback | Opt-in. A route has `fallback_providers: []` unless the user asks for fallback, so it does not inherit the parent chain either. Fallback entries contain only the provider and model. Reasoning intensity uses the value of the original route, and the fallback model's context window may be smaller |
| Model catalog and latest-model check (`core/catalog/list_models.py`, `check_latest.py`) | `catalog` lists each channel's models with capabilities for curation. `latest` reports newer versions in the same family and removed models of the map's pinned IDs. Neither edits the map |
| Neutral policy (`core/policy`) | Written. `tools/check_core_neutral.py` checks that no dependent terms are present |
| Hard-rule checker (`core/eligibility`) | Implemented. In Hermes, the `routing-kit` plugin blocks violating routes before delegation |
| Hermes adapter | Thin skill; `hermes routing-kit` (show / check / apply / catalog / latest / validate / doctor); the `routing-kit` plugin bundles the map curation skill and the orchestration skill (`routing-kit:model-map`, `routing-kit:subagent-orchestration`); inspection of the installed Hermes (`validate_installed.py`, not an inference call) |
| Live verification of routes | The four high-performance subscription routes (Sol, Astra, Sonnet Code/Debug) passed a tool round trip (2026-12-09; provider confirmed via `agent.log`). The remaining subscription routes and actual fallback switching are **not verified** |
| Claude Code adapter | Implemented. `claude plugin validate` passes (plugin and marketplace). Does not judge built-in, managed, `--agents`, or plugin agents that the hook cannot see, or inherited models. Details in `adapters/claude-code/README.md` |
| Codex adapter | Implemented. Confirmed in an isolated HOME up to marketplace add, plugin add, and hook discovery. **Actual hook firing is not verified.** Unknown eligibility is blocked by default. Details in `adapters/codex/README.md` |
| Both adapters | Added without changes to `core/`, which demonstrates generality criterion 3 in `architecture.md`. However, no case yet applies the full hard rules in all three environments without trust assumptions, so the "general" definition of done is not yet met |
| Decision-model hybrid routing | Design only (`hybrid-routing-design.md`). Accuracy and savings **not measured** |

Role assignments are operating hypotheses, not measured performance rankings. OpenRouter prices and external evaluation metrics are public metadata as of 2026-10-30.

## Preparing subscription routes

- ChatGPT plan: in Hermes, run `hermes auth add openai-codex` (or `hermes model` → ChatGPT or Codex Subscription). Which models are available on which plan follows `available_in_plans` in the Codex catalog.
- Claude plan: requires the `claude-subscription-directsdk-experimental` plugin and the official `claude` CLI (`claude auth login`). Leave out models that run only on prepaid usage credits until the plan includes them. Credits are prepaid, so when the balance is zero such requests are rejected and not charged. Model access per plan may vary by account, so confirm with live calls.

## Known limitations (details)

- Earlier versions shipped a route catalog (`core/spec/variant-specs.json`) and a committed proposal; both were removed (commit c3abdb2) and remain in git history. `openrouter-subagent-rebuild-plan.md` is a manually maintained document, and some figures reflect the time it was written.
- `catalog` shows OpenRouter prices at query time. Subscription channels use plan limits instead of per-token rates.
- Capability data is keyed by model ID only. If the same ID appears on two channels with different capabilities, the later layer wins.
- How plan limits are actually deducted is either not disclosed by the providers or varies by account. Check each service's usage page after live calls.
- The Claude plan model list is a hand-maintained file (`core/spec/claude-plan-capabilities.json`); no public Claude catalog exists. The Claude comparison in `check_latest.py` borrows the `anthropic/claude-*` list from OpenRouter. Whether that model is actually available on a Claude plan must be checked separately.
- Hermes `model_map` passes only provider, model, base_url, api_key, api_mode, reasoning_effort, service_tier, and fallback_providers. We assume other router options cannot be used on subagent routes.
- `validate_installed.py` runs the conversion and parser functions of the installed Hermes source. It must be rerun when the Hermes version changes, and passing does not mean an actual call succeeded.
