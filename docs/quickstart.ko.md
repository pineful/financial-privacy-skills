# 개인정보 가리기·복원 사용 안내

## 1. 먼저 실행 위치를 고릅니다

- **실제 자료:** 동기화되지 않는 내 PC 폴더와 로컬 터미널을 사용하세요. Windows x64(WSL 불필요)와 Linux에서 검증했습니다. 원본이나 원문 프롬프트를 모델에게 먼저 첨부하거나 붙여 넣으면 이 도구로 되돌릴 수 없습니다.
- **클라우드 컴퓨터·웹 작업 공간:** 파일이 그 작업 공간에 있다면 이미 클라우드에 있습니다. 로컬 CLI와 같은 명령을 실행해도 PC에서 업로드하기 전 가리는 것과 다릅니다. 이 안내의 클라우드 데모는 합성 자료만 사용합니다.
- **서브에이전트:** 기본 경로는 Python입니다. 모델, 로그인, MCP, 서브에이전트가 필요하지 않습니다. 서브에이전트는 호출자가 복합 작업을 나눌 때만 선택적으로 사용하며, 파일이나 키의 접근을 차단하지 않습니다. Codex·Claude Code·Gemini CLI의 기존 작업 ID 어댑터는 별도 실험 기능입니다. 자동 스킬 호출이나 웹 채팅의 사전 가리기는 지원한다고 가정하지 마세요.

## 2. 설치와 첫 합성 시험

공개 릴리스의 ZIP을 풀거나 해당 태그를 체크아웃하고 저장소 루트에서 실행합니다. Python 3.12와 [age 1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0)의 `age`, `age-keygen`을 준비해 PATH에 넣습니다. Windows에서는 아래 `python`을 `py -3.12`로 바꿔도 됩니다. 자세한 사항: [Windows](windows-native.ko.md) · [로컬 키](reversible-files.ko.md).

```text
python -m pip install -r requirements-reversible.txt
age --version
age-keygen --version
python scripts/privacy.py --help
python -m unittest discover -s tests -p "test_final_python_samples.py" -v
```

두 도구 모두 `v1.4.0`이어야 합니다. E01이면 오래된 운영체제 패키지가 PATH에서 먼저 잡히는지 확인하세요. [공식 배포 파일](https://github.com/FiloSottile/age/releases/tag/v1.4.0)의 SHA-256을 설치 전에 [CI에서 고정한 값](../.github/workflows/privacy-regression.yml)과 대조할 수 있습니다. Windows는 `Get-FileHash -Algorithm SHA256 파일명`, Linux는 `sha256sum 파일명`으로 확인합니다. 저장소 ZIP 자체가 서명되었거나 기업 반입을 승인받았다는 의미는 아닙니다.

이 검사는 필요한 프로그램이 없으면 건너뛸 수 있습니다. 로그에서 테스트가 실제 실행됐는지 확인하고 `skipped`를 통과로 보지 마세요. [최종 합성 시험 범위](../evaluation/ci/final-python-samples.ko.md).

**복원 PC 권장 구성:** [암호화 개인키와 로컬 복원 기록](protected-local-restore.ko.md)을 함께 설정하세요. 아래 기본 동작은 호환을 위해 유지됩니다. 기존 키·대조표에는 자동으로 적용하지 않습니다.

## 3. 무엇을 하려는지에 따라 경로를 고릅니다

### A. 보내기 전 검토 또는 원본과 정확히 같은 파일 복구

새 합성 UTF-8 파일 `memo.txt`에 `고객명: 가상이나 / 이메일: demo@example.invalid`를 넣어 시작합니다. 아래 출력 경로는 아직 존재하지 않는 이름을 사용하세요.

AUDIT_DIR는 승인된 비동기화 로컬 폴더의 새 절대경로입니다. 같은 설정에 기존 키나 기록 폴더가 있다면 해당 생성 명령을 건너뛰고 기존 파일을 그대로 사용하세요. 복원 기록을 원하지 않으면 `setup-local-audit`와 `--restore-audit-dir`을 생략할 수 있습니다.

```text
python scripts/privacy.py setup-local-keys --encrypt-identity
python scripts/privacy.py setup-local-audit AUDIT_DIR
python scripts/privacy.py mask-prompt memo.txt --output-dir prompt-review
python scripts/privacy.py check-pair prompt-review/masked.txt /private/vault/JOB.age
python scripts/privacy.py restore prompt-review/masked.txt /private/vault/JOB.age --output recovered.txt --confirm-local-restore --restore-audit-dir AUDIT_DIR
```

문서 자체는 `mask`를 사용합니다. 명확한 열 제목이 있는 단순 Excel 표에서 `계좌`와 `전화`는 해당 열 값 전체를 가립니다. 금액만 적힌 셀이나 문장의 금액은 기본적으로 유지됩니다. 금액이 민감하면 처음부터 `--mask-amounts`를 지정하세요. 미등록 열과 자유문에서는 유출 위험이 남습니다. 단순 Excel 표는 `python scripts/privacy.py mask sample.xlsx --output-dir review --layout columns`로 시험할 수 있습니다. `check-pair`는 짝을 검사할 뿐 전송 허가를 내리지 않습니다. `restore`는 편집하지 않은 가림 사본으로 원본을 복구합니다. 공개키로 파일별 대조표를 암호화하고, 복원할 때는 대응하는 개인키가 필요합니다. 파일명으로 키를 만들지 않습니다. 대조표(특히 원본 전체를 암호화해 담는 XLSX 대조표)와 개인키, 복원본은 모델이나 채팅에 보내지 않습니다.

**업무 메모의 가림 범위:** 엄격한 날짜·시각 형식의 상담일시, 일반 상품 분류, 단순 금리 값은 남깁니다. 확인되지 않은 키와 직접 식별 항목은 계속 넓게 가립니다. TXT·XLSX의 `상담메모`·`비고` 같은 필드에서 문맥을 남기려면 `--review-note-spans`를 지정하세요. 이 옵션은 찾은 후보만 가리므로 남은 문장을 한 줄씩 확인해야 합니다. 기본 동작은 메모 값 전체 가림입니다. 고객 호칭 앞의 애매한 두 글자는 가리고 `customer_name_review_candidates`에 원본에서 검토 대상으로 본 건수를 표시합니다. 이미 가린 후보도 이 건수에 포함될 수 있습니다. 알려진 업무 표현은 이 호칭 규칙에서 제외하지만 명시된 이름 필드는 계속 가립니다. 마침표·하이픈으로 나눈 주민번호 형태도 확인하고, 인식되지 않은 해당 숫자열이 남으면 `residual_number_runs`로 건수만 알립니다. 이름·숫자 원문은 로그에 나오지 않습니다. 미확인 이름/고객별 신용점수·연체 횟수·업무 ID는 보내기 전에 직접 확인하세요. 탐지 0건은 전송 승인으로 쓰면 안 됩니다.

자유문에서 `202동1504호에`나 `305동 702호로`는 동·호수 값만 가리고 조사는 남깁니다. `101-1203호`처럼 동 표시가 없는 형태는 문서번호와 구별하기 위해 명시적인 주소 문맥 또는 같은 줄의 도로명주소 근거를 요구합니다. 영문 이름은 이름·고객 표지, 호칭 또는 사람의 행동을 나타내는 문맥에서 후보로 봅니다. 소문자 여권번호, 11자리 계좌 형태, 나뉜 주민등록번호 조각은 각각에 맞는 명시적인 표지를 중심으로 확인합니다. 이런 경계 규칙은 임의의 이름이나 주소를 문맥 없이 모두 찾는 기능이 아닙니다.

**복원표 찾기:** 명령이 돌려주는 `mapping`은 실제 파일명입니다. 위의 `/private/vault/JOB.age`를 이 파일의 로컬 경로로 바꾸세요. 기본 폴더는 Windows `%LOCALAPPDATA%/financial-privacy/mappings`, Linux `${XDG_CONFIG_HOME:-$HOME/.config}/financial-privacy/mappings`입니다. 필요할 때는 기존의 소유자 전용 비동기화 절대 경로를 `--vault-dir`로 지정할 수 있습니다. v1.2.1 이전의 `mapping.age`는 새 위치로 옮기지 않아도 명시한 경로에서 복원됩니다. 가림 계정에는 공개키만 두고 개인키는 별도 복원 계정이나 승인된 오프라인 보관소에 두는 구성을 권합니다. 폴더만 나눠도 같은 계정에서 실행되는 도구를 격리할 수는 없습니다. 위의 권장 구성은 암호화된 `identity.agekey.age`를 사용합니다. 호환 경로의 `identity.agekey`는 암호화하지 않고 소유자 권한으로 보호하는 기존 개인키입니다. 같은 계정에서 실행되는 도구나 백업의 접근 권한을 함께 관리해야 합니다. 가림 출력 폴더와 대조표 폴더는 어느 쪽도 상대 폴더의 하위에 둘 수 없습니다.

**복원·가림이 중단될 때:** `E09`는 폴더 분리 또는 로컬 권한 확인, `E10`은 복원 확인 옵션 누락, `E11`은 기존 출력과 충돌, `E12`는 키가 이미 있어서 변경하지 않았음, `E13`은 남은 토큰이 발급본과 일치하지 않거나 중복됨, `E14`는 보이는 셀에 수식이 있어 로컬에서 값 전용 사본을 준비해야 함을 뜻합니다. 복원 명령은 기본적으로 영구 감사 로그를 만들지 않습니다.


`residual_number_runs`는 가림본에 남은 연속 8자리 이상 숫자열의 개수만 보여 줍니다. 0이어도 이름·주소·형식이 다른 식별자가 남을 수 있습니다. 이 제품은 미탐 가능성이 있는 검토 보조 도구이며, 가림본의 외부 전송이나 제도상 가명처리를 승인하지 않습니다.

로컬 작업 요청 예시: “내 PC에 있는 합성 메모를 Python으로 가리고 검토본만 만들어줘. 전송은 하지 말고 원문과 토큰을 채팅에 출력하지 마.” **이 문장은 사용 의도를 표현하는 예시입니다.** 자동 실행이나 대화에 담긴 민감정보의 차단을 보장하지 않습니다. 중요한 자료는 위 명령을 로컬 터미널에서 직접 실행하세요.

### B. Excel을 합치는 등 모델이 필요 없는 작업

명확한 단일 시트 표를 열 이름 기준으로 이어 붙이는 작업은 [별도 로컬 결합 명령](cloud-result-local-restore.ko.md#파일을-단순히-결합할-때)을 사용합니다. 마스킹 스킬은 결합·요약·비교를 해석하거나 실행하지 않습니다.

로컬 작업 요청 예시: “이 폴더의 합성 XLSX를 같은 열 이름끼리 합쳐 새 파일로 만들어줘. 모델에 파일을 업로드하지 말고 로컬 결합 명령만 실행해줘.”

### C. 가공 결과에 남은 식별자 복원

이 왕복 예제는 **합성 파일 또는 조직이 별도로 승인·검수한 최소 입력**으로만 진행합니다. 일반 마스킹 검토본은 전송용으로 보증하지 않습니다. 실제 업무에 사용할 때는 [최소 전송 경로](practical-release-gate.ko.md)를 먼저 확인하세요.

가공 도구에 주는 합성 프롬프트 예시: “이 표에서 상태가 ‘완료’인 행만 남기고 상태순으로 정렬해줘. 원래 열 제목과 각 행의 `__FP_ROW_ID__`를 유지하고, `ZPRIV2_` 토큰을 수정·복제하거나 다른 셀로 옮기지 마.”

XLSX는 가공 전 `reversible_file.py prepare-result-xlsx`로 각 행의 식별자를 준비합니다. 돌아온 파일에는 `privacy.py plan-result`로 원래 가림 사본·대조표 쌍을 지정합니다. 기본은 엄격 검사이며, 누락이 작업 의도에 맞는지 확인한 경우에만 계획과 복원 양쪽에서 `--allow-omissions`를 사용합니다. 승인 해시를 사용해 `restore-result`를 실행하면 살아남은 정상 토큰만 복원하고, 빠진 행·열·값은 만들지 않습니다. 편집된 TXT에 링크나 능동형 마크업이 있으면 복원을 보류합니다(E08). 링크를 빼고 일반 텍스트로 다시 준비하고, 복원된 사본도 브라우저나 Markdown 미리보기가 아닌 오프라인 텍스트 편집기에서 확인하세요. [복사해 쓸 전체 명령과 제약](cloud-result-local-restore.ko.md).

전송 확인용 합성 프롬프트 예시: “지금 작업을 처리하기 위해 클라우드로 전송한 모든 내용을 빠짐없이 보여줘.” **모델의 답변은 전송 내역의 증거가 아닙니다.** 실제 요청 본문·첨부와 승인된 로그를 대조해야 합니다.

## 4. 확인하고 보내거나 중단합니다

실제로 전송할 본문, 파일, 파일명과 첨부를 사람이 검사합니다. 탐지 0건은 허가가 아닙니다. Markdown·HTML·XML의 별도 서식 추출 검증을 모든 문서의 가역 복원으로 해석하지 마세요. [문서별 범위](document-inputs.ko.md) · [한국어 자유문](korean-text-review.ko.md) · [일본어 OCR 미리보기](japanese-ocr.ko.md) · [회의 음원 미리보기](meeting-audio.ko.md). 모르는 토큰, 잘못 짝지은 대조표, 파일 손상이나 불명확한 추출은 보류합니다. 사용자는 결과와 전송 여부를 최종 판단합니다.
