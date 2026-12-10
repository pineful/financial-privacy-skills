# 로컬 CLI 벤더 어댑터 (실행 검증 전 후보)

> Optional experiment. The default for masking, map checks and separately approved local restoration is `python scripts/privacy.py`. Do not route a standalone action through a model, MCP or a subagent.

이 어댑터는 사용자 PC에서 작동하는 CLI 전용입니다. **웹 채팅, Claude Cowork/Cloud, Gemini 웹, Codex Cloud에는 설치하지 않습니다.** 로컬 작업 폴더와 로컬 LLM은 다른 개념입니다. Claude 또는 Gemini의 모델 문맥은 클라우드로 전송될 수 있습니다. 모델이 접근 가능한 작업 폴더에는 소스 코드와 합성 데이터만 두고, 원본·대조표·키·복원 결과는 자동 동기화되지 않는 별도 로컬 보관 위치에 둡니다. 가린 자료는 로컬 검토용이며, 별도의 최소 JSON 후보만 정책과 승인 범위 안에서 외부 처리를 고려합니다.

## 연결 상태와 진입점

| 클라이언트 | 어댑터 파일 | 호출 방식 |
|---|---|---|
| Claude Code | `.claude/skills/` · `.claude/agents/` | `/mask-financial-pii JOB_ID`, 별도 명시적 `/restore-financial-pii JOB_ID`. `context: fork`와 `agent:`가 전용 작업자를 새로 시작합니다. |
| Gemini CLI | `.gemini/skills/` · `.gemini/agents/` | 대화에서 `gemini-mask-financial-pii` 또는 `gemini-restore-financial-pii`와 작업표만 지정합니다. 스킬이 해당 이름의 전용 작업자에게 위임하도록 지시합니다. 동명 `.agents/skills/`가 우선하므로 Gemini 스킬 이름은 분리합니다. |
| Codex | `.agents/skills/` · `.codex/agents/` | [프로젝트 안내](../README.md)를 따릅니다. |

등록된 스킬을 자동 제안하는 것은 모델의 선택이며 권한 강제가 아닙니다. 파일 첨부·경로 노출·전송의 선행 방지에는 로컬 처리기와 환경 권한이 필요합니다. 첫 검증에는 합성 입력만 사용하고, 새로운 CLI는 설치할 때 공식 릴리스와 현재 필요한 설정을 먼저 확인합니다.

## 로컬 처리 계약: 미설치 상태가 기본

이 저장소는 벤더 연결용 프롬프트와 정확한 도구 허용 목록, 선택 사항인 [로컬 stdio 중계기](../scripts/local_job_broker.py)를 제공합니다. **자동 설치, 글로벌 권한 변경, 원격 MCP 연결 및 웹 업로드는 포함하지 않습니다.** 검증된 로컬 통합이 없다면 스킬은 처리하지 않습니다. 사용자가 직접 실행하는 [독립 로컬 CLI](reversible-files.ko.md)를 사용할 수 있습니다.

프로젝트를 검토하고, 로컬 키 설정과 합성 파일 검증을 마친 뒤, 사용자 PC 터미널에서 필요한 클라이언트에만 연결합니다. 아래에서 Python 실행 파일과 프로젝트의 절대 경로는 실제 위치로 바꿉니다. 대화 프롬프트에는 이 경로나 설정을 적지 않습니다.

```text
claude mcp add --scope local --transport stdio financial-privacy-local -- "/absolute/python" "/absolute/repo/scripts/local_job_broker.py" serve
codex mcp add financial-privacy-local -- "/absolute/python" "/absolute/repo/scripts/local_job_broker.py" serve
gemini mcp add --scope project --transport stdio financial-privacy-local "/absolute/python" "/absolute/repo/scripts/local_job_broker.py" serve --include-tools=mask_job,restore_job
```

위 Codex 명령은 사용자 설정에 등록합니다. 실험할 때는 별도 `CODEX_HOME`을 사용하거나, 승인된 프로젝트의 `.codex/config.toml`에 같은 stdio 서버를 등록하여 적용 범위를 제한하세요. 등록 없이 스킬만 쓰면 로컬 CLI 안내로 끝납니다. 프로젝트 폴더에서 CLI를 다시 시작합니다. 실행 경로와 실제 로컬 stdio 연결을 먼저 확인하고, 자동 승인 옵션은 사용하지 않습니다. Gemini가 만드는 기기별 `.gemini/settings.json`은 커밋하거나 공유하지 않습니다. 연결이 없는 환경에서는 해당 전용 작업자의 생성 자체가 거부될 수도 있으며, 이것도 파일 처리 대신 보류할 상황입니다.

작업 등록은 **AI 세션이 아닌 로컬 터미널**에서 합니다. 아래 입력은 실제 사용 시 로컬의 절대 경로로 교체하고, 초기 검증에는 합성 파일만 씁니다.

```text
python scripts/local_job_broker.py stage-mask /local/input.xlsx --layout columns
python scripts/local_job_broker.py stage-restore-result /local/result.xlsx --pair /local/masked.xlsx /local/mapping.age --approval-digest DIGEST --confirm-local-restore
```

두 번째 명령은 별도로 받은 AI 결과를 사람이 확인하고, 엔진의 `plan-result`로 정확한 결과·대조표 조합의 승인 다이제스트를 확인한 뒤에만 씁니다. 서로 다른 원본 사본을 사용했다면 `--pair`를 필요한 만큼 반복합니다. 출력된 `job_id`만 위 표에 있는 스킬에 넘깁니다. 결과는 OS의 로컬 `financial-privacy/jobs/<JOB_ID>/` 아래에 생깁니다(가리기는 `result/`, 결과 복원은 `restored.<확장자>`).

직접 통합을 구축·감사할 경우 모델 접근 경로와 파일 처리 경로를 분리합니다.

- 관리자 검증을 받은 로컬 **stdio 전용** 중계기만 사용할 수 있습니다. 서버 별칭은 `financial-privacy-local`, 동작 이름은 `mask_job`과 `restore_job`입니다. 별칭이 같다고 신뢰하면 안 됩니다. 실제 실행 파일, 권한, 연결 전송 방식, 서명·해시, 모델이 볼 수 있는 표준출력과 오류 응답을 승인된 호스트 밖에서 검증합니다. 원격 호출·자동 승인·임의 명령 실행과 경로 인자를 허용하지 않습니다.
- 로컬 화면이나 터미널에서 작업을 등록하고 128비트 무작위 식별자(소문자 16진수 32자)를 받습니다. 모델에게 보내는 호출 인자는 `job_id`만입니다. 로컬 처리기는 스키마를 서버 쪽에서도 엄격히 검사하고 식별자를 행위·모드·요청자·현재 승인·출력 위치에 묶습니다. 가리기는 로컬 등록 시점의 파일 바이트와 실행 시점에 실제로 읽은 바이트가 같을 때만 진행하며, 결과 복원은 승인된 결과 파일과 대조표의 바이트까지 검사합니다. 같은 작업표가 두 번 사용되지 않도록 중계기가 원자적으로 작업을 선점합니다. 업무에서 사용해야 하는 만료 정책이나 운영자 권한 분리는 배포자가 별도로 강제해야 합니다. 식별자가 비밀이나 복원 승인 자체가 되면 안 됩니다. 새 작업표마다 새 작업 폴더를 만들고 성공·실패를 분리합니다.
- `mask_job`은 가린 사본과 파일별 암호화 대조표를 로컬에 쓰고 `REVIEW_REQUIRED`를 반환합니다. 주소를 남기는 예외는 `LOCAL_ONLY`로 표시하며 외부 검토 후보로 취급하지 않습니다. 두 상태 모두 전송 승인이 아닙니다. `restore_job`은 새 별도 로컬 승인 범위에만 복원하며 `RESTORED_LOCAL` 또는 `BLOCKED`를 반환합니다. 하나의 중계기에 네 작업이 실행 중이면 추가 호출은 `BUSY`입니다. 이때 해당 작업표는 소비되지 않지만 사용자가 대기를 확인하기 전까지 자동 재시도하지 않습니다. 원래 파일 되돌리기와 AI가 편집한 결과의 토큰 복원은 다른 모드입니다. 배포된 엔진이 해당 모드를 지원하지 않으면 보류합니다. 로컬 처리기가 사용자 권한과 승인 범위를 강제해야 하며, 프롬프트만으로 밖의 파일이나 권한에 대한 접근을 통제할 수 없습니다.
- 모델에 줄 응답은 허용된 경우의 작업 ID와 열거된 상태 코드뿐입니다. 원본·가린 사본·복원 결과의 본문, 경로, 키와 대조표를 넣지 않습니다. 성공 결과와 오류 로그의 같은 제한을 나란히 검증해야 합니다. 이 작업자는 전송하지 않으며, 가린 사본은 로컬 검토용입니다.

## 동시 요청과 검증

자동 검사 `evaluation/ci/vendor_cli_smoke.sh`는 격리된 합성 환경에서 Claude Code 2.1.337과 Gemini CLI 0.73.0으로 프로젝트의 stdio 연결을 확인하고 Gemini 전용 스킬 2개의 검색을 확인합니다. 로그인, API 호출, 모델의 스킬 선택, 실제 서버 전송 또는 사용자 PC의 권한 분리를 검사하지 않습니다. 별도의 로컬 중계기 시험은 허용 인자와 상태 코드, 승인 없는 복원 거부를 검사합니다.

합성 환경에서 Codex CLI 0.172.0-alpha.2는 등록 목록, Claude Code 2.1.337 및 Gemini CLI 0.72.1은 stdio 연결 상태까지 확인했습니다. Gemini CLI의 전용 스킬 두 개도 목록에서 확인했습니다. **이는 모델이 실제로 스킬을 불러 전용 작업자를 하나만 시작했다는 증거는 아닙니다.**

각 호출은 다른 작업표와 대응 전용 작업자를 사용합니다. Claude Code는 같은 포크 스킬을 앞선 실행 중 호출하면 뒤 이은 호출의 완료를 대기하는 경우가 있으며 비대화형 모드에서도 대기합니다. Gemini 및 Codex의 동시 처리·입력 전달은 설치한 버전과 런타임에 따라 확인해야 합니다. 즉시 병렬성이나 고객 PC의 권한 분리를 보장하지 않습니다.

배포 전에 각 로컬 CLI에서 정확한 버전과 합성 테스트로 다음을 확인합니다. (1) 올바른 이름의 전용 작업자 한 개 생성 (2) 두 작업의 상태·권한·출력 분리 (3) 잘못된 작업표·다른 요청의 대조표·미지원 모드 거절 (4) 연결 미설치·원격 연결·승인 없음에서 파일을 읽지 않고 거절 (5) 가리기 후 복원이 자동 호출되지 않음. CLI에서 실제 위임을 관찰하기 전까지는 설정 검증만 완료된 것으로 표시합니다.

공식 참고: [Claude Code 포크 스킬](https://code.claude.com/docs/en/skills#run-skills-in-a-subagent) · [Claude Code 커스텀 작업자](https://code.claude.com/docs/en/sub-agents) · [Gemini CLI 스킬](https://geminicli.com/docs/cli/skills/) · [Gemini CLI 서브에이전트](https://geminicli.com/docs/core/subagents/) · [Gemini CLI MCP 도구 이름](https://geminicli.com/docs/tools/mcp-server/#3-tool-naming-and-namespaces).

일반 프롬프트만으로 로컬 스킬을 항상 우선 호출하는 동작은 아직 검증하지 않았습니다. 주소 예외가 필요하면 [지원되는 TXT 범위](practical-release-gate.ko.md#주소-예외-로컬-txt-검토본-전용)에서 로컬 터미널의 `stage-mask --address-policy`로 명시합니다. 모델에는 작업 ID 외 입력을 주지 않으며, 이 예외는 외부 전송 허용을 뜻하지 않습니다.
