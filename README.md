# subagent-routing-kit

서브에이전트를 **비용 대비 효율**로 배정하기 위한 정책, 데이터, 도구 모음입니다. 모델을 티어와 작업별 변형(모델 + 추론 강도 + 속도)으로 나누고, 위임 방법을 정책 문서로 정리했습니다. 정책과 데이터는 에이전트 중립 `core/`에 두고, 각 에이전트 프레임워크용 변환과 검증은 `adapters/`에 둡니다. 첫 어댑터는 Hermes입니다.

라이선스: Apache-2.0 (`LICENSE`)

## 상태: v0.6 (고성능 경로를 구독 플랜으로 전환, 최신 모델 점검 추가)

| 구분 | 상태 |
|---|---|
| 티어 분류(F1~V2)와 15개 변형 명세 | 명세는 **후보 전체**이고, 사용자가 가진 구독·플랜에 맞춰 `hermes routing-kit configure` 가 쓸 경로만 고른다. 구독 경로 11개: ChatGPT 플랜(`openai-codex`)의 `gpt-6.2-sol`·`gpt-6.2-astra`·`gpt-6.1-terra`·`gpt-6-luna`, Claude 플랜(DirectSDK 플러그인)의 `claude-sonnet-5-5`·`claude-opus-5-5`·`claude-haiku-5-5`. 구독 경로는 한쪽 플랜이 막히면 다른 구독의 같은 급 모델로 넘어간다(`fallback_providers`, 설명에는 쓰지 않음). OpenRouter 종량제는 구독이 대신할 수 없는 4경로(오디오 입력, Gemini 시각 추론, 무료 실험)만 남김 |
| 최신 모델 점검(`core/catalog/check_latest.py`) | 공급사가 "항상 최신" 별칭을 주지 않아 모델은 정확한 ID로 고정하고, 같은 계열의 새 버전·사라진 모델을 이 스크립트로 찾는다. 명세는 자동으로 고치지 않는다 |
| 중립 정책(`core/policy`) | 작성 완료. `tools/check_core_neutral.py`로 종속 용어 없음을 검사 |
| Hermes 어댑터 | 얇은 스킬, `model_map` 내보내기(core 판정기 사용), 설치된 Hermes 검사 완료. 설치본 검사 9개 통과(추론 호출 아님) |
| 경로의 실호출 검증 | 고성능 구독 4경로(Sol·Astra·Sonnet Code/Debug)는 도구 왕복 통과(2026-12-09, `agent.log` 로 공급자 확인). 새로 넣은 Opus·Haiku·Terra·Luna 구독 경로와 실제 대체 전환은 **미검증**. 근거 `docs/validation/live-probe-plan.md` |
| 전용 결정 모델(Jev 등) 하이브리드 라우팅 | 설계만 있음. 정확도와 절감 효과는 **미측정** |
| 하드 규칙 판정기 (`core/eligibility`) | 구현 완료. **런타임 연결 플러그인** `adapters/hermes/plugin/routing-guard` 가 `delegate_task` 실행 전에 위반 경로를 차단. 테스트 112개 통과(판정기·가드·내보내기 포함) |
| 두 번째 어댑터 (Claude Code) | `adapters/claude-code/` 구현 완료(`.claude/agents/*.md` 를 스캔해 등록 여부·모델 능력을 판정하는 `PreToolUse` 훅 플러그인 + 정책 스킬). 단위 테스트 46개 통과. 실제 `claude@2.1.325` 로 `claude plugin validate` 통과(플러그인·마켓플레이스 모두). 추론강도는 에이전트 파일의 `effort:`·호출별 `effort`를 실제로 검사하나, 훅이 보지 못하는 내장·managed·`--agents`·플러그인 에이전트와 상속된 모델은 판정하지 않음 |
| 세 번째 어댑터 (Codex) | `adapters/codex/` 구현 완료(플러그인: 스킬 + `spawn_agent` PreToolUse 훅). `codex@0.169.0` 로 격리 HOME 에서 로컬 마켓플레이스 add·plugin add·훅 발견(미신뢰 상태)까지 실제 확인. **실제 훅 발동은 미검증**, 최종 모델은 확정하지 않고 자격 불명은 기본 차단. 범위와 한계는 `adapters/codex/README.md` |
| 두 어댑터 공통 | `core/` 수정 없이 추가됨 — "범용성 판단 기준" 3항을 두 환경에서 실증. 다만 "범용" 완료 정의(`docs/architecture.md`)는 아직 미충족(세 환경 모두에서 신뢰 전제 없이 전체 하드 규칙이 적용되는 사례가 아직 없음) |

역할 배정은 운영 가설이며 측정된 성능 순위가 아닙니다. 모델 가격과 외부 평가 지표는 2026-10-30 시점의 OpenRouter 공개 메타데이터이며 변경될 수 있습니다.

## 구성

```text
core/                         에이전트 중립 (종속 용어 금지, 자동 검사)
  spec/                       변형 명세, 티어 분류, 비용 데이터, 출력 계약 스키마(output-contract.schema.json)
  policy/                     운영 정책, 라우팅 정책, 작업 계약 양식
  catalog/                    OpenRouter 엔드포인트 조회, 채널별 모델 능력 수집, 최신 모델 점검
  eligibility/                하드 규칙 판정기 (경로 자격, 쓰기 범위 충돌)
  contract/                   자식 보고(JSON)의 검증기 (pydantic, strict). 원본 계약은 spec/output-contract.schema.json
  jsonio.py                   JSON 읽기·쓰기 래퍼 (orjson). 표준 json 과의 차이를 한 곳에서 관리
  cliutil.py                  명령줄 공통: typer 앱 생성, pydantic 인자 검증 (오류는 종료 코드 2)
adapters/
  hermes/                      Hermes용 스킬, model_map 내보내기·검사, 스킬 동기화
  claude-code/                 Claude Code 플러그인(Agent/Task PreToolUse 훅 + 정책 스킬), 네이티브 모델 능력 스냅샷
  codex/                       Codex 플러그인(로컬 마켓플레이스, spawn_agent PreToolUse 훅), 능력 스냅샷 수집, 동기화
docs/                         설계, 조사 근거, 검증 기록
tests/                        단위 테스트 (unittest)
tools/                        저장소 검사 스크립트
```

설계의 배경과 완료 조건은 `docs/architecture.md`를 보십시오.

## 사용

Python 3.13과 3.14 에서 검증했습니다(테스트는 리눅스 3.13.16, 3.14.10에서 통과, `apply_model_map.py --apply`는 Windows의 Hermes 전용 파이썬 3.14.9 로 실제 적용을 확인). 실행에는 `orjson`, `httpx`, `pydantic`, `typer`가 필요합니다. 명령줄 스크립트는 모두 typer로 만들었고, 값 검사(상호 배타, 의존 관계, 범위, 파일 존재)는 `core/cliutil.py`의 pydantic 모델이 맡습니다. 판정기(`core/eligibility`)와 Hermes 안에서 실행되는 가드 훅은 표준 라이브러리만 씁니다. `hermes routing-kit` 명령에 필요한 패키지는 플러그인을 설치할 때 Hermes 가 동의를 받아 준비합니다.

### Hermes 에서 쓰기 (권장): 플러그인 설치 후 `hermes routing-kit`

`routing-guard` 플러그인을 설치하면 가드와 함께 `hermes routing-kit` 명령이 생깁니다. 설치할 때 Hermes 가 의존성(`orjson`, `httpx`, `pydantic`, `typer`) 준비 여부를 묻습니다. `y` 로 답하면 Hermes 의 패키지 관리자가 자기 환경에 맞춰 설치하므로 별도 가상환경이 필요 없습니다.

```powershell
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard
hermes plugins enable routing-guard        # 설치 때 의존성 질문에 y 로 답하십시오
hermes routing-kit doctor                  # 의존성과 스크립트 사본 확인
hermes routing-kit configure --chatgpt-plan plus --claude-plan pro   # 내 구독에 맞는 제안 만들기
hermes routing-kit apply                   # 드라이런: 아무것도 쓰지 않음
hermes routing-kit apply --apply           # 백업 → config set → read-back
hermes routing-kit check-latest            # 새 모델 버전 점검
hermes routing-kit validate                # 설치된 Hermes 가 제안을 의도대로 읽는지
hermes gateway restart -y                  # 적용한 모델맵과 가드를 새 세션에 반영
```

`configure` 는 설정(`profile.json`)과 사용자 제안을 플러그인 데이터 폴더(`<HERMES_HOME>/plugin-data/routing-guard/`)에 저장하고, 그 뒤의 `apply`·`validate` 는 그 제안을 씁니다. `--no-metered`(종량제 빼기), `--no-fallback`(구독 간 대체 끄기), `--exclude <경로>`, `--default <경로>`, `--show`(미리보기) 를 받습니다. 플러그인에 함께 들어 있는 스킬 `routing-guard:model-map-setup` 을 불러오면 에이전트가 질문부터 적용·검증까지 안내합니다. 하위 명령 뒤의 인자는 저장소 스크립트에 그대로 넘어갑니다(`hermes routing-kit apply --help`). 다른 프로필은 `hermes -p <프로필> routing-kit apply --apply` 처럼 Hermes 의 `-p` 를 쓰면 스크립트와 그 안의 `hermes config set` 이 같은 프로필을 봅니다. 저장소에 새 모델맵이 올라오면 `hermes plugins update routing-guard` 로 받은 뒤 `hermes routing-kit configure`(저장된 설정 재사용)와 `apply --apply` 를 다시 하면 됩니다.

### 저장소에서 직접 쓰기 (개발용)

Windows 에서 저장소 스크립트를 직접 돌리려면 Hermes 전용 기본 파이썬으로 저장소 밖에 가상환경을 만드십시오. Hermes 실행 환경에 직접 `pip install` 하지 마십시오(위의 플러그인 설치는 Hermes 가 관리하므로 괜찮습니다).

```powershell
$hpy = (Get-ChildItem "$env:LOCALAPPDATA\hermes\tools\python-3.14.9*\python.exe").FullName
& $hpy -m venv "$env:LOCALAPPDATA\rk-venv"
$py = "$env:LOCALAPPDATA\rk-venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py adapters\hermes\apply_model_map.py            # 드라이런: 아무것도 쓰지 않음
& $py adapters\hermes\apply_model_map.py --apply    # 백업 → config set → read-back
```

```bash
# 설치 (개발·테스트까지 하려면 requirements-dev.txt)
pip install -r requirements.txt

# 모델 엔드포인트(가격, 지원 파라미터) 조회. 인증 키 불필요
python core/catalog/inspect_endpoints.py --from-specs core/spec/variant-specs.json --out endpoints.json
# 모델을 직접 지정할 때는 옵션을 반복합니다 (공백으로 이은 `--ids a b` 는 지원하지 않습니다)
python core/catalog/inspect_endpoints.py --ids openai/gpt-6-luna --ids nvidia/nemotron-3.5-super-vl:free --out endpoints.json

# 단위 테스트 (pytest 불필요, unittest). requirements-dev.txt 의 jsonschema 가 있으면 계약 검증기와 스키마의 판정 일치도 검사
python -m unittest discover -s tests -t .

# 모델 능력 다시 수집. 채널별 원본: OpenRouter 공개 API, Codex 공개 카탈로그(models.json),
# Claude 는 core/spec/claude-plan-capabilities.json(문서를 손으로 옮긴 파일). 수집 후 테스트로 명세와의 일치를 확인
python core/catalog/build_capabilities.py --specs core/spec/variant-specs.json --out core/spec/model-capabilities.json

# 고정 모델보다 새 버전이 나왔거나 고정 모델이 사라졌는지 점검 (종료 코드 1 = 갱신 필요)
python core/catalog/check_latest.py --chatgpt-plan plus

# Hermes: 명세에서 model_map 제안 만들기 / 최신인지 검사 / 설치된 Hermes 가 제안을 의도대로 읽는지 검사
python adapters/hermes/export_model_map.py
python adapters/hermes/export_model_map.py --check
python adapters/hermes/validate_installed.py --hermes-home <HERMES_HOME 경로>

# model_map 적용: 검증만 / config.yaml 에 들어갈 블록 확인 / 백업 후 실제 적용 / 적용+재시작
python adapters/hermes/apply_model_map.py
python adapters/hermes/apply_model_map.py --print-yaml
python adapters/hermes/apply_model_map.py --apply
python adapters/hermes/apply_model_map.py --apply --restart

# core/ 에 특정 에이전트 종속 용어가 없는지 검사
python tools/check_core_neutral.py

# Hermes 스킬 사본을 core/policy 와 맞추기 / 일치 여부만 검사
python adapters/hermes/sync_skill.py
python adapters/hermes/sync_skill.py --check

# routing-guard 플러그인의 판정기·능력 사본을 core 와 맞추기 / 일치 여부만 검사
python adapters/hermes/sync_plugin.py
python adapters/hermes/sync_plugin.py --check
```

Hermes에서는 `adapters/hermes/skill/subagent-orchestration/`을 스킬 폴더에 설치합니다. 설치된 사본은 저장소와 자동으로 동기화되지 않습니다.

## 하드 규칙 판정기

`core/eligibility`는 경로가 자격을 갖췄는지 코드로 판정합니다. 부모 판단이나 결정 모델 추천으로 우회할 수 없습니다.

| 규칙 | 거부 조건 |
|---|---|
| 등록 | 어댑터가 알려 준 등록 경로 목록에 없음 |
| 추론 강도 | 명시하지 않음, 모델이 공개한 목록에 없음, 목록이 비공개인 모델에 강도 지정, 추론 필수 모델 또는 추론 미지원 모델에 `none` |
| 속도 | 명시하지 않음, 검증된 단계(`normal`) 밖 |
| 무료→유료 | 무료 경로의 폴백이 유료이거나 알 수 없음 |
| 입력 | 필요한 모달리티·도구 미지원, 컨텍스트 초과, 장문 할증 구간(명시적 허용 시 통과) |

입력 길이를 모르면 거부하지 않고 경고합니다. 위험 신호(`high_risk`)는 독립 검토 플래그를 **추가**할 뿐 어떤 규칙도 풀지 않으며, 승인이 필요한 작업은 후보가 있어도 `needs_approval`입니다. 후보를 거르는 데까지가 이 모듈의 몫이고, 남은 후보 중 선택과 모호한 건의 처리는 부모의 몫입니다.

```python
from core.eligibility import Task, evaluate, load_capabilities, routes_from_specs
caps = load_capabilities("core/spec/model-capabilities.json")
routes = routes_from_specs("core/spec/variant-specs.json")
d = evaluate(Task("t1", input_tokens=150_000), routes, caps, registered=[r.name for r in routes])
d.status, d.eligible, d.rejected   # 상태, 통과 경로, 경로별 거부 사유
```

쓰기 범위가 겹치는 작업은 `plan_write_stages`로 단계를 나눕니다. 저장소 전체(`.`)를 쓰는 작업은 다른 모든 쓰기 작업과 충돌로 취급합니다.

## model_map 적용

`adapters/hermes/model-map-proposal.json`(후보 15경로 전체) 또는 `configure` 로 만든 사용자 제안을 설치된 Hermes 의 `delegation.backends.model_map` 에 넣는 순서입니다. `apply_model_map.py` 는 제안 파일을 먼저 검증하고, `config.yaml` 을 백업한 뒤 `hermes config set` 을 두 번(경로 목록, 기본 backend) 실행하고, 마지막에 설정을 다시 읽어 확인합니다. `--apply` 없이는 아무것도 바꾸지 않습니다. `--restart` 는 `--apply` 와, `--restart-all` 은 `--restart` 와 함께 써야 합니다.

1. `python adapters/hermes/export_model_map.py --check` — 제안 파일이 명세와 일치하는지 확인
2. `python adapters/hermes/apply_model_map.py` — 경로·기본값·대체·이름 규칙·추론 강도 검사(쓰기 없음)
3. `python adapters/hermes/apply_model_map.py --apply` — 백업 후 적용, read-back 확인까지
4. `--apply --restart` 를 붙이면 재시작까지 한 번에 처리합니다(진행 중인 대화·cron·백그라운드 위임이 끊기므로 y/N 확인을 받습니다). 따로 할 때는 `hermes gateway restart -y` 를 실행하고, **새 세션**에서 `delegate_task` 의 `option` 목록에 제안의 경로 이름이 모두 보이는지 확인하십시오.

설정은 프로필 단위이므로 다른 프로필에 넣을 때는 `-p <프로필>` 을 붙입니다. 백업은 Hermes 자체 백업과 같은 곳(`<HERMES_HOME>/backups/config/config.yaml.model-map.<시각>`)에 두며, 직전 백업과 내용이 같으면 새로 만들지 않고 최신 5개만 남깁니다. 예전 버전이 `config.yaml` 옆에 남긴 `config.yaml.before-model-map-*` 는 다음 `--apply` 때 그 폴더로 옮겨집니다. 되돌릴 때는 스크립트가 출력한 백업 파일을 `config.yaml` 로 복사하고 다시 재시작합니다. 이전 경로들의 실호출 검증 결과는 `docs/validation/live-probe-plan.md` 에 있습니다.

### 구독 경로 준비

고성능 경로는 각 구독 계정에 로그인되어 있어야 동작합니다. 적용 전에 Hermes 터미널에서 확인하십시오.

- ChatGPT 플랜: `hermes auth add openai-codex`(또는 `hermes model` → ChatGPT or Codex Subscription). `gpt-6.2-astra`·`gpt-6.2-sol` 은 Plus 이상에서 쓸 수 있다고 Codex 카탈로그(`available_in_plans`)에 나옵니다.
- Claude 플랜: `claude-subscription-directsdk-experimental` 플러그인과 공식 `claude` CLI(`claude auth login`, 쓰는 모델이 요구하는 버전 이상)가 필요합니다. Fable 은 Pro 에서 선불 사용 크레딧으로만 돌아(Anthropic 공식 문서) 플랜에 포함될 때까지 넣지 않습니다. 크레딧은 미리 구매하는 방식이라 잔액이 없으면 그런 요청은 과금되지 않고 거절됩니다. Opus 는 Pro 계정에서 크레딧 없이 약 35만 토큰 입력으로 동작한 것을 확인해(2026-12-09) 넣었지만, 구독 경로로는 아직 실호출 전입니다.

## 런타임 판정기 (routing-guard)

`core/eligibility` 판정기를 Hermes 실행 경로에 연결한 플러그인입니다. 같은 플러그인이 `hermes routing-kit` 명령도 제공합니다(위 "Hermes 에서 쓰기"). `delegate_task` 의 `pre_tool_call` 훅에서 호출을 가로채, 선택된 `model_map` 경로가 하드 규칙(등록 여부·추론 강도·속도·무료→유료 폴백·모달리티·도구·컨텍스트)을 통과하는지 확인하고 위반이면 `{"action": "block"}` 으로 실행을 막습니다. 차단 메시지에는 위반 코드와 대안 경로가 함께 나갑니다.

```bash
python adapters/hermes/sync_plugin.py --check   # 플러그인의 판정기·능력 사본이 core 와 같은지
```

설치·설정·한계는 `adapters/hermes/plugin/routing-guard/README.md` 에 있습니다. 플러그인의 `_kit/` 은 명령이 실행하는 저장소 스크립트의 사본이며 `sync_plugin.py` 가 원본과 맞춥니다(`--check` 로 검사). 입력 토큰 수·승인 필요 여부·쓰기 범위는 `delegate_task` 인자에 없어 런타임에서 강제되지 않습니다.

## 핵심 원칙

- 티어는 모델의 격이 아니라 **운영 정책**입니다. 특정 모델군을 일괄 배제하지 않고 작업 난이도 대비 가치로 판단합니다.
- 모든 경로에 추론 강도와 속도를 **명시**합니다. 생략하면 부모 설정을 상속합니다. 지원이 확인되지 않은 옵션은 쓰지 않습니다.
- 무료→유료 자동 전환, 미등록 경로 호출, 비슷한 이름으로의 조용한 대체를 하지 않습니다.
- 규칙 코드가 자격·금지 조건을 먼저 확정하고, 결정 모델은 추천만 하며, 애매하거나 위험한 건은 고성능 부모가 결정합니다.
- 비용은 부모가 아니라 자식에서 줄입니다. 부모를 Sonnet·Terra급으로 낮춰 전담시키자 품질이 떨어졌다는 현장 피드백(2026-11-01)에 따라, 부모 하향은 같은 과제로 비교하고 즉시 되돌릴 수 있는 실험으로만 합니다.
- 사용자 승인은 검증이 아닙니다. 사용자에게는 지출·게시·삭제·범위 같은 권한 결정만 묻고, 기술적 정확성은 테스트·근거·전문 검토로 먼저 확정한 뒤 쉬운 말로 바로 결정할 수 있는 요청을 올립니다.

## 알려진 한계

- `core/spec/variant-specs.json`이 변형의 **원본**입니다(역할·금지 조건·가격은 손으로 관리). 이전에 이 파일을 생성하던 `build_variants.py`와 계획 문서 자동 생성은 제거했습니다(git 이력에 남아 있음). `docs/openrouter-subagent-rebuild-plan.md`는 이제 수동 관리 문서이고 일부 수치는 작성 시점 기준입니다.
- 변형 명세의 가격(`input_per_million` 등)은 OpenRouter 채널에만 있고 2026-10-30 값이며 자동으로 갱신되지 않습니다. 구독 채널 경로는 토큰 단가 대신 플랜 한도를 쓰며, 한도에 걸리면 종량제 경로로 옮기지 않고 초기화를 기다립니다.
- 플랜 한도가 실제로 어떻게 차감되는지(경로별 소모량, Claude 1M 창의 크레딧 여부)는 공급사가 공개하지 않거나 계정마다 다릅니다. 실호출 뒤 각 서비스의 사용량 화면으로 확인해야 합니다.
- 구독 간 대체는 기본으로 꺼져 있고 `configure --fallback` 으로 켤 때만 들어갑니다(꺼져 있으면 경로마다 `fallback_providers: []` 를 써서 상위 설정의 대체도 물려받지 않습니다). 켜면 Hermes 의 `fallback_providers` 로 동작합니다. 대체 항목에는 공급자와 모델만 들어가고 추론 강도는 원래 경로의 값을 씁니다. 대체 모델의 컨텍스트가 더 작을 수 있습니다(예: Sonnet 1M → Sol 500K).
- `check_latest.py` 의 Claude 비교는 OpenRouter 의 `anthropic/claude-*` 목록을 빌려 씁니다. Claude 플랜에서 그 모델이 실제로 열렸는지는 플러그인 목록으로 따로 확인해야 합니다.
- `core/spec/`의 가격과 지원 옵션은 수집 시점의 값입니다. 사용 전에 다시 확인하십시오.
- 설치된 `advanced-delegation` 플러그인의 `model_map`은 provider, model, base_url, api_key, api_mode, reasoning_effort, service_tier, fallback_providers만 전달합니다. 그 밖의 라우터 옵션은 서브에이전트 경로에서 쓸 수 없다고 가정합니다.
- 판정기가 쓰는 모델 능력(`model-capabilities.json`)은 수집 시점(2026-10-30)의 공개 메타데이터입니다. 모델·가격·지원 옵션은 바뀌므로 사용 전에 다시 수집하십시오.
- `validate_installed.py`는 설치된 Hermes 소스의 변환·파서 함수를 실행하는 검사입니다. 설치 버전이 바뀌면 다시 실행해야 하며, 통과가 실제 호출 성공을 뜻하지는 않습니다.
