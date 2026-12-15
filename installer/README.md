# Firmware for split keyboards and the LilyGO T-Dongle S3

[Open the installer](https://realhen.github.io/esp32-rmk-dongle/update/) in desktop Chrome or Edge with Web Serial enabled. You can also choose **Firmware** on the dashboard. The installer comes with the release, its flashing library and the keyboard templates. It does not require a previous computer, a local build or a private file for the first migration.

## New keyboard and receiver

Receiver v1.2.0 uses one application for all 13 [profiles](../tools/dongle/keyboard_profiles/SOURCES.md). The **half images are hardware specific**. Pick the exact PCB, MCU, wiring and bootloader. For example, `lily58` means the catalog Lily58 shield with nice!nano v2 controllers. Aurora Lily58 has a separate profile. The nRF52840 application starts at `0x1000`, uses no resident SoftDevice and reserves `0x98000–0x9ffff` for settings. An incompatible board or bootloader needs a separate port.

**First provisioning for an empty, compatible receiver only.** This is an offline step using Node 22 and the [verified PlatformIO bootloader](../BUILD.md). For an existing receiver use the updater below. Do not overwrite an existing identity with a new kit. A factory or used board with unknown data needs a full backup and a reviewed migration before installation.

```sh
pio run -d bootloader
node installer/new-set.mjs lily58 bootloader/.pio/build/T-Dongle-S3/bootloader.bin /absolute/private/path/lily58-set
```

Choose a new directory outside Git. Keep the entire set private. The tool generates fresh addresses and independent side keys on your computer, checks the public image hashes and creates files only. Check `SHA256SUMS` before use. On an empty 16 MiB LilyGO, verify the board identity and flash size and use the four file offsets below with esptool. Verify each readback before starting the receiver. The full backup and [board checks](../BUILD.md) still apply. Never mass erase a board to make it eligible.

| File | Flash offset | Purpose |
|---|---|---|
| `0x0.bin` | `0x0` | Pinned ESP32-S3 bootloader |
| `0x8000.bin` | `0x8000` | Partition table |
| `0x10000.bin` | `0x10000` | Common receiver application |
| `0xe7f000.bin` | `0xe7f000` | Private identity for this pair |

Copy `lily58-left.uf2` and `lily58-right.uf2` to their corresponding UF2 boot drives one at a time. Switch both halves on and start the LilyGO normally. Without any enrolled sides it looks for the two provisioned halves for 30 seconds. Authentication is required. Hold BOOT for three seconds to retry, including if only one side enrolled. Check for **LILY58**, both links and cross-half Shift. The receiver does not auto-select arbitrary nearby keyboards.

Wait for the model name on the LilyGO, disconnect the dashboard and open Vial.rocks. Q and W unlock the layout. If you opened Vial before a half connected or changed models, reconnect Vial to reload the definition. Each profile has its own Vial ID, [physical layout and defaults](../tools/dongle/keyboard_profiles/DEFAULTS.md). The underlying matrix remains 10 × 9. Key and encoder overrides are stored by model. Macros, combos and behavior settings are shared. Earlier Cornix key overrides keep their original storage coordinates. Export before updating and do not import a layout for a different matrix without converting it.

## Choose an update path

Both buttons open the Espressif USB port picker. Neither button starts a write.

| Path | When to use it | Reads and recovery |
| --- | --- | --- |
| **Quick update** | Routine receiver updates after a confirmed two-slot boot, starting with v1.1.0 | Reads the installed app and critical regions. Keeps the confirmed app for automatic fallback. No new backup file. |
| **Full backup & update** | First upgrade from v1.0.x or PR #9, a fresh encrypted backup, manual recovery or half updates | Compares two complete flash reads. Installation requires verifying a new backup. Rechecks the entire device before writing and after verification. |

### Quick update

1. Close Vial and disconnect the dashboard. Hold BOOT while plugging in the LilyGO, then release. Leave the halves on battery.
2. Choose **Quick update**, select the Espressif USB JTAG/serial port and check the receiver MAC. An up-to-date device needs no write. If migration is required, **Switch to Full backup** reuses the connection and starts both full reads.
3. Keep an existing recovery backup. Choose **Install** and confirm. The updater rechecks the active firmware and settings, writes and reads back the inactive slot, rechecks the fallback, then writes and verifies its trial selection. It never writes the partition table, identity, Vial settings or log in this mode.
4. Reconnect normally for at least ten seconds, then check the dashboard version after a second normal restart. If an update was interrupted, allow a normal boot first, then reset again for fallback if necessary. Use **Full backup & update** for manual recovery with a compatible saved backup.

Quick update checks the bootloader, partition table, both boot records, identity, NVS and settings, and verifies the installed app against the release hash list. It skips the factory image, history and unused space. A complete backup remains useful for recovering damage outside the trial slot. Save one after the initial two-slot migration since an older single-slot backup may no longer match the layout after subsequent updates.

## First migration

**Supported source** is the standard 16 MiB LilyGO T-Dongle S3 with the known bootloader, partition table and exact PR #9 power application layout (80bde56). A different compiler, build path or source revision can produce a different image. Unknown builds, including standalone PR #11 builds, stock bridges and experimental profiles, are rejected. The browser also recognizes previously published browser app hashes. This is an experimental update path. Keep the original offline backups.

1. Use a trusted computer. Export the layout in Vial first, then close Vial and disconnect the dashboard. Keep a second keyboard available. Leave the halves on battery.
2. Unplug just the LilyGO. Hold BOOT while plugging it in, then release. Click **Full backup & update** and select the Espressif USB JTAG/serial device. Confirm the displayed MAC against your records. Keep the tab open during the two 16 MiB reads.
3. On **One-time migration**, enter a strong, unique backup password. Choose **Save backup** and then **Verify saved file**. Select the downloaded `.lgobak`. Store it and your password securely. Losing the password makes the backup unusable.
4. Click **Migrate and install** and check the target in the confirmation. Wait for verification. If interrupted, use recovery below. Never erase the whole chip.
5. Existing power-reporting halves can stay installed. Unplug for five seconds, reinsert without BOOT and open the dashboard. Check both links, Vial, cross-half Shift, BOOT page switching and log history. An older half displays a dash for its version until it runs a version-reporting build.

In Full backup mode, verify a fresh backup before choosing **Install update**. The first upgrade to v1.1 changes the partition table. Later upgrades write the inactive app slot and its boot record. The browser does not silently reset the board or grant itself USB permission.

## Trial boot and fallback

The v1.1 browser installer keeps the existing factory image at `0x10000`. The first slot upgrade requires erased space from `0x310000` through `0x911fff`. It adds two 3 MiB slots and two independent selection sectors. The updater verifies the inactive image before writing a NEW selection. Never unplug during a write. The partition table itself has one copy, so an interrupted table write still requires manual recovery.

After **Trial written and verified**, reconnect normally without BOOT. Allow at least ten seconds on a working USB data port. The bootloader marks the image pending. The receiver confirms its own mapped slot once storage is available and USB has stayed configured for three seconds. The halves can be off. Replug normally a second time to verify persistence and check the version, both links, cross-half Shift and Vial. Existing power-reporting halves need no update. The new profile-reporting halves are v1.1.0. Update the receiver before installing them.

An unconfirmed trial is abandoned on the **next reset**. If USB never appears, replug normally again. The previous confirmed slot or original factory app should start. The original app may lack history support under the new table. A program that hangs needs a reset. A fault after confirmation, a radio problem, a broken display or a half update still needs manual diagnosis. The [ESP-IDF rollback protocol](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/system/ota.html) applies to the receiver only.

## Slow or interrupted reads

Each pass shows the amount received, average speed, elapsed time, estimated time left for this pass and time since the last packet. Keep the tab in the foreground. **Waiting for USB** appears after five seconds without a complete packet. The estimate returns when packets resume. A read error leaves the last measurements visible.

If a read stops before writing, no flash changes were made during that attempt. Unplug the LilyGO, hold BOOT while plugging it back in, release BOOT and reconnect. Both reads restart from zero. After a failed write, follow the recovery steps for the selected path.

## Halves

Choose **Full backup & update** with the updated receiver connected in BOOT mode. Expand **Keyboard halves** and choose the exact keyboard. This reuses the receiver’s existing identity. Keep only one physical pair with those credentials. If changing keyboards permanently, retire the old pair or provision a separate set. Never share UF2 files.

For nice!nano v2 profiles use **Download left UF2** and **Download right UF2** and drag each to the matching boot drive. Check the controller and side yourself. The browser cannot infer a shield or side from a generic boot drive.

### Direct drive writes for Cornix LP

Only the Cornix bootloader has a supported drive and pairing check.

1. Connect **one half** over USB and double-tap its reset button.
2. Click **Flash left** or **Flash right** and select the root of the mounted **cornix** drive. Grant read and write access. Never select a folder containing backup copies.
3. The installer checks the board information, UF2 block layout, side and pairing record against this receiver. It skips an image that already matches. Confirm the side to write. The installer compares a second read and rechecks the receiver before creating a fresh UF2 file.
4. Wait for the half to eject. If the browser reports an interrupted write, the bootloader may already have restarted. Check the dashboard version before retrying. You can also double-tap reset again and repeat the drive check. A byte match reports **Verified** without writing.
5. Repeat for the other side, then replug the LilyGO without BOOT and check both firmware versions and typing.

**Drag-and-drop fallback** — If the browser cannot select or write to the removable drive, choose **Download left UF2** or **Download right UF2** and copy that file onto the matching drive. The downloads remain available even when the directory picker is unsupported. Do not bypass a side, pairing or board mismatch by copying a file manually. Treat UF2 files as private and avoid shared or cloud-synced folders.

The direct path uses the File System Access API. The bootloader can eject during a write or while the browser closes its temporary file. A completed transfer alone does not confirm installation. The browser never retries a write automatically. It has no physical USB identity for a filesystem handle and cannot distinguish a matching copy of the boot files from the drive itself. Only select the live drive.

## Recovery

Reinsert the same receiver with BOOT held. Select **Full backup & update**, enter the original password and open **Recover this receiver**. Select the prior encrypted backup. **Restore firmware** rechecks the MAC, bootloader and identity and restores the previous app if damaged, restores the boot selection and repairs the table if necessary. Undoing the first slot upgrade also clears the staged image in the formerly empty area. Use the backup from immediately before the update. It can repair an interrupted app or table write. It leaves current Vial settings, battery history and valid migrated credentials intact, including when the old firmware does not reference those partitions. It does not restore a destroyed bootloader or a lost identity after a mass erase. In those cases stop and use the original [bench recovery procedure](../BUILD.md). Do not use someone else's backup.

## Trust boundary

The page handles readable flash and keys in memory. Trust the computer, browser, extensions and site publisher before granting access. The serial permission belongs to the entire realhen.github.io origin. Revoke it when done. A restrictive content policy pins the bundled script and blocks network connections. SHA-256 checks detect corruption. They do not authenticate a replacement site or protect against a compromised publisher. The receiver does not have hardware-protected key storage.

- The ESP32-S3 ROM USB filter is 303a:1001. The chip, MAC, security settings, flash size, existing bootloader and partition map are checked before installation. No bootloader, NVS, RMK store or history writes are authorized by the installer.
- Each read requests up to 16 KiB and checks the stub’s MD5 transfer checksum before accepting the block. Release recognition still uses SHA-256. See Espressif’s [flash read protocol](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/advanced-topics/serial-protocol.html).
- Migration checks the ESP checksum and appended SHA-256, masks the exact known compiler address literals and two provisioning slots and checks the resulting image digest. A mismatched duplicate address, invalid record, nonempty destination or unknown build stops installation. The validated identity is written first to 0xe7f000, followed by the partition table at 0x8000, the inactive slot at 0x310000 or 0x610000 and the boot record at 0x910000 or 0x911000. The 512 KiB history starts at 0xe80000. Settings stay at 0xf00000.
- Backups use AES-256-GCM with a random salt and nonce, PBKDF2-SHA256 with 600,000 iterations and the MAC as authenticated data. In Full backup mode the installer decrypts and compares the selected backup to the full flash before enabling installation. It compares the device again before writing and verifies all regions afterward. Losing power during the first partition table change can require manual recovery.

## Maintainers

Use Node 22, npm, desktop Chrome and the [standard cross-build tools](../BUILD.md). Set `CHROME` outside macOS. Bump `installer/VERSION` for a new receiver release. Bump `installer/HALF_VERSION` only when releasing new Cornix firmware. With the same half version the bundler reuses the exact published templates after checking both hashes. Commit the version changes and run `bash scripts/build_browser.sh`. This builds HEAD in a temporary checkout, uses a verified bootloader, remaps compiler paths, cross-builds all three targets, validates image bounds and empty credential slots, bundles local dependencies, and tests the resulting browser page. It copies only the five public artifacts into `docs/update/`. Keep earlier hashes in `versions.json` for future updates. Review the generated changes in a PR. Never bundle a personalized build.

Run `bash tools/simulator/verify.sh --browser` for the three-device simulation. `python3 scripts/package_browser.py` packages the reviewed files as a versioned zip and checksum. Serve extracted files on localhost to use the archived installer. The package is independent of the dashboard.

Pages serves the reviewed installer from main. For a separate GitHub Release, a maintainer can run `bash scripts/release_browser.sh --publish` from the clean, merged main commit. Without the flag it only prepares and verifies the package. For automated tag publishing instead, the [tag workflow](release.yml) follows this repository's opt-in workflow convention. A maintainer with workflow-write access can install it as `.github/workflows/browser-release.yml` and push a matching `browser-v1.0.0` tag on the reviewed commit. It builds and simulates the sources before publishing the exact reviewed Pages package. Neither the installer nor a Pages deployment depends on the workflow being enabled.
