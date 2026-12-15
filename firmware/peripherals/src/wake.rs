//! Restore a clean GPIO wake source on entry from the Cornix UF2 bootloader.
//! Registered processor initializers run before RMK creates matrix and encoder
//! pins. Never run this cleanup after a pin has begun waiting for an edge.
use embassy_nrf::pac::{GPIOTE, P0, P1, gpio::vals::Sense};

pub struct Wake;

impl Wake {
    pub fn init() -> Self {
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
        Self
    }
}

impl rmk::core_traits::Runnable for Wake {
    async fn run(&mut self) -> ! {
        // Only the startup hook is needed. No periodic CPU wakeups.
        core::future::pending().await
    }
}
