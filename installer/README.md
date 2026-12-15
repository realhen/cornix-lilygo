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

## Halves

Once the receiver is current, expand **Update Cornix halves** before unplugging the receiver. Save the side-specific UF2 files locally. These downloads contain pairing secrets. Avoid shared or cloud-synced folders. Update only matching standard Cornix LP nRF52840 boards with the expected application start at 0x1000 and verified bootloader backups. Connect one half at a time, double-tap its reset, identify the mounted drive, and copy the matching UF2. Wait for ejection and check the dashboard version after reconnection. A USB copy alone does not prove installation. Keep your previous UF2s for rollback. The browser does not back up or write the halves directly.

## Recovery

Reinsert the same receiver with BOOT held. Reconnect, enter the original password and open **Recover this receiver**. Select the prior encrypted backup. **Restore firmware** rechecks the MAC, bootloader and identity and writes only the previous app and necessary partition metadata. It can repair an interrupted app or table write. It leaves current Vial settings, battery history and valid migrated credentials intact, including when the old firmware does not reference those partitions. It does not restore a destroyed bootloader or a lost identity after a mass erase. In those cases stop and use the original [bench recovery procedure](../BUILD.md). Do not use someone else's backup.

## Trust boundary

The page handles readable flash and keys in memory. Trust the computer, browser, extensions and site publisher before granting access. The serial permission belongs to the entire realhen.github.io origin. Revoke it when done. A restrictive content policy pins the bundled script and blocks network connections. SHA-256 checks detect corruption. They do not authenticate a replacement site or protect against a compromised publisher. The receiver does not have hardware-protected key storage.

- The ESP32-S3 ROM USB filter is 303a:1001. The chip, MAC, security settings, flash size, existing bootloader and partition map are checked before installation. No bootloader, NVS, RMK store or history writes are authorized by the installer.
- Migration checks the ESP checksum and appended SHA-256, masks the exact known compiler address literals and two provisioning slots and checks the resulting image digest. A mismatched duplicate address, invalid record, nonempty destination or unknown build stops installation. The validated identity is written first to 0xe7f000, followed by the partition table at 0x8000 and app at 0x10000. The 512 KiB history starts at 0xe80000. Settings stay at 0xf00000.
- Backups use AES-256-GCM with a random salt and nonce, PBKDF2-SHA256 with 600,000 iterations and the MAC as authenticated data. The installer decrypts and compares the selected backup to the full flash before enabling installation. It compares the device again before writing and verifies all regions afterward. This is a single-slot installation. Losing power can require manual recovery.

## Maintainers

Use Node 22, npm, desktop Chrome and the [standard cross-build tools](../BUILD.md). Set `CHROME` outside macOS. Commit a new semantic version in `installer/VERSION` and run `bash scripts/build_browser.sh`. This builds HEAD in a temporary checkout, uses a verified bootloader, remaps compiler paths, cross-builds all three targets, validates image bounds and empty credential slots, bundles local dependencies, and tests the resulting browser page. It copies only the five public artifacts into `docs/update/`. Keep earlier hashes in `versions.json` for future updates. Review the generated changes in a PR. Never bundle a personalized build.

Run `bash tools/simulator/verify.sh --browser` for the three-device simulation. `python3 scripts/package_browser.py` packages the reviewed files as a versioned zip and checksum. Serve extracted files on localhost to use the archived installer. The package is independent of the dashboard.

Pages serves the reviewed installer from main. For a separate GitHub Release, a maintainer can run `bash scripts/release_browser.sh --publish` from the clean, merged main commit. Without the flag it only prepares and verifies the package. For automated tag publishing instead, the [tag workflow](release.yml) follows this repository's opt-in workflow convention. A maintainer with workflow-write access can install it as `.github/workflows/browser-release.yml` and push a matching `browser-v1.0.0` tag on the reviewed commit. It builds and simulates the sources before publishing the exact reviewed Pages package. Neither the installer nor a Pages deployment depends on the workflow being enabled.
