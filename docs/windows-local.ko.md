# Windows 데스크톱에서 로컬로 파일 가리기·복원

Windows에서 보이는 앱 화면은 실제 실행 위치가 아닙니다. 이 문서가 설명하는 기존 WSL2 경로는 **Windows 데스크톱 앱/PowerShell → 로컬 WSL2 → 오프라인 처리기**입니다. Windows 파일을 읽을 수 있지만 파일과 키를 클라우드에 보내는 경로가 아닙니다. WSL1, 호스팅 환경, 차단에 실패한 환경으로는 자동 우회하지 않고 보류합니다. WSL2를 사용하지 않는 별도 경로는 [Windows 네이티브 안내](windows-native.ko.md)를 참고하세요.

## 1. 처음 한 번 준비

- 관리자/조직 정책에 따라 [Microsoft Windows WSL 설치 안내](https://learn.microsoft.com/windows/wsl/install)로 WSL2를 준비합니다. PowerShell에서 `wsl --list --verbose` 결과가 **VERSION 2**인지 봅니다. 설치나 앱의 샌드박스 해제는 이 도구가 수행하지 않습니다.
- 후보 소스를 WSL 배포판의 Linux 사용자 홈, 예를 들어 `/home/analyst/financial-privacy-skills`에 풉니다. `/mnt/c`나 OneDrive 아래에 프로그램과 키를 두지 마세요. 검증한 age 1.4.0의 Linux용 `age`·`age-keygen`을 WSL의 `~/.local/bin` 또는 관리자 경로에 배치하고 `age --version`을 확인합니다. [age 공식 릴리스](https://github.com/FiloSottile/age/releases/tag/v1.4.0)
- Windows용 Python 3가 있는 PowerShell이라면 아래처럼 호출합니다. `C:\tools\privacy\scripts\privacy_windows.py`는 예시로, Windows에서 읽을 수 있는 프로젝트 사본의 런처 경로입니다. WSL 쪽 작업 소스는 별도로 준비합니다. 원본 위치나 내용을 모델에게 첨부하지 않습니다.

```powershell
$launcher = 'C:\tools\privacy\scripts\privacy_windows.py'
$local = @('--distro', 'Ubuntu-24.04', '--wsl-repo', '/home/analyst/financial-privacy-skills')
py -3 $launcher @local check
py -3 $launcher @local self-test
```

`self-test`가 `WSL2_SYNTHETIC_ROUNDTRIP_OK`를 돌려주면 실제 사용자 키나 서류를 건드리지 않고 해당 앱/셸에서 가상 파일 왕복을 확인한 것입니다. 실패 시 관리자 정책 또는 런타임을 정상 경로에서 점검하며, 차단을 풀어 실제 문서를 보내지 않습니다. 이 저장소의 자동 테스트는 런처 인수 전달을 모의하고, 검증된 Linux에서 실제 암호화 왕복도 확인합니다. 별도의 실제 Windows PC/WSL2 실행 기록이 없다면 앱에서 검증됐다고 간주하지 않습니다.

## 2. Codex와 Claude Code 앱에서

- **Codex Windows:** 앱에서 제공되는 경우 WSL 배포판을 선택하고 로컬 작업을 사용합니다. [OpenAI 공식 도움말](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan). 이미 로컬 WSL 셸에서 실행되고 있으면 Windows Python 런처를 거치지 않고 `python3 scripts/privacy_wsl_worker.py self-test`를 사용합니다.
- **Claude Code:** [공식 설치 안내](https://code.claude.com/docs/en/overview)에 맞춰 로컬 WSL에서 실행하거나, Windows 로컬 셸이 있는 경우 명시적인 Windows 런처로 WSL2를 호출합니다. 웹/원격 세션과 구분합니다.
- 앱 화면만 보고 구분하기 어렵다면 작업에서 `self-test`를 실행해 성공 상태를 확인하세요. 해당 앱에서 로컬 도구 호출이 승인되지 않는 경우, 같은 PC의 PowerShell에서 이 명령을 직접 실행할 수 있습니다. 앱의 광범위한 파일 권한이나 원격 환경 변경을 제안하는 이유는 아닙니다.

## 3. 마스킹과 복원

```powershell
# 복원 계정에서 처음 한 번. 키는 Windows나 채팅에 복사하지 않습니다.
py -3 $launcher @local setup-local-keys
# 합성 파일부터. Job 이름에는 이름·고객번호를 넣지 않습니다.
py -3 $launcher @local mask 'C:\offline\sample.txt' --job job-001

# 복원은 같은 WSL2 내 승인된 작업 폴더에서만, 별도 요청을 받은 경우만.
py -3 $launcher @local restore '/home/analyst/.local/share/financial-privacy/work/job-001/masked.txt' '/home/analyst/.local/share/financial-privacy/work/job-001/mapping.age' --output-name restored.txt --confirm-local-restore
```

출력·변환표·복원본은 WSL 계정의 `~/.local/share/financial-privacy/work` 아래에만 저장됩니다. Windows의 `\\wsl.localhost\배포판\home\사용자\...`에서 승인된 결과를 볼 수 있지만, 변환표·원본·복원본은 외부 LLM에 첨부하지 않습니다. 파일명 손보기는 매칭에 영향을 주지 않지만 다른 쌍·수정한 사본은 복원하지 않습니다. 다른 PC/배포판에서는 개인키를 승인된 내부 절차로 이전하지 않으면 복원할 수 없습니다. 영구 WSL 배포판의 키는 앱 채팅이 바뀌어도 유지되지만 배포판을 삭제하면 그 안의 키도 잃을 수 있습니다.

Windows 파일은 로컬 고정 드라이브만 지원합니다. 임의 UNC 네트워크 경로, 이동식 드라이브, 다른 WSL 배포판, 신뢰를 확인할 수 없는 변환 결과는 막습니다. 고정 드라이브도 동기화 서비스가 포함될 수 있으므로 사용자가 오프라인 폴더를 선택해야 합니다. Windows 호스트·관리자 또는 같은 OS 계정 권한까지 제한하는 제품은 아닙니다. 실제 금융정보는 로컬 마스킹과 별도 복원 계정을 구성하고, 원문에 대한 실서비스 정책 및 WSL2 자체 통제를 먼저 확인합니다.
