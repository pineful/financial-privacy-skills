# 자주 쓰는 문서 형식: 로컬 고정 서식 처리

스크립트는 파일 전체를 가린 사본으로 만들거나 다른 곳에 보내지 않는다. 가상 상담의 업무 상태와 다음 영업일 안내 시각만 정해진 값으로 출력하며, 정상 출력에도 `REVIEW_REQUIRED`가 붙는다. 일반 문서에서 이름·계좌를 모두 찾아 가렸다는 뜻은 아니다.

```sh
python scripts/document_preview.py ./example.md
```

Linux에서는 libseccomp로 외부 접속을 차단한 뒤 파일을 읽는다. Windows/macOS에서 동일한 OS 격리가 입증되지는 않았다. UTF-8(선택적으로 BOM 포함), 10 MiB 이하 파일, 1 MB 이하 텍스트와 읽는 내부 XML, 하나의 고정 서식이 기본이다. YAML만 추가 로컬 의존성 PyYAML이 필요하다. 데이터는 화면에 표시하거나 외부로 보내지 말고 직접 검수한다.

| 경로 | 읽는 곳 | 범위 또는 보류 조건 |
| --- | --- | --- |
| TXT, MD/Markdown | 명시적인 `STATUS: PARTIAL`, `NEXT: 1500` 두 줄 | Markdown 머리말, 숨은 주석, 들여쓰기 코드와 코드 울타리 제외. 임의 Markdown 렌더링이 아님 |
| HTML/HTM, XML | HTML의 명시적인 본문에 놓인 두 줄; XML은 `form`·`record` 바로 아래 요소 | 링크·스크립트·스타일 실행/접속 없음. HTML은 정적 파서여서 실제 브라우저 렌더와 다를 수 있음. XML DTD·외부 선언·잘못된 구조 보류 |
| JSON/JSONL, YAML/YML | 한 개 최상위 객체/매핑 | 중복 키, YAML 앵커·별칭·사용자 태그, 여러 레코드 차단 |
| CSV/TSV, INI | 두 열이 있는 헤더와 단일 데이터행; INI는 `[Form]` | 제목 중복·여러 행·누락 차단. INI 상속/치환 미사용 |
| DOCX/PPTX | 문서 본문의 직접 문단; 한 장짜리 한글 슬라이드의 문자 | 원본 ZIP·노트·헤더·이미지·메타데이터 미출력. 숨은 슬라이드와 복수 슬라이드는 보류 |
| XLSX | 보이는 `Form` 시트의 A1·A2 키, B1·B2 값 | 숨은 시트와 범위 밖 셀은 미출력, 지정 셀이 수식이면 보류. 수식 계산 또는 매크로 실행 안 함 |
| HWPX / HWP 5.x | 일반 본문 문단에서 고정 값 추출 | [한글 문서 지원 안내](hancom-inputs.ko.md). HWP 5.x는 검증한 Linux 로컬 파서 필요. 암호·DRM·배포용·구형 HWP 보류 |
| EML | 단일 일반 텍스트 본문 또는 일반 텍스트 본문 + 명시적 첨부 | 헤더·첨부·파일명 미출력. HTML 본문·모호한 MIME 구조 보류 |

`STATUS`는 PARTIAL·RECEIVED·PENDING, `NEXT`는 1400·1500·1600만 유효하다. PDF/이미지는 기존의 제한된 합성 벤치와 일본어 OCR 미리보기가 별도이다. 이 CLI는 PDF·이미지를 받지 않는다. RTF, ODF, 구형 Office, 매크로 서식, 알 수 없는 형식은 원본 전송 대신 보류한다. 회사 실제 문서는 개발용 합성 자료와 분리한다.

## 시험

```sh
python -m unittest discover -s tests -q
python evaluation/run-document-format-fixtures.py ./new-synthetic-test
```

합성 파일을 다시 만들려면 python-docx, openpyxl, python-pptx가 필요하다. 형식 회귀는 Linux에서만 실행하며 자식 CLI의 표준출력과 표준오류 바이트를 읽어 정답과 비교한다. 모의 수신기에 대한 기존의 100건 시험은 별도이며 실제 클라우드 앱의 동작을 뜻하지 않는다.
