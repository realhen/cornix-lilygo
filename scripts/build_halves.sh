#!/bin/bash
# Build only. Each artifact is board-specific. Never auto-select a UF2 volume.
set -euo pipefail
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-true}"
cd "$(dirname "$0")/.."
export PATH="$PWD/.tooling/arm-gnu/bin:$PATH"
out=dist/secure-templates/halves
mkdir -p "$out"
printf '%s\n' 'Unpersonalized offline templates. Do not flash. Use scripts/personalize_cornix.py.' > "$out/DO-NOT-FLASH.txt"
(
  cd firmware/peripherals
  # The integrated timer queue shares task storage across a link-time symbol.
  # A split graph silently allocated zero words in the executor on both targets.
  # An unqualified inverse lookup also fails if multiple versions resolve.
  timer_tree=$(cargo +nightly-2026-12-12 tree --locked -e features -i embassy-executor-timer-queue)
  grep -F 'embassy-executor-timer-queue feature "timer-item-size-6-words"' <<< "$timer_tree" >/dev/null || {
    echo "Missing six-word Embassy timer storage" >&2
    exit 1
  }
  cargo +nightly-2026-12-12 build --locked --release --bins
)
release=firmware/peripherals/target/thumbv7em-none-eabihf/release
for side in left right; do
    arm-none-eabi-objcopy -O binary "$release/cornix-$side" "$out/cornix-$side.bin"
    python3 scripts/package_uf2.py "$out/cornix-$side.bin" "$out/cornix-$side.uf2"
done
(
  cd "$out"
  shasum -a 256 cornix-{left,right}.uf2 > SHA256SUMS
  shasum -a 256 -c SHA256SUMS
)
