# Development guide

What you need to modify the repository directly or run its scripts. Ordinary users only need the plugin installation in the root `README.md`.

## Layout

```text
core/                         agent-neutral (dependent terms prohibited, checked automatically)
  spec/                       model capability snapshot, Claude plan capability file, cost data, output contract schema (output-contract.schema.json)
  policy/                     operating policy, routing policy, task contract template
  catalog/                    OpenRouter endpoint lookup, per-channel capability collection, model listing, latest-model check
  eligibility/                hard-rule checker (route eligibility, write-scope conflicts)
  contract/                   validator for child reports (JSON) (pydantic, strict). Canonical contract: spec/output-contract.schema.json
  routes.py                   map checks over neutral route records (descriptions, fallbacks, hard rules)
  jsonio.py                   JSON read/write wrapper (orjson). Differences from the standard json module are managed in one place
  cliutil.py                  shared CLI code: typer app creation, pydantic argument validation (errors exit with code 2)
adapters/
  hermes/                     Hermes skill, model_map read/check/apply (routing_kit.py), routing-kit plugin, sync
  claude-code/                Claude Code plugin (Agent/Task PreToolUse hook + policy skill), native model capability snapshot
  codex/                      Codex plugin (local marketplace, spawn_agent PreToolUse hook), capability snapshot collection, sync
bench/                        library candidate measurement harness
docs/                         design, research basis, verification records
tests/                        unit tests (unittest); fixtures/model-map.json is a test-only example map
tools/                        repository check scripts
```

## Environment

Verified with Python 3.13 and 3.14. Running requires `requirements.txt` (`orjson`, `httpx`, `pydantic`, `typer`); tests require `requirements-dev.txt`. All command-line scripts are built with typer. Value checks (mutual exclusion, dependencies, ranges, file existence) are handled by pydantic models in `core/cliutil.py`. The checker (`core/eligibility`) and the guard hook that runs inside Hermes use only the standard library.

When running the scripts directly on Windows alongside Hermes, create a virtual environment **outside the repository** using Hermes's default Python. Do not `pip install` directly into the Hermes runtime environment. (Dependency preparation during plugin installation is managed by Hermes, so that is fine.)

```powershell
$hpy = (Get-ChildItem "$env:LOCALAPPDATA\hermes\tools\python-3.14.9*\python.exe").FullName
& $hpy -m venv "$env:LOCALAPPDATA\rk-venv"
$py = "$env:LOCALAPPDATA\rk-venv\Scripts\python.exe"
& $py -m pip install -r requirements-dev.txt   # includes PyYAML, which routing_kit.py needs outside Hermes
```

## Scripts

```bash
# Look up model endpoints (price, supported parameters). No API key required
python core/catalog/inspect_endpoints.py --from-routes routes.json --out endpoints.json
# To specify models directly, repeat the option (space-separated `--ids a b` is not supported)
python core/catalog/inspect_endpoints.py --ids openai/gpt-6-luna --ids nvidia/nemotron-3.5-super-vl:free --out endpoints.json

# Re-collect model capabilities. Per-channel sources: OpenRouter public API, Codex public catalog (models.json),
# and Claude from core/spec/claude-plan-capabilities.json (a file transcribed by hand from documentation).
# Models are given as channel:id, or as a JSON list of route records (core/routes.py)
python core/catalog/build_capabilities.py --model chatgpt-plan:gpt-6.2-sol --model claude-plan:claude-opus-5-5 --out caps.json
python core/catalog/build_capabilities.py --routes routes.json --out caps.json

# List a channel's models with capabilities (for curating routes)
python core/catalog/list_models.py --channel chatgpt-plan --plan plus

# Check whether a newer version of a pinned model has appeared or a pinned model has disappeared (exit code 1 = update needed)
python core/catalog/check_latest.py --routes routes.json --chatgpt-plan plus

# Hermes model map: summary / editable JSON / check (hand edits too) / check a file / apply / latest-model check
python adapters/hermes/routing_kit.py show
python adapters/hermes/routing_kit.py show --json > map.json
python adapters/hermes/routing_kit.py check
python adapters/hermes/routing_kit.py apply --file map.json
python adapters/hermes/routing_kit.py apply --file map.json --apply
python adapters/hermes/routing_kit.py latest
python adapters/hermes/validate_installed.py --hermes-home <HERMES_HOME path>

# Sync the Hermes skill copy and the routing-kit plugin's checker, capability, _kit and bundled orchestration skill copies with their sources / check consistency only
python adapters/hermes/sync_skill.py
python adapters/hermes/sync_skill.py --check
python adapters/hermes/sync_plugin.py
python adapters/hermes/sync_plugin.py --check
```

`routing_kit.py apply` checks the map file, backs up `config.yaml`, runs `hermes config set` twice (route list and default backend), and rereads the configuration to confirm (the writer lives in `apply_model_map.py`). Nothing changes without `--apply`. `routing_kit.py` finds `config.yaml` through `--config`, `HERMES_HOME`, `%LOCALAPPDATA%\hermes`, then `~/.hermes`, and keeps collected capabilities in `--data-dir` (default `<config folder>/plugin-data/routing-kit`). Settings are per profile, so attach `-p <profile>` for other profiles. Backup location and rollback are described in `adapters/hermes/plugin/routing-kit/README.md`.

## Checks

```bash
python -m unittest discover -s tests -t .      # unit tests (pytest not required). If jsonschema is installed, also checks that the contract validator agrees with the schema
python -m flake8 --select=F core adapters tools tests bench   # pyflakes ignores the noqa on package re-exports
python tools/check_core_neutral.py             # checks that core/ has no agent-specific dependent terms
```

The plugin path (guard hook) must work without external packages, so it must also pass under standard Python: `python3 -m unittest tests.test_eligibility_rules tests.test_routing_guard tests.test_routing_guard_plugin tests.test_routing_guard_cli`.

### Keeping copies in sync (git hook and CI)

`core/` is the source of truth. The plugin's `_kit/`, the skill copy and the Claude Code and Codex plugin copies are committed copies, refreshed by the four `sync_*.py` scripts (`adapters/hermes/sync_skill.py`, `adapters/hermes/sync_plugin.py`, `adapters/claude-code/sync_plugin.py`, `adapters/codex/sync_plugin.py`). Drift is blocked in two places:

- **Local:** enable the pre-commit hook once per clone with `git config core.hooksPath .githooks`. It runs every `--check` plus `tools/check_core_neutral.py` and refuses the commit on drift. The hook uses `$PYTHON`, else `python3`, `python` or `py`; the interpreter needs `requirements.txt` installed, otherwise the failing script's error is printed. It checks the staged tree (exported with `git checkout-index` to a temp directory), so unstaged edits neither hide nor cause a failure. CI runs the same checks and is the gate once the four checks are required in branch protection. `git commit --no-verify` skips it.
- **Remote:** `.github/workflows/ci.yml` runs on every push to `main` and every pull request: a stdlib-only job (neutrality check and plugin-path tests), a `sync-check` job (all four `--check` commands) and a test job on Python 3.13 and 3.14 (unit tests and `flake8 --select=F`, which honors the `noqa` on package re-exports where pyflakes does not). Mark `stdlib-only`, `sync-check`, `test (3.13)` and `test (3.14)` as required status checks in the branch protection rules so a drifted copy cannot be merged.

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
from core.eligibility import Route, Task, evaluate, load_capabilities
caps = load_capabilities("core/spec/model-capabilities.json")
routes = [Route("M-Terra-Balanced", "gpt-6.1-terra", "medium", "normal")]
d = evaluate(Task("t1", input_tokens=150_000), routes, caps, registered=[r.name for r in routes])
d.status, d.eligible, d.rejected   # status, eligible routes, rejection reason per route
```

Tasks whose write scopes overlap are split into stages with `plan_write_stages`. A task that writes the whole repository (`.`) is treated as conflicting with every other write task.

## Documentation update rules

When you add a new directory or contract, update the "Layout" section of this document and `architecture.md` together. When implementation or verification status changes, update `status.md`. The root `README.md` is the user-facing entry document (in English), so change it only when installation steps, supported environments, or features change.
