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
    (cd "$lab/standard" && node installer/quick_test.mjs && node installer/profiles_test.mjs)
    python3 rollback.py "$lab"
    python3 run.py "$lab" trial
    python3 run.py "$lab" fallback
    python3 run.py "$lab" update
fi
for scenario in typing display wrong-key hold sleep quick; do
    python3 run.py "$lab" "$scenario"
done

# Only the Nordic firmware changes. A single ESP32 ELF drives every profile.
if [[ -f "$lab/standard/.upstream/catalog.json" ]]; then
    if [[ "${ALL_KEYBOARDS:-0}" == 1 ]]; then python3 run.py "$lab" matrix; fi
    models="lily58"
    if [[ "${ALL_KEYBOARDS:-0}" == 1 ]]; then
        models=$(python3 -c 'import json,sys; print(" ".join(b["name"] for b in json.load(open(sys.argv[1])) if b["name"]!="cornix"))' "$lab/standard/.upstream/catalog.json")
    fi
    cp "$lab/receiver.elf" "$lab/original.elf"
    for model in $models; do
        (
            cd "$lab/standard"
            python3 scripts/profiles.py "$model"
            bash scripts/build_halves.sh
            node installer/simulate.mjs "$lab"
        )
        cmp "$lab/original.elf" "$lab/receiver.elf"
        python3 run.py "$lab" typing
        if [[ "${ALL_KEYBOARDS:-0}" == 1 ]]; then python3 run.py "$lab" matrix; fi
        if [[ "$model" == lily58 ]]; then
            python3 run.py "$lab" layers
            python3 run.py "$lab" persist
            python3 run.py "$lab" sleep
        fi
    done
fi
