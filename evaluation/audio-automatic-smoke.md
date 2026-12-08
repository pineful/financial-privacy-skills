# Automatic audio smoke tests · 자동 녹취 시험

Verified on 2026-12-08. No meeting or customer audio was used. Audio was synthesized locally with FFmpeg/libflite (English) and eSpeak NG (Korean/Japanese). Model files and optional packages were downloaded before processing. Audio transcription and rendering ran from local files under Linux socket blocking. The tests do not establish phone/app/connector egress, provider logging, or actual meeting accuracy.

| Sample/model | End-to-end result |
| --- | --- |
| English Flite, SYSTRAN faster-whisper tiny | Produced a review-only WAV; found the synthetic name and four-digit code. The speech model returned hyphenated separate digits; the fixed parser covered all four. A second local ASR pass no longer transcribed the synthetic name or original digit chain. This second pass is supplemental, not proof of total removal. |
| Korean eSpeak, tiny | Did not reliably recognize cues and blocked export. |
| Korean eSpeak, small | Recognized a code or phone cue but missed or distorted parts of the numbers in two examples; blocked export rather than passing a partial detection. Did not validate automatic Korean name detection. |
| Japanese eSpeak, tiny/small | Did not obtain reliable candidates; blocked export. Not evidence of Japanese ASR accuracy. |
| Prepared Korean, English and Japanese timed transcripts | Unit-tested joining split digits after a known cue. This bypasses ASR and is a separate check. |
| Synthetic stereo WAV | Verified the beep replaces samples on both channels without mixing old samples; output length and non-target regions are preserved. |

Human review is required before any transfer, even when an output was generated. No result is a claim of confidentiality or compliance. Automatic restoration of speech is not supported. A surname-only edit uses a separately verified manual name boundary, not Whisper's word timestamp as a syllable boundary.

Tested engine: faster-whisper 1.2.1. Model revisions: tiny d90ca5fe260221311c53c58e660288d3deb8d356; small 536b0662742c02347bc0e980a01041f333bce120. Model weights are not bundled.
