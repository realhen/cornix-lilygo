//! Run two actual timing tasks and the receiver's sleep manager on a mock clock.
//! Fake the two HCI connections, controller completion events and the event bus.
#![allow(dead_code)]
use embassy_futures::select::{Either3, select3};
use embassy_sync::{blocking_mutex::raw::CriticalSectionRawMutex as RawMutex, signal::Signal};
use embassy_time::{Duration, MockDriver, Timer, with_timeout};
use std::{
    cell::Cell,
    marker::PhantomData,
    sync::atomic::{AtomicBool, Ordering},
    task::{Context, Waker},
};
macro_rules! info {
    ($($t:tt)*) => {
        ()
    };
}
macro_rules! debug {
    ($($t:tt)*) => {
        ()
    };
}
#[path = "../../.upstream/rmk/rmk/src/sleep.rs"]
mod sleep;
#[path = "../../.upstream/rmk/rmk/src/cornix_timing.rs"]
pub mod timing;
mod cornix_commissioning {
    pub use crate::timing;
    pub mod held {
        use super::super::*;
        pub static DOWN: AtomicBool = AtomicBool::new(false);
        pub fn any_down() -> bool {
            DOWN.load(Ordering::Relaxed)
        }
    }
}
use event::SleepStateEvent;
use sleep::report_activity;
use timing::{Phase, Tracker};
mod state {
    use super::*;
    pub static SLEEPING_STATE: AtomicBool = AtomicBool::new(false);
    pub fn current_sleep_state() -> bool {
        SLEEPING_STATE.load(Ordering::Acquire)
    }
    pub fn active_transport() -> Option<()> {
        Some(())
    }
}
mod event {
    use super::*;
    static BUS: [Signal<RawMutex, bool>; 2] = [const { Signal::new() }; 2];
    static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    pub struct SleepStateEvent(bool);
    pub struct Sub(usize);
    impl SleepStateEvent {
        pub fn new(b: bool) -> Self {
            Self(b)
        }
        pub fn subscriber() -> Sub {
            Sub(NEXT.fetch_add(1, Ordering::Relaxed))
        }
    }
    impl Sub {
        pub async fn next_event(&mut self) -> bool {
            BUS[self.0].wait().await
        }
    }
    pub fn publish_event(ev: SleepStateEvent) {
        for s in &BUS {
            s.signal(ev.0);
        }
    }
}
mod bench {
    pub static READY: std::sync::atomic::AtomicU8 = std::sync::atomic::AtomicU8::new(0);
    pub fn input_ready() -> u8 {
        READY.load(Ordering::Relaxed)
    }
    use super::*;
    pub static RESULTS: std::sync::Mutex<[Tracker; 2]> = std::sync::Mutex::new([Tracker::EMPTY; 2]);
    pub fn record_timing(id: usize, t: Tracker) {
        RESULTS.lock().unwrap()[id] = t;
    }
}
trait Controller {
    type Error;
}
impl Controller for () {
    type Error = ();
}
trait ControllerCmdSync<T> {}
struct LeReadLocalSupportedFeatures;
impl ControllerCmdSync<LeReadLocalSupportedFeatures> for () {}
trait PacketPool {}
impl PacketPool for () {}
enum Error {
    Hci(u8),
    Disconnected,
    Other,
}
enum BleHostError<E> {
    BleHost(Error),
    Controller(E),
}
type TimingSignal = Signal<RawMutex, u8>;
struct Stack<'a, C, P>(PhantomData<&'a (C, P)>);
#[derive(Default, Clone, Copy)]
struct RequestedConnParams {
    min_connection_interval: Duration,
    max_connection_interval: Duration,
    max_latency: u16,
    supervision_timeout: Duration,
}
#[derive(Clone, Copy)]
struct Params {
    conn_interval: Duration,
    peripheral_latency: u16,
    supervision_timeout: Duration,
}
impl From<RequestedConnParams> for Params {
    fn from(v: RequestedConnParams) -> Self {
        assert_eq!(v.min_connection_interval, v.max_connection_interval);
        Self {
            conn_interval: v.min_connection_interval,
            peripheral_latency: v.max_latency,
            supervision_timeout: v.supervision_timeout,
        }
    }
}
struct Connection<'a, P> {
    actual: Cell<Params>,
    pending: Cell<Option<Params>>,
    done: &'a TimingSignal,
    marker: PhantomData<P>,
}
impl<'a, P> Connection<'a, P> {
    fn new(done: &'a TimingSignal) -> Self {
        Self {
            actual: Cell::new(cornix_request(sleep::idle::startup()).into()),
            pending: Cell::new(None),
            done,
            marker: PhantomData,
        }
    }
    fn params(&self) -> Params {
        self.actual.get()
    }
    async fn update_connection_params<C: Controller>(
        &self,
        _: &Stack<'_, C, P>,
        request: &RequestedConnParams,
    ) -> Result<(), BleHostError<C::Error>> {
        if request.min_connection_interval <= Duration::from_micros(12_500) {
            return Err(BleHostError::BleHost(Error::Hci(0x12)));
        }
        assert!(
            self.pending.replace(Some((*request).into())).is_none(),
            "overlapping procedures"
        );
        Ok(())
    }
    fn complete(&self, code: u8, deliver: bool) {
        let params = self.pending.take().expect("missing update request");
        if code == 0 {
            self.actual.set(params);
        }
        if deliver {
            self.done.signal(code);
        }
    }
}
include!(concat!(env!("OUT_DIR"), "/task.rs"));

fn expect(id: usize, phase: Phase, interval: u16) {
    let t = bench::RESULTS.lock().unwrap()[id];
    assert_eq!((t.phase, t.actual.interval), (phase, interval));
    if phase == Phase::Confirmed {
        assert_eq!(t.actual, t.target);
        assert_eq!(t.actual, sleep::idle::timing(state::current_sleep_state()));
    }
}
mod storage {
    pub static FLASH: std::sync::Mutex<(Option<Vec<u8>>, usize, bool)> =
        std::sync::Mutex::new((None, 0, false));
    pub async fn read_user_data(slot: u8) -> Option<Vec<u8>> {
        assert_eq!(slot, 0xe2);
        FLASH.lock().unwrap().0.clone()
    }
    pub static WRITE_ERROR: AtomicBool = AtomicBool::new(false);
    use super::{AtomicBool, Ordering};
    pub async fn store_user_data_checked(slot: u8, record: &[u8]) -> Result<(), ()> {
        assert_eq!(slot, 0xe2);
        if WRITE_ERROR.load(Ordering::Relaxed) {
            return Err(());
        }
        let mut flash = FLASH.lock().unwrap();
        if !flash.2 {
            flash.0 = Some(record.to_vec());
        }
        flash.1 += 1;
        Ok(())
    }
}
fn settings() -> (u8, u16, u8) {
    let mut out = [0; 32];
    sleep::idle::snapshot(&mut out, 0);
    assert_eq!(&out[2..6], b"CNS1");
    assert_eq!((out[7], out[13]), (0, 3));
    let left = u16::from_le_bytes([out[8], out[9]]);
    assert_eq!(
        sleep::idle::countdown(),
        (out[10] == 0).then_some((u16::from(out[6]) * 60, left))
    );
    (out[6], left, out[10])
}
fn change(m: u8, corrupt: bool) -> u8 {
    let mut req = [0; 32];
    req[..6].copy_from_slice(b"\x03\xf0CNS!");
    req[6] = m;
    req[7] = !m;
    req[8..12].copy_from_slice(b"IDLE");
    req[31] = corrupt as u8;
    embassy_futures::block_on(sleep::idle::save(&req))
}

fn set_profile(mode: u8) -> u8 {
    profile_with_custom(mode, [15, 30, 0, 6, 20, 3, 1, 11])
}

fn profile_with_custom(mode: u8, custom: [u8; 8]) -> u8 {
    let mut req = [0; 32];
    let mut status = [0; 32];
    sleep::idle::snapshot(&mut status, 0);
    req[..10].copy_from_slice(b"\x03\xf0CNS!LINK");
    req[10..26].copy_from_slice(&status[14..30]);
    req[26..28].copy_from_slice(&status[28..30]);
    req[12] = mode;
    // Custom profile exercises the earlier balanced settings.
    if mode == 2 {
        req[16..24].copy_from_slice(&custom);
    }
    let mut c = 0xffffu16;
    for &v in &req[10..24] {
        c ^= u16::from(v) << 8;
        for _ in 0..8 {
            c = (c << 1) ^ if c & 0x8000 != 0 { 0x1021 } else { 0 };
        }
    }
    req[24..26].copy_from_slice(&c.to_le_bytes());
    embassy_futures::block_on(sleep::idle::save(&req))
}
fn main() {
    let stack: Stack<'_, (), ()> = Stack(PhantomData);
    let (a, b) = (TimingSignal::new(), TimingSignal::new());
    let (left, right) = (Connection::new(&a), Connection::new(&b));
    let mut run = std::pin::pin!(select3(
        sleep::run_sleep_manager(),
        track_timing(&stack, &left, 0, &a),
        track_timing(&stack, &right, 1, &b)
    ));
    let mut cx = Context::from_waker(Waker::noop());
    let mut advance = |ms| {
        MockDriver::get().advance(Duration::from_millis(ms));
        for _ in 0..4 {
            assert!(run.as_mut().poll(&mut cx).is_pending());
        }
    };
    advance(0);
    // Exercise the shipped dashboard's complete packet range through the real
    // timer codec. Only USB transport, clock and flash are simulated.
    if std::env::args().nth(1).as_deref() == Some("--timer-packets") {
        use std::io::{Read, Write};
        let mut packets = Vec::new();
        std::io::stdin().read_to_end(&mut packets).unwrap();
        assert_eq!(packets.len() % 32, 0);
        for packet in packets.chunks_exact(32) {
            let mut out: [u8; 32] = packet.try_into().unwrap();
            let result = match &packet[..6] {
                b"\x02\xf0CNS?" => 0,
                b"\x03\xf0CNS!" => embassy_futures::block_on(sleep::idle::save(packet)),
                _ => panic!("unexpected packet"),
            };
            advance(0);
            sleep::idle::snapshot(&mut out, result);
            std::io::stdout().write_all(&out).unwrap();
        }
        return;
    }

    // Sleeping during discovery must not change the radio before sync.
    sleep::request_sleep();
    advance(100);
    assert!(state::current_sleep_state());
    assert!(
        bench::RESULTS
            .lock()
            .unwrap()
            .iter()
            .all(|t| t.phase == Phase::Offline)
    );
    report_activity();
    advance(0);
    bench::READY.store(1, Ordering::Relaxed);
    advance(50);
    expect(0, Phase::Confirmed, 12);
    expect(1, Phase::Offline, 0);
    bench::READY.store(3, Ordering::Relaxed);
    advance(50);
    report_activity();
    advance(0);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 12);
    }
    let normal = sleep::idle::timing(false);
    assert_eq!(
        normal,
        timing::Timing {
            interval: 12,
            latency: 49,
            timeout: 300
        }
    );
    assert_eq!(normal, sleep::idle::timing(true));
    assert_eq!(settings(), (5, 300, 0));
    advance(150_001);
    assert_eq!(settings(), (5, 150, 0));
    advance(149_990);
    assert_eq!(settings(), (5, 1, 0));
    report_activity();
    advance(0);
    assert_eq!(settings(), (5, 300, 0));
    for _ in 0..3 {
        advance(300_000);
        assert_eq!(settings(), (5, 0, 1));
        assert!(state::current_sleep_state());
        report_activity();
        advance(0);
        assert!(!state::current_sleep_state());
        assert!(left.pending.get().is_none() && right.pending.get().is_none());
        assert!(
            bench::RESULTS
                .lock()
                .unwrap()
                .iter()
                .all(|t| t.submissions == 0)
        );
    }
    // Exercise the five-minute 15/50 ms custom profile after a settings reload.
    if std::env::args().nth(1).as_deref() == Some("--two-speed") {
        assert_eq!(profile_with_custom(2, [15, 49, 0, 3, 50, 99, 0, 11]), 0);
        let saved = storage::FLASH.lock().unwrap().0.clone();
        embassy_futures::block_on(sleep::idle::load());
        report_activity();
        advance(0);
        cornix_commissioning::held::DOWN.store(true, Ordering::Relaxed);
        advance(300_000);
        assert!(!state::current_sleep_state());
        cornix_commissioning::held::DOWN.store(false, Ordering::Relaxed);
        report_activity();
        advance(0);
        for _ in 0..3 {
            assert_eq!(settings(), (5, 300, 0));
            advance(299_999);
            assert!(!state::current_sleep_state());
            advance(1);
            assert_eq!(settings(), (5, 0, 1));
            assert!(left.pending.get().is_some() && right.pending.get().is_none());
            advance(500);
            assert!(right.pending.get().is_none());
            left.complete(0, true);
            advance(1);
            right.complete(0, true);
            advance(1);
            for (id, half) in [&left, &right].into_iter().enumerate() {
                expect(id, Phase::Confirmed, 40);
                assert_eq!(half.params().peripheral_latency, 99);
                assert_eq!(half.params().supervision_timeout.as_secs(), 11);
            }
            report_activity();
            advance(1);
            for half in [&left, &right] {
                half.complete(0, true);
            }
            advance(1);
            for (id, half) in [&left, &right].into_iter().enumerate() {
                expect(id, Phase::Confirmed, 12);
                assert_eq!(half.params().peripheral_latency, 49);
                assert_eq!(half.params().supervision_timeout.as_secs(), 3);
            }
            assert_eq!(storage::FLASH.lock().unwrap().0, saved);
            report_activity();
            advance(0);
        }
        println!(
            "PASS two links, 3 cycles of 15 ms awake, 50 ms after five minutes, 15 ms on wake"
        );
        return;
    }
    storage::FLASH.lock().unwrap().0 = Some(vec![b'S', 1, 7, !7u8]);
    embassy_futures::block_on(sleep::idle::load());
    assert_eq!(settings().0, 7);
    assert_eq!(set_profile(1), 0);
    advance(2001);
    assert_eq!(settings().0, 30);
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(1);
    assert_eq!(left.params().peripheral_latency, 30);
    advance(1_800_000);
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    expect(0, Phase::Confirmed, 160);
    assert_eq!(right.params().peripheral_latency, 25);
    assert_eq!(right.params().supervision_timeout.as_secs(), 11);
    // Changing profile during sleep should update both links without waking.
    assert_eq!(set_profile(0), 0);
    advance(2001);
    assert_eq!(settings(), (7, 0, 1));
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    expect(1, Phase::Confirmed, 12);
    assert_eq!(set_profile(2), 0);
    report_activity();
    advance(2001);
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    expect(0, Phase::Confirmed, 12);
    assert_eq!(settings(), (5, 300, 0));
    assert_eq!(set_profile(2), 0);
    assert_eq!(storage::FLASH.lock().unwrap().1, 3);
    storage::FLASH.lock().unwrap().1 = 0;
    // The former 7.5 ms update must still fail under this controller model.
    assert!(matches!(
        embassy_futures::block_on(
            left.update_connection_params(&stack, &default_split_conn_params())
        ),
        Err(BleHostError::BleHost(Error::Hci(0x12)))
    ));
    for asleep in [false, true] {
        let p = cornix_link_params(asleep);
        let gap = p.min_connection_interval.as_millis() * (1 + u64::from(p.max_latency));
        assert_eq!(gap, if asleep { 5200 } else { 465 });
        assert!(p.max_latency < 500 && 2 * gap < p.supervision_timeout.as_millis());
        assert!(p.min_connection_interval.as_micros() > 12500);
        assert_eq!(p.min_connection_interval.as_micros() % 1250, 0);
    }
    advance(299_999);
    assert!(!state::current_sleep_state());
    report_activity();
    advance(1);
    advance(299_999);
    assert!(!state::current_sleep_state());
    advance(1);
    for cycle in 0..3 {
        assert!(state::current_sleep_state());
        expect(0, Phase::Pending, 12);
        assert!(right.pending.get().is_none());
        left.complete(0, true);
        advance(0);
        right.complete(0, true);
        advance(1);
        for id in 0..2 {
            expect(id, Phase::Confirmed, 16);
        }
        report_activity();
        advance(1);
        assert!(!state::current_sleep_state());
        if cycle == 0 {
            // The other side must recover even when the first attempt fails on LEFT.
            left.complete(0x0c, true);
            right.complete(0, true);
            advance(1);
            expect(0, Phase::Retry, 16);
            expect(1, Phase::Confirmed, 12);
            advance(125);
            left.complete(0, true);
        } else if cycle == 1 {
            // Never issue overlapping requests while a quiet peer takes time to listen.
            left.complete(0, true);
            for _ in 0..120 {
                advance(250);
            }
            expect(0, Phase::Confirmed, 12);
            expect(1, Phase::Pending, 16);
            right.complete(0, true);
        } else {
            left.complete(0, true);
            // Suppress just the event. The HCI cache still changes. Confirm
            // on the first local check with no duplicate request or error.
            let before = bench::RESULTS.lock().unwrap()[1];
            right.complete(0, false);
            advance(249);
            expect(1, Phase::Pending, 16);
            advance(1);
            expect(1, Phase::Confirmed, 12);
            let after = bench::RESULTS.lock().unwrap()[1];
            assert_eq!(after.submissions, before.submissions);
            assert_eq!(after.failures, before.failures);
            assert_eq!(after.completions, before.completions + 1);
        }
        advance(1);
        for id in 0..2 {
            expect(id, Phase::Confirmed, 12);
        }
        if cycle < 2 {
            advance(300_000);
        }
    }
    // A key arriving before LEFT completes cancels the queued RIGHT slowdown.
    advance(300_000);
    assert!(left.pending.get().is_some() && right.pending.get().is_none());
    report_activity();
    advance(1);
    left.complete(0, true);
    advance(1);
    expect(0, Phase::Pending, 16);
    expect(1, Phase::Confirmed, 12);
    assert!(right.pending.get().is_none());
    left.complete(0, true);
    advance(1);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 12);
    }

    assert_eq!(settings(), (5, 300, 0));
    assert_eq!(change(0, false), 1);
    assert_eq!(change(61, false), 1);
    assert_eq!(change(5, true), 1);
    assert_eq!(change(5, false), 0);
    assert_eq!(storage::FLASH.lock().unwrap().1, 0);
    storage::WRITE_ERROR.store(true, Ordering::Relaxed);
    assert_eq!(change(1, false), 2);
    assert_eq!(settings(), (5, 300, 0));
    storage::WRITE_ERROR.store(false, Ordering::Relaxed);
    storage::FLASH.lock().unwrap().2 = true;
    assert_eq!(change(1, false), 2);
    storage::FLASH.lock().unwrap().2 = false;
    assert_eq!(settings(), (5, 300, 0));
    advance(90_000);
    assert_eq!(change(1, false), 0);
    advance(0);
    assert_eq!(settings(), (1, 60, 0));
    for n in (0..60).rev() {
        advance(1000);
        assert_eq!(settings(), (1, n, (n == 0) as u8));
    }
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 16);
    }
    assert_eq!(change(60, false), 0);
    advance(0);
    assert_eq!(settings(), (60, 0, 1));
    let saved = storage::FLASH.lock().unwrap().0.take();
    storage::FLASH.lock().unwrap().0 = Some(vec![b'S', 1, 60, 0]);
    embassy_futures::block_on(sleep::idle::load());
    assert_eq!(settings(), (5, 0, 1));
    storage::FLASH.lock().unwrap().0 = saved;
    embassy_futures::block_on(sleep::idle::load());
    report_activity();
    advance(0);
    assert_eq!(settings(), (60, 3600, 0));

    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 12);
    }
    // A manual USB sleep request bypasses even the longest timer.
    sleep::request_sleep();
    advance(1);
    assert_eq!(settings(), (60, 0, 1));
    sleep::request_sleep();
    advance(1);
    assert_eq!(settings(), (60, 0, 1));
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 16);
    }
    // 49.7 days of uptime must not wrap the displayed countdown.
    let boundary = (1u64 << 32) - 500;
    let now = embassy_time::Instant::now().as_millis();
    advance(boundary - now);
    report_activity();
    advance(0);
    assert_eq!(settings(), (60, 3600, 0));
    advance(1000);
    assert_eq!(settings(), (60, 3599, 0));
    left.complete(0, true);
    advance(0);
    right.complete(0, true);
    advance(0);
    for id in 0..2 {
        expect(id, Phase::Confirmed, 12);
    }
    // An old 20 ms idle profile must not pass just because the interval matches.
    sleep::request_sleep();
    advance(1);
    left.complete(0, true);
    left.actual.set(sleep_split_conn_params().into());
    advance(0);
    right.complete(0, true);
    advance(1);
    expect(0, Phase::Retry, 16);
    expect(1, Phase::Confirmed, 16);
    advance(125);
    left.complete(0, true);
    advance(1);
    expect(0, Phase::Confirmed, 16);
    assert_eq!(set_profile(1), 0);
    assert_eq!(set_profile(2), 0);
    assert_eq!(settings(), (60, 0, 1));
    assert_eq!(sleep::idle::timing(true).latency, 259);
    println!(
        "PASS: fixed 15/49/3 with zero sleep/wake requests, factory 30 min cycle, migration and remembered custom"
    );
    println!(
        "PASS: balanced 15/20 ms, 465/5200 ms quiet limits, 3 five-minute cycles, delayed/lost updates, retry, legacy rejection, timer storage, USB suspend and clock wrap"
    );
}
