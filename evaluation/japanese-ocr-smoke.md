# Japanese OCR smoke test (synthetic forms only)

Linux, Tesseract 5.5.0, official tessdata_fast tag 4.1.0. Horizontal (jpn) and vertical (jpn_vert) use distinct layout modes. Only fixed receipt-status and next-business-day-time values are mapped into an output whitelist.

| Fixture | Expected observed result |
| --- | --- |
| Printed horizontal PNG / visually rendered single-page scan PDF | Partial receipt, 15:00 |
| Printed vertical PNG / visually rendered single-page scan PDF | Received, 16:00 |
| Duplicate response deadline / missing response deadline / blank PNG | Blocked, no JSON payload |
| Multi-page / password-protected / corrupt PDF | Blocked, no JSON payload |

Synthetic names, phone digits, PDF hidden text and image metadata are not forwarded. The script emits no original bytes, raw OCR or provider requests. On Linux a seccomp probe denied a new socket before reading input. Both positive layouts require human review despite their correct result. A working-draft 2.5× PDF render initially misread a Japanese label and blocked; the final 2× render passed the selected fixtures. That sensitivity is a reason not to generalize to other quality, layouts, or arbitrary documents.

Language data SHA-256:
- jpn: 1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d
- jpn_vert: bf1e2640954691797e2dc14f38533e601b59ee37958698ae0f0b81dc6f09c71b
