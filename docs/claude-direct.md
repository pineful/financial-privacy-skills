# Claude Code: MCP 없는 가리기·복원 (실험)
 
`스킬 → 지정 서브에이전트 → 제한된 Python 명령`으로 작동합니다. Claude용 MCP 서버를 설치하거나 등록할 필요가 없습니다. Codex와 Gemini의 기존 설정은 변하지 않습니다.

## PC에서 실행하기 (기본)

1. 사용자 PC에서 최신 작업 버전의 저장소를 열고 [운영체제별 로컬 설치](reversible-files.ko.md)를 따라 Python, age 1.4와 지원 파일 의존성을 준비합니다. 전용 Python이 필요하면 Claude와 같은 터미널에서 가상환경을 활성화합니다. 셸의 `python`이 검토한 로컬 Python인지 확인합니다.
2. Claude Code를 **저장소 루트의 신뢰된 로컬 프로젝트**로 엽니다. 프로젝트 훅을 허용할지 먼저 코드를 검토합니다. `.claude/`만 전역 폴더에 복사하지 않습니다. 훅이 정책상 비활성화돼 있으면 검증된 독립 CLI를 쓰고, 보호 기능을 끄거나 권한 우회 옵션을 사용하지 않습니다.
3. Claude가 아닌 **사용자 PC 터미널**에서 `python scripts/local_job_broker.py stage-mask <절대경로>`로 합성 문서를 등록합니다. Claude의 모델 접근 범위 밖에 원본·키를 둡니다. Claude 입력에는 `/mask-financial-pii JOB_ID`만 씁니다.
4. 모델 결과가 있다면 [로컬 복원 검토](cloud-result-local-restore.ko.md) 후 `stage-restore-result`로 별도 등록하고 `/restore-financial-pii JOB_ID`를 씁니다. 가리기 후 복원은 자동 실행되지 않습니다. 텍스트 본문, 경로, 원본, 대조표, 키는 모델에 넘기지 않습니다.

## Claude Code Cloud (기본 미사용, 별도 동의)

**이 모드는 클라우드 업로드 전에 가리는 기능이 아닙니다. 원본은 이미 Claude Code Cloud VM 안에 있습니다. 키·암호화 대조표·복원본도 같은 VM에 남고 만료나 재생성 시 유실될 수 있습니다. 장기 보관이나 클라우드 무전송을 보장하지 않습니다. 실제 업무 문서는 해당 VM과 보관 정책이 승인된 경우에만 다루세요.** 웹 채팅 첨부 기능과 별개입니다.

1. 저장소·Python·age 1.4를 준비하고 합성 데이터로 먼저 시험합니다. 사용자에게 위 경고를 먼저 보여주고 해당 VM 안 보관을 확인받습니다. 이 동의 없이 사용자 대신 확인 플래그를 붙이지 않습니다.
2. VM에서 `python scripts/claude_local_job.py cloud-setup --accept-cloud-storage`를 실행합니다. PC 개인키를 복사하지 않고 VM 전용 키를 생성합니다. 작업 영역은 Git 저장소 밖의 `~/.financial-privacy-claude-cloud/`이며, 새 키나 결과를 Git에 넣지 않습니다.
3. VM에 이미 있는 파일을 승인된 전용 `inputs/` 아래에 배치한 뒤 `python scripts/claude_local_job.py cloud-stage-mask /절대경로 --accept-cloud-storage`로 등록합니다. 등록기는 경로가 전용 영역 안에 있는지 확인하며 업로드하지 않습니다. Claude에는 `/mask-financial-pii cloud JOB_ID`만 줍니다.
4. 복원은 `cloud-plan-result 결과 --pair 가린사본 대조표 --accept-cloud-storage`로 계획을 검토하고, `cloud-stage-restore 결과 --pair 가린사본 대조표 --approval-digest DIGEST --accept-cloud-storage --confirm-cloud-restore`로 별도 승인합니다. 위 명령들은 모두 같은 `python scripts/claude_local_job.py`에 붙입니다. 이후 `/restore-financial-pii cloud JOB_ID`로 실행합니다. 결과는 VM의 비공개 작업 폴더에만 저장합니다.

Cloud 등록 명령이 작업 ID·작업 종류·정확한 요청 바이트에 묶인 승인 기록을 VM 안에 생성합니다. 서브에이전트에는 작업 ID만 전달합니다. 이전 버전에서 발급받은 Cloud 작업표는 이번 버전에서 다시 등록해야 합니다. 복원은 여전히 별도 계획 검토와 승인이 필요합니다.

## 정확히 보장하는 범위

- 포크된 서브에이전트에 Bash만 노출하고, 검토한 프로젝트 훅은 오직 지정 역할·작업 ID의 정확한 명령만 허용합니다. 실행기도 훅의 일회성 표가 없으면 작업하지 않습니다. 훅은 일반 도구 권한·승인 절차를 우회하지 않습니다. Claude가 프로젝트 경로 변수를 제공하지 않으면 현재 저장소 루트에서만 실행합니다. Cloud 실행 실패에는 원문이나 경로 없이 고정 단계 이름만 표시합니다. **Claude 훅은 OS 수준 보안 격리가 아닙니다.** 모델과 동일 OS 계정의 다른 셸·도구 권한까지 격리해야 하는 실무라면 별도 권한으로 처리기를 격리하거나 독립 CLI를 사용하세요.
- 같은 로컬 작업 저장소에서 네 실행 슬롯을 공유합니다. 다 차면 `BUSY`이며, 대기 중인 작업 ID는 소비되지 않습니다. 키와 작업 저장소가 분리된 PC/Cloud 간에는 슬롯도 별개입니다.
- 작업 ID와 상태만 모델에 전하고 클라우드 저장 영수증에는 고정 경고를 더합니다. 외부 전송·업로드·Git 커밋은 하지 않습니다. 가려진 일반 사본도 자동으로 모델에 넣지 않습니다.
- 합성 파일로 실행기·훅·키 분리·복원·동시 실행을 검사합니다. 로그인한 실제 Claude Code의 서브에이전트 호출 및 호스팅 VM에서의 훅 동작은 별도 검증이 필요합니다. [Claude Code 훅](https://code.claude.com/docs/en/sub-agents#define-hooks-for-subagents) · [Cloud VM](https://code.claude.com/docs/en/claude-code-on-the-web)

## English

Claude Code calls scoped Python through a dedicated subagent; no MCP registration is required. Trust the reviewed repository in a local Claude Code session, set up Python and age 1.4, stage an eligible file locally, then pass only the opaque job ID to `/mask-financial-pii`. Restoration requires its own reviewed plan and staged ID; use `/restore-financial-pii`. Only a successful guard issues the short-lived launch ticket. A hook is not OS isolation.

For Claude Code Cloud, first tell the user the file is already hosted, that the separate key, encrypted mapping and restored file stay on the same VM, and that they may disappear when the VM expires. Do not copy PC keys or files there. With explicit approval, run `cloud-setup` and the staging commands documented above with `--accept-cloud-storage`, and use `/mask-financial-pii cloud JOB_ID` or `/restore-financial-pii cloud JOB_ID`. Cloud staging binds consent to the exact staged request, job ID, and operation. Older Cloud jobs must be re-staged; never append approval text to a slash command. State reports are not export authorizations. Live authenticated Claude Code and a hosted VM have not been validated.

## 日本語

Claude Code は専用サブエージェントから限定された Python コマンドを呼び出します。MCP の登録は不要です。信頼したローカルプロジェクトで Python と age 1.4 を準備し、ファイルを事前登録してから `/mask-financial-pii` にジョブ ID だけを渡します。復元は別途計画を確認・承認してから `/restore-financial-pii` で行います。フックが実行されない場合は処理を中止します。フックは OS の隔離機能ではありません。

Cloud では原本がすでにクラウドにあり、鍵・暗号化対応表・復元結果も同じ VM 内に保持されます。VM が失効すると失われる可能性があります。明示的な同意を得てから上記手順の `--accept-cloud-storage` と `cloud JOB_ID` を使用してください。承認は VM 内のジョブ ID・処理種別・依頼データに紐付けます。旧版で登録した Cloud ジョブは再登録してください。端末の鍵やファイルを移送しません。認証済みの Claude Code と実際のホスト VM での動作は未検証です。

## Claude Cloud 훅 진단 (합성 시험 전용)

실제 문서 작업과 분리한 합성 전용 세션에서만 사용합니다. 인증된 Claude Cloud 세션과 VM 보관에 동의한 합성 작업을 준비합니다. 해당 VM에서 `python scripts/claude_local_job.py cloud-hook-probe arm --accept-cloud-storage`로 3분간 관찰을 켠 뒤, 도구 하나씩 실행하고 같은 명령의 `arm`을 `status`로 바꿔 결과를 확인합니다.

- 단계가 비었다면 Python 훅 코드에 진입했다는 증거가 없습니다. 훅 미호출, 훅 프로세스 기동 실패, 관찰 경로 차이는 구분해서 확인합니다.
- `entered` 이후에 멈추면 마지막 단계로 볼 때 입력 해석, 명령 형식, 작업 영역, 승인 기록 또는 실행표 쓰기 중 어디까지 도달했는지 알 수 있습니다.
- `ticket-issued`는 실행표를 썼다는 뜻일 뿐입니다. 프로그램의 소비와 처리 완료는 별도의 상태 코드와 결과 존재를 확인합니다.

관찰은 고정된 단계 이름만 기록합니다. 파일 경로, 명령 인자, 작업표 ID, 원문, 키, 오류 상세는 기록하지 않으며, 훅 실패 시 실행을 허용하지도 않습니다.
