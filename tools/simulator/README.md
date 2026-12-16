# Three-device firmware simulation

Use the virtual receiver and both virtual halves before flashing a firmware change. No keyboard, USB device, Bluetooth adapter or owner credentials are needed. The simulator uses local sockets and dynamically translated ARM instructions.

Use `bash tools/simulator/verify.sh --browser` with Node 22 to build the public receiver, provision disposable identity bytes and run both locally generated UF2s. The simulator also checks version reports. Rebuild existing labs before running the new harness. The UART bridge now waits for a receive credit after each chunk to avoid dropping bytes while the simulated CPU is writing flash.

Browser verification exercises Cornix LP and Lily58 with an identical receiver ELF. The Lily58 check includes layers, remapping, sleep and wake. Run `ALL_KEYBOARDS=1 bash tools/simulator/verify.sh --browser` to add the other eleven typing fixtures and a full contact scan per board. Each uses the target matrix, simulated switch contacts and ADC samples, checks the USB model report, compares title pixels and validates the full Vial definition and eight keyboard reports. Physical wiring, charger behavior and RF performance still require real boards.

## Run the scenarios

Start in the repository root with the [firmware toolchain](../../BUILD.md#toolchain) installed and the espup environment sourced. Use Python 3.13 in a virtual environment. The installer knows the Espressif 1.5.0 archives for Apple Silicon and Linux x86-64 and ARM64. The reference run used Apple Silicon.

```sh
python3 -m pip install -r tools/simulator/requirements.txt platformio 'esptool>=5,<6'
bash tools/simulator/verify.sh
```

The command snapshots the current contents of Git-tracked files, including edits. Add new firmware files to Git before running it. It builds the PlatformIO bootloader, a simulation receiver and both half images. It installs the pinned emulator in a private temporary directory, runs each scenario with fresh virtual flash and removes the directory on exit. A failed build, timeout or failed assertion exits nonzero. The idle scenarios take several minutes of wall time. The pull request workflow uses the same entry point.

| Scenario | What must happen |
| --- | --- |
| `typing` | Both halves enroll using disposable keys. Left A, left Shift with right Y and right J produce eight exact USB keyboard reports including releases. Vial v6 returns the full matching keymap definition. ADC conversion, link status and the display match the reference. |
| `matrix` | Assign a different HID usage to every switch over Vial in disposable flash. Drive each physical matrix contact and compare the ordered USB presses and releases. The contact order comes from the halves, independently of the Vial definition. |
| `persist` | In an isolated Lily58 lab change A to B and disable one encoder direction. Save emulator flash, restart all three devices and verify typing and both bindings over USB. |
| `layers` | On Lily58, hold Lower, Raise and Lower with Space. Verify F7, 1, F6 and a plain A, then edit and restore a key and an encoder direction. |
| `display` | Write and verify a custom palette over simulated USB, reject invalid and stale edits, read a checksummed voltage record and tap BOOT twice. Compare the captured status and battery screens with the reviewed pixels. |
| `wrong-key` | A one-bit error introduced in the right controller's long-term key reply causes a MIC failure before GATT setup. The left half still synchronizes. |
| `hold` | Left Shift stays down across a one-minute idle timer. After 62 emulated seconds the receiver must still be active. Right Y must include Shift. The release sequence must match. |
| `sleep` | Both links change from 15 ms / 49 skips / 3 s timeout to 50 ms / 99 skips / 11 s timeout after one quiet minute. Right J wakes the keyboard, left A follows, and both virtual controllers confirm 15 ms again. All 12 reports must arrive. |
| `quick` | Same wake input with 19 idle skips. Require both links back at 15 ms, matching flags, first letter and releases. |
| `update` | Browser build only. Use the installer’s Quick update on a disposable confirmed OTA0 image. Require a verified OTA1 boot, both links, Vial and all eight USB reports. |
| `trial` | Browser build only. Run from OTA0, enumerate USB, type and verify that the saved selection becomes VALID. |
| `fallback` | Browser build only. Reset a pending OTA1 with the factory image disabled in a disposable copy. Require ABORTED, a working OTA0, Vial and typing. |

Browser mode also cuts two simulated trial boots short to check the actual bootloader transitions from NEW to PENDING_VERIFY to ABORTED. The USB writer host test injects repeated suspend/resume, stalled endpoints and resets. Physical host power management still needs a bench test.

## Rerun one scenario or inspect a failure

Choose a **new directory outside Git**. This path keeps the build, disposable keys, logs and decoded display captures private. Never flash or upload these images. Rebuild in a new directory after changing firmware. The runner reuses the selected snapshot.

```sh
LAB="$(mktemp -d)/lab"
python3 tools/simulator/build.py "$LAB"
python3 tools/simulator/install.py "$LAB"
python3 tools/simulator/run.py "$LAB" typing
python3 tools/simulator/run.py "$LAB" display
python3 tools/simulator/run.py "$LAB" wrong-key
python3 tools/simulator/run.py "$LAB" hold
python3 tools/simulator/run.py "$LAB" sleep
```

For a cached build, pass `--archive /path/to/rmk.tar.gz --boot /path/to/bootloader.bin` to the builder or wrapper. These inputs go through the ordinary firmware digest checks. The installer accepts `--binary` and `--tools` for the corresponding Espressif release and source tarballs. Set `CARGO_NET_OFFLINE=true` only with populated caches.

Under `$LAB/runs`, inspect the matching log and scenario directory. `arm.json` records each half's GPIO, ADC, authentication and ATT counts. `keys.json` holds the received HID bytes. USB readbacks include `status.json`, `held.json`, `asleep.json` and `awake.json` as applicable. Compare `panel.png`, `palette.png`, `battery.png` and `sleep.png` before accepting any intentional change to the reference pixel hashes. The changing countdown region is excluded. A successful run writes `result.txt`.

## Automatic PR checks

The [simulator workflow](../../.github/workflows/simulator.yml) runs the browser build and checks both wake profiles.

The job runs on pull requests and manual dispatches with read-only contents access and no persisted checkout credentials. It installs tools on a disposable Ubuntu runner, calls the same local verification script and uploads no firmware, logs or identities. Check the first hosted run before making it a required check.

## Extend the test

- [Matrix scenarios](nordic/scenario.py) close physical row and column contacts using the pin mapping in the snapshot. Change the input sequence here. Keep the expected [HID bytes and assertions](run.py) independent. Update the [USB host](usbhost.py) report milestones for a different sequence length.
- [ARM execution](nordic/chip.py) validates each UF2 against its release manifest, template and ELF load segments, then starts the packaged application at its reset vector. Matching symbols identify radio hooks and interrupt handlers. Recheck the unique WFE instruction pattern when changing compilers or the executor.
- [Virtual controllers](nordic/controller.py) route HCI and ATT to Bumble. The ARM firmware provides the GATT server, key replies, scanning, debouncing and split events. Unsupported intercepted calls fail. The listed initialization calls, clocks, flash, GPIO, ADC and interrupt delivery are models.
- [Receiver adapters](build.py) patch disposable copies of esp-radio and the USB OTG driver only. UART1 carries HCI traffic. The USB driver explicitly rearms OUT endpoints. [The harness](harness.py) boots the ESP32-S3 ROM and runs the receiver, virtual enrollment button, USB host and [LCD decoder](panel.py).

## Coverage limits

The nRF bootloaders, Nordic controller libraries, ESP radio, physical USB bus, browser, real interrupt timing, RF interference and power use are outside the model. The simulator checks key agreement and rejection at the virtual controller boundary. It cannot establish over-the-air encryption or hardware latency. Keep the [hardware checks](../../BUILD.md) for release candidates. Experimental universal and Lily58 builds need their own profiles before using this runner.
