#!/usr/bin/env bash
# Maintainer entry point for a repository without the optional tag workflow.
# Default to packaging. Publishing is explicit and restricted to reviewed main.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(cat installer/VERSION)
tag="browser-v$version"
python3 scripts/package_browser.py
base="dist/browser/lilygo-updater-v$version"
(cd dist/browser && shasum -a 256 -c "lilygo-updater-v$version.sha256")
if [[ $# == 0 ]]; then exit 0; fi
if [[ $# != 1 || $1 != --publish ]]; then
  echo "Usage: bash scripts/release_browser.sh [--publish]" >&2
  exit 2
fi
git diff --quiet HEAD -- docs/update installer scripts || { echo 'Uncommitted release changes' >&2; exit 1; }
commit=$(git rev-parse HEAD)
repo=realhen/esp32-rmk-dongle
[[ $(gh api "repos/$repo/commits/main" --jq .sha) == "$commit" ]] || {
  echo 'Publish only the reviewed main commit' >&2
  exit 1
}
gh release create "$tag" --repo "$repo" --target "$commit" --generate-notes "$base.zip" "$base.sha256"
