# ESP32 RMK Dongle

Connect a split Bluetooth keyboard to a computer through one USB receiver. Each half has its own encrypted link to the dongle, so either half works independently. The dongle runs RMK, combines key presses across both halves and stores your Vial layout.

**[Open the configurator](https://realhen.github.io/esp32-rmk-dongle/)** · [Update firmware](https://realhen.github.io/esp32-rmk-dongle/update/) · [Set up a keyboard](installer/README.md#new-keyboard-and-receiver) · [Explore keyboard profiles](tools/dongle/README.md) · [Edit your layout in Vial](https://vial.rocks/)

![Six receiver display themes with battery readings and the sleep countdown](design/lilygo-colorways.png)

## Choose a keyboard

The [current release](installer/README.md) uses **one receiver firmware** for the 16 MiB LilyGO T-Dongle S3. Choose the PCB and controller when generating the two half files. Each side tells the receiver its model over the encrypted link. The receiver selects the keymap, encoder bindings, display title and [Vial layout](tools/dongle/keyboard_profiles/DEFAULTS.md) for that model. No keyboard selection is needed on the dongle.

| Controller | Profiles |
|---|---|
| Cornix LP onboard nRF52840 | Cornix LP |
| nice!nano v2 with matching [shield wiring](tools/dongle/keyboard_profiles/SOURCES.md) | Lily58, Corne 42 and 36, Sofle, Iris, Kyria, Aurora Corne, Aurora Lily58, Jorne, Helix, Lotus58 and Sweep |

Check the exact matrix, diode direction, bootloader and memory map. A keyboard name alone cannot identify the electronics. Stock ZMK, Bluetooth HID and unrelated RMK halves cannot join. One receiver identity is for one pair at a time.

- **First setup** — [Generate a private set](installer/README.md#new-keyboard-and-receiver) for your keyboard. Each new set has independent credentials.
- **Existing browser receiver** — Update the receiver first. Use **Full backup & update** to migrate, recover or get personalized half files. **Quick update** is available for receiver-only upgrades after the first confirmed two-slot boot. Existing Cornix halves can keep typing. A new profile requires both matching half files.
- **Older developer builds** — The [legacy Cornix build](BUILD.md) and [pinned owner-seed experiment](tools/dongle/README.md) have separate preparation and provisioning paths. Their images are not interchangeable with the current browser build.

## Connect an existing receiver

Open the [configurator](https://realhen.github.io/esp32-rmk-dongle/) in desktop Chrome or Edge. Close Vial.rocks, select **Connect via USB**, then choose **ESP32 RMK Dongle**.

If your receiver has an earlier USB name, download the [previous offline configurator](https://github.com/realhen/esp32-rmk-dongle/blob/7b052699aa327381708cb366877dc49eab934c7f/web/esp32-rmk-dongle.html) with **Download raw file** and open it locally. Existing keyboards can keep typing. To use the new configurator, [update the receiver application](BUILD.md#security-and-recovery) with the original device credentials. Stay on the same pairing protocol.

Wait for **Live · USB**. Choose a profile, select **Save to receiver** and wait for confirmation from both radios. Wait for the keyboard name on the dongle, then disconnect the dashboard and open Vial.rocks. Reconnect Vial after changing models. The physical layout and saved key and encoder overrides follow the model. Macros and global behavior settings are shared. You can close the dashboard during normal use.

The dashboard stays blank until it receives a live USB reading. Disconnecting clears the readings and hides the controls. Earlier firmware may support monitoring or the timer alone.

## Battery and link status

The nice!nano profiles use VDDH and USB supply detection. Charging status is unavailable without a board-specific charge signal. Cornix LP reports USB power and its charge pin separately. **CHARGE** means both signals are active. **USB** means power is present with no active charge signal. It does not establish a full battery. **CHECK** means the charge pin is active without detected USB power.

The dashboard shows measured voltage, filtered voltage, sample age and the last loss of an input-ready connection per half. A timing change near a disconnect can help diagnose it, but cannot establish the cause. Percentages are estimates. The warning starts below 20% and clears at 25%. Readings expire after 95 seconds or on disconnect.

## Display and BOOT button

The connected model appears in the upper left of the status screen and in the dashboard preview. A single ready half is sufficient. With neither half connected, unknown identity or conflicting models, the title is **RMK USB**. The model remains visible during connected sleep. Earlier receivers without title reporting use a neutral dashboard preview.

On the standard receiver, **tap BOOT** to switch between Status and Battery. Every boot opens Status. A long hold still shows the pairing prompt. The experimental build uses a separate pinned revision and retains its earlier controls.

In **Receiver display**, choose Glacier, Solar, Orchid, Paper, Carbon or Classic as a starting point. Click any of the seven swatches to create a custom palette. **Status** and **Battery** switch the 160×80 preview without changing the physical page. **Save colors** writes the palette to the receiver and checks the result. The live status card follows the saved colors. **Reset** discards unsaved edits. The panel uses RGB565, so some similar colors look identical. Existing preset selections carry over.

The Battery screen plots filtered voltage for each side separately, newest at right. Each trace has its own vertical scale. One column represents a five-minute sample. Up to 100 columns cover about eight hours. The first sample is a single dot. Blank columns separate restarts and missing readings. **LOG OFF** indicates unavailable storage. See [updating the partition table](BUILD.md#updating-an-existing-standard-cornix-set).

The **Battery** preview summarizes observed active and sleeping time and net millivolt changes per half. It counts neighboring five-minute samples in the same state, excluding USB power, charging, reboots, missing records and long gaps. It starts with the preview window and can use a full export while the log is current. State changes between samples can go undetected. Percentages are voltage estimates. No full-runtime prediction is made.

For an independent voltage check, match measurements to exported sample IDs in a CSV with columns `sequence,side,meter_mv` and side `left` or `right`. Run `python3 scripts/battery_reference.py receiver-battery-history.csv references.csv`. This reports the median meter correction for each board and flags inconsistent readings. It never changes firmware. Use independent measurements across charge levels before considering a board-specific offset.

**Export history** downloads the retained samples as CSV. Keep this tab visible while exporting. The 512 KiB log holds about 90 days of continuous samples. Each row includes a sequence, power session, seconds since boot, sleep state, and both halves’ raw and filtered millivolts, estimated percentages, USB and charging flags. The receiver cannot measure time spent unplugged. Session numbers are relative to the export. Unplugging stops logging and preserves completed records. The log contains no keys or typed text, but it can reveal activity patterns. Keep it private.

For pairing, use the hold time for your build in the table above. Start the hold with the dongle already running. Holding BOOT while plugging in the LilyGO enters the bootloader.

When at least one half is ready, a ring and **MM:SS** countdown appear beside the layer. They follow the saved dashboard sleep timer even with the browser closed. The last 30 seconds use the theme’s warning color. Typing resets the countdown. Pairing prompts and **SLEEP** take priority over the timer.

When updating a standard encrypted set, keep the original private addresses and bonds and follow the [upgrade checks](BUILD.md#security-and-recovery). Switching to the experimental protocol requires a new build for all three devices.

## Bluetooth profiles

| Profile | Active interval / skips / timeout | Sleep interval / skips / timeout | Default timer |
|---|---|---|---|
| **Recommended** | 15 ms / 49 / 3 s | Same as active | 5 min |
| **Long sleep** | 15 ms / 30 / 10 s | 200 ms / 25 / 11 s | 30 min |
| **Custom** | Starts at Recommended | Optional separate timing | 5 min |

**Custom → Quick wake** drafts 15 ms / 49 / 3 s active and 50 ms / 19 / 11 s asleep. The custom timer stays unchanged. Save explicitly to apply it. Compared with 99 sleep skips, the longest quiet gap drops from five seconds to one. More frequent check-ins can increase idle drain. Neither setting guarantees a particular first-key latency.

A skip lets a quiet half miss a scheduled check-in. With Recommended, each half has an opportunity every 15 ms and can leave up to 750 ms between quiet check-ins. A pending key can use an earlier opportunity. The five-minute timer changes the screen footer to **SLEEP** and suppresses normal LED alerts. Bluetooth keeps the same schedule, avoiding a speed change on wake.

Long sleep adapts the Cornix LP v1.12 split policy. Its 200 ms sleep interval can delay a first key. The stock split uses 7.5 ms awake, but the ESP32-S3 controller rejected updates back to that interval with two links connected. This preset uses the first stock host request of 15 ms instead. Both halves still use the dongle.

Custom allows 15–30 ms awake, 15–200 ms asleep, 0–499 skips and 2–12 whole seconds of supervision timeout. Both the UI and receiver enforce the limits, including a 5.2 s maximum planned gap and a timeout strictly greater than twice the gap. Each profile remembers its own 1–60 minute timer. Saved custom timing survives switching presets. A longer timeout can delay releasing a held key after a lost connection.

## Privacy and scope

- The configurator uses WebHID to read status, battery, timing and aggregate input counts. It saves timing, sleep and palette settings. The separate Web Serial installer can read flash, migrate pairing data locally and update firmware after confirmation. GitHub Pages serves the static site.
- WebHID permission is associated with the **realhen.github.io** origin. Disconnect when finished and revoke the permission in browser settings if desired. For local use, download the repository and open [web/esp32-rmk-dongle.html](web/esp32-rmk-dongle.html) on disk. Only the offline version can check standard firmware releases. Use the matching configurator version to check older release manifests.
- Keep generated firmware, pairing data, layouts and flash backups private. Each side has separate pre-provisioned material. This design depends on a trusted build and USB host. It cannot protect keys copied from readable firmware. [Security and recovery notes](BUILD.md#security-and-recovery)

## What has been tested

On the prototype, the earlier encrypted build passed independent typing on battery, cross-half Shift, cold reconnect, both battery readings, Vial layout persistence and first-key input from sleep. The new profile build passed offline dual-link simulation, browser tests with simulated WebHID, startup checks and firmware builds. It still needs physical profile changes, cold-boot readback, wake timing and battery measurements. No battery-life or end-to-end latency figure has been measured.

## Source map

- [Receiver](firmware/receiver) and [keyboard halves](firmware/peripherals) contain the board configurations, hardware drivers and entry points.
- [Pinned patches](reference) implement split links, enrollment, security, USB recovery, timing, sleep and settings. [Build preparation](scripts/prepare.py) applies them to a verified RMK archive.
- [Three-device simulator](tools/simulator/README.md) runs the paired UF2 applications with the ESP32-S3 simulation build before flashing. It checks typing, a rejected key, a long modifier hold, sleep and wake, the display and Vial.
- [Host tests](tests) exercise the display, held keys, USB recovery, timing and storage. [Dashboard tests](web/browser_test.py) simulate both sides and WebHID.
- [Third-party notices](NOTICE.md) credit the Cornix Prospector project, RMK, LilyGO, Embassy, Trouble and the Xtensa runtime. This community project is unaffiliated with the hardware manufacturers.
