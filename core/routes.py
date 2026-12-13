"""사용자 경로 맵 검사. 표준 라이브러리만 쓴다.

저장소는 경로 목록을 내놓지 않는다. 사용자가(또는 사용자 대신 에이전트가) 호스트 설정에서 직접 경로를
고르고, 여기 검사는 그렇게 고른 맵이 안전하게 도는지만 판정한다. 어댑터가 호스트 설정을 경로 레코드로 바꾼다.

    {"name": str, "channel": "openrouter" | "chatgpt-plan" | "claude-plan" | None,
     "model": str, "reasoning_effort": str | None, "service_tier": str | None,
     "description": str, "fallbacks": [{"channel": ..., "model": ...}, ...]}

channel 이 None 이면 키트가 모르는 공급자다. 하드 규칙은 그대로 적용하지만 과금·대체 규칙은 판정하지 못한다.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping

from core.eligibility import ModelCaps, Route, Task, evaluate

METERED = "openrouter"
PLAN_CHANNELS = ("chatgpt-plan", "claude-plan")
CHANNELS = (METERED, *PLAN_CHANNELS)
# 설명에 적을 수 있는 모델 티어. 라우팅 정책이 작업 티어를 이 값에 대응시킨다.
MODEL_TIERS = ("Low", "Mid", "Frontier", "Multimodal", "Free")
# 설명은 "tier=...; reasoning=...; speed=...; billing=..." 로 끝난다. 부모는 이 필드로 경로를 고르므로
# 실제로 도는 설정과 같아야 한다.
_FIELD = re.compile(r"\b(tier|reasoning|speed|billing)=([^;]*?)(?=;|\.?\s*$)")
FALLBACK_WORDS = ("fallback", "대체")


def billing_of(channel):
    if channel == METERED:
        return "metered"
    return "plan quota" if channel in PLAN_CHANNELS else None


def description_fields(description: str) -> dict:
    return {k: v.strip() for k, v in _FIELD.findall(description or "")}


def description_problems(route: Mapping, caps_doc: Mapping) -> list:
    """경로 하나의 설명 문제. 부모가 보는 것은 설명뿐이다."""
    name, desc = route["name"], route.get("description") or ""
    errs = []
    fields = description_fields(desc)
    tier = fields.get("tier")
    if tier not in MODEL_TIERS:
        errs.append(f"{name}: 설명에 tier=<{'|'.join(MODEL_TIERS)}> 가 필요함 (지금 {tier!r})")
    if fields.get("reasoning") != (route.get("reasoning_effort") or None):
        errs.append(f"{name}: 설명의 reasoning={fields.get('reasoning')!r} 가 실제 강도 "
                    f"{route.get('reasoning_effort')!r} 와 다름")
    want = billing_of(route.get("channel"))
    if want and fields.get("billing") != want:
        errs.append(f"{name}: 설명의 billing={fields.get('billing')!r} 가 채널의 과금({want})과 다름")
    if tier == "Free" and not (caps_doc.get(route["model"]) or {}).get("free"):
        errs.append(f"{name}: 무료가 아닌 모델에 tier=Free")
    if any(w in desc.lower() for w in FALLBACK_WORDS):
        errs.append(f"{name}: 설명에 대체(fallback)를 적지 않음. 대체는 실행 설정일 뿐임")
    return errs


def fallback_problems(routes: Iterable[Mapping], caps_doc: Mapping) -> list:
    """구독 경로의 대체는 다른 구독의 모델만 가리킨다.

    같은 구독은 한도를 나눠 쓰므로 넘어가도 소용없고, 종량제로 넘어가면 사용자가 고르지 않은 돈이 조용히
    나간다. 호스트는 넘어갈 때 원래 경로의 추론 강도를 쓰므로 대체 모델도 그 강도를 받아야 한다.
    """
    errs = []
    for r in routes:
        targets = list(r.get("fallbacks") or ())
        if not targets:
            continue
        name, channel = r["name"], r.get("channel")
        if channel not in PLAN_CHANNELS:
            errs.append(f"{name}: 대체는 구독 경로에만 둔다 (채널 {channel!r})")
            continue
        for t in targets:
            tc, tm = t.get("channel"), t.get("model")
            if tc not in PLAN_CHANNELS:
                errs.append(f"{name}: 대체 {tm} 가 구독 채널이 아님 ({tc!r})")
                continue
            if tc == channel:
                errs.append(f"{name}: 대체 {tm} 가 같은 구독({tc})이라 한도를 나눠 씀")
            caps = caps_doc.get(tm)
            if caps is None:
                errs.append(f"{name}: 대체 모델 {tm} 의 능력 정보가 없음")
            elif r.get("reasoning_effort") not in (caps.get("supported_efforts") or ()):
                errs.append(f"{name}: 대체 모델 {tm} 가 추론 강도 {r.get('reasoning_effort')!r} 를 지원하지 않음")
    return errs


def route_problems(routes: list, default, caps_doc: Mapping) -> list:
    """맵의 모든 문제. 비어 있으면 실행해도 안전하다."""
    errs = []
    names = [r["name"] for r in routes]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        errs.append(f"경로 이름 중복: {', '.join(dupes)}")
    if default not in names:
        errs.append(f"기본 경로 {default!r} 가 맵에 없음")
    for r in routes:
        errs += description_problems(r, caps_doc)
    errs += fallback_problems(routes, caps_doc)
    caps = {m: ModelCaps.from_dict(m, d) for m, d in caps_doc.items()}
    rule_routes = [Route(r["name"], r["model"], r.get("reasoning_effort"), r.get("service_tier")) for r in routes]
    d = evaluate(Task("map-check", needs_tools=True), rule_routes, caps, registered=names)
    for name, reasons in d.rejected.items():
        errs.append(f"{name}: 하드 규칙 위반 {list(reasons)}")
    return errs


def wanted_models(routes: Iterable[Mapping]) -> list:
    """맵이 쓰는 (채널, 모델) 쌍. 대체 대상까지 넣고, 순서를 지키며 중복 없이."""
    out = []
    for r in routes:
        pairs = [(r.get("channel"), r["model"])] + [(t.get("channel"), t.get("model")) for t in r.get("fallbacks") or ()]
        for pair in pairs:
            if pair not in out:
                out.append(pair)
    return out
