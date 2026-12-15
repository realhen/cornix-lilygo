# ESP32 RMK Dongle origins and third-party notices

This is an independent adaptation. The firmware manifests retain the original licensing terms. Bundled source and patches remain subject to their respective upstream terms. No additional license is granted here for unrelated project files.

| Component | Origin and changes | Notices |
|---|---|---|
| Cornix LP board configuration and half firmware | [cffnpwr/cornix-prospector-rmk](https://github.com/cffnpwr/cornix-prospector-rmk/tree/7eacb66d0dad781d2123811110c5aa78e159b8bb), adapted for a LilyGO receiver and independent BLE links | [MIT](licenses/cornix-prospector-MIT) |
| Keyboard wiring, layouts and keymap defaults | Adapted from [ZMK shield definitions](tools/dongle/keyboard_profiles/SOURCES.md) | [MIT](tools/dongle/keyboard_profiles/ZMK-LICENSE) |
| RMK firmware, examples and patches | [rmk-rs/rmk](https://github.com/rmk-rs/rmk/tree/163ac6546601b50881d53d4320c748f5edee3eb0), patched for native USB, split transport, authentication, recovery and timing | [MIT](licenses/RMK-MIT) or [Apache 2.0](licenses/Apache-2.0) |
| T-Dongle S3 board description | [Xinyuan-LilyGO/T-Dongle-S3](https://github.com/Xinyuan-LilyGO/T-Dongle-S3/tree/6fecd40f85932b16801742b4344a41e76c60a06b), PlatformIO board definition and hardware reference | [MIT](licenses/T-Dongle-S3) |
| Trouble BLE host | [HaoboGu/trouble](https://github.com/HaoboGu/trouble/tree/e2d049648820e8c007a9471de26bcd52a6fc8ebb), vendored with cancellation and pinned-bond patches | [MIT](firmware/receiver/vendor/trouble/LICENSE-MIT) or [Apache 2.0](firmware/receiver/vendor/trouble/LICENSE-APACHE) |
| Simulation-only driver patches | [esp-radio 1.0.0-beta.1](https://crates.io/crates/esp-radio/1.0.0-beta.1) and [embassy-usb-synopsys-otg 0.4.0](https://crates.io/crates/embassy-usb-synopsys-otg/0.4.0), adapted for virtual HCI and USB | [Apache 2.0](licenses/Apache-2.0) |
| Embassy crypto | [Embassy](https://github.com/embassy-rs/embassy/tree/153b9b2cb44f7bdc4ea3b3af85eb31b8950624f3), vendored with the Cortex-M4 CMAC context adjustment | [Bundled notices](firmware/peripherals/vendor/embassy-crypto) |
| Xtensa LX runtime | [esp-rs/esp-hal](https://github.com/esp-rs/esp-hal/tree/160b10794227eb84805b8676fe188c1110801e9d/xtensa-lx-rt), xtensa-lx-rt 0.23.0 with the [contiguous reset assembly patch](reference/xtensa-reset.patch) | [Crate metadata](firmware/receiver/vendor/xtensa-lx-rt/Cargo.toml) · [Apache 2.0](licenses/Apache-2.0) |

Cargo lockfiles pin additional dependencies. Nordic controller libraries and Espressif tools are fetched by the builder under their own terms. This repository distributes no personalized firmware or board flash backups.

The separate [browser updater](installer/) bundles [Espressif esptool-js](https://github.com/espressif/esptool-js), [pako](https://github.com/nodeca/pako), atob-lite and [@noble/hashes](https://github.com/paulmillr/noble-hashes). See the [distributed license texts](docs/update/LICENSES.txt) and [dependency lockfile](installer/package-lock.json).
