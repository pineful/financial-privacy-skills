# 일본어 OCR 미리보기

일본어 가로쓰기와 세로쓰기를 로컬에서 읽어, 정해진 가상 상담 서식의 업무 상태와 회신 시간만 반환한다. **범용 일본어 PII 검출 또는 문서 가림 도구가 아니다.** 필기, 여러 페이지, 혼합 지면, 대화·주소·이름의 자동 검출, 실제 금융 서류는 검증하지 않았다. 데모로만 사용하고 외부 전송 전 사람이 원본과 결과를 확인한다.

## 준비

- Python 3.10 이상, 로컬 Tesseract 5와 `jpn.traineddata`(가로) 또는 `jpn_vert.traineddata`(세로); 두 파일을 별도 폴더에 둔다. 언어 모델은 [공식 Tesseract 모델 저장소](https://github.com/tesseract-ocr/tessdata_fast)에서 미리 설치한다. 이 CLI는 파일이나 모델을 전송·다운로드하지 않는다.
- 로컬 Python 환경에서 `python -m pip install Pillow PyMuPDF`. PDF가 아니라 PNG만 사용하는 경우 PyMuPDF는 실행에 필요하지 않다.
- Linux에서는 libseccomp로 새 소켓·접속을 차단한 다음 파일을 읽는다. Windows/macOS에서는 로컬 도구를 사용하지만 OS 수준 네트워크 차단을 확인하지 않으므로 별도 격리 없이는 민감자료에 사용하지 않는다.

## 실행

```sh
python scripts/ocr_ja.py ./sample.png --layout horizontal --tessdata-dir ./tessdata
python scripts/ocr_ja.py ./sample.pdf --layout vertical --tessdata-dir ./tessdata
```

PNG 또는 암호 없는 1쪽 PDF, 최대 12 MiB의 인쇄체 샘플만 대상으로 한다. PDF는 보이는 페이지를 이미지로 변환해 읽고 숨은 텍스트층, 주석, 파일명, 원본 바이트를 출력하지 않는다. 새로 보존한 원본 또는 출력용 PDF를 만들지 않는다. 허용 서식 예시는 `受付状況：一部受付`, `回答期限：午後三時`이다. 허용된 다른 값은 각각 `受付完了`·`受付待ち`, `午後二時`·`午後四時` 및 `14:00`·`15:00`·`16:00`뿐이다. 판독이 어렵거나 두 줄 중 하나가 없거나 같은 필드가 중복이면 `BLOCKED_REVIEW_REQUIRED`로 종료한다. 정상 출력도 `REVIEW_REQUIRED`이고 외부 전송은 하지 않는다. 특히 숫자와 비슷한 글자는 오인될 수 있으므로 결과를 원본과 비교한다.

## 검수

```sh
python -m unittest discover -s tests -q
```

소스의 단위 테스트는 고정 필드와 차단 계약을 검증한다. 모델·엔진·해상도를 바꾸면 같은 합성 회귀 시험을 다시 돌린다.
