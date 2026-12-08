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

日本語は案内文書・固定の合成テキスト例を提供しています。日本語の一般的な個人情報検出は未検証です。OCR は下記の固定帳票プレビューに限定されます。別添の 100 件の試験は韓国語金融業務の限定例で、外部 AI に送っていません。実運用では、別権限のローカル処理と送信前検査を実装してください。

## 会議音声（試作）
[音声の操作方法と合成サンプル](meeting-audio.ko.md)。分かれて読み上げた数字・文字を要確認候補としてまとめ、人が確認した WAV の時間部分をビープ音に置換します。姓と名の境界を確認できる場合に限り、姓を残せます。オプションのローカル音声認識 CLI は確認用 WAV を作成します。モデル本体と姓・名の自動境界判定は含みません。

### 任意のローカル音声認識・試聴用ファイル作成
専用の Python 環境に `faster-whisper==1.2.1` をインストールし、[ローカルモデル](https://huggingface.co/Systran/faster-whisper-tiny)の同じリビジョンにある model.bin、config.json、tokenizer.json、vocabulary.txt を事前にそろえます。原音声を 16 kHz / 16-bit PCM WAV（モノラルまたはステレオ、60分以内）にローカルで変換してから次を実行します。

```bash
python scripts/audio_auto.py SOURCE.wav PREVIEW.wav --model-dir LOCAL_MODEL_DIRECTORY --lang ja --review-times REVIEW_TIMES.json
```

言語は `ja`、`ko`、`en` から選択します。Linux は既定で新しいソケットを拒否しますが、Windows / macOS では OS 側のネットワーク遮断が別途必要です。検出できない場合や重要な数字列が不完全な場合は出力を保留します。日本語の合成転写候補のテストと実音声認識の結果は区別しています。姓だけを残す場合は時刻を人が確認する別手順が必要です。 [試験結果](../evaluation/audio-automatic-smoke.md)

## 日本語OCRプレビュー

[ローカルOCRの手順](japanese-ocr.ko.md)（韓国語）。横書き・縦書きの印刷体PNGと1ページPDFを対象に、合成の受付票から許可された2項目だけを出力します。自由文の個人情報検出や伏字処理ではありません。出力を原本と照合し、外部送信前に人が確認してください。
