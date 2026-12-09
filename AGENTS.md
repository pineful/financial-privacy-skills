# Project workflow for Codex

This repository is safe to try only with included synthetic data. Its prompts are not a security boundary.
- For a simple header-name XLSX append, use the approved native local merge route rather than exporting data or sending originals to a model. If no approved local execution is bound, direct the user to the local CLI. See docs/cloud-result-local-restore.ko.md.
- Parent only: on direct masking/preflight, invoke `mask-financial-pii`; on a separate explicit restore request, invoke `restore-financial-pii`. The skill dispatches exactly one named worker per request; do not also launch one here.
- Receive independent requests as separate jobs, with separate named worker instances, IDs and new output locations. If a request is delivered while another runs, do not reuse or cancel the first worker. Queue only when at the client concurrency limit. Do not treat implicit steering text as a new request.
- Named workers follow only their worker procedure for routing and do not spawn or invoke the entry skill. Masking never triggers restore. Return only safe status or local CLI handoff; never upload, attach, or publish results.
- On a separate explicit request for restoration, use financial_privacy_restore. Return only a receipt or local handoff. Restore must never be chained from masking.
- The project uses the current Codex project-scoped custom agent folders. Both inherit the root environment; no separate OS permissions are created by these files. Real deployment must isolate service identities and files outside the model-accessible workspace.
- For substantive source changes, rerun the synthetic unit tests and the separately bundled boundary evidence verifier. Never add real customer data, request logs, credentials or restoration mappings to the repository. Re-review output before any egress.
