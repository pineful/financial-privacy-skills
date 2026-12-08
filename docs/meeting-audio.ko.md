# 회의 녹취 가리기 시제품

**외부에 보내기 전에 사람이 최종 청취·검사해야 합니다.** 자동 처리는 일부 발화·메타데이터를 놓칠 수 있고, 제공자는 법이 허용하는 범위에서 결과와 손해를 책임지지 않습니다. 실데이터용 배포가 아니라 합성 예제입니다.

## 호출 순서
1. 실제 사용 구상: 원본을 외부 AI에 먼저 첨부하지 말고 회사 승인 로컬 음성인식에서만 시간 표시 전사를 만듭니다. ASR 자동화는 아래 별도 설치 경로를 사용합니다. 성/이름 자동 경계는 이 패키지에 없습니다. 도구에 전달하는 것은 합성 예제 JSON 또는 승인된 처리기가 위임한 제한적 상태뿐입니다.
2. 예제에서 조합 후보를 찾습니다. `python scripts/audio_bleep.py candidates examples/audio/split-code.json`. 여러 화자의 ‘하나 / 둘 / 삼 / 사’를 하나의 검토 후보로 묶으며, 도구 출력은 문자열 원본 대신 시각을 줍니다.
3. 독립된 사람이 해당 시각·여러 채널과 앞뒤 발화를 검수합니다. `examples/audio/reviewed-demo-plan.json`은 양식 예제에 불과하며 실제 녹취 승인표가 아닙니다.
4. 아래 합성 신호 예제를 만든 뒤 비교합니다.
   ```bash
   python scripts/make_synthetic_audio.py synthetic-only.wav
   python scripts/audio_bleep.py apply synthetic-only.wav bleeped-preview.wav examples/audio/reviewed-demo-plan.json
   ```
5. 출력 전체를 음원과 전사에서 이중 확인합니다. 사용자가 성씨만 남기도록 요청하면 예를 들어 ‘남궁 | 이름’이 분리되는 시각을 사람이 승인한 경우만 이름을 가립니다. 단어 전체 타임스탬프밖에 없다면 성씨까지 가립니다. 겹말·손실·언어 혼합·희미한 숫자는 수동 검수합니다.

## 지원 범위
로컬 Python으로 16-bit mono/stereo PCM WAV의 지정 시간을 원본과 섞지 않고 비프음으로 교체합니다. 예제는 사람이 말하는 음성이 아니라 합성 전기 신호입니다. 단서 다음의 한국어·영어·일본어 숫자 표기 일부와 구분된 철자 후보를 검토용으로 묶습니다. 실제 회의 정확도, 자동 성씨 판별·음절 정렬, 일본어 OCR, 전체 다국어 자유 발화 탐지는 검증하지 않았습니다. 비프음 결과에는 별도 복원 스킬을 적용하지 않습니다.

## 선택형 자동 전사: 녹취 WAV → 자동 가림 검토본

1. 별도 가상환경에 공개 엔진을 설치합니다. 예제 검증 시 사용한 버전은 `faster-whisper==1.2.1`입니다. 인터넷으로 설치·모델 다운로드는 **실제 음원과 분리된 단계**에서 합니다.
   ```bash
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/macOS: . .venv/bin/activate
   python -m pip install faster-whisper==1.2.1
   ```
2. [공식 변환 모델](https://huggingface.co/Systran/faster-whisper-tiny) 또는 검토한 호환 모델의 같은 리비전에서 `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.txt`를 승인된 로컬 모델 폴더에 받습니다. 모델 데이터는 이 저장소에 포함하지 않습니다.
3. 승인된 오프라인 도구에서 음원을 16 kHz, 16-bit PCM WAV, 모노 또는 스테레오로 준비합니다. 원본은 보존합니다. 한 번에 60분 이내만 받습니다.
   ```bash
   python scripts/audio_auto.py SOURCE.wav PREVIEW.wav --model-dir LOCAL_MODEL_DIRECTORY --lang ko --review-times REVIEW_TIMES.json
   ```
   `--lang`은 `ko`, `en`, `ja` 중 직접 지정합니다. 선택적으로 `--known-names-file LOCAL_NAMES.txt`에 승인된 로컬 이름만 한 줄에 하나 적을 수 있습니다. 파일·전사·탐지 원문은 채팅이나 웹에 넣지 않습니다.
4. 출력은 항상 **REVIEW_REQUIRED**입니다. 이름·연락처·이메일·계좌·비밀번호·인증번호는 단서 표현이나 정규식, 선택 이름 사전에서 잡힌 후보에 한합니다. 단서 없는 인물 이름이나 길게 끊긴 발화, 배경 대화, 비표준 발음을 놓칠 수 있습니다. 탐지 없음 또는 불완전한 민감 숫자 묶음으로 보류하면 원본으로 돌아가 내부에서 직접 검사합니다. 이를 ‘민감정보가 없음’으로 해석하지 않습니다.
5. Linux에서는 라이브러리 로딩·원본 전사 전에 새 소켓 생성과 연결을 차단하고 거부 여부를 점검합니다(`libseccomp.so.2` 필요). Windows/macOS는 로컬 모델만 읽지만 Linux와 같은 시스템 차단은 제공하지 않습니다. 승인된 오프라인 실행 환경에서 방화벽·네트워크 차단을 별도로 적용하십시오. 어느 환경에서도 외부 AI로 파일을 보내는 기능은 없습니다.

**성만 남기기:** 자동 전사 경로는 이름 전체를 가립니다. 성만 남겨야 한다면 별도 수동 계획에서 실제 음절 경계를 청취로 확인하고, 이름 시작점과 시작 전 여유 시간을 명시한 후 WAV 수동 도구를 씁니다. 자동 추정이나 재생성된 이름으로 다루지 않습니다.
