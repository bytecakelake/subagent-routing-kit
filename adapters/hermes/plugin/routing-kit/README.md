# routing-kit (Hermes plugin)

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
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-kit
hermes plugins enable routing-kit
hermes gateway restart -y
```

During installation Hermes asks whether to prepare the Python dependencies (`orjson`, `httpx`, `pydantic`, `typer`). They are for the scripts behind the `hermes routing-kit` command; the guard (hook) itself uses the standard library only. The guard works even if you decline, and running `hermes plugins enable routing-kit` again asks again. After the restart, `routing-kit active` in the log means the plugin is loaded. Update with `hermes plugins update routing-kit`.

## `hermes routing-kit` commands

| Command | What it does |
|---|---|
| `hermes routing-kit doctor` | Checks the dependencies and the `_kit/` script copies, and prints the plugin data folder |
| `hermes routing-kit show` | Summarizes the current map (route, provider/model, effort, tier, billing, fallback). `--json` prints an editable `{options, default}` without `api_key` values |
| `hermes routing-kit check` | Checks the map in `config.yaml` against the rules. Run it after editing the config by hand. It first collects the capabilities of the map's models into the plugin data folder (`--offline` skips that) |
| `hermes routing-kit apply --file map.json` | Checks a JSON map (dry run). `--apply` backs up, applies and reads back; `api_key` values left out by `show --json` are carried over by route name |
| `hermes routing-kit catalog` | Lists each channel's models with context, inputs, efforts, plans and prices, for curating routes (`--channel`, `--plan`, `--search`, `--json`) |
| `hermes routing-kit latest` | Reports newer versions of the pinned models or models that disappeared (exit code 1 = update needed). Never edits the map |
| `hermes routing-kit update` | Moves each pinned model that has a newer version in the same family to the newest one, keeps names, efforts and descriptions, and runs the full check on the result. `--apply` writes it (backup, config set, read-back). Missing models and failed checks are only reported (exit code 1) |
| `hermes routing-kit install-schedule` | Writes `routing-kit-update.py` into `<HERMES_HOME>/scripts` so a cron job can run `update --apply` on the host on a schedule |
| `hermes routing-kit validate` | Checks that the installed Hermes reads the map as intended (current config by default, or `--file`) |

The kit ships no route list. The map lives only in your Hermes config, and you or an agent curate it. The plugin registers two skills, loaded as `routing-kit:<name>` (plugin skills are namespaced by the plugin name). `routing-kit:subagent-orchestration` is the delegation policy (routing, task contract, verification), so one install brings both. If you also keep a standalone `subagent-orchestration` skill, the skill list shows both; keep one, since they carry the same policy. `routing-kit:model-map` tells an agent how to curate routes (facts first, tier coverage, plan quota before metered, pinned IDs, description format, opt-in cross-plan fallback) and how to check, apply and probe them. Both editing paths, by hand or by agent, end in the same `check`. It rejects description fields (`tier`, `reasoning`, `billing`) that disagree with the route's settings, any mention of a fallback in a description, fallbacks to the same plan or to a metered model, a missing `fallback_providers` key (which would inherit the global chain), and every hard rule above. Arguments after a subcommand are passed through to the repo script unchanged. The scripts run with the same Python as Hermes but in a **separate process**, so the `core` and `adapters` modules never mix into the Hermes process. For another profile, use `hermes -p <profile> routing-kit ...`.

## Upgrading from `routing-guard`

The plugin was called `routing-guard` before 0.5.0; the name now matches the `hermes routing-kit` command. Hermes treats the new name as a different plugin, so switch by hand. Never leave both enabled, or the guard hook runs twice.

An install of the old name stays on 0.4.0, because its source folder no longer exists in the repository. `hermes plugins update routing-guard` and the automatic update then fail with "subdirectory ... does not exist"; that message means it is time to follow these steps.

`hermes plugins remove` also deletes the plugin's `plugins.entries.routing-guard` block, so copy any guard settings you set there first; they go under `plugins.entries.routing-kit.settings` afterwards. The model map in `config.yaml` is not touched. Plugin data survives `remove`, and the new plugin reads `plugin-data/routing-kit`, so copy a hand-written `capabilities.local.json` (if you have one) there from `plugin-data/routing-guard`.

```powershell
hermes plugins remove routing-guard
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-kit
hermes plugins enable routing-kit
hermes gateway restart -y         # until then the running gateway still has the old hook
hermes routing-kit check          # collects capabilities.json again under plugin-data/routing-kit
```

Delete the old `plugin-data/routing-guard` folder only after `capabilities.local.json` has been copied, because local entries override collected ones and `check` cannot tell whether you still need them.

## Settings

Put them under `plugins.entries.routing-kit.settings`.

| Key | Default | Meaning |
|---|---|---|
| `strict_unknown_model` | `true` | Also block models missing from the capability snapshot. With `false`, log a warning and let the call through |
| `capabilities_path` | empty | Base capability file. Empty means the `capabilities.json` in the plugin folder |

Capability data is read from three layers, later ones winning: the base file, `capabilities.json` in the plugin data folder (collected by `check` for the models in your map), and `capabilities.local.json` in the same folder. Write the last one by hand for providers the kit cannot collect, in the same `{"models": {...}}` shape.

## Verification

1. Normal calls still go through: run `delegate_task` on any registered route.
2. Blocking actually happens: temporarily set one route's `reasoning_effort` in `delegation.backends.model_map.options` to `none`, on a model that cannot turn reasoning off, and delegate on that route. You should get a block message with a list of alternatives. Restore the original value afterwards.
3. Rollback: copy the backup that `apply` printed (`<HERMES_HOME>/backups/config/config.yaml.model-map.<timestamp>`) over `config.yaml` and restart.

Backups go in the same folder as Hermes' own config backups. If the content matches the previous backup, no new one is made, and only the newest 5 are kept. Legacy `config.yaml.before-model-map-*` files that older versions left next to `config.yaml` are moved into that folder on the next `--apply`. Running `--apply` repeatedly gives the same result.

## Limitations

- Information not in the `delegate_task` arguments (input token count, whether approval is needed, risk, write scope) cannot be used in the verdict. The long-context surcharge and approval rules are therefore not enforced at runtime.
- Capability data is a snapshot. After adding a model to the map, run `hermes routing-kit check` to collect its capabilities. Until then, with `strict_unknown_model: true`, that route is blocked.
- If the guard itself raises an exception, it **lets the call through and logs a warning**, because a bug that blocks every delegation is the greater risk. Look for `routing-kit: check failed` in the log.
- This plugin only acts on the `model_map` backend. It does nothing for the `default` or `profile_routes` backends.
