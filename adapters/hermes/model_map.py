"""Hermes 의 delegation.backends.model_map 을 읽고 검사한다.

모델맵의 원본은 사용자의 Hermes 설정 그 자체다. 사용자가 config.yaml 을 직접 고치든, 에이전트가
`hermes routing-kit apply` 나 `hermes config set` 으로 고치든 같은 검사(problems)를 거친다.
능력 정보는 플러그인 데이터 폴더에 둔다.

- capabilities.json: `hermes routing-kit check` 가 맵에 쓰인 모델만 원본에서 수집해 쓴다.
- capabilities.local.json: 키트가 수집할 수 없는 공급자의 모델을 사용자가(또는 에이전트가) 직접 적는다.
  형식은 같고({"models": {모델: 능력}}), 수집한 값보다 우선한다.
"""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import jsonio  # noqa: E402
from core.routes import route_problems  # noqa: E402

# Hermes 공급자 -> 키트 채널. 구독 채널은 계정 OAuth 로 플랜 한도에서 차감된다.
# claude-plan 은 공식 claude CLI 를 거쳐 Claude 플랜 한도를 쓰는 DirectSDK 플러그인이다.
PROVIDER_CHANNELS = {
    "openrouter": "openrouter",
    "openai-codex": "chatgpt-plan",
    "claude-subscription-directsdk-experimental": "claude-plan",
}
#: 설치된 advanced-delegation 플러그인의 검증 규칙(store.py::validate_route)과 model_map.py 가 읽는 키.
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"})
SERVICE_TIERS = frozenset({"", "normal", "fast", "ultrafast"})
KEYS = frozenset({"name", "description", "provider", "model", "base_url", "api_key", "api_mode",
                  "reasoning_effort", "service_tier", "fallback_providers"})
BUNDLED_CAPS = ROOT / "core" / "spec" / "model-capabilities.json"
COLLECTED = "capabilities.json"
LOCAL = "capabilities.local.json"
PLUGIN_NAME = "routing-guard"


def config_path(explicit=None):
    """config.yaml 위치: --config, HERMES_HOME, %LOCALAPPDATA%\\hermes, ~/.hermes 순."""
    if explicit:
        return pathlib.Path(explicit)
    home = os.environ.get("HERMES_HOME")
    if home:
        return pathlib.Path(home) / "config.yaml"
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return pathlib.Path(local) / "hermes" / "config.yaml"
    return pathlib.Path.home() / ".hermes" / "config.yaml"


def data_dir(explicit=None, cfg=None):
    """능력 정보를 두는 플러그인 데이터 폴더. 플러그인을 업데이트해도 남고 프로필을 따른다."""
    if explicit:
        return pathlib.Path(explicit)
    env = os.environ.get("ROUTING_KIT_DATA")
    if env:
        return pathlib.Path(env)
    return pathlib.Path(cfg or config_path()).parent / "plugin-data" / PLUGIN_NAME


def _yaml_load(text):
    # Hermes 안에서는 Hermes 의 YAML 모듈을, 저장소 개발 환경에서는 PyYAML 을 쓴다(새 의존성을 두지 않는다).
    try:
        import hermes_yaml as yaml
    except ImportError:
        import yaml
    return yaml.safe_load(text)


def read_map(cfg):
    """설정 파일에서 (backend, options, default). 맵이 없으면 빈 목록."""
    doc = _yaml_load(pathlib.Path(cfg).read_text(encoding="utf-8")) or {}
    dep = doc.get("delegation") or {}
    block = (dep.get("backends") or {}).get("model_map") or {}
    return str(dep.get("backend") or ""), list(block.get("options") or []), block.get("default")


def to_routes(options):
    """Hermes 옵션을 경로 레코드(core/routes.py)로. 모르는 공급자의 채널은 None."""
    out = []
    for o in options:
        out.append({
            "name": o.get("name"), "channel": PROVIDER_CHANNELS.get(o.get("provider")), "model": o.get("model"),
            "reasoning_effort": o.get("reasoning_effort"), "service_tier": o.get("service_tier"),
            "description": o.get("description") or "",
            "fallbacks": [{"channel": PROVIDER_CHANNELS.get(f.get("provider")), "model": f.get("model")}
                          for f in o.get("fallback_providers") or () if isinstance(f, dict)],
        })
    return out


def hermes_problems(options, default):
    """설치된 Hermes 가 조용히 건너뛰거나 거부하거나 뜻과 다르게 읽을 옵션."""
    errs = []
    for o in options:
        name = o.get("name")
        if not isinstance(name, str) or not NAME_RE.match(name):
            errs.append(f"{name!r}: 이름은 영숫자로 시작하고 영숫자·'.'·'_'·'-' 만, 64자 이하")
        extra = set(o) - KEYS
        if extra:
            errs.append(f"{name}: model_map 이 읽지 않는 키 {sorted(extra)}")
        if not str(o.get("model") or "").strip():
            errs.append(f"{name}: model 없음")
        if not (str(o.get("provider") or "").strip() or str(o.get("base_url") or "").strip()):
            errs.append(f"{name}: provider 또는 base_url 이 필요함")
        effort = o.get("reasoning_effort")
        if effort not in (None, "") and effort not in EFFORTS:
            errs.append(f"{name}: 추론 강도 {effort!r} 는 Hermes 값이 아님({', '.join(sorted(EFFORTS))})")
        tier = o.get("service_tier")
        if tier is not None and tier not in SERVICE_TIERS:
            errs.append(f"{name}: 속도 단계 {tier!r} 는 normal/fast/ultrafast 중 하나여야 함")
        fb = o.get("fallback_providers", None)
        if fb is None:
            # 키가 없으면 상위 delegation.fallback_providers 를 물려받아, 아무도 고르지 않은 대체가 조용히 생긴다.
            errs.append(f"{name}: fallback_providers 를 적어야 함(대체가 없으면 []). 없으면 상위 설정을 물려받음")
        elif not isinstance(fb, list) or not all(isinstance(f, dict) and f.get("provider") and f.get("model") for f in fb):
            errs.append(f"{name}: fallback_providers 는 {{provider, model}} 항목의 리스트여야 함")
    if not options:
        errs.append("모델맵에 경로가 없음")
    return errs


def load_caps_doc(data=None):
    """판정용 능력 정보: 동봉 스냅샷 < 수집한 값 < 사용자가 적은 값. {모델: 능력}"""
    merged = {}
    for path in (BUNDLED_CAPS, *((pathlib.Path(data) / n) for n in (COLLECTED, LOCAL) if data)):
        if pathlib.Path(path).is_file():
            merged.update(jsonio.load_path(path).get("models") or {})
    return merged


def problems(options, default, caps_doc):
    """설정에 넣어도 되는지. 문제 문장 목록(비면 통과)."""
    errs = hermes_problems(options, default)
    if errs:
        return errs  # 형식이 틀린 맵에는 내용 규칙을 적용할 수 없다
    return route_problems(to_routes(options), default, caps_doc)
