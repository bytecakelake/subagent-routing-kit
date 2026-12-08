#!/usr/bin/env python3
"""변형 명세에 쓰인 모델의 능력을 채널별 원본에서 추려 판정기용 JSON 하나로 저장한다.

판정기(core/eligibility)는 이 파일만 읽는다. 채널마다 원본이 다르다.

- openrouter: OpenRouter 공개 모델 목록 API(인증 키 불필요).
- chatgpt-plan: Codex 공개 저장소의 모델 카탈로그(models.json). 계정에서 보이는 모델만 쓴다.
- claude-plan: core/spec/claude-plan-capabilities.json(공개 카탈로그가 없어 문서를 손으로 옮긴 파일).

orjson 과 httpx 를 사용한다(requirements.txt).

예:

\b
python core/catalog/build_capabilities.py --specs core/spec/variant-specs.json --out core/spec/model-capabilities.json
python core/catalog/build_capabilities.py --models-json models.json --codex-catalog codex-models.json --specs ... --out ...
"""
import datetime
import hashlib
import pathlib
import sys
from typing import Annotated, Optional

import typer
from pydantic import FilePath, Field

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # 스크립트로 직접 실행해도 core 를 import 할 수 있게 한다

from core import cliutil, jsonio  # noqa: E402
from core.catalog import _http  # noqa: E402

MODELS_URL = "https://openrouter.ai/api/v1/models"
CODEX_CATALOG_URL = "https://raw.githubusercontent.com/openai/codex/main/codex-rs/models-manager/models.json"
CLAUDE_PLAN_CAPS = ROOT / "core" / "spec" / "claude-plan-capabilities.json"
CHANNELS = ("openrouter", "chatgpt-plan", "claude-plan")
SCHEMA = 1


def extract_caps(m):
    """OpenRouter 모델 한 건의 API 응답을 판정용 능력 사전으로 변환한다."""
    params = m.get("supported_parameters") or []
    reasoning = m.get("reasoning") or {}
    efforts = reasoning.get("supported_efforts")
    pricing = m.get("pricing") or {}
    thresholds = [o["min_prompt_tokens"] for o in (pricing.get("overrides") or []) if "min_prompt_tokens" in o]
    return {
        "context_tokens": m.get("context_length"),
        "input_modalities": sorted((m.get("architecture") or {}).get("input_modalities") or []),
        "supports_tools": "tools" in params,
        "supports_reasoning": "reasoning" in params,
        "reasoning_mandatory": bool(reasoning.get("mandatory")),
        # None 은 "강도 선택 목록이 공개되지 않음"을 뜻한다. 빈 목록과 구분한다.
        "supported_efforts": list(efforts) if isinstance(efforts, list) else None,
        "long_context_surcharge_tokens": min(thresholds) if thresholds else None,
        "free": str(pricing.get("prompt")) == "0" and str(pricing.get("completion")) == "0",
    }


def extract_codex_caps(m):
    """Codex 카탈로그 한 건을 판정용 능력 사전으로 변환한다. 카탈로그에 없는 값은 지어내지 않는다."""
    efforts = [lv["effort"] for lv in m.get("supported_reasoning_levels") or []]
    if not efforts:
        raise SystemExit(f"{m['slug']}: 카탈로그에 추론 강도 목록이 없어 규칙을 적용할 수 없음")
    return {
        "context_tokens": m["context_window"],
        "input_modalities": sorted(m.get("input_modalities") or []),
        # 카탈로그의 모든 항목이 셸 도구 유형을 가진다.
        "supports_tools": True,
        "supports_reasoning": True,
        # 광고하는 강도에 none 이 없으므로 끌 수 없는 것으로 다룬다.
        "reasoning_mandatory": "none" not in efforts,
        "supported_efforts": efforts,
        # 구독 한도에서 차감되며 토큰 단가 구간이 없다.
        "long_context_surcharge_tokens": None,
        "free": False,
        # 이 모델을 쓸 수 있는 ChatGPT 플랜. 사용자 맞춤 선택(core/selection.py)이 읽는다.
        "plans": sorted(m.get("available_in_plans") or []),
    }


def models_in_specs(path):
    """명세에 쓰인 (채널, 모델) 쌍을 순서대로, 중복 없이 돌려준다."""
    out = []
    for s in jsonio.load_path(path):
        channel = s.get("channel")
        if channel not in CHANNELS:
            raise SystemExit(f"{s['name']}: 알 수 없는 채널 {channel!r}")
        if (channel, s["model"]) not in out:
            out.append((channel, s["model"]))
    return out


def _fetch(client, url, path):
    if path:
        raw = pathlib.Path(path).read_bytes()
        return raw, {"file": pathlib.Path(path).name, "sha256": hashlib.sha256(raw).hexdigest()}
    return _http.get_bytes(client, url), {"url": url}


def load_sources(wanted, models_json, codex_catalog, claude_caps, timeout):
    """필요한 채널의 원본만 읽는다. {채널: (모델 사전, 출처)}"""
    channels = {c for c, _ in wanted}
    out = {}
    with _http.new_client(timeout) as client:
        if "openrouter" in channels:
            raw, src = _fetch(client, MODELS_URL, models_json)
            out["openrouter"] = ({m["id"]: m for m in jsonio.loads(raw)["data"]}, src)
        if "chatgpt-plan" in channels:
            raw, src = _fetch(client, CODEX_CATALOG_URL, codex_catalog)
            # 숨김 항목(특수 프로그램용)은 일반 계정 경로로 쓰지 않는다.
            listed = {m["slug"]: m for m in jsonio.loads(raw)["models"] if m.get("visibility") == "list"}
            out["chatgpt-plan"] = (listed, src)
    if "claude-plan" in channels:
        doc = jsonio.load_path(claude_caps)
        out["claude-plan"] = (doc["models"], {"file": pathlib.Path(claude_caps).name,
                                              "collected_at": doc["collected_at"]})
    return out


EXTRACT = {"openrouter": extract_caps, "chatgpt-plan": extract_codex_caps, "claude-plan": dict}


def build(sources, wanted):
    missing = [f"{c}:{m}" for c, m in wanted if m not in sources[c][0]]
    if missing:
        raise SystemExit("원본 목록에 없는 모델: " + ", ".join(missing))
    return {m: EXTRACT[c](sources[c][0][m]) for c, m in sorted(wanted, key=lambda x: x[1])}


class Args(cliutil.Args):
    specs: FilePath
    out: pathlib.Path
    models_json: Optional[FilePath] = None
    codex_catalog: Optional[FilePath] = None
    claude_caps: FilePath
    collected_at: datetime.date
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    specs: Annotated[pathlib.Path, typer.Option(help="variant-specs.json 경로. 명세에 쓰인 모델만 수집")],
    out: Annotated[pathlib.Path, typer.Option(help="결과 JSON 저장 경로")],
    models_json: Annotated[Optional[pathlib.Path], typer.Option(help="미리 받은 OpenRouter /models 응답. 없으면 공개 API에서 받는다")] = None,
    codex_catalog: Annotated[Optional[pathlib.Path], typer.Option(help="미리 받은 Codex models.json. 없으면 공개 저장소에서 받는다")] = None,
    claude_caps: Annotated[pathlib.Path, typer.Option(help="Claude 구독 모델 능력 파일", show_default="core/spec/claude-plan-capabilities.json")] = CLAUDE_PLAN_CAPS,
    collected_at: Annotated[Optional[str], typer.Option(help="수집일 YYYY-MM-DD. 기본: 오늘")] = None,
    timeout: Annotated[int, typer.Option(help="요청 제한 시간(초)")] = 60,
):
    a = cliutil.parse_args(Args, specs=specs, out=out, models_json=models_json, codex_catalog=codex_catalog,
                           claude_caps=claude_caps,
                           collected_at=collected_at or datetime.date.today().isoformat(), timeout=timeout)
    wanted = models_in_specs(a.specs)
    sources = load_sources(wanted, a.models_json, a.codex_catalog, a.claude_caps, a.timeout)
    caps = build(sources, wanted)
    doc = {"schema": SCHEMA, "collected_at": a.collected_at.isoformat(),
           "source": {c: src for c, (_, src) in sorted(sources.items())}, "models": caps}
    a.out.write_text(jsonio.dumps(doc, indent=True, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {a.out}: {len(caps)} models, collected_at={a.collected_at.isoformat()}")


if __name__ == "__main__":
    app()
