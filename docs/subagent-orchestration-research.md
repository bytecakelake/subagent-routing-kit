# Research on subagent-utilization skills and routing integration

## Current status

The user-local skill `subagent-orchestration` is registered in the default profile and loaded with `skill_view`. It was not installed from external skills as-is. After reviewing their content, it was written as a procedural skill fitted to the current Hermes contract and the cost-focused tiers. Other profiles were not changed. The skill is guidance; it is not an automatic router, a spending hard cap, or a security enforcement feature.

The 17 new variants in model routing are still not applied. The skill distinguishes proposed routes in the document from the current tool enum, and it prevents calls to unregistered routes and silent substitution with similarly named existing routes. Read-only behavior verification using the existing routes of the current tool is separate from the verification of the 17 new routes (reasoning, speed, and live calls).

## Skills and official sources surveyed

| Source | Know-how adopted | Parts not carried over |
|---|---|---|
| Hermes dynamic-workflow | Separation of deterministic processing and LLM judgment; manifests and artifacts; async receipt; refutation; write ownership | Campaign-scale sizing not applied to everyday work by default |
| Hermes subagent-driven-development | Fresh context per task; requirements check, then quality check; integration verification | Arguments not in the current tool; assumption that children can ask questions; automatic commit; mandatory two separate reviewers for every task |
| Superpowers subagent-driven-development | Task contracts; role-appropriate model selection; file handoff; limits on repeated failures | Other products' tools, commands, waiting methods, and automatic cleanup |
| Superpowers dispatching-parallel-agents | Parallelize only independent scopes; clear goal, scope, and result; check for conflicts | Parallel implementation that ignores shared state |
| Anthropic multi-agent research | State objective, output, sources, and boundaries; effort proportional to difficulty; parent integration | Other systems' performance and token multiples used as expected results in this environment |
| OpenAI orchestration | Manager-as-tools; parent holds final responsibility; add specialist agents only when needed | Treating the SDK's handoff as a Hermes tool argument |

The actual bodies of the two Hermes skills were checked.[14][15] The original upstream skills were also compared.[12][13] Anthropic emphasizes explicit task contracts and resource allocation proportional to difficulty. OpenAI distinguishes adding specialist agents only when they provide a benefit from the pattern in which the parent owns the final answer.[10][11]

## Connection to this routing

```text
User goal
  → Is a direct tool sufficient?
  → Analysis of independent tasks, dependencies, and write ownership
  → Assignment to L1/L2/M1/M2/F1/F2/F3 or E0/V1/V2
  → Check the actually active option + model, reasoning, and speed compatibility
  → Task contract with goal, boundaries, checks, and stop conditions
  → Execution and asynchronous receipt
  → Parent verifies actual evidence + independent review if needed
  → Fix or promote per cause, or complete integration
```

- Mismatch between the proposed route and the actually active route → `activation_required`. No hidden substitution.
- Omitted reasoning, unsupported intensity, or unsupported speed → treat as a parameter problem. Do not hide it by promoting to an expensive model.
- Missing input → complete the brief. Do not mistake it for a model failure.
- Model judgment limitation → choose a valid deeper variant or a higher tier, with evidence attached.
- Free-quota failure → no automatic switch to paid.
- Simple result → the parent's mechanical checks and sample review. Risky change → strengthen independent review.

Align with the current Hermes tool schema, fresh child context, asynchronous return, and the result-confirmation contract.[3]

## Files registered

- `SKILL.md`: when to delegate, decomposition, active-route check, task contract, execution, verification, promotion by cause, resume records.
- `references/routing-policy.md`: the 17 new variants and the detailed tier mapping. States that they are not active.
- `templates/task-contract.md`: goal, preconditions, write scope, evidence, stop conditions, output contract.
- `references/research-basis.md`: original sources and adoption and revision decisions.
- Linked the new operational skill from the relevant guidance in the existing `hermes-agent` skill.

Confirmed that the skill loads in the current session. Automatic selection in future sessions depends on the skill description and discovery feature. No hook was installed to force execution on every turn.

## Verification

- Structure check: frontmatter description length, existence of referenced files, and exact path-name mapping of the 17 new variants.
- Behavior check: an independent reviewer reads the skill and judges the eight hypothetical situations in `orchestration-skill-cases.json`.
- A separate independent reviewer checks the same skill for ambiguous rules, dangerous over-delegation, and possible option mistakes. To save cost, this review is bundled into the same single child as the behavior check.
- These checks use actual read-only child calls. They do not perform new routing, actual external changes, or actual deployment.
- Status: skill registration, loading, and structure verification complete. The independent behavior check through the existing active Luna route was also completed.
- Result: all eight hypothetical situations matched the parent's expected judgments. The eight `case_id` values were verified programmatically for duplicates and omissions. The independent reviewer reported no significant defects.
- Confirmed items: direct tool selection; parallelization of independent reads; serialization of shared writes; blocking of inactive routes; rejection of unsupported options; prohibition of free-to-paid bypass; independent review of high-risk work; approval required for destructive or external changes.
- Actual review call: `Middle-Agent-GPT-6-Luna` / `openai/gpt-6-luna`, reported 3 API calls and 18.34 seconds elapsed. This is not a result of running the 17 new routes.
- Evidence file: `orchestration-skill-validation.json`. This is a small hypothetical-situation check. It does not prove a practical success rate or savings. A reviewer finding no defects is not a guarantee that none exist.

## Current achievement → next step

Surveyed external skills; registered an operational skill fitted to the current environment; linked the tiers and the 17 variants → after reflecting the behavior-check and independent-review results, perform a separate live-call and activation verification of the new routing.

## Sources

[3] https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation
[10] https://www.anthropic.com/engineering/multi-agent-research-system
[11] https://developers.openai.com/api/docs/guides/agents/orchestration
[12] https://raw.githubusercontent.com/obra/superpowers/main/skills/subagent-driven-development/SKILL.md
[13] https://raw.githubusercontent.com/obra/superpowers/main/skills/dispatching-parallel-agents/SKILL.md
[14] https://raw.githubusercontent.com/NousResearch/hermes-agent/main/optional-skills/autonomous-ai-agents/dynamic-workflow/SKILL.md
[15] https://raw.githubusercontent.com/NousResearch/hermes-agent/main/optional-skills/software-development/subagent-driven-development/SKILL.md
