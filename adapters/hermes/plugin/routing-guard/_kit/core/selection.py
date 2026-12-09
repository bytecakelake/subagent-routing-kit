"""사용자 맞춤 경로 선택과 대체(폴백) 검사. 표준 라이브러리만 쓴다.

명세(variant-specs.json)는 후보 전체다. 사용자가 가진 구독과 플랜, 종량제 허용 여부에 따라 쓸 수 있는
경로만 골라 낸다. 대체는 사용자가 켤 때만 둔다(기본은 끔). 구독 경로의 대체는 다른 구독의 경로만 가리킨다. 같은 구독 안에서 바꾸면 한도를
나누어 쓰므로 소용이 없고, 종량제로 넘어가면 구독만 쓰려는 뜻과 어긋난다.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional

METERED = "openrouter"
# 채널 -> 사용자 설정에서 플랜 이름을 읽는 키
PLAN_CHANNELS = {"chatgpt-plan": "chatgpt", "claude-plan": "claude"}
DEFAULT_CANDIDATES = ("M-Haiku-Balanced", "M-Terra-Balanced", "M-Haiku-Quick", "M-Terra-Quick")


def fallback_problems(specs: Iterable[Mapping], caps: Mapping) -> list:
    """명세의 fallback_routes 가 규칙을 지키는지. 문제 문장 목록(비면 통과)."""
    specs = list(specs)
    by_name = {s["name"]: s for s in specs}
    errs = []
    for s in specs:
        targets = list(s.get("fallback_routes") or ())
        if not targets:
            continue
        if s["channel"] not in PLAN_CHANNELS:
            errs.append(f"{s['name']}: 종량제 경로에는 대체를 두지 않음")
            continue
        for t in targets:
            target = by_name.get(t)
            if target is None:
                errs.append(f"{s['name']}: 대체 경로 {t!r} 가 명세에 없음")
                continue
            if target["channel"] not in PLAN_CHANNELS:
                errs.append(f"{s['name']}: 구독 경로가 종량제 경로 {t} 로 넘어감")
            elif target["channel"] == s["channel"]:
                errs.append(f"{s['name']}: 같은 구독({s['channel']})으로 넘어가면 한도를 나누어 써서 소용없음")
            efforts = (caps.get(target["model"]) or {}).get("supported_efforts") or ()
            if s.get("reasoning_effort") not in efforts:
                errs.append(f"{s['name']}: 대체 모델 {target['model']} 가 추론 강도 "
                            f"{s.get('reasoning_effort')} 를 지원하지 않음")
    return errs


def _available(spec: Mapping, caps: Mapping, profile: Mapping) -> Optional[str]:
    """쓸 수 없으면 이유, 쓸 수 있으면 None."""
    channel = spec["channel"]
    if spec["name"] in set(profile.get("exclude") or ()):
        return "사용자가 제외함"
    if channel == METERED:
        return None if profile.get("metered", True) else "종량제를 쓰지 않음"
    key = PLAN_CHANNELS.get(channel)
    plan = profile.get(key) if key else None
    if not plan:
        return f"{key} 구독 없음"
    plans = (caps.get(spec["model"]) or {}).get("plans") or ()
    if plan not in plans:
        return f"{key} {plan} 플랜에서 쓸 수 없는 모델"
    return None


def select(specs: Iterable[Mapping], caps: Mapping, profile: Mapping):
    """(고른 명세 목록, 기본 경로 이름, {버린 경로: 이유}). 고른 명세의 대체는 남은 경로만 가리킨다."""
    chosen, dropped = [], {}
    for s in specs:
        why = _available(s, caps, profile)
        if why:
            dropped[s["name"]] = why
        else:
            chosen.append(dict(s))
    names = {s["name"] for s in chosen}
    for s in chosen:
        kept = [t for t in s.get("fallback_routes") or () if t in names] if profile.get("fallback", False) else []
        if kept:
            s["fallback_routes"] = kept
        else:
            s.pop("fallback_routes", None)
    want = profile.get("default")
    if want:
        if want not in names:
            raise ValueError(f"기본 경로 {want!r} 를 쓸 수 없음: {dropped.get(want, '명세에 없음')}")
        default = want
    else:
        default = next((n for n in DEFAULT_CANDIDATES if n in names), chosen[0]["name"] if chosen else None)
    if default is None:
        raise ValueError("쓸 수 있는 경로가 하나도 없음")
    return chosen, default, dropped
