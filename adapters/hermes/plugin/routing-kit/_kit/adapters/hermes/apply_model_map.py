"""Writes the model map into the installed Hermes config: backup, hermes config set, read-back, gateway restart.

The command is provided by apply in routing_kit.py. The `hermes` executable is looked up on PATH, then
%LOCALAPPDATA%\\hermes\\bin\\hermes.exe, or at an explicit path.
"""
import os
import pathlib
import re
import shutil
import subprocess
import time


def hermes_exe(explicit=None):
    for cand in (explicit, shutil.which("hermes"), shutil.which("hermes.exe")):
        if cand:
            return str(cand)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        p = pathlib.Path(local) / "hermes" / "bin" / "hermes.exe"
        if p.exists():
            return str(p)
    raise SystemExit("hermes executable not found. Pass its path with --hermes.")


def run(exe, profile, args, timeout=180):
    argv = [exe] + (["-p", profile] if profile else []) + list(args)
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", shell=False, timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def read_back(exe, profile, cfg, options, default):
    """Read the config back and confirm that every route name and the default route actually landed."""
    problems_found = []
    code, out = run(exe, profile, ["config", "get", "delegation.backend"])
    if code != 0 or "model_map" not in out:
        problems_found.append(f"could not read delegation.backend (exit {code}): {out.strip()[:200]}")
    code, out = run(exe, profile, ["config", "get", "delegation.backends.model_map"])
    text = out if code == 0 else ""
    if not text.strip():
        text = cfg.read_text(encoding="utf-8", errors="replace") if cfg.exists() else ""
    for o in options:
        if o["name"] not in text:
            problems_found.append(f"{o['name']} not found in the config")
    if default not in text:
        problems_found.append(f"default route {default} not found in the config")
    return problems_found


def restart_gateway(exe, profile, all_profiles=False):
    """Restart the gateway and read its status back. Running conversations are cut off."""
    argv = ["gateway", "restart", "-y"] + (["--all"] if all_profiles else [])
    code, out = run(exe, profile, argv, timeout=300)
    print(f"hermes {' '.join(argv)} -> exit {code}")
    if code != 0:
        print(out.strip()[:500])
        return code
    time.sleep(3)
    code2, status = run(exe, profile, ["gateway", "status"], timeout=90)
    print(status.strip()[:600])
    return code2


#: Same layout as Hermes' hermes_cli/config_backups.py: <config dir>/backups/config/config.yaml.<reason>.<timestamp>.
#: No new backup if the content matches the latest one; only the newest BACKUP_KEEP per reason are kept.
BACKUP_SUBDIR = pathlib.Path("backups") / "config"
BACKUP_REASON = "model-map"
BACKUP_KEEP = 5
#: Backup names older versions left next to config.yaml. Moved into backups/config on the first backup.
LEGACY_BACKUP_RE = re.compile(r"^config\.yaml\.before-model-map-(\d{8}-\d{6})$")


def backup_config(cfg: pathlib.Path) -> pathlib.Path:
    """Copy cfg into the Hermes backup folder and return the backup path to restore from.

    If the content matches the latest backup, that backup is returned as is. Only the reason model-map is used,
    so these backups never mix with reasons Hermes prunes (good, corrupt and so on).
    """
    root = cfg.parent / BACKUP_SUBDIR
    root.mkdir(parents=True, exist_ok=True)
    prefix = f"{cfg.name}.{BACKUP_REASON}."
    for old in cfg.parent.iterdir():
        m = LEGACY_BACKUP_RE.match(old.name)
        if m and old.is_file() and not old.is_symlink() and not (root / f"{prefix}{m[1]}").exists():
            old.replace(root / f"{prefix}{m[1]}")
    existing = sorted((p for p in root.iterdir() if p.is_file() and p.name.startswith(prefix)),
                      key=lambda p: p.name, reverse=True)
    if existing and cfg.read_bytes() == existing[0].read_bytes():
        dest = existing[0]
    else:
        dest = root / f"{prefix}{time.strftime('%Y%m%d-%H%M%S')}"
        if dest.is_symlink():
            raise SystemExit(f"backup path is a link; refusing to write: {dest}")
        shutil.copy2(cfg, dest)
        existing = [dest, *(e for e in existing if e != dest)]
    for stale in existing[BACKUP_KEEP:]:
        stale.unlink(missing_ok=True)
    return dest
