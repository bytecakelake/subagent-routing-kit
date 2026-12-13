#!/usr/bin/env python3
"""채널별로 쓸 수 있는 모델과 핵심 능력을 나열한다. 경로를 고를 때(큐레이션) 근거로 쓴다.

추천 목록이 아니다. 원본에 있는 모델을 그대로 보여 주며, 무엇을 고를지는 사용자의 요청과 구독에 따른다.

- openrouter: OpenRouter 공개 모델 목록(가격 포함, 달러/백만 토큰).
- chatgpt-plan: Codex 공개 카탈로그 중 목록에 보이는 모델. --plan 을 주면 그 플랜에서 쓸 수 있는 모델만.
- claude-plan: core/spec/claude-plan-capabilities.json(공개 카탈로그가 없어 문서를 손으로 옮긴 파일).

\b
python core/catalog/list_models.py --channel chatgpt-plan --plan plus
python core/catalog/list_models.py --channel openrouter --search gemini --json
"""
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil, jsonio  # noqa: E402
from core.catalog.build_capabilities import EXTRACT, load_sources  # noqa: E402
from core.routes import CHANNELS  # noqa: E402


def _per_million(value):
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def rows(sources, plan=None, search=None):
    """원본을 비교하기 쉬운 행 목록으로. plan 은 chatgpt-plan·claude-plan 의 plans 값으로 거른다."""
    out = []
    needle = (search or "").lower()
    for channel in CHANNELS:
        if channel not in sources:
            continue
        for model, raw in sorted(sources[channel][0].items()):
            if needle and needle not in model.lower():
                continue
            try:
                caps = EXTRACT[channel](raw)
            except SystemExit:
                continue  # 강도 목록이 없는 Codex 항목은 규칙을 적용할 수 없어 후보에서 뺀다
            if plan and channel != "openrouter" and plan not in (caps.get("plans") or ()):
                continue
            row = {"channel": channel, "model": model, **caps}
            if channel == "openrouter":
                pricing = raw.get("pricing") or {}
                row["usd_per_m_input"] = _per_million(pricing.get("prompt"))
                row["usd_per_m_output"] = _per_million(pricing.get("completion"))
            out.append(row)
    return out


def render(table, show_plans=True):
    lines = []
    for r in table:
        efforts = ",".join(r.get("supported_efforts") or ()) or "-"
        extra = ""
        if r["channel"] == "openrouter":
            extra = "free" if r.get("free") else f"${r.get('usd_per_m_input')}/${r.get('usd_per_m_output')} per M"
        else:
            extra = "plans=" + ",".join(r.get("plans") or ()) if show_plans and r.get("plans") else ""
        lines.append(f"{r['channel']}:{r['model']}  ctx={r.get('context_tokens')}  "
                     f"in={'+'.join(r.get('input_modalities') or ())}  effort={efforts}  "
                     f"tools={'y' if r.get('supports_tools') else 'n'}  {extra}".rstrip())
    return "\n".join(lines)


class Args(cliutil.Args):
    channel: list[str]
    plan: Optional[str] = None
    search: Optional[str] = None
    as_json: bool
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    channel: Annotated[Optional[list[str]], typer.Option(help="볼 채널(반복 가능). 생략하면 전부")] = None,
    plan: Annotated[Optional[str], typer.Option(help="구독 플랜 이름(plus, pro, max ...). 그 플랜에서 쓸 수 있는 구독 모델만")] = None,
    search: Annotated[Optional[str], typer.Option(help="모델 ID 에 들어간 문자열로 거르기")] = None,
    as_json: Annotated[bool, typer.Option("--json", help="JSON 으로 출력")] = False,
    timeout: Annotated[int, typer.Option(help="요청 제한 시간(초)")] = 60,
):
    a = cliutil.parse_args(Args, channel=channel or list(CHANNELS), plan=plan, search=search,
                           as_json=as_json, timeout=timeout)
    bad = [c for c in a.channel if c not in CHANNELS]
    if bad:
        raise typer.BadParameter(f"알 수 없는 채널 {bad} (채널: {', '.join(CHANNELS)})")
    table = rows(load_sources(a.channel, timeout=a.timeout), a.plan, a.search)
    print(jsonio.dumps(table, indent=True) if a.as_json else render(table, show_plans=not a.plan))


if __name__ == "__main__":
    app()
