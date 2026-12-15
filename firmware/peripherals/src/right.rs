#![no_std]
#![no_main]

mod wake;

use rmk::macros::rmk_peripheral;

#[rmk_peripheral(id = 1)]
mod keyboard_peripheral {
    #[register_processor]
    fn gpio_wake() -> crate::wake::Wake {
        // Set only from an independent reference measurement on this half.
        const OFFSET_MV: i16 = 0;
        crate::wake::Wake::init(p.P1_11, p.P0_24, OFFSET_MV)
    }
}
