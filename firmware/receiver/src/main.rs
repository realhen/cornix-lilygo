#![no_std]
#![no_main]

mod frame;
mod journal;
mod glyphs;
mod screen;
mod status_led;

use rmk::macros::rmk_central;

#[rmk_central]
mod keyboard_central {
    use crate::screen::LilyScreen;
    use crate::status_led::StatusLed;
    use esp_hal::gpio::{Input, InputConfig, Level, Output, OutputConfig, Pull};
    use esp_hal::spi::master::{Config, Spi};
    use esp_hal::time::Rate;

    #[register_processor]
    fn status_led() -> StatusLed {
        let data = Output::new(p.GPIO40, Level::Low, OutputConfig::default());
        let clock = Output::new(p.GPIO39, Level::Low, OutputConfig::default());
        StatusLed::new(data, clock)
    }

    #[register_processor]
    async fn lily_screen() -> LilyScreen {
        let spi = Spi::new(p.SPI2, Config::default().with_frequency(Rate::from_mhz(20)))
            .unwrap()
            .with_sck(p.GPIO5)
            .with_mosi(p.GPIO3);
        let cs = Output::new(p.GPIO4, Level::High, OutputConfig::default());
        let dc = Output::new(p.GPIO2, Level::Low, OutputConfig::default());
        let rst = Output::new(p.GPIO1, Level::High, OutputConfig::default());
        let backlight = Output::new(p.GPIO38, Level::High, OutputConfig::default());
        let boot = Input::new(p.GPIO0, InputConfig::default().with_pull(Pull::Up));
        LilyScreen::new(spi, cs, dc, rst, backlight, boot).await
    }
}
