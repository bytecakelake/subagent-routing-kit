# Agent guidance

## Project

Policy and rule checker for routing subagent work to models. `core/` is agent-neutral; `adapters/` holds agent-specific packaging. Start with [README.md](README.md) and [docs/development.md](docs/development.md).

## Build and test

Install `requirements-dev.txt` first. The main CI checks (`.github/workflows/ci.yml`):

```bash
python tools/check_core_neutral.py
python -m unittest discover -s tests -t .
python -m flake8 --select=F core adapters tools tests bench
python adapters/hermes/sync_skill.py --check
python adapters/hermes/sync_plugin.py --check
python adapters/claude-code/sync_plugin.py --check
python adapters/codex/sync_plugin.py --check
```

## Workflow

- Branch from the default branch (`<type>/<topic>`), keep it short-lived, one concern per pull request.
- Changes land through a pull request. Keep it a draft until review is finished; delete the branch after merge.

## Rules

- Files written by the `sync_*.py` scripts are generated; edit the source and rerun the script.
