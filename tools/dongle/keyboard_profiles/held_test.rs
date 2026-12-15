//! Unit test harness for the exact generated held-key tracker.
mod event {
    use std::sync::Mutex;
    #[derive(Clone,Copy,Debug,PartialEq)]
    pub enum Direction { Clockwise, CounterClockwise, Other }
    #[derive(Clone,Copy,Debug,PartialEq)]
    pub struct Position { pub row:u8, pub col:u8 }
    #[derive(Clone,Copy,Debug,PartialEq)]
    pub struct Encoder { pub id:u8, pub direction:Direction }
    #[derive(Clone,Copy,Debug,PartialEq)]
    pub enum KeyboardEventSource { Key(Position), RotaryEncoder(Encoder) }
    #[derive(Clone,Copy,Debug,PartialEq)]
    pub struct KeyboardEvent { pub source:KeyboardEventSource, pub pressed:bool }
    impl KeyboardEvent {
        pub fn key(row:u8,col:u8,pressed:bool)->Self {
            Self {source:KeyboardEventSource::Key(Position{row,col}),pressed}
        }
        pub fn rotary_encoder(id:u8,direction:Direction,pressed:bool)->Self {
            Self {source:KeyboardEventSource::RotaryEncoder(Encoder{id,direction}),pressed}
        }
    }
    pub static EVENTS:Mutex<Vec<KeyboardEvent>>=Mutex::new(Vec::new());
    pub async fn publish_event_async(e:KeyboardEvent) { EVENTS.lock().unwrap().push(e) }
}

#[path="held.rs"] mod held;
use event::{KeyboardEvent as Key,Direction,EVENTS};

fn run(f:impl std::future::Future<Output=()>) {
    let mut cx=std::task::Context::from_waker(std::task::Waker::noop());
    assert!(std::pin::pin!(f).as_mut().poll(&mut cx).is_ready());
}

fn main() {
    run(async {
        let mut expected=[vec![],vec![]];
        for (side,(r,c,rows,cols,enc)) in @HALVES@.into_iter().enumerate() {
            for i in r..r+rows {
                for j in c..c+cols {
                    let press=Key::key(i,j,true);
                    assert!(!held::forward(1-side,press).await);
                    assert!(held::forward(side,press).await);
                    assert!(!held::forward(side,press).await);
                    expected[side].push(Key::key(i,j,false));
                }
            }
            for d in [Direction::Clockwise,Direction::CounterClockwise] {
                assert!(!held::forward(side,Key::rotary_encoder(255,d,true)).await);
                if enc!=255 {
                    assert!(held::forward(side,Key::rotary_encoder(enc,d,true)).await);
                    expected[side].push(Key::rotary_encoder(enc,d,false));
                }
            }
            assert!(!held::forward(side,Key::rotary_encoder(enc,Direction::Other,true)).await);
        }
        EVENTS.lock().unwrap().clear();
        for side in [1,0] {
            held::release(side).await;
            assert_eq!(*EVENTS.lock().unwrap(),expected[side]);
            EVENTS.lock().unwrap().clear();
            held::release(side).await;
            assert!(EVENTS.lock().unwrap().is_empty());
            for event in &expected[side] { assert!(!held::forward(side,*event).await); }
        }
    });
}
