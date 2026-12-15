# Build ESP32 RMK Dongle for Cornix LP

For an existing standard PR #9 power receiver, see the [browser migration and recovery guide](installer/README.md) before building. Do not mix browser and offline application images.

This guide covers the standard Cornix LP firmware. For other board profiles and the five-second pairing reset, use the [experimental build guide](tools/dongle/README.md).

This is an experimental firmware port. You need a spare input device, the standard LilyGO T-Dongle S3 (ESP32-S3, 16 MiB flash), and both compatible Cornix LP nRF52840 halves. Stock direct mode and the generic BLE passthrough bridge do not implement this protocol. Check the [board wiring](reference/lilygo-s3-board.toml), [half pin definitions](firmware/peripherals/keyboard.toml) and [memory map](firmware/peripherals/memory.x) first.

For development, run the [three-device simulator](tools/simulator/README.md) with disposable identities before connecting hardware.

## Before changing hardware

- Export the current layout from [Vial.rocks](https://vial.rocks/). Retain the original firmware and a tested restore procedure for each side. Record which side owns each file. Inspect the bootloader information on each UF2 drive separately. This project expects an application beginning at `0x1000` and reserves settings at `0x98000`. Do not proceed on a different bootloader or memory layout. Stock recovery can require a different bootloader or SoftDevice. A raw CURRENT.UF2 readback is not automatically safe to flash.
- Back up the entire LilyGO before changing its partition table. Disconnect other serial devices. Hold BOOT while inserting it, release, identify the port by USB identity and confirm the chip, MAC and flash size using [esptool 5](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/esptool/basic-commands.html). Record the values privately and recheck before each write. These examples use shell variables you set to your own device port and a new absolute directory outside any repository.

```sh
umask 077
: "${PORT:?Set PORT to the verified LilyGO serial port}"
: "${PRIVATE:?Set PRIVATE to a new absolute directory outside any repository}"
mkdir -m 700 "$PRIVATE"
esptool --chip esp32s3 --port "$PORT" read-mac
esptool --chip esp32s3 --port "$PORT" flash-id
esptool --chip esp32s3 --port "$PORT" read-flash 0 0x1000000 "$PRIVATE/original-a.bin"
esptool --chip esp32s3 --port "$PORT" read-flash 0 0x1000000 "$PRIVATE/original-b.bin"
cmp "$PRIVATE/original-a.bin" "$PRIVATE/original-b.bin"
shasum -a 256 "$PRIVATE"/original-*.bin
```

Re-enter ROM mode as needed between commands. Stop if the two 16 MiB reads differ, flash encryption or secure boot is enabled, or you cannot recover the board. No build or verification script flashes a device.

## Toolchain

The reference build uses macOS, a Bash shell, Python 3.13, Node 22, curl, patch, shasum, PlatformIO Core, Chrome, Rust stable, Arm GNU 14.3.Rel1 (`arm-none-eabi-gcc` and `arm-none-eabi-objcopy`), libclang, and [espup](https://github.com/esp-rs/espup) with Xtensa Rust 1.100.0.0 and `xtensa-esp-elf-objdump`. Use a virtual environment for the Python tools. Set `CHROME` to the Chrome executable if outside its default macOS location. The optional read-only Mac checks need hidapi.

```sh
git clone https://github.com/realhen/esp32-rmk-dongle.git
cd esp32-rmk-dongle
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install platformio 'esptool>=5,<6' hidapi
rustup toolchain install stable
rustup toolchain install nightly-2026-12-12 --target thumbv7em-none-eabihf
cargo +stable install espflash --version 4.7.0 --locked
```

Install the ESP32-S3 toolchain with espup and source its generated export script in this shell. The build uses the toolchain named `esp` by default. Override it with `ESP_TOOLCHAIN` or point `ESPFLASH` at an existing espflash executable. Keep the checked-in Cargo lockfiles. The firmware and host tools use separate manifests.

## Build and provision

Set `PRIVATE` to the backup directory created above, owned by your account with mode 0700. Keep it outside Git. For a build-only trial, create a fresh directory with those permissions. No hardware is required.

```sh
set -e
: "${PRIVATE:?Set PRIVATE to an external private directory}"
python3 scripts/prepare.py --set "$PRIVATE"
pio run -d bootloader
CARGO_NET_OFFLINE=false bash scripts/verify_secure.sh
python3 scripts/personalize_cornix.py --create --private-dir "$PRIVATE/bonds"
```

1. Preparation checks the pinned RMK archive digest and applies the [patches](reference) in lexical order. It creates a private file of three random static BLE addresses and uses it to generate the receiver configuration and the matching half identities. Keep `addresses.private` with this set. Use a fresh checkout to prepare a different set.
2. PlatformIO generates the standard board's bootloader. The packaging script checks its SHA-256 against the bench control. Never upload the minimal Arduino application.
3. Verification builds the firmware, checks startup and partition bounds, simulates two encrypted links and sleep timing, validates the browser protocol and checks template integrity. After the first successful run with dependencies fetched, use `bash scripts/verify_secure.sh` offline. The ESP linker can warn about a read/write/execute segment. Check that the reset and image verification steps finish successfully.
4. Personalization writes a new private release directory and prints its path. It includes a manifest, the receiver application and two side-specific UF2 files. Each contains private key material. Use the offline [dashboard](web/esp32-rmk-dongle.html) to check the manifest together with these three files on your machine. No files should be uploaded to GitHub.

## First installation

Confirm that your board matches the [partition table](firmware/receiver/partitions.csv) requirements. This first conversion replaces the previous bootloader, table and application. The new settings partition also uses flash near the end of the device. Never write a merged inspection image, blank template or a probe. Never mass-erase the board.

Set `RELEASE` to the exact private release directory printed above. Verify its three files against the manifest. On the standard S3 in ROM mode, after checking the MAC and backup again, the first-install mapping is:

| Offset | File |
|---|---|
| `0x0` | Verified bootloader from the receiver build |
| `0x8000` | Receiver partition table from the same build |
| `0x10000` | Personalized receiver application |

```sh
: "${PORT:?Verify the LilyGO port again}"
: "${RELEASE:?Set RELEASE to your verified private release directory}"
RX=dist/secure-templates/receiver/esp32-rmk-dongle
esptool --chip esp32s3 --port "$PORT" --after watchdog-reset write-flash \
  --flash-size keep --flash-mode keep --flash-freq keep \
  0x0 "$RX.boot.bin" 0x8000 "$RX.table.bin" \
  0x10000 "$RELEASE/esp32-rmk-dongle.app.bin"
```

Wait for write verification. Unplug for five seconds and reinsert normally. Approve the USB accessory if prompted. Confirm **USB OK** and **ESP32 RMK Dongle**. The configurator shows readings only after a successful USB connection.

Connect the right half alone by USB, double-tap reset and verify its UF2 volume against your records. Copy only the personalized **cornix-right.uf2** to that drive. Wait for it to finish and reboot. Switch the half on and unplug its cable. On the running LilyGO, hold BOOT until **PAIRING** appears, then release and tap J. Verify **LINKED** and typing on battery. Repeat with **cornix-left.uf2** on the left half. Use a separate keyboard until both are working. If a drive ejects during a copy, verify what was installed before retrying.

After both links work, test each side alone, then left Shift with right-hand letters. Cold-start all three devices. Check re-enrollment is unnecessary. Restore your compatible layout through Vial.rocks, export it again, and compare layers, macros and encoder settings. Close Vial before using the [configurator](https://realhen.github.io/esp32-rmk-dongle/). Check both timing profiles and the first character typed after idle from each side.

## Security and recovery

### Updating an existing standard Cornix set

The USB product name is **ESP32 RMK Dongle**. The VID, PID, Vial identity and settings address are unchanged. Battery history adds a partition. Back up the devices and export your Vial layout first. Use your original private addresses and bonds for all three images. If you cannot recover those credentials, keep your previous firmware.

1. Compare the existing table against the new [partition map](firmware/receiver/partitions.csv). The standard 16 MiB receiver reserves a 512 KiB battery journal at `0xe80000` through `0xefffff`. It leaves RMK settings at `0xf00000`. Before the first upgrade, verify a fresh complete backup and confirm the new region is unused. Enabling this log repurposes that space and eventually erases it. If the previous table lacks this partition and is otherwise compatible, update the verified build's table at `0x8000` and the personalized receiver app at `0x10000` together, retaining the working bootloader and settings. Never mass erase or write the merged inspection file. Check the table independently of the app manifest. Keep the original full backup for rollback.
2. With an already matching table only the app needs updating. On the older table the new app can save colors but shows **LOG OFF** and skips history writes. Cornix LP halves that already provide raw voltage and USB status require no changes. Earlier halves need their matching power-telemetry update for voltage history.
3. Verify independent typing and cross-half modifiers. Plug each half into USB separately and check its supply indicators and voltage in the configurator. The charge signal can change before the next 30-second voltage sample.

The [experimental single-keyboard build](tools/dongle/README.md) uses a separate owner directory and builder. Keep its firmware set separate.

### Pairing and recovery

On the running receiver, hold BOOT for three seconds to open a 30-second enrollment window. A short tap switches between the status and voltage screens. The receiver requires the pre-provisioned secret for each side. Matching an advertised BLE address alone cannot enroll another keyboard. These files are sensitive even after installation. There is no forward secrecy or protection against extraction from readable flash. Use a trusted USB host and never publish a personalized build, dump or bond file.

For another release of the same set, reuse the original addresses and key directory. In a fresh checkout, repeat preparation with the same `PRIVATE`, build, then omit `--create` from personalization. Check the release, previously installed app, partition table and saved settings before an upgrade. Only use app-only writes at `0x10000` when the existing bootloader, table, storage and half protocol are compatible. Changing dashboard settings does not require a firmware build.

To recover, use the verified full original backup belonging to this exact LilyGO with the original flash geometry. A short prefix does not restore storage at `0xf00000`. Use the manufacturer’s recovery procedure and the correct side-specific backups for the keyboard halves. Review the [Cornix LP firmware archive](https://jezailfunder.com/pages/cornix-lp-firmware) before switching modes.

## Development

- Run `python3 scripts/pages.py` after editing the standalone dashboard, then `python3 scripts/pages.py --check`. Pages serves only `docs/`. The production WebHID guard recognizes the canonical project URL and loopback preview. Forks should change the repository, origin and path together and regenerate the site.
- Run `python3 web/browser_test.py` and `python3 web/browser_test.py --pages` for mocked WebHID tests. Neither opens a real USB device.
- For a live read-only check on macOS, disconnect browser clients and run `python3 scripts/check_lilygo_vial.py --settings --split --require-secure --require-active`. Use `--require-idle` during sleep. Add `--power` on a compatible receiver for per-side voltage, charge signals and link losses. Use the editor to verify actual characters. Counters alone cannot prove first-key delivery.
