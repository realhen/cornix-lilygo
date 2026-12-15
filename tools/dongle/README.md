# ESP32 RMK Dongle · Automatic connection prototype

Build the LilyGO T-Dongle S3 receiver once. Later, select a supported PCB and build just the two nRF52840 halves against an unused private slot. The receiver doesn't need the model name to understand key events. It sees the same logical positions from every compatible build.

**This is an offline prototype.** No USB operation is part of the tools. No hardware trial has been performed with these changes. The existing Cornix firmware and its saved Vial layout use a different contract. Keep the working firmware and backups intact.

## How it works

1. The owner creates a local secret once. The builder derives one receiver address, six static peer addresses and one independent Bluetooth long-term key per half. It uses HMAC-SHA-256 with separate labels for addresses, epochs and keys. Addresses are public identifiers. The seed stays on the build computer.
2. The receiver image carries three pairs of preauthorized addresses and keys. A half gets only its own key. A blank or incomplete receiver template fails closed. Keep personalized firmware, backups and the owner directory private. Anyone with the receiver image can extract all six keys.
3. While disconnected, the receiver cycles between pairs, scanning for up to two seconds per pair plus a 250 ms retry delay. Discovery can take several seconds. A candidate reserves its slot until cleanup. The original encrypted-link proof must succeed before service discovery and key input. No open Bluetooth pairing, public shared key or approval by device name is used.
4. Either half works alone. While either side is connected, the receiver searches only for the other side of the same pair. Turn off **both** halves of the current keyboard before switching. Leave the desired keyboard powered on. With more than one keyboard available at startup, scan order can decide which connects.
5. Each half translates its physical switch coordinates into a shared 5 × 9 grid per side. RMK on the receiver applies one Vial layout, including layers, modifiers and two optional encoder positions. The screen uses RMK USB. The USB product name remains Cornix Receiver for continuity with the existing dashboard.

## Build on the configured Mac

Run from the extracted package root. Use an absolute, private owner path outside Git. Each output directory must be new. The local wrapper uses the existing pinned source clone, toolchains and verified bootloader. Set RMK_DONGLE_SOURCE and CORNIX_BUILD_TOOLS if you move them. See [source references](keyboard_profiles/SOURCES.md) for the base revision and pin data. On another machine, obtain the pinned clone and complete its toolchain and bootloader preparation first. The build scripts expect the existing offline dependency cache.

```sh
owner="$HOME/esp32-rmk-owner"
bash universal/local.sh init --owner "$owner"
bash universal/local.sh receiver --owner "$owner" --out "$HOME/rmk-usb-rx"
bash universal/local.sh halves --owner "$owner" --slot 1 --model cornix --out "$HOME/rmk-usb-cornix"

# Later, only these two halves need a new build.
bash universal/local.sh halves --owner "$owner" --slot 2 --model corne --out "$HOME/rmk-usb-corne"
```

The private-release folder contains either a receiver application or two UF2s and a manifest. Keep the entire owner directory backed up, including slot assignments. Rebuilding the same slot and model reproduces its identities. Assign a separate slot to each physical keyboard, even if both use the same model. Copying a slot to another board creates indistinguishable credentials. Slot reassignment to another model is blocked. Replacing a compromised credential or increasing capacity currently requires rebuilding the receiver. A new owner directory changes every key.

## Coverage and limitations

- Cornix LP uses its original hardware definition. The 12 additional profile names are corne, corne-5, lily58, sofle, iris, kyria, aurora-corne, aurora-lily58, jorne, helix, lotus58 and sweep. They assume the specific nice!nano v2 wiring in the profile catalog. The receiver hardware target is still LilyGO T-Dongle S3.
- Verify the exact PCB revision, matrix, diode direction, battery wiring, bootloader, SoftDevice and memory regions before a hardware trial. The current nRF output assumes an app at 0x1000 and settings at 0x98000–0x9ffff. A matching chip or UF2 drive name alone does not establish compatibility. A different bootloader may need a different linker script and packer.
- The shared Vial grid has 90 positions, including unused keys. Its unlock positions are Q and W. The default layers cover QWERTY, navigation, function keys, media and symbols. Some layers are only available after assigning a selector in Vial. Remapping a common position affects every keyboard that uses it. The physical stagger, existing Cornix layers and per-keyboard layouts are not reproduced automatically.
- Save a Vial export and recovery images before any migration. The shared layout changes the storage schema and may reset the old layout and settings. The first migration requires compatible firmware on the dongle and the current halves. Stock RMK, ZMK and earlier Cornix firmware cannot automatically join.
- Future PCB profiles can reuse this receiver if their builders map every switch to the same logical coordinates, respect the same encoder IDs and support the same encrypted split protocol. To add a profile, extend the hardware definitions and test the generated mapping. Preserve existing positions and key derivation. A protocol revision requires a coordinated migration.

## Reproduce the offline checks

```sh
python3 -B universal/check.py --source /absolute/path/to/cornix-lilygo

# With the example private builds above
python3 -B universal/check.py --source /absolute/path/to/cornix-lilygo \
  --owner "$owner" --receiver "$HOME/rmk-usb-rx" \
  --pairs "$HOME/rmk-usb-cornix" "$HOME/rmk-usb-corne"
```

The checker runs Rust code for slot selection, generated switch mappings and disconnect cleanup. The optional build check verifies the receiver checksum, static peer table, manifests, identity files, key separation and UF2 payloads. It never opens the live keyboard.

## Results from this prototype

All 15 Rust tests passed, covering 13 profiles and two slot-selection tests. The checks covered 654 physical switch positions. The separate held-key harness verified duplicate handling and disconnect releases. Owner restoration, corrupt owner records, owner separation and conflicting slot registrations were checked.

One T-Dongle S3 application passed cross-compilation, startup, partition and image-integrity checks. Six nRF52840 images for Cornix LP, Corne and Lily58 matched their assigned records in that same application. The existing ESP linker emitted a warning about a load segment with read, write and execute permissions. These are offline results. No live pairing, USB enumeration, Vial editing, wake timing, battery usage or keyboard switching has been tested on this build.

For a future bench trial, verify both sides separately and together, rejection of an unrelated owner, held-key release on loss, switching after both sides power off, encrypted reconnect after a cold boot, Vial readback and first-key wake. Measure discovery time with all three slots in use.
