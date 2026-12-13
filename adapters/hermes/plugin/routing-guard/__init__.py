"""routing-guard: delegate_task 실행 전에 경로 자격을 하드 규칙으로 검사한다.

`pre_tool_call` 훅에서 delegate_task 호출을 가로채, 선택된 경로가 core/eligibility 규칙을
통과하는지 확인하고 위반이면 ``{"action": "block", "message": ...}`` 로 실행을 막는다.
판정 로직은 guard.py(순수 로직)에 있고, 이 파일은 Hermes 연결만 담당한다.

모델 능력 정보는 세 곳을 겹쳐 읽는다(뒤가 우선): 플러그인에 동봉한 capabilities.json, 플러그인 데이터 폴더의
capabilities.json(`hermes routing-kit check` 가 지금 맵의 모델로 수집), 같은 폴더의 capabilities.local.json
(키트가 수집할 수 없는 공급자의 모델을 직접 적는 곳).

설정은 ``plugins.entries.routing-guard.settings`` 아래에 둔다.
  strict_unknown_model: true   # 능력 정보에 없는 모델도 차단(기본). false 면 경고만 남기고 통과
  capabilities_path: ""        # 지정하면 동봉 파일 대신 이 파일을 바탕으로 쓴다
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CAPS = {"key": None, "data": {}}
PLUGIN_NAME = "routing-guard"


def _load_caps(paths):
    """있는 파일만 차례로 겹쳐 ModelCaps 로 바꾼다(뒤가 우선). 어느 파일이든 바뀌면 다시 읽는다."""
    from . import eligibility_rules as rules

    present = [p for p in paths if p.is_file()]
    key = tuple((str(p), p.stat().st_mtime) for p in present)
    if _CAPS["key"] != key:
        merged = {}
        for p in present:
            merged.update(json.loads(p.read_text(encoding="utf-8")).get("models") or {})
        _CAPS["data"] = {m: rules.ModelCaps.from_dict(m, d) for m, d in merged.items()}
        _CAPS["key"] = key
    return _CAPS["data"]


def _data_dir():
    try:
        from plugins.plugin_storage import plugin_data_dir

        return Path(plugin_data_dir(PLUGIN_NAME))
    except Exception:  # 데이터 폴더를 모르는 Hermes 에서는 동봉 파일만 쓴다
        return None


def register(ctx) -> None:
    from .guard import TOOL, guard_call

    try:
        strict = bool(ctx.get_config("strict_unknown_model", True))
        configured = str(ctx.get_config("capabilities_path", "") or "").strip()
    except Exception:  # 설정 조회가 실패해도 기본값으로 동작한다
        strict, configured = True, ""
    base = Path(configured) if configured and Path(configured).is_file() else _DIR / "capabilities.json"
    data = _data_dir()
    caps_paths = [base] + ([data / "capabilities.json", data / "capabilities.local.json"] if data else [])

    def _caps():
        return _load_caps(caps_paths)

    def _pre_tool_call(tool_name, args=None, **kwargs):
        if tool_name != TOOL:
            return None
        try:
            from hermes_cli.config import load_config_readonly

            config = load_config_readonly() or {}
            message = guard_call(args or {}, config, _caps(), strict=strict)
        except Exception:
            # 가드 버그로 모든 위임을 막는 것이 더 위험하므로 통과시키고 크게 남긴다.
            logger.warning("routing-guard: 검사에 실패해 이번 호출을 통과시킵니다", exc_info=True)
            return None
        if message:
            logger.warning("routing-guard: delegate_task 차단\n%s", message)
            return {"action": "block", "message": message}
        return None

    ctx.register_hook("pre_tool_call", _pre_tool_call)
    logger.info("routing-guard 활성 (strict_unknown_model=%s, capabilities=%s)", strict, caps_paths)
    # `hermes routing-kit ...` 명령. 이 기능이 없는 Hermes 에서도 가드는 계속 동작해야 한다.
    if hasattr(ctx, "register_cli_command"):
        from .cli import register as register_cli

        register_cli(ctx)
    # 모델맵 큐레이션 스킬. 읽기 전용이며 `routing-guard:model-map` 으로 불러온다.
    skill = _DIR / "skills" / "model-map" / "SKILL.md"
    if hasattr(ctx, "register_skill") and skill.is_file():
        ctx.register_skill("model-map", skill,
                           description="Use when building or changing the subagent model map. Curate, check, apply.")
