# 개발 가이드

저장소를 직접 고치거나 스크립트를 돌릴 때 필요한 내용입니다. 일반 사용자는 루트 `README.md` 의 플러그인 설치만으로 충분합니다.

## 구성

```text
core/                         에이전트 중립 (종속 용어 금지, 자동 검사)
  spec/                       변형 명세, 티어 분류, 비용 데이터, 출력 계약 스키마(output-contract.schema.json)
  policy/                     운영 정책, 라우팅 정책, 작업 계약 양식
  catalog/                    OpenRouter 엔드포인트 조회, 채널별 모델 능력 수집, 최신 모델 점검
  eligibility/                하드 규칙 판정기 (경로 자격, 쓰기 범위 충돌)
  contract/                   자식 보고(JSON)의 검증기 (pydantic, strict). 원본 계약은 spec/output-contract.schema.json
  selection.py                사용자의 구독·플랜·제외 목록으로 경로 선택
  jsonio.py                   JSON 읽기·쓰기 래퍼 (orjson). 표준 json 과의 차이를 한 곳에서 관리
  cliutil.py                  명령줄 공통: typer 앱 생성, pydantic 인자 검증 (오류는 종료 코드 2)
adapters/
  hermes/                     Hermes용 스킬, model_map 내보내기·적용·검사, routing-guard 플러그인, 동기화
  claude-code/                Claude Code 플러그인(Agent/Task PreToolUse 훅 + 정책 스킬), 네이티브 모델 능력 스냅샷
  codex/                      Codex 플러그인(로컬 마켓플레이스, spawn_agent PreToolUse 훅), 능력 스냅샷 수집, 동기화
bench/                        라이브러리 후보 측정 하네스
docs/                         설계, 조사 근거, 검증 기록
tests/                        단위 테스트 (unittest)
tools/                        저장소 검사 스크립트
```

## 환경

Python 3.13·3.14 에서 검증했습니다. 실행에는 `requirements.txt`(`orjson`, `httpx`, `pydantic`, `typer`)가, 테스트에는 `requirements-dev.txt` 가 필요합니다. 명령줄 스크립트는 모두 typer 로 만들었고, 값 검사(상호 배타, 의존 관계, 범위, 파일 존재)는 `core/cliutil.py` 의 pydantic 모델이 맡습니다. 판정기(`core/eligibility`)와 Hermes 안에서 실행되는 가드 훅은 표준 라이브러리만 씁니다.

Windows 에서 Hermes 와 함께 스크립트를 직접 돌릴 때는 Hermes 의 기본 파이썬으로 **저장소 밖에** 가상환경을 만드십시오. Hermes 실행 환경에 직접 `pip install` 하지 마십시오(플러그인 설치 때의 의존성 준비는 Hermes 가 관리하므로 괜찮습니다).

```powershell
$hpy = (Get-ChildItem "$env:LOCALAPPDATA\hermes\tools\python-3.14.9*\python.exe").FullName
& $hpy -m venv "$env:LOCALAPPDATA\rk-venv"
$py = "$env:LOCALAPPDATA\rk-venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
```

## 스크립트

```bash
# 모델 엔드포인트(가격, 지원 파라미터) 조회. 인증 키 불필요
python core/catalog/inspect_endpoints.py --from-specs core/spec/variant-specs.json --out endpoints.json
# 모델을 직접 지정할 때는 옵션을 반복합니다 (공백으로 이은 `--ids a b` 는 지원하지 않습니다)
python core/catalog/inspect_endpoints.py --ids openai/gpt-6-luna --ids nvidia/nemotron-3.5-super-vl:free --out endpoints.json

# 모델 능력 다시 수집. 채널별 원본: OpenRouter 공개 API, Codex 공개 카탈로그(models.json),
# Claude 는 core/spec/claude-plan-capabilities.json(문서를 손으로 옮긴 파일). 수집 후 테스트로 명세와의 일치를 확인
python core/catalog/build_capabilities.py --specs core/spec/variant-specs.json --out core/spec/model-capabilities.json

# 고정 모델보다 새 버전이 나왔거나 고정 모델이 사라졌는지 점검 (종료 코드 1 = 갱신 필요)
python core/catalog/check_latest.py --chatgpt-plan plus

# Hermes: 사용자 제안 만들기 / 명세에서 기본 제안 만들기 / 최신인지 검사 / 설치된 Hermes 가 제안을 의도대로 읽는지 검사
python adapters/hermes/configure_model_map.py --chatgpt-plan plus --claude-plan pro --data-dir DIR
python adapters/hermes/export_model_map.py
python adapters/hermes/export_model_map.py --check
python adapters/hermes/validate_installed.py --hermes-home <HERMES_HOME 경로>

# model_map 적용: 검증만 / config.yaml 에 들어갈 블록 확인 / 백업 후 실제 적용
python adapters/hermes/apply_model_map.py
python adapters/hermes/apply_model_map.py --print-yaml
python adapters/hermes/apply_model_map.py --apply

# Hermes 스킬 사본, routing-guard 플러그인의 판정기·능력·_kit 사본을 core 와 맞추기 / 일치 여부만 검사
python adapters/hermes/sync_skill.py
python adapters/hermes/sync_skill.py --check
python adapters/hermes/sync_plugin.py
python adapters/hermes/sync_plugin.py --check
```

`apply_model_map.py` 는 제안 파일을 검증하고, `config.yaml` 을 백업한 뒤 `hermes config set` 을 두 번(경로 목록, 기본 backend) 실행하고, 설정을 다시 읽어 확인합니다. `--apply` 없이는 아무것도 바꾸지 않습니다. 설정은 프로필 단위이므로 다른 프로필은 `-p <프로필>` 을 붙입니다. 백업 위치와 되돌리기는 `adapters/hermes/plugin/routing-guard/README.md` 에 있습니다.

## 검사

```bash
python -m unittest discover -s tests -t .      # 단위 테스트 (pytest 불필요). jsonschema 가 있으면 계약 검증기와 스키마의 판정 일치도 검사
python -m pyflakes core adapters tools tests bench
python tools/check_core_neutral.py             # core/ 에 특정 에이전트 종속 용어가 없는지
```

플러그인 경로(가드 훅)는 외부 패키지 없이도 동작해야 하므로, 표준 파이썬으로 `python3 -m unittest tests.test_eligibility_rules tests.test_routing_guard tests.test_routing_guard_plugin` 도 통과해야 합니다.

## 하드 규칙 판정기 API

`core/eligibility` 는 경로가 자격을 갖췄는지 코드로 판정합니다. 부모 판단이나 결정 모델 추천으로 우회할 수 없습니다.

| 규칙 | 거부 조건 |
|---|---|
| 등록 | 어댑터가 알려 준 등록 경로 목록에 없음 |
| 추론 강도 | 명시하지 않음, 모델이 공개한 목록에 없음, 목록이 비공개인 모델에 강도 지정, 추론 필수 모델 또는 추론 미지원 모델에 `none` |
| 속도 | 명시하지 않음, 검증된 단계(`normal`) 밖 |
| 무료→유료 | 무료 경로의 폴백이 유료이거나 알 수 없음 |
| 입력 | 필요한 모달리티·도구 미지원, 컨텍스트 초과, 장문 할증 구간(명시적 허용 시 통과) |

입력 길이를 모르면 거부하지 않고 경고합니다. 위험 신호(`high_risk`)는 독립 검토 플래그를 **추가**할 뿐 어떤 규칙도 풀지 않으며, 승인이 필요한 작업은 후보가 있어도 `needs_approval` 입니다. 후보를 거르는 데까지가 이 모듈의 몫이고, 남은 후보 중 선택과 모호한 건의 처리는 부모의 몫입니다.

```python
from core.eligibility import Task, evaluate, load_capabilities, routes_from_specs
caps = load_capabilities("core/spec/model-capabilities.json")
routes = routes_from_specs("core/spec/variant-specs.json")
d = evaluate(Task("t1", input_tokens=150_000), routes, caps, registered=[r.name for r in routes])
d.status, d.eligible, d.rejected   # 상태, 통과 경로, 경로별 거부 사유
```

쓰기 범위가 겹치는 작업은 `plan_write_stages` 로 단계를 나눕니다. 저장소 전체(`.`)를 쓰는 작업은 다른 모든 쓰기 작업과 충돌로 취급합니다.

## 문서 갱신 규칙

새 디렉터리나 계약을 추가하면 이 문서의 "구성"과 `architecture.md` 를 함께 고칩니다. 구현·검증 상태가 바뀌면 `status.md` 를 고칩니다. 루트 `README.md` 는 사용자 입구 문서(영어)이므로 설치 방법, 지원 환경, 기능이 바뀔 때만 손댑니다.
