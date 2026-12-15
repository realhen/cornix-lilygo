//! Board startup marker, with no RTOS, BLE or USB configuration.
#![no_std]
#![no_main]

use esp_backtrace as _;
use esp_hal::{
    delay::Delay,
    gpio::{Level, Output, OutputConfig},
};

esp_bootloader_esp_idf::esp_app_desc!();

fn pixel(data: &mut Output<'_>, clk: &mut Output<'_>, rgb: [u8; 3]) {
    let [r, g, b] = rgb;
    for byte in [0, 0, 0, 0, 0xff, b, g, r, 0xff, 0xff, 0xff, 0xff] {
        for bit in (0..8).rev() {
            if byte & (1 << bit) == 0 {
                data.set_low();
            } else {
                data.set_high();
            }
            clk.set_high();
            clk.set_low();
        }
    }
    data.set_low();
}

#[esp_hal::main]
fn main() -> ! {
    let p = esp_hal::init(esp_hal::Config::default());
    esp_alloc::heap_allocator!(size: 8 * 1024);
    let mut data = Output::new(p.GPIO40, Level::Low, OutputConfig::default());
    let mut clk = Output::new(p.GPIO39, Level::Low, OutputConfig::default());
    let delay = Delay::new();
    loop {
        pixel(&mut data, &mut clk, [0, 15, 0]);
        delay.delay_millis(500);
        pixel(&mut data, &mut clk, [0; 3]);
        delay.delay_millis(500);
    }
}
