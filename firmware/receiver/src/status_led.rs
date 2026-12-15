use embassy_time::Instant;
use esp_hal::gpio::Output;
use esp32_rmk_dongle_core::status_light::{OFF, Rgb, StatusLight};
use rmk::event::{KeyboardEvent, KeyboardEventSource, PeripheralConnectedEvent, SleepStateEvent};
use rmk::macros::processor;
use rmk::types::connection::UsbState;

// LilyGO T-Dongle-S3: one BGR APA102 on its own DIN and CLK GPIO.
#[processor(subscribe = [PeripheralConnectedEvent, SleepStateEvent, KeyboardEvent], poll_interval = 40)]
pub struct StatusLed {
    data: Output<'static>,
    clock: Output<'static>,
    state: StatusLight,
    last: Rgb,
}

impl StatusLed {
    pub fn new(data: Output<'static>, clock: Output<'static>) -> Self {
        let mut led = Self {
            data,
            clock,
            state: StatusLight::default(),
            last: OFF,
        };
        led.write(OFF);
        led
    }

    fn write(&mut self, [red, green, blue]: Rgb) {
        for byte in [0, 0, 0, 0, 0xff, blue, green, red, 0xff, 0xff, 0xff, 0xff] {
            for bit in (0..8).rev() {
                if byte & (1 << bit) != 0 {
                    self.data.set_high();
                } else {
                    self.data.set_low();
                }
                self.clock.set_high();
                self.clock.set_low();
            }
        }
        self.data.set_low();
    }

    async fn on_peripheral_connected_event(&mut self, event: PeripheralConnectedEvent) {
        self.state
            .on_link(event.id, event.connected, Instant::now().as_millis());
    }

    async fn on_keyboard_event(&mut self, event: KeyboardEvent) {
        if event.pressed
            && matches!(
                event.source,
                KeyboardEventSource::Key(_) | KeyboardEventSource::RotaryEncoder(_)
            )
        {
            self.state.on_key(Instant::now().as_millis());
        }
    }

    async fn on_sleep_state_event(&mut self, event: SleepStateEvent) {
        self.state.on_sleep(event.0);
    }

    async fn poll(&mut self) {
        let usb_ready = matches!(
            rmk::state::current_connection_status().usb,
            UsbState::Configured
        );
        let rgb = self.state.frame(
            Instant::now().as_millis(),
            usb_ready,
            rmk::cornix_commissioning::seconds_left() != 0,
        );
        if rgb != self.last {
            self.write(rgb);
            self.last = rgb;
        }
    }
}
