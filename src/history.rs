//! Battery journal on a dedicated 512 KiB partition. All offsets here are partition relative.
//! Slots never cross an erase boundary. No mutable index sector or shutdown flush.
pub const SECTOR: u32 = 4096;
pub const SIZE: u32 = 128 * SECTOR;
pub const BASE: u32 = 0xe80000;
/// Reject older or overlapping partition maps before enabling any history access.
pub fn allocated(table: &[u8]) -> bool {
    if table.len() >= 320 && table[96..100] == [0xaa, 0x50, 0, 16] {
        return crate::trial::layout(table);
    }
    if table.len() < 192 {
        return false;
    }
    if table[108..117] == *b"identity\0" {
        // The browser layout inserts one identity sector before the log.
        if table.len() < 224
            || table[96..100] != [0xaa, 0x50, 1, 6]
            || table[100..104] != (BASE - SECTOR).to_le_bytes()
            || table[104..108] != SECTOR.to_le_bytes()
            || table[124..128] != [0; 4]
        {
            return false;
        }
        let mut standard = [0; 192];
        standard[..96].copy_from_slice(&table[..96]);
        standard[96..].copy_from_slice(&table[128..224]);
        return standard_layout(&standard);
    }
    standard_layout(table)
}

fn standard_layout(table: &[u8]) -> bool {
    let fields = [
        (0x9000, 0x6000),
        (0xf000, 0x1000),
        (0x10000, 0x300000),
        (BASE, SIZE),
        (0xf00000, 0x10000),
    ];
    table[160..162] == [0xeb, 0xeb]
        && table[96..100] == [0xaa, 0x50, 1, 6]
        && &table[108..116] == b"battery\0"
        && table[124..128] == [0; 4]
        && table
            .chunks_exact(32)
            .zip(fields)
            .all(|(row, (start, len))| {
                row[..2] == [0xaa, 0x50]
                    && row[4..8] == start.to_le_bytes()
                    && row[8..12] == len.to_le_bytes()
            })
}
pub const WIDTH: usize = 100;
pub const STEP: u32 = 300;
pub const LEN: usize = 20;
const PER: u32 = SECTOR / LEN as u32;
pub const COUNT: u32 = SIZE / SECTOR * PER;
pub type Record = [u8; LEN];
pub trait Media {
    fn read(&mut self, at: u32, b: &mut [u8]) -> Result<(), Fault>;
    fn write(&mut self, at: u32, b: &Record) -> Result<(), Fault>;
    fn erase(&mut self, at: u32) -> Result<(), Fault>;
}
#[derive(Debug, PartialEq, Eq)]
pub struct Fault;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Sample {
    pub raw: u16,
    pub filtered: u16,
    pub percent: u8,
    pub flags: u8,
}
#[derive(Default, Debug, PartialEq, Eq, Clone, Copy)]
pub struct Point {
    pub seconds: u32,
    pub start: bool,
    pub sleeping: bool,
    pub sides: [Option<Sample>; 2],
}
pub fn crc(bytes: &[u8]) -> u16 {
    let mut c = 0xffffu16;
    for &b in bytes {
        c ^= (b as u16) << 8;
        for _ in 0..8 {
            c = if c & 0x8000 != 0 {
                (c << 1) ^ 0x1021
            } else {
                c << 1
            };
        }
    }
    c
}
impl Point {
    pub fn encode(self, seq: u32) -> Record {
        let mut b = [0; LEN];
        b[..4].copy_from_slice(&seq.to_le_bytes());
        b[4..8].copy_from_slice(&self.seconds.to_le_bytes());
        for (i, s) in self.sides.into_iter().enumerate() {
            let at = 8 + i * 5;
            let marker = if i == 0 { self.start } else { self.sleeping };
            let (raw, filtered, pct) = s.map_or((0, 0, 255), |v| {
                (v.raw | ((v.flags as u16) << 13), v.filtered, v.percent)
            });
            b[at..at + 2].copy_from_slice(&(raw | ((marker as u16) << 15)).to_le_bytes());
            b[at + 2..at + 4].copy_from_slice(&filtered.to_le_bytes());
            b[at + 4] = pct;
        }
        let check = crc(&b[..18]);
        b[18..].copy_from_slice(&check.to_le_bytes());
        b
    }
    pub fn decode(b: &Record) -> Option<(u32, Self)> {
        let word = |i: usize| u16::from_le_bytes([b[i], b[i + 1]]);
        if crc(&b[..18]) != word(18) {
            return None;
        }
        let seq = u32::from_le_bytes(b[..4].try_into().ok()?);
        let mut p = Self {
            seconds: u32::from_le_bytes(b[4..8].try_into().ok()?),
            start: word(8) & 0x8000 != 0,
            sleeping: word(13) & 0x8000 != 0,
            ..Self::default()
        };
        for (i, s) in p.sides.iter_mut().enumerate() {
            let at = 8 + i * 5;
            let raw = word(at) & 8191;
            let flags = ((word(at) >> 13) & 3) as u8;
            let filtered = word(at + 2);
            let percent = b[at + 4];
            if (raw, filtered, percent, flags) == (0, 0, 255, 0) {
                continue;
            }
            if !(2500..=4600).contains(&raw) || !(2400..=4700).contains(&filtered) || percent > 100
            {
                return None;
            }
            *s = Some(Sample {
                raw,
                filtered,
                percent,
                flags,
            });
        }
        Some((seq, p))
    }
}
pub fn offset(seq: u32) -> u32 {
    let slot = seq % COUNT;
    slot / PER * SECTOR + slot % PER * LEN as u32
}
pub fn get(f: &mut impl Media, seq: u32) -> Result<Option<Point>, Fault> {
    let mut b = [0; LEN];
    f.read(offset(seq), &mut b)?;
    Ok(Point::decode(&b).filter(|(n, _)| *n == seq).map(|(_, p)| p))
}
pub struct Journal {
    pub next: u32,
}
impl Journal {
    pub fn recover(f: &mut impl Media) -> Result<Self, Fault> {
        // The first complete record of a sector establishes its generation.
        let mut newest = None;
        for i in 0..SIZE / SECTOR {
            let mut b = [0; LEN];
            f.read(i * SECTOR, &mut b)?;
            if let Some((n, _)) = Point::decode(&b)
                && offset(n) == i * SECTOR
            {
                newest = Some(newest.map_or(n, |old: u32| old.max(n)));
            }
        }
        let Some(base) = newest else {
            return Ok(Self { next: 0 });
        };
        let mut next = base + 1;
        for i in 1..PER {
            let mut b = [0; LEN];
            f.read(offset(base + i), &mut b)?;
            // Skip a torn slot. Never try to program it twice.
            if b != [255; LEN] {
                next = base + i + 1;
            }
        }
        Ok(Self { next })
    }
    pub fn append(&mut self, f: &mut impl Media, p: Point) -> Result<(), Fault> {
        let seq = self.next;
        let at = offset(seq);
        let data = p.encode(seq);
        if Point::decode(&data) != Some((seq, p)) {
            return Err(Fault);
        }
        if seq % PER == 0 {
            f.erase(at)?;
        }
        f.write(at, &data)?;
        if get(f, seq)? != Some(p) {
            return Err(Fault);
        }
        self.next += 1;
        Ok(())
    }
}

/// A blank column separates power sessions. Each other column spans one five-minute sample.
pub struct Trace(pub [[u16; WIDTH]; 2]);
impl Default for Trace {
    fn default() -> Self {
        Self([[0; WIDTH]; 2])
    }
}
impl Trace {
    pub fn push(&mut self, point: Option<Point>) {
        for (i, row) in self.0.iter_mut().enumerate() {
            if point.is_some_and(|p| p.start) {
                row.rotate_left(1);
                row[WIDTH - 1] = 0;
            }
            row.rotate_left(1);
            row[WIDTH - 1] = point.and_then(|p| p.sides[i]).map_or(0, |s| s.filtered);
        }
    }
}
