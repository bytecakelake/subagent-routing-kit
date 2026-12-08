# Routing Policy: mapping task tiers to actually active routes

This table is a proposed mapping from task tiers to the variant names in `core/spec/variant-specs.json`. It is not registration evidence. Routes registered in the current delegation tool and its runtime config take priority, and a user's configured map may hold only some of these routes. Never auto-substitute an old alias with the names below.

| Policy | Task | Preferred proposed routes |
|---|---|---|
| L1 | Narrow extraction / classification / transformation | L-Luna-Extract |
| L2 | Small edit with clear scope and tests | M-Haiku-Quick; M-Terra-Quick |
| M1 | General multi-step research / implementation | M-Haiku-Balanced; M-Terra-Quick; M-Terra-Balanced |
| M2 | Deep logic / code analysis | M-Terra-Deep |
| F1 | Specialist design / code implementation / cross-check | F-Sol-Standard; F-Sonnet-Code |
| F2 | Hard problems / high-risk review | F-Astra-Deep; F-Sonnet-Debug |
| F3 | Highest-difficulty exception | F-Opus-Deep. Pick it deliberately, only when F2 is not enough |
| E0 | Free experiments tolerant of latency/failure | Free-Nemotron-Visual |
| V1 | Visual reading | MM-MiMo-Inspect; if insufficient, MM-Gemini-Inspect. Plan routes also read images |
| V2 | Visual relation / contradiction reasoning | MM-Gemini-Reason |

## Model variant mapping

- Plan routes run on flat-rate subscription plans (`channel` `chatgpt-plan` / `claude-plan` in the specs), not per-token billing. Their cost is plan quota, which resets on the plan's schedule.
- ChatGPT plan: Luna Extract=low; Terra Quick=low / Balanced=medium / Deep=high; Sol Standard=medium; Astra Deep=high.
- Claude plan: Haiku Quick=low / Balanced=medium; Sonnet Code=medium / Debug=high; Opus Deep=high.
- Each plan route may name a fallback route on the other plan, which the runtime uses when a plan hits its limit. A fallback stays inside plan routes and never points at a metered route or at the same plan, because the same plan shares one quota. Fallbacks are runtime configuration only: choose a route by its task fit, not by its fallback.
- Models are pinned to exact model IDs, not to floating "latest" aliases, so capability checks always describe the model that actually runs. A newer model in the same family is adopted by updating the spec after a catalog check, never silently.
- Models that a plan serves only through paid usage credits stay out of plan routes until the plan includes them.
- Metered routes are kept only for what the plans do not cover: MiMo Inspect=none (audio input); Gemini Inspect=low / Reason=high; free VL=none.
- All current proposals use service_tier=normal. Do not confuse a low-latency goal with fast-service support.
- Live calls of reasoning-off routes and new model variants need separate validation. The table does not replace live validation.

## Selection checklist

1. First choose: direct tool / single child / independent parallel / sequential.
2. Pick the tier from task type, change risk, input size, and latency/cost constraints.
3. Match the exact names in the currently registered route list against the actual model, reasoning effort, and speed.
4. If the proposed name is missing or settings differ, stop with activation_required. Continue with the parts the parent can do directly.
5. In frameworks that freeze the route list at session start, re-check in a new session after applying new settings.

Do not copy current model prices or measured speeds into this file. Check original prices, endpoints, and validation records when needed to avoid stale data.
