# Project workflow for Codex

This repository is safe to try only with included synthetic data. Its prompts are not a security boundary.

- On a direct masking/preflight request, use financial_privacy_mask. Do not auto-restore, send, attach or publish results.
- On a separate explicit request for restoration, use financial_privacy_restore. Return only a receipt or local handoff. Restore must never be chained from masking.
- The project uses the current Codex project-scoped custom agent folders. Both inherit the root environment; no separate OS permissions are created by these files. Real deployment must isolate service identities and files outside the model-accessible workspace.
- For substantive source changes, rerun the synthetic unit tests and the separately bundled boundary evidence verifier. Never add real customer data, request logs, credentials or restoration mappings to the repository. Re-review output before any egress.
