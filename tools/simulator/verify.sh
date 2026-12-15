#!/usr/bin/env bash
# Use a new directory and fresh bonds for every source snapshot.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
scratch=$(mktemp -d "${TMPDIR:-/tmp}/rmk-sim.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
lab="$scratch/lab"
python3 build.py "$lab" "$@"
python3 install.py "$lab"
(
    cd "$lab/standard"
    cargo +stable test --locked
    cargo +stable test --locked --manifest-path tests/usb_writer/Cargo.toml
    cargo +stable run --locked --manifest-path tests/sleep_wake/Cargo.toml
    tests/sleep_wake/target/debug/sleep-wake --two-speed
    node web/check_timer.mjs tests/sleep_wake/target/debug/sleep-wake
    python3 -m unittest discover -s tests -p '*_test.py'
)
if [[ -f "$lab/standard/.upstream/rmk/rmk/src/web_identity.rs" ]]; then
    (cd "$lab/standard" && node installer/quick_test.mjs)
    python3 rollback.py "$lab"
    python3 run.py "$lab" trial
    python3 run.py "$lab" fallback
    python3 run.py "$lab" update
fi
for scenario in typing display wrong-key hold sleep quick; do
    python3 run.py "$lab" "$scenario"
done
