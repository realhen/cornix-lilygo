#![no_std]

pub mod history;
pub mod trial;

pub const WIDTH: usize = 160;
pub const HEIGHT: usize = 80;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Side {
    Left,
    Right,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Peer {
    pub connected: bool,
    pub battery_percent: Option<u8>,
}

#[derive(Debug, Default)]
pub struct ReceiverStatus {
    peers: [Peer; 2],
    pub layer: u8,
    pub usb_ready: bool,
    pub sleeping: bool,
    pub pairing_seconds: u8,
}

impl Side {
    fn index(self) -> usize {
        match self {
            Self::Left => 0,
            Self::Right => 1,
        }
    }
}

impl ReceiverStatus {
    pub fn peer(&self, side: Side) -> Peer {
        self.peers[side.index()]
    }

    /// The caller maps each split connection to a side.
    /// A transport may reconnect the same unit with a new connection epoch.
    pub fn set_link(&mut self, side: Side, connected: bool) {
        let peer = &mut self.peers[side.index()];
        if !connected || !peer.connected {
            peer.battery_percent = None;
        }
        peer.connected = connected;
    }

    pub fn clear_battery(&mut self, side: Side) {
        self.peers[side.index()].battery_percent = None;
    }

    pub fn set_battery(&mut self, side: Side, percent: u8) {
        let peer = &mut self.peers[side.index()];
        if peer.connected && percent <= 100 {
            peer.battery_percent = Some(percent);
        }
    }

    /// The radio may connect before encryption and ATT setup finish.
    pub fn render_session(&self, radio: u8, ready: u8) -> [[u8; 25]; 4] {
        let mut rows = self.render_text();
        for id in 0..2 {
            if ready & (1 << id) == 0 {
                let line = &mut rows[id + 1];
                line[6..].fill(b' ');
                let label = if radio & (1 << id) != 0 { b"SYNC   " } else { b"NO LINK" };
                put(line, 6, label);
            }
        }
        rows
    }

    pub fn render_text(&self) -> [[u8; 25]; 4] {
        let mut out = [[b' '; 25]; 4];
        put(&mut out[0], 0, b"CORNIX LP");
        put(
            &mut out[0],
            19,
            if self.usb_ready { b"USB OK" } else { b"USB --" },
        );
        for (row, side, title) in [(1, Side::Left, b"LEFT  "), (2, Side::Right, b"RIGHT ")] {
            let p = self.peer(side);
            put(&mut out[row], 0, title);
            put(
                &mut out[row],
                6,
                if p.connected { b"LINKED " } else { b"NO LINK" },
            );
            if let Some(percent) = p.battery_percent {
                let digits = if percent >= 100 {
                    3
                } else if percent >= 10 {
                    2
                } else {
                    1
                };
                let end = number(&mut out[row], 24 - digits, percent);
                out[row][end] = b'%';
            } else if p.connected {
                put(&mut out[row], 23, b"--");
            }
        }
        if self.pairing_seconds > 0 {
            put(&mut out[3], 0, b"PAIRING ");
            let end = number(&mut out[3], 8, self.pairing_seconds);
            out[3][end] = b'S';
        } else if self.sleeping {
            put(&mut out[3], 0, b"SLEEP");
        } else {
            out[3][0] = b'L';
            let end = number(&mut out[3], 1, self.layer);
            match self.layer {
                0 => put(&mut out[3], end, b" BASE"),
                1 => put(&mut out[3], end, b" NAV"),
                _ => {}
            }
        }
        out
    }
}

fn put(line: &mut [u8; 25], pos: usize, value: &[u8]) {
    line[pos..pos + value.len()].copy_from_slice(value);
}

fn number(line: &mut [u8; 25], mut pos: usize, value: u8) -> usize {
    if value >= 100 {
        line[pos] = b'0' + value / 100;
        pos += 1;
    }
    if value >= 10 {
        line[pos] = b'0' + value / 10 % 10;
        pos += 1;
    }
    line[pos] = b'0' + value % 10;
    pos + 1
}

#[derive(Debug, PartialEq, Eq)]
pub enum ButtonAction {
    NextScreen,
    Pair,
}

/// Ignore BOOT held during startup. A tap ends on release and a long hold
/// fires once while pressed. Releasing an interrupted pairing hold does neither.
#[derive(Default)]
pub struct PairButton {
    armed: bool,
    down_at_ms: Option<u64>,
    released_at_ms: Option<u64>,
}

impl PairButton {
    const TAP_LIMIT_MS: u64 = 600;

    pub fn pairing_prompt(&self, now_ms: u64) -> bool {
        self.armed
            && self
                .down_at_ms
                .is_some_and(|start| now_ms.saturating_sub(start) >= Self::TAP_LIMIT_MS)
    }

    pub fn observe(&mut self, low: bool, now_ms: u64) -> Option<ButtonAction> {
        if !low {
            self.armed = true;
            if let Some(start) = self.down_at_ms.take() {
                self.released_at_ms = Some(now_ms);
                if now_ms.saturating_sub(start) < Self::TAP_LIMIT_MS {
                    return Some(ButtonAction::NextScreen);
                }
            }
        } else if self.armed {
            if self
                .released_at_ms
                .is_some_and(|end| now_ms.saturating_sub(end) < 80)
            {
                return None;
            }
            let start = *self.down_at_ms.get_or_insert(now_ms);
            if now_ms.saturating_sub(start) >= 3000 {
                self.armed = false;
                return Some(ButtonAction::Pair);
            }
        }
        None
    }
}

/// Matrix-only helper. The live receiver tracks both keys and encoders in
/// the split session, where disconnect cleanup can use ordered publication.
#[derive(Default)]
pub struct HeldKeys([u8; 8]);

impl HeldKeys {
    pub fn observe(&mut self, row: u8, col: u8, down: bool) {
        if col < 7
            && let Some(bits) = self.0.get_mut(row as usize)
        {
            if down {
                *bits |= 1 << col;
            } else {
                *bits &= !(1 << col);
            }
        }
    }

    pub fn release_half(&mut self, half: usize, mut release: impl FnMut(u8, u8)) {
        let first = match half {
            0 => 0,
            1 => 4,
            _ => return,
        };
        for row in first..first + 4 {
            let bits = core::mem::take(&mut self.0[row]);
            for col in 0..7 {
                if bits & (1 << col) != 0 {
                    release(row as u8, col);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_battery_is_attributed_to_its_own_link() {
        let mut s = ReceiverStatus::default();
        s.set_link(Side::Left, true);
        s.set_link(Side::Right, true);
        s.set_battery(Side::Left, 75);
        s.set_battery(Side::Right, 100);
        let lines = s.render_text();
        assert!(lines[1].starts_with(b"LEFT  LINKED"));
        assert!(lines[1].ends_with(b"75%"));
        assert!(lines[2].starts_with(b"RIGHT LINKED"));
        assert!(lines[2].ends_with(b"100%"));
    }

    #[test]
    fn dropped_half_does_not_show_stale_battery_or_affect_other_half() {
        let mut s = ReceiverStatus::default();
        for side in [Side::Left, Side::Right] {
            s.set_link(side, true);
            s.set_battery(side, 60);
        }
        s.set_link(Side::Right, false);
        s.set_battery(Side::Right, 99);
        assert_eq!(s.peer(Side::Right), Peer::default());
        assert_eq!(s.peer(Side::Left).battery_percent, Some(60));
        s.set_link(Side::Right, true);
        assert_eq!(s.peer(Side::Right).battery_percent, None);
    }

    #[test]
    fn disconnected_row_has_no_battery() {
        let mut s = ReceiverStatus::default();
        s.set_link(Side::Left, true);
        let lines = s.render_text();
        assert!(lines[1].ends_with(b"--")); // Connected, waiting for its first reading.
        assert!(lines[2].starts_with(b"RIGHT NO LINK"));
        assert!(lines[2][13..].iter().all(|&b| b == b' '));
    }

    #[test]
    fn rejects_out_of_range_battery_data() {
        let mut s = ReceiverStatus::default();
        s.set_link(Side::Left, true);
        s.set_battery(Side::Left, 0);
        s.set_battery(Side::Left, 101);
        assert_eq!(s.peer(Side::Left).battery_percent, Some(0));
    }

    #[test]
    fn layout_fits_lilygo_at_6_by_8_pixel_cell_size() {
        let lines = ReceiverStatus::default().render_text();
        assert!(lines.iter().all(|line| line.len() * 6 <= WIDTH));
        assert!(lines.len() * 8 <= HEIGHT);
    }
    #[test]
    fn releases_only_held_positions_on_disconnected_half_once() {
        let mut held = HeldKeys::default();
        held.observe(0, 1, true);
        held.observe(4, 2, true);
        held.observe(5, 1, true);
        held.observe(5, 1, false);
        held.observe(7, 6, true);
        held.observe(9, 0, true);
        held.observe(7, 7, true);
        let mut released = [(0, 0); 3];
        let mut index = 0;
        let mut record = |r, c| {
            released[index] = (r, c);
            index += 1;
        };
        held.release_half(99, &mut record);
        held.release_half(1, &mut record);
        held.release_half(1, &mut record);
        held.release_half(0, &mut record);
        assert_eq!(index, 3);
        assert_eq!(released, [(4, 2), (7, 6), (0, 1)]);
    }
    #[test]
    fn pairing_requires_a_full_press_after_boot_and_fires_once() {
        let mut b = PairButton::default();
        assert_eq!(b.observe(true, 0), None);
        assert_eq!(b.observe(true, 4000), None);
        assert_eq!(b.observe(false, 5000), None);
        assert_eq!(b.observe(true, 6000), None);
        assert!(b.pairing_prompt(6600));
        assert_eq!(b.observe(false, 7000), None);
        assert_eq!(b.observe(true, 7300), None);
        assert_eq!(b.observe(true, 10299), None);
        assert!(b.pairing_prompt(10299));
        assert_eq!(b.observe(true, 10300), Some(ButtonAction::Pair));
        assert!(!b.pairing_prompt(10300));
        assert_eq!(b.observe(true, 16000), None);
        assert_eq!(b.observe(false, 16100), None);
        assert_eq!(b.observe(true, 16140), None);
        assert_eq!(b.observe(false, 16180), None);
        assert_eq!(b.observe(true, 16300), None);
        assert_eq!(b.observe(true, 19300), Some(ButtonAction::Pair));
    }

    #[test]
    fn short_taps_cycle_once_and_cancelled_holds_never_cycle() {
        let mut b = PairButton::default();
        assert_eq!(b.observe(false, 0), None);
        assert_eq!(b.observe(true, 40), None);
        assert!(!b.pairing_prompt(80));
        assert_eq!(b.observe(false, 120), Some(ButtonAction::NextScreen));
        assert_eq!(b.observe(true, 160), None);
        assert_eq!(b.observe(false, 200), None);
        assert_eq!(b.observe(true, 280), None);
        assert_eq!(b.observe(false, 879), Some(ButtonAction::NextScreen));
        assert_eq!(b.observe(true, 1000), None);
        assert_eq!(b.observe(false, 1600), None);
        assert_eq!(b.observe(true, 1800), None);
        assert_eq!(b.observe(false, 4799), None);
    }

    #[test]
    fn countdown_uses_existing_footer_space() {
        let status = ReceiverStatus {
            pairing_seconds: 30,
            ..Default::default()
        };
        assert!(status.render_text()[3].starts_with(b"PAIRING 30S"));
    }
}

pub mod status_light;
