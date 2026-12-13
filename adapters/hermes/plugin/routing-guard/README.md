# routing-guard (Hermes plugin)

Checks the selected `model_map` route against hard rules **before** `delegate_task` runs, and blocks the call on a violation. The verdict uses the `core/eligibility` rules as they are, so neither a model recommendation nor an improvised parent decision can bypass it.

## What it blocks

| Rule | Blocked when |
|---|---|
| Registration | The name is not in `delegation.backends.model_map.options` |
| Reasoning effort | Omitted (inherited), a value the model does not publish, or `none` on a model that requires reasoning |
| Speed | An unverified tier other than `normal` |
| Free → paid | A free model whose `fallback_providers` is not empty |
| Modality | An image task on a model that cannot take images |
| Tools | A tool task assigned to a model without tool support |
| Context | Context exceeded, when the input length is known |
| Missing capability data | A model absent from the snapshot (with `strict_unknown_model: false`, only a warning) |

The block message includes the violation codes and **alternative routes** (default route first), so the parent can retry on another route right away. Input length is not among the `delegate_task` arguments, so this guard skips the length-based rules without a warning.

## Install

```powershell
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard
hermes plugins enable routing-guard
hermes gateway restart -y
```

During installation Hermes asks whether to prepare the Python dependencies (`orjson`, `httpx`, `pydantic`, `typer`). They are for the scripts behind the `hermes routing-kit` command; the guard (hook) itself uses the standard library only. The guard works even if you decline, and running `hermes plugins enable routing-guard` again asks again. After the restart, `routing-guard active` in the log means the plugin is loaded. Update with `hermes plugins update routing-guard`.

## `hermes routing-kit` commands

| Command | What it does |
|---|---|
| `hermes routing-kit doctor` | Checks the dependencies, the `_kit/` script copies and whether a user proposal exists |
| `hermes routing-kit configure` | Builds a user proposal for your subscriptions, plans and whether metered routes are allowed (`--chatgpt-plan`, `--claude-plan`, `--no-metered`, `--fallback` (cross-subscription fallback, off by default), `--exclude`, `--default`, `--show`). The settings stay in the plugin data folder, so after an update you can run it again with no arguments |
| `hermes routing-kit apply` | Validates the model map proposal (dry run). `--apply` backs up and applies; `--print-yaml` prints the block |
| `hermes routing-kit check-latest` | Reports newer versions of the pinned models or models that disappeared (exit code 1 = update needed) |
| `hermes routing-kit validate` | Checks that the installed Hermes reads the proposal as intended (uses the current profile's home by default) |

When a user proposal exists, `apply` and `validate` use it instead of the kit's default proposal. The plugin also registers the skill `routing-guard:model-map-setup` (guides questions → configure → apply → live verification). Arguments after a subcommand are passed through to the repo script unchanged. The scripts run with the same Python as Hermes but in a **separate process**, so the `core` and `adapters` modules never mix into the Hermes process. For another profile, use `hermes -p <profile> routing-kit ...`.

## Settings

Put them under `plugins.entries.routing-guard.settings`.

| Key | Default | Meaning |
|---|---|---|
| `strict_unknown_model` | `true` | Also block models missing from the capability snapshot. With `false`, log a warning and let the call through |
| `capabilities_path` | empty | Empty means the `capabilities.json` in the plugin folder |

## Verification

1. Normal calls still go through: run `delegate_task` on any registered route.
2. Blocking actually happens: temporarily set one route's `reasoning_effort` in `delegation.backends.model_map.options` to `none` (for example `L-Luna-Extract`) and delegate on that route. You should get a block message with a list of alternatives. Restore the original value afterwards.
3. Rollback: copy the backup that `apply` printed (`<HERMES_HOME>/backups/config/config.yaml.model-map.<timestamp>`) over `config.yaml` and restart.

Backups go in the same folder as Hermes' own config backups. If the content matches the previous backup, no new one is made, and only the newest 5 are kept. Legacy `config.yaml.before-model-map-*` files that older versions left next to `config.yaml` are moved into that folder on the next `--apply`. Running `--apply` repeatedly gives the same result.

## Limitations

- Information not in the `delegate_task` arguments (input token count, whether approval is needed, risk, write scope) cannot be used in the verdict. The long-context surcharge and approval rules are therefore not enforced at runtime.
- Capability data is a snapshot. After adding a new model, refresh the copy in the repo with `python adapters/hermes/sync_plugin.py`, commit it, and pull it with `hermes plugins update routing-guard`. Until then, with `strict_unknown_model: true`, that route is blocked.
- If the guard itself raises an exception, it **lets the call through and logs a warning**, because a bug that blocks every delegation is the greater risk. Look for `routing-guard: check failed` in the log.
- This plugin only acts on the `model_map` backend. It does nothing for the `default` or `profile_routes` backends.
