# HWP와 HWPX: 로컬에서 본문 읽기

- HWPX는 [한컴이 공개한 OWPML 형식](https://swlab.hancom.com/support/downloadCenter/hwpOwpml)의 ZIP/XML 패키지다. 파일 하나에 XML 하나만 들어 있는 형식은 아니다. 패키지 목록과 본문 순서를 확인하고 일반 본문 섹션의 문단만 읽는다. .hwpx는 기본 Python으로 동작하며 별도 공개 파서가 필요 없다.
- HWP 5.x는 바이너리 컨테이너다. [syhwp](https://github.com/sysphere/syhwp) v0.0.8(MIT)과 olefile 0.47을 설치한 Linux에서 로컬로 읽는다. OS 수준 외부 접속 거부, 작업 시간과 메모리 제한을 적용한다. 암호, DRM, 배포용 문서와 HWP 5 미만 버전은 읽지 않는다. pyhwp는 공개 읽기 도구의 다른 선택지지만 이번 배포본의 의존성은 아니다.
- 목적은 개인 정보가 들어 있는 원본을 업로드하거나 그 문서를 다시 저장하는 것이 아니다. 고정 서식의 정해진 두 값만 출력하고 검토를 요구한다. 문서 전체의 정보 추출·가림·재조립, 복잡한 표·각주·이미지 OCR 또는 서식 보존은 검증하지 않았다. 본문 외 미리보기, 첨부, 스크립트, 속성과 파일명은 결과로 보내지 않는다.

```sh
# HWPX: Python만 사용
python scripts/document_preview.py ./synthetic.hwpx

# HWP 5.x: 신뢰한 로컬 환경에 설치한 뒤, 합성 파일로 먼저 실행
python -m pip install 'syhwp==0.0.8' 'olefile==0.47'
python scripts/document_preview.py ./synthetic.hwp
```

## 근거와 시험

- 공개 형식: [한컴 개발 블로그의 HWP/HWPX 구조 안내](https://blog.hancom.com/en/hwp-hwpx-data-extraction-format-library/)와 [한컴 OWPML 구현 저장소](https://github.com/hancom-io/hwpx-owpml-model).
- HWP 읽기: syhwp v0.0.8 커밋 cda6072f410325f2fa6341ccb95bac9059fbc6f1, olefile 0.47. HWP 5 바이너리 양성 fixture는 별도 hwplib 1.1.11로 직접 생성했다. 압축·비압축을 각각 확인했다.
- 17개 실파일의 명령 출력 검사: 합성 정상 4건은 예상한 두 값만 출력했으며 미리보기만 포함, 중복 값, 잘못된 ZIP, 암호, 배포용, 파일 확장 불일치 등 13건은 차단했다. 경계 표본 중 공개 테스트 fixture인 pyhwp의 암호·배포용 두 건과 imsebeom/hwpx의 빈 파일은 외부 재배포하지 않는다.
- `evaluation/run-hancom-fixtures.py`는 합성 HWP 3개, HWPX를 읽어 보류 범위를 재확인할 공개 테스트 파일 경로를 인수로 받는다. ZIP 증거의 Java 파일이 3개 HWP 생성 원본이다. 테스트 파일의 이름·경로·본문 원문은 CLI 출력에서 찾을 수 없어야 한다.

HWPX의 단순 표 또는 항목-값 구조는 별도의 [구조 기반 가리기](structured-review.ko.md)를 사용합니다. HWP 5.x 바이너리 표나 병합·중첩 표는 이 경로에서 보류합니다.
