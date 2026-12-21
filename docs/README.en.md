# Financial Privacy Skills

Mask financial and personal data on your own computer before using AI, then restore approved values locally. The standalone Python CLI is tested on Windows x64 and Linux. After installation, the default workflow needs no AI account or API key.

[한국어](../README.md) | English | [日本語](README.ja.md)

**[Download v1.3.0](https://github.com/pineful/financial-privacy-skills/releases/tag/v1.3.0)** · [Install and try it](#install-and-try-with-synthetic-files) · [Change log](../CHANGELOG.md) · [MIT license](../LICENSE)

Extract **Source code (zip)**. Open a terminal in the extracted folder that contains `scripts`. With Python 3.12, this built-in demo needs no sample file, additional package, or key:

```bash
python scripts/demo.py mask --lang en
```

Expect `REVIEW_REQUIRED` and a synthetic status. This is not a scan of an actual file. The file workflow below uses `age` to protect the recovery map.

**New in v1.3.0:** Pasted birth-date tables remain protected across page markers, blank lines, and multiline notes. Business dates may also be masked when a pasted boundary is ambiguous. If you need independently identified business dates, use a supported original XLSX file locally and inspect the result. Amounts are preserved by default. **Pasted TXT limitation:** For pasted TXT tables, `--mask-amounts` can leave digit-only values like `156000` unchanged even under an amount header. Digits alone do not distinguish a price from a quantity or a reference number. For sensitive amounts, run the option on the supported original XLSX locally and review the relevant columns against the source. Do not share a copy you cannot verify. Masking is not permission to share. Keep the original, private key, and recovery map on your computer.

## Python first

Run `python scripts/privacy.py --help` from the repository root. Use `mask`, `check-pair`, and separately confirmed `restore` for reversible files. Keep workbook merging, summarizing and comparison in the caller’s workflow, not in this privacy layer. The existing commands and key/approval requirements are unchanged. No model, subagent, MCP, or login is required. Use optional subagents only to coordinate genuinely model-dependent work, with separately reviewed and authorized minimal inputs. A subagent does not isolate files or keys. Running the CLI on a cloud host means those files are already in that environment; it is not pre-upload masking on your PC.

For a prompt written in a local UTF-8 TXT file, use `mask-prompt` **before submission**. It does not send or interpret the request. This is a local review copy, and no candidates is not permission to transmit. Korean rules cover selected names, spoken phone digits, account patterns, addresses and resident-number candidates. An optional local `--local-sensitive-terms TERMS.txt` file, one exact term per line, handles private aliases and internal identifiers. An already submitted prompt cannot be retroactively protected.

## Supported scope

The verified scope is the standalone **local CLI** on Windows and Linux. Appending workbooks by header runs locally without a model. Codex, Claude Code, and Gemini CLI adapters are experimental. Live model dispatch to a named worker, automatic routing from a natural-language request, and vendor egress have not been verified. For sensitive documents, start with the standalone local CLI.

## Safer workflow after practical document review

Keep merge, sort and extraction local. For an approved external step, prepare only fixed-schema workflow facts or opaque row handles; no automatic upload. General masking previews stay local. Missing issued placeholders or required workbook rows block edited-result restoration by default. For an intentionally filtered result, explicitly plan and approve `--allow-omissions` to restore only verified surviving tokens. Retained XLSX tokens must still match their original opaque row handle and header. Free-form text still needs contextual human review. [Commands and verification scope (Korean)](practical-release-gate.ko.md).

[한국어](../README.md) · [日本語](README.ja.md)

> **Manually review the exact file before any external transfer.** Masking is best-effort. Sensitive information can remain in visible content, filenames, attachments, images, hidden data, or logs. Neither a passing test nor finding zero candidates proves safety, compliance, or authorization. To the extent permitted by law, the software is provided as is, without warranty, and the providers are not responsible for use, omissions, or resulting damages. Never put real customer information into the synthetic demos.

The local split-ID check can hold a nearby six-digit date-shaped component paired with a plausible seven-digit component even without a known label. It does not join values across worksheets, cells, unrelated sections, or long gaps, and does not guarantee detection of isolated components or private reference codes. Review the exact proposed export locally. Six deliberate legacy-preview cases document a real blind spot for unfamiliar internal identifiers; that preview is not an export surface. The Japanese vertical OCR regression allows up to five held cases out of twelve valid inputs. A hold calls for human review, and neither threshold proves release safety.

A six-digit date near a seven-digit identifier is not automatically cleared by field labels, because an ID can be pasted into those fields. Distinct owners can make reverse-order pairs, adjacent rows and labeled unitless amounts or counts eligible for local review, but ID/split cues rule out keeping them. For business dates, YYYY-MM-DD helps distinguish a date whose explicit century is incompatible with the second half. It does not exempt compatible pairs or clear birth/identity clues. Use `review-identity-pairs INPUT` (add `--prompt` for a prompt) locally on TXT, Markdown or XLSX. Re-run masking with the same options, `--identity-pair-review-digest DIGEST` and one `--confirm-business-pair-at N` or `--mask-identity-pair-at N` per displayed candidate. Unresolved, changed or duplicate decisions block output. `cannot_keep` identifies candidates requiring local redaction. Keep decisions affect only the local review copy, never authorize external AI delivery, and do not mean business numbers are safe to disclose.

Check the encrypted map before restoring: `python scripts/reversible_file.py check-pair MASKED MAPPING`. Prints only readiness/counts, never original data.

## Reversible masking on your own computer

The local CLI writes two separate artifacts: a **masked copy for review** and an **encrypted recovery file** (a per-file `JOB.age` in the private vault). It does not call an AI API or upload files. Keep the original, private key, encrypted recovery file, and restored output out of cloud chat, logs, synchronization folders, and workspaces accessible to a hosted agent. The masked copy is a local review artifact; the supported optional outbound payload is the separately generated minimal projection. The CLI assumes a trusted, uncompromised PC and OS; it does not detect malware, protect against memory disclosure, verify sync settings, or enforce OS-level network blocking by default.

### Install and try with synthetic files

Clone or extract this repository. Keep `.codex/` and `.agents/` only if you plan to try the optional adapters. Use CPython 3.12 for the tested configuration and install [age 1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0) from a trusted source, placing `age` and `age-keygen` (on Windows, the `.exe` binaries) on PATH. Install the pinned Excel dependency before any file processing. Verify installation with `age --version`. Start with synthetic files, not business data.

**New recovery environment:** use `--encrypt-identity` in an interactive local terminal only if no recovery key exists. Do not replace an existing key. Audit logging is optional. Skip creating an existing approved audit directory; omit both the audit setup and `--restore-audit-dir` if not logging. See [protected local recovery setup](protected-local-restore.ko.md).

**Windows (PowerShell, native CPython x64, local NTFS):** neither WSL2 nor Excel is required by the CLI. Use absolute paths on a local, non-synced drive. In these examples `C:\LocalWork` already exists, and `review-001` and `restored.xlsx` do not.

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

**Linux (shell):** run from the repository root. OS-level socket isolation is optional via `--strict-linux-isolation` before the subcommand and requires libseccomp.

```bash
python3.12 -m pip install -r requirements-reversible.txt
PRIVACY_NATIVE_REQUIRE_AGE=1 python3.12 -m unittest discover -s tests -p 'test_native_reversible_cli.py' -v

python3.12 scripts/privacy.py setup-local-keys --encrypt-identity
audit="$HOME/.financial-privacy-restore-audit"
python3.12 scripts/privacy.py setup-local-audit "$audit"
python3.12 scripts/privacy.py mask sample.xlsx --output-dir ./review-001
python3.12 scripts/privacy.py restore ./review-001/masked.xlsx /private/vault/JOB.age --output ./restored.xlsx --confirm-local-restore --restore-audit-dir "$audit"
```

### How keys and recovery work

- Generate the pair once on the authorized recovery account. `recipient.agepub` is the public key: it encrypts the recovery file and can be placed on the masking account after verifying its origin. `identity.agekey.age` (legacy unencrypted format: `identity.agekey`) is the private key: keep it only in the authorized recovery environment. Never share it with the recovery file. Losing it makes existing recovery files unrecoverable; if needed, back it up separately under restricted access.
- The default key directory is `%LOCALAPPDATA%\financial-privacy` on Windows, or `$XDG_CONFIG_HOME/financial-privacy/` (otherwise `~/.config/financial-privacy/`) on Linux. Windows verifies user-only access on the recovery key. Running two agents or two commands under the same account does not separate OS permissions.
- By default for XLSX, **the recovery file contains an encrypted copy of the entire original workbook**, not just a handful of values. For a workflow that restores edited results only, `mask --xlsx-result-only` omits that original-workbook copy; it cannot restore the original file. Treat it as confidential as the original. Restore requires the exact, unchanged masked artifact and its corresponding encrypted file plus the private key. An edited or re-saved copy, including AI-generated revisions, cannot be used for restoration. Outputs do not overwrite existing files. Encryption and hash checks do not establish who created the pair; restore only files from a trusted handoff.

### Scope and verification

- **Excel `.xlsx`:** simple tables and key–value layouts (source limit 5,000,000 bytes, additional structural limits apply). The masked output is a new values-only workbook based on visible cells; hidden sheets, rows and columns, comments, links and original document metadata are not copied. Visible formulas or any merged cells cause the CLI to decline processing. `.xls` and `.xlsm` are unsupported. Default `--layout auto` is for Excel; choose `columns` for a header row or `pairs` for two-column key–value layouts when you know the structure. Review unfamiliar headers and free text yourself.
- **Other reversible input:** UTF-8 TXT and simple Markdown notes (not Markdown tables), CSV/TSV, JSON and JSONL. Other document, image and audio preview paths are separate and irreversible; do not substitute them silently for this CLI.
- **Evidence:** synthetic Linux checks include byte-exact recovery, wrong-key or changed-file rejection, and network-attempt testing of the exercised default CLI. Release CI requires both Linux and native Windows CLI checks. See [GitHub Actions](https://github.com/pineful/financial-privacy-skills/actions) for the result on the exact revision. Neither CI nor successful CLI use verifies the Excel desktop UI or your corporate PC configuration. Do not use the CLI on real data until the applicable synthetic self-tests have passed on your own approved PC. See [Korean Windows details](windows-native.ko.md), [reversible format details](reversible-files.ko.md), and [security](../SECURITY.md).
- **Language limits:** English and Japanese documentation, and fixed Korean/English/Japanese synthetic demos, do not certify arbitrary multilingual PII detection. The free-text detector focuses on Korean; fixed Japanese OCR has a separate narrow scope described below.

## Restoring tokens in a cloud-edited result

Use [the local round-trip guide](cloud-result-local-restore.ko.md) for synthetic edited-result tests, not uploads. Use `plan-result` and `restore-result` to verify the edited result against the original local masked-file/encrypted-map pairs and then restore known tokens locally. The original `restore` command is for byte-exact recovery, not edited results. For a simple column-name Excel merge, use the local merge program instead. [Local Codex, Claude Code and Gemini CLI setup](local-vendor-adapters.md) does not include web chat.
For the local synthetic XLSX round-trip, run `prepare-result-xlsx` on the local masked copy with its matching encrypted map (`--mapping`). The returned workbook must keep the generated row ID and original field names; row and column reordering is allowed. Do not send the review workbook, mapping or private key using this workflow.

## Example prompts (synthetic inputs only)

- Local preparation: “Mask the synthetic memo on this PC with Python. Produce a review copy only. Do not upload or print the original, tokens, map, or key.”
- Editing an approved minimal workbook: “Keep completed rows only. Keep the original headers and each row’s `__FP_ROW_ID__`; do not alter, duplicate, or move `ZPRIV2_` tokens to different cells.”
- Restore locally using `plan-result` and `restore-result`. Strict is the default; use `--allow-omissions` on both commands only after reviewing intentional omissions. This does not run the business task or send anything. Prompts do not guarantee automatic invocation.

[Full quickstart (Korean)](quickstart.ko.md) · [Final synthetic test scope](../evaluation/ci/final-python-samples.ko.md)

## Separate synthetic demo and Codex handoff (optional experiment)

The standard-library demo uses Python 3.10 or later and requires no API key. Examples:

```bash
python scripts/demo.py mask --lang en --mode minimal
python scripts/demo.py mask --lang en --mode token
python scripts/demo.py restore --job JOB_ID --confirm-synthetic-only
```

Replace `JOB_ID` with the result returned by the demo. `minimal` is irreversible; `token` is only a synthetic example and is not the encrypted file workflow above. Try `ko`, `en`, or `ja` with `--lang`. In the Codex project, invoke `$mask-financial-pii` or, on a separate explicit request, `$restore-financial-pii`. Each independent request starts a fresh named worker with a separate job ID and output location. Overlap depends on when the client delivers the second request and on available worker slots. If named delegation is unavailable, stop and use the local CLI instead; never hand original files, maps, or keys to a model. A model's reply is not evidence of what the app transmitted. See [Codex custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents) and [Skills](https://learn.chatgpt.com/docs/build-skills).

## Experimental meeting audio
See the [audio instructions and examples](meeting-audio.ko.md). The separate redact-meeting-audio skill groups spoken digit/letter fragments for review and can replace a human-approved WAV interval with a beep across both channels. It retains a surname only if the boundary was verified. The optional local-ASR CLI can prepare a review-only WAV; the model weights and automatic surname boundary alignment are not bundled. Do not upload recordings or timestamps containing real secrets.

### Optional offline transcription and automatic WAV preview
Install `faster-whisper==1.2.1` in a separate Python environment. Download model.bin, config.json, tokenizer.json and vocabulary.txt from the same version of a [local CTranslate2 Whisper model](https://huggingface.co/Systran/faster-whisper-tiny) without using real audio. Locally prepare a mono/stereo 16 kHz, 16-bit PCM WAV (maximum 60 minutes). Then run:

```bash
python scripts/audio_auto.py SOURCE.wav PREVIEW.wav --model-dir LOCAL_MODEL_DIRECTORY --lang en --review-times REVIEW_TIMES.json
```

Use `ko`, `en` or `ja` to choose transcription language. A plain-text local name dictionary is optional via `--known-names-file`; do not share that file. Linux refuses new sockets before inference by default (requires libseccomp); Windows/macOS need separate OS network isolation. Results require a full listening review. No candidate or an incomplete high-risk numeric sequence blocks the export. Full names are replaced automatically; retaining a surname requires a separate, hand-verified timing plan. See [review steps and limitations](meeting-audio.ko.md) and [smoke test results](../evaluation/audio-automatic-smoke.md).

## Japanese OCR preview

[Local Japanese OCR instructions](japanese-ocr.ko.md) (Korean). Printed horizontal and vertical PNG and single-page PDF are supported in a synthetic fixed-form preview. Output is limited to two allowlisted operational facts. This is not arbitrary Japanese PII detection or redaction; never pass raw OCR output to a cloud model.

### Optional local address policy
For one-field-per-line UTF-8 TXT notes only, choose `--address-policy mask` (default), `keep` (keep physical address), or `dong` (keep an explicitly written Korean locality prefix through dong, otherwise mask the whole address). This changes only the local review copy and does not expand the outbound schema. Automatic prompt routing in vendor apps has not been verified. [Details and checklist](practical-release-gate.ko.md).

### Review checks and separate map storage

Use `--vault-dir` to write an encrypted map to a separate existing owner-only directory that is not synced. Keep the private identity on a separate authorized restore account or device for work use; folder separation alone does not protect against another process using the same account. A count of remaining long digit sequences is a review aid, not a safety result. Edited TXT containing links or active markup is held. Inspect restored results in a local plain-text editor. See the [installation and synthetic validation checklist](quickstart.ko.md).

Replace the example `JOB.age` with the filename in the mask command’s `mapping` result. The default vault is `%LOCALAPPDATA%/financial-privacy/mappings` on Windows and `${XDG_CONFIG_HOME:-$HOME/.config}/financial-privacy/mappings` on Linux. Use `--vault-dir` for an existing private, non-synced directory. Amounts are preserved by default. **Pasted TXT limitation:** For pasted TXT tables, `--mask-amounts` can leave digit-only values like `156000` unchanged even under an amount header. Digits alone do not distinguish a price from a quantity or a reference number. For sensitive amounts, run the option on the supported original XLSX locally and review the relevant columns against the source. Do not share a copy you cannot verify. Older `mapping.age` files can still be passed to restore. Keep the private key in a separate recovery account or approved offline backup; folder separation alone does not restrict software running as the same account.

**Pasted name tables:** Include the name header when pasting a tab-, comma-, or pipe-delimited table into UTF-8 TXT or the local prompt path. Quote any CSV memo containing commas. An unquoted memo before the name can shift it even when the field count matches; the masker may also mask later text fields. Re-export uncertain rows with intact CSV/XLSX cell boundaries and review the masked copy. Headerless lists and arbitrary names in prose are not covered by this rule.
