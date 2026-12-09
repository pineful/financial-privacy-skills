#!/usr/bin/env bash
# Check official client registration/stdio handshakes only. No model, login or API keys.
set -euo pipefail
umask 077
test "$#" -eq 2
claude=$(realpath "$1")
gemini=$(realpath "$2")
repo=$(git rev-parse --show-toplevel)
python=$(command -v python3)
sandbox=$(mktemp -d)
trap 'rm -rf -- "$sandbox"' EXIT
# Gemini's project registration writes local settings. Never write them to the checkout.
git -C "$repo" archive HEAD | tar -x -C "$sandbox"
cd "$sandbox"
broker="$sandbox/scripts/local_job_broker.py"
vendor() {
  local profile="$1"
  shift
  env -i HOME="$sandbox/$profile" XDG_CONFIG_HOME="$sandbox/$profile/.config" \
    PATH="$PATH" LC_ALL=C.UTF-8 TERM=dumb CI=1 NO_COLOR=1 DISABLE_TELEMETRY=1 \
    DISABLE_AUTOUPDATER=1 GEMINI_CLI_TRUST_WORKSPACE=true timeout 35 "$@"
}
mkdir -p claude-home/.config gemini-home/.config
for profile in claude-home gemini-home; do
  vendor "$profile" "$python" scripts/reversible_file.py setup-local-keys > /dev/null
done
vendor claude-home "$claude" --version
# Claude's adapter is MCP-free. No registration or credential is used.
if grep -E '^tools: .*mcp__' .claude/agents/financial-privacy-{mask,restore}.md; then exit 1; fi
health=$(vendor claude-home "$claude" mcp list 2>&1)
if grep -F 'financial-privacy-local' <<< "$health"; then exit 1; fi
printf '%s\n' 'Claude installed; no financial-privacy MCP in its isolated profile (no model).'
vendor gemini-home "$gemini" mcp add --scope project --transport stdio financial-privacy-local "$python" "$broker" serve --include-tools=mask_job,restore_job > /dev/null
vendor gemini-home "$gemini" --version
health=$(vendor gemini-home "$gemini" mcp list 2>&1)
grep -E 'financial-privacy-local: .*Connected' <<< "$health" > /dev/null
printf '%s\n' 'Gemini: native CLI connected to local stdio broker (no model).'
skills=$(vendor gemini-home "$gemini" skills list 2>&1)
grep -F 'gemini-mask-financial-pii' <<< "$skills" > /dev/null
grep -F 'gemini-restore-financial-pii' <<< "$skills" > /dev/null
printf 'Gemini: both project skills discoverable (no model).\n'
