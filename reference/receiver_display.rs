//! CND1 is seven RGB565 words in panel order, with a CRC and stale-editor guard.
use core::cell::Cell;
use embassy_sync::blocking_mutex::Mutex;

pub const SLOT: u8 = 0xe3;
type Colors = [u8; 14];
type Reader = fn(u32, &mut [u8]);
static CURRENT: Mutex<crate::RawMutex, Cell<Option<Colors>>> = Mutex::new(Cell::new(None));
static READER: Mutex<crate::RawMutex, Cell<Option<Reader>>> = Mutex::new(Cell::new(None));
pub fn init(colors: Colors, reader: Reader) {
    READER.lock(|c| c.set(Some(reader)));
    CURRENT.lock(|c| c.set(Some(colors)));
}
pub fn colors() -> Option<Colors> {
    CURRENT.lock(|c| c.get())
}
pub(crate) fn history(req: &[u8], out: &mut [u8]) {
    out[5] = b'1';
    out[6] = 3;
    if let Some(f) = READER.lock(|c| c.get()) {
        f(u32::from_le_bytes(req[6..10].try_into().unwrap()), out);
    }
}
pub(crate) fn snapshot(out: &mut [u8], result: u8) {
    out[5] = b'1';
    out[6..].fill(0);
    out[6] = result;
    if let Some(palette) = colors() {
        out[8..22].copy_from_slice(&palette);
        out[22..24].copy_from_slice(&crate::sleep::idle::crc(&palette).to_le_bytes());
    } else {
        out[6] = 3;
    }
}
pub(crate) async fn save(req: &[u8]) -> u8 {
    let Some(old) = colors() else {
        return 3;
    };
    if req.len() != 32
        || &req[..8] != b"\x03\xf0CND!P1"
        || req[26..] != [0; 6]
        || req[22..24] != crate::sleep::idle::crc(&req[8..22]).to_le_bytes()
    {
        return 1;
    }
    if req[24..26] != crate::sleep::idle::crc(&old).to_le_bytes() {
        return 4;
    }
    let next: Colors = req[8..22].try_into().unwrap();
    if old == next {
        return 0;
    }
    // Refuse blank screens even if a client bypasses the dashboard contrast check.
    let words = |i: usize| &next[i * 2..i * 2 + 2];
    if (2..=5).any(|i| words(i) == words(0) || words(i) == words(1)) {
        return 1;
    }
    let record = &req[8..24];
    if crate::storage::store_user_data_checked(SLOT, record)
        .await
        .is_err()
        || crate::storage::read_user_data(SLOT).await.as_deref() != Some(record)
    {
        return 2;
    }
    CURRENT.lock(|c| c.set(Some(next)));
    0
}
