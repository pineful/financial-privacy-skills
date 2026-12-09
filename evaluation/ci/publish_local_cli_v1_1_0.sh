#!/usr/bin/env bash
# One-time publisher, invoked only by the scoped post-merge GitHub Actions job.
set -euo pipefail

repo='pineful/financial-privacy-skills'
tag='v1.1.0'
ref="repos/$repo/git/ref/tags/$tag"
test "${GITHUB_EVENT_NAME:-}" = push
test "${GITHUB_REPOSITORY:-}" = "$repo"
test "${GITHUB_REF:-}" = refs/heads/main
[[ "${GITHUB_SHA:-}" =~ ^[a-f0-9]{40}$ ]]
test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
test "$(git rev-parse HEAD^)" = 15f78664758773d97d25c81fb2b3d76f597e74a4
test "$(gh api "repos/$repo/git/ref/heads/main" --jq .object.sha)" = "$GITHUB_SHA"

if ! gh api "$ref" --silent; then
  gh api --method POST "repos/$repo/git/refs" -f "ref=refs/tags/$tag" -f "sha=$GITHUB_SHA" --silent
fi
test "$(gh api "$ref" --jq '[.object.type, .object.sha] | join(":")')" = "commit:$GITHUB_SHA"

if ! gh release view "$tag" --repo "$repo" --json tagName --jq .tagName >/dev/null; then
  gh release create "$tag" --repo "$repo" --verify-tag --latest \
    --title 'v1.1.0 · Verified local CLI / 검증된 로컬 CLI' \
    --notes-file docs/releases/v1.1.0.md
fi
test "$(gh release view "$tag" --repo "$repo" --json tagName,isDraft,isPrerelease --jq '[.tagName,.isDraft,.isPrerelease] | map(tostring) | join(":")')" = "$tag:false:false"
