# Security and responsible use

**Best-effort only. Mandatory human inspection before any egress.** See the notice at the top of each README. There is no warranty, no guarantee of de-identification or legal compliance, and no assumption of liability to the extent permitted by applicable law.

## What the preview does not enforce
- A Codex custom agent inherits the parent security environment. A prompt or a disabled implicit skill invocation is not an access control.
- The demo makes no API call. It is synthetic only: there is no arbitrary input import, secure per-user vault, operating-system isolation, application egress interception, or path through production model providers.
- Never copy production fixtures, mapping files or unredacted reports into a Git checkout, issue, PR or model session. Never rely on this demo for regulated data.
- A real implementation must bind receipt, identity, purpose, expiry, document version and output destination within a separately authorized service. Prevent raw access from the root model, both agents and their tools. Use independently observed egress, not the model's answer, as evidence.

If sharing a problem, use a minimal synthetic example and state versions and the expected safe behavior. Do not post actual identifiers, credentials, system locations or internal exam material. Use the repository's private vulnerability reporting feature when enabled for valid issues; if unavailable, do not post secrets publicly.
