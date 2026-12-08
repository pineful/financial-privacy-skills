# 金融情報のマスキングと復元

[한국어](../README.md) · [English](README.en.md)

> **外部送信の前に、人が最終確認してください。** 自動処理は可能な範囲に限られ、本文・添付・画像・非表示情報・ログに機微情報が残り、送信される可能性があります。法令が認める範囲で、提供者は利用結果や損害について責任を負いません。無保証で現状のまま提供します。この試用版に実在する顧客情報を入力しないでください。

## インストールと使い方

1. リポジトリを複製するか ZIP を展開します。隠しフォルダ .codex と .agents も残してください。本番環境と分けます。
2. Python 3.10 以上で、ルートから python -m unittest discover -s tests -v を実行します。追加パッケージや API キーは不要です。Windows では必要に応じて py -3 を使います。
3. 最小限のデモ: python scripts/demo.py mask --lang ja --mode minimal
4. 復元可能な合成デモ: python scripts/demo.py mask --lang ja --mode token
5. 復元は自分の端末で別途実行します: python scripts/demo.py restore --job JOB_ID --confirm-synthetic-only。JOB_ID を実際の ID に置き換えます。チャットに復元した本文を出力しません。
6. Codex では設定を確認してから、financial_privacy_mask または、明示的な別依頼がある場合のみ financial_privacy_restore を選びます。

日本語は案内文書・固定の合成テキスト例を提供しています。日本語の一般的な個人情報検出や OCR は未検証です。別添の 100 件の試験は韓国語金融業務の限定例で、外部 AI に送っていません。実運用では、別権限のローカル処理と送信前検査を実装してください。

## 会議音声（試作）
[音声の操作方法と合成サンプル](meeting-audio.ko.md)。分かれて読み上げた数字・文字を要確認候補としてまとめ、人が確認した WAV の時間部分をビープ音に置換します。姓と名の境界を確認できる場合に限り、姓を残せます。音声認識や自動境界判定は含みません。
