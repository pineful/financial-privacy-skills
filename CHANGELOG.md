# Changelog

## v1.0.0 — Reversible local files / 로컬 파일 가리기·복원 / ローカルファイルのマスキングと復元

- **English:** Adds native Windows x64 operation without WSL2 and reversible masking of simple XLSX workbooks. The review workbook contains visible values only; visible formulas or merged cells place the input on hold. The encrypted per-file map for XLSX contains the entire original. Restore uses the exact masked copy, its map, and the local private key. Human review is required before any external sharing. The Windows CLI and desktop Excel GUI are separate verification targets.
- **한국어:** WSL2 없는 Windows x64 실행과 단순 XLSX의 파일별 복원형 가리기를 추가했습니다. 엑셀 사본에는 보이는 값만 남기며, 보이는 수식 또는 병합 셀이 있으면 보류합니다. XLSX 암호화 복원표에는 원본 전체가 들어갑니다. 정확한 마스킹 사본·복원표 쌍과 로컬 개인키로만 복원하며 외부 전송 전 사람이 검수합니다. Windows CLI와 Excel 화면 검증은 별개입니다.
- **日本語:** WSL2 を使わない Windows x64 での実行と、単純な XLSX の可逆マスキングに対応します。確認用ファイルには表示される値のみを移し、表示される数式または結合セルがあれば処理を保留します。XLSX の暗号化された復元マップには元のブック全体が含まれます。復元には変更していないマスキング済みファイル、対応するマップ、ローカルの秘密鍵が必要です。外部送信前に人が最終確認してください。Windows CLI とデスクトップ版 Excel の画面は別々の検証対象です。

[한국어](README.md) · [English](docs/README.en.md) · [日本語](docs/README.ja.md)
