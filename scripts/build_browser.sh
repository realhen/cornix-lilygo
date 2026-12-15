#!/usr/bin/env bash
# Build in an isolated snapshot. Only the browser bundle and public metadata leave it.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root=$PWD
build=$(mktemp -d "${TMPDIR:-/tmp}/lilygo-build.XXXXXXXX")
trap 'rm -rf -- "$build"' EXIT
git archive HEAD | tar -x -C "$build"
cd "$build"
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-false}"
python3 scripts/prepare_browser.py "$@"
if [[ -n "${BROWSER_BOOTLOADER:-}" ]]; then
  mkdir -p bootloader/.pio/build/T-Dongle-S3
  cp "$BROWSER_BOOTLOADER" bootloader/.pio/build/T-Dongle-S3/bootloader.bin
else
  pio run -d bootloader
fi
cargo +stable test --locked
bash scripts/browser_targets.sh
npm ci --prefix installer --ignore-scripts --no-audit --no-fund
node installer/build.mjs
node installer/serial_test.mjs
node installer/drive_test.mjs
node installer/test.mjs
node installer/quick_test.mjs
node installer/profiles_test.mjs
node installer/browser_test.mjs
python3 scripts/pages.py --check
python3 web/browser_test.py --pages
mkdir -p "$root/docs/update"
cp docs/update/{index.html,installer.js,LICENSES.txt,manifest.json,versions.json} "$root/docs/update/"
echo 'Review and commit docs/update with the version bump before publishing.'
