# 아키텍처: 에이전트 중립 코어 + 어댑터

## 목표

이 저장소는 Hermes 전용 설정집이 아니라, **어떤 에이전트 프레임워크에서도 서브에이전트를 비용 대비 효율로 배정하는 데 쓸 수 있는 정책·데이터·도구**를 지향한다. Hermes는 첫 번째 어댑터이자 검증 환경이다.

## 현재 파일의 결합도 (2026-10-30 점검)

| 구분 | 파일 | 상태 |
|---|---|---|
| 이미 중립 | `data/variant-specs.json`, `data/tier-taxonomy-proposal.json`, `skills/.../templates/task-contract.md`, `data/recommended-costs.json` | Hermes 용어 없음 |
| Hermes 전용 | `data/model-map-proposal.json`, `scripts/build_variants.py` | Hermes `model_map` 형식, 설치된 플러그인 코드를 직접 검사 |
| 혼재 | `skills/subagent-orchestration/SKILL.md`, `references/*`, `docs/*` | 정책 본문에 `delegate_task`, `option` 같은 Hermes 용어가 섞임 |

## 목표 구조

```text
core/                      에이전트 중립 (Hermes 용어 금지)
  spec/                    변형 명세, 티어 분류의 스키마와 데이터
  policy/                  라우팅 정책, 작업 계약, 승격·중단 규칙
  eligibility/             하드 규칙 판정기 (표준 라이브러리만 사용. 플러그인으로 복사되므로 외부 패키지 금지)
  catalog/                 채널별(OpenRouter API, Codex 공개 카탈로그, Claude 문서 사본) 모델 능력 수집, 최신 모델 점검
adapters/
  hermes/                  model_map 내보내기, SKILL.md, 설치된 플러그인 검증
  (후보) 기타 프레임워크   형식을 공식 문서로 확인한 뒤에만 추가
optional/
  decision-model/          Jev 등 결정 모델 추천기 (선택 기능, 기본 꺼짐)
docs/                      설계·근거·검증 기록
```

## 중립 코어의 입출력 계약

- **입력:** 작업 설명 요약, 모달리티, 입력 길이, 쓰기 범위, 위험 신호, 사용 가능한 경로 목록(어댑터가 제공).
- **출력:** 추천 변형 이름, 거부된 후보와 사유, 부모에게 이관할지 여부.
- **에이전트 간 보고 형식:** 자식이 부모에게 돌려주는 보고는 JSON이며 `core/spec/output-contract.schema.json`(JSON Schema 2020-12)이 정식 정의입니다. 부모는 `core.contract.validate`(pydantic strict 모델)로 보고를 검증한 뒤에만 `returned`로 처리합니다. 모델은 스키마에서 생성하지 않고 코드로 유지하며, 필드·필수·열거값의 일치를 테스트가 검사합니다. pydantic이 생성한 스키마에는 조건부 규칙이 들어가지 않기 때문입니다. 스키마 통과는 증거의 사실성을 보장하지 않으므로 `verified` 승격은 별도 검증이 필요합니다. 지시서(부모→자식)는 Markdown 양식(`core/policy/task-contract.md`)입니다.
- **원칙:** 코어는 특정 에이전트의 도구 이름이나 설정 형식을 모른다. 경로 목록과 지원 옵션은 어댑터가 주입한다.
- **하드 규칙(자격 판정):** 미등록 경로 금지, 지원하지 않는 추론·속도 값 금지, 모달리티·길이 한도, 쓰기 충돌, 무료→유료 자동 전환 금지. 신경망 추천으로 우회하지 못한다.

## 핵심 원칙

- 티어는 모델의 격이 아니라 **운영 정책**이다. 특정 모델군을 일괄 배제하지 않고 작업 난이도 대비 가치로 판단한다.
- 모든 경로에 추론 강도와 속도를 **명시**한다. 생략하면 부모 설정을 상속한다. 지원이 확인되지 않은 옵션은 쓰지 않는다.
- 무료→유료 자동 전환, 미등록 경로 호출, 비슷한 이름으로의 조용한 대체를 하지 않는다.
- 규칙 코드가 자격·금지 조건을 먼저 확정하고, 결정 모델은 추천만 하며, 애매하거나 위험한 건은 고성능 부모가 결정한다.
- 비용은 부모가 아니라 자식에서 줄인다. 부모를 중간급 모델로 낮추면 품질이 떨어질 수 있으므로, 부모 하향은 같은 과제로 비교하고 즉시 되돌릴 수 있는 실험으로만 한다.
- 사용자 승인은 검증이 아니다. 사용자에게는 지출·게시·삭제·범위 같은 권한 결정만 묻고, 기술적 정확성은 테스트·근거·전문 검토로 먼저 확정한다.

## 어댑터 원칙

1. 어댑터는 중립 명세를 대상 형식으로 **변환**하고 대상 환경에서 **검증**한다. 정책을 새로 정하지 않는다.
2. 대상 형식은 공식 문서나 실제 설치본으로 확인한 뒤에만 지원한다고 적는다. 확인 전에는 "후보"로 표기한다.
3. 각 어댑터는 지원하지 못하는 항목을 명시한다. (예: Hermes `model_map`은 provider·model·base_url·api_key·api_mode·reasoning_effort·service_tier·fallback_providers만 전달)

## 이전 작업 순서

1. 중립 파일과 Hermes 전용 파일을 분리해 이동한다. (`git mv`로 이력 유지)
2. `SKILL.md`에서 정책 본문을 `core/policy/`로 추출하고, `SKILL.md`는 Hermes 용어로 정책을 가리키는 얇은 어댑터로 줄인다.
3. `build_variants.py`를 `catalog`(중립 수집)와 `adapters/hermes`(내보내기·검증)로 나눈다. 절대 경로는 인자와 환경변수로 바꾼다.
4. 하드 규칙 판정기를 코드로 구현하고 단위 테스트를 작성한다. (현재 이 저장소에는 테스트가 없다)
5. 두 번째 어댑터 후보를 하나 골라 형식을 확인하고, 중립성이 실제로 성립하는지 검증한다.

## 범용성 판단 기준 (완료 정의)

- `core/`에 `hermes`, `delegate_task`, `model_map` 문자열이 없다(자동 검사).
- Hermes 없이 코어 판정기 테스트가 통과한다.
- 어댑터를 하나 더 붙였을 때 코어 수정이 필요 없다.
- 위 세 항목이 확인되기 전에는 README에 "범용"이라고 쓰지 않는다.

## 위험과 미결정

- 모델 이름·가격·지원 옵션은 빠르게 변한다. 데이터에는 수집 날짜와 출처를 붙이고 오래된 값을 쓰지 않도록 한다.
- 변형별 역할은 측정 전 가설이다. 다른 프레임워크에서는 도구 호출 방식과 옵션 지원이 달라 같은 변형이 같은 성능을 낸다고 보장할 수 없다.
- 저장소 이름: 현재 `hermes-subagent-routing-kit`은 범용 목표와 맞지 않는다. 후보는 `subagent-routing-kit`이다. 로컬 폴더명을 바꾸면 Hermes 프로젝트 경로가 어긋나므로 이름이 확정된 뒤 프로젝트를 다시 연결해야 한다.

## 진행 기록

- 2026-10-30: 저장소 이름을 `subagent-routing-kit`으로 확정, Apache-2.0 `LICENSE` 원문 추가(공식 원문과 크기·줄 수 일치 확인).
- 2026-10-30: 이전 작업 순서 1~3 완료. 중립 파일과 Hermes 전용 파일 분리(`git mv`), 정책 본문을 `core/policy/`로 추출, 스킬은 얇은 어댑터로 축소(`sync_skill.py`로 사본 동기화), `core/catalog/inspect_endpoints.py`를 CLI로 일반화.
- 2026-10-30: 순서 4 완료. `core/eligibility`(하드 규칙 판정기)와 `core/catalog/build_capabilities.py`(모델 능력 수집) 구현, 단위 테스트 63개 통과. 규칙을 일부러 망가뜨린 변형 7개를 모두 검출함. 구현 중 쓰기 범위가 저장소 전체(`.`)인 작업이 충돌로 판정되지 않던 결함을 발견해 수정함.
- 2026-10-30: 순서 3 완료. `build_variants.py`(데이터 정의·규칙 검증·내보내기·설치본 검사·문서 생성이 한 파일)를 분리함. 데이터 원본은 `core/spec/variant-specs.json`, 내보내기는 `adapters/hermes/export_model_map.py`(core 판정기 사용), 설치본 검사는 `adapters/hermes/validate_installed.py`. 기존 `model-map-proposal.json`을 바이트 단위로 재현하는 것을 합격 기준으로 삼아 통과함. 계획 문서 자동 생성은 제거(수동 관리). 단위 테스트 76개.
- 남은 작업: 순서 5(두 번째 어댑터 검증). 이것이 끝나기 전에는 "범용"이라고 주장하지 않는다.
- 2026-11-16: 순서 5 착수. Claude Code를 두 번째 어댑터로 확정하고 구현(`adapters/claude-code/`).
  공식 문서로 플러그인/훅 포맷을 확인(`docs/claude-codex-adapter-plan.md`). 중립성 확인: `core/`
  수정 없이 어댑터만 추가해 `.claude/agents/*.md` 를 스캔하는 `PreToolUse` 훅으로 하드 규칙을
  적용함 — "범용성 판단 기준" 3항(어댑터 추가에 core 수정 불필요)을 처음으로 실증. 독립 검토에서
  "Claude Code에 per-agent effort 없다"는 초기 전제가 공식 문서와 불일치함이 드러나 수정: 에이전트
  파일의 `effort:`·호출별 `effort`를 실제로 검사하도록 바꾸고, 훅이 볼 수 없는 내장·managed·
  `--agents`·플러그인 에이전트는 미등록으로 오판하지 않도록 고침. 실제 `claude@2.1.325` 로
  `claude plugin validate` 통과 확인(최초 작성 시 샌드박스에 바이너리가 없어 미검증이었던 부분을
  사후에 실제 CLI로 검증).
- 2026-11-16: Codex 어댑터 구현(`adapters/codex`, 순서 5의 일부). `core/` 무변경. 실제 `codex@0.169.0` 의
  마켓플레이스 add·plugin add·훅 발견 확인, 훅 발동·Windows 는 미검증. 사용 규칙·한계는
  `adapters/codex/README.md`. 두 어댑터 모두 추가로 core 수정이 필요 없었다 — 다만 "범용" 완료
  정의(세 환경 모두에서 전체 하드 규칙이 걸리는 사례)는 아직 미충족.
- 2026-12-09: 고성능(F) 경로를 구독 플랜으로 전환. 명세에 `channel`(`openrouter`/`chatgpt-plan`/`claude-plan`)을
  추가하고, 능력 수집기를 채널별 원본으로 나눔. Hermes 어댑터는 채널을 공급자(`openrouter`/`openai-codex`/
  `claude-subscription-directsdk-experimental`)로 바꿔 내보냄. 공급사가 범용 "최신" 별칭을 주지 않으므로
  (Claude ID 는 모두 고정 스냅샷, Codex 의 latest 슬러그는 숨김 특수 프로그램용) 정확한 ID 로 고정하고
  `core/catalog/check_latest.py` 로 같은 계열의 새 버전·사라진 모델을 찾게 함. 오픈웨이트 F 6경로는
  품질 미측정·종량제라 제거(git 이력에 있음).
- 2026-12-09: Hermes 플러그인 편의성 개선. `routing-guard` 가 `ctx.register_cli_command` 로 `hermes routing-kit`
  (`apply`/`check-latest`/`validate`/`doctor`)을 등록하고, `plugin.yaml`(manifest v2)의 `python_dependencies`
  로 설치 때 Hermes 가 의존성 동의를 받아 준비하게 함. 명령은 플러그인의 `_kit/`(저장소 스크립트 사본,
  `sync_plugin.py` 가 동기화·고아 파일 제거)을 Hermes 와 같은 파이썬의 별도 프로세스로 실행한다.
  `hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard` 로 설치.
- 2026-12-09: 명세를 "후보 전체"로 바꾸고 사용자 맞춤 선택을 추가. `core/selection.py` 가 사용자의 구독·플랜
  (능력 데이터의 `plans`)·종량제 허용·제외 목록으로 경로를 고르고, 구독 경로의 `fallback_routes` 를 검사한다
  (다른 구독의 경로만, 대체 모델이 같은 추론 강도를 지원). Hermes 어댑터는 이를 `fallback_providers` 로 내보내며
  설명에는 쓰지 않는다. `hermes routing-kit configure` 와 플러그인 번들 스킬 `routing-guard:model-map-setup` 추가.
  중간·하위 등급을 구독(Terra·Luna·Haiku)으로 옮기고 Opus 를 F3 로 추가, 종량제는 오디오·Gemini·무료 4경로만.
  `sync_plugin.py` 의 MAPPING 을 사전에서 쌍 목록으로 바꿈(같은 원본이 가드 사본과 _kit 사본 두 곳으로 가는데
  사전 키가 겹쳐 가드 사본이 동기화에서 빠지던 결함).

