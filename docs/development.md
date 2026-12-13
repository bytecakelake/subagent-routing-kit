# Development guide

What you need to modify the repository directly or run its scripts. Ordinary users only need the plugin installation in the root `README.md`.

## Layout

```text
core/                         agent-neutral (dependent terms prohibited, checked automatically)
  spec/                       variant specs, tier taxonomy, cost data, output contract schema (output-contract.schema.json)
  policy/                     operating policy, routing policy, task contract template
  catalog/                    OpenRouter endpoint lookup, per-channel model capability collection, latest-model check
  eligibility/                hard-rule checker (route eligibility, write-scope conflicts)
  contract/                   validator for child reports (JSON) (pydantic, strict). Canonical contract: spec/output-contract.schema.json
  selection.py                route selection by the user's subscriptions, plans, and exclusion list
  jsonio.py                   JSON read/write wrapper (orjson). Differences from the standard json module are managed in one place
  cliutil.py                  shared CLI code: typer app creation, pydantic argument validation (errors exit with code 2)
adapters/
  hermes/                     Hermes skill, model_map export/apply/check, routing-guard plugin, sync
  claude-code/                Claude Code plugin (Agent/Task PreToolUse hook + policy skill), native model capability snapshot
  codex/                      Codex plugin (local marketplace, spawn_agent PreToolUse hook), capability snapshot collection, sync
bench/                        library candidate measurement harness
docs/                         design, research basis, verification records
tests/                        unit tests (unittest)
tools/                        repository check scripts
```

## Environment

Verified with Python 3.13 and 3.14. Running requires `requirements.txt` (`orjson`, `httpx`, `pydantic`, `typer`); tests require `requirements-dev.txt`. All command-line scripts are built with typer. Value checks (mutual exclusion, dependencies, ranges, file existence) are handled by pydantic models in `core/cliutil.py`. The checker (`core/eligibility`) and the guard hook that runs inside Hermes use only the standard library.

When running the scripts directly on Windows alongside Hermes, create a virtual environment **outside the repository** using Hermes's default Python. Do not `pip install` directly into the Hermes runtime environment. (Dependency preparation during plugin installation is managed by Hermes, so that is fine.)

```powershell
$hpy = (Get-ChildItem "$env:LOCALAPPDATA\hermes\tools\python-3.14.9*\python.exe").FullName
& $hpy -m venv "$env:LOCALAPPDATA\rk-venv"
$py = "$env:LOCALAPPDATA\rk-venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
```

## Scripts

```bash
# Look up model endpoints (price, supported parameters). No API key required
python core/catalog/inspect_endpoints.py --from-specs core/spec/variant-specs.json --out endpoints.json
# To specify models directly, repeat the option (space-separated `--ids a b` is not supported)
python core/catalog/inspect_endpoints.py --ids openai/gpt-6-luna --ids nvidia/nemotron-3.5-super-vl:free --out endpoints.json

# Re-collect model capabilities. Per-channel sources: OpenRouter public API, Codex public catalog (models.json),
# and Claude from core/spec/claude-plan-capabilities.json (a file transcribed by hand from documentation). After collection, confirm agreement with the spec through tests
python core/catalog/build_capabilities.py --specs core/spec/variant-specs.json --out core/spec/model-capabilities.json

# Check whether a newer version of a pinned model has appeared or a pinned model has disappeared (exit code 1 = update needed)
python core/catalog/check_latest.py --chatgpt-plan plus

# Hermes: create a user proposal / create a default proposal from the spec / check whether it is current / check whether the installed Hermes reads the proposal as intended
python adapters/hermes/configure_model_map.py --chatgpt-plan plus --claude-plan pro --data-dir DIR
python adapters/hermes/export_model_map.py
python adapters/hermes/export_model_map.py --check
python adapters/hermes/validate_installed.py --hermes-home <HERMES_HOME path>

# model_map apply: validate only / print the config.yaml block to be inserted / back up and apply for real
python adapters/hermes/apply_model_map.py
python adapters/hermes/apply_model_map.py --print-yaml
python adapters/hermes/apply_model_map.py --apply

# Sync the Hermes skill copy and the routing-guard plugin's checker, capability, and _kit copies with core / check consistency only
python adapters/hermes/sync_skill.py
python adapters/hermes/sync_skill.py --check
python adapters/hermes/sync_plugin.py
python adapters/hermes/sync_plugin.py --check
```

`apply_model_map.py` validates the proposal file, backs up `config.yaml`, runs `hermes config set` twice (route list and default backend), and rereads the configuration to confirm. Nothing changes without `--apply`. Settings are per profile, so attach `-p <profile>` for other profiles. Backup location and rollback are described in `adapters/hermes/plugin/routing-guard/README.md`.

## Checks

```bash
python -m unittest discover -s tests -t .      # unit tests (pytest not required). If jsonschema is installed, also checks that the contract validator agrees with the schema
python -m pyflakes core adapters tools tests bench
python tools/check_core_neutral.py             # checks that core/ has no agent-specific dependent terms
```

The plugin path (guard hook) must work without external packages, so it must also pass under standard Python: `python3 -m unittest tests.test_eligibility_rules tests.test_routing_guard tests.test_routing_guard_plugin`.

## Hard-rule checker API

`core/eligibility` decides in code whether a route is eligible. It cannot be bypassed by parent judgment or decision-model recommendations.

| Rule | Rejection condition |
|---|---|
| Registration | Not in the registered route list the adapter provided |
| Reasoning intensity | Not specified; not in the model's published list; intensity specified for a model whose list is private; `none` for a model that requires reasoning or does not support it |
| Speed | Not specified; outside the verified step (`normal`) |
| Free → paid | The fallback of a free route is paid or unknown |
| Input | Required modality or tool not supported; context exceeded; long-context surcharge band (passes if explicitly allowed) |

If the input length is unknown, the checker warns instead of rejecting. The risk signal (`high_risk`) only **adds** an independent-review flag and does not resolve any rule. Tasks that need approval are `needs_approval` even when candidates exist. This module's job ends at filtering candidates. Choosing among the remaining candidates and handling ambiguous cases is the parent's job.

```python
from core.eligibility import Task, evaluate, load_capabilities, routes_from_specs
caps = load_capabilities("core/spec/model-capabilities.json")
routes = routes_from_specs("core/spec/variant-specs.json")
d = evaluate(Task("t1", input_tokens=150_000), routes, caps, registered=[r.name for r in routes])
d.status, d.eligible, d.rejected   # status, eligible routes, rejection reason per route
```

Tasks whose write scopes overlap are split into stages with `plan_write_stages`. A task that writes the whole repository (`.`) is treated as conflicting with every other write task.

## Documentation update rules

When you add a new directory or contract, update the "Layout" section of this document and `architecture.md` together. When implementation or verification status changes, update `status.md`. The root `README.md` is the user-facing entry document (in English), so change it only when installation steps, supported environments, or features change.
