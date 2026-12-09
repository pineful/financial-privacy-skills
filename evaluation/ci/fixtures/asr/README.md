# Fixed synthetic ASR validation fixtures

These clips were synthesized solely for this test from fictional sentences; no human recordings or real identifiers. The regular CI test verifies the decoded WAV SHA-256 and never depends on the runner’s text-to-speech version. The source phrases/voices were:

- `phone` / FFmpeg libflite voice `slt`: For verification the phone number is zero one zero zero zero one two nine eight seven six. Please continue the meeting.
- `ordinary` / FFmpeg libflite voice `kal`: Hello everyone today we review customer support response and the holiday schedule.
- `name` / FFmpeg libflite voice `slt`: My name is Marigold Zephyr. We will continue with the agenda.

Generation: FFmpeg libflite to PCM 16 kHz, mono, then gzip with mtime=0. Evaluation uses the pinned local model and verifies category, hold behavior and absence of output for the ordinary speech case. These fixtures are checks, not evidence of sensitivity on real meetings.
