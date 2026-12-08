#!/usr/bin/env python3
"""core 의 판정기와 능력 데이터를 routing-guard 플러그인 폴더로 복사한다.

플러그인은 설치되는 사본이라 저장소 밖에서 core/ 를 읽을 수 없다. 이 스크립트가 사본을 만들고,
--check 는 사본이 원본과 다르면 비정상 종료한다(파일은 건드리지 않는다).

  python adapters/hermes/sync_plugin.py          # 복사
  python adapters/hermes/sync_plugin.py --check  # 일치 여부만 검사
"""
import pathlib
import sys
from typing import Annotated

import typer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))  # 스크립트로 직접 실행해도 core 를 import 할 수 있게 한다

from core import cliutil  # noqa: E402

PLUGIN = ROOT / "adapters" / "hermes" / "plugin" / "routing-guard"
KIT = PLUGIN / "_kit"
# `hermes routing-kit ...` 명령이 실행하는 스크립트와 그 의존 파일. 저장소와 같은 상대 경로로 _kit/ 에 둔다.
# 스크립트는 자기 위치에서 ROOT 를 찾으므로 _kit 이 저장소 뿌리 역할을 한다.
KIT_FILES = (
    "core/__init__.py", "core/cliutil.py", "core/jsonio.py", "core/selection.py",
    "core/eligibility/__init__.py", "core/eligibility/rules.py",
    "core/catalog/__init__.py", "core/catalog/_http.py", "core/catalog/build_capabilities.py",
    "core/catalog/check_latest.py",
    "core/spec/variant-specs.json", "core/spec/model-capabilities.json",
    "adapters/__init__.py", "adapters/hermes/__init__.py", "adapters/hermes/export_model_map.py",
    "adapters/hermes/apply_model_map.py", "adapters/hermes/validate_installed.py",
    "adapters/hermes/configure_model_map.py",
    "adapters/hermes/model-map-proposal.json",
)
# (원본, 사본) 쌍. 한 원본이 가드용 사본과 _kit 사본 두 곳으로 가므로 사전이 아니라 쌍의 목록이다
# (사전이면 같은 원본 키가 겹쳐 가드 사본이 조용히 빠진다).
MAPPING = (
    (ROOT / "core" / "eligibility" / "rules.py", PLUGIN / "eligibility_rules.py"),
    (ROOT / "core" / "spec" / "model-capabilities.json", PLUGIN / "capabilities.json"),
    *((ROOT / f, KIT / f) for f in KIT_FILES),
)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    check: Annotated[bool, typer.Option("--check", help="복사하지 않고 일치 여부만 검사")] = False,
):
    drift = []
    for src, dst in MAPPING:
        want = src.read_bytes()
        have = dst.read_bytes() if dst.exists() else None
        if have == want:
            continue
        drift.append(dst.relative_to(ROOT).as_posix())
        if not check:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(want)
    # 원본에서 빠진 파일이 _kit 에 남으면 설치본이 낡은 코드를 실행하므로 지운다.
    expected = {dst for _, dst in MAPPING}
    for stray in sorted(p for p in KIT.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                        and p not in expected) if KIT.exists() else []:
        drift.append(stray.relative_to(ROOT).as_posix() + " (stray)")
        if not check:
            stray.unlink()
    if check:
        if drift:
            print("DRIFT:", *drift, sep="\n  ")
            raise typer.Exit(1)
        print("OK: 플러그인 사본이 core 와 일치")
        return
    print("updated:" if drift else "already in sync", *drift, sep="\n  " if drift else "")


if __name__ == "__main__":
    app()
