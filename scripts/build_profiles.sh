#!/usr/bin/env bash
# Build each pair from the same prepared release. Leave the compatibility
# artifacts in their original locations for the existing recovery checks.
set -euo pipefail
cd "$(dirname "$0")/.."
out=dist/secure-templates
models=$(python3 -c 'import json; print(" ".join(x["name"] for x in json.load(open(".upstream/catalog.json")) if x["name"] != "cornix"))')
for model in $models cornix; do
  python3 scripts/profiles.py "$model"
  bash scripts/build_halves.sh
  mkdir -p "$out/profiles/$model"
  for side in left right; do
    cp "$out/halves/cornix-$side.bin" "$out/profiles/$model/$side.bin"
  done
done
