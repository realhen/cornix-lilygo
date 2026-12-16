#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Rust panic locations include absolute paths by default. Keep spaces inside arguments.
export CARGO_ENCODED_RUSTFLAGS="--remap-path-prefix=$HOME=/builder"$'\x1f'"--remap-path-prefix=$PWD=/source"
# Preserve the receiver's .cargo/config.toml frame-pointer setting when overriding flags.
CARGO_ENCODED_RUSTFLAGS="$CARGO_ENCODED_RUSTFLAGS"$'\x1f-Cforce-frame-pointers' bash scripts/build_lilygo.sh
bash scripts/build_profiles.sh
