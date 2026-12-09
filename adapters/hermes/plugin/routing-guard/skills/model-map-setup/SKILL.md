---
name: model-map-setup
description: Use when setting up a user's subagent model map. Interview, configure, apply.
---

# Model map setup (routing-guard)

Builds the user's own subagent model map (`delegation.backends.model_map`) from the kit's candidate
routes, based on the subscriptions and plans they actually have. The kit ships every candidate; the
`hermes routing-kit configure` command keeps only the routes the user can use, and wires cross-plan
fallbacks between them only when the user asks for it.

## 1. Gather the facts (one question round)

Ask everything in one form, and recommend a default for each question:

- **Subscriptions and plan names**: ChatGPT (`free`, `go`, `plus`, `pro`, `team`, ...) and Claude (`pro`,
  `max`, `ultra`, or none). Ask for the plan name, not the price: a price includes local tax (for example,
  $22 = a $20 plan + 10% VAT).
- **Metered routes**: whether to keep the OpenRouter routes the plans cannot replace (audio input, Gemini
  visual reasoning, free experiments). Default: keep them.
- **Fallback**: whether a route should move to the other subscription when its plan hits a limit. Default: no.
  Never turn it on without the user's explicit yes: a fallback switches models silently.
- Routes to exclude and the default route. Usually none, and the default `M-Haiku-Balanced`.

Then check what each plan needs to work:

- ChatGPT: the `openai-codex` sign-in (`hermes auth add openai-codex`).
- Claude: the `claude-subscription-directsdk-experimental` plugin, plus the official `claude` CLI, logged in
  (`claude auth login`) and recent enough for the models in use.

## 2. Configure and preview

Hand the user the command; the docker sandbox cannot run the Windows `hermes`:

```
hermes routing-kit configure --chatgpt-plan plus --claude-plan pro --show
```

Read the summary with them. It lists the kept routes with their fallback and the dropped routes with the
reason. Then run it without `--show` to save. The command saves `profile.json` and
`model-map-proposal.json` in the plugin's data folder, which survives plugin updates. The command reuses
the saved profile for anything not given, so after a kit update a bare `hermes routing-kit configure`
rebuilds the map with the same choices.

Options: `--no-metered`, `--fallback` (off by default; `--no-fallback` turns a saved yes back off), `--exclude <route>` (repeatable), `--default <route>`.
`--chatgpt-plan none` drops a subscription.

## 3. Apply

```
hermes routing-kit apply            # dry run on the user's proposal
hermes routing-kit apply --apply    # backup, config set, read-back
```

The user restarts the gateway themselves. The terminal tool blocks a gateway restart from inside the
gateway, and the restart cuts running chats. The parent's route list is fixed at session start, so
verify in a **new session**.

## 4. Verify with real calls

- Send each new route a tiny task with one tool call (for example, run `echo probe-ok`).
- Confirm the provider and model in Hermes `agent.log` (`API call #` lines) and never trust the child's
  self-report.
- Ask the user to check each vendor's usage page and confirm the calls drew plan quota, not paid credits.
- If a route fails or draws credits, rerun `configure --exclude <route>` and apply again, or restore the
  backup that `apply` printed (`<HERMES_HOME>/backups/config/config.yaml.model-map.<timestamp>`; the newest
  five are kept, like Hermes' own config backups).

## Rules

- Route descriptions never mention fallbacks. A fallback is runtime config (`fallback_providers`) only.
- A plan route may fall back only to a route on the **other** subscription. A route on the same plan uses
  the same quota, and a metered route would spend money the user did not choose.
- Keep models that run only on paid usage credits on the user's plan out of the map (for example, Fable on
  Claude Pro). Usage credits are prepaid: with no balance, such a request is refused, not billed.
- Do not state plan or billing behaviour from docs alone. A host doc or a plugin README can be wrong for a
  given account, so prefer account evidence (logs, the usage page) and say which one you used.
- Model availability per plan comes from the kit's capability data. To check for newer models, run
  `hermes routing-kit check-latest --chatgpt-plan <plan>`.
