#!/usr/bin/env python3
"""사용자의 구독·플랜·종량제 허용 여부에 맞춰 model_map 제안을 만든다.

명세(core/spec/variant-specs.json)는 후보 전체다. 여기서 사용자가 쓸 수 있는 경로만 골라
<data-dir>/profile.json(사용자 설정)과 <data-dir>/model-map-proposal.json(적용할 제안)을 쓴다.
설정 파일이 있으면 지정하지 않은 값은 거기서 이어받으므로, 키트를 업데이트한 뒤 인자 없이 다시
실행하면 같은 설정으로 새 제안이 만들어진다. 적용은 apply_model_map.py --proposal 로 한다.

\b
python adapters/hermes/configure_model_map.py --chatgpt-plan plus --claude-plan pro --data-dir DIR
python adapters/hermes/configure_model_map.py --no-metered --exclude F-Opus-Deep --data-dir DIR
python adapters/hermes/configure_model_map.py --show --data-dir DIR     # 쓰지 않고 결과만 출력
"""
import pathlib
import sys
from typing import Annotated, Optional

import typer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adapters.hermes.export_model_map import CAPS, SPECS, build_options, render  # noqa: E402
from core import cliutil, jsonio  # noqa: E402
from core.selection import select  # noqa: E402

PROFILE = "profile.json"
PROPOSAL = "model-map-proposal.json"
NONE = "none"


class Args(cliutil.Args):
    data_dir: pathlib.Path
    show: bool


def merged_profile(saved, **given):
    """저장된 설정 위에 이번에 준 값만 덮어쓴다. 플랜 'none' 은 그 구독을 쓰지 않는다는 뜻이다."""
    profile = {"chatgpt": None, "claude": None, "metered": True, "fallback": False, "exclude": [], "default": None}
    profile.update({k: v for k, v in (saved or {}).items() if k in profile})
    for key, value in given.items():
        if value is None:
            continue
        if key in ("chatgpt", "claude"):
            value = None if value.strip().lower() in ("", NONE) else value.strip().lower()
        profile[key] = value
    return profile


def summary(chosen, default, dropped):
    lines = [f"쓸 경로 {len(chosen)}개 (기본 {default})"]
    for o in build_options(chosen):
        fb = ", ".join(f"{f['provider']}/{f['model']}" for f in o["fallback_providers"]) or "-"
        lines.append(f"  {o['name']:<22} {o['provider']}/{o['model']} ({o['reasoning_effort']})  대체: {fb}")
    if dropped:
        lines.append(f"뺀 경로 {len(dropped)}개")
        lines += [f"  {n:<22} {why}" for n, why in dropped.items()]
    return "\n".join(lines)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    data_dir: Annotated[pathlib.Path, typer.Option(envvar="ROUTING_KIT_DATA", help="설정·제안을 둘 폴더. 환경 변수 ROUTING_KIT_DATA 로도 지정")],
    chatgpt_plan: Annotated[Optional[str], typer.Option(help="ChatGPT 플랜(plus, pro, go, team ... 또는 none)")] = None,
    claude_plan: Annotated[Optional[str], typer.Option(help="Claude 플랜(pro, max, ultra 또는 none)")] = None,
    metered: Annotated[Optional[bool], typer.Option("--metered/--no-metered", help="OpenRouter 종량제 경로를 쓸지")] = None,
    fallback: Annotated[Optional[bool], typer.Option("--fallback/--no-fallback", help="한쪽 구독이 막히면 다른 구독으로 넘어갈지(기본: 끔)")] = None,
    exclude: Annotated[Optional[list[str]], typer.Option(help="뺄 경로 이름(반복 가능). 주면 저장된 목록을 바꾼다")] = None,
    default: Annotated[Optional[str], typer.Option(help="기본 경로 이름")] = None,
    show: Annotated[bool, typer.Option("--show", help="파일을 쓰지 않고 결과만 출력")] = False,
):
    a = cliutil.parse_args(Args, data_dir=data_dir, show=show)
    profile_path = a.data_dir / PROFILE
    saved = jsonio.load_path(profile_path) if profile_path.exists() else None
    profile = merged_profile(saved, chatgpt=chatgpt_plan, claude=claude_plan, metered=metered,
                             fallback=fallback, exclude=exclude, default=default)
    try:
        chosen, chosen_default, dropped = select(jsonio.load_path(SPECS), jsonio.load_path(CAPS)["models"], profile)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from None
    text = render(chosen, chosen_default)
    print(summary(chosen, chosen_default, dropped))
    if a.show:
        return
    a.data_dir.mkdir(parents=True, exist_ok=True)
    profile_path.write_text(jsonio.dumps(profile, indent=True) + "\n", encoding="utf-8")
    (a.data_dir / PROPOSAL).write_text(text, encoding="utf-8")
    print(f"\n저장: {profile_path}\n      {a.data_dir / PROPOSAL}")
    print("다음: 이 제안을 apply 로 검증(드라이런)한 뒤 --apply 로 적용")


if __name__ == "__main__":
    app()
