#[path = "../.upstream/rmk/rmk/src/cornix_power.rs"]
mod power;
use power::*;

#[test]
fn estimates_are_monotonic_and_bounded() {
    assert_eq!(percent(3000), 0);
    assert_eq!(percent(4300), 100);
    for mv in 2500..4600 {
        assert!(percent(mv) <= percent(mv + 1));
    }
    assert_eq!(percent(4110), 93);
    assert_eq!(STALE_SECONDS, 95);
}

#[test]
fn exposes_raw_spike_but_filters_level_and_tracks_real_changes() {
    let mut g = Gauge::new();
    let first = g.sample(4110, 0, 0).unwrap();
    for raw in [4116, 4092, 4122, 4104, 4110, 4110, 3850, 4110, 4110] {
        let r = g.sample(raw, 0, 0).unwrap();
        assert_eq!(r.raw, raw);
        assert_eq!(r.level, first.level);
        assert_eq!(Reading::decode(r.encode()), Some(r));
    }
    for _ in 0..6 {
        g.sample(3800, 0, 0);
    }
    assert!(g.sample(3800, 0, 0).unwrap().level < 45);
    assert!(g.sample(3450, 0, 0).unwrap().level < 5);
}

#[test]
fn power_edges_calibration_and_invalid_data() {
    let mut g = Gauge::new();
    g.sample(3700, 0, 0);
    let a = g.sample(4100, USB | CHARGING, 10).unwrap();
    assert_eq!((a.raw, a.filtered, a.level), (4100, 4110, 93));
    let b = g.sample(4100, USB, -80).unwrap();
    assert_eq!((b.filtered, b.level), (4020, 82));
    assert_eq!(g.sample(3990, 0, 0).unwrap().filtered, 3990);
    for (raw, flags, offset) in [(0, 1, 0), (5000, 1, 0), (3900, 8, 0), (3700, 0, 101)] {
        assert!(g.sample(raw, flags, offset).is_none());
    }
    for (pos, bad) in [(1, 0), (3, 0), (4, 101), (5, 4)] {
        let mut p = a.encode();
        p[pos] = bad;
        assert_eq!(Reading::decode(p), None);
    }
}

#[path = "../.upstream/rmk/rmk/src/cornix_health.rs"]
mod health;

#[test]
fn report_expires_and_loss_is_distinct_from_failed_setup() {
    let mut h = health::Health::EMPTY;
    let r = Gauge::new().sample(4110, 3, 0).unwrap();
    h.sample = Some((500, r));
    assert_eq!(h.current(95499), Some(r));
    assert_eq!(h.current(95500), None);
    let mut data = [0; 13];
    h.encode(35500, &mut data);
    assert_eq!(data[..6], r.encode());
    assert_eq!(data[6], 35);
    h.change = Some((120000, true));
    h.exit = 1;
    h.hci = 8;
    h.stop(122000, true, true, true);
    assert_eq!(h.current(122001), None);
    h.stop(122100, false, false, false);
    h.encode(127000, &mut data);
    assert_eq!(data, [0, 0, 0, 0, 255, 0, 255, 1, 0, 27, 8, 5, 0]);
    h.exit = 2;
    h.change = Some((128000, false));
    h.stop(130000, true, false, false);
    assert_eq!((h.losses, h.reason, h.detail), (2, 0, 36));
    h.change = Some((131000, true));
    h.stop(151000, true, true, false);
    assert_eq!(h.detail, 1);
}
