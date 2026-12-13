"""Python-first command line for the existing local privacy engines."""

from pathlib import Path
import subprocess
import sys

FILE_COMMANDS = (
    "setup-local-keys", "setup-local-audit", "mask", "mask-prompt", "review-customer-labels", "review-identity-pairs", "check-pair", "restore",
    "prepare-result-xlsx", "plan-result", "restore-result",
)
USAGE = """Usage: python scripts/privacy.py [--strict-linux-isolation] COMMAND [ARGS]

  setup-local-keys     Create a new local encryption key pair
  setup-local-audit    Create a separate owner-only directory for restore records
  mask                 Create a review copy; keep the encrypted mapping in the private vault
  mask-prompt          Create a local TXT prompt review copy without interpreting the task
  review-customer-labels  List source positions requiring a local name/business decision
  review-identity-pairs  List local numeric-pair review positions without printing values
  check-pair           Check a review copy and its encrypted mapping
  restore              Restore the original after explicit confirmation
  prepare-result-xlsx  Create a local review copy with bound row identifiers
  plan-result          Verify an edited result and generate its approval digest
  restore-result       Restore an edited result with its reviewed digest

Use COMMAND --help for arguments. No model, agent, login, or data upload.
Results and keys stay on the executing computer. A cloud computer is not your PC.
"""


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args in (["-h"], ["--help"]):
        print(USAGE, end="")
        return 0

    strict = args[0] == "--strict-linux-isolation"
    if strict:
        args = args[1:]
    if not args or args[0] not in FILE_COMMANDS:
        print("BLOCKED: select a supported local command; see --help.", file=sys.stderr)
        return 2
    command, *values = args
    root = Path(__file__).resolve().parent
    forwarded = [str(root / "reversible_file.py")]
    if strict:
        forwarded.append("--strict-linux-isolation")
    forwarded.extend([command, *values])

    return subprocess.run([sys.executable, *forwarded], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
