# 클라우드에서 가공한 결과를 내 PC에서 복원하기

> 이 문서의 토큰 왕복은 로컬·합성 호환 시험용입니다. 일반 검토용 가림 사본을 전송하는 절차가 아닙니다. 실무에서 먼저 [최소 전송 경로](practical-release-gate.ko.md)를 확인하세요. 기본 모드는 토큰·필수 행이 누락되면 승인 해시를 발급하지 않습니다. 의도적으로 행·열을 제외한 결과만 아래의 별도 검토 모드를 사용합니다.

**원본, 암호화 대조표, 개인키, 복원본은 모델 채팅·클라우드 작업 폴더·동기화 폴더에 올리지 않습니다.** 사용자 PC의 운영체제와 로컬 프로그램이 무결하다고 전제합니다. 로컬 에이전트도 모델 자체는 클라우드일 수 있습니다. 별도 권한으로 원본을 격리하지 않았다면 스킬 지침은 운영체제 접근 제한을 대신하지 않습니다. 클라우드 채팅 및 클라우드 작업 공간은 지원 경로가 아닙니다.

로컬에 복원 기록을 남기려면 [복원 PC 표준 설정](protected-local-restore.ko.md)에 따라 `restore-result`에 `--restore-audit-dir`를 지정합니다.

## 파일을 단순히 결합할 때

머리글 이름이 같은 한 시트짜리 단순 엑셀 파일을 줄 단위로 이어 붙이는 데는 클라우드가 필요 없습니다. 머리글 순서가 달라도 첫 파일의 열 순서로 맞춥니다. 숨은 행·열·여러 시트·수식·병합·모호한 머리글은 보류합니다. 원본은 그대로 두고 새 파일만 만듭니다.

```sh
python scripts/merge_xlsx_local.py ABSOLUTE_INPUT_FOLDER --output ABSOLUTE_NEW_XLSX
```

로컬 Codex 프로젝트에서의 요청 예: “이 폴더의 엑셀을 열 이름으로 맞춰서 합쳐줘. 원본 파일을 모델에 읽히거나 업로드하지 말고, 로컬 기존 파일은 그대로 둬.” 민감한 경로나 원문을 대화에 넣지 말고 필요시 위 명령을 로컬 터미널에서 실행하세요.

## 모델의 편집이 실제로 필요할 때

1. [로컬 키 설치](reversible-files.ko.md) 및 형식 제한을 확인합니다. 입력 파일 A와 B를 **각자 다른 새 폴더**에 가립니다. 각 가린 사본과 정확히 짝이 맞는 암호화 대조표는 로컬에 함께 보존합니다. 각 원본 데이터에 대한 마스킹이 충분한지는 사람이 판단합니다. 이 복원 경로는 동일 확장자의 UTF-8 TXT 또는 첫 행에 고유한 머리글이 있는 단순 XLSX를 최대 16쌍 지원합니다. XLSX 서식은 복사하지 않고, 가려졌던 셀 값은 안전한 텍스트로 되돌립니다.
2. XLSX라면 최초 발급한 가린 사본과 그 사본에 대응하는 암호화 대조표를 로컬에서 확인한 뒤, 가린 사본에 `prepare-result-xlsx`로 무작위처럼 보이는 행 식별자 열을 붙인 **별도 검토본**을 만듭니다. 원본과 최초 가린 사본은 변경하지 않습니다. 두 파일이면 내보내기 검토본도 각각 만듭니다. TXT는 행 식별자를 붙이지 않습니다. 합성 응답을 만들어 로컬에서 시험합니다. 예: “표를 열 이름으로 맞춰 합쳐줘. 헤더 이름은 유지하고, 행 순서를 바꿀 때는 `__FP_ROW_ID__`와 나머지 값을 함께 옮겨줘. `ZPRIV2_` 토큰이나 행 식별자는 바꾸거나 새로 만들지 마.” 모델은 원래 값을 알 필요가 없습니다.
3. 결과를 로컬 폴더에 내려받아 확인합니다. 새 파일의 지원 형식과 복원될 위치가 목적과 맞는지 확인합니다. 로컬 프로그램은 원래 메모나 통합문서를 통째로 덮어씌우는 대신, 새 결과의 알려진 토큰만 되돌립니다. 원래 맵과 짝이 아닌 가린 사본, 검증되지 않은 토큰, 중복 토큰, 또는 승인 후 변경된 파일은 보류합니다. 모델이 일부 토큰을 통째로 빼면 없는 값을 만들어 복원하지 않습니다. XLSX에서 유효한 토큰이어도 기존 행 식별자와 머리글이 맞지 않으면 중단합니다. 행·열 순서만 바꾸는 것은 허용하며 복원본에는 식별자 열을 남기지 않습니다. 이 검사는 토큰과 식별자가 함께 옮겨지거나 다른 업무 값이 바뀐 경우의 의미까지 검증하지는 못합니다. TXT 역시 위치 고정이 없으므로 두 경우 모두 사람이 최종 내용을 비교해야 합니다.
4. 로컬 터미널에서 `plan-result`를 실행하고 상태·누락 개수와 가린 결과의 배치를 직접 검토합니다. `--pair`는 각각 **로컬에서 최초 발급한** 가린 사본과 암호화 대조표입니다. 모델이 반환한 파일이나 대조표를 신뢰된 짝으로 등록하지 않습니다.

```sh
python scripts/privacy.py prepare-result-xlsx A/masked.xlsx --mapping /private/vault/JOB_A.age --output REVIEW-A.xlsx
python scripts/privacy.py prepare-result-xlsx B/masked.xlsx --mapping /private/vault/JOB_B.age --output REVIEW-B.xlsx
# 두 파일에는 실정보를 넣지 말고 합성 응답을 로컬에서 준비.
python scripts/privacy.py plan-result RESULT.xlsx --pair A/masked.xlsx /private/vault/JOB_A.age --pair B/masked.xlsx /private/vault/JOB_B.age
python scripts/privacy.py restore-result RESULT.xlsx --pair A/masked.xlsx /private/vault/JOB_A.age --pair B/masked.xlsx /private/vault/JOB_B.age --approval-digest PLAN_DIGEST --output NEW_LOCAL_RESULT.xlsx --confirm-local-restore
```

`PLAN_DIGEST`는 위 검토에서 나온 승인 대상의 해시입니다. 내용이 바뀌면 다시 검토합니다. 기본값으로 모델에 키를 맡기거나, 가리기 직후 복원을 예약하거나, 결과를 자동 전송하지 않습니다. **`restore`는 이전과 같이 원본 바이트를 복구하는 별도 명령입니다.** 새 결과에 원래 값을 채울 때는 `restore-result`를 사용합니다.

암호화는 타인이 파일 내용을 읽지 못하게 보호하지만, 대조표의 발행자가 신뢰할 만한지는 보장하지 않습니다. 원본 가리기에서 직접 발급해 보관한 것만 사용합니다. 복원 대상 자체가 민감한 파일이므로 승인된 로컬 폴더에 직접 저장하고 별도 권한 승인 없이 이동하거나 공유하지 않습니다.

## 원본 통합문서를 대응표에 넣지 않기 (선택 사항)

엑셀의 편집 결과만 복원할 때 `python scripts/privacy.py mask INPUT.xlsx --output-dir REVIEW --layout columns --xlsx-result-only`를 사용합니다. 대응표에는 개별 토큰을 되돌릴 값과 대응 검증 정보만 암호화해 보관하며, 원본 통합문서 전체는 넣지 않습니다. 대응표 자체는 여전히 민감하므로 로컬 금고 밖으로 보내지 않습니다.

이 모드에서 `check-pair`의 `exact_original_verified`는 `false`입니다. 원본 그대로의 복구가 필요하면 원본을 별도로 보관하거나, 기존 방식대로 옵션 없이 마스킹하세요. 결과 전용 대응표는 `restore`가 거부하고, `prepare-result-xlsx` → `plan-result` → `restore-result` 에서만 사용합니다. 토큰의 원래 열과 행 식별자 검증 및 사람의 로컬 복원 승인은 동일합니다.

## 에이전트에 맡기는 경우

이 절은 선택적인 실험 어댑터에만 해당합니다. 기본 Python 실행에는 에이전트나 MCP가 필요하지 않습니다. 이 별도 어댑터를 시험하려면 지원되는 로컬 도구를 수동으로 등록합니다. 작업 요청을 사용자 로컬 터미널에서 준비하면 에이전트에는 무작위 작업 ID만 전달됩니다. 에이전트는 PDF나 엑셀을 직접 열거나 원본 경로나 대조표를 요구하지 않습니다. [벤더별 로컬 설정](local-vendor-adapters.md)과 실제 실행 검증 상태를 확인하세요.

## 행이나 열을 의도적으로 제외한 결과 복원

엑셀 결합·필터·요약은 이 스킬의 작업이 아닙니다. 호출자가 가림 처리한 입력을 적절한 도구로 가공한 뒤, 결과와 최초 발급한 각 가림 사본·대조표의 짝을 이 기능에 줍니다. 원본 파일 전체를 되돌리는 `restore`와 달리, 가공 결과의 형식과 순서를 유지하면서 **남아 있는 검증된 토큰만** 복원합니다. 생략한 행·열·값은 재생성하지 않습니다.

- 기본은 엄격 검사입니다. 일부를 제외한 것이 의도에 맞는지 운영자가 확인할 때만 계획과 실제 복원 **둘 다** `--allow-omissions`를 사용합니다. 계획은 일치·누락 토큰 수, XLSX의 경우 일치·누락 행 수를 보여줍니다. 하나라도 실제로 복원할 토큰이 있어야 하며, 승인 해시는 결과 바이트·대조표 짝·누락 허용 여부에 묶입니다.
- XLSX는 기존처럼 값 중심의 지원 형식이어야 합니다. 남긴 토큰은 그 행을 식별하는 `__FP_ROW_ID__`와 원래 열 이름과 함께 유지하세요. 행·열 순서와 시트 배치는 바꿀 수 있지만 토큰을 다른 행이나 열로 옮기거나 같은 토큰을 반복하면 복원을 거부합니다. 잘린 토큰처럼 알아볼 수 있는 변조와 미등록 토큰도 거부합니다. 토큰이 흔적 없이 삭제됐는지는 기술적으로 의도된 제외와 구분할 수 없으므로 사람이 누락 수와 결과를 확인해야 합니다.
- 고정된 키, 원본과 일반 가림 사본, 암호화 대조표 및 복원본은 외부에 전송하지 않습니다. 전송을 승인한 최소 데이터 경로와 이 로컬 복원 시험은 별개입니다.

예시의 `/private/vault/JOB*.age`는 가리기 출력에 표시된 실제 복원표 이름과 로컬 보관 경로로 바꾸세요.

```text
python scripts/privacy.py plan-result RESULT.xlsx --pair A/masked.xlsx /private/vault/JOB_A.age --pair B/masked.xlsx /private/vault/JOB_B.age --allow-omissions
python scripts/privacy.py restore-result RESULT.xlsx --pair A/masked.xlsx /private/vault/JOB_A.age --pair B/masked.xlsx /private/vault/JOB_B.age --allow-omissions --approval-digest REVIEWED_DIGEST --output RESTORED.xlsx --confirm-local-restore
```
