#[path = "../firmware/receiver/src/frame.rs"]
mod frame;
#[path = "../firmware/receiver/src/glyphs.rs"]
mod glyphs;

use cornix_receiver_core::{HEIGHT, ReceiverStatus, Side, WIDTH};

fn render(status: &ReceiverStatus) -> Vec<u8> {
    let lines = status.render_text();
    let mut pixels = Vec::new();
    for y in 0..HEIGHT {
        let mut row = [0x55; WIDTH * 2];
        let mut other = [0xaa; WIDTH * 2];
        frame::render_row(&lines, y, &mut row);
        frame::render_row(&lines, y, &mut other);
        assert_eq!(row, other, "unwritten bytes at y={y}");
        pixels.extend(row);
    }
    assert_eq!(pixels.len(), 160 * 80 * 2);
    pixels
}

#[test]
fn matches_dots_unified_design_in_rgb565() {
    // FNV-1a over big-endian RGB565 of each original Python mockup canvas.
    let hash = |s: &ReceiverStatus| {
        render(s).into_iter().fold(0xcbf29ce484222325u64, |h, b| {
            (h ^ b as u64).wrapping_mul(0x100000001b3)
        })
    };
    let mut s = ReceiverStatus::default();
    s.layer = 1;
    s.usb_ready = true;
    assert_eq!(hash(&s), 0x4a52b28f205ace68);
    s.set_link(Side::Left, true);
    s.set_battery(Side::Left, 75);
    assert_eq!(hash(&s), 0x1470c7451ae433e8);
    s.set_link(Side::Right, true);
    s.set_battery(Side::Right, 92);
    assert_eq!(hash(&s), 0xc4597d09c549661a);
}

#[test]
fn full_battery_sleep_and_enrollment_do_not_overlap() {
    let mut s = ReceiverStatus::default();
    s.set_link(Side::Right, true);
    let pending = render(&s);
    s.set_battery(Side::Right, 100);
    let awake = render(&s);
    assert_ne!(awake, pending);
    s.sleeping = true;
    assert!(s.render_text()[3].starts_with(b"SLEEP"));
    let asleep = render(&s);
    s.pairing_seconds = 30;
    assert!(s.render_text()[3].starts_with(b"PAIRING 30S"));
    let pairing = render(&s);
    let footer = 70 * WIDTH * 2;
    assert_eq!(awake[..footer], asleep[..footer]);
    assert_eq!(awake[..footer], pairing[..footer]);
    assert_ne!(awake[footer..], asleep[footer..]);
    assert_ne!(asleep[footer..], pairing[footer..]);
}
