## 한국어
- Windows (WSL 없이)·Linux에서 Python CLI로 가리기, 암호화 대조표 검사, 복원을 실행합니다. 기본 경로는 모델·로그인·MCP·서브에이전트가 필요하지 않습니다.
- 전송 전 UTF-8 프롬프트에서 한국어 민감정보 후보를 로컬에서 가립니다. 가공한 TXT·단순 XLSX는 별도 승인 후 검증된 토큰만 복원합니다. 의도적으로 삭제한 행·열은 되살리지 않습니다.
- [설치와 상황별 예시 프롬프트](https://github.com/pineful/financial-privacy-skills/blob/v1.2.0/docs/quickstart.ko.md) · [합성 테스트 범위](https://github.com/pineful/financial-privacy-skills/blob/v1.2.0/evaluation/ci/final-python-samples.ko.md)
- 합성 TXT 500레코드·XLSX 500행을 모의 왕복해 800개 토큰 복원, 200개 의도적 누락, 잘못된 행 복원 거부를 확인했습니다. 실제 문서나 외부 모델은 사용하지 않았습니다. 외부 전송 전에는 항상 사람이 실제 전송본을 확인해야 합니다.

## English
Windows (without WSL) and Linux now have a Python-first workflow for local masking, map verification, and separately approved restoration. The default path needs no model, login, MCP, or subagent. Synthetic tests used one TXT and two XLSX files; vendor integrations and actual egress are not verified. [English guide](https://github.com/pineful/financial-privacy-skills/blob/v1.2.0/docs/README.en.md).

## 日本語
Windows（WSL 不要）と Linux の Python CLI で、ローカルのマスキング、暗号化対応表の確認、個別承認後の復元を行います。通常の経路にはモデル、ログイン、MCP、サブエージェントは不要です。合成データで検証しており、実際の外部送信やベンダー連携は未検証です。[日本語ガイド](https://github.com/pineful/financial-privacy-skills/blob/v1.2.0/docs/README.ja.md)。
