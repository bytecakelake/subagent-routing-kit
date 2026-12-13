# Live Probe Plan: 17-Route Verification (2026-10-30)

## Purpose

Confirm that the 17 `model_map` routes actually **are called, use tools, and follow the required format**. So far, what has been confirmed is config reflection and offline compatibility. This is not a performance or quality measurement.

## Scope and Budget

- Five representative routes plus one default route (smoke test already completed) = 6 routes. A full run of all 17 routes is postponed until this stage passes.
- Limits: total **$1**; frontier routes run once each; a route stops after 2 consecutive failures.
- Parallelism is up to 2 batches. Since `max_concurrent_children` is 30, lower it explicitly when running.

## Target Routes

| Route | Model | Reasoning | What is verified |
|---|---|---|---|
| `M-Haiku-Balanced` (default) | claude-haiku-5.5 | medium | Whether the default route works without options (smoke test) |
| `F-Sol-Deep` | gpt-6.1-sol | high | Whether a frontier model accepts the high reasoning level |
| `M-Terra-Balanced` | gpt-6.1-terra | medium | Middle-tier default route |
| `L-GLM-Extract` | glm-5.3-flash | low | Combination of a reasoning-required model with low |
| `Free-Nemotron-Visual` | nemotron-3.5-super-vl:free | none | Free route with `none` (reasoning off) delivered |
| `MM-Gemini-Inspect` | gemini-4-argon | low | Reading visual input |

## Three-Step Probe

Apply the same sequence to each route. If an earlier step fails, skip the later steps.

1. **Short response**: do not use tools; return exactly `PROBE-OK` and nothing else. Checks whether the route itself responds.
2. **Forced tool call**: read the first heading line of `README.md` and report it verbatim. Checks whether a tool round trip actually works.
3. **Structured output**: return only JSON of the form `{"route": "<name>", "read_ok": true, "first_heading": "<string>"}`. Checks format compliance.

The vision route (`MM-Gemini-Inspect`) replaces steps 1 and 2 with **reading one image**. Use an existing image in the repository or one simple chart.

## Record Format

Record each route in `docs/validation/live-probes-20261030.json`.

```json
{
  "route": "F-Sol-Deep",
  "model": "openai/gpt-6.1-sol",
  "reasoning_effort": "high",
  "probes": [
    {"step": "short", "ok": true, "reply": "PROBE-OK", "error": null},
    {"step": "tool", "ok": true, "reply": "…", "error": null},
    {"step": "json", "ok": true, "reply": "{…}", "error": null}
  ],
  "observed": "Only facts observed in the child's responses. Mark model, latency, and cost as estimates unless they are confirmed values"
}
```

If the child does not return latency or cost, record that they were **not measured**. Do not present estimates as measurements.

## Judgment Criteria

| Result | Interpretation |
|---|---|
| All 3 steps pass | The route can be used for tool tasks |
| Only step 1 passes | Use for text-only tasks. Do not assign tool tasks |
| Step 2 fails (no tool call, or error) | Do not use the route. Record the cause |
| Option rejected or error response | Configuration problem. Remove the route from the list and review |
| Free route fails | Do not automatically promote to paid. Record as a failure |

## Stop Conditions

- Two consecutive failures on the same route → stop that route and continue with the rest
- Budget cap approached → hold the remaining routes and report
- Gateway or configuration changes → the session schema changes, so restart and begin again

## Execution Results (2026-10-30)

Raw data is in `docs/validation/live-probes-20261030.json`. Each route's model was cross-checked against the `manifest.json` of its delegation.

| Route | Actual model | Probe | Verdict |
|---|---|---|---|
| `F-Sol-Standard` | gpt-6.1-sol | tool + JSON | Pass |
| `F-Sol-Deep` | gpt-6.1-sol | response, tool, JSON | 3 steps passed |
| `F-Sonnet-Code` | claude-sonnet-5.5 | tool + JSON | Pass |
| `F-Sonnet-Debug` | claude-sonnet-5.5 | tool + JSON | Pass |
| `M-Terra-Quick` | gpt-6.1-terra | tool + JSON | Pass |
| `M-Terra-Balanced` | gpt-6.1-terra | response, tool, JSON | 3 steps passed |
| `M-Terra-Deep` | gpt-6.1-terra | tool + JSON | Pass |
| `M-DeepSeekPro-Plain` | deepseek-v4-pro | tool + JSON | Pass (reasoning off) |
| `M-DeepSeekPro-Reason` | deepseek-v4-pro | tool + JSON | Value passed, **code fence** |
| `M-Haiku-Quick` | claude-haiku-5.5 | tool + JSON | Pass |
| `M-Haiku-Balanced` | claude-haiku-5.5 | response | Pass |
| `M-Qwen-Lite` | qwen3.8-flash | tool + JSON | Pass (reasoning off) |
| `L-GLM-Extract` | glm-5.3-flash | response, tool, JSON | 3 steps passed |
| `Free-Nemotron-Visual` | nemotron-3.5-super-vl:free | response, tool, image | Conditional pass |
| `MM-MiMo-Inspect` | mimo-v2.6-flash | image | Value passed, **key mismatch** |
| `MM-Gemini-Inspect` | gemini-4-argon | image | Reading accurate |
| `MM-Gemini-Reason` | gemini-4-argon | image (reasoning) | Maximum, minimum, and difference of 70 correct |

All 17 routes functionally responded, and the routes that need tools actually ran them. There were no failures, but there were **two format deviations**.

- `M-DeepSeekPro-Reason` wrapped its JSON in a ```json code fence. The values are correct, so consumers need post-processing that strips the fence.
- `MM-MiMo-Inspect` returned the keys merged as `route set` instead of `route`. The values are correct, but parsing breaks if the schema is trusted as-is.

**One result to watch.** When `Free-Nemotron-Visual` was asked to run `echo TOOL-OK`, it did not execute the tool; it returned `TOOL-OK` as a fabricated response (no tool step in the transcript, `api_calls=1`). When asked for a value that cannot be guessed (the first 12 characters of `md5sum`), it did run the tool and returned the correct value. This means the free route **can skip tool use when the result is predictable from the command**, so the contract for assignments should include a condition that treats not executing the tool as a failure. This is not a problem unique to this route; it is a risk across small models in general, so when receiving child results, it is safer to also check the tool trace.

**Not yet checked:** quality (comparing Quick, Balanced, and Deep on the same task), actual cost (`usage.cost`), latency distribution, multi-step tasks requiring several tool round trips, simultaneous input of two or more images, and variance from repeated runs of each route.

## Usage Log

A probe only shows that a route works. Whether a route actually adds value is judged from usage records. Record one line per task in `docs/validation/usage-log.csv`.

| Column | Value to enter |
|---|---|
| `date` | Format `2026-10-30` |
| `route` | The option name passed to `delegate_task` |
| `model` | The model the child actually used. The `model` value in `%LOCALAPPDATA%\hermes\cache\delegation\live\<delegation_id>\manifest.json` |
| `task_type` | A short category such as extraction, summarization, implementation, debugging, or visual reading |
| `outcome` | `ok` / `partial` / `fail` |
| `escalated_to` | The route it was promoted to, if promoted; otherwise leave empty |
| `tool_evidence` | Whether the child actually ran a tool: `y` / `n` (check the tool steps in the transcript) |
| `cost_usd` | Only when the actual charge has been checked. Leave empty if unknown; do not record estimates |
| `minutes` | Perceived duration. A rough value is fine unless it is a precise measurement |
| `note` | Failure cause, format deviations, whether to use the route again |

Filling in at least the four columns `date`, `route`, `task_type`, and `outcome` makes escalation rates and per-route failure types visible. After about 30 entries, success rates per route and escalation reasons can be tabulated, and the thresholds and default route can be adjusted then.

## Deliverables

1. `docs/validation/live-probes-20261030.json`: raw data
2. A per-route summary table added below this document
3. A separate decision on whether to reflect the passing routes in the assignment examples in `core/policy/routing-policy.md`

## Live Calls on Subscription High-Performance Routes (added 2026-12-09, not run)

The four high-performance routes were moved to subscription plans. After application, run the same three steps as before (response, tool round trip, structured output) once per route in a new session. In addition, check **where usage is being deducted** on each service's usage screen.

| Route | Provider / model | Strength | Additional check |
|---|---|---|---|
| `F-Sol-Standard` | openai-codex / gpt-6.2-sol | medium | On the ChatGPT usage screen, whether the Codex limit decreased |
| `F-Astra-Deep` | openai-codex / gpt-6.2-astra | high | Same as above. Whether it is rejected on Plus |
| `F-Sonnet-Code` | claude-subscription-directsdk-experimental / claude-sonnet-5-5 | medium | On the claude.ai usage screen, whether the plan limit decreased, and whether extra credits were deducted (1M window) |
| `F-Sonnet-Debug` | Same as above | high | Same as above |

If credits are deducted, revert that route immediately (restore the backup config) and record the result here.

### Results (2026-12-09, first live calls right after application)

For each route, a terminal tool was used once and a task asking for a one-line answer was sent. Instead of relying on the child model's self-report, the actual provider and model were confirmed from Hermes `agent.log`.

| Route | Provider / model in log | Result |
|---|---|---|
| `F-Sonnet-Code` | claude-subscription-directsdk-experimental (`process://`) / claude-sonnet-5-5 | Tool round trip passed; 2 API calls; 8.7 s |
| `F-Sol-Standard` | openai-codex (`chatgpt.com/backend-api/codex`) / gpt-6.2-sol | Tool round trip passed; 2 API calls; 10.1 s |
| `F-Astra-Deep` | openai-codex / gpt-6.2-astra | Tool round trip passed; 2 API calls; 5.9 s |
| `F-Sonnet-Debug` | claude-subscription-directsdk-experimental / claude-sonnet-5-5 | Tool round trip passed; 2 API calls; 9.4 s |

Not yet checked: whether the structured-output step passes, and whether usage was deducted from the plan limit (or credits were charged).

## Remaining Live Calls After the 2026-12-09 Revision (not run)

| Route | Provider / model | What to check |
|---|---|---|
| `F-Opus-Deep` | claude-subscription-directsdk-experimental / claude-opus-5-5 | Whether it runs without credits (Pro). If rejected, remove the route from the map and run `hermes routing-kit check` |
| `M-Haiku-Quick` and `M-Haiku-Balanced` | Same plugin / claude-haiku-5-5 | Whether it runs within the plan limit even when sent with the 1M window |
| `M-Terra-*` | openai-codex / gpt-6.1-terra | Tool round trip |
| `L-Luna-Extract` | openai-codex / gpt-6-luna | Tool round trip |
| Fallback switch | `fallback_providers` of the routes above | Whether it switches to another subscription when the limit is exceeded. Hard to create artificially, so check `agent.log` when it actually occurs |
