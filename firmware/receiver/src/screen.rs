// LilyGO T-Dongle-S3 ST7735 SPI panel; only the display uses these GPIOs.
use embassy_time::Instant;
use embedded_hal::spi::SpiBus as _;
use esp_hal::{
    Blocking,
    delay::Delay,
    gpio::{Input, Output},
    spi::master::Spi,
};
use esp32_rmk_dongle_core::{ButtonAction, HEIGHT, PairButton, ReceiverStatus, Side, WIDTH};
use rmk::event::{
    ConnectionStatusChangeEvent, LayerChangeEvent, PeripheralBatteryEvent,
    PeripheralConnectedEvent, SleepStateEvent,
};
use rmk::macros::processor;
use rmk::types::{battery::BatteryStatus, connection::UsbState};

use crate::frame::{Countdown, FOOTER_Y, Theme, ThemePicker, render_row};

#[derive(PartialEq, Eq)]
struct Frame {
    lines: [[u8; 25]; 4],
    timer: Option<Countdown>,
    theme: Theme,
}

// RMK user slots 0xe0/0xe1 hold bonds and 0xe2 holds the sleep profile.
const THEME_SLOT: u8 = 0xe3;
const X_OFFSET: u16 = 1;
const Y_OFFSET: u16 = 26;

#[processor(subscribe = [LayerChangeEvent, PeripheralConnectedEvent, PeripheralBatteryEvent, SleepStateEvent, ConnectionStatusChangeEvent], poll_interval = 40)]
pub struct LilyScreen {
    spi: Spi<'static, Blocking>,
    cs: Output<'static>,
    dc: Output<'static>,
    rst: Output<'static>,
    backlight: Output<'static>,
    boot: Input<'static>,
    pair_button: PairButton,
    themes: ThemePicker,
    status: ReceiverStatus,
    previous: Option<Frame>,
}

impl LilyScreen {
    pub async fn new(
        spi: Spi<'static, Blocking>,
        cs: Output<'static>,
        dc: Output<'static>,
        rst: Output<'static>,
        backlight: Output<'static>,
        boot: Input<'static>,
    ) -> Self {
        let mut panel = Self {
            spi,
            cs,
            dc,
            rst,
            backlight,
            boot,
            pair_button: PairButton::default(),
            themes: ThemePicker::default(),
            status: ReceiverStatus::default(),
            previous: None,
        };
        // RMK builds processors before starting its transport and input tasks.
        // Complete the power-on sequence here, before the first USB request.
        if panel.init() {
            let frame = Frame {
                lines: panel.status.render_text(),
                timer: None,
                theme: panel.themes.current,
            };
            if panel.lines(&frame).await {
                panel.previous = Some(frame);
                panel.backlight.set_low();
            }
        }
        panel
    }

    fn send(&mut self, data_mode: bool, bytes: &[u8]) -> bool {
        if data_mode {
            self.dc.set_high();
        } else {
            self.dc.set_low();
        }
        self.cs.set_low();
        let result = self.spi.write(bytes).is_ok() && self.spi.flush().is_ok();
        self.cs.set_high();
        result
    }

    fn command(&mut self, cmd: u8, args: &[u8]) -> bool {
        self.send(false, &[cmd]) && (args.is_empty() || self.send(true, args))
    }

    fn init(&mut self) -> bool {
        let delay = Delay::new();
        // Hold reset inactive while the panel supply stabilizes on a cold plug.
        delay.delay_millis(100);
        self.rst.set_low();
        delay.delay_millis(10);
        self.rst.set_high();
        delay.delay_millis(120);
        if !self.command(0x01, &[]) {
            return false;
        }
        delay.delay_millis(150);
        if !self.command(0x11, &[]) {
            return false;
        }
        delay.delay_millis(500);
        // T-Dongle-S3 examples/lcd/bsp_lcd/esp_lcd_st7735.c. Program the
        // panel-specific refresh, power, VCOM and gamma values after reset.
        const CONFIG: &[(u8, &[u8])] = &[
            (0xb1, &[5, 0x3a, 0x3a]),
            (0xb2, &[5, 0x3a, 0x3a]),
            (0xb3, &[5, 0x3a, 0x3a, 5, 0x3a, 0x3a]),
            (0xb4, &[3]),
            (0xc0, &[0x62, 2, 4]),
            (0xc1, &[0xc0]),
            (0xc2, &[0x0d, 0]),
            (0xc3, &[0x8d, 0x6a]),
            (0xc4, &[0x8d, 0xee]),
            (0xc5, &[0x0e]),
            (0x21, &[]),  // inversion
            (0x3a, &[5]), // RGB565
            (
                0xe0,
                &[
                    0x10, 0x0e, 2, 3, 0x0e, 7, 2, 7, 0x0a, 0x12, 0x27, 0x37, 0, 0x0d, 0x0e, 0x10,
                ],
            ),
            (
                0xe1,
                &[
                    0x10, 0x0e, 3, 3, 0x0f, 6, 2, 8, 0x0a, 0x13, 0x26, 0x36, 0, 0x0d, 0x0e, 0x10,
                ],
            ),
            (0x36, &[0xa8]), // swap axes, mirror Y, BGR
            (0x13, &[]),
        ];
        for &(cmd, args) in CONFIG {
            if !self.command(cmd, args) {
                return false;
            }
        }
        delay.delay_millis(10);
        if !self.command(0x29, &[]) {
            return false;
        }
        delay.delay_millis(100);
        true
    }

    async fn lines(&mut self, frame: &Frame) -> bool {
        // A timer tick needs just the footer. Keep the first frame and retries full.
        let start = if self
            .previous
            .as_ref()
            .is_some_and(|p| p.theme == frame.theme && p.lines[..3] == frame.lines[..3])
        {
            FOOTER_Y
        } else {
            0
        };
        // One inclusive landscape window and one RAMWR. SPI2 is dedicated
        // to this panel. Leave CS asserted across yields, with SCK idle.
        let x_end = X_OFFSET + WIDTH as u16 - 1;
        let y_end = Y_OFFSET + HEIGHT as u16 - 1;
        if !self.command(0x2a, &[0, X_OFFSET as u8, 0, x_end as u8])
            || !self.command(0x2b, &[0, (Y_OFFSET + start as u16) as u8, 0, y_end as u8])
        {
            return false;
        }
        self.cs.set_low();
        self.dc.set_low();
        let ok = self.stream_frame(frame, start).await;
        self.cs.set_high();
        ok
    }

    async fn stream_frame(&mut self, frame: &Frame, start: usize) -> bool {
        if self.spi.write(&[0x2c]).is_err() || self.spi.flush().is_err() {
            return false;
        }
        self.dc.set_high();
        let mut row = [0; WIDTH * 2];
        for y in start..HEIGHT {
            render_row(&frame.lines, frame.timer, frame.theme, y, &mut row);
            if self.spi.write(&row).is_err() || self.spi.flush().is_err() {
                return false;
            }
            if y % 4 == 3 && y + 1 < HEIGHT {
                rmk::embassy_futures::yield_now().await;
            }
        }
        true
    }

    async fn on_layer_change_event(&mut self, ev: LayerChangeEvent) {
        self.status.layer = ev.0;
    }

    async fn on_peripheral_connected_event(&mut self, ev: PeripheralConnectedEvent) {
        if let Some(side) = side(ev.id) {
            self.status.set_link(side, ev.connected);
        }
    }

    async fn on_peripheral_battery_event(&mut self, ev: PeripheralBatteryEvent) {
        if let (
            Some(side),
            BatteryStatus::Available {
                level: Some(level), ..
            },
        ) = (side(ev.id), ev.state.0)
        {
            self.status.set_battery(side, level);
        }
    }

    async fn poll(&mut self) {
        // The storage task starts after the panel's cold-start frame.
        if !self.themes.loaded() {
            let data = rmk::storage::read_user_data(THEME_SLOT).await;
            self.themes.restore(data.as_deref());
        }
        let now = Instant::now().as_millis();
        let low = self.boot.is_low();
        rmk::cornix_commissioning::status::record_button(low);
        match self.pair_button.observe(low, now) {
            Some(ButtonAction::Pair) => rmk::cornix_commissioning::open(),
            Some(ButtonAction::NextTheme) => self.themes.cycle(now),
            None => {}
        }
        if !low && let Some(record) = self.themes.take_save(now) {
            // The storage task serves the write and subsequent read in FIFO order.
            if rmk::storage::store_user_data(THEME_SLOT, &record)
                .await
                .is_ok()
                && rmk::storage::read_user_data(THEME_SLOT).await.as_deref()
                    == Some(record.as_slice())
            {
                self.themes.restore(Some(&record));
            }
        }
        self.refresh().await;
    }

    async fn on_sleep_state_event(&mut self, event: SleepStateEvent) {
        self.status.sleeping = event.0;
        self.refresh().await;
    }

    async fn on_connection_status_change_event(&mut self, _event: ConnectionStatusChangeEvent) {
        self.refresh().await;
    }

    async fn refresh(&mut self) {
        self.status.pairing_seconds = rmk::cornix_commissioning::seconds_left();
        self.status.usb_ready = matches!(
            rmk::state::current_connection_status().usb,
            UsbState::Configured | UsbState::Suspended
        );
        use rmk::cornix_commissioning::status;
        let ready = status::input_ready();
        let mut lines = self.status.render_session(
            status::LINKS.load(core::sync::atomic::Ordering::Relaxed),
            ready,
        );
        if self.status.pairing_seconds == 0
            && self.pair_button.pairing_prompt(Instant::now().as_millis())
        {
            lines[3] = *b"HOLD TO PAIR             ";
        }
        let timer = Countdown::for_footer(rmk::sleep::idle::countdown(), ready, &lines[3]);
        let frame = Frame {
            lines,
            timer,
            theme: self.themes.current,
        };
        if self.previous.as_ref() != Some(&frame) {
            if self.lines(&frame).await {
                self.previous = Some(frame);
                self.backlight.set_low();
            } else {
                self.previous = None;
            }
        }
    }
}

fn side(id: usize) -> Option<Side> {
    match id {
        0 => Some(Side::Left),
        1 => Some(Side::Right),
        _ => None,
    }
}
