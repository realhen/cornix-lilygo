// Native 160x80 layout. The Classic palette preserves design/render_mockup.py.
use crate::glyphs::glyph;
use esp32_rmk_dongle_core::{HEIGHT, WIDTH};

const fn rgb565(rgb: u32) -> [u8; 2] {
    ((((rgb >> 8) & 0xf800) | ((rgb >> 5) & 0x07e0) | ((rgb >> 3) & 31)) as u16).to_be_bytes()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Palette {
    background: [u8; 2],
    panel: [u8; 2],
    text: [u8; 2],
    secondary: [u8; 2],
    accent: [u8; 2],
    warning: [u8; 2],
    edge: [u8; 2],
}

const fn palette([background, panel, text, secondary, accent, warning, edge]: [u32; 7]) -> Palette {
    Palette {
        background: rgb565(background),
        panel: rgb565(panel),
        text: rgb565(text),
        secondary: rgb565(secondary),
        accent: rgb565(accent),
        warning: rgb565(warning),
        edge: rgb565(edge),
    }
}

// Persistent order. Append new palettes so saved preferences keep their meaning.
const PALETTES: [Palette; 6] = [
    // Glacier
    palette([
        0x00040f, 0x164270, 0xffffff, 0xc6e6ff, 0x63edff, 0xffcf65, 0x42698e,
    ]),
    // Solar
    palette([
        0x090500, 0x53340c, 0xfff7e7, 0xffdfaa, 0xffdb47, 0xff9880, 0x76502a,
    ]),
    // Orchid
    palette([
        0x0d041b, 0x4c2b69, 0xffffff, 0xe7d4ff, 0xffa9ec, 0xffdf77, 0x775595,
    ]),
    // Paper
    palette([
        0xfffefa, 0xb7d1fa, 0x07172d, 0x273952, 0x00328a, 0x801000, 0x8297b7,
    ]),
    // Carbon
    palette([
        0x000000, 0x404040, 0xffffff, 0xffffff, 0xffffff, 0xffc450, 0x696969,
    ]),
    // Classic
    palette([
        0x080d0a, 0x101c15, 0xeaf6ec, 0x91a79a, 0x8de4ae, 0xf9c776, 0x294336,
    ]),
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Theme(Palette);
impl Default for Theme {
    fn default() -> Self {
        Self(PALETTES[0])
    }
}
impl Theme {
    #[cfg(test)]
    pub fn next(self) -> Self {
        Self(PALETTES[(PALETTES.iter().position(|p| *p == self.0).unwrap() + 1) % PALETTES.len()])
    }
    pub fn bytes(self) -> [u8; 14] {
        let p = self.0;
        [
            p.background,
            p.panel,
            p.text,
            p.secondary,
            p.accent,
            p.warning,
            p.edge,
        ]
        .as_flattened()
        .try_into()
        .unwrap()
    }
    pub fn from_bytes(b: [u8; 14]) -> Self {
        let pair = |i: usize| [b[i], b[i + 1]];
        Self(Palette {
            background: pair(0),
            panel: pair(2),
            text: pair(4),
            secondary: pair(6),
            accent: pair(8),
            warning: pair(10),
            edge: pair(12),
        })
    }
    pub fn load(record: Option<&[u8]>) -> Self {
        match record {
            Some([b'T', index, check]) if *index < 6 && *check == !*index => {
                Self(PALETTES[*index as usize])
            }
            Some(bytes)
                if bytes.len() == 16
                    && esp32_rmk_dongle_core::history::crc(&bytes[..14]).to_le_bytes()
                        == bytes[14..] =>
            {
                Self::from_bytes(bytes[..14].try_into().unwrap())
            }
            _ => Self::default(),
        }
    }
}
fn fill(row: &mut [u8], color: [u8; 2]) {
    for pixel in row.chunks_exact_mut(2) {
        pixel.copy_from_slice(&color);
    }
}

fn text(row: &mut [u8], left: usize, dy: usize, label: &[u8], color: [u8; 2]) {
    if dy >= 7 {
        return;
    }
    for (i, &ch) in label.iter().enumerate() {
        let bits = glyph(ch)[dy];
        for x in 0..5 {
            if bits & (16 >> x) != 0 {
                let pos = 2 * (left + i * 6 + x);
                row[pos..pos + 2].copy_from_slice(&color);
            }
        }
    }
}

pub const FOOTER_Y: usize = 66;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Countdown {
    seconds: u16,
    sectors: u8,
}

impl Countdown {
    pub fn for_footer(timer: Option<(u16, u16)>, ready: u8, footer: &[u8; 25]) -> Option<Self> {
        // Reserve the footer for pairing prompts, sleep and disconnected states.
        if ready == 0 || footer[0] != b'L' {
            return None;
        }
        let (total, seconds) = timer?;
        let sectors = (u32::from(seconds) * 32).div_ceil(u32::from(total)) as u8;
        Some(Self { seconds, sectors })
    }

    fn draw(self, row: &mut [u8], y: usize, colors: &Palette) {
        // One quarter of the 12px dial, numbered clockwise from twelve o'clock.
        // Rotate the same mask for each quadrant so the arc needs no float math.
        const ARC: [[u8; 6]; 6] = [
            [1, 2, 0, 0, 0, 0],
            [1, 2, 3, 4, 0, 0],
            [0, 0, 4, 5, 5, 0],
            [0, 0, 0, 5, 6, 0],
            [0, 0, 0, 0, 7, 7],
            [0, 0, 0, 0, 8, 8],
        ];
        let color = if self.seconds <= 30 {
            colors.warning
        } else {
            colors.accent
        };
        let dy = y - 67;
        for x in 0..12 {
            let (base, i, j) = match (x < 6, dy < 6) {
                (false, true) => (0, dy, x - 6),
                (false, false) => (8, 11 - x, dy - 6),
                (true, false) => (16, 11 - dy, 5 - x),
                (true, true) => (24, x, 5 - dy),
            };
            let sector = ARC[i][j];
            if sector != 0 {
                let pos = 2 * (107 + x);
                let ink = if base + sector <= self.sectors {
                    color
                } else {
                    colors.edge
                };
                row[pos..pos + 2].copy_from_slice(&ink);
            }
        }
        if (70..=76).contains(&y) {
            let m = (self.seconds / 60) as u8;
            let s = (self.seconds % 60) as u8;
            let digits = [
                b'0' + m / 10,
                b'0' + m % 10,
                b':',
                b'0' + s / 10,
                b'0' + s % 10,
            ];
            text(row, 123, y - 70, &digits, color);
        }
    }
}

/// Two distinct inputs, VBUS and an active-low charge pin. Neither proves full charge.
pub fn apply_power(row: &mut [u8; 25], reading: Option<(u8, u8)>, expired: bool) {
    if let Some((flags, level)) = reading {
        row[6..13].copy_from_slice(match flags {
            3 => b"CHARGE ",
            1 => b"USB    ",
            0 => b"LINKED ",
            _ => b"CHECK  ",
        });
        row[21..].copy_from_slice(&[
            if level == 100 { b'1' } else { b' ' },
            if level >= 10 {
                b'0' + (level / 10) % 10
            } else {
                b' '
            },
            b'0' + level % 10,
            b'%',
        ]);
    } else if expired {
        row[21..].copy_from_slice(b"  --");
    }
}

/// A missing, stale or invalid sample ends the previous warning.
pub fn low_battery(was_low: bool, level: Option<u8>) -> bool {
    matches!(level, Some(0..=19)) || (was_low && matches!(level, Some(20..=24)))
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Frame {
    pub lines: [[u8; 25]; 4],
    pub timer: Option<Countdown>,
    pub theme: Theme,
    pub low: [bool; 2],
}

impl Frame {
    /// Send one contiguous window. A cold start, palette change or interrupted
    /// transfer always needs the entire screen, including the background.
    pub fn changed_rows(&self, previous: Option<&Self>) -> core::ops::Range<usize> {
        let Some(old) = previous.filter(|old| old.theme == self.theme) else {
            return 0..HEIGHT;
        };
        let mut start = HEIGHT;
        let mut end = 0;
        for (i, (top, bottom)) in [(0, 18), (21, 41), (44, 64), (FOOTER_Y, HEIGHT)]
            .into_iter()
            .enumerate()
        {
            let changed = self.lines[i] != old.lines[i]
                || match i {
                    1 | 2 => self.low[i - 1] != old.low[i - 1],
                    3 => self.timer != old.timer,
                    _ => false,
                };
            if changed {
                start = start.min(top);
                end = bottom;
            }
        }
        start.min(end)..end
    }

    pub fn render_row(&self, y: usize, row: &mut [u8; WIDTH * 2]) {
        let Self {
            lines,
            timer,
            theme,
            low,
        } = self;
        let colors = &theme.0;
        fill(row, colors.background);
        match y {
            6..=12 => {
                text(row, 8, y - 6, &lines[0][..9], colors.accent);
                text(row, 117, y - 6, &lines[0][19..], colors.secondary);
            }
            17 => fill(&mut row[16..304], colors.edge),
            21..=40 | 44..=63 => {
                let (line, dy) = if y < 44 {
                    (&lines[1], y - 21)
                } else {
                    (&lines[2], y - 44)
                };
                fill(&mut row[14..306], colors.panel);
                let color = if line[6] == b'L' || &line[6..13] == b"CHARGE " || line[6] == b'U' {
                    colors.accent
                } else {
                    colors.warning
                };
                if (8..12).contains(&dy) {
                    fill(&mut row[118..126], color);
                }
                if (7..14).contains(&dy) {
                    text(row, 13, dy - 7, &line[..5], colors.text);
                    text(row, 69, dy - 7, &line[6..13], color);
                    let battery = &line[21..];
                    text(
                        row,
                        126,
                        dy - 7,
                        battery,
                        if battery[3] == b'-' {
                            colors.secondary
                        } else if low[usize::from(y >= 44)] {
                            colors.warning
                        } else {
                            colors.text
                        },
                    );
                }
            }
            70..=76 => text(row, 8, y - 70, &lines[3], colors.secondary),
            _ => {}
        }
        if (67..=78).contains(&y)
            && let Some(timer) = timer
        {
            timer.draw(row, y, colors);
        }
    }
}

/// Each trace has its own scale, with at least 50 mV of range to suppress ADC noise.
pub fn battery_row(
    frame: &Frame,
    trace: &esp32_rmk_dongle_core::history::Trace,
    enabled: bool,
    y: usize,
    row: &mut [u8; WIDTH * 2],
) {
    let c = &frame.theme.0;
    fill(row, c.background);
    match y {
        5..=11 => {
            text(row, 7, y - 5, b"BATTERY", c.accent);
            text(row, 104, y - 5, b"5M / DOT", c.secondary);
        }
        16 => fill(&mut row[14..306], c.edge),
        20..=43 | 48..=71 => {
            let id = usize::from(y >= 48);
            let dy = y - 20 - id * 28;
            let line = &frame.lines[1 + id];
            let color = if id == 0 { c.accent } else { c.warning };
            if (2..9).contains(&dy) {
                text(row, 7, dy - 2, &line[..1], color);
                text(row, 18, dy - 2, &line[21..], c.text);
            }
            if (14..21).contains(&dy) {
                text(row, 7, dy - 14, &line[13..19], c.secondary);
            }
            fill(&mut row[96..306], c.panel);
            let values = &trace.0[id];
            let min = values.iter().copied().filter(|v| *v > 0).min().unwrap_or(0);
            let max = values.iter().copied().max().unwrap_or(0);
            if max == 0 || !enabled {
                if (8..15).contains(&dy) {
                    text(
                        row,
                        61,
                        dy - 8,
                        if enabled { b"NO DATA" } else { b"LOG OFF" },
                        c.secondary,
                    );
                }
                return;
            }
            let span = (max - min).max(50) as usize;
            let top = (min as usize + max as usize + span) / 2;
            let mut prev: Option<usize> = None;
            for (x, &mv) in values.iter().enumerate() {
                if mv == 0 {
                    prev = None;
                    continue;
                }
                let height = 2 + (top - mv as usize) * 19 / span;
                let last = prev.unwrap_or(height);
                if (height.min(last)..=height.max(last)).contains(&dy) {
                    let pos = (51 + x) * 2;
                    row[pos..pos + 2].copy_from_slice(&color);
                }
                prev = Some(height);
            }
        }
        _ => {}
    }
}
pub fn voltage(mv: Option<u16>) -> [u8; 6] {
    match mv {
        Some(v) => [
            b'0' + (v / 1000) as u8,
            b'.',
            b'0' + (v / 100 % 10) as u8,
            b'0' + (v / 10 % 10) as u8,
            b'0' + (v % 10) as u8,
            b'V',
        ],
        None => *b"  --  ",
    }
}
