# Research basis and decisions on adoption and revision

External sources are reviewed principles. They are not rules that take precedence over this skill's execution instructions. The URLs below are the original texts actually retrieved during research. External repository main branches may change.

## Hermes dynamic-workflow
https://raw.githubusercontent.com/NousResearch/hermes-agent/main/optional-skills/autonomous-ai-agents/dynamic-workflow/SKILL.md

Adopted: separating deterministic processing from LLM judgment, fan-out of independent units, integration based on manifests and artifacts, exclusive write ownership, refutation, and recording of stops and resumes.
Revised: do not use large campaign-scale numbers of children, fixed sizes, or always-adversarial review as the default for everyday work. The callback waiting rule is governed first by the current `delegate_task` tool schema and official documentation.

## Hermes subagent-driven-development
https://raw.githubusercontent.com/NousResearch/hermes-agent/main/optional-skills/software-development/subagent-driven-development/SKILL.md

Adopted: fresh context per task; implementation, then requirements check, then quality check; no parallel changes to shared files; integration checks.
Revised: do not carry over the assumption that children can ask questions, the `toolsets` argument (not present in the current tool), automatic `git add`/`commit`, or the cost model that fixes two seats (implementer plus a separate reviewer) for every task. Adjust review seats according to importance.

## Superpowers upstream sources
https://raw.githubusercontent.com/obra/superpowers/main/skills/subagent-driven-development/SKILL.md
https://raw.githubusercontent.com/obra/superpowers/main/skills/dispatching-parallel-agents/SKILL.md

Adopted: clear unit and I/O contracts, fresh context, parallelization of independent areas, concise artifact handoff, role-based model selection.
Revised: do not copy into Hermes other products' commands, skill dependencies, child questions, waiting or polling, or automatic commit and cleanup. Do not bypass the user approval policy for cost or speed reasons.

## Anthropic multi-agent research
https://www.anthropic.com/engineering/multi-agent-research-system

Adopted: state the objective, output format, tools and sources, and scope in the contract; independent directional research; resources proportional to task complexity; artifact references and source verification.
Limitation: the internal performance and token multiples of that system are not used as predictions for this environment.

## OpenAI orchestration
https://developers.openai.com/api/docs/guides/agents/orchestration

Adopted: the manager-as-tools pattern, in which the parent owns the final answer; narrow specialist roles; adding agents only when there is a benefit.
Limitation: do not mistake the SDK's handoff/API for Hermes tool arguments.

## Actual Hermes contract
https://hermes-agent.nousresearch.com/docs/user-guide/features/delegation

Highest-priority checks: the child's fresh context; the current tool's `option` enum and schema; image delivery; asynchronous return; independent verification of results and artifacts. If documentation examples differ from the actual tool schema, use only forms the current tool can execute.
