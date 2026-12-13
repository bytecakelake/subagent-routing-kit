#!/usr/bin/env python3
"""경로에 고정한 모델 ID 보다 새 버전이 같은 계열에 나왔는지, 또는 고정 모델이 목록에서 사라졌는지 검사한다.

공급자는 "항상 최신" 별칭을 주지 않으므로(Claude ID 는 모두 고정 스냅샷, Codex 의 latest 슬러그는 특수
프로그램용 숨김 항목), 경로는 정확한 ID 로 고정하고 이 검사로 갱신 시점을 알아낸다. 경로는 고치지 않는다.
입력은 경로 레코드 목록(core/routes.py)이다.

계열은 모델 ID 에서 버전 숫자만 뺀 나머지(앞부분과 뒷부분)다. 예: gpt-6.2-sol -> gpt-{v}-sol.
채널별 비교 대상:
- openrouter: OpenRouter 공개 모델 목록.
- chatgpt-plan: Codex 공개 카탈로그 중 목록에 보이고 --chatgpt-plan 플랜에서 쓸 수 있는 모델.
- claude-plan: OpenRouter 의 anthropic/claude-* 목록을 Claude 고정 ID 형식으로 바꿔 비교한다.

종료 코드: 0 = 모두 최신, 1 = 새 버전 또는 사라진 모델이 있음(정기 실행에서 알림 조건).

\b
python core/catalog/check_latest.py --routes routes.json
python core/catalog/check_latest.py --routes routes.json --models-json models.json --codex-catalog codex.json --json-out report.json
"""
import pathlib
import re
import sys
from typing import Annotated, Optional

import typer
from pydantic import Field, FilePath

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import cliutil, jsonio  # noqa: E402
from core.catalog import _http  # noqa: E402
from core.catalog.build_capabilities import CODEX_CATALOG_URL, MODELS_URL  # noqa: E402

_VERSIONED = re.compile(r"^(?P<pre>.*?)(?P<ver>\d+(?:\.\d+)*)(?P<suf>(?:-[a-z][a-z0-9-]*)?(?::[a-z]+)?)$")
_CLAUDE_NATIVE = re.compile(r"^claude-(?P<fam>[a-z]+)-(?P<major>\d+)(?:-(?P<minor>\d+))?$")
_CLAUDE_GATEWAY = re.compile(r"^anthropic/claude-(?P<fam>[a-z]+)-(?P<major>\d+)(?:\.(?P<minor>\d+))?$")


def family(model):
    """(계열 키, 버전 튜플). 버전을 찾지 못하면 None."""
    m = _CLAUDE_NATIVE.match(model)
    if m:
        ver = (int(m["major"]),) + ((int(m["minor"]),) if m["minor"] else ())
        return f"claude-{m['fam']}-{{v}}", ver
    m = _VERSIONED.match(model)
    if not m:
        return None
    return m["pre"] + "{v}" + m["suf"], tuple(int(x) for x in m["ver"].split("."))


def claude_native_ids(gateway_ids):
    """anthropic/claude-sonnet-5.5 -> claude-sonnet-5-5. Claude 가 아닌 ID 는 버린다."""
    out = []
    for i in gateway_ids:
        m = _CLAUDE_GATEWAY.match(i)
        if m:
            out.append(f"claude-{m['fam']}-{m['major']}" + (f"-{m['minor']}" if m["minor"] else ""))
    return out


def candidates(openrouter_ids, codex_catalog, chatgpt_plan):
    """채널별 비교 대상 ID 집합."""
    codex = {m["slug"] for m in codex_catalog["models"]
             if m.get("visibility") == "list" and chatgpt_plan in (m.get("available_in_plans") or [chatgpt_plan])}
    return {"openrouter": set(openrouter_ids), "chatgpt-plan": codex,
            "claude-plan": set(claude_native_ids(openrouter_ids))}


def check(routes, pool):
    """모델마다 상태를 매긴다: latest / newer / missing / unparsed. 키트가 모르는 채널은 건너뛴다."""
    report, seen = [], set()
    for s in routes:
        key = (s.get("channel"), s["model"])
        if key in seen or s.get("channel") not in pool:
            continue
        seen.add(key)
        names = [x["name"] for x in routes if (x.get("channel"), x["model"]) == key]
        ids = pool[s["channel"]]
        row = {"routes": names, "channel": s["channel"], "model": s["model"], "newer": []}
        fam = family(s["model"])
        if fam is None:
            row["status"] = "unparsed"
        else:
            row["newer"] = sorted((i for i in ids if (f := family(i)) and f[0] == fam[0] and f[1] > fam[1]),
                                  key=lambda i: family(i)[1], reverse=True)
            # claude-plan 은 게이트웨이 목록으로 존재를 추정할 뿐이라 사라짐은 판정하지 않는다.
            if s["channel"] != "claude-plan" and s["model"] not in ids:
                row["status"] = "missing"
            else:
                row["status"] = "newer" if row["newer"] else "latest"
        report.append(row)
    return report


def render(report):
    lines = []
    for r in report:
        head = f"[{r['status']}] {r['channel']}:{r['model']} ({', '.join(r['routes'])})"
        if r["newer"]:
            head += " -> " + ", ".join(r["newer"])
        lines.append(head)
    return "\n".join(lines)


def run(routes, chatgpt_plan="plus", models_json=None, codex_catalog=None, timeout=60):
    """원본을 받아 검사하고 결과를 출력한 뒤 보고서를 돌려준다."""
    with _http.new_client(timeout) as client:
        raw_or = pathlib.Path(models_json).read_bytes() if models_json else _http.get_bytes(client, MODELS_URL)
        raw_cx = pathlib.Path(codex_catalog).read_bytes() if codex_catalog else _http.get_bytes(client, CODEX_CATALOG_URL)
    pool = candidates([m["id"] for m in jsonio.loads(raw_or)["data"]], jsonio.loads(raw_cx), chatgpt_plan)
    report = check(routes, pool)
    print(render(report))
    print(f"\n{len(report)} models checked, {len(needs_attention(report))} need attention")
    return report


def needs_attention(report):
    return [r for r in report if r["status"] in ("newer", "missing")]


class Args(cliutil.Args):
    routes: FilePath
    models_json: Optional[FilePath] = None
    codex_catalog: Optional[FilePath] = None
    chatgpt_plan: str = Field(min_length=1)
    json_out: Optional[pathlib.Path] = None
    timeout: int = Field(gt=0)


app = cliutil.make_app()


@app.command(help=__doc__)
def main(
    routes: Annotated[pathlib.Path, typer.Option(help="경로 레코드 목록 JSON")],
    models_json: Annotated[Optional[pathlib.Path], typer.Option(help="미리 받은 OpenRouter /models 응답")] = None,
    codex_catalog: Annotated[Optional[pathlib.Path], typer.Option(help="미리 받은 Codex models.json")] = None,
    chatgpt_plan: Annotated[str, typer.Option(help="ChatGPT 플랜 이름(Codex 카탈로그의 available_in_plans 값)")] = "plus",
    json_out: Annotated[Optional[pathlib.Path], typer.Option(help="보고서를 JSON 으로도 저장")] = None,
    timeout: Annotated[int, typer.Option(help="요청 제한 시간(초)")] = 60,
):
    a = cliutil.parse_args(Args, routes=routes, models_json=models_json, codex_catalog=codex_catalog,
                           chatgpt_plan=chatgpt_plan, json_out=json_out, timeout=timeout)
    report = run(jsonio.load_path(a.routes), a.chatgpt_plan, a.models_json, a.codex_catalog, a.timeout)
    if a.json_out:
        a.json_out.write_text(jsonio.dumps(report, indent=True) + "\n", encoding="utf-8")
    if needs_attention(report):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
