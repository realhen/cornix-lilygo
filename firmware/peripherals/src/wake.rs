//! Restore a clean GPIO wake source on entry from the Cornix UF2 bootloader.
//! Registered processor initializers run before RMK creates matrix and encoder
//! pins. Never run this cleanup after a pin has begun waiting for an edge.
use embassy_nrf::pac::{GPIOTE, P0, P1, gpio::vals::Sense};

use embassy_nrf::{
    Peri,
    gpio::{Input, Level, Output, OutputDrive, Pin, Pull},
    pac::POWER,
};
use rmk::cornix_commissioning::{
    power::{CHARGING, USB},
    sensor,
};

pub struct Wake {
    charge: Input<'static>,
    // Hold the Cornix WS2812 supply off, including during sleep and reconnect.
    // Dropping the output would release the enable pin.
    _led_supply: Output<'static>,
}

impl Wake {
    fn flags(&self) -> u8 {
        let vbus = POWER.usbregstatus().read().vbusdetect();
        (if vbus { USB } else { 0 }) | (if self.charge.is_low() { CHARGING } else { 0 })
    }

    pub fn init(
        pin: Peri<'static, impl Pin>,
        led_enable: Peri<'static, impl Pin>,
        offset_mv: i16,
    ) -> Self {
        // Embassy uses LDETECT. A latch left by a non-keyboard pin can suppress
        // further PORT events even though the row inputs change electrically.
        // Disable inherited SENSE first. Do not change direction, pull or drive.
        for (port, count) in [(P0, 32), (P1, 16)] {
            for pin in 0..count {
                let cfg = port.pin_cnf(pin);
                if cfg.read().sense() != Sense::Disabled {
                    cfg.modify(|w| w.set_sense(Sense::Disabled));
                }
            }
        }
        GPIOTE.events_port(0).write_value(0);
        P0.latch().write(|w| w.0 = u32::MAX);
        P1.latch().write(|w| w.0 = 0xffff);
        let board = Self {
            charge: Input::new(pin, Pull::Up),
            _led_supply: Output::new(led_enable, Level::Low, OutputDrive::Standard),
        };
        sensor::init(board.flags(), offset_mv);
        board
    }
}

impl rmk::core_traits::Runnable for Wake {
    async fn run(&mut self) -> ! {
        // Poll slowly without taking ownership of USB or adding GPIO wake sources.
        // Require two matching observations to suppress plug transients.
        let mut previous = self.flags();
        loop {
            embassy_time::Timer::after_secs(2).await;
            let flags = self.flags();
            if flags == previous {
                sensor::pins(flags);
            }
            previous = flags;
        }
    }
}
