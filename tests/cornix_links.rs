#[path = "../.upstream/rmk/rmk/src/cornix_links.rs"]
mod links;
use esp32_rmk_dongle_core::{ReceiverStatus, Side};
use links::{Link, Stage, encode, ready};

fn packet(links: [Link; 2], enrolled: u8, now: u64) -> [u8; 32] {
    let mut out = [0; 32];
    out[..2].copy_from_slice(&[2, 0xf0]);
    encode(links, enrolled, (8, 9), now, &mut out);
    out
}

#[test]
fn security_subscription_and_sync_are_distinct() {
    let mut pair = [Link::EMPTY; 2];
    for stage in [
        Stage::Radio,
        Stage::Securing,
        Stage::Discovery,
        Stage::Subscribed,
    ] {
        pair[1].enter(stage);
        pair[1].input(99);
        assert_eq!(pair[1].inputs, 0);
        assert_eq!(ready(pair), 0);
        let secure = matches!(stage, Stage::Discovery | Stage::Subscribed);
        assert_eq!(packet(pair, 3, 100)[6], if secure { 2 } else { 0 });
    }
    pair[1].enter(Stage::Ready);
    pair[1].input(100);
    let b = packet(pair, 3, 401);
    assert_eq!(&b[..12], b"\x02\xf0CNB1\x02\x03\x02\x02\x08\x09");
    assert_eq!(&b[12..22], &[0, 0, 0, 0, 0, 0, 255, 255, 255, 255]);
    assert_eq!(&b[22..], &[5, 0, 1, 0, 0, 0, 45, 1, 0, 0]);
    pair[1].stop(500, 0);
    assert_eq!(&packet(pair, 3, 505)[6..10], &[0, 3, 0, 0]);
    assert_eq!(pair[1].error, 6);
}

#[test]
fn one_failed_slot_does_not_back_off_its_sibling() {
    let mut pair = [Link::EMPTY; 2];
    let mut now = 0;
    for delay in [500, 1000, 2000, 4000, 4000] {
        pair[0].enter(Stage::Securing);
        assert!(!pair[0].available(now));
        pair[0].stop(now, 1);
        assert!(pair[1].available(now));
        assert!(!pair[0].available(now + delay - 1));
        now += delay;
        assert!(pair[0].available(now));
    }
    pair[0].enter(Stage::Ready);
    pair[0].stop(now, 0);
    assert!(pair[0].available(now + 500));
}

#[test]
fn failed_setup_is_diagnosable_and_never_ready() {
    let mut s = Link::EMPTY;
    for (stage, subscribing, reason, expected) in [
        (Stage::Securing, false, 0, 1),
        (Stage::Discovery, false, 0, 2),
        (Stage::Discovery, true, 0, 3),
        (Stage::Discovery, true, 4, 4),
        (Stage::Subscribed, false, 0, 5),
        (Stage::Securing, false, 7, 7),
    ] {
        s.enter(stage);
        if subscribing {
            s.subscribing();
        }
        s.stop(0, reason);
        assert_eq!(s.error, expected);
        assert!(!s.secure());
        assert_eq!(ready([s, s]), 0);
    }
}

#[test]
fn age_and_count_wrap_cannot_be_mistaken_for_no_input() {
    let mut l = Link::EMPTY;
    l.enter(Stage::Ready);
    l.inputs = u32::MAX;
    l.input(0);
    let b = packet([l, Link::EMPTY], 1, u64::MAX);
    assert_eq!(&b[14..22], &[0, 0, 0, 0, 254, 255, 255, 255]);
}

#[test]
fn screen_hides_stale_battery_and_does_not_promise_input_until_ready() {
    let mut status = ReceiverStatus::default();
    status.set_link(Side::Left, true);
    status.set_battery(Side::Left, 90);
    assert_eq!(
        &status.render_session(3, 0)[1],
        b"LEFT  SYNC               "
    );
    assert_eq!(
        &status.render_session(2, 0)[1],
        b"LEFT  NO LINK            "
    );
    let rows = status.render_session(3, 1);
    assert_eq!(rows[1], status.render_text()[1]);
    assert_eq!(&rows[2], b"RIGHT SYNC               ");
}
