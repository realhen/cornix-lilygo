#!/bin/bash
# Build only. Keep the merged images away from live flash. Their gaps include NVS.
set -euo pipefail
export CARGO_NET_OFFLINE="${CARGO_NET_OFFLINE:-true}"
cd "$(dirname "$0")/.."
if [[ -f .tooling/export.sh ]]; then source .tooling/export.sh; fi
boot=bootloader/.pio/build/T-Dongle-S3/bootloader.bin
espflash_bin="${ESPFLASH:-espflash}"
toolchain="${ESP_TOOLCHAIN:-esp}"
out=dist/secure-templates/receiver
mkdir -p "$out"
printf '%s\n' 'Unpersonalized offline templates. Do not flash. Use scripts/personalize_cornix.py.' > "$out/DO-NOT-FLASH.txt"
echo "2a71d69b471e20c2bac7fb469f3c6a807b3ebee780e348e5889db0da849ca363  $boot" | shasum -a 256 -c -
(
  cd firmware/receiver
  # The integrated timer queue shares task storage across a link-time symbol.
  # A split graph silently allocated zero words in the executor on both targets.
  # An unqualified inverse lookup also fails if multiple versions resolve.
  timer_tree=$(cargo "+$toolchain" tree --locked -e features -i embassy-executor-timer-queue)
  grep -F 'embassy-executor-timer-queue feature "timer-item-size-6-words"' <<< "$timer_tree" >/dev/null || {
    echo "Missing six-word Embassy timer storage" >&2
    exit 1
  }
  cargo "+$toolchain" build --locked --release --bin entry_probe --bin usb_probe
  cargo "+$toolchain" build --locked --release --bin esp32-rmk-dongle
)
release=firmware/receiver/target/xtensa-esp32s3-none-elf/release
python3 scripts/check_startup.py "$release/entry_probe"
for name in usb_probe esp32-rmk-dongle; do
  table=firmware/receiver/partitions.csv
  merged="$out/$name.inspect.bin"
  "$espflash_bin" save-image -S --chip esp32s3 --merge --skip-padding -f 80mhz -s 16mb -m dio \
    --bootloader "$boot" --partition-table-offset 0x8000 --partition-table "$table" \
    "$release/$name" "$merged"
  python3 scripts/check_startup.py "$release/$name" --merged "$merged"
  if [[ $name == esp32-rmk-dongle ]]; then python3 scripts/check_esp_image.py "$merged"; fi
  python3 - "$merged" "$boot" "$out/$name" <<'PY'
from pathlib import Path
import sys

merged, control, prefix = map(Path, sys.argv[1:])
blob = merged.read_bytes()
loader = control.read_bytes()
table = blob[0x8000:0x8c00]
# Templates have empty bond slots and cannot enroll. An app that crosses
# the old recovery prefix needs additional backup coverage before live use.
limit = 0x310000
if blob[:len(loader)] != loader or len(blob) > limit:
    raise SystemExit('unexpected bootloader or image outside partition')
if prefix.name == 'esp32-rmk-dongle':
    app = blob[0x10000:]
    if app[80:112].rstrip(b'\0') != b'esp32-rmk-dongle' or b'ESP32 RMK Dongle' not in app:
        raise SystemExit('Wrong application or USB product. Re-prepare using your saved addresses in a fresh checkout.')
    prefix.with_suffix('.boot.bin').write_bytes(loader)
prefix.with_suffix('.table.bin').write_bytes(table)
prefix.with_suffix('.app.bin').write_bytes(blob[0x10000:])
PY
done
# An upgraded checkout may still have older images in this directory.
(cd "$out" && shasum -a 256 esp32-rmk-dongle.{app,boot,inspect,table}.bin usb_probe.{app,inspect,table}.bin > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
