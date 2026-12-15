//! The RMK storage task and the log share one ESP flash peripheral.
//! Take it only for synchronous operations. No lock is held across an await.
use core::cell::Cell;
use core::sync::atomic::{AtomicU32, Ordering};
use critical_section::Mutex;
use embedded_storage::nor_flash::{ErrorType, NorFlash, ReadNorFlash};
use esp_storage::{FlashStorage, FlashStorageError};
use esp32_rmk_dongle_core::history::{self, Fault, Journal, Media, Point, Record, Sample, Trace};

static DRIVER: Mutex<Cell<Option<FlashStorage<'static>>>> = Mutex::new(Cell::new(None));
static NEXT: AtomicU32 = AtomicU32::new(u32::MAX);
pub struct Shared;
pub fn install(flash: FlashStorage<'static>) -> Shared {
    critical_section::with(|cs| assert!(DRIVER.borrow(cs).replace(Some(flash)).is_none()));
    Shared
}
fn access<R>(
    op: impl FnOnce(&mut FlashStorage) -> Result<R, FlashStorageError>,
) -> Result<R, FlashStorageError> {
    let mut dev =
        critical_section::with(|cs| DRIVER.borrow(cs).take()).ok_or(FlashStorageError::IoError)?;
    let result = op(&mut dev);
    critical_section::with(|cs| DRIVER.borrow(cs).set(Some(dev)));
    result
}
impl ErrorType for Shared {
    type Error = FlashStorageError;
}
impl ReadNorFlash for Shared {
    const READ_SIZE: usize = <FlashStorage as ReadNorFlash>::READ_SIZE;
    fn capacity(&self) -> usize {
        access(|dev| Ok(dev.capacity())).unwrap_or(0)
    }
    fn read(&mut self, at: u32, b: &mut [u8]) -> Result<(), Self::Error> {
        access(|dev| dev.read(at, b))
    }
}
impl NorFlash for Shared {
    const WRITE_SIZE: usize = <FlashStorage as NorFlash>::WRITE_SIZE;
    const ERASE_SIZE: usize = <FlashStorage as NorFlash>::ERASE_SIZE;
    fn write(&mut self, at: u32, b: &[u8]) -> Result<(), Self::Error> {
        access(|dev| dev.write(at, b))
    }
    fn erase(&mut self, from: u32, to: u32) -> Result<(), Self::Error> {
        access(|dev| dev.erase(from, to))
    }
}
struct Region;
impl Media for Region {
    fn read(&mut self, at: u32, b: &mut [u8]) -> Result<(), Fault> {
        if at as usize + b.len() > history::SIZE as usize {
            return Err(Fault);
        }
        Shared.read(history::BASE + at, b).map_err(|_| Fault)
    }
    fn write(&mut self, at: u32, b: &Record) -> Result<(), Fault> {
        if at > history::SIZE - history::LEN as u32 {
            return Err(Fault);
        }
        Shared.write(history::BASE + at, b).map_err(|_| Fault)
    }
    fn erase(&mut self, at: u32) -> Result<(), Fault> {
        if at > history::SIZE - history::SECTOR {
            return Err(Fault);
        }
        Shared
            .erase(history::BASE + at, history::BASE + at + history::SECTOR)
            .map_err(|_| Fault)
    }
}
pub struct Recorder {
    log: Option<Journal>,
    pub trace: Trace,
    due: u32,
    first: bool,
    configured_since: Option<u64>,
    trial_checked: bool,
}
impl Default for Recorder {
    fn default() -> Self {
        Self {
            log: None,
            trace: Trace::default(),
            due: 0,
            first: true,
            configured_since: None,
            trial_checked: false,
        }
    }
}
impl Recorder {
    pub fn start(&mut self) {
        // An app-only upgrade with the old table must never write to unreserved flash.
        let mut table = [0; 320];
        if Shared.capacity() < 0x1000000
            || Shared.read(0x8000, &mut table).is_err()
            || !history::allocated(&table)
        {
            return;
        }
        let Ok(log) = Journal::recover(&mut Region) else {
            return;
        };
        for seq in log.next.saturating_sub(history::WIDTH as u32)..log.next {
            let Ok(point) = history::get(&mut Region, seq) else {
                return;
            };
            self.trace.push(point);
        }
        NEXT.store(log.next, Ordering::Release);
        self.log = Some(log);
    }
    pub fn observe_usb(&mut self, now: u64, configured: bool) {
        if self.trial_checked || !self.enabled() {
            return;
        }
        if !configured {
            self.configured_since = None;
        } else if now.saturating_sub(*self.configured_since.get_or_insert(now)) >= 3000 {
            self.trial_checked = true;
            // A failure leaves the decision to the bootloader on next reset.
            let _ = confirm_trial();
        }
    }
    pub fn enabled(&self) -> bool {
        self.log.is_some()
    }
    pub fn tick(&mut self, now: u32, asleep: bool) -> bool {
        use rmk::cornix_commissioning::status;
        let Some(log) = &mut self.log else {
            return false;
        };
        if now < self.due {
            return false;
        }
        let ready = status::input_ready();
        let sides = [0, 1].map(|id| {
            if ready & (1 << id) == 0 {
                return None;
            }
            status::power(id).map(|r| Sample {
                raw: r.raw,
                filtered: r.filtered,
                percent: r.level,
                flags: r.flags,
            })
        });
        if self.first && (sides == [None, None] || (sides.contains(&None) && now < 30)) {
            return false;
        }
        let p = Point {
            seconds: now,
            start: self.first,
            sleeping: asleep,
            sides,
        };
        if log.append(&mut Region, p).is_err() {
            self.log = None;
            NEXT.store(u32::MAX, Ordering::Release);
            return true;
        }
        self.trace.push(Some(p));
        NEXT.store(log.next, Ordering::Release);
        self.first = false;
        self.due = now.saturating_add(history::STEP);
        true
    }
}
pub fn read_history(seq: u32, out: &mut [u8]) {
    let next = NEXT.load(Ordering::Acquire);
    out[6..].fill(0);
    out[8..12].copy_from_slice(&next.to_le_bytes());
    if next == u32::MAX {
        out[6] = 3;
        return;
    }
    let id = if seq == u32::MAX {
        next.saturating_sub(1)
    } else {
        seq
    };
    if id >= next || next - id > history::COUNT {
        out[6] = 1;
        return;
    }
    match history::get(&mut Region, id) {
        Ok(Some(p)) => out[12..32].copy_from_slice(&p.encode(id)),
        Ok(None) => out[6] = 1,
        Err(_) => out[6] = 2,
    }
}

// Never touch the fallback sector. A reset during this write leaves either
// an unconfirmed trial, an invalid record, or a completely confirmed image.
fn confirm_trial() -> Result<(), FlashStorageError> {
    use esp32_rmk_dongle_core::trial::{self, META, SECTOR};
    let mut table = [0; 320];
    Shared.read(0x8000, &mut table)?;
    if !trial::layout(&table) {
        return Ok(());
    }
    // ESP32-S3 DROM base 0x3c000000 maps the image's first 64 KiB page.
    // Read the complete MMU entry, rejecting invalid and PSRAM mappings.
    let page = unsafe { core::ptr::read_volatile(0x600c5000 as *const u32) };
    let mut records = [[0; 32]; 2];
    Shared.read(META, &mut records[0])?;
    Shared.read(META + SECTOR, &mut records[1])?;
    if let Some(index) = trial::confirmable(&records, page) {
        let at = META + index as u32 * SECTOR;
        records[index][24..28].copy_from_slice(&2u32.to_le_bytes());
        Shared.erase(at, at + SECTOR)?;
        Shared.write(at, &records[index])?;
        let mut saved = [0; 32];
        Shared.read(at, &mut saved)?;
        if saved != records[index] {
            return Err(FlashStorageError::IoError);
        }
    }
    Ok(())
}
