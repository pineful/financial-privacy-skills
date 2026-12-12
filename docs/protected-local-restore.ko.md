# 복원 PC 표준 설정: 암호화 개인키와 로컬 복원 기록

새 복원 환경에는 아래 두 가지를 함께 설정하는 것을 권장합니다. 기존 설치에는 자동으로 적용하지 않습니다. **개인키 암호화**는 암호문구 없이는 키 파일을 열 수 없도록 하고, **로컬 복원 기록**은 언제 어떤 복원 명령이 시작·완료·실패했는지 최소한으로 남깁니다. 두 기능은 서로 독립적입니다.

1. [설치·버전 확인](quickstart.ko.md#2-설치와-첫-합성-시험)을 먼저 하세요. 해당 코드에 두 옵션과 `setup-local-audit`가 있는지 `python scripts/privacy.py --help`에서 확인합니다. 승인된 PC의 직접 연 터미널에서 저장소 루트로 이동합니다. 복원표와 개인키, 복원 결과와 로그는 모델·공유·자동 동기화 폴더에서 제외합니다.
2. **기존 키가 없는 복원 PC/계정**에만 `setup-local-keys --encrypt-identity`를 한 번 실행합니다. age가 로컬 터미널에서 묻는 암호문구를 입력하고 별도의 승인된 보관소에 보관합니다. 인자, 셸 변수나 채팅에 넣지 마세요. 성공 상태는 `LOCAL_KEYS_READY`와 `AGE_PASSPHRASE`입니다. 암호화 개인키는 `identity.agekey.age`, 공개키는 `recipient.agepub`입니다. 가리기에는 공개키만, 짝 검사와 복원에는 암호문구가 필요합니다.
3. **기존 키나 복원표가 있는 계정**에서는 키 생성 명령을 건너뛰고, 아래의 기록 폴더 설정부터 시작합니다. 기존 키·위치·공개키·변환표는 덮어쓰거나 옮기지 않습니다. 새 키로 기존 대조표를 복원할 수 없습니다. 기존 키의 암호화 전환은 자동 지원하지 않습니다. 전환이 필요하면 기존 쌍과 접근 제한 백업을 그대로 보존하고, 같은 키로 복원이 되는지 별도 합성 환경에서 검증하는 운영 절차를 먼저 마련하세요. 같은 설정 폴더에 암호화·평문 개인키가 동시에 있으면 복원이 보류됩니다.
4. `setup-local-audit`로 키/대조표, 복원 출력, 저장소와 별개의 **새 절대 경로**에 사용자 전용 기록 폴더를 만듭니다. 이미 올바르게 설정된 폴더는 다시 만들 필요가 없습니다. Windows에서는 직접 연결된 로컬 NTFS가 필요합니다. Linux에서는 사용자 전용 모드(700)로 만듭니다. 폴더가 동기화되는지는 CLI가 확인할 수 없으므로 운영자가 확인합니다. E17은 감사 폴더 설정 오류입니다. 상대경로, 이미 있는 경로, 없는 부모 경로, 키와 겹치는 경로, 소유자 전용 권한 설정 실패를 안내에 따라 확인하세요.

### Windows PowerShell

```powershell
# 새 키 환경에서만:
py -3.12 scripts/privacy.py setup-local-keys --encrypt-identity

# 별도 사용자 전용 폴더 (처음 한 번):
$audit = Join-Path $env:LOCALAPPDATA 'financial-privacy-restore-audit'
py -3.12 scripts/privacy.py setup-local-audit $audit
```

### Linux 셸

```bash
# 새 키 환경에서만:
python3 scripts/privacy.py setup-local-keys --encrypt-identity

# 아래 위치가 승인된 비동기화 로컬 폴더인지 먼저 확인:
audit="$HOME/.financial-privacy-restore-audit"
python3 scripts/privacy.py setup-local-audit "$audit"
```

### 두 복원 명령에 기록 옵션을 붙이기

아래 `AUDIT_DIR`는 위에서 설정한 절대 경로로 바꿉니다. Windows PowerShell에서는 따옴표를 포함해 `"$audit"`로, Linux에서도 `"$audit"`로 넘기면 됩니다. `MASKED`는 로컬에서 최초 발급한 사본, `MAPPING`은 해당 사본과 같은 작업의 실제 암호화 대조표입니다. 먼저 합성 자료로 두 명령을 확인하세요.

```text
python scripts/privacy.py check-pair MASKED.txt MAPPING.age
python scripts/privacy.py restore MASKED.txt MAPPING.age --output NEW_ORIGINAL.txt --confirm-local-restore --restore-audit-dir AUDIT_DIR

python scripts/privacy.py plan-result EDITED.txt --pair MASKED.txt MAPPING.age
python scripts/privacy.py restore-result EDITED.txt --pair MASKED.txt MAPPING.age --approval-digest REVIEWED_DIGEST --output NEW_RESULT.txt --confirm-local-restore --restore-audit-dir AUDIT_DIR
```

`REVIEWED_DIGEST`에는 계획과 편집 결과를 검토한 뒤 그 계획의 승인 해시를 넣습니다. 첫 명령은 최초 원본 바이트를 복원하고, 두 번째 복원 명령은 편집된 결과 안의 확인된 토큰만 되돌립니다. 암호문구 입력은 복원표를 여는 횟수에 따라 반복될 수 있습니다. Windows PowerShell에서 실제 암호문구 입력까지 포함한 합성 왕복이 해당 PC에서 통과하기 전에는 업무에 적용하지 마세요.

기록은 **옵션을 붙인 복원 호출**에만 남습니다. UTC, 작업 종류, 랜덤 사건 ID, 단계만 기록하고 파일명·경로·원문·개인키·토큰을 남기지 않습니다. `started`를 기록하지 못하면 출력하지 않습니다. `started`만 남았거나 E16과 함께 출력이 이미 생겼다는 메시지가 나오면 해당 출력 여부와 종료 기록을 별도로 확인하세요. 명시 확인을 거친 복원은 대조표를 열기 전에 기록을 시작하므로, 암호문구가 틀리거나 복원 검증이 실패한 경우에도 같은 사건의 `failed`가 남습니다. 실패 사유나 암호문구는 기록하지 않습니다. 짝 검사·계획 전용 명령, 명시 확인 없는 호출, 감사 기록 시작 전 거부는 기록 대상이 아닙니다. 위변조 방지나 중앙 수집을 보장하지 않습니다. 기존 실행이나 다른 백엔드를 감시하지 않습니다. 기본 네트워크 차단 설정은 바뀌지 않습니다. [상세 복원 원리](reversible-files.ko.md) · [편집 결과 검토 절차](cloud-result-local-restore.ko.md).


### 엑셀을 가공한 결과만 복원할 때

처음부터 엑셀 원본 통합문서가 대응표에 포함되지 않도록 가리기 단계에서 다음 경로를 선택하세요. 이미 만들어진 대응표는 바뀌지 않습니다.

```text
python scripts/privacy.py mask INPUT.xlsx --output-dir REVIEW_DIR --xlsx-result-only
python scripts/privacy.py check-pair MASKED.xlsx MAPPING.age
python scripts/privacy.py plan-result EDITED.xlsx --pair MASKED.xlsx MAPPING.age
python scripts/privacy.py restore-result EDITED.xlsx --pair MASKED.xlsx MAPPING.age --approval-digest REVIEWED_DIGEST --output NEW_RESULT.xlsx --confirm-local-restore --restore-audit-dir AUDIT_DIR
```

이 경로는 원본 파일을 재생성하지 않습니다. 편집 결과 속 확인된 토큰만 복원하고, 로컬 대응표에는 복원에 필요한 원래 값이 여전히 있으므로 암호화된 대응표와 키를 따로 보관하세요. 원본 바이트가 필요한 작업은 원본을 별도로 보존하세요. 기존 기본 설정(일치 사본에서 원본 전체 복원, 감사 명시 설정, 기존 키 관리)은 호환성 때문에 바꾸지 않았습니다.
