//! Run from the project root with cargo +stable test --manifest-path tests/usb_writer/Cargo.toml --offline --locked.
//! Poll the actual Cornix writer with Embassy's mock clock and channel.
//! Replace the physical HID endpoints with deterministic faults and stalls.
#![cfg(test)]

mod held_test;
use held_test::event;
mod reports;
use reports as hid;
#[path = "../../.upstream/rmk/rmk/src/usb/cornix.rs"]
mod cornix;
#[path = "../../.upstream/rmk/rmk/src/usb/recovery.rs"]
mod recovery;
use embassy_futures::select::{Either, select};
use embassy_sync::{
    blocking_mutex::raw::CriticalSectionRawMutex as RawMutex, channel::Channel, signal::Signal,
};
use embassy_time::{Duration, MockDriver};
use hid::{Mouse, Report, Report::*};
use std::{
    sync::{
        Mutex,
        atomic::{AtomicBool, AtomicU8, Ordering::Relaxed},
    },
    task::{Context, Waker},
};
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum UsbState {
    Disabled,
    Enabled,
    Configured,
    Suspended,
}
mod state {
    use super::*;
    pub static STATE: Mutex<UsbState> = Mutex::new(UsbState::Disabled);
    pub fn set_usb_state(state: UsbState) {
        *STATE.lock().unwrap() = state;
    }
}

fn current_usb_state() -> UsbState {
    *state::STATE.lock().unwrap()
}
static BOOT_MODE: AtomicBool = AtomicBool::new(false);
const REPORT_CHANNEL_SIZE: usize = 16;
static USB_REPORT_CHANNEL: Channel<RawMutex, Report, 16> = Channel::new();
static USB_REMOTE_WAKEUP: Signal<RawMutex, ()> = Signal::new();
static SENT: Mutex<Vec<Report>> = Mutex::new(Vec::new());
const OK: u8 = 0;
const FAIL: u8 = 1;
const STALL: u8 = 2;
static MODE: AtomicU8 = AtomicU8::new(OK);
trait Driver<'d> {}
impl<'d> Driver<'d> for () {}
#[allow(dead_code)]
struct UsbKeyboardWriter<'a, 'd, D: Driver<'d>>(&'a mut D, &'d ());
trait HidWriterTrait {
    async fn write_report(&mut self, r: &Report) -> Result<usize, ()>;
}
impl<'d, D: Driver<'d>> HidWriterTrait for UsbKeyboardWriter<'_, 'd, D> {
    async fn write_report(&mut self, r: &Report) -> Result<usize, ()> {
        assert_eq!(current_usb_state(), UsbState::Configured);
        match MODE.load(Relaxed) {
            FAIL => Err(()),
            STALL => std::future::pending().await,
            _ => {
                SENT.lock().unwrap().push(r.clone());
                Ok(8)
            }
        }
    }
}
fn k(v: u8) -> Report {
    KeyboardReport([v; 8])
}
fn queue(v: u8) {
    USB_REPORT_CHANNEL.try_send(k(v)).unwrap()
}
fn check(expected: &[Report]) {
    let mut sent = SENT.lock().unwrap();
    assert_eq!(sent.as_slice(), expected);
    sent.clear();
}
fn advance(v: u64) {
    MockDriver::get().advance(Duration::from_millis(v))
}
// The mock driver and USB statics are process-global. Exercise a complete
// sequence in one test to avoid concurrent tests racing those singletons.
#[test]
fn interrupted_writes_and_session_changes() {
    use UsbState::*;
    use cornix::{recovery_counters, set_usb_state as state};
    let mut d = ();
    let mut writer = UsbKeyboardWriter(&mut d, &());
    let mut run = std::pin::pin!(writer.run_writer());
    let mut cx = Context::from_waker(Waker::noop());
    let mut poll = || assert!(run.as_mut().poll(&mut cx).is_pending());
    poll();
    state(Enabled);
    poll();
    state(Configured);
    poll();
    state(Suspended);
    queue(4);
    poll();
    assert!(USB_REMOTE_WAKEUP.try_take().is_some());
    advance(3);
    queue(0);
    poll();
    check(&[]);
    assert!(USB_REMOTE_WAKEUP.try_take().is_none());
    advance(50);
    state(Configured);
    poll();
    check(&[k(4), k(0)]);
    println!("PASS quick tap, one wake");
    state(Suspended);
    queue(6);
    poll();
    advance(10);
    queue(0);
    poll();
    advance(500);
    state(Configured);
    poll();
    check(&[k(0)]);
    assert!(USB_REMOTE_WAKEUP.try_take().is_none());
    println!("PASS stale tap omitted, stale wake cleared");
    MODE.store(STALL, Relaxed);
    queue(2);
    poll();
    advance(25);
    poll();
    assert_eq!(recovery_counters(), (1, 0));
    MODE.store(OK, Relaxed);
    queue(0);
    poll();
    check(&[]);
    advance(2);
    poll();
    check(&[k(2), k(0)]);
    assert_eq!(recovery_counters(), (1, 1));
    println!("PASS timeout, backoff, retry then release");
    MODE.store(FAIL, Relaxed);
    queue(0);
    poll();
    MODE.store(OK, Relaxed);
    advance(2);
    poll();
    check(&[k(0)]);
    assert_eq!(recovery_counters(), (2, 2));
    println!("PASS explicit error then release without more keys");
    MODE.store(STALL, Relaxed);
    queue(9);
    poll();
    for _ in 0..REPORT_CHANNEL_SIZE {
        queue(8)
    }
    let before_reset = cornix::session_id();
    state(Enabled);
    state(Configured);
    assert_ne!(before_reset, cornix::session_id());
    queue(7);
    MODE.store(OK, Relaxed);
    poll();
    check(&[k(7)]);
    println!("PASS reset cancels blocked IN and queued input even if already reconfigured");
    state(Suspended);
    queue(4);
    poll();
    queue(2);
    cornix::split_disconnected();
    state(Configured);
    poll();
    check(&[k(2)]);
    println!("PASS one side releases and preserves other half");
    MODE.store(STALL, Relaxed);
    USB_REPORT_CHANNEL.try_send(MediaKeyboardReport(4)).unwrap();
    poll();
    USB_REPORT_CHANNEL
        .try_send(MouseReport(Mouse::default()))
        .unwrap();
    USB_REPORT_CHANNEL.try_send(SystemControlReport(1)).unwrap();
    BOOT_MODE.store(true, Relaxed);
    cornix::protocol_changed();
    MODE.store(OK, Relaxed);
    queue(3);
    poll();
    check(&[k(3)]);
    println!("PASS boot-mode switch cancels composite stall");

    for _ in 0..10 {
        state(Suspended);
        queue(5);
        poll();
        assert!(USB_REMOTE_WAKEUP.try_take().is_some());
        state(Configured);
        state(Suspended);
        poll();
        assert!(USB_REMOTE_WAKEUP.try_take().is_some());
        queue(0);
        state(Configured);
        poll();
        check(&[k(5), k(0)]);
    }
    MODE.store(FAIL, Relaxed);
    queue(8);
    poll();
    state(Suspended);
    state(Configured);
    MODE.store(OK, Relaxed);
    queue(0);
    poll();
    check(&[k(8), k(0)]);
}
