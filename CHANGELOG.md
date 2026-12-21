# Changelog

## v1.3.1

- Protect recognized person-name columns in pasted UTF-8 text tables. Do not trust a matching field count when an unquoted memo can shift a name; nearby business text may be masked when the alignment cannot be established.
- Preserve a narrowly recognized standalone note between table sections and distinguish a clearly labeled amount from mixed text in a damaged CSV record. Keep the existing amount policy for bare numbers in pasted TXT.
- Document the pasted-amount limitation and a local column/record review workflow in Korean, English, and Japanese. Add Linux and native Windows coverage for the name-column cases; use supported original XLSX for sensitive bare-number amounts and inspect the review copy.

## v1.3.0

- Keep pasted birth-date tables protected across blank lines, page markers, subtotals, and quoted line breaks. Do not release dates after date-free filler rows; separate only explicitly recognized business-table headers. Added regression cases at both local masking and outbound checks.
- Document the native XLSX route for preserving independently identified business dates in supported workbooks.

- Separate explicitly owned dates and business numbers from nearby split-ID candidates when both fields and their separator are clear. Added local, source-bound, per-pair review for TXT/Markdown, prompts and XLSX. Hard identity checks and the independent outbound guard remain in force; ellipsis-separated groups no longer evade the shared scan.

- Check nearby split Korean identity-number shapes without requiring a known label. A separately named trailing field cannot alone clear a suspicious pair. Compare punctuation and digit variants without rewriting input; continue to block unresolved fragments in local copies and outgoing prompts.

- Normalize fullwidth forms for scanning without changing the source text or offsets. For potential Korean split IDs, resolve pairs before accepting ambiguous clock, count, or code labels. Keep explicitly unit-bearing values distinct and allow an immediately continued, separately owned field; do not carry that ownership across intervening lines. Uncovered candidates still block both the local copy and the staged AI request. Unlabelled prose and unrelated cells still require local review.

- Evaluate numeric shape independently of printing style and use per-value ownership to distinguish explicit amounts, dates, times and operational fields without exempting the rest of an ID record.

- Add an independent, fail-closed check for uncovered Korean ID fragments near an explicit record label. Report only local coordinates; block output and independently reject the affected staged AI prompt before transport.

- Recognize more width-checked front/back Korean ID components inside a bounded labelled record (including inline tables, explicitly wrapped values, and real-name identifier labels), without joining unrelated fields.
- Show one-based local line/column and review numbers for ambiguous customer labels; keep the exact source-bound approval and no-output-on-ambiguity rules.

- Refine compact identifiers and consultation note review.
- Add opt-in native age passphrase wrapping for new restore keys and minimal local audit records for explicit restore commands. Existing installations are not migrated.

## v1.2.3 (2026-12-12 KST)

- Distinguish ambiguous Korean business labels from confidently identified names, and ordinary branch-location references from customer addresses. Mask unresolved two-character customer-name candidates before rendering a preview, reporting a review count without logging the text. Add narrower patterns for dotted Korean IDs, compact identifiers, titled names, and building/unit and regional plate formats. Preserve explicitly labelled inquiry numbers and fixed-term generic products when no independent candidate overlaps.
- Preserve strictly recognized consultation metadata; opt in to candidate-only review for TXT/XLSX note fields. Unknown TXT keys and direct identifier fields remain conservatively masked.
- Accept a narrowly defined standalone versioned relative work path in plain edited text without relaxing active-link and token checks.

## v1.2.2 (2026-12-11)

- Fix first-use Windows concurrency by setting and verifying the private ACL before publishing the default map directory.
- Store encrypted maps away from review copies by default, reject folder overlap in either direction, and retain compatibility with existing map files.
- Improve Korean candidate boundaries and add customer IDs, vehicle plates, IP addresses and locality-only address candidates. Amounts are kept by default; use `--mask-amounts` to mask them.
- Add distinct refusal messages; verify native Windows and Linux, including 1,000 synthetic records.

## v1.2.1

- Mask the full account number in account-particle/road-name collisions and improve Korean 3-4-6 accounts, grouped or labeled payment-card candidates, KRW amounts, and contextual name candidates.
- Treat common abbreviated Korean worksheet headings as whole-value mask fields. Keep ordinary inventory cells and the original reversible mapping format.
- Add synthetic text and workbook round trips and direct checks of the masked bytes. Unlabeled prose and unknown headings still require manual review; correct restoration does not establish complete detection.

### Review follow-up

- Extend Korean candidate patterns and mask exact repeats of distinctive recognized values across plain text and visible worksheet notes. Report only a count of long numeric runs remaining, not the values or a clearance decision.
- Reject active link/markup content in edited TXT results and token-bearing XLSX cells. The original-byte restore command remains separate. Add a separate owner-only mapping vault option and sanitized setup/restore diagnostics without changing existing map files.

## v1.2.0 — Python-first protection / Python 우선 개인정보 보호 / Python 優先のプライバシー保護

- Add an offline Python entry point for masking, encrypted-map verification, and locally approved restoration. A UTF-8 prompt can be masked before submission without interpreting the task; new Korean candidates and an exact private alias list extend detection without automating outbound delivery.
- Keep strict restoration by default. An explicitly reviewed omission plan restores only verified surviving TXT/XLSX tokens without adding omitted content. Existing row/field binding, approvals, protected keys, and fail-closed checks remain.
- Make vendor subagents optional and explicit. The Excel merge utility remains separate from this privacy workflow.

- **한국어:** 모델 전송 전에 UTF-8 프롬프트를 로컬에서 가리고, 가공한 TXT·XLSX는 별도 승인 후 남은 토큰만 복원할 수 있습니다. 모델·MCP·서브에이전트는 기본 경로에 필요하지 않습니다.
- **日本語:** 送信前に UTF-8 プロンプトを手元でマスキングし、加工した TXT・XLSX の残存トークンを別途確認の上で復元できます。通常の経路にはモデル、MCP、サブエージェントは不要です。
- [Quickstart and examples](docs/quickstart.ko.md) · [Synthetic test scope](evaluation/ci/final-python-samples.ko.md)

## v1.1.0 — Strict local verification / 로컬 검증 강화 / ローカル検証の強化

- Block incomplete issued-token sets and incomplete XLSX rows. Reject damaged fixed forms before preparing a minimal payload. Add optional fixed-schema facts, opaque row-order plans and a synthetic-only deadline/receiver regression. No upload is implemented.

- **English:** Add local TXT and values-only XLSX token restoration with multiple independently issued encrypted maps and approval bound to exact result/pair bytes. Keep exact-original restoration separate. Add offline column-name workbook concatenation and opt-in job-ID-only stdio adapters for local Codex, Claude Code, and Gemini CLI. No upload or web chat support; see verification status before enabling any adapter.
- **한국어:** 로컬에서 발급한 암호화 대조표 여러 개로 가공된 UTF-8 TXT와 단순 XLSX의 토큰을 복원합니다. 결과·대조표 쌍이 승인 후 바뀌면 보류하고, 기존 원본 복원과 구분합니다. 열 이름 기준 오프라인 엑셀 결합과 Codex·Claude Code·Gemini CLI 전용 로컬 중계 구성을 추가합니다. 웹 채팅과 자동 업로드는 지원하지 않습니다.
- **日本語:** ローカルで発行した複数の暗号化対応表を使い、編集済み UTF-8 TXT または値のみの XLSX の既知のトークンを手元で復元します。従来の元ファイル復元とは別のモードです。列名でのオフライン結合と、Codex・Claude Code・Gemini CLI 向けの手動登録型ローカル連携を追加します。Web チャットや自動アップロードには対応しません。

## v1.0.0 — Reversible local files / 로컬 파일 가리기·복원 / ローカルファイルのマスキングと復元

- **English:** Adds native Windows x64 operation without WSL2 and reversible masking of simple XLSX workbooks. The review workbook contains visible values only; visible formulas or merged cells place the input on hold. The encrypted per-file map for XLSX contains the entire original. Restore uses the exact masked copy, its map, and the local private key. Human review is required before any external sharing. The Windows CLI and desktop Excel GUI are separate verification targets.
- **한국어:** WSL2 없는 Windows x64 실행과 단순 XLSX의 파일별 복원형 가리기를 추가했습니다. 엑셀 사본에는 보이는 값만 남기며, 보이는 수식 또는 병합 셀이 있으면 보류합니다. XLSX 암호화 복원표에는 원본 전체가 들어갑니다. 정확한 마스킹 사본·복원표 쌍과 로컬 개인키로만 복원하며 외부 전송 전 사람이 검수합니다. Windows CLI와 Excel 화면 검증은 별개입니다.
- **日本語:** WSL2 を使わない Windows x64 での実行と、単純な XLSX の可逆マスキングに対応します。確認用ファイルには表示される値のみを移し、表示される数式または結合セルがあれば処理を保留します。XLSX の暗号化された復元マップには元のブック全体が含まれます。復元には変更していないマスキング済みファイル、対応するマップ、ローカルの秘密鍵が必要です。外部送信前に人が最終確認してください。Windows CLI とデスクトップ版 Excel の画面は別々の検証対象です。

[한국어](README.md) · [English](docs/README.en.md) · [日本語](docs/README.ja.md)
