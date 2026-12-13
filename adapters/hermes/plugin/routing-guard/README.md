# routing-guard (Hermes 플러그인)

`delegate_task` 가 실행되기 **전에** 선택된 `model_map` 경로를 하드 규칙으로 검사하고, 위반이면 호출을 막습니다. 판정은 `core/eligibility` 규칙을 그대로 쓰며, 모델 추천이나 부모의 즉흥 판단으로 우회되지 않습니다.

## 무엇을 막는가

| 규칙 | 차단 조건 |
|---|---|
| 등록 | `delegation.backends.model_map.options` 에 없는 이름 |
| 추론 강도 | 생략(상속), 모델이 공개하지 않은 값, 추론 필수 모델의 `none` |
| 속도 | `normal` 이 아닌 미검증 단계 |
| 무료→유료 | 무료 모델인데 `fallback_providers` 가 비어 있지 않음 |
| 모달리티 | 이미지 작업인데 모델이 이미지를 받지 못함 |
| 도구 | 도구를 지원하지 않는 모델에 도구 작업 배정 |
| 컨텍스트 | 입력 길이를 알 때 컨텍스트 초과 |
| 능력 정보 없음 | 스냅샷에 없는 모델 (`strict_unknown_model: false` 면 경고만) |

차단 메시지에는 위반 코드와 **대안 경로**(기본 경로 우선)가 함께 나가므로, 부모가 곧바로 다른 경로로 재시도할 수 있습니다. 입력 길이는 `delegate_task` 인자에 없으므로 이 가드는 길이 기반 규칙을 경고 없이 건너뜁니다.

## 설치

```powershell
hermes plugins install bytecakelake/subagent-routing-kit#adapters/hermes/plugin/routing-guard
hermes plugins enable routing-guard
hermes gateway restart -y
```

설치할 때 Python 의존성(`orjson`, `httpx`, `pydantic`, `typer`) 준비 여부를 묻습니다. 이 의존성은 `hermes routing-kit` 명령의 스크립트용이고, 가드(훅) 자체는 표준 라이브러리만 씁니다. 거절해도 가드는 동작하며, 나중에 `hermes plugins enable routing-guard` 를 다시 실행하면 다시 묻습니다. 재시작 후 로그에 `routing-guard 활성` 이 보이면 로드된 것입니다. 업데이트는 `hermes plugins update routing-guard` 입니다.

## `hermes routing-kit` 명령

| 명령 | 하는 일 |
|---|---|
| `hermes routing-kit doctor` | 의존성, `_kit/` 스크립트 사본, 사용자 제안이 있는지 확인 |
| `hermes routing-kit configure` | 구독·플랜·종량제 허용 여부에 맞는 사용자 제안을 만든다(`--chatgpt-plan`, `--claude-plan`, `--no-metered`, `--fallback`(구독 간 대체, 기본 끔), `--exclude`, `--default`, `--show`). 설정은 플러그인 데이터 폴더에 남아 업데이트 뒤 인자 없이 다시 실행하면 된다 |
| `hermes routing-kit apply` | 모델맵 제안 검증(드라이런). `--apply` 로 백업 후 적용, `--print-yaml` 로 블록 출력 |
| `hermes routing-kit check-latest` | 고정 모델보다 새 버전이 나왔거나 사라진 모델 점검(종료 코드 1 = 갱신 필요) |
| `hermes routing-kit validate` | 설치된 Hermes 가 제안을 의도대로 읽는지 검사(현재 프로필의 홈을 기본으로 씀) |

사용자 제안이 있으면 `apply`·`validate` 는 키트 기본 제안 대신 그것을 씁니다. 플러그인은 스킬 `routing-guard:model-map-setup`(질문 → configure → apply → 실호출 검증 안내)도 함께 등록합니다. 하위 명령 뒤의 인자는 저장소 스크립트에 그대로 넘어갑니다. 스크립트는 Hermes 와 같은 파이썬으로 **별도 프로세스**에서 실행되므로 `core`·`adapters` 모듈이 Hermes 프로세스에 섞이지 않습니다. 다른 프로필은 `hermes -p <프로필> routing-kit ...` 로 지정합니다.

## 설정

`plugins.entries.routing-guard.settings` 아래에 둡니다.

| 키 | 기본 | 뜻 |
|---|---|---|
| `strict_unknown_model` | `true` | 능력 스냅샷에 없는 모델도 차단. `false` 면 경고만 남기고 통과 |
| `capabilities_path` | 빈 값 | 비우면 플러그인 폴더의 `capabilities.json` |

## 검증

1. 정상 호출은 그대로 통과하는지: 등록된 경로 중 아무거나 `delegate_task` 로 실행.
2. 차단이 실제로 걸리는지: `delegation.backends.model_map.options` 에서 한 경로의 `reasoning_effort` 를 `none` 으로 잠시 바꾼 뒤(예: `L-Luna-Extract`) 그 경로로 위임 → 차단 메시지와 대안 목록이 와야 합니다. 확인 후 원래 값으로 되돌리십시오.
3. 되돌리기: `apply` 가 출력한 백업(`<HERMES_HOME>/backups/config/config.yaml.model-map.<시각>`)을 `config.yaml` 로 복사하고 재시작.

백업은 Hermes 자체 설정 백업과 같은 폴더에 둡니다. 직전 백업과 내용이 같으면 새로 만들지 않고, 최신 5개만 남깁니다. 예전 버전이 `config.yaml` 옆에 남긴 `config.yaml.before-model-map-*` 는 다음 `--apply` 때 그 폴더로 옮겨집니다. `--apply` 는 여러 번 실행해도 결과가 같습니다.

## 한계

- `delegate_task` 인자에 없는 정보(입력 토큰 수, 승인 필요 여부, 위험도, 쓰기 범위)는 판정에 쓰지 못합니다. 그래서 길이 할증·승인 규칙은 런타임에서 강제되지 않습니다.
- 능력 데이터는 스냅샷입니다. 새 모델을 추가하면 저장소에서 `python adapters/hermes/sync_plugin.py` 로 사본을 갱신해 커밋하고 `hermes plugins update routing-guard` 로 받아야 하며, 갱신 전에는 `strict_unknown_model: true` 인 경우 그 경로가 차단됩니다.
- 가드 자체에 예외가 나면 **통과시키고 경고 로그를 남깁니다**. 버그로 모든 위임이 막히는 쪽이 더 위험하기 때문입니다. 로그에서 `routing-guard: 검사에 실패해` 를 확인하십시오.
- 이 플러그인은 `model_map` 백엔드에만 관여합니다. `default`·`profile_routes` 백엔드에서는 아무것도 하지 않습니다.
