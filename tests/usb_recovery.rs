#[path = "usb_writer/reports.rs"]
mod hid;

#[path = "../.upstream/rmk/rmk/src/usb/recovery.rs"]
mod recovery;
use hid::{Mouse, Report, Report::*};
use recovery::{Action, Pending};

fn keys(modifiers: u8, key: u8) -> Report {
    KeyboardReport([modifiers, 0, key, 0, 0, 0, 0, 0])
}

fn mouse(buttons: u8, delta: i16) -> Report {
    MouseReport(Mouse {
        buttons,
        x: delta,
        y: -delta,
        wheel: delta,
        pan: -delta,
    })
}

fn drain(q: &mut Pending, now: u64) -> Vec<Report> {
    let mut out = Vec::new();
    while let Action::Send { index, .. } = q.next(false, now) {
        out.push(q.report(index).clone());
        q.complete(index, true, now);
    }
    assert_eq!(q.next(false, now), Action::Wait(None));
    out
}

#[test]
fn short_suspend_wakes_once_and_replays_press_then_release_in_order() {
    let mut q = Pending::new(7, 0);
    assert_eq!(q.next(true, 10), Action::Wait(None));
    q.push(keys(2, 4), 11);
    assert_eq!(q.next(true, 11), Action::Wake);
    q.push(mouse(1, 3), 19);
    q.push(keys(0, 0), 20);
    q.push(mouse(0, 0), 21);
    assert_eq!(q.next(true, 21), Action::Wait(None));
    assert!(q.buffered());
    q.synchronize(0, false, 510);
    assert_eq!(
        drain(&mut q, 510),
        [keys(2, 4), mouse(1, 3), keys(0, 0), mouse(0, 0)]
    );
    assert!(!q.buffered());
}

#[test]
fn slow_resume_keeps_final_absolute_state_without_old_taps_or_motion() {
    let mut q = Pending::new(0, 0);
    for report in [
        keys(2, 4),
        MediaKeyboardReport(1),
        keys(2, 0),
        mouse(2, 80),
        SystemControlReport(2),
        MediaKeyboardReport(0),
        SystemControlReport(0),
    ] {
        q.push(report, 10);
    }
    assert_eq!(q.next(true, 12), Action::Wake);
    q.synchronize(0, false, 510);
    assert_eq!(
        drain(&mut q, 510),
        [
            keys(2, 0),
            mouse(2, 0),
            MediaKeyboardReport(0),
            SystemControlReport(0)
        ]
    );
}

#[test]
fn reset_and_rapid_reconfiguration_purge_retry_and_all_pending_input() {
    let mut q = Pending::new(0, 0);
    q.push(keys(2, 4), 10);
    q.complete(0, false, 10);
    q.push(mouse(1, 0), 10);
    assert_eq!(q.next(true, 10), Action::Wake);
    q.change_session(2, 0);
    assert_eq!(q.next(false, 11), Action::Wait(None));
    assert!(!q.buffered());
    q.push(keys(0, 6), 11);
    assert_eq!(drain(&mut q, 11), [keys(0, 6)]);
}

#[test]
fn transient_fault_retries_front_without_overtaking_or_losing_release() {
    let mut q = Pending::new(1, 0);
    q.push(keys(2, 4), 1);
    q.complete(0, false, 2);
    q.push(mouse(1, 3), 2);
    q.push(keys(0, 0), 2);
    assert_eq!(q.next(false, 3), Action::Wait(Some(4)));
    assert_eq!(
        q.next(false, 4),
        Action::Send {
            index: 0,
            retry: true
        }
    );
    assert_eq!(drain(&mut q, 4), [keys(2, 4), mouse(1, 3), keys(0, 0)]);
}

#[test]
fn persistent_failure_keeps_retrying_release_without_needing_another_key() {
    let mut q = Pending::new(0, 0);
    q.push(keys(2, 4), 0);
    q.push(keys(0, 0), 0);
    let mut now = 0;
    for i in 1..=400 {
        q.complete(0, false, now);
        let Action::Wait(Some(deadline)) = q.next(false, now) else {
            panic!()
        };
        assert!((2..=64).contains(&(deadline - now)));
        now = deadline;
        if i >= 4 {
            assert_eq!(q.report(0), &keys(0, 0));
        }
        assert_eq!(
            q.next(false, now),
            Action::Send {
                index: 0,
                retry: true
            }
        );
    }
    assert_eq!(drain(&mut q, now), [keys(0, 0)]);
}

#[test]
fn stalled_composite_endpoint_does_not_strand_keyboard_release_or_mouse_buttons() {
    let mut q = Pending::new(0, 0);
    q.push(mouse(1, 5), 0);
    q.push(keys(0, 0), 1);
    for now in [2, 4, 8, 16] {
        q.complete(0, false, now);
    }
    assert_eq!(
        q.next(false, 17),
        Action::Send {
            index: 1,
            retry: false
        }
    );
    q.complete(1, true, 17);
    q.push(mouse(0, 5), 18);
    assert_eq!(drain(&mut q, 32), [mouse(0, 0)]);
}

#[test]
fn boot_protocol_discards_composite_on_transition_and_keeps_keyboard_fifo() {
    let mut q = Pending::new(0, 0);
    q.push(mouse(1, 5), 10);
    q.complete(0, false, 10);
    q.push(keys(0, 4), 11);
    q.push(MediaKeyboardReport(1), 11);
    q.push(keys(0, 0), 11);
    q.synchronize(0, true, 11);
    assert_eq!(drain(&mut q, 11), [keys(0, 4), keys(0, 0)]);
}

#[test]
fn right_disconnect_preserves_left_shift_then_left_disconnect_releases_it() {
    let mut q = Pending::new(0, 0);
    q.push(keys(2, 4), 0);
    q.push(keys(2, 0), 1);
    q.synchronize(1, false, 2);
    assert_eq!(drain(&mut q, 2), [keys(2, 0)]);
    q.push(keys(0, 0), 3);
    q.complete(0, false, 3);
    q.synchronize(2, false, 4);
    assert_eq!(drain(&mut q, 5), [keys(0, 0)]);
}

#[test]
fn sustained_pressure_compacts_and_preserves_each_final_release() {
    let mut q = Pending::new(0, 0);
    for _ in 0..500 {
        for report in [
            keys(2, 4),
            mouse(1, 5),
            MediaKeyboardReport(1),
            SystemControlReport(1),
            keys(0, 0),
            mouse(0, 9),
            MediaKeyboardReport(0),
            SystemControlReport(0),
        ] {
            q.push(report, 1);
        }
    }
    assert_eq!(
        drain(&mut q, 2),
        [
            keys(0, 0),
            mouse(0, 0),
            MediaKeyboardReport(0),
            SystemControlReport(0)
        ]
    );
}
