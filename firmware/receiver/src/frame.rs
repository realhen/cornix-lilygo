// Native 160x80 drawing coordinates and colors from design/render_mockup.py.
use crate::glyphs::glyph;
use cornix_receiver_core::WIDTH;

const fn rgb565(rgb: u32) -> [u8; 2] {
    ((((rgb >> 8) & 0xf800) | ((rgb >> 5) & 0x07e0) | ((rgb >> 3) & 31)) as u16).to_be_bytes()
}

const BG: [u8; 2] = rgb565(0x080d0a);
const PANEL: [u8; 2] = rgb565(0x101c15);
const WHITE: [u8; 2] = rgb565(0xeaf6ec);
const DIM: [u8; 2] = rgb565(0x91a79a);
const MINT: [u8; 2] = rgb565(0x8de4ae);
const GOLD: [u8; 2] = rgb565(0xf9c776);
const EDGE: [u8; 2] = rgb565(0x294336);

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

pub fn render_row(lines: &[[u8; 25]; 4], y: usize, row: &mut [u8; WIDTH * 2]) {
    fill(row, BG);
    match y {
        6..=12 => {
            text(row, 8, y - 6, &lines[0][..9], MINT);
            text(row, 117, y - 6, &lines[0][19..], DIM);
        }
        17 => fill(&mut row[16..304], EDGE),
        21..=40 | 44..=63 => {
            let (line, dy) = if y < 44 {
                (&lines[1], y - 21)
            } else {
                (&lines[2], y - 44)
            };
            fill(&mut row[14..306], PANEL);
            let color = if line[6] == b'L' { MINT } else { GOLD };
            if (8..12).contains(&dy) {
                fill(&mut row[118..126], color);
            }
            if (7..14).contains(&dy) {
                text(row, 13, dy - 7, &line[..5], WHITE);
                text(row, 69, dy - 7, &line[6..13], color);
                let battery = &line[21..];
                text(
                    row,
                    126,
                    dy - 7,
                    battery,
                    if battery[3] == b'-' { DIM } else { WHITE },
                );
            }
        }
        70..=76 => text(row, 8, y - 70, &lines[3], DIM),
        _ => {}
    }
}
