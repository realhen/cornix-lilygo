# ESP32 RMK Dongle · one paired keyboard

This experimental build pairs a LilyGO T-Dongle S3 with one split keyboard. It remembers both sides as a single identity. There is no list of remembered keyboards or automatic takeover. The standard Cornix build remains available separately.

## Keyboard name on the display

The upper left shows the active keyboard model, such as **CORNIX LP** or **LILY58**. Either half can identify the keyboard. The title stays visible during connected sleep. With no ready half, no recognized report or conflicting model reports, the title reads **RMK USB**. The USB device name and shared Vial layout stay the same.

Each updated half includes its model ID with the cached battery status sent at connection and with subsequent battery updates. The receiver uses only authenticated split messages and chooses the corresponding label from its own catalog. A model report cannot select a keyboard, change a pairing or wake the keyboard. A disconnected side loses its label, and the next connection reports it again.

For an existing experimental set, update the **receiver first**, then build both halves from this revision with the same owner, model and unit. Earlier halves send battery reports without a model. Earlier receivers cannot interpret the new combined report. No change to the pairing record is needed for this update within protocol 2.

## How the button works

| Action | Expected behaviour |
|---|---|
| Start with no pairing record | Open a 30-second enrollment window once. |
| Turn on a compatible keyboard | The first half that proves ownership selects the pair. Its sibling can join later. |
| Sleep, switch off either side or unplug the receiver | The same keyboard remains selected, including when both halves are offline. |
| Tap BOOT while running | Cycle the six themes on this pinned experimental build. |
| Release an interrupted hold | Keep the current pairing. |
| Hold BOOT for five seconds after normal startup | Disconnect both halves, release held inputs, clear the keyboard selection and open pairing for 30 seconds. |
| Let pairing expire | Stay unpaired until another five-second hold. Rebooting does not extend the window. |

A countdown appears during a hold. Keep the receiver plugged in. Holding BOOT during power-up is the board's firmware download gesture.

The old keyboard is excluded for the first replacement window so it cannot immediately reclaim the receiver. A second deliberate hold while unpaired lets you enroll it again. For a predictable first enrollment, power on only the intended keyboard. If multiple eligible keyboards are advertising, the first successful encrypted handshake wins.

## Security and compatibility

The offline builder derives a separate receiver key from a private owner seed. Each keyboard gets an address pair and distinct left and right long-term keys. One bit of the address identifies the side. An advertising hint helps discovery. Only an authenticated, encrypted connection can create a saved pairing. A failed storage operation or invalid pairing record keeps input disabled until recovery. A hold clears the current selection. It does not revoke the owner's credentials, so a previously owned keyboard may be deliberately enrolled again.

Only matching version 2 builds made with the same owner directory can enroll. Stock ZMK or RMK and the earlier three-slot build cannot join. Keep all personalized images private. Extracting a receiver's key would allow derivation of that owner's half keys. After compromise, use a new owner and rebuild all devices.

The first switch to this protocol requires a new receiver application and both half images. Once installed, a new compatible keyboard only needs its own half images. To build a second physical copy of one model, give it another positive unit number such as `--unit 2`. Reusing a model and unit duplicates the identity.

## What stays on the receiver

- The pairing operation writes one checked record in RMK user slot `0xe4`. The timing profile and theme use `0xe2` and `0xe3`. There is no whole-storage erase in the pairing operation.
- The receiver keeps the main branch's timing defaults, active and idle timing negotiation, per-profile timers, sleep countdown and six screen themes. The saved 15 ms awake and 50 ms asleep configuration is a custom profile. A new device still uses the standard default.
- The shared Vial definition exposes 90 logical positions. Saved overrides for all 50 Cornix keys retain their original storage coordinates. Extra positions use separate rows that a legacy reader ignores. Remapping a shared position affects all keyboards using it. The Vial ID and compiled default layers differ from the standard receiver. Unlock positions are Q and W.
- The USB product remains ESP32 RMK Dongle when you switch keyboards. No live settings were read for these tests. Export Vial and preserve the current firmware and settings before a hardware migration. Schema compatibility with the earlier pre-release three-slot prototype is not promised.

## Build and check

Run from the Git project root on the configured Mac. The generator stages the pinned [receiver revision](https://github.com/realhen/esp32-rmk-dongle/tree/af61f5bd0fd0e7e7b20655d15713aa25fbfef710) and applies this folder's extension in a new private build tree. It requires the pinned full Git history, local dependency cache, toolchains and verified bootloader described in [BUILD.md](../../BUILD.md). The wrapper looks in `.tooling` at the project root. Set `RMK_DONGLE_TOOLS` for another directory or `ESP_TOOLCHAIN` for a Rust toolchain other than `esp`. The commands never open USB.

```sh
owner="$HOME/esp32-rmk-owner"
run=tools/dongle/universal/local.sh
bash "$run" init --owner "$owner"
bash "$run" receiver --owner "$owner" --out "$HOME/rmk-rx"
bash "$run" halves --owner "$owner" --model cornix --out "$HOME/rmk-cornix"

# Later, with the same owner and receiver
bash "$run" halves --owner "$owner" --model corne --out "$HOME/rmk-corne"
python3 -B tools/dongle/universal/check.py --source . --owner "$owner" \
  --receiver "$HOME/rmk-rx" --pairs "$HOME/rmk-cornix" "$HOME/rmk-corne"
```

Keep the owner directory backed up. Each output must be a fresh directory outside Git. The private-release directory contains the application or two UF2 files and a manifest. This version uses its own offline checker. The dashboard checks standard three-image releases only.

Available profiles are cornix, corne, corne-5, lily58, sofle, iris, kyria, aurora-corne, aurora-lily58, jorne, helix, lotus58 and sweep. See [wiring references](keyboard_profiles/SOURCES.md). Additional boards assume the specific nice!nano v2 configuration in the catalog. The nRF app starts at 0x1000 with settings at 0x98000–0x9ffff. Verify controller, pins, bootloader, SoftDevice and reserved regions before any physical trial.

Run the following inside the generated receiver's source directory to check timing, display, USB and Bluetooth with simulated devices.

```sh
export CARGO_NET_OFFLINE=true
cargo +stable test --locked
cargo +stable test --locked --manifest-path tests/usb_writer/Cargo.toml
cargo +stable run --locked --manifest-path tests/sleep_wake/Cargo.toml
tests/sleep_wake/target/debug/sleep-wake --two-speed
node web/check_timer.mjs tests/sleep_wake/target/debug/sleep-wake
python3 -B -m unittest discover -s tests -p '*_test.py'
python3 -B scripts/test_cornix_bonds.py
```

## Verification scope

The receiver and Cornix LP and Lily58 half images passed offline builds, key-derivation and image checks. LCD tests cover the title change in all six themes. The firmware tests covered all 654 profile switch positions, round trips for all 90 Vial coordinates, pairing restrictions, held-key cleanup, theme taps and three simulated five-minute 15 → 50 → 15 ms cycles on both links. The ESP linker still reports its existing read/write/execute segment warning. Startup and image checks passed.

The physical replacement flow, long press, first-key wake, power draw, real Vial and settings migration, and reconnect behaviour need a coordinated bench test. No live keyboard, receiver or hosted dashboard was changed.
