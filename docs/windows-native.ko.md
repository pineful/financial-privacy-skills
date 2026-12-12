# WSL2 없이 Windows에서 로컬 마스킹·복원

검증 대상은 Windows x64의 네이티브 CPython 3.12, 직접 연결된 로컬 NTFS, 공식 [age 1.4.0 Windows 배포본](https://github.com/FiloSottile/age/releases/tag/v1.4.0)입니다. WSL2 또는 Excel 앱 없이 파일을 처리하도록 구현했습니다. **Windows에서 합성 시험이 통과하기 전에는 해당 PC에서 검증됐다고 가정하지 마세요.** 개인 PC에서 실사용하기 전 반드시 아래 합성 시험을 통과시킵니다. 복원은 가린 사본 원본과 해당 암호화 복원표의 정확한 쌍에만 적용됩니다.

[권장 복원 설정: PowerShell에서 암호화 개인키와 로컬 복원 기록 준비](protected-local-restore.ko.md#windows-powershell)

## 1. 준비

- 사용자 PC와 운영체제가 무결하다는 전제입니다. 감염 여부를 진단하거나 메모리 유출을 막는 도구가 아닙니다. 네트워크 전체를 차단하지 않습니다.
- 검증한 `age.exe`, `age-keygen.exe`를 신뢰할 수 있는 로컬 설치 폴더에 두고 PATH를 설정하세요. 명령은 키 생성·암호화 때 이 두 실행 파일을 로컬에서 호출합니다. 파일을 처리하는 중에는 설치나 다운로드를 하지 않습니다.
- Excel 처리를 위한 Python 의존성을 합성 시험 전에 설치합니다. 인터넷이 금지된 기관에서는 승인된 내부 패키지 저장소 또는 검증된 오프라인 패키지를 사용합니다.
- OneDrive/Dropbox, 네트워크 드라이브, 앱이 접근하는 공유 작업 폴더는 쓰지 않습니다. 네이티브 명령은 일반 로컬 절대 경로를 받습니다. 실제 동기화 여부는 사용자가 확인해야 합니다.

```powershell
py -3.12 -m pip install -r requirements-reversible.txt
age --version
$env:PRIVACY_NATIVE_REQUIRE_AGE = '1'
py -3.12 -m unittest discover -s tests -p 'test_windows_local_security.py' -v
py -3.12 -m unittest discover -s tests -p 'test_native_reversible_cli.py' -v
py -3.12 -m unittest discover -s tests -p 'test_feedback_v6.py' -v
py -3.12 -m unittest discover -s tests -p 'test_feedback_v7.py' -v
```

위 명령은 업무 파일 대신 테스트가 자체 생성한 합성 메모와 Excel을 사용합니다. 통과, 스킵, 실패를 구분하세요. 테스트는 마스킹·복원의 진입점, NTFS 접근권한, 잘못된 키와 변조된 사본 거부를 검사합니다. Excel GUI 및 회사 PC의 설정은 이 테스트만으로 보증되지 않습니다.

## 2. 실제 명령 예시

현재 작업 폴더는 저장소, 작업 파일은 동기화되지 않는 전용 로컬 폴더라는 가정입니다. 새 로컬 복원 환경에서만 키와 기록 폴더를 만드세요. 기존 키나 올바르게 설정된 기록 폴더가 있다면 해당 생성 명령을 건너뜁니다. 기록을 남기지 않으려면 기록 설정과 복원 옵션을 생략할 수 있습니다. 위 자동 검사와 별도로, 실제 PowerShell에서 암호문구를 입력해 짝 검사와 두 복원 경로를 합성 파일로 시험하세요.

```powershell
py -3.12 scripts/privacy.py setup-local-keys --encrypt-identity
$audit = Join-Path $env:LOCALAPPDATA 'financial-privacy-restore-audit'
py -3.12 scripts/privacy.py setup-local-audit $audit
py -3.12 scripts/privacy.py mask 'C:\LocalWork\sample.xlsx' --output-dir 'C:\LocalWork\review-001'
py -3.12 scripts/privacy.py restore 'C:\LocalWork\review-001\masked.xlsx' 'C:\PrivateVault\JOB.age' --output 'C:\LocalWork\restored.xlsx' --confirm-local-restore --restore-audit-dir $audit
```

- 키 설정은 복원 컴퓨터/계정에서 한 번만 합니다. 기존 키를 덮어쓰지 않습니다. Windows 로컬 키는 `%LOCALAPPDATA%\financial-privacy` 아래에 보관합니다. 개인키에 다른 사용자의 접근권한이 설정되면 복원을 거부합니다. 관리자가 회사 정책에 따라 공개키만 마스킹 계정에 배치할 수 있습니다.
- `--layout auto`는 Excel 기본값입니다. 첫 줄이 열 제목인 표나 두 열의 항목–값 문서임을 확실히 아는 경우 `--layout columns` 또는 `--layout pairs`로 지정합니다. 인식하지 못한 제목이나 자유문은 별도로 검토합니다. 파일마다 원본은 약 5MB 이하, 보이는 단순 표의 검토 사본만 지원합니다. 수식·병합이 있어 보류되면 임의로 전송하지 말고, 필요할 경우 별도 값 전용 사본을 사용자 판단 아래 만들어 처음부터 처리합니다.
- 일반 가림 사본은 로컬 검토용입니다. 외부 처리가 필요하면 [최소 전송 경로](practical-release-gate.ko.md)를 따르고 승인된 최소 입력을 전송 직전에 검사합니다. `mapping.age`는 원본과 같은 등급으로 보관합니다. [키 사용 방식·보호 조치·한계](reversible-files.ko.md)를 확인하세요.

복원 명령의 `C:\PrivateVault\JOB.age`는 실제 경로의 예입니다. 기본 보관 위치는 `%LOCALAPPDATA%/financial-privacy/mappings`이며, 파일명은 가리기 명령의 `mapping` 결과를 사용합니다. 금액이 민감하면 `--mask-amounts`를 지정하세요.
