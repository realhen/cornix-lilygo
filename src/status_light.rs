pub type Rgb = [u8; 3];
pub const OFF: Rgb = [0; 3];
const GREEN: Rgb = [0, 14, 2];
const RED: Rgb = [21, 0, 0];
const ACTIVE_MS: u64 = 8_000;

#[derive(Default)]
pub struct StatusLight {
    links: [bool; 2],
    ready: bool,
    sleeping: bool,
    last_key_ms: Option<u64>,
    green_at: Option<u64>,
    red_at: Option<u64>,
}

impl StatusLight {
    pub fn on_key(&mut self, now_ms: u64) {
        self.last_key_ms = Some(now_ms);
    }

    pub fn on_sleep(&mut self, sleeping: bool) {
        self.sleeping = sleeping;
        if sleeping {
            self.last_key_ms = None;
            self.red_at = None;
        }
    }

    pub fn on_link(&mut self, id: usize, linked: bool, now_ms: u64) {
        if let Some(was) = self.links.get_mut(id) {
            if *was
                && !linked
                && !self.sleeping
                && self
                    .last_key_ms
                    .is_some_and(|at| now_ms.saturating_sub(at) < ACTIVE_MS)
            {
                self.red_at = Some(now_ms);
                self.green_at = None;
            }
            *was = linked;
            self.ready &= linked;
        }
    }

    pub fn frame(&mut self, now_ms: u64, usb_ready: bool, enrolling: bool) -> Rgb {
        let ready = usb_ready && self.links.iter().all(|&linked| linked);
        if ready && !self.ready {
            self.green_at = Some(now_ms);
        }
        self.ready = ready;
        if enrolling {
            // 1.2-second pulse, low enough to avoid lighting a dark room.
            let phase = now_ms % 1200;
            let level = 3 + (phase.min(1200 - phase) / 35) as u8;
            return [level, level / 3, 0];
        }
        if !usb_ready || self.sleeping {
            return OFF;
        }
        if let Some(at) = self.red_at {
            let age = now_ms.saturating_sub(at);
            if age < 480 {
                return if age < 130 || (260..390).contains(&age) {
                    RED
                } else {
                    OFF
                };
            }
            self.red_at = None;
        }
        if ready
            && self
                .green_at
                .is_some_and(|at| now_ms.saturating_sub(at) < 240)
        {
            return GREEN;
        }
        OFF
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn starts_dark_single_half_dark_then_one_green_acknowledgement() {
        let mut light = StatusLight::default();
        assert_eq!(light.frame(0, true, false), OFF);
        light.on_link(0, true, 50);
        assert_eq!(light.frame(51, true, false), OFF);
        light.on_link(1, true, 90);
        assert_eq!(light.frame(91, false, false), OFF);
        assert_eq!(light.frame(92, true, false), GREEN);
        assert_eq!(light.frame(333, true, false), OFF);
        assert_eq!(light.frame(999, true, false), OFF);
    }

    #[test]
    fn pairing_pulses_amber_and_goes_dark_when_window_closes() {
        let mut light = StatusLight::default();
        let a = light.frame(0, true, true);
        let b = light.frame(600, true, true);
        assert!(b[0] > a[0] && b[0] > b[1] && b[2] == 0);
        assert_eq!(light.frame(601, true, false), OFF);
    }

    #[test]
    fn active_drop_blinks_twice_but_sleep_and_idle_do_not_warn() {
        let mut light = StatusLight::default();
        light.on_link(0, true, 0);
        light.on_link(1, true, 0);
        light.frame(0, true, false);
        light.on_key(900);
        light.on_link(1, false, 1_000);
        assert_eq!(light.frame(1_000, true, false), RED);
        assert_eq!(light.frame(1_130, true, false), OFF);
        assert_eq!(light.frame(1_260, true, false), RED);
        assert_eq!(light.frame(1_390, true, false), OFF);
        light.on_link(1, true, 2_000);
        light.frame(2_000, true, false);
        light.on_key(2_001);
        light.on_sleep(true);
        light.on_link(1, false, 2_003);
        assert_eq!(light.frame(2_004, true, false), OFF);
        light.on_sleep(false);
        light.on_link(1, true, 3_000);
        light.frame(3_000, true, false);
        light.on_key(3_001);
        light.on_link(1, false, 11_001);
        assert_eq!(light.frame(11_001, true, false), OFF);
    }
}
