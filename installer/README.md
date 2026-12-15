# Browser updates for the standard Cornix LP receiver

[Open the installer](https://realhen.github.io/esp32-rmk-dongle/update/) in desktop Chrome or Edge with Web Serial enabled. You can also choose **Firmware** on the dashboard. The installer comes with the release, its flashing library and both half templates. It does not require a previous computer, a local build or a private file for the first migration.

## First migration

**Supported source** is the standard 16 MiB LilyGO T-Dongle S3 with the known bootloader, partition table and exact PR #9 power application layout (80bde56). A different compiler, build path or source revision can produce a different image. Unknown builds, including standalone PR #11 builds, stock bridges and experimental profiles, are rejected. The browser also recognizes previously published browser app hashes. This is an experimental update path. Keep the original offline backups.

1. Use a trusted computer. Export the layout in Vial first, then close Vial and disconnect the dashboard. Keep a second keyboard available. Leave the halves on battery.
2. Unplug just the LilyGO. Hold BOOT while plugging it in, then release. Click **Connect receiver** and select the Espressif USB JTAG/serial device. Confirm the displayed MAC against your records. Keep the tab open during the two 16 MiB reads.
3. On **One-time migration**, enter a strong, unique backup password. Choose **Save backup** and then **Verify saved file**. Select the downloaded `.lgobak`. Store it and your password securely. Losing the password makes the backup unusable.
4. Click **Migrate and install** and check the target in the confirmation. Wait for verification. If interrupted, use recovery below. Never erase the whole chip.
5. Existing power-reporting halves can stay installed. Unplug for five seconds, reinsert without BOOT and open the dashboard. Check both links, Vial, cross-half Shift, BOOT page switching and log history. An older half displays a dash for its version until it runs a version-reporting build.

Later visits identify the installed app by SHA-256. When an update is available, verify a fresh backup, then choose **Install update**. Only the app is replaced. The browser does not silently reset the board or grant itself USB permission.

Receiver v1.0.1 changes the USB manufacturer to `realhen`. The product stays `ESP32 RMK Dongle`. If both Cornix halves already run v1.0.0, leave them on battery throughout the update. After a normal replug, check the dashboard for receiver v1.0.1 and both halves v1.0.0.

## Slow or interrupted reads

Each pass shows the amount received, average speed, elapsed time, estimated time left for this pass and time since the last packet. Keep the tab in the foreground. **Waiting for USB** appears after five seconds without a complete packet. The estimate returns when packets resume. A read error leaves the last measurements visible.

If a read stops before writing, no flash changes were made during that attempt. Unplug the LilyGO, hold BOOT while plugging it back in, release BOOT and reconnect. Both reads restart from zero. If a write or its verification fails, keep the saved backup and follow **Recovery** below.

## Halves

Updating the halves is optional. Keep the current LilyGO connected to the installer in BOOT mode and expand **Update Cornix halves**. Use standard Cornix LP nRF52840 halves with the expected 0x1000 application start and a verified backup. Keep your earlier UF2s for rollback. The encrypted receiver backup covers the LilyGO only.

1. Connect **one half** over USB and double-tap its reset button.
2. Click **Flash left** or **Flash right** and select the root of the mounted **cornix** drive. Grant read and write access. Never select a folder containing backup copies.
3. The installer checks the board information, UF2 block layout, side and pairing record against this receiver. It skips an image that already matches. Confirm the side to write. The installer compares a second read and rechecks the receiver before creating a fresh UF2 file.
4. Wait for the half to eject. If the browser reports an interrupted write, the bootloader may already have restarted. Check the dashboard version before retrying. You can also double-tap reset again and repeat the drive check. A byte match reports **Verified** without writing.
5. Repeat for the other side, then replug the LilyGO without BOOT and check both firmware versions and typing.

**Drag-and-drop fallback** — If the browser cannot select or write to the removable drive, choose **Download left UF2** or **Download right UF2** and copy that file onto the matching drive. The downloads remain available even when the directory picker is unsupported. Do not bypass a side, pairing or board mismatch by copying a file manually. Treat UF2 files as private and avoid shared or cloud-synced folders.

The direct path uses the File System Access API. The bootloader can eject during a write or while the browser closes its temporary file. A completed transfer alone does not confirm installation. The browser never retries a write automatically. It has no physical USB identity for a filesystem handle and cannot distinguish a matching copy of the boot files from the drive itself. Only select the live drive.

## Recovery

Reinsert the same receiver with BOOT held. Reconnect, enter the original password and open **Recover this receiver**. Select the prior encrypted backup. **Restore firmware** rechecks the MAC, bootloader and identity and writes only the previous app and necessary partition metadata. It can repair an interrupted app or table write. It leaves current Vial settings, battery history and valid migrated credentials intact, including when the old firmware does not reference those partitions. It does not restore a destroyed bootloader or a lost identity after a mass erase. In those cases stop and use the original [bench recovery procedure](../BUILD.md). Do not use someone else's backup.

## Trust boundary

The page handles readable flash and keys in memory. Trust the computer, browser, extensions and site publisher before granting access. The serial permission belongs to the entire realhen.github.io origin. Revoke it when done. A restrictive content policy pins the bundled script and blocks network connections. SHA-256 checks detect corruption. They do not authenticate a replacement site or protect against a compromised publisher. The receiver does not have hardware-protected key storage.

- The ESP32-S3 ROM USB filter is 303a:1001. The chip, MAC, security settings, flash size, existing bootloader and partition map are checked before installation. No bootloader, NVS, RMK store or history writes are authorized by the installer.
- Each read requests up to 16 KiB and checks the stub’s MD5 transfer checksum before accepting the block. Release recognition still uses SHA-256. See Espressif’s [flash read protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/advanced-topics/serial-protocol.html).
- Migration checks the ESP checksum and appended SHA-256, masks the exact known compiler address literals and two provisioning slots and checks the resulting image digest. A mismatched duplicate address, invalid record, nonempty destination or unknown build stops installation. The validated identity is written first to 0xe7f000, followed by the partition table at 0x8000 and app at 0x10000. The 512 KiB history starts at 0xe80000. Settings stay at 0xf00000.
- Backups use AES-256-GCM with a random salt and nonce, PBKDF2-SHA256 with 600,000 iterations and the MAC as authenticated data. The installer decrypts and compares the selected backup to the full flash before enabling installation. It compares the device again before writing and verifies all regions afterward. This is a single-slot installation. Losing power can require manual recovery.

## Maintainers

Use Node 22, npm, desktop Chrome and the [standard cross-build tools](../BUILD.md). Set `CHROME` outside macOS. Bump `installer/VERSION` for a new receiver release. Bump `installer/HALF_VERSION` only when releasing new Cornix firmware. With the same half version the bundler reuses the exact published templates after checking both hashes. Commit the version changes and run `bash scripts/build_browser.sh`. This builds HEAD in a temporary checkout, uses a verified bootloader, remaps compiler paths, cross-builds all three targets, validates image bounds and empty credential slots, bundles local dependencies, and tests the resulting browser page. It copies only the five public artifacts into `docs/update/`. Keep earlier hashes in `versions.json` for future updates. Review the generated changes in a PR. Never bundle a personalized build.

Run `bash tools/simulator/verify.sh --browser` for the three-device simulation. `python3 scripts/package_browser.py` packages the reviewed files as a versioned zip and checksum. Serve extracted files on localhost to use the archived installer. The package is independent of the dashboard.

Pages serves the reviewed installer from main. For a separate GitHub Release, a maintainer can run `bash scripts/release_browser.sh --publish` from the clean, merged main commit. Without the flag it only prepares and verifies the package. For automated tag publishing instead, the [tag workflow](release.yml) follows this repository's opt-in workflow convention. A maintainer with workflow-write access can install it as `.github/workflows/browser-release.yml` and push a matching `browser-v1.0.0` tag on the reviewed commit. It builds and simulates the sources before publishing the exact reviewed Pages package. Neither the installer nor a Pages deployment depends on the workflow being enabled.
