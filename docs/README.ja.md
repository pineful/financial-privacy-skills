# 金融情報のマスキングと復元

AI に渡す前に自分の PC で金融・個人情報をマスキングし、必要な値をローカルで復元するツールです。Windows x64 と Linux でスタンドアロンの Python CLI を検証しています。インストール後、基本操作に AI アカウントや API キーは不要です。

[한국어](../README.md) | [English](README.en.md) | 日本語

**[v1.3.0 をダウンロード](https://github.com/pineful/financial-privacy-skills/releases/tag/v1.3.0)** · [インストールと試用](#インストールと合成データでの試用) · [変更履歴](../CHANGELOG.md) · [MIT ライセンス](../LICENSE)

**Source code (zip)** を展開し、`scripts` フォルダーのあるディレクトリでターミナルを開きます。Python 3.12 があれば、ファイル・追加パッケージ・鍵を用意せずに内蔵デモを試せます。

```bash
python scripts/demo.py mask --lang ja
```

`REVIEW_REQUIRED` と合成データの業務ステータスが表示されます。実ファイルの検査ではありません。実ファイルの復元用対応表は、下記の手順で `age` を使って保護します。

**v1.3.0 の変更:** 貼り付けた生年月日表は、ページ区切り・空行・複数行のメモを挟んでも保護を続けます。表の境界が不明確な場合は業務日付もマスキングします。業務日付が必要な場合は、対応範囲内の元の XLSX をローカルで処理し、結果を確認してください。金額は既定で保持され、機微な場合は `--mask-amounts` を使います。マスキングは送信許可ではありません。原本・秘密鍵・復元用対応表は PC 内に保管してください。

## 通常は Python で直接処理

リポジトリのルートで `python scripts/privacy.py --help` を実行してください。ファイルのマスキング・対応表の確認・別途承認した復元には `mask`、`check-pair`、`restore` を使います。Excel の結合、要約、比較などの本来の作業は呼び出し元が担当し、このプライバシー機能では実行しません。既存コマンドと鍵・承認の条件はそのままです。モデル、サブエージェント、MCP、ログインは不要です。サブエージェントはモデルが必要な複合タスクの調整に限り、外部に渡す最小限のデータは別途確認・承認します。サブエージェントはファイルや鍵を隔離しません。クラウド上でコマンドを実行する場合、ファイルはすでにその環境にあり、PC 上でアップロード前に処理することとは異なります。

ローカル UTF-8 TXT のプロンプトには送信前に `mask-prompt` を使います。依頼を解釈・送信せず、確認用のコピーだけを作成します。韓国語の人名、読み上げた電話番号、口座番号、住所および住民登録番号の候補に対応します。社内の別名や識別子は、ローカルの `--local-sensitive-terms TERMS.txt` に完全一致の語を1行ずつ指定できます。検出ゼロは送信許可ではありません。送信済みのプロンプトは後から保護できません。

## 検証済みの範囲

検証済みなのは、Windows と Linux で直接実行する **ローカル CLI** です。列名が同じ Excel の結合は、モデルを使わずローカルで処理します。Codex、Claude Code、Gemini CLI のアダプターは実験段階です。実際のモデルによる専用エージェントの呼び出し、自然言語だけでの自動振り分け、ベンダーへの送信内容は未検証です。機微な文書には、まず単独のローカル CLI を使ってください。

## 実文書テストを踏まえた安全な手順

結合・並べ替え・テキスト抽出はローカルで実行します。承認済みの外部処理向けには、定義済み項目または中身のない行 ID だけを用意し、自動送信は行いません。一般のマスキング結果はローカル確認用です。発行済みトークンや必須行の欠落は標準で復元を保留します。意図した除外なら `--allow-omissions` で復元計画を確認・承認し、残っている検証済みトークンだけを復元できます。XLSX では残したトークンの行 ID と元の列名が必要です。自由記述の文脈は人による確認が必要です。[コマンドと検証範囲（韓国語）](practical-release-gate.ko.md).

[한국어](../README.md) · [English](README.en.md)

> **外部送信の直前に、送るファイルそのものを人が確認してください。** 自動マスキングには限界があり、本文、ファイル名、添付、画像、非表示データやログなどに機微情報が残る可能性があります。テストに合格しても、検出がゼロ件でも、安全性、法令遵守、送信許可の証明にはなりません。法令で認められる範囲で、本ソフトウェアは無保証で現状のまま提供され、提供者は利用、処理漏れ、またはそれらによる損害について責任を負いません。合成データ用のデモには実在する顧客の情報を入力しないでください。

既知のラベルがなくても、日付の形をした6桁と所定の数字から始まる7桁が近くにあれば、分割された韓国の識別番号の候補として確認します。別のセルやシート、見出しで分かれた箇所、離れた箇所の値は結び付けません。単独の断片や未知の社内コードも見逃すことがあるため、実際に送る内容をローカルで確認してください。旧プレビューの合成6件は、未知の社内識別値が残る既知の例です。旧プレビューを送信用に使わないでください。日本語の縦書きOCR試験では正常な12件のうち最大5件の保留が許容されます。保留は人が確認し、試験合格を配布や送信の安全性の証明と見なさないでください。

6桁の日付と7桁の番号が近くにある場合、項目名だけでは自動通過しません。値が誤った欄に入力されることがあるためです。項目が明確なら、逆順・隣接行や単位のない金額・件数もローカルで確認できます。本人確認や分割の手掛かりがある場合は保持できません。業務日付の YYYY-MM-DD 表記は、後半の番号と世紀が一致しない組み合わせの識別に役立ちます。世紀が一致する場合、または生年月日・本人確認の手掛かりがある場合は自動通過しません。TXT・Markdown・XLSX はローカルで `review-identity-pairs INPUT`（プロンプトは `--prompt` を追加）を実行し、同じ設定で `--identity-pair-review-digest DIGEST` と各候補の `--confirm-business-pair-at N` または `--mask-identity-pair-at N` を付けて処理します。未選択・変更・重複時は出力しません。`cannot_keep` はローカルでのマスキングが必要です。業務番号を保持する判断はローカル確認用に限られ、外部AIへの送信を許可しません。

復元前に `python scripts/reversible_file.py check-pair MASKED MAPPING` で暗号化された対応表を検証します。元の値は出力しません。

## 自分の PC で行う復元可能なマスキング

ローカル CLI は、**確認用のマスキング済みファイル**と**暗号化した復元ファイル**（専用の保管先に作成されるファイル別の `JOB.age`）を別々に出力します。AI API を呼び出さず、ファイルもアップロードしません。原本、秘密鍵、復元ファイル、復元後のファイルは、クラウドチャットやログ、同期フォルダ、クラウド上のエージェントが開ける作業フォルダに置かないでください。マスキング済みファイルはローカル確認用です。承認のある外部処理で送信できる候補は、別途生成して送信直前に確認した最小限のデータだけです。このツールは PC と OS が侵害されていないことを前提とします。マルウェア感染、メモリからの漏えい、同期設定は検査せず、標準設定では OS レベルで通信を遮断しません。

### インストールと合成データでの試用

スタンドアロン CLI には `.codex/` と `.agents/` は不要です。任意のアダプターも試す場合は、これらのフォルダーを残してください。検証用の構成は CPython 3.12 と、信頼できる配布元の [age 1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0) です。`age` と `age-keygen`（Windows では `.exe`）を PATH に登録し、`age --version` で確認します。Excel 処理用パッケージはファイルを扱う前にインストールし、最初は実務データではなく合成データを使います。

**新規の復元環境:** 鍵が存在しない場合にのみ、直接開いたローカル端末で `--encrypt-identity` を実行してください。既存の鍵は置き換えません。復元ログは任意です。設定済みのフォルダがある場合は作成を省略し、ログが不要な場合は作成と `--restore-audit-dir` の両方を省略します。詳しくは[保護された復元設定](protected-local-restore.ko.md)を参照してください。

**Windows（PowerShell、ネイティブ CPython x64、ローカル NTFS）:** CLI の実行に WSL2 や Excel は不要です。同期されないローカルドライブ上の絶対パスを指定してください。以下は `C:\LocalWork` が存在し、`review-001` と `restored.xlsx` が存在しない場合の例です。

```powershell
py -3.12 -m pip install -r requirements-reversible.txt
$env:PRIVACY_NATIVE_REQUIRE_AGE = '1'
py -3.12 -m unittest discover -s tests -p 'test_windows_local_security.py' -v
py -3.12 -m unittest discover -s tests -p 'test_native_reversible_cli.py' -v

py -3.12 scripts/privacy.py setup-local-keys --encrypt-identity
$audit = Join-Path $env:LOCALAPPDATA 'financial-privacy-restore-audit'
py -3.12 scripts/privacy.py setup-local-audit $audit
py -3.12 scripts/privacy.py mask 'C:\LocalWork\sample.xlsx' --output-dir 'C:\LocalWork\review-001'
py -3.12 scripts/privacy.py restore 'C:\LocalWork\review-001\masked.xlsx' 'C:\PrivateVault\JOB.age' --output 'C:\LocalWork\restored.xlsx' --confirm-local-restore --restore-audit-dir $audit
```

**Linux（シェル）:** リポジトリのルートで実行します。OS レベルでソケットを制限する場合はサブコマンドの前に `--strict-linux-isolation` を指定します（任意、libseccomp が必要）。

```bash
python3.12 -m pip install -r requirements-reversible.txt
PRIVACY_NATIVE_REQUIRE_AGE=1 python3.12 -m unittest discover -s tests -p 'test_native_reversible_cli.py' -v

python3.12 scripts/privacy.py setup-local-keys --encrypt-identity
audit="$HOME/.financial-privacy-restore-audit"
python3.12 scripts/privacy.py setup-local-audit "$audit"
python3.12 scripts/privacy.py mask sample.xlsx --output-dir ./review-001
python3.12 scripts/privacy.py restore ./review-001/masked.xlsx /private/vault/JOB.age --output ./restored.xlsx --confirm-local-restore --restore-audit-dir "$audit"
```

### 鍵と復元の仕組み

- 鍵ペアは、復元を許可されたアカウントで初回に作成します。公開鍵 `recipient.agepub` は復元ファイルの暗号化に使います。出所を確認したうえで、マスキング担当のアカウントに配置できます。秘密鍵 暗号化された `identity.agekey.age`（既存の暗号化されていない形式は `identity.agekey`） は、復元が許可された環境だけに保管します。復元ファイルと一緒に共有しないでください。秘密鍵を失うと既存の復元ファイルを開けないため、必要な場合は、別のアクセス制限された場所にバックアップします。
- 既定の鍵の保存先は Windows では `%LOCALAPPDATA%\financial-privacy`、Linux では `$XDG_CONFIG_HOME/financial-privacy/`（未設定なら `~/.config/financial-privacy/`）です。Windows では、復元用の秘密鍵に他のユーザーがアクセスできない設定であることを確認します。同じアカウントでエージェントやコマンドを分けても、OS の権限は分離されません。
- XLSX の復元ファイルには、既定で **原本のブック全体を暗号化したコピー**が含まれます。編集済み結果だけを復元する場合は `mask --xlsx-result-only` で原本コピーを省略できます。このモードでは元のファイルは復元できません。原本と同じ機密性で扱ってください。復元には、変更していないマスキング済みファイル、それと対になった暗号化済みの復元ファイル、対応する秘密鍵が必要です。編集、再保存、AI による書き換えを行ったファイルは復元対象外です。既存ファイルは上書きしません。暗号化とハッシュの一致は作成者の証明ではないため、信頼できる経路で受け取った組だけを復元します。

### 対応範囲と検証

- **Excel `.xlsx`:** 単純な表やキーと値の一覧に対応します（原本は最大 5,000,000 バイト。別途、構造上の制限があります）。出力は表示されているセルの値を基に作った別のブックです。非表示のシート・行・列、コメント、リンク、原本のメタデータは引き継ぎません。表示セルに数式があるか、結合セルがある場合は処理を止めます。`.xls` と `.xlsm` は非対応です。Excel の既定値は `--layout auto` です。見出し行を持つ表には `columns`、2列のキーと値には `pairs` を、構造が分かっている場合に指定できます。未知の見出しや自由記述欄は人が確認します。
- **その他の復元対象:** UTF-8 の TXT、表のない単純な Markdown メモ、CSV/TSV、JSON/JSONL。ほかの文書、画像、音声のプレビューは別機能であり、不可逆です。復元可能な CLI の代わりに無断で使わないでください。
- **検証:** Linux での合成テストでは、バイト単位での復元、異なる鍵や変更されたファイルの拒否、標準 CLI の対象処理が通信を試みないことを確認しています。リリース用 CI は Linux と Windows ネイティブの両方の CLI チェックを必須とします。対象リビジョンの結果は [GitHub Actions](https://github.com/pineful/financial-privacy-skills/actions) で確認してください。CI が通っても、デスクトップ版 Excel の画面動作や各社の PC 設定まで検証したことにはなりません。承認された自分の PC で合成テストに合格してから実務データを扱います。[Windows の詳細](windows-native.ko.md)、[復元可能な形式の詳細](reversible-files.ko.md)（いずれも韓国語）、[セキュリティ](../SECURITY.md)を参照してください。
- **言語の制限:** 英語・日本語の案内や、韓国語・英語・日本語の固定の合成デモは、任意の言語の個人情報検出を保証するものではありません。自由文の検出ルールは主に韓国語向けです。日本語 OCR は後述の限られた用途だけを対象とします。

## クラウドで編集した結果のトークンをローカルで復元

[ローカル処理ガイド](cloud-result-local-restore.ko.md) に従い、人が確認したマスキング済みコピーだけを送ります。`plan-result` と `restore-result` は、編集済みファイルをローカルで発行したマスキング済みファイル・暗号化対応表の組と照合し、既知のトークンだけを手元で復元します。従来の `restore` は元ファイルの完全復元用です。列名で Excel を単純結合するだけの場合はローカル結合ツールを使用します。[Codex・Claude Code・Gemini CLI のローカル設定](local-vendor-adapters.md) に Web チャットは含まれません。
XLSX の合成データ往復テストでは、ローカルのマスキング済みファイルに、対応する暗号化マップ（`--mapping`）を指定して `prepare-result-xlsx` を実行します。結果では発行した行 ID と元の見出しを維持してください。行・列の並べ替えは可能です。この手順では確認用ファイル、対応表、秘密鍵は送信しません。

## プロンプト例（合成データのみ）

- ローカル準備：「この PC の合成メモを Python でマスキングし、確認用ファイルだけ作成してください。原文・トークン・対応表・鍵を表示または送信しないでください。」
- 承認した最小限の表を加工：「完了行だけを残してください。元の列見出しと各行の `__FP_ROW_ID__` を維持し、`ZPRIV2_` トークンを変更・複製したり別のセルへ移したりしないでください。」
- 手元で `plan-result`、`restore-result` の順に実行します。既定は厳格検査です。意図した欠落を確認した場合のみ両方に `--allow-omissions` を付けます。この機能は業務処理や送信を行わず、プロンプトによる自動起動も保証しません。

[手順の詳細（韓国語）](quickstart.ko.md) · [合成検証の範囲](../evaluation/ci/final-python-samples.ko.md)

## 合成デモと Codex の役割（任意・実験段階）

標準ライブラリだけを使うデモには Python 3.10 以上が必要です。API キーは不要です。

```bash
python scripts/demo.py mask --lang ja --mode minimal
python scripts/demo.py mask --lang ja --mode token
python scripts/demo.py restore --job JOB_ID --confirm-synthetic-only
```

`JOB_ID` はデモが返した ID に置き換えてください。`minimal` は不可逆です。`token` は合成例であり、上記の暗号化ファイル処理とは異なります。`--lang` に `ko`、`en`、`ja` を指定できます。Codex のプロジェクトで `$mask-financial-pii` を、別途明示的な依頼がある場合だけ `$restore-financial-pii` を呼び出します。独立した依頼ごとに専用サブエージェントを新規起動し、ジョブ ID と出力先を分けます。同時実行は、クライアントが追加の依頼を受け取る時点と同時実行枠に依存します。指定エージェントを起動できない場合は、原本を読まずローカル CLI を案内します。原本・対応表・鍵はモデルに渡しません。モデルの回答は、アプリが実際に送信した内容の証明ではありません。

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

### 住所の例外設定（ローカル専用）
1 行 1 項目の UTF-8 TXT のみ、`--address-policy mask`（既定）、`keep`（所在地を維持）、`dong`（韓国の住所に明記された洞まで残し、判定できない場合は住所全体をマスク）を選べます。確認用ファイルだけに適用し、外部送信の範囲は変わりません。ベンダーアプリの自然文による自動選択は未検証です。

### 確認手順と対応表の分離

`--vault-dir` を指定すると、暗号化対応表を同期対象外の既存の所有者専用フォルダーへ保存できます。実務では秘密鍵を復元専用のアカウントまたは端末に保管してください。同じアカウント内でフォルダーを分けるだけでは権限の分離にはなりません。残った長い数字列の件数は確認の手がかりであり、外部送信の許可ではありません。リンクやアクティブなマークアップを含む編集済み TXT は復元を保留します。復元結果はローカルのテキストエディターで確認してください。[インストール・合成データ検証](quickstart.ko.md)

例の `JOB.age` はマスキング結果の `mapping` に表示された名前に置き換えてください。既定の保管先は、Windows では `%LOCALAPPDATA%/financial-privacy/mappings`、Linux では `${XDG_CONFIG_HOME:-$HOME/.config}/financial-privacy/mappings` です。非同期の専用フォルダーを `--vault-dir` で指定できます。金額は既定では残るため、機密の場合は `--mask-amounts` を指定してください。既存の `mapping.age` も復元に使用できます。秘密鍵には別の復元専用アカウントか承認済みのオフライン保管先を使用してください。同じアカウントで実行するソフトウェアに対しては、フォルダーを分けるだけではアクセスを制限できません。
