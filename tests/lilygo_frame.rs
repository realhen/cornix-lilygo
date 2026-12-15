#[path = "../firmware/receiver/src/frame.rs"]
mod frame;
#[path = "../firmware/receiver/src/glyphs.rs"]
mod glyphs;

use esp32_rmk_dongle_core::{HEIGHT, ReceiverStatus, Side, WIDTH};

fn render(status: &ReceiverStatus) -> Vec<u8> {
    render_timer(status, None)
}

fn render_timer(status: &ReceiverStatus, timer: Option<frame::Countdown>) -> Vec<u8> {
    render_theme(status, timer, frame::Theme::default())
}

fn render_theme(
    status: &ReceiverStatus,
    timer: Option<frame::Countdown>,
    theme: frame::Theme,
) -> Vec<u8> {
    let lines = status.render_text();
    let mut pixels = Vec::new();
    for y in 0..HEIGHT {
        let mut row = [0x55; WIDTH * 2];
        let mut other = [0xaa; WIDTH * 2];
        frame::render_row(&lines, timer, theme, y, &mut row);
        frame::render_row(&lines, timer, theme, y, &mut other);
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
        let classic = frame::Theme::load(Some(&[b'T', 5, !5]));
        render_theme(s, None, classic)
            .into_iter()
            .fold(0xcbf29ce484222325u64, |h, b| {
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

#[test]
fn sleep_dial_keeps_the_original_layout_and_counts_down() {
    use frame::{Countdown, FOOTER_Y};
    let mut s = ReceiverStatus::default();
    s.set_link(Side::Left, true);
    s.set_link(Side::Right, true);
    s.set_battery(Side::Left, 100);
    s.set_battery(Side::Right, 9);
    let old = render(&s);
    let pixels = |total, left| {
        let timer = Countdown::for_footer(Some((total, left)), 3, &s.render_text()[3]);
        render_timer(&s, timer)
    };
    let full = pixels(300, 300);
    let half = pixels(300, 150);
    let empty = pixels(300, 0);
    let get = |frame: &[u8], x: usize, y: usize| {
        let pos = 2 * (y * WIDTH + x);
        u16::from_be_bytes([frame[pos], frame[pos + 1]])
    };
    let mint = get(&full, 113, 67);
    let edge = get(&full, 8, 17);
    assert_ne!(mint, edge);
    let mut lit = [0; 3];
    for y in 0..HEIGHT {
        for x in 0..WIDTH {
            for (i, image) in [&full, &half, &empty].iter().enumerate() {
                let p = get(image, x, y);
                if y < FOOTER_Y || !(107..152).contains(&x) {
                    assert_eq!(p, get(&old, x, y));
                } else if x < 119 && p == mint {
                    lit[i] += 1;
                }
            }
        }
    }
    assert_eq!(lit, [60, 30, 0]);
    assert_eq!(get(&half, 118, 72), mint);
    assert_eq!(get(&half, 107, 72), edge);
    assert_eq!(get(&pixels(60, 31), 113, 67), mint);
    let last = pixels(60, 30);
    let amber = get(&last, 113, 67);
    assert_ne!(amber, mint);
    assert_ne!(amber, edge);
    assert_eq!(get(&last, 136, 71), amber);
    assert_eq!(get(&pixels(3600, 1), 113, 67), amber);
    assert_ne!(pixels(3600, 3600), full);
    assert_ne!(pixels(300, 299), full);
}

#[test]
fn sleep_dial_yields_to_prompts_and_waits_for_a_ready_half() {
    use frame::Countdown;
    let mut s = ReceiverStatus::default();
    let timer = Some((300, 240));
    let show = |s: &ReceiverStatus, ready| Countdown::for_footer(timer, ready, &s.render_text()[3]);
    assert_eq!(show(&s, 0), None);
    assert_eq!(Countdown::for_footer(None, 3, &s.render_text()[3]), None);
    assert!(show(&s, 1).is_some());
    s.layer = 1;
    assert!(show(&s, 2).is_some());
    assert_eq!(
        Countdown::for_footer(timer, 1, b"HOLD TO PAIR             "),
        None
    );
    s.sleeping = true;
    assert_eq!(show(&s, 3), None);
    s.pairing_seconds = 30;
    assert_eq!(show(&s, 3), None);
}

#[test]
fn tap_cycle_is_distinct_wraps_and_remembers_only_the_final_choice() {
    use esp32_rmk_dongle_core::{ButtonAction, PairButton};
    use frame::{Theme, ThemePicker};
    let mut picker = ThemePicker::default();
    assert!(!picker.loaded());
    picker.restore(None);
    assert!(picker.loaded());
    assert_eq!(picker.take_save(999), None);
    let mut b = PairButton::default();
    let mut s = ReceiverStatus::default();
    s.set_link(Side::Left, true);
    s.set_battery(Side::Left, 100);
    let timer = frame::Countdown::for_footer(Some((300, 12)), 1, &s.render_text()[3]);
    let mut seen = Vec::new();
    assert_eq!(b.observe(false, 0), None);
    for i in 0..6 {
        let pixels = render_theme(&s, timer, picker.current);
        assert!(!seen.contains(&pixels));
        seen.push(pixels);
        assert_eq!(b.observe(true, i * 240 + 80), None);
        let t = i * 240 + 160;
        assert_eq!(b.observe(false, t), Some(ButtonAction::NextTheme));
        picker.cycle(t);
        assert_eq!(picker.take_save(t + 40), None);
    }
    assert_eq!(picker.current, Theme::default());
    assert_eq!(picker.take_save(4000), None);
    picker.cycle(4100);
    picker.cycle(4500);
    assert_eq!(picker.take_save(6499), None);
    let record = picker.take_save(6500).unwrap();
    assert_eq!(picker.take_save(8500), None);
    let mut reboot = ThemePicker::default();
    reboot.restore(Some(&record));
    assert_eq!(reboot.current, Theme::default().next().next());
    assert_eq!(reboot.take_save(9000), None);
    for corrupt in [
        &[b'T', 6, !6][..],
        &[b'T', 3, 1],
        &[b'?', 2, !2],
        &[b'T', 2],
    ] {
        assert_eq!(Theme::load(Some(corrupt)), Theme::default());
    }
}
