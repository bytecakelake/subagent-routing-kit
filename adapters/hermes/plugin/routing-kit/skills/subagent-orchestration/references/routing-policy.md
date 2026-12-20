# Routing Policy: mapping task tiers to actually registered routes

Route names are local labels. Each user's configured map decides which routes exist and what they are called, and the names can change whenever the map is rebuilt. This policy therefore never names a route. Classify the task into a policy tier, then pick a registered route whose own description fits that tier. Never auto-substitute an old alias or a remembered name, and never infer a route's model, effort, or billing from its name.

## Reading a route

Each route in the user's map carries a description: what it is for, the cases to `Avoid:`, then `tier=<model tier>; reasoning=<effort>; speed=<service tier>(<latency intent>, measured|unmeasured); billing=<plan quota|metered>`. The kit's map check rejects a description whose fields disagree with the route's actual settings. Choose from those fields. Where a host shows no such description, read the same fields from the host's own model settings. Where the runtime config is readable, confirm that the route's actual model and effort match the description before relying on it. Two routes with similar names can differ in model generation or billing.

Model tiers a description may declare: `Low`, `Mid`, `Frontier`, `Multimodal`, `Free`.

## Policy tiers

| Policy | Task | Route to look for |
|---|---|---|
| L1 | Narrow extraction / classification / transformation | `tier=Low`, extraction or classification use case |
| L2 | Small edit with clear scope and tests | `tier=Mid` with `reasoning=low` |
| M1 | General multi-step research / implementation | `tier=Mid` with `reasoning=low` or `medium` |
| M2 | Deep logic / code analysis | `tier=Mid` with `reasoning=high` |
| F1 | Specialist design / code implementation / cross-check | `tier=Frontier` with `reasoning=medium` |
| F2 | Hard problems / high-risk review | `tier=Frontier` with `reasoning=high` |
| F3 | Highest-difficulty exception | the `tier=Frontier` route whose description marks it as the exception for when F2 is not enough. Pick it deliberately |
| E0 | Free experiments tolerant of latency/failure | `tier=Free` |
| V1 | Visual reading | a route that accepts the input's modality (image, audio); low or no reasoning. Plan routes also read images |
| V2 | Visual relation / contradiction reasoning | `tier=Multimodal` with `reasoning=high` |

When several routes fit a tier, pick by the use and avoid text, then prefer `billing=plan quota` over `billing=metered`. When no registered route fits, say so (`activation_required`) instead of stretching a neighbouring tier.

## Route properties

- Plan routes (`billing=plan quota`) run on flat-rate subscription plans (ChatGPT or Claude plans), not per-token billing. Their cost is plan quota, which resets on the plan's schedule.
- A plan route may fall back to a route on the other plan when its plan hits a limit. A fallback stays inside plan routes and never points at a metered route or at the same plan, because the same plan shares one quota. Fallbacks are runtime configuration only and never appear in descriptions: choose a route by its task fit, not by its fallback.
- Models are pinned to exact model IDs, not to floating "latest" aliases, so capability checks always describe the model that actually runs. A newer model in the same family is adopted by editing the map after a catalog check, never silently.
- Models that a plan serves only through paid usage credits stay out of plan routes until the plan includes them.
- Metered routes are kept only for what the plans do not cover (for example audio or video input, or free experiments).
- Only service_tier=normal has verified support. Do not confuse a low-latency goal with fast-service support.
- Live calls of reasoning-off routes and new model variants need separate validation. The table does not replace live validation.

## Selection checklist

1. First choose: direct tool / single child / independent parallel / sequential.
2. Pick the policy tier from task type, change risk, input size, and latency/cost constraints.
3. Read the descriptions of the currently registered routes and pick one whose tier, reasoning, speed, and billing fit. Do not pick by name.
4. If no registered route fits, or its actual settings differ from its description, stop with activation_required. Continue with the parts the parent can do directly.
5. In frameworks that freeze the route list at session start, re-check in a new session after applying new settings.

Do not copy current model prices or measured speeds into this file. Check original prices, endpoints, and validation records when needed to avoid stale data.
