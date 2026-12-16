# Profile sources

The build uses [the public ESP32-S3 receiver and nRF52840 sources](https://github.com/realhen/esp32-rmk-dongle/tree/af61f5bd0fd0e7e7b20655d15713aa25fbfef710) and the RMK revision pinned in its preparation script. The [RMK split configuration guide](https://rmk.rs/main/docs/configuration/split_keyboard) covers matrix dimensions and offsets.

The new pin tables and switch order follow the [ZMK shield definitions at 603bc3c75759ae59ead26d7e772f91157833a2e8](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields). See [ZMK-LICENSE](ZMK-LICENSE) for attribution. The [browser defaults](DEFAULTS.md) also adapt the portable actions from each shield’s `.keymap` file. Generated builds run RMK.

- [corne](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/corne)
- [lily58](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/lily58)
- [sofle](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/sofle)
- [iris](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/iris)
- [kyria](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/kyria)
- [splitkb_aurora_corne](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/splitkb_aurora_corne)
- [splitkb_aurora_lily58](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/splitkb_aurora_lily58)
- [jorne](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/jorne)
- [helix](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/helix)
- [lotus58](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/lotus58)
- [cradio](https://github.com/zmkfirmware/zmk/tree/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/shields/cradio)

The [nice!nano Pro Micro connector mapping](https://github.com/zmkfirmware/zmk/blob/v0.3.0/app/boards/arm/nice_nano/arduino_pro_micro_pins.dtsi) translates connector numbers to nRF52840 GPIO. The [nice!nano v2 definition](https://github.com/zmkfirmware/zmk/blob/603bc3c75759ae59ead26d7e772f91157833a2e8/app/boards/nicekeyboards/nice_nano/nice_nano_nrf52840_zmk_2_0_0.overlay) uses VDDH for battery measurement. The generated RMK configuration resolves that sensor against the peripheral chip while leaving receiver-side validation intact.

The independent layout check reads each shield’s switch order and source pins and compares them to the generated matrices. It does not verify that the user's concrete PCB revision implements the referenced shield correctly.


## Data format

The text files in `defaults/` follow the shield switch order, with an empty line between layers. Physical layout records store width, height, x, y, rotation, rotation origin x and y in hundredths of a key or degree. They come from the same pinned ZMK tree under `app/dts/layouts` (kata0510, foostan, josefadamcik, cuddlykeyboards) and the Jorne, Kyria and Lotus58 shield layout files. Aurora variants reuse the corresponding Corne and Lily58 layouts. Corne 5 uses the five-column physical layout. Sweep uses the Cradio actions and Ferris geometry. Definitions are compiled offline by `scripts/board_defaults.py`.
