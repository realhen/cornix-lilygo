//! Feed the production Cornix handoff and disconnect code a cancellable event bus.
use embassy_futures::block_on;
use event::{Direction::*, EVENTS, KeyboardEvent as Key, PAUSED};
use std::sync::atomic::Ordering::Relaxed;

pub(crate) mod event {
    use std::sync::{
        Mutex,
        atomic::{AtomicBool, Ordering::Relaxed},
    };
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub enum Direction {
        Clockwise,
        CounterClockwise,
        None,
    }
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub struct Pos {
        pub row: u8,
        pub col: u8,
    }
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub struct Knob {
        pub id: u8,
        pub direction: Direction,
    }
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub enum KeyboardEventSource {
        Key(Pos),
        RotaryEncoder(Knob),
        Other,
    }
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub struct KeyboardEvent {
        pub source: KeyboardEventSource,
        pub pressed: bool,
    }
    impl KeyboardEvent {
        pub fn key(row: u8, col: u8, pressed: bool) -> Self {
            Self {
                source: KeyboardEventSource::Key(Pos { row, col }),
                pressed,
            }
        }
        pub fn rotary_encoder(id: u8, direction: Direction, pressed: bool) -> Self {
            Self {
                source: KeyboardEventSource::RotaryEncoder(Knob { id, direction }),
                pressed,
            }
        }
    }
    pub static PAUSED: AtomicBool = AtomicBool::new(false);
    pub static EVENTS: Mutex<Vec<KeyboardEvent>> = Mutex::new(Vec::new());
    pub async fn publish_event_async(event: KeyboardEvent) {
        if PAUSED.load(Relaxed) {
            core::future::pending::<()>().await;
        }
        EVENTS.lock().unwrap().push(event);
    }
}

#[path = "../../.upstream/rmk/rmk/src/cornix_held.rs"]
mod held;

fn cancelled(f: impl Future) {
    PAUSED.store(true, Relaxed);
    let mut task = std::pin::pin!(f);
    assert!(
        task.as_mut()
            .poll(&mut std::task::Context::from_waker(std::task::Waker::noop()))
            .is_pending()
    );
    PAUSED.store(false, Relaxed);
}
fn take() -> Vec<Key> {
    std::mem::take(&mut *EVENTS.lock().unwrap())
}

#[test]
fn releases_only_delivered_positions_and_knobs_on_the_lost_side() {
    block_on(async {
        use held::{forward, release};
        assert!(!held::any_down());
        assert!(forward(0, Key::key(0, 1, true)).await);
        assert!(forward(1, Key::key(4, 2, true)).await);
        assert!(forward(1, Key::key(5, 1, true)).await);
        assert!(forward(1, Key::key(5, 1, false)).await);
        assert!(forward(1, Key::key(7, 6, true)).await);
        assert!(!forward(1, Key::key(0, 1, true)).await);
        assert!(!forward(1, Key::key(7, 7, true)).await);
        assert!(!forward(1, Key::key(7, 6, true)).await);
        assert!(!forward(1, Key::rotary_encoder(0, Clockwise, true)).await);
        assert!(!forward(1, Key::rotary_encoder(1, None, true)).await);
        assert!(
            !forward(
                1,
                Key {
                    source: event::KeyboardEventSource::Other,
                    pressed: true
                }
            )
            .await
        );
        assert!(forward(1, Key::rotary_encoder(1, Clockwise, true)).await);
        assert!(forward(0, Key::rotary_encoder(0, CounterClockwise, true)).await);
        assert_eq!(take().len(), 7);
        cancelled(forward(1, Key::key(6, 2, true)));
        cancelled(forward(1, Key::key(4, 2, false)));
        cancelled(release(1));
        release(99).await;
        release(1).await;
        release(1).await;
        assert_eq!(
            take(),
            [
                Key::key(4, 2, false),
                Key::key(7, 6, false),
                Key::rotary_encoder(1, Clockwise, false)
            ]
        );
        assert!(!forward(1, Key::key(4, 2, false)).await);
        release(0).await;
        assert_eq!(
            take(),
            [
                Key::key(0, 1, false),
                Key::rotary_encoder(0, CounterClockwise, false)
            ]
        );
        for side in 0..2 {
            for row in 0..4 {
                for col in 0..7 {
                    assert!(forward(side, Key::key(side as u8 * 4 + row, col, true)).await);
                }
            }
        }
        let presses = take();
        assert_eq!(presses.len(), 56);
        assert!(held::any_down());
        release(0).await;
        assert!(held::any_down());
        release(1).await;
        assert!(!held::any_down());
        assert_eq!(
            take(),
            presses
                .into_iter()
                .map(|x| Key {
                    pressed: false,
                    ..x
                })
                .collect::<Vec<_>>()
        );
    });
}
