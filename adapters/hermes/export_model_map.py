#!/usr/bin/env python3
"""core/spec 의 변형 명세를 Hermes advanced-delegation 의 model_map 옵션으로 변환한다.

원본은 core/spec/variant-specs.json 이다. 이 스크립트는 변환과 Hermes 고유 제약 검사만 한다.
경로 자격 판정은 core/eligibility 에 맡긴다. JSON 쓰기에 orjson 을 쓰며 추론 호출은 하지 않는다.

\b
python adapters/hermes/export_model_map.py            # model-map-proposal.json 을 다시 만든다
python adapters/hermes/export_model_map.py --check    # 파일을 건드리지 않고 최신인지만 검사한다

기본 제안에는 구독 간 대체(fallback_providers)를 넣지 않는다. 명세의 fallback_routes 는 후보일 뿐이고,
사용자가 configure --fallback 으로 켤 때만 쓴다.
"""
import pathlib
import sys
from typing import Annotated

import typer
from pydantic import FilePath

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil, jsonio  # noqa: E402
from core.eligibility import Route, Task, evaluate, load_capabilities  # noqa: E402
from core.selection import fallback_problems  # noqa: E402

# 명세의 채널 -> Hermes 공급자. 구독 채널은 계정 OAuth 로 플랜 한도에서 차감된다.
# claude-plan 은 공식 claude CLI 를 거쳐 Claude 플랜 한도를 쓰는 DirectSDK 플러그인이다.
PROVIDERS = {
    "openrouter": "openrouter",
    "chatgpt-plan": "openai-codex",
    "claude-plan": "claude-subscription-directsdk-experimental",
}
DEFAULT_ROUTE = "M-Haiku-Balanced"
# 설치된 model_map 이 한 옵션에서 읽는 키. 그 밖의 키는 조용히 버려지므로 내보내기 전에 막는다.
ALLOWED_KEYS = frozenset({"name", "description", "provider", "model", "reasoning_effort",
                          "service_tier", "fallback_providers"})
SPECS = ROOT / "core" / "spec" / "variant-specs.json"
CAPS = ROOT / "core" / "spec" / "model-capabilities.json"
OUT = ROOT / "adapters" / "hermes" / "model-map-proposal.json"


def describe(s):
    """경로 설명. 부모가 경로를 고를 때 읽는다. 대체(폴백)는 실행 설정일 뿐이라 여기에 쓰지 않는다.

    경로 이름은 사용자마다 다를 수 있는 라벨이라, 정책 티어를 고르는 데 필요한 속성(tier 포함)은 모두 설명에 싣는다.
    """
    measured = "measured" if s.get("latency_measured") else "unmeasured"
    billing = "metered" if s["channel"] == "openrouter" else "plan quota"
    return (f"{s['use_when']}. Avoid: {s['avoid_when']}. "
            f"tier={s['tier']}; reasoning={s['reasoning_effort']}; speed={s['service_tier']}({s['latency_intent']}, {measured}); "
            f"billing={billing}.")


def fallback_entries(spec, by_name):
    """명세의 fallback_routes(경로 이름)를 Hermes fallback_providers 항목으로. 추론 강도는 원래 경로의 것을 쓴다."""
    return [{"provider": PROVIDERS[by_name[t]["channel"]], "model": by_name[t]["model"]}
            for t in spec.get("fallback_routes") or ()]


def build_options(specs):
    by_name = {s["name"]: s for s in specs}
    return [dict(name=s["name"], description=describe(s), provider=PROVIDERS[s["channel"]], model=s["model"],
                 reasoning_effort=s["reasoning_effort"], service_tier=s["service_tier"],
                 fallback_providers=fallback_entries(s, by_name))
            for s in specs]


def without_fallbacks(specs):
    """대체를 뺀 명세. 대체는 사용자가 configure --fallback 으로 켤 때만 넣으므로 기본 제안에는 없다."""
    return [{k: v for k, v in s.items() if k != "fallback_routes"} for s in specs]


def specs_for_options(options, all_specs):
    """제안 파일의 옵션에 해당하는 명세. 사용자 맞춤 제안은 일부 경로만 담고 대체도 남은 경로로 줄어 있으므로,
    명세의 fallback_routes 를 옵션에 실제로 있는 대체로 좁힌다. 명세에 없는 옵션은 problems 가 잡는다."""
    by_name = {s["name"]: s for s in all_specs}
    names = {o.get("name") for o in options}
    out = []
    for o in options:
        s = by_name.get(o.get("name"))
        if s is None:
            continue
        s = dict(s)
        have = o.get("fallback_providers") or []
        kept = [t for t in s.get("fallback_routes") or () if t in names
                and {"provider": PROVIDERS[by_name[t]["channel"]], "model": by_name[t]["model"]} in have]
        if kept:
            s["fallback_routes"] = kept
        else:
            s.pop("fallback_routes", None)
        out.append(s)
    return out


def problems(options, default, specs, caps_path=CAPS):
    """Hermes 고유 제약 + core 하드 규칙. specs 는 내보낼 명세 목록. 문제 목록을 돌려준다(비면 통과)."""
    errs = []
    by_name = {s["name"]: s for s in specs}
    names = [o.get("name") for o in options]
    if len(names) != len(set(names)):
        errs.append("옵션 이름이 중복됨")
    if default not in names:
        errs.append(f"기본 경로 {default!r} 가 옵션에 없음")
    for o in options:
        extra = set(o) - ALLOWED_KEYS
        if extra:
            errs.append(f"{o.get('name')}: model_map 이 읽지 않는 키 {sorted(extra)}")
        s = by_name.get(o.get("name"))
        if s is None:
            errs.append(f"{o.get('name')}: 명세에 없는 옵션")
            continue
        want = PROVIDERS.get(s.get("channel"))
        if want is None or o.get("provider") != want:
            errs.append(f"{o.get('name')}: provider 가 채널의 공급자({want})와 다름")
        if (s["model"], s["reasoning_effort"], s["service_tier"]) != (
                o.get("model"), o.get("reasoning_effort"), o.get("service_tier")):
            errs.append(f"{o.get('name')}: 명세와 다른 옵션")
        if o.get("fallback_providers") != fallback_entries(s, by_name):
            errs.append(f"{o.get('name')}: 대체 설정이 명세와 다름")
    caps_doc = jsonio.load_path(caps_path)["models"]
    errs += fallback_problems(specs, caps_doc)
    # 자격 판정은 core 가 한다. 대체 대상도 같은 규칙(무료→유료 등)으로 본다.
    routes = [Route(s["name"], s["model"], s.get("reasoning_effort"), s.get("service_tier"),
                    tuple(s.get("fallback_routes") or ())) for s in specs]
    d = evaluate(Task("export", needs_tools=True), routes, load_capabilities(caps_path), registered=names)
    for name, reasons in d.rejected.items():
        errs.append(f"{name}: 하드 규칙 위반 {list(reasons)}")
    return errs


def render(specs, default=DEFAULT_ROUTE, caps_path=CAPS):
    options = build_options(specs)
    errs = problems(options, default, specs, caps_path)
    if errs:
        raise SystemExit("내보내기 중단:\n  " + "\n  ".join(errs))
    return jsonio.dumps({"options": options, "default": default}, indent=True) + "\n"


class Args(cliutil.Args):
    specs: FilePath
    out: pathlib.Path
    default: str
    check: bool


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    specs: Annotated[pathlib.Path, typer.Option(help="variant-specs.json 경로", show_default="core/spec/variant-specs.json")] = SPECS,
    out: Annotated[pathlib.Path, typer.Option(help="model-map 제안 파일 경로", show_default="adapters/hermes/model-map-proposal.json")] = OUT,
    default: Annotated[str, typer.Option(help="model_map 의 기본 경로 이름")] = DEFAULT_ROUTE,
    check: Annotated[bool, typer.Option("--check", help="파일을 쓰지 않고 현재 파일이 최신인지 검사")] = False,
):
    a = cliutil.parse_args(Args, specs=specs, out=out, default=default, check=check)
    spec_list = jsonio.load_path(a.specs)
    text = render(without_fallbacks(spec_list), a.default)
    if a.check:
        have = a.out.read_text(encoding="utf-8") if a.out.exists() else None
        if have != text:
            print(f"DRIFT: {a.out} 가 명세와 다릅니다. 인자 없이 다시 실행해 갱신하십시오.")
            raise typer.Exit(1)
        print(f"OK: {a.out.name} 가 명세와 일치 ({len(spec_list)} 경로)")
        return
    a.out.write_text(text, encoding="utf-8")
    print(f"wrote {a.out}: {len(spec_list)} routes, default={a.default}")


if __name__ == "__main__":
    app()
