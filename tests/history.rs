use esp32_rmk_dongle_core::history::*;
struct Disk(Vec<u8>);
impl Media for Disk {
    fn read(&mut self, at: u32, b: &mut [u8]) -> Result<(), Fault> {
        b.copy_from_slice(&self.0[at as usize..][..b.len()]);
        Ok(())
    }
    fn write(&mut self, at: u32, b: &Record) -> Result<(), Fault> {
        let slot = &mut self.0[at as usize..][..LEN];
        assert_eq!(slot, [255; LEN]);
        slot.copy_from_slice(b);
        Ok(())
    }
    fn erase(&mut self, at: u32) -> Result<(), Fault> {
        assert_eq!(at % SECTOR, 0);
        self.0[at as usize..][..SECTOR as usize].fill(255);
        Ok(())
    }
}
fn dot(n: u32) -> Point {
    let a = Sample {
        raw: 4121,
        filtered: 4122,
        percent: 91,
        flags: 3,
    };
    Point {
        seconds: n * STEP,
        start: n == 0,
        sleeping: n % 2 == 0,
        sides: [
            Some(a),
            if n % 2 == 0 {
                None
            } else {
                Some(Sample { flags: 0, ..a })
            },
        ],
    }
}
#[test]
fn reboot_wrap_and_torn_writes() {
    let mut disk = Disk(vec![255; SIZE as usize]);
    let mut log = Journal::recover(&mut disk).unwrap();
    assert_eq!(log.next, 0);
    for n in 0..COUNT + 3 {
        log.append(&mut disk, dot(n)).unwrap();
        if n % 1001 == 0 || n == COUNT - 1 {
            log = Journal::recover(&mut disk).unwrap();
            assert_eq!(log.next, n + 1);
        }
    }
    assert!(get(&mut disk, 0).unwrap().is_none());
    assert_eq!(get(&mut disk, COUNT).unwrap(), Some(dot(COUNT)));
    let torn = log.next;
    disk.0[offset(torn) as usize..][..8].copy_from_slice(&dot(0).encode(torn)[..8]);
    let mut new = Journal::recover(&mut disk).unwrap();
    assert_eq!(new.next, torn + 1);
    assert_eq!(get(&mut disk, torn).unwrap(), None);
    new.append(&mut disk, dot(0)).unwrap();
    assert_eq!(get(&mut disk, torn + 1).unwrap(), Some(dot(0)));
}
#[test]
fn loss_during_erase_or_first_slot_program() {
    let mut disk = Disk(vec![255; SIZE as usize]);
    let mut log = Journal::recover(&mut disk).unwrap();
    for i in 0..SECTOR / LEN as u32 {
        log.append(&mut disk, dot(i)).unwrap();
    }
    for k in 0..LEN {
        let mut d = Disk(disk.0.clone());
        let at = offset(log.next) as usize;
        d.0[at..at + k].copy_from_slice(&dot(1).encode(log.next)[..k]);
        let mut recovered = Journal::recover(&mut d).unwrap();
        assert_eq!(recovered.next, log.next);
        recovered.append(&mut d, dot(0)).unwrap();
        assert_eq!(get(&mut d, log.next - 1).unwrap(), Some(dot(log.next - 1)));
    }
}
#[test]
fn session_seams_missing_samples_and_corruption() {
    let mut trace = Trace::default();
    trace.push(Some(dot(1)));
    trace.push(Some(dot(0)));
    trace.push(None);
    assert_eq!(&trace.0[0][WIDTH - 4..], &[4122, 0, 4122, 0]);
    assert_eq!(&trace.0[1][WIDTH - 4..], &[4122, 0, 0, 0]);
    for i in 0..LEN {
        let mut b = dot(1).encode(11);
        b[i] ^= 1;
        assert!(Point::decode(&b).is_none());
    }
}
#[test]
fn table_guard() {
    let mut b = [0; 192];
    for (i, (start, len)) in [
        (0x9000u32, 0x6000u32),
        (0xf000, 0x1000),
        (0x10000, 0x300000),
        (BASE, SIZE),
        (0xf00000, 0x10000),
    ]
    .into_iter()
    .enumerate()
    {
        let p = i * 32;
        b[p..p + 2].copy_from_slice(&[0xaa, 0x50]);
        b[p + 4..p + 8].copy_from_slice(&start.to_le_bytes());
        b[p + 8..p + 12].copy_from_slice(&len.to_le_bytes());
    }
    b[98..100].copy_from_slice(&[1, 6]);
    b[108..116].copy_from_slice(b"battery\0");
    b[160..162].copy_from_slice(&[0xeb, 0xeb]);
    assert!(allocated(&b));
    let mut web = [0; 224];
    web[..96].copy_from_slice(&b[..96]);
    web[128..].copy_from_slice(&b[96..]);
    web[96..100].copy_from_slice(&[0xaa, 0x50, 1, 6]);
    web[100..104].copy_from_slice(&(BASE - SECTOR).to_le_bytes());
    web[104..108].copy_from_slice(&SECTOR.to_le_bytes());
    web[108..117].copy_from_slice(b"identity\0");
    assert!(allocated(&web));
    assert!(!allocated(&web[..192]));
    for pos in [96, 99, 100, 104, 108, 124, 132, 164, 192] {
        let mut bad = web;
        bad[pos] ^= 1;
        assert!(!allocated(&bad));
    }
    for pos in [68, 72, 99, 100, 104, 108, 124, 132, 160] {
        let mut bad = b;
        bad[pos] ^= 1;
        assert!(!allocated(&bad));
    }
    b.copy_within(128..192, 96);
    assert!(!allocated(&b));
}
