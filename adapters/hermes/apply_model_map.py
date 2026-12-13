"""모델맵을 설치된 Hermes 설정에 쓰는 부분: 백업, hermes config set, read-back, 게이트웨이 재시작.

명령은 routing_kit.py 의 apply 가 제공한다. `hermes` 실행 파일은 PATH, %LOCALAPPDATA%\\hermes\\bin\\hermes.exe,
또는 명시한 경로 순으로 찾는다.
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
    raise SystemExit("hermes 실행 파일을 찾지 못했습니다. --hermes 로 경로를 지정하십시오.")


def run(exe, profile, args, timeout=180):
    argv = [exe] + (["-p", profile] if profile else []) + list(args)
    proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", shell=False, timeout=timeout)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def read_back(exe, profile, cfg, options, default):
    """설정을 다시 읽어 모든 경로 이름과 기본 경로가 실제로 들어갔는지 확인한다."""
    problems_found = []
    code, out = run(exe, profile, ["config", "get", "delegation.backend"])
    if code != 0 or "model_map" not in out:
        problems_found.append(f"delegation.backend 확인 실패 (exit {code}): {out.strip()[:200]}")
    code, out = run(exe, profile, ["config", "get", "delegation.backends.model_map"])
    text = out if code == 0 else ""
    if not text.strip():
        text = cfg.read_text(encoding="utf-8", errors="replace") if cfg.exists() else ""
    for o in options:
        if o["name"] not in text:
            problems_found.append(f"설정에서 {o['name']} 를 찾지 못함")
    if default not in text:
        problems_found.append(f"기본 경로 {default} 를 설정에서 찾지 못함")
    return problems_found


def restart_gateway(exe, profile, all_profiles=False):
    """게이트웨이를 재시작하고 상태를 다시 읽는다. 진행 중인 대화는 끊긴다."""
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


#: Hermes hermes_cli/config_backups.py 와 같은 배치: <config 폴더>/backups/config/config.yaml.<reason>.<시각>,
#: 직전 백업과 같은 내용이면 새로 만들지 않고 reason 별 최신 BACKUP_KEEP 개만 남긴다.
BACKUP_SUBDIR = pathlib.Path("backups") / "config"
BACKUP_REASON = "model-map"
BACKUP_KEEP = 5
#: 이전 버전이 config.yaml 옆에 남기던 백업 이름. 처음 백업할 때 backups/config 로 옮긴다.
LEGACY_BACKUP_RE = re.compile(r"^config\.yaml\.before-model-map-(\d{8}-\d{6})$")


def backup_config(cfg: pathlib.Path) -> pathlib.Path:
    """cfg 를 Hermes 백업 폴더에 복사하고 복원에 쓸 백업 경로를 돌려준다.

    최신 백업과 내용이 같으면 그 백업을 그대로 돌려준다. Hermes 가 지우는 reason(good, corrupt 등)과
    섞이지 않도록 reason 은 model-map 하나만 쓴다.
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
            raise SystemExit(f"백업 경로가 링크라 쓰지 않습니다: {dest}")
        shutil.copy2(cfg, dest)
        existing = [dest, *(e for e in existing if e != dest)]
    for stale in existing[BACKUP_KEEP:]:
        stale.unlink(missing_ok=True)
    return dest
