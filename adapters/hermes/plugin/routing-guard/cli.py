"""`hermes routing-kit ...` 명령. 표준 라이브러리만 쓴다(플러그인이 로드될 때 의존성이 아직 없을 수 있다).

각 하위 명령은 플러그인 폴더의 _kit/ 사본에 있는 저장소 스크립트를 Hermes 와 같은 파이썬으로 실행한다.
별도 프로세스로 띄워 `core`·`adapters` 같은 일반적인 이름이 Hermes 프로세스의 import 경로를 더럽히지 않게 한다.
하위 명령 뒤의 인자는 그대로 스크립트에 넘긴다(`--help` 포함).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

NAME = "routing-kit"
KIT = Path(__file__).resolve().parent / "_kit"
REQUIRED = ("orjson", "httpx", "pydantic", "typer")
COMMANDS = {
    "apply": ("adapters/hermes/apply_model_map.py",
              "모델맵 제안을 설정에 적용 (인자 없으면 검증만, --apply 로 실제 적용)"),
    "check-latest": ("core/catalog/check_latest.py",
                     "고정 모델보다 새 버전이 나왔거나 사라진 모델이 있는지 점검"),
    "validate": ("adapters/hermes/validate_installed.py",
                 "설치된 Hermes 가 모델맵 제안을 의도대로 읽는지 검사 (추론 호출 없음)"),
}


def _hermes_home() -> str | None:
    try:
        from hermes_constants import get_hermes_home
        return str(get_hermes_home())
    except Exception:
        return os.environ.get("HERMES_HOME")


def missing_dependencies() -> list[str]:
    return [m for m in REQUIRED if importlib.util.find_spec(m) is None]


def build_argv(command: str, rest: list[str], home: str | None) -> list[str]:
    script = KIT / COMMANDS[command][0]
    argv = [sys.executable, str(script), *rest]
    # validate 는 Hermes 홈이 필요하다. 지금 프로필의 홈을 기본값으로 준다.
    if command == "validate" and home and not any(a == "--hermes-home" or a.startswith("--hermes-home=") for a in rest):
        argv += ["--hermes-home", home]
    return argv


def child_env(home: str | None) -> dict:
    env = dict(os.environ)
    if home:
        env["HERMES_HOME"] = home  # 스크립트와 그 안에서 부르는 `hermes` 가 같은 프로필을 보게 한다
    env["PYTHONUTF8"] = "1"  # Windows 콘솔에서 한국어 출력이 깨지지 않게 한다
    return env


def doctor() -> int:
    ok = True
    missing = missing_dependencies()
    if missing:
        ok = False
        print(f"의존성 없음: {', '.join(missing)}")
        print("  `hermes plugins enable routing-guard` 를 다시 실행해 의존성 준비에 동의하십시오.")
    else:
        print(f"의존성: {', '.join(REQUIRED)} 모두 있음")
    absent = [rel for rel, _ in COMMANDS.values() if not (KIT / rel).is_file()]
    if absent:
        ok = False
        print("스크립트 사본 없음:", *absent, sep="\n  ")
    else:
        print(f"스크립트 사본: {KIT}")
    print(f"Hermes 홈: {_hermes_home() or '(알 수 없음)'}")
    return 0 if ok else 1


def setup(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="routing_kit_command", metavar="<command>")
    for name, (_, help_text) in COMMANDS.items():
        # 인자를 해석하지 않고 그대로 스크립트(typer)에 넘긴다. argparse 는 '-' 로 시작하는 첫 인자를
        # 옵션으로 보고 REMAINDER 에 넣지 않으므로(그러면 --help·--apply 가 "알 수 없는 인자"가 된다),
        # 이 단계의 옵션 접두사를 쓰이지 않는 문자로 바꾼다. --help 도 스크립트의 실제 옵션 설명으로 간다.
        p = sub.add_parser(name, help=help_text, add_help=False, prefix_chars="\0")
        p.add_argument("rest", nargs=argparse.REMAINDER)
    sub.add_parser("doctor", help="의존성과 스크립트 사본이 갖춰졌는지 확인")
    parser.set_defaults(routing_kit_parser=parser)


def handle(args) -> int:
    command = getattr(args, "routing_kit_command", None)
    if command is None:
        args.routing_kit_parser.print_help()
        return 0
    if command == "doctor":
        return doctor()
    missing = missing_dependencies()
    if missing:
        print(f"필요한 패키지가 없습니다: {', '.join(missing)}. `hermes {NAME} doctor` 를 참고하십시오.",
              file=sys.stderr)
        return 1
    home = _hermes_home()
    return subprocess.run(build_argv(command, list(args.rest), home), env=child_env(home)).returncode


def register(ctx) -> None:
    ctx.register_cli_command(
        name=NAME,
        help="subagent-routing-kit: 모델맵 적용, 최신 모델 점검, 설치본 검사",
        description="subagent-routing-kit 의 저장소 스크립트를 Hermes 명령으로 실행합니다.\n"
                    "예: hermes routing-kit apply            (검증만)\n"
                    "    hermes routing-kit apply --apply    (백업 후 적용)\n"
                    "    hermes routing-kit check-latest",
        setup_fn=setup,
        handler_fn=handle,
    )
