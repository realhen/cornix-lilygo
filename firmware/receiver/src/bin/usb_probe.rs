//! Non-typing, no-BLE LilyGO boot/USB probe; never use as keyboard firmware.
#![no_std]
#![no_main]

use embassy_executor::Spawner;
use embassy_usb::class::hid::device::{Config as HidConfig, HidWriter, State};
use embassy_usb::class::hid::{HidBootProtocol, HidSubclass};
use embassy_usb::{Builder, Config};
use esp_backtrace as _;
use esp_hal::gpio::{Level, Output, OutputConfig};
use esp_hal::timer::timg::TimerGroup;
use esp_hal::usb::otg::{Usb, embassy_usb_device};

esp_bootloader_esp_idf::esp_app_desc!();

const KEYBOARD: &[u8] = &[
    0x05, 0x01, 0x09, 0x06, 0xa1, 0x01, 0x05, 0x07, 0x19, 0xe0, 0x29, 0xe7, 0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02, 0x95, 0x01, 0x75, 0x08, 0x81, 0x01, 0x95, 0x06, 0x75, 0x08,
    0x15, 0x00, 0x25, 0x65, 0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00, 0xc0,
];

fn pixel(data: &mut Output<'_>, clk: &mut Output<'_>, red: u8, green: u8, blue: u8) {
    for byte in [0, 0, 0, 0, 0xff, blue, green, red, 0xff, 0xff, 0xff, 0xff] {
        for bit in (0..8).rev() {
            if byte & (1 << bit) != 0 {
                data.set_high();
            } else {
                data.set_low();
            }
            clk.set_high();
            clk.set_low();
        }
    }
    data.set_low();
}

#[esp_rtos::main]
async fn main(_spawner: Spawner) {
    let p = esp_hal::init(esp_hal::Config::default());
    esp_alloc::heap_allocator!(size: 32 * 1024);
    let mut data = Output::new(p.GPIO40, Level::Low, OutputConfig::default());
    let mut clock = Output::new(p.GPIO39, Level::Low, OutputConfig::default());
    pixel(&mut data, &mut clock, 9, 0, 10); // Purple: reached Rust app.
    let timg0 = TimerGroup::new(p.TIMG0);
    esp_rtos::start(timg0.timer0, p.FROM_CPU_INTR0);

    let mut ep = [0; 1024];
    let mut desc = [0; 128];
    let mut bos = [0; 64];
    let mut msos = [];
    let mut control = [0; 64];
    let mut conf = Config::new(0x4c4b, 0x4644); // Private bench identity, not for distribution.
    conf.manufacturer = Some("Cornix bench");
    conf.product = Some("Cornix S3 USB Probe");
    let driver = embassy_usb_device::Driver::new(
        Usb::new_fs(p.USB_FS, p.GPIO20, p.GPIO19),
        &mut ep,
        embassy_usb_device::Config::default(),
    );
    let mut state = State::new();
    let mut builder = Builder::new(driver, conf, &mut desc, &mut bos, &mut msos, &mut control);
    let _keyboard = HidWriter::<_, 8>::new(
        &mut builder,
        &mut state,
        HidConfig {
            report_descriptor: KEYBOARD,
            request_handler: None,
            poll_ms: 8,
            max_packet_size: 8,
            hid_subclass: HidSubclass::Boot,
            hid_boot_protocol: HidBootProtocol::Keyboard,
        },
    );
    let mut usb = builder.build();
    pixel(&mut data, &mut clock, 0, 0, 14); // Blue: entering USB device run loop.
    usb.run().await;
}
