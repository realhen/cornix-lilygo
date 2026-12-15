#!/bin/bash
# Rebuild blank firmware and test it locally. No physical keyboard required.
set -euo pipefail
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-true}"
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
host="$PWD/target/secure-host"
cargo +stable test --locked --target-dir "$host"
cargo +stable test --locked --target-dir "$host" --manifest-path tests/usb_writer/Cargo.toml
cargo +stable run --locked --target-dir "$host" --manifest-path tests/sleep_wake/Cargo.toml
"$host/debug/sleep-wake" --two-speed
node web/check_timer.mjs "$host/debug/sleep-wake"
python3 -m unittest discover -s tests -p '*_test.py'
python3 scripts/test_cornix_bonds.py
bash scripts/build_lilygo.sh
bash scripts/build_halves.sh
python3 scripts/personalize_cornix.py --self-test
node web/check_release.mjs
python3 scripts/pages.py --check
node web/check_pages.mjs
python3 web/browser_test.py
python3 web/browser_test.py --pages
echo 'Build and simulated checks passed. Templates have no usable keys. No hardware was tested.'
