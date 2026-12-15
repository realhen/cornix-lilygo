#![no_std]
#![no_main]

mod wake;

use rmk::macros::rmk_peripheral;

#[rmk_peripheral(id = 0)]
mod keyboard_peripheral {
    #[register_processor]
    fn gpio_wake() -> crate::wake::Wake {
        crate::wake::Wake::init()
    }
}
