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
for scenario in typing display wrong-key hold sleep; do
    python3 run.py "$lab" "$scenario"
done
