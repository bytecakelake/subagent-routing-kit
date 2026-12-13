# Hybrid routing design: rule code + dedicated decision model + high-capability parent

## Status

Investigation and design stage as of 2026-10-30. Operational settings, the parent model, and the 17 model_map routes were
not changed. The Jev API was not called (the OpenRouter key cannot be read from Docker, and paid calls were not approved).
The accuracy and savings figures below are **hypotheses to verify**, not verified numbers.

## Conclusion

A dedicated decision model is suited to **routing recommendation and pre-filtering**. However, safety and eligibility
conditions are fixed in code and not left to the neural network. Ambiguous or risky cases are decided by the high-capability parent.

```text
Request/task
  ① Rule code: fix eligibility and prohibition conditions (modality, input length, write scope, approval, active option, option compatibility, no free→paid)
  ② Decision model (Jev, etc.): classify task type, difficulty, risk, and need for review as probabilities → recommended tier/variant
  ③ Gate: high confidence and low risk → accept recommendation / low confidence, high risk, or conflict → parent decides
  ④ High-capability parent: final assignment, promotion, or stop
  ⑤ After execution, record results and cost → recalibrate thresholds
```

## Approaches surveyed

| Approach | What it does | Judgment for this setup |
|---|---|---|
| Jev Decisions API | Takes state + question and returns typed answers in Choice/Noul/Score format with probabilities. No text or reasoning explanation | **Suited to classification, risk judgment, and verification gates**. First-choice candidate as routing recommender[17][20][21] |
| Jev Router (`typesafe/jev-router`) | Selects a model and reasoning effort per request, and that model generates the response. Supports cost_tier and model include/exclude preferences | **An automatic selector, not a replacement for the explicit variant scheme**. Experimental candidate[16] |
| RouteLLM | Routes between two models, strong and weak. BERT, matrix factorization, etc. Threshold calibration | Structure does not fit selecting among 17 variants and reasoning options. Only the idea of calibrating cost thresholds is referenced[18] |
| vLLM Semantic Router | Signal extraction → policy → candidate selection → model pool. Eligibility conditions come first, optimization is applied later | Structural principle matches this design. Too heavy for the current stage because it is self-hosted infrastructure[19][23] |

## What a dedicated decision model is and is not suited for

| Suited for | Not suited for |
|---|---|
| Task type classification (extraction, small edits, multi-step implementation, visual reading, etc.) | Final decision on permission, approval, deletion, or deployment |
| Difficulty and precision scoring | Option compatibility checks (reasoning/speed values the model supports) |
| Risk signal detection (destructive changes, external impact, security boundaries) | Deterministic conditions such as input length or modality |
| Judging need for independent review, parallelizability, ambiguity | Complex conflict judgment and final escalation decisions |
| Quick first-pass check of whether child results meet requirements | Proof of facts, security, or test passing |

Jev does not return text, reasoning, or explanations. If an explanation is needed, a separate chat model or the parent must write the rationale.[17]

## Proposed question set (v0, unverified)

One request can carry independent questions together, and the questions cannot see each other's answers.[20]

| Question | Format | Purpose |
|---|---|---|
| task_policy | Choice | Recommendation among L1/L2/M1/M2/F1/F2/V1/V2. F3 and E0 are not selected by the classifier and are entered only by rule or user instruction |
| reasoning_need | Score | Low/medium/high → reference for choosing the reasoning effort of the candidate variant |
| high_risk | Noul | Destructive, external impact, security, or concurrency possibility. **Can only raise risk; approval cannot be waived** |
| needs_independent_review | Noul | Recommends adding independent review |
| parallelizable | Noul | Possibility of splitting into independent scopes |
| ambiguous_requirements | Noul | If high, the parent supplements the contract before sending to a child |
| visual_task | Noul | Candidate for the image reading/visual reasoning path |

Question wording and criteria are defined in `criteria`, not in the input state, following the TypeSafe approach. The names are
provisional labels for this design.[22]

## Hard rules fixed in code

These are applied before classification results and are not bypassed by neural network probabilities.

1. A path not in the current `delegate_task` option enum cannot be selected.
2. Values outside a model's supported reasoning set, `none` for a model that requires reasoning, and unsupported speed options are prohibited.
3. Assuming direct delivery of audio or video rather than images is prohibited.
4. Input-length-based constraints apply (Haiku 100K or more, large-context surcharge, context overflow).
5. Automatic free→paid switching is prohibited, and externally visible changes requiring approval are prohibited.
6. On write-ownership conflicts, serialize.
7. On classification failure or low confidence, do not fall through to an arbitrary cheap path. Hand off to the parent.

This is the same order that vLLM Semantic Router emphasizes: eligibility conditions first classify a path as fit or unfit, and cost and latency optimization comes after.[23]

## Asymmetric safety policy

- If `high_risk` comes out high, independent review and approval requirements can be **added**.
- If `high_risk` comes out low, hard rules and user approval requirements **cannot be removed**.
- A lower-tier recommendation is accepted only when it does not conflict with hard rules, confidence is high, and the risk question is low.
- A higher-tier recommendation raises cost, so the parent confirms the need.
- The confidence indicator is not a guarantee that task execution is safe; it is the concentration of the answer distribution. Thresholds are set by the cost of error.[20][24]

## Confidence handling (initial design, calibration required)

The TypeSafe documentation says to start with conservative thresholds, tune them on your own data, and raise thresholds as risk grows. It suggests yes 0.7 / no 0.3 as a starting point for Noul.[24] These values are only a starting point and are not validated values for this project.

| Area | Handling |
|---|---|
| Recommended tier conflicts with a hard rule | Discard immediately, hand off to parent |
| Low-risk extraction/transformation + high confidence | Candidate for accepting the recommendation |
| General implementation | Refer to the recommendation but parent confirms |
| High risk or high ambiguity | Parent supplements the contract or decides directly |
| Response failure/timeout/abnormal format | Replace with parent judgment. Do not turn a classifier error into a task failure |

## Cost and latency (estimated from public pricing, not measured)

Jev 1.14 is shown on the OpenRouter model page at $0.042/M input, $0 output, and a 262K context. The same page reports a P50
latency of about 0.11 seconds.[25] A decision with 2,000 input tokens costs about $0.000084, and 1,000 decisions cost about $0.084.
This is a price-table calculation, not a measurement. The actual `usage.cost` and latency must be measured on our question set.
Putting long state or adding questions increases input tokens and therefore cost. Latency and accuracy on long inputs or images
were not confirmed in this investigation, so they must be measured directly.

The benefit of reducing parent calls only arises when classification is accurate and the share of cases the parent can
trust the recommendation and pass along is large enough. If the parent re-judges every case, only cost is added.

## Adoption stages

1. **Shadow mode:** Jev only records recommendations, and the parent makes the actual routing decision. Collect a minimum sample
   and compare against parent judgment, actual success, rework, and cost.
2. **Calibration:** Set thresholds starting with the direction where misclassification cost is highest. Pin the model version
   (e.g. `typesafe/jev-1.14`) and do not use the `latest` alias until thresholds are recalibrated. Example IDs in the docs mix 1.13
   and 1.14, so confirm the current ID on the model page before calling.[17][20][22]
3. **Partial delegation:** Accept only low-risk L1/L2 recommendations without parent confirmation. Risk and ambiguity questions are for escalation only.
4. **Re-evaluation:** Review escalation rate, parent handoff rate, failure rate after downward routing, total cost, latency, and misclassified cases.
   If performance is insufficient, revise the questions and criteria or stop using it.

Pass criteria should be agreed with the user before implementation. At minimum, there must be zero missed high-risk cases on
high-risk ground-truth labels, and after accepting the low-cost path, the escalation rate must not be worse than the parent-only
judgment baseline. Specific numbers will be set after reviewing the sample.

## Jev Router evaluation

Jev Router selects a model and reasoning effort per request. The cost tier (`cost_tier`: low/medium/high) is a routing preference,
not a fixed model or price cap. `models`/`allowed_models` are preference lists that are ignored if there are no routable candidates;
only `excluded_models` is a strong exclusion. The reasoning effort (`reasoning.effort`) is a hint, and there is no guarantee that
it is passed to the final model unchanged. The response metadata includes the selected model and estimated cost per candidate, but
the estimated cost is not the actual billed amount. It is available only in the global data region and allowed workspaces, cannot be
combined with other router models, and returns 503 if the router is unavailable.[16] The actual billing method and automatic
fallback behavior were not confirmed in the documentation, so they must be verified directly before adoption.

Therefore it is not suitable as the default path for the 17 variants, where exact model, reasoning option, and speed compatibility
must be controlled. The only safe uses to consider are:

- Compare actual cost and quality on a separate `Auto-Experiment` path
- Experiments comparing candidates restricted by an allowed-model/excluded-model list
- Comparing against the parent's recommendation using routing metadata

The currently installed `model_map` passes only `provider/model/base_url/api_key/api_mode/reasoning_effort/service_tier/fallback_providers`
to the route. The delivery path for the `plugins` field was not confirmed. Therefore, we do not assume that `cost_tier` or the model
include/exclude lists can be used on the subagent path. What is possible is a default-policy experiment that specifies only model IDs,
and even this requires live-call verification.

## Connection methods and blockers

| Method | Judgment |
|---|---|
| Docker script calls the Decisions API directly | Not possible: the current Docker cannot read the OpenRouter key. Passing the key into the container conflicts with the existing isolation policy |
| Host-side Hermes plugin tool `route_advice` | Most natural. Keys stay on the host, and the question set, model pinning, logging, and failure handling are fixed in code. However, requires new plugin development and approval |
| Register Jev Router as a model_map path | Requires config change approval and live-call verification. Experimental use only, because of the limitations above |
| Self-host a dedicated model directly | Too heavy for this scale |

## Privacy and operational notes

- If the classification request includes a task description or part of a file, it becomes an external model call. Do not send secrets,
  tokens, personal information, or full original creative text. Send only summaries, metadata, length, and scope.
- Check the model's data retention and training policies on the OpenRouter model page and in privacy settings before the call. OpenRouter
  has a per-request ZDR restriction (`zdr`) feature, but this investigation did not confirm whether it applies equally to the Decisions API
  and Jev Router.
- Introducing a classifier does not remove the parent's responsibility to verify the basis of child results.
- Logs for training and calibration store only the minimum necessary fields (task_id, question, probability, parent decision, result, cost),
  not the original task text.

## Achieved so far → next steps

Investigated external routing approaches, defined role boundaries, designed the question set and safety rules → after approval of host-side
plugin development and the scope of paid shadow testing, compare Jev recommendations with parent judgment on a small labeled dataset.
