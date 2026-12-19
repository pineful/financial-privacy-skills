# PR privacy regression gate

The workflow runs on pull requests with no path filter, on the merge queue, and on every push to main. Required status check name: **privacy-synthetic-gate**. In Settings → Rules → Rulesets, require a pull request and this check from GitHub Actions for the default branch, with no bypass actors. The workflow file by itself does not enforce a merge gate. Forks may need GitHub runner approval; an unrun/failed required check cannot pass the rule.

Only synthetic inputs enter this verification. Downloaded models are pinned and checked before testing. The 1,000-case structural, fixed-form, OCR, Korean review, audio, and restore run creates an offline socket pair before blocking new sockets. The receiver inspects actual bytes, not a model's claim. Six explicit synthetic adversarial probes simulate a human mistakenly forwarding a weak free-text preview; only their known marker may reach the mock process. These are not authorized product exports. Other unexpected receipts, mismatches or original values fail the check. Japanese vertical OCR must meet the verified minimum recall while never returning an incorrect field. No real LLM endpoint, raw evidence upload, or GitHub secrets are used by tests. The 135M local LLM output is recorded only as a comparison and cannot override the receiver verdict.

To reproduce on Linux: install Ubuntu's `tesseract-ocr fonts-noto-cjk ffmpeg` and Python 3.12. Set fresh absolute `PRIVACY_DEPS` and `PRIVACY_OUT` directories, run `pip install -r evaluation/ci/requirements.txt` and `bash evaluation/ci/download_models.sh`. Then run `python -m unittest discover -s tests -v` and the five Python commands under the workflow's test steps. No generated fixture corpus or capture file is committed.

See the [Korean practical release checklist](release-checklist.ko.md) for feedback IDs, acceptance criteria, and evidence to include in each PR.

### Frozen identity-note regression gate

`identity_regressions.py` evaluates invented notes via the shipped masking path
and the actual handoff gate with an in-process receiver. It never reads real
notes, private holdouts or network destinations. Annotation supplies the
expected sensitive parts independently of detection. It reports unreviewed
copies, deliberately wrong local keep decisions, and actual mock-received
bytes separately. A local keep cannot authorize send. The historic ledger is a
measurement of c1d454d; the accepted floor records the improved behavior, so a
return to the historic leaks also fails. Adding a residual part for the same
case and path fails even if total leaks drop. An existing unreviewed exposure
may move behind explicit local review, never behind an outbound waiver.
Business cases may not regress to more intrusive outcomes without a deliberate
review of the fixture/budget. Do not refresh the accepted floor just to get a
green check; review the case-level diff and retain improvements.
The workflow logs summaries automatically. This is not an independent external
holdout or a zero-leak certification. Keep binned results and private fixtures
separate; do not publish private input, credentials, or raw captures.

The four-digit date is no universal exception. Compare its century with the
known code, treat conflicting birth evidence conservatively, and never dismiss
a value because a checksum fails or an age exceeds an arbitrary limit.
See [MOIS on randomized digits for newly assigned or changed numbers](https://www.mois.go.kr/plan2020/download/2020plan.pdf#page=18).
