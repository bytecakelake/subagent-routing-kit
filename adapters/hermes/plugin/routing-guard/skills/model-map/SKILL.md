---
name: model-map
description: Use when building or changing the subagent model map. Curate, check, apply.
---

# Subagent model map (routing-guard)

The model map is the list of subagent routes in Hermes' `delegation.backends.model_map`. The kit ships
**no route list**: you curate the routes from what the user asks for and what their subscriptions offer.
The Hermes config is the only source of truth, and two editing paths lead into it. Both end with the same
check.

- **The user edits it by hand** (in `config.yaml` or with `hermes config set`). Run `hermes routing-kit check`
  afterwards and explain any problem it reports.
- **You edit it for the user.** You have full autonomy: read, edit, check, and apply without asking for each
  step. Report what changed afterwards.

## Commands

```
hermes routing-kit show                  # current map: route, provider/model, effort, tier, billing, fallback
hermes routing-kit show --json           # editable JSON {options, default}; api_key values are left out
hermes routing-kit catalog --channel chatgpt-plan --plan plus   # candidate models with capabilities
hermes routing-kit check                 # check the map in config (collects capabilities first)
hermes routing-kit apply --file map.json            # check a JSON map, write nothing
hermes routing-kit apply --file map.json --apply    # backup, hermes config set, read-back
hermes routing-kit latest                # newer versions of the pinned models (never edits)
```

`catalog` channels are `chatgpt-plan` (Hermes provider `openai-codex`), `claude-plan` (provider
`claude-subscription-directsdk-experimental`), and `openrouter` (metered). Add `--search <text>` or `--json`
to narrow or parse the list. The `claude-plan` list is a hand-maintained file with no public catalog
behind it. Confirm a model there against the DirectSDK plugin's own model list before relying on it. The Codex
catalog can still list retired models with a plan in `available_in_plans`. Check the vendor's retirement
notes before you offer an older generation.

## Curating routes

Work from the user's request and the catalog data. Neither a remembered earlier map nor a model's
reputation is a reason to pick it.

1. **Facts first.** Find out which subscriptions and plan names the user has, whether metered spending is
   allowed, and what the map is for. Prefer account evidence (sign-in status, earlier logs) to asking.
   Read the current map with `show`.
2. **Coverage.** The parent picks routes by the policy tiers in the `subagent-orchestration` skill. Make
   sure each tier the user's work needs has a fitting route. Usually that means `Low`, `Mid` with low,
   medium, and high effort, and `Frontier` with medium and high effort. Add `Multimodal` only for input the
   plan models cannot take; the `in=` column of the catalog shows each model's inputs. `Free` is optional.
3. **Prefer plan quota.** Put a route on a plan channel when a plan model fits. Use a metered route only
   for a capability gap or when the user asks. Leave out models that the user's plan serves only through
   paid usage credits.
4. **Pin exact IDs.** Never use a floating "latest" alias. One model may back several routes that differ
   only in effort, for example a quick, a balanced, and a deep route.
5. **Effort.** Use only an effort that the catalog lists for that model. `none` works only where the model
   can turn reasoning off.
6. **When candidates are close,** say so to the user, pick by capability fields and plan quota, and plan a
   live probe instead of claiming one model is better.

## Route fields

- `name`: a label. Use a letter or digit first, then letters, digits, `.`, `_`, or `-`, up to 64
  characters, for example `F-Sol-Standard`. The parent never chooses by name.
- `provider` and `model`: the provider from the channel list above and the exact model ID.
- `reasoning_effort` and `service_tier`: always explicit. `normal` is the only verified service tier.
- `description`: say what the route is for, then `Avoid: ...`, then exactly
  `tier=<Low|Mid|Frontier|Multimodal|Free>; reasoning=<effort>; speed=normal(<latency intent>, unmeasured); billing=<plan quota|metered>.`
  The check rejects fields that disagree with the route's settings. Never mention fallbacks in a
  description.
- `fallback_providers`: always present. Use `[]` unless the user asked for cross-subscription fallback.
  A missing key silently inherits the global chain. A fallback entry is `{provider, model}` on the
  **other** plan. Fallbacks within the same plan share its quota, and a metered fallback spends money
  nobody chose. The fallback model must take the route's effort, and its context window may be smaller.
- `default`: usually a balanced `Mid` plan route.

If the kit does not know a provider, the check cannot collect that model's capabilities. Write them to
`capabilities.local.json` in the plugin data folder (`hermes routing-kit doctor` prints its path). Use the
same shape as the kit's capability file: `{"models": {"<id>": {context_tokens, input_modalities,
supports_tools, supports_reasoning, reasoning_mandatory, supported_efforts, long_context_surcharge_tokens,
free}}}`. Cite the source of every value.

## Applying an edit

1. `hermes routing-kit show --json > <scratch>/map.json`, then edit the file. Keep it outside any repository.
2. `hermes routing-kit apply --file <scratch>/map.json` until the check passes, then add `--apply`.
   Secrets left out by `show --json` are carried over from the current route with the same name.
3. A gateway restart loads the new map, and it cuts the running conversation. Finish everything else
   first, then tell the user that a restart is needed. If a host approval rule blocks the restart command,
   do not work around it. The route list a session sees is fixed at session start, so verify in a **new
   session**.
4. Probe each new or changed route with one tiny tool-using task (for example, run `echo probe-ok`).
   Confirm the provider and model in Hermes `agent.log` (`API call #` lines) rather than from the
   child's self-report. If a route fails, fix or remove it and apply again. Every apply leaves a backup
   under `backups/config/`.

## Keeping it current

- `hermes routing-kit update --apply` moves each pinned model to the newest version in its family, checks
  the result, and writes it; names, efforts and descriptions stay. It never replaces a missing model or
  writes a map that fails the check; those need curation. A scheduled update runs it on the host:
  `hermes routing-kit install-schedule` writes `routing-kit-update.py` into `<HERMES_HOME>/scripts`, and a
  cron job uses it as its `script` and reports the output. Probe changed routes in the next session.
- `hermes routing-kit latest` only reports (exit 1 when a pinned model has a newer version or has
  disappeared).
- A kit update never changes the map. Run `hermes routing-kit check` after an update anyway, because the
  rules may have tightened.
- Record in the reply what changed and why: routes added, removed, or changed, and the evidence used.
