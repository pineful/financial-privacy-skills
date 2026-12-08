# Financial Privacy Skills

[한국어](../README.md) · [日本語](README.ja.md)

> **Human review is mandatory before any external transfer.** Automatic masking is best-effort. Sensitive data may remain in text, images, attachments, hidden fields, metadata or logs and may still be sent. A passing test does not prove safety, compliance or authorization. To the extent permitted by applicable law, the providers are not responsible for results or damages arising from use or omissions. This software is provided **as is, without warranty**. Use synthetic data only with this preview.

## Install and test

1. Clone or download and extract the repository. Keep the .codex and .agents directories. Use a separate test project, not a production workspace.
2. Install Python 3.10 or later. The example uses the standard library; no API key is needed. On Windows use py -3 if python is unavailable.
3. From the repository root run: python -m unittest discover -s tests -v
4. To use both custom agents, open the project in Codex and review the project configuration before trusting it. See [Codex custom agents](https://learn.chatgpt.com/docs/agent-configuration/subagents) and [Skills](https://learn.chatgpt.com/docs/build-skills).

## Use

- Prepare a minimal sample: python scripts/demo.py mask --lang en --mode minimal
- Prepare a reversible synthetic sample: python scripts/demo.py mask --lang en --mode token
- Review the exact payload before sharing. This demo sends nothing and returns REVIEW_REQUIRED. The masking agent may explain or inspect a safe receipt, never upload or read a raw file.
- Restore explicitly in your own terminal: python scripts/demo.py restore --job JOB_ID --confirm-synthetic-only (replace JOB_ID). The result is a local file, not chat output. The restoration agent checks the handoff only and is never invoked by masking.
- Test ko, en and ja by changing --lang. The separate evidence archive covers a bounded Korean finance workflow and Korean/English OCR. It is not a claim of arbitrary multilingual detection, unrestricted Japanese OCR, secure vaults, or native document sanitization.

Check final bytes, filenames, attachments, images, notes, metadata, hidden layers and logs. A cloud model cannot prove what the app transmitted. Real use requires a separately implemented local data processor, independent restore identity, verified egress and your organization's approval. See [security](../SECURITY.md).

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
