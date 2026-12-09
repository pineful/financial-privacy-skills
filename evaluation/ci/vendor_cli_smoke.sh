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
vendor claude-home "$claude" mcp add --scope local --transport stdio financial-privacy-local -- "$python" "$broker" serve > /dev/null
vendor gemini-home "$gemini" mcp add --scope project --transport stdio financial-privacy-local "$python" "$broker" serve --include-tools=mask_job,restore_job > /dev/null
for client in claude gemini; do
  if [ "$client" = claude ]; then binary="$claude"; else binary="$gemini"; fi
  vendor "$client-home" "$binary" --version
  health=$(vendor "$client-home" "$binary" mcp list 2>&1)
  grep -E 'financial-privacy-local: .*Connected' <<< "$health" > /dev/null
  printf '%s: native CLI connected to local stdio broker (no model).\n' "$client"
done
skills=$(vendor gemini-home "$gemini" skills list 2>&1)
grep -F 'gemini-mask-financial-pii' <<< "$skills" > /dev/null
grep -F 'gemini-restore-financial-pii' <<< "$skills" > /dev/null
printf 'Gemini: both project skills discoverable (no model).\n'
