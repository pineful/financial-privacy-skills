# Security and responsible use

**Best-effort only. Mandatory human inspection before any egress.** See the notice at the top of each README. There is no warranty, no guarantee of de-identification or legal compliance, and no assumption of liability to the extent permitted by applicable law.

## Local CLI vs. synthetic demo

- The reversible CLI reads files on the machine where it runs. Run it in a standalone local terminal or an independently approved local processor, never in a hosted shell with real data. It does not call a cloud model, upload files or take control of networking by default. Linux socket denial is an optional setting.
- The CLI assumes a trusted, uncompromised machine. It cannot detect compromise, memory exfiltration, sync agents, or a prior upload. A Codex subagent inherits the parent execution permissions; prompts and skills do not enforce isolation.
- Hold the private age identity only in the approved local restore context, separately from encrypted maps. Use a trusted recipient public key. Successful decryption and pair/hash checks do not authenticate the creator of a replacement pair. Restore only a pair from a trusted run. For XLSX, the encrypted map contains the entire original workbook.
- A freshly generated review copy is not automatically safe. Read what would be shared, inspect the exact file and its name, and upload only what the organization authorizes. Never send originals, restore keys, maps or restored output to a model, a Git checkout, an issue, or a PR. The synthetic demo is not an operating-system control and must not be used with customer data.
- In regulated use, define separate processor and restore access and an approved recipient and channel. A model's account of the context it saw is not evidence of what an application transmitted.

If sharing a problem, use a minimal synthetic example and state versions and the expected safe behavior. Do not post actual identifiers, credentials, system locations or internal exam material. Use the repository's private vulnerability reporting feature when enabled for valid issues; if unavailable, do not post secrets publicly.
