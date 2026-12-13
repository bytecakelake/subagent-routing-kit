# adapters/claude-code

Second adapter (after Hermes). Converts the agent-neutral `core/eligibility` judge and
`core/policy` delegation policy into a Claude Code plugin. Design record, official-doc citations,
and scope decisions: `docs/claude-codex-adapter-plan.md` (repo root).

```text
adapters/claude-code/
  model-capabilities.json   Source snapshot of native model capabilities (the counterpart of Hermes'
                             core/spec/model-capabilities.json, keyed by Claude model alias/ID; includes collection date and source)
  .claude-plugin/marketplace.json  Local marketplace (root = this directory, source ./plugin/subagent-routing-kit)
  sync_plugin.py             Copies core/eligibility, the snapshot and core/policy into plugin/
  plugin/subagent-routing-kit/
    .claude-plugin/plugin.json
    hooks/hooks.json         {"hooks": {"PreToolUse": ...}} (wrapper required), matcher "Agent|Task"
    guard_hook.py             Hook entry point (stdin JSON -> stdout verdict JSON)
    guard.py                  Pure decision logic (passes only the observable model/effort to the core judge)
    agent_frontmatter.py      Parser for a YAML frontmatter subset; skips unparseable files (stdlib only)
    eligibility_rules.py      Copy of core/eligibility/rules.py (kept in sync by sync_plugin.py)
    capabilities.json         Copy of model-capabilities.json
    skills/subagent-orchestration/SKILL.md
    README.md                 Plugin installation, scope and limitations
```

## Usage

```bash
# Sync the copies (run after editing core/ or model-capabilities.json)
python adapters/claude-code/sync_plugin.py
python adapters/claude-code/sync_plugin.py --check   # only check that the copies match

# Unit tests (must pass with plain python3; the plugin uses the standard library only)
python3 -m unittest tests.test_claude_code_routing_guard
```

For installation and what the hook covers, see `plugin/subagent-routing-kit/README.md`.
