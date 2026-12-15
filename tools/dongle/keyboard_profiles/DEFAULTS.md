# Keyboard defaults

The [browser release](../../../installer/README.md) uses one LilyGO T-Dongle S3 receiver image. Both halves must be built for the same supported PCB and provisioned for that receiver. The first authenticated model report or key selects the defaults. A conflicting second model cannot select another map. The last selection stays available during a wireless reconnect. The LCD shows a neutral title while disconnected.

Wait for the model name before opening Vial. Reconnect Vial after a model change so it reads the new ID and layout. The receiver keeps the definition stable through a multi-page transfer. Key and encoder edits are partitioned by model in the existing settings area. Macros, combos, tap timing and Bluetooth settings still belong to the receiver. Back up before changing hardware. A receiver is provisioned for one pair at a time.

## Starting layouts

The [pinned ZMK shield definitions](SOURCES.md) supply the starting layouts. The receiver implements the portable typing actions with RMK. The 10 × 9 internal grid supplies stable coordinates across software upgrades. Vial shows only the model's switches and encoders. Iris and Helix use split rows matching the switch order. The other profiles use the source geometry. Encoders show below the keys when the source has no encoder positions.

| Keyboard | Layer access and adaptations |
| --- | --- |
| Lily58 and Aurora Lily58 | Lower and Raise on the thumbs beside Space and Enter. Brackets are on the two inner keys. Lily58 supports the optional left encoder. Aurora uses its own wiring. |
| Corne and Aurora Corne | Lower for numbers and arrows, Raise for symbols. |
| Corne 5 | Hold A, S or D for Shift, Ctrl or Alt. Backspace is on the right thumb. Raise + S gives an apostrophe. |
| Sofle | Left Enter and right Space. Lower for functions and symbols, Raise for navigation. |
| Iris | Lower and Raise. Tap the outer right thumb for Backspace and hold it for Right Alt. |
| Kyria | The inner function key opens numbers, navigation and punctuation. |
| Jorne | Hold Tab or Delete for Raise, Enter or Escape for Lower, Space or Backspace for Shift. The shifted Plus binding is a plain Plus key. |
| Helix | Dedicated Lower, Raise and Adjust keys, with the language keys on the bottom row. |
| Lotus58 | Thumb layer taps and layer-specific encoder actions. The custom modifier-dependent 4, S and F behaviors use their ordinary tap actions. |
| Sweep | Hold the home row for modifiers. Hold Tab for the left layer or Backspace for the right layer. |
| Cornix LP | Preserves the receiver's original key and knob positions. The symbol layer adds brackets and grave on A, S and D. |

On the nice!nano profiles, hold layer 1 and then the first available Space or Enter thumb from the left for **Utility**. This gives Q through P for F1–F10, A and S for F11 and F12, D and F for Tab and Escape, G for grave, H through L for arrows and Z through B for punctuation. Release in reverse order. Vial can change these bindings. The profile files use a dot for transparent, underscore for disabled, and a colon between hold and tap actions.

Dual encoders normally control volume and page navigation. Lotus58 reverses the volume direction and changes the second encoder to track controls on Lower. The Cornix LP retains volume and wheel scrolling. Optional hardware still needs the specified encoder pinout and four transitions per detent.

## Power and compatibility

Only the documented nice!nano v2 wiring is supported for the non-Cornix builds. These use VDDH for voltage, USB supply detection, and keep the active-high external supply on P0.13 off. USB presence does not indicate charging. The onboard Cornix implementation has its own divider and charging input. Voltage estimates and switch timings still need validation on physical units.

Bluetooth host selection, clearing bonds, bootloader shortcuts, lighting, OLED controls and vendor-specific macros are omitted. Pairing and radio timing are managed on the receiver. Tap-hold timing follows RMK. These defaults are adaptations and may differ from a vendor's prebuilt image or an owner's customized layout.
