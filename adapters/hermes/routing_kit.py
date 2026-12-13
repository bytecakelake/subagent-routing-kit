#!/usr/bin/env python3
"""Hermes 모델맵(delegation.backends.model_map)을 보고, 검사하고, 쓰는 명령.

모델맵의 원본은 Hermes 설정이다. 사용자가 config.yaml 을 직접 고쳤든 에이전트가 고쳤든
`check` 로 같은 규칙을 검사한다. 에이전트가 고칠 때는 `show --json` 으로 내보내 편집하고 `apply` 로 쓴다.

\b
python adapters/hermes/routing_kit.py show                    # 지금 맵 요약
python adapters/hermes/routing_kit.py show --json > map.json  # 편집용 JSON (api_key 는 빼고 내보냄)
python adapters/hermes/routing_kit.py check                   # 지금 설정의 맵 검사(능력 정보 갱신 포함)
python adapters/hermes/routing_kit.py apply --file map.json   # 검사만
python adapters/hermes/routing_kit.py apply --file map.json --apply   # 백업 → hermes config set → read-back
python adapters/hermes/routing_kit.py latest                  # 고정 모델보다 새 버전이 있는지
"""
import datetime
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import FilePath, model_validator

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adapters.hermes import apply_model_map as writer  # noqa: E402
from adapters.hermes import model_map as mm  # noqa: E402
from core import cliutil, jsonio  # noqa: E402
from core.catalog import check_latest  # noqa: E402
from core.catalog.build_capabilities import collect  # noqa: E402
from core.routes import CHANNELS, description_fields, wanted_models  # noqa: E402

SECRET_KEYS = ("api_key",)
app = typer.Typer(add_completion=False, pretty_exceptions_enable=False, rich_markup_mode=None,
                  no_args_is_help=True, help=__doc__)


def _load(file, cfg):
    """(options, default). file 이 있으면 그 JSON, 없으면 설정의 맵."""
    if file:
        data = jsonio.load_path(file)
        return list(data.get("options") or []), data.get("default")
    if not cfg.is_file():
        raise typer.BadParameter(f"config.yaml 을 찾지 못했습니다: {cfg} (--config 로 지정)")
    backend, options, default = mm.read_map(cfg)
    if options and backend != "model_map":
        print(f"주의: delegation.backend 가 {backend!r} 라 이 맵은 지금 쓰이지 않습니다", file=sys.stderr)
    return options, default


def without_secrets(options):
    return [{k: v for k, v in o.items() if k not in SECRET_KEYS} for o in options]


def carry_secrets(options, current):
    """편집본에 빠진 비밀 값(show --json 이 뺀 것)을 같은 이름의 현재 경로에서 이어받는다."""
    old = {o.get("name"): o for o in current}
    out = []
    for o in options:
        o = dict(o)
        for k in SECRET_KEYS:
            if k not in o and k in (old.get(o.get("name")) or {}):
                o[k] = old[o["name"]][k]
        out.append(o)
    return out


def refresh_caps(options, data):
    """맵에 쓰인 모델(대체 포함) 중 키트가 아는 채널의 능력을 원본에서 모아 data/capabilities.json 에 쓴다.
    원본에 없는 모델 목록을 돌려준다(ID 오타이거나 그 채널에서 쓸 수 없는 모델)."""
    wanted = [(c, m) for c, m in wanted_models(mm.to_routes(options)) if c in CHANNELS and m]
    if not wanted:
        return []
    doc, missing = collect(wanted, datetime.date.today().isoformat())
    data.mkdir(parents=True, exist_ok=True)
    (data / mm.COLLECTED).write_text(jsonio.dumps(doc, indent=True, sort_keys=True) + "\n", encoding="utf-8")
    return missing


def verify(options, default, data, offline):
    """문제 목록. offline 이 아니면 먼저 능력 정보를 갱신한다."""
    errs = mm.hermes_problems(options, default)
    if errs:
        return errs
    missing = [] if offline else refresh_caps(options, data)
    errs = [f"{m}: 채널의 모델 목록에 없음 (ID 오타이거나 그 구독·공급자에서 쓸 수 없는 모델)" for m in missing]
    errs += mm.problems(options, default, mm.load_caps_doc(data))
    unknown = sorted({o.get("provider") for o in options if o.get("provider") not in mm.PROVIDER_CHANNELS})
    if unknown:
        print(f"참고: 키트가 모르는 공급자 {unknown} 의 모델 능력은 {data / mm.LOCAL} 에 직접 적어야 검사됩니다",
              file=sys.stderr)
    return errs


def summary(options, default):
    lines = []
    for o in options:
        f = description_fields(o.get("description") or "")
        fb = ", ".join(f"{x.get('provider')}/{x.get('model')}" for x in o.get("fallback_providers") or ()) or "-"
        mark = "*" if o.get("name") == default else " "
        lines.append(f"{mark} {o.get('name'):<24} {o.get('provider')}/{o.get('model')}  "
                     f"reasoning={o.get('reasoning_effort')}  tier={f.get('tier')}  billing={f.get('billing')}  대체: {fb}")
    return "\n".join(lines) + f"\n(* 기본 경로, {len(options)}개 경로)"


class Common(cliutil.Args):
    file: Optional[FilePath] = None
    config: pathlib.Path
    data_dir: pathlib.Path


def _common(file, config, data_dir):
    cfg = mm.config_path(config)
    return cliutil.parse_args(Common, file=file, config=cfg, data_dir=mm.data_dir(data_dir, cfg))


FileOpt = Annotated[Optional[pathlib.Path], typer.Option(help="설정 대신 이 JSON({options, default})을 쓴다")]
ConfigOpt = Annotated[Optional[str], typer.Option(help="config.yaml 경로(기본: HERMES_HOME 의 설정)")]
DataOpt = Annotated[Optional[str], typer.Option(help="능력 정보 폴더(기본: <설정 폴더>/plugin-data/routing-guard)")]
OfflineOpt = Annotated[bool, typer.Option("--offline", help="능력 정보를 원본에서 갱신하지 않고 가진 것으로만 검사")]


@app.command(help="지금 모델맵을 요약한다. --json 은 편집용 JSON(비밀 값 제외)을 출력한다.")
def show(file: FileOpt = None, config: ConfigOpt = None, data_dir: DataOpt = None,
         as_json: Annotated[bool, typer.Option("--json", help="편집용 JSON 으로 출력")] = False):
    a = _common(file, config, data_dir)
    options, default = _load(a.file, a.config)
    if as_json:
        print(jsonio.dumps({"options": without_secrets(options), "default": default}, indent=True))
    else:
        print(summary(options, default))


@app.command(help="모델맵을 규칙으로 검사한다. 직접 고친 설정도 이것으로 확인한다. 문제가 있으면 종료 코드 1.")
def check(file: FileOpt = None, config: ConfigOpt = None, data_dir: DataOpt = None, offline: OfflineOpt = False):
    a = _common(file, config, data_dir)
    options, default = _load(a.file, a.config)
    errs = verify(options, default, a.data_dir, offline)
    if errs:
        print("문제:", *errs, sep="\n  ")
        raise typer.Exit(1)
    print(f"검사 통과: {len(options)}개 경로, 기본 경로 {default}")


class ApplyArgs(cliutil.Args):
    apply: bool
    restart: bool
    restart_all: bool

    @model_validator(mode="after")
    def _dependent_flags(self):
        if self.restart and not self.apply:
            raise ValueError("--restart 는 --apply 와 함께 쓰십시오 (적용 없이 재시작만 하지 않습니다).")
        if self.restart_all and not self.restart:
            raise ValueError("--restart-all 은 --restart 와 함께 쓰십시오 (재시작하지 않으면 효과가 없습니다).")
        return self


@app.command(help="JSON 모델맵을 검사한 뒤 설정에 쓴다. --apply 가 없으면 검사만 한다.")
def apply(
    file: Annotated[pathlib.Path, typer.Option(help="쓸 모델맵 JSON({options, default})")],
    config: ConfigOpt = None, data_dir: DataOpt = None, offline: OfflineOpt = False,
    do_apply: Annotated[bool, typer.Option("--apply", help="백업 후 hermes config set 으로 실제 적용")] = False,
    restart: Annotated[bool, typer.Option("--restart", help="적용 후 게이트웨이 재시작까지 수행(진행 중인 대화가 끊김)")] = False,
    restart_all: Annotated[bool, typer.Option("--restart-all", help="재시작 시 모든 프로필의 게이트웨이를 종료")] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="재시작 확인 질문을 건너뛴다")] = False,
    profile: Annotated[str, typer.Option("--profile", "-p", help="대상 Hermes 프로필(기본: 활성 프로필)")] = "",
    hermes: Annotated[str, typer.Option(help="hermes 실행 파일 경로")] = "",
):
    a = _common(file, config, data_dir)
    f = cliutil.parse_args(ApplyArgs, apply=do_apply, restart=restart, restart_all=restart_all)
    options, default = _load(a.file, None)
    if a.config.is_file():
        options = carry_secrets(options, mm.read_map(a.config)[1])
    errs = verify(options, default, a.data_dir, offline)
    if errs:
        print("적용 중단 — 다음 문제를 먼저 고치십시오:", *errs, sep="\n  ")
        raise typer.Exit(1)
    print(f"검사 통과: {len(options)}개 경로 / {len({o['model'] for o in options})}개 모델, 기본 경로 {default}")
    if not f.apply:
        print("아무것도 쓰지 않았습니다. 실제 적용은 --apply.")
        return
    exe = writer.hermes_exe(hermes)
    if not a.config.is_file():
        raise SystemExit(f"config.yaml 을 찾지 못했습니다: {a.config}\n  --config 로 지정하십시오.")
    backup = writer.backup_config(a.config)
    print(f"백업: {backup}")
    payload = jsonio.dumps({"options": options, "default": default})
    for step in (["config", "set", "delegation.backends.model_map", payload],
                 ["config", "set", "delegation.backend", "model_map"]):
        code, out = writer.run(exe, profile, step)
        if code != 0:
            raise SystemExit(f"실패: hermes {' '.join(step[:3])} (exit {code})\n{out.strip()[:500]}\n"
                             f"  백업으로 되돌리십시오: copy \"{backup}\" \"{a.config}\"")
    bad = writer.read_back(exe, profile, a.config, options, default)
    if bad:
        print("read-back 불일치:", *bad, sep="\n  ")
        print(f"  되돌리려면: copy \"{backup}\" \"{a.config}\"")
        raise typer.Exit(1)
    print(f"적용 완료: {len(options)}개 경로와 기본 경로 {default} 가 설정에 있음")
    restart_cmd = "hermes gateway " + "restart -y"
    if not f.restart:
        print(f"다음: {restart_cmd} (또는 앱에서 재시작) → 새 세션에서 경로 목록 확인")
        return
    if not yes:
        try:
            answer = input("게이트웨이를 지금 재시작할까요? 진행 중인 대화·cron·백그라운드 위임이 끊깁니다 [y/N] ")
        except EOFError:
            answer = ""
        if answer.strip().lower() not in ("y", "yes", "예"):
            print(f"재시작을 생략했습니다. 나중에: {restart_cmd}")
            return
    if writer.restart_gateway(exe, profile, f.restart_all) != 0:
        print("재시작 확인에 실패했습니다. `hermes gateway status` 로 직접 확인하십시오.")
        raise typer.Exit(1)
    print("재시작 완료. 새 세션에서 delegate_task 의 option 목록을 확인하십시오.")


@app.command(help="맵에 고정한 모델보다 새 버전이 나왔거나 사라진 모델이 있는지 본다. 있으면 종료 코드 1. 맵은 고치지 않는다.")
def latest(file: FileOpt = None, config: ConfigOpt = None,
           chatgpt_plan: Annotated[str, typer.Option(help="ChatGPT 플랜 이름(Codex 카탈로그의 available_in_plans 값)")] = "plus"):
    a = _common(file, config, None)
    options, _ = _load(a.file, a.config)
    report = check_latest.run(mm.to_routes(options), chatgpt_plan)
    if check_latest.needs_attention(report):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
