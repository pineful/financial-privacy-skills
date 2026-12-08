# References and attribution

This repository ships independently written guidance and a narrowly scoped synthetic demo. It does not vendor the three projects below or bundle OCR models. They were used as design references; check their own licenses and notices before adding a dependency, copying code, or distributing a model.

- llm-privacy, Patrik Herák: https://github.com/patrikherak/llm-privacy (MIT), reversible tokenization idea and separation of raw/masked flows.
- presidio-ko: https://github.com/Bin0917/presidio-ko (MIT), Korean recognition and context.
- MaskingTape: https://github.com/ChoHyeonChan/maskingtape (Apache-2.0), local Korean context detection reference. Its public web demo is not used.

The evaluation ZIP identifies the public blank forms, OCR source and evaluation limits separately. All included sample records are synthetic.

Optional offline meeting-audio preview uses faster-whisper: https://github.com/SYSTRAN/faster-whisper and the separately downloaded SYSTRAN CTranslate2 checkpoints. This repository does not vendor the library or distribute its weights. The English test audio came from FFmpeg/libflite and Korean/Japanese diagnostic examples from eSpeak NG; test speech was invented, not customer data.

HWP 5.x input preview optionally calls syhwp v0.0.8 ([MIT](https://github.com/sysphere/syhwp/blob/main/LICENSE)) with olefile 0.47 in an isolated local process. For HWPX the preview directly parses the documented ZIP/OWPML structure using the Python standard library. The synthetic HWP fixture generator uses hwplib 1.1.11 separately; none of these upstream sources or binaries is bundled.
- age `v1.4.0`: https://github.com/FiloSottile/age/releases/tag/v1.4.0 (BSD-3-Clause). Optional installed runtime for the default reversible command; CI verifies the official Linux amd64 artifact checksum. The age binary, any key and encrypted example mapping are not bundled.
