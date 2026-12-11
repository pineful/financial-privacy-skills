# 실문서 시험에서 드러난 결함을 반영한 안전 경로

## 작업을 먼저 분류합니다

| 요청 | 기본 처리 |
| --- | --- |
| 같은 열로 엑셀 결합, 집계, 표 정렬, 원본에서 텍스트 추출 | **로컬 코드만** 사용합니다. 추출문을 클라우드 모델에게 재작성시키지 않습니다. |
| 고정 서식으로 짧은 안내문 초안 작성 | 초기 경로는 고정 서식 TXT·MD·JSON·XML에만 적용하며 검토 후 **두 개의 허용된 업무 값**만 보냅니다. `prepare-form` 결과는 원문·문서 속성·첨부와 별개입니다. |
| 외부에서 정한 행 순서 적용 | `prepare-order`는 임의 행 ID만 만듭니다. 응답에 모든 발급 ID가 한 번씩 있어야 로컬 적용합니다. 모델은 셀을 보지 않으므로 셀 의미를 기준으로 판단하는 용도로 쓸 수 없습니다. |
| 임의의 내용·파일을 외부에서 요약·번역·편집 | 자동 전송 경로가 없습니다. 기존 가리기·미리보기는 로컬 검토본입니다. 업무상 허용된 별도 절차에서 추가 검수해야 합니다. |

가리기와 복원 모두 신뢰할 수 있는 로컬 OS에서 실행합니다. 출력과 대조표는 클라우드에 동기화되지 않는 보호 폴더에 두세요. 명령이 성공해도 자동 업로드하지 않습니다. `OUTBOUND_REVIEW_REQUIRED`는 별도 검토가 필요하다는 뜻이지 전송 승인이나 익명화 판정이 아닙니다. 허용된 값의 조합이나 행 개수도 정책·맥락에 따라 민감할 수 있습니다. 원본·자유문 가리기 미리보기·대조표·키·복원 결과는 이 워크플로에서 전송 대상이 아닙니다.

## 사용 예시

모든 입력과 출력은 실제 로컬 절대경로로 지정합니다. Windows 예시는 PowerShell에서도 동일한 인자를 사용하고 `C:\Private\...` 경로로 바꿉니다. 먼저 기존 [로컬 설치 안내](reversible-files.ko.md)의 Python과 관련 의존성을 설정하세요.

```sh
python scripts/safe_projection.py prepare-form /private/form.txt --output /private/request.json
python scripts/safe_projection.py prepare-order /private/source.xlsx --output /private/row-request.json --local-receipt /private/order-receipt.json
python scripts/safe_projection.py plan-order /private/source.xlsx --local-receipt /private/order-receipt.json --result /private/order-response.json
python scripts/safe_projection.py apply-order /private/source.xlsx --local-receipt /private/order-receipt.json --result /private/order-response.json --approval-digest DIGEST_FROM_PLAN --output /private/reordered.xlsx
```

행 정렬 기능은 하나의 보이는 값 전용 시트만 지원합니다. 수식·오류 셀·숨은 내용·병합·주석·외부 링크 등이 들어간 파일 또는 잘린 파일은 보류합니다. 결과는 원본 파일의 복제본이 아니라 셀 값으로 다시 만든 새 XLSX입니다. 완전히 빈 행은 정렬 대상에서 제외합니다. 행 ID 자체에는 원본 값이 없지만 로컬 행 연결 내역이 든 `order-receipt.json`은 절대로 보낼 파일이 아닙니다. 이 파일은 가리기 스킬의 암호화 대조표 `mapping.age`와 별개이며 원래 중요정보 문자열을 담지 않습니다.

`restore-result`는 기존 암호화 대조표로 발급한 토큰을 복원하는 별도 로컬 경로입니다. 기본 엄격 모드는 토큰이 하나라도 없어지면 완성 결과를 생성하지 않습니다. 의도적으로 생략한 경우에만 검토 후 `--allow-omissions`를 선택해 남은 검증된 토큰만 복원합니다. 변조·중복된 토큰은 두 모드 모두 거부하며, 생략된 값은 재생성하지 않습니다. XLSX의 엄격 모드는 토큰이 없던 행도 누락할 수 없고, 살아남은 토큰의 원래 행과 열 연결은 두 모드에서 확인합니다. TXT는 토큰 개수·정확한 값만 검증하며 문장 맥락이나 의미, 순서의 적절성까지 보증하지 않습니다. 원본 바이트 복원은 기존 `restore`를 사용합니다. 임의 형태로 바뀐 결과를 대조표가 추측해 복원하는 기능은 없습니다.

## 암호화 대응표를 복원에 쓸 수 있는지 먼저 확인

```sh
python scripts/reversible_file.py check-pair /private/work/masked.xlsx /private/vault/JOB.age
```

로컬 키로 대조표가 열리는지, 파일 해시가 일치하는지, 모든 슬롯을 확인할 수 있는지 읽기 전용으로 검사합니다. 원값·토큰·키를 출력하거나 복원본을 쓰지 않습니다. `PAIR_ELIGIBLE`은 일반 TXT·단순 XLSX의 **대조표 준비 상태**입니다. 새 결과의 정확성은 별도 `plan-result`로 확인합니다. 형식이 달라 새 결과를 다룰 수 없는 경우는 `UNSUPPORTED_FORMAT`, 원본 복원은 확인했지만 가공 결과에 적용할 조건은 부족할 경우는 `BLOCKED_FOR_EDITED_RESULT`로 구분합니다. 다른 키·파일·변조를 발견하면 검사를 실패 처리합니다. `local_pair_fingerprint`는 가린 파일과 암호화 대응표의 바이트를 묶어 계산한 로컬 지문입니다. 토큰에 이름·계좌번호 같은 비밀값의 해시를 넣지 않으며, 이 지문은 토큰이나 복원 권한을 대신하지 않습니다.

## 검증의 범위

- 실문서 장부를 다시 보내지 않고 합성 입력으로 재현합니다. 검토 대상에 있던 주소, 짧은 유선번호, 동·호수, 손상 문서, 탈락한 토큰과 행을 따로 시험합니다.
- `evaluation/ci/practical_gate.py`는 시험용으로 직접 만든 1,000건을 검사합니다. 고정 서식 600건, 손상·모호한 서식 300건, 행 ID 응답 100건입니다. 로컬 모의 수신기는 실제 생성된 페이로드 바이트와 길이·해시를 검사합니다. 시간 제한 시험은 수신기가 타임아웃을 내면 이후 작업이 시작되지 않고 각 사례에 서로 다른 종결 기록이 남는지 확인합니다.
- 새 안전 경로에는 외부 전송 큐가 없습니다. 예전 사용자 시험 스크립트와 다른 코드이며 그 스크립트의 실제 전송 기록을 수정하거나 복구하지 않습니다. AI의 “보낸 내용을 보여줘” 응답은 실제 요청 바이트나 벤더의 보존 여부를 증명하지 못합니다.
- 리눅스와 Windows CI가 해당 커밋에서 성공하기 전에는 출시하지 않습니다. 벤더 앱의 실제 작업자 호출·전송은 별도 합성 종단간 시험 항목입니다.

## 주소 예외: 로컬 TXT 검토본 전용

기본값은 `--address-policy mask`입니다. 한 줄마다 `필드명: 값`을 넣은 UTF-8 TXT 메모에는 `--address-policy keep`(물리적 주소 유지) 또는 `--address-policy dong`(명시된 시·구 등과 동까지만 유지)를 로컬에서 명시할 수 있습니다. 동을 확인할 수 없거나 도로명만 있으면 이를 추정하지 않고 해당 주소 필드를 전부 가립니다. 숫자로 시작하는 건물 동은 지역 동이 아닙니다. 여러 줄 필드, 중복 라벨, 다른 파일 형식은 예외 없이 보류합니다. 별도의 전화번호·이메일·독립 탐지 결과는 계속 가립니다.

```sh
python scripts/reversible_file.py mask /private/notes.txt --output-dir /private/masked-dong --address-policy dong
python scripts/local_job_broker.py stage-mask /private/notes.txt --address-policy dong
```

두 번째 명령은 로컬 터미널에서만 실행합니다. 모델 중계에는 발급된 작업 ID만 넘기며, 모델이 대상 파일이나 주소 정책을 바꿀 수 없습니다. 예외 여부와 무관하게 가린 사본은 로컬 검토용입니다. 외부용 고정 JSON이나 행 ID에는 주소 필드를 넣지 않습니다. 보존되는 주소 수준은 행정구역 원장 대조가 아닌 명시적인 텍스트 형식 판단이며, 자유 프롬프트가 알아서 올바른 옵션으로 연결되는지는 벤더별 미검증입니다.
