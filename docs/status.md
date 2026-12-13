# 구성 요소별 상태

저장소 각 부분이 어디까지 구현·검증됐는지 정리한 문서입니다. 설계 배경과 진행 기록은 `architecture.md`, 실호출 근거는 `validation/live-probe-plan.md` 를 보십시오.

## 현재: v0.6 (고성능 경로를 구독 플랜으로 전환, 최신 모델 점검 추가)

| 구분 | 상태 |
|---|---|
| 티어 분류와 변형 명세 | `core/spec/variant-specs.json` 은 **후보 전체**이고, `configure` 가 사용자의 구독·플랜에 맞는 경로만 고른다. 채널은 ChatGPT 플랜, Claude 플랜, OpenRouter 종량제 세 가지이며, 종량제는 구독이 대신할 수 없는 경로(오디오 입력, 일부 시각 모델, 무료 실험)에만 남긴다 |
| 구독 간 대체 | 기본 꺼짐. `configure --fallback` 으로 켤 때만 다른 구독의 같은 급 모델을 `fallback_providers` 로 내보낸다. 꺼져 있으면 경로마다 `fallback_providers: []` 를 써서 상위 설정의 대체도 물려받지 않는다. 대체 항목에는 공급자와 모델만 들어가고 추론 강도는 원래 경로의 값을 쓰며, 대체 모델의 컨텍스트가 더 작을 수 있다 |
| 최신 모델 점검 (`core/catalog/check_latest.py`) | 모델을 정확한 ID 로 고정하고, 같은 계열의 새 버전·사라진 모델을 보고한다. 명세는 자동으로 고치지 않는다 |
| 중립 정책 (`core/policy`) | 작성 완료. `tools/check_core_neutral.py` 로 종속 용어가 없는지 검사 |
| 하드 규칙 판정기 (`core/eligibility`) | 구현 완료. Hermes 에서는 `routing-guard` 플러그인이 위임 실행 전에 위반 경로를 차단 |
| Hermes 어댑터 | 얇은 스킬, `model_map` 내보내기·적용, 설치된 Hermes 검사(`validate_installed.py`, 추론 호출 아님), `hermes routing-kit` 명령 |
| 경로 실호출 검증 | 고성능 구독 4경로(Sol·Astra·Sonnet Code/Debug)는 도구 왕복 통과(2026-12-09, `agent.log` 로 공급자 확인). 나머지 구독 경로와 실제 대체 전환은 **미검증** |
| Claude Code 어댑터 | 구현 완료. `claude plugin validate` 통과(플러그인·마켓플레이스). 훅이 보지 못하는 내장·managed·`--agents`·플러그인 에이전트와 상속된 모델은 판정하지 않음. 상세 `adapters/claude-code/README.md` |
| Codex 어댑터 | 구현 완료. 격리 HOME 에서 마켓플레이스 add·plugin add·훅 발견까지 확인. **실제 훅 발동은 미검증**, 자격 불명은 기본 차단. 상세 `adapters/codex/README.md` |
| 두 어댑터 공통 | `core/` 수정 없이 추가됨(`architecture.md` 의 범용성 기준 3항 실증). 다만 세 환경 모두에서 신뢰 전제 없이 전체 하드 규칙이 적용되는 사례가 없어 "범용" 완료 정의는 아직 미충족 |
| 결정 모델 하이브리드 라우팅 | 설계만 있음(`hybrid-routing-design.md`). 정확도와 절감 효과는 **미측정** |

역할 배정은 운영 가설이며 측정된 성능 순위가 아닙니다. OpenRouter 가격과 외부 평가 지표는 2026-10-30 시점의 공개 메타데이터입니다.

## 구독 경로 준비

- ChatGPT 플랜: Hermes 에서 `hermes auth add openai-codex`(또는 `hermes model` → ChatGPT or Codex Subscription). 어느 모델이 어느 플랜에 열리는지는 Codex 카탈로그의 `available_in_plans` 를 따른다.
- Claude 플랜: `claude-subscription-directsdk-experimental` 플러그인과 공식 `claude` CLI(`claude auth login`)가 필요하다. 선불 사용 크레딧으로만 도는 모델은 플랜에 포함될 때까지 후보에서 뺀다. 크레딧은 선불이라 잔액이 없으면 그런 요청은 과금되지 않고 거절된다. 플랜별 모델 접근은 계정마다 다를 수 있으므로 실호출로 확인한다.

## 알려진 한계 (상세)

- `core/spec/variant-specs.json` 이 변형의 원본이다(역할·금지 조건·가격은 손으로 관리). 예전 생성기 `build_variants.py` 는 제거했고 git 이력에 있다. `openrouter-subagent-rebuild-plan.md` 는 수동 관리 문서이며 일부 수치는 작성 시점 기준이다.
- 가격(`input_per_million` 등)은 OpenRouter 채널에만 있고 자동으로 갱신되지 않는다. 구독 채널은 토큰 단가 대신 플랜 한도를 쓴다.
- 플랜 한도의 실제 차감 방식은 공급사가 공개하지 않거나 계정마다 다르다. 실호출 뒤 각 서비스의 사용량 화면으로 확인해야 한다.
- `check_latest.py` 의 Claude 비교는 OpenRouter 의 `anthropic/claude-*` 목록을 빌려 쓴다. Claude 플랜에서 그 모델이 실제로 열렸는지는 따로 확인해야 한다.
- Hermes `model_map` 은 provider, model, base_url, api_key, api_mode, reasoning_effort, service_tier, fallback_providers 만 전달한다. 그 밖의 라우터 옵션은 서브에이전트 경로에서 쓸 수 없다고 가정한다.
- `validate_installed.py` 는 설치된 Hermes 소스의 변환·파서 함수를 실행하는 검사다. Hermes 버전이 바뀌면 다시 실행해야 하며, 통과가 실제 호출 성공을 뜻하지는 않는다.
