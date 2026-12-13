# OpenRouter Subagents: Model × Variant Rebuild Plan

## Current Stage and Scope

2026-10-30. The v1 plan, which centered on the model list, was retired. This revision centers on model × variant × application conditions. Current stage: static compatibility and config conversion verified; live calls and rollout not yet done. The live config of the default profile was not changed. Other Hermes profiles, conversations, memory, and skills are not reset.

"Pro" in a model name is not an exclusion criterion. The reason to avoid Kimi Pro was its cost-effectiveness relative to the difficulty of the work. Every model is judged by total cost per successful task. A variant is a model_map route, not a separate account or profile.

## Division of Judgment Between Parent and Child

The parent should use a high-capability model that is strong at routing and synthesis. This section only reflects the role design; the parent model configuration itself is not changed.

- Parent-owned: interpreting the goal, decomposing the task, choosing tier and variant, allocating resources, judging contradictions, promotion and stop decisions, approving completion, final answer.
- Child-owned: research, code writing, data processing, tool selection, and self-checking within the contract. Returns evidence, check results, alternatives, uncertainty, and blockers.
- Children escalate to the parent: changes to goal, write scope, risk, or budget; major evidence conflicts; structural failures. The parent does not re-approve every tool call or small implementation decision.
- Even when the parent is high-performance, do not unconditionally assign hard execution to the cheapest model. Choose the executor based on the capability the task requires and the cost per successful task.
- Do not add a high-cost judgment-only child to every task. F1/F2 are called only when specialist work, the benefit of fresh context, or independent review is needed.
- Accepting the parent's result does not replace a separate high-risk independent review. Check the actual artifacts, tests, source text, and the state of external targets.
- Evaluate parent model candidates on the same task for: routing accuracy, tool and JSON schema compliance, instruction following, long-context retention, rejection of incorrect child results, suppression of unnecessary delegation, and total cost. Do not select on a single reasoning score.

Recommended flow: high-performance parent plans and assigns → appropriately priced child executes → concise evidence and artifact handoff → parent accepts or reassigns → independent review scaled to risk → final integration.

## Core Design Corrections

1. **Omission is not a guaranteed default.** The installed `tools/delegate_tool_config.py::_child_reasoning` inherits in this order: path effort → global delegation effort → parent reasoning_config. Therefore, a path that omits reasoning_effort is not labeled as having a safe native default.
2. **Reasoning effort and accelerated service are different.** `low` is a setting that reduces the amount of thinking; it is not the purchase of a fast service. The installed Hermes `hermes_cli/models.py::_fast_mode_route_supported` does not allow fast/ultrafast on the general OpenRouter path. Every execution proposal states `service_tier: normal` explicitly. This removes the parent's inheritance of priority/speed. It does not mean that OpenRouter always pins a specific standard endpoint internally.
3. **Do not clone arbitrary Deep/Quick variants for models that do not publish effort choices.** Qwen Flash, MiMo Flash, and the free Nemotron VL list reasoning in the public model list but have no `supported_efforts`. Keep them as restricted variants with only explicit reasoning-off. Reasoning-on and native default modes stay on hold until separate compatibility verification.[1][6]
4. **`none` means reasoning off, not automatic.** Hermes converts `none` to `reasoning.enabled=false`. Do not use `none` for models that require reasoning. First-response and tool round-trip live calls on the `none` path are still unverified.[6]
5. **The speeds in the tables are targets.** "Low-latency oriented / balanced / accuracy first" describe intended use. They do not mean measured seconds or tokens/s. Short thinking does not guarantee a short completion time.

## Operating Tier Refinement: Separating Model Ranking from Call Policy

This section is a proposed revision to the tier scheme. Existing call-path names, `reasoning_effort`, `service_tier`, and the live config are not changed. Tiers are used as an assignment policy attached to task-specific variants, not as fixed grades of whole models. The role classification below is a recommended operating hypothesis, not a performance measurement result.

| Major category | Sub-tier | Assignment criteria | Example placement of existing variants |
|---|---|---|---|
| Frontier | F1 Specialist work | Complex design, multi-file implementation, and cross-verification that the middle tier cannot handle | Sol-Standard, Sonnet-Code; open-weight (cost-effective): GLM-Standard, DeepSeek-Standard, Qwen-Standard |
| Frontier | F2 Hard problem solving | Problems where the middle tier or specialist work fails, or where failing from the start is costly | Sol-Deep, Sonnet-Debug; open-weight (cost-effective): GLM-Deep, DeepSeek-Deep, Qwen-Deep |
| Frontier | F3 Exceptional dispatch | Highest difficulty, where there is a basis to accept higher cost and latency. Excluded from the default path | Reserve Opus-Deep; Kimi may be assigned to F1/F2 depending on comparison results |
| Middle tier | M1 General execution | Multi-step research, implementation, or analysis with a clear goal and completion criteria | Haiku-Balanced, Terra-Quick/Balanced |
| Middle tier | M2 In-depth execution | Conflicting conditions, cause analysis, logical review of long documents. Last step before frontier | Terra-Deep, DeepSeekPro-Reason |
| Low tier | L1 Extraction and conversion | Narrow tasks with a clear answer format and check criteria | GLM-Extract, Qwen-Lite |
| Low tier | L2 Limited execution | Small fixes with clearly identified change targets and tests, or execution of a fixed procedure | Haiku-Quick, DeepSeekPro-Plain |
| Free tier | E0 Experiment | Evaluation or exploration where latency and failure are acceptable. No automatic promotion to paid | Free-Nemotron-Visual |
| Multimodal | V1 Perception and reading | Reading text, objects, chart values, or screen state | MiMo-Inspect, Gemini-Inspect |
| Multimodal | V2 Visual reasoning | Inferring relationships, contradictions, or causes across several visual materials | Gemini-Reason; Kimi visual variants are assigned after comparison verification |

### Refinement Principles

- F/M/L are execution difficulty and resource-allocation policy, E0 is a free-experiment policy, and V1/V2 are input and task types. These are not entirely the same axis. Tag vision models with a separate cost and difficulty level, and do not treat a free model as the lowest rung of paid performance.
- Do not create a separate call path for every sub-tier from the start. Map sub-tiers onto existing variants. If the model, reasoning, and actual path are the same, do not add a duplicate variant that differs only in name.
- Being L2 alone does not grant write permission, and being F2 alone does not waive verification. Keep write scope, approval, and verification policy separate from the tier.
- Reasoning effort is not the same as the tier number. Decide it by each model's supported set and the needs of the task. Even though DeepSeek Pro's `high` is in M2, that does not guarantee the same thinking volume or quality as `high` on other models.
- Keep speed as a separate attribute. Low-latency, balanced, and latency-tolerant are targets. The API speed option stays at the existing `normal`. Do not add unsupported fast/ultrafast.
- Do not set cost ceilings by tier name alone. Collect the measured cost per successful task, including reasoning, tool round trips, and long-input surcharges, then set limits by input size and task type.

### Promotion and Entry Rules

1. Simple extraction and conversion start at L1, small verifiable fixes at L2, and general multi-step work at M1. Not every task starts at the lowest tier.
2. Failures caused by logical complexity or model limits are promoted M2 → F1/F2. Failures caused by missing context, tool errors, or permission problems are fixed at their cause, not by promoting the model.
3. Design work with large impact and high-risk review may enter F1/F2 directly. F3 is chosen only as an exception, when the expected reduction in rework justifies the additional cost.
4. E0 and V1/V2 are separate branches. Do not automatically promote a free failure to paid. Do not try to fix a visual reading failure by raising the reasoning effort of a text model.
5. When document length, image count, change scope, or completion criteria differ, reselect the variant and sub-tier of the same model.

## Integration With the Subagent Operations Skill

The `subagent-orchestration` skill is registered and loaded in the current default profile. Research and adoption rationale are recorded in `subagent-orchestration-research.md` in the same folder. No external skill was installed without review. This is a procedural skill matched to the current tool contract and cost policy.

- Skill: decide whether delegation is needed → decompose the task and assign write ownership → select tier and variant → confirm the option actually active → task contract → execution → verify the parent's evidence → fix or promote by cause.
- Routing: defines which model, reasoning, and speed route can actually be called. The skill does not activate them on its own.
- Status: skill registration and loading complete. The 17 new model_map entries are not yet applied. The skill prohibits calls to unregistered routes and silent substitution with similar past names.
- Cost policy: simple work uses direct tools; only independent tasks are parallelized; small tasks of the same shape are batched; independent review is concentrated on high-risk work; no automatic switch from free to paid.
- Verification: confirmed the skill structure and the exact route-name links. Using one existing active Luna route, ran eight read-only hypothetical situations; all eight judgments matched the parent's expected judgments. The independent review reported no significant defects. See `orchestration-skill-validation.json`. This is not a live-call verification of the new model options and not a guarantee of real-world performance.

## Execution Candidates: 23 Variants / 13 Models

All variants use the `normal` speed option. There are no paid or cross-model automatic fallbacks. The recommended default is M-Haiku-Balanced (input under 100K). For long input, the parent explicitly selects another route. The assignments below are working hypotheses, not verified performance results.

| Tier | Variant path | Reasoning | Speed target | When to use | Do not use for |
|---|---|---|---|---|---|
| Frontier | `F-Sol-Standard` | medium | Balanced | Hard design and cross-verification of evidence. Insufficient for the middle tier, but max reasoning is not needed | Short summaries, simple extraction |
| Frontier | `F-Sol-Deep` | high | Accuracy first | Conflicting constraints, difficult root-cause analysis, final review where failure is costly | Repeated retries of the same task, time-sensitive simple tasks |
| Frontier | `F-Sonnet-Code` | medium | Balanced | Multi-file implementation, refactoring, code review. Use after a smaller model fails | One-line fixes, bulk document cleanup |
| Frontier | `F-Sonnet-Debug` | high | Accuracy first | Hard-to-reproduce bugs, complex code paths, design-flaw analysis | Narrow mechanical code changes |
| Frontier (open-weight) | `F-GLM-Standard` | high | Balanced | Agentic coding, long-running tool use, multi-file implementation at low unit cost. Reasoning cannot be turned off | Image input, short summaries, work to be handled without reasoning |
| Frontier (open-weight) | `F-GLM-Deep` | max | Accuracy first | Hard debugging and design-flaw analysis where `F-GLM-Standard` is insufficient. Reasoning cannot be turned off | Image input, repeated retries of the same task, narrow mechanical changes |
| Frontier (open-weight) | `F-DeepSeek-Standard` | high | Balanced | Logical review of long documents, multi-file implementation, cross-verification at low unit cost. Text input only | Image input, short summaries, simple extraction |
| Frontier (open-weight) | `F-DeepSeek-Deep` | max | Accuracy first | Hard root-cause analysis and reviews where failure is costly, where `F-DeepSeek-Standard` is insufficient. Text input only | Image input, repeated retries of the same task, time-sensitive simple tasks |
| Frontier (open-weight) | `F-Qwen-Standard` | medium | Balanced | Hard design, cross-verification of evidence, code review (2.4T-parameter open-weight). Reasoning cannot be turned off | Image input, short summaries, simple extraction |
| Frontier (open-weight) | `F-Qwen-Deep` | xhigh | Accuracy first | Conflicting constraints and high-risk independent review where `F-Qwen-Standard` is insufficient. Reasoning cannot be turned off | Image input, repeated retries of the same task, time-sensitive simple tasks |
| Middle tier | `M-Terra-Quick` | low | Low-latency oriented | Code search with clear conditions, general research, small implementation | Unclear architecture, final security review |
| Middle tier | `M-Terra-Balanced` | medium | Balanced | General multi-step implementation, combined analysis of documents and code | Simple classification, final judgment of the highest difficulty |
| Middle tier | `M-Terra-Deep` | high | Accuracy first | Many constraints, failure-cause analysis. The stage just before frontier promotion | Standing default, bulk summarization |
| Middle tier | `M-DeepSeekPro-Plain` | none | Low-latency oriented | Code writing and format conversion with clear requirements. Experiment comparing an advanced model in non-reasoning mode | Complex design, hard problems with reasoning turned off |
| Middle tier | `M-DeepSeekPro-Reason` | high | Accuracy first | Deep code analysis, implementation, and logical review of long documents under cost constraints | Extraction, bulk classification. Do not set medium or low on this model |
| Middle tier | `M-Haiku-Quick` | low | Low-latency oriented | Search summaries, summaries, clear small fixes, input under 100K | Long input of 100K or more, hard reasoning |
| Middle tier | `M-Haiku-Balanced` | medium | Balanced | Default route. General research and small implementation with input under 100K. Choose another route for long input | Unconditional assignment at 100K or more, high-risk final judgment |
| Middle tier | `M-Qwen-Lite` | none | Low-latency oriented | Simple organization of long material, extraction including vision. Reasoning explicitly turned off because its effort choices are not published | Unverified low, medium, or high settings; deep reasoning |
| Low tier | `L-GLM-Extract` | low | Low-latency oriented | Narrow extraction, classification, format conversion, simple changes. Parent checks the result | Arbitrary none or medium settings, important changes without verification |
| Free tier | `Free-Nemotron-Visual` | none | Latency-tolerant | Free image and text extraction experiments. Reasoning explicitly off. No paid fallback | Deadline-sensitive work, personal data, high-risk judgments |
| Multimodal | `MM-MiMo-Inspect` | none | Low-latency oriented | Extraction of simple screen, chart, or image content. Reasoning off because its effort levels are not published | Deep visual reasoning, assuming direct audio or video delivery |
| Multimodal | `MM-Gemini-Inspect` | low | Low-latency oriented | Analysis of complex charts, documents, or screens that the low-cost visual model missed | Bulk simple OCR, complex diagrams requiring advanced reasoning |
| Multimodal | `MM-Gemini-Reason` | high | Accuracy first | Reasoning about relationships among multiple charts or images, and checking visual contradictions | Simple image descriptions, long analysis without a cost limit |

## Model IDs, Prices, and Supported Reasoning Levels

Prices are USD per 1 million tokens, input and output, based on the public model list for non-cached standard use. Provider-specific unit prices, discounts, and long-context surcharges are separate. Variants of the same model have the same base price, but their total cost differs because of the reasoning tokens consumed and the number of tool round trips. Reasoning tokens are billed as output.[1][6]

| Model ID | Input / output | Published levels | Policy |
|---|---:|---|---|
| `openai/gpt-6.1-sol` | $2 / $10 | max/xhigh/high/medium/low | Reasoning required |
| `anthropic/claude-sonnet-5.5` | $2 / $10 | max/xhigh/high/medium/low | Reasoning required |
| `openai/gpt-6.1-terra` | $1 / $5 | max/xhigh/high/medium/low/none | Reasoning can be turned off (before live-call verification) |
| `deepseek/deepseek-v4-pro` | $0.816234 / $1.63247 | xhigh/high/none | Reasoning can be turned off (before live-call verification) |
| `anthropic/claude-haiku-5.5` | $0.1 / $0.5 | max/xhigh/high/medium/low/none | Reasoning can be turned off (before live-call verification) |
| `qwen/qwen3.8-flash` | $0.15 / $0.47 | Selectable levels not published | Reasoning can be turned off (before live-call verification) |
| `z-ai/glm-5.3-flash` | $0.0497 / $0.0701 | max/high/low | Reasoning required |
| `nvidia/nemotron-3.5-super-vl:free` | $0 / $0 | Selectable levels not published | Reasoning can be turned off (before live-call verification) |
| `xiaomi/mimo-v2.6-flash` | $0.14 / $0.28 | Selectable levels not published | Reasoning can be turned off (before live-call verification) |
| `google/gemini-4-argon` | $2 / $10 | high/medium/low | Reasoning required |

Haiku is surcharged to $0.50 / $2.50 for input of 100K or more. Sol and Terra have surcharges based on 272K input, so do not confuse long context with cheap document processing. GLM Flash and DeepSeek Pro in particular require checking the price variation across providers.[1]

Haiku and Sonnet have a branch in the installed OpenRouter adapter that passes the strength as a top-level `verbosity` instead of `reasoning.effort`. We do not claim to have verified this by sending Hermes config keys as-is in a hand-built API body.

## Kimi Pro and Other Reserve Variants

| Variant | Model | Reasoning | Speed | Conditions of use / reason for hold |
|---|---|---|---|---|
| Reserve-Kimi-Visual | moonshotai/kimi-k3.1-pro | high | normal | When checking whether rework is reduced compared with Sol/Sonnet on long combined visual and code tasks. Input $2 / output $10 |
| Reserve-Kimi-Quick | moonshotai/kimi-k3.1-pro | low | normal | When comparing whether the benefit holds with a reduced thinking volume on the expensive model. Do not use as the default for low-cost work |
| Reserve-Opus-Deep | anthropic/claude-opus-5.5 | high | normal | Only for the hardest work where failure is costly. Input $4 / output $20 |
| Reserve-DeepSeekFlash-Low/High | deepseek/deepseek-v4.1-flash-1017 | low / high | normal | Low-cost comparison group for tool work. Medium is not in the published effort list; do not invent an intermediate value |
| Hold-MiMoPro-Native | xiaomi/mimo-v2.6-pro | Native mode isolation unverified | normal | Not excluded because of the name "Pro." Requires prior verification of effort levels, inheritance blocking, and the default reasoning mode |
| Hold-Flint-Native | recursive/flint-v1.0:free | Reasoning required, effort levels not published | normal | Cannot be turned off with `none`, and omitting the setting inherits; held until the native-default isolation path is verified |
| Hold-Qwen-Deep / MiMo-Deep / Omni-Deep | Each Flash model | Unverified | normal | Reasoning support and low/medium/high selection support are separate. Do not register fake variants |

Kimi's standard endpoint is $2 / $10, and its separate highspeed endpoint is $4 / $20. However, the fact that OpenRouter has a highspeed endpoint and whether Hermes model_map can use `service_tier: fast` are separate questions. No Highspeed variant is registered in this proposal.[8]

DeepSeek V4 Pro is about $0.816 / $1.632 on the standard list. After confirming tool support at the exact-ID endpoint, it was added as a middle-tier reasoning candidate without excluding Pro. Do not assume equal performance because the price is low.[1][9]

## Speed Option Policy

- `service_tier: normal`: a setting that blocks inheritance and is permitted in the current installation. The common value for this proposal.
- `service_tier: fast/ultrafast`: prohibited on OpenRouter paths because they do not match the current Hermes gate. Do not carry over options that other providers may support.
- OpenRouter `provider.sort=latency/throughput` and endpoint-only settings are separate routing controls. They are also unrelated to low reasoning. Routing prefers speed but does not guarantee an SLA.[7]
- The current advanced-delegation model_map `ROUTE_FIELDS` do not include `extra_body`, `provider_preferences`, or `request_overrides`. Arbitrary `provider.sort` JSON placed there would not be passed through, so no fake fields are added to the config file. Actual speed-based endpoint variants require a supported provider path or a designed and verified plugin extension. This time, the core and plugins were not modified.
- Measure separately: time to first token (TTFT), visible output tokens/s, total completion time, tool round-trip count, and retries. The public endpoint responses this time contained no comparable latency or throughput figures, so no arbitrary seconds or speed multipliers are used.

## Task Selection and Promotion Rules

1. Simple extraction and conversion → L-GLM-Extract. If the failure is a context or reasoning problem, promote to Haiku or Terra.
2. Short general tasks → M-Haiku-Quick or Balanced. At 100K or more, branch to Qwen-Lite (simple) or DeepSeekPro-Reason / Terra (reasoning).
3. General implementation → Terra-Quick / Balanced. When conflict resolution or cause analysis is added, move up one step to Deep on the same model.
4. Cost-sensitive deep code work → compare DeepSeekPro-Reason and Terra-Deep. If it fails, do not repeat and consume more; promote to Sonnet-Debug or Sol-Deep.
5. Visual extraction → MiMo-Inspect or free Nemotron. Complex visual relationships → Gemini-Inspect / Reason. Hermes direct media delivery allows up to 8 images; audio and video require separate preprocessing or a tool path.[3]
6. Adopt an expensive model only when it reduces the repeated-failure cost of a cheap model. Kimi is not excluded because of the Pro name, but it is not a standing default before this improvement is measured.
7. Do not automatically switch free failures to paid. Do not rely on the free tier for deadlines, because of free-tier request limits.[2]

## Verification Results and Remaining Acceptance Conditions

- 17 offline checks passed: model, effort, required reasoning, speed, defaults, and field allowlist; conversion of the installed `none` and `normal` settings; reproduction of the inheritance function. See `variant-validation.json`.
- Negative cases verified: Kimi `medium`, DeepSeek Pro `medium`, GLM Flash `medium`/`none`, arbitrary `high`/`medium` for Qwen and MiMo, OpenRouter `fast`/`ultrafast`, fake `extra_body` in model_map, and omitted effort. All are rejected by the proposal validator.
- Rejection of negative cases is the behavior of the offline validator. It is not the result of sending invalid paid requests to a live endpoint. A provider may accept an option and still ignore it in practice, so live calls are the final verification.
- Live config: unchanged. The Docker environment has no host `hermes` CLI, so no operational application or new route call was performed.
- Before application, run each route through: short response → forced tool call → reflect the tool result → structured output → for the vision route, image reading. For each successful response, record the provider, model, actual wire options, cost, reasoning tokens, time, and retries.
- Compare Quick, Balanced, and Deep of the same model on the same task, to check whether the strength difference shows up in actual consumption and quality. Also confirm that `none` is sent as `enabled=false` and that no `fast` or `speed` keys remain in the request.
- Option changes take effect in a new session. Read the config back and confirm the option enum. Do not force a change to tool schemas mid-conversation.[3]

## Artifacts and Scope of Application

- `model-map-proposal.json`: replaces the previous proposal. Contains only executable candidate routes. Default is M-Haiku-Balanced. All use `normal`, explicit effort, and no automatic fallback.
- `variant-specs.json`: for each model's variants, the role, prohibited conditions, target speed, wire conversion, and price. Distinct from the actual config JSON.
- `adapters/hermes/validation/installed-probes.json`: results of checking the installed Hermes conversion and parser functions (not reasoning calls). The earlier offline rule checks were replaced by unit tests under `tests/` (the old `variant-validation.json` is in git history). Do not confuse with live-call results.
- `openrouter-models-variants.json`: raw source of the latest public model list.
- `variant-extra-endpoints.json`: exact-ID endpoint responses for Kimi Pro, DeepSeek Pro, Gemini Argon, and MiMo Pro.
- The previous v1 document and proposal are kept in a backup folder of the authoring environment and are not in this repository. The current proposal is generated from the source `core/spec/variant-specs.json` by `adapters/hermes/export_model_map.py`. The previous generator `build_variants.py` has been removed.

## Achieved So Far → Next Steps

Revised model-name-based recommendations into a task-specific variant scheme. Found option inheritance and speed constraints. Completed offline verification. → After confirming the live-call budget and scope, apply to operations only the routes that pass endpoint and tool round-trip verification.

## Sources

[1] https://openrouter.ai/api/v1/models
[2] https://openrouter.ai/docs/api_reference/limits
[3] https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation
[6] https://openrouter.ai/docs/guides/best-practices/reasoning-tokens
[7] https://openrouter.ai/docs/guides/routing/provider-selection
[8] https://openrouter.ai/api/v1/models/moonshotai/kimi-k3.1-pro/endpoints
[9] https://openrouter.ai/api/v1/models/deepseek/deepseek-v4-pro/endpoints

## Review of Routing and Filtering Using a Dedicated Decision Model (Jev, etc.)

- Detailed design: `hybrid-routing-design.md` (research and design stage; no live calls, no operational changes).
- Conclusion: rule code first confirms eligibility and prohibition conditions. The decision model recommends task type, difficulty, and risk as probabilities. Low-confidence, high-risk, and conflicting cases are decided by the high-performance parent.
- Connection method: a host-side plugin tool is the realistic option. The installed `model_map` passes only `provider`, `model`, `base_url`, `api_key`, `api_mode`, `reasoning_effort`, `service_tier` (plus `fallback_providers`), so Jev Router's `cost_tier` and model list cannot be used on the subagent path.
- Accuracy and cost savings are unmeasured. Calibrate thresholds after comparing against parent judgments in shadow mode.
