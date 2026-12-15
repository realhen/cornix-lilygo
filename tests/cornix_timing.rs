#[path = "../.upstream/rmk/rmk/src/cornix_timing.rs"]
mod timing;
use timing::{Phase, Timing, Tracker};

const ACTIVE: Timing = Timing {
    interval: 12,
    latency: 30,
    timeout: 600,
};
const IDLE: Timing = Timing {
    interval: 16,
    latency: 259,
    timeout: 1100,
};

#[test]
fn submission_without_a_controller_update_is_not_success() {
    let mut link = Tracker::EMPTY;
    assert_eq!(link.observe(IDLE, ACTIVE), Phase::Retry);
    link.begin();
    assert_eq!(link.phase, Phase::Pending);
    link.result(0);
    assert_eq!(link.observe(IDLE, ACTIVE), Phase::Retry);
    assert_eq!(link.observe(ACTIVE, ACTIVE), Phase::Confirmed);
}

#[test]
fn wake_during_idle_procedure_uses_latest_target() {
    let mut link = Tracker::EMPTY;
    link.observe(ACTIVE, IDLE);
    link.begin();
    link.result(0);
    assert_eq!(link.observe(IDLE, ACTIVE), Phase::Retry);
    assert_eq!(link.attempts, 0);
    link.begin();
    link.result(0);
    assert_eq!(link.observe(ACTIVE, ACTIVE), Phase::Confirmed);
    assert_eq!(link.completions, 2);
    assert_eq!(link.observe(IDLE, ACTIVE), Phase::Retry);
}

#[test]
fn failures_are_bounded_and_cannot_block_the_other_half() {
    let mut left = Tracker::EMPTY;
    let mut right = Tracker::EMPTY;
    for i in 1..=8 {
        assert_eq!(left.observe(IDLE, ACTIVE), Phase::Retry);
        left.begin();
        left.result(0x0c);
        assert_eq!(left.attempts, i);
        assert!(left.retry_ms(0) < left.retry_ms(1));
        assert_eq!(right.observe(ACTIVE, ACTIVE), Phase::Confirmed);
    }
    assert_eq!(left.observe(IDLE, ACTIVE), Phase::Exhausted);
    assert_eq!(left.observe(IDLE, IDLE), Phase::Confirmed);
    assert_eq!(left.observe(IDLE, ACTIVE), Phase::Retry);
    assert_eq!(left.attempts, 0);
    assert_eq!(left.failures, 8);
    assert_eq!(right.submissions, 0);
}

#[test]
fn matching_interval_alone_is_insufficient_and_status_is_little_endian() {
    let mut link = Tracker::EMPTY;
    for wrong in [
        Timing {
            latency: 259,
            ..ACTIVE
        },
        Timing {
            timeout: 1100,
            ..ACTIVE
        },
    ] {
        assert_eq!(link.observe(wrong, ACTIVE), Phase::Retry);
    }
    link.begin();
    link.result(0x0c);
    link.observe(ACTIVE, ACTIVE);
    let mut data = [0; 12];
    link.encode(&mut data);
    assert_eq!(data, [12, 0, 30, 0, 88, 2, 1, 1, 1, 0, 1, 12]);
    link.observe(IDLE, IDLE);
    link.encode(&mut data);
    assert_eq!(&data[..6], &[16, 0, 3, 1, 76, 4]);
    Tracker::EMPTY.encode(&mut data);
    assert_eq!(data, [0; 12]);
}
