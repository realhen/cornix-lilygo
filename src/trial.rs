//! ESP-IDF otadata, restricted to this receiver's two 3 MiB application slots.
pub const META: u32 = 0x910000;
pub const SECTOR: u32 = 4096;
pub const SLOTS: [u32; 2] = [0x310000, 0x610000];

pub fn layout(table: &[u8]) -> bool {
    if table.len() < 320 || &table[204..213] != b"identity\0" {
        return false;
    }
    let partitions = [
        (0, 16, SLOTS[0], 0x300000u32, b"ota_0".as_slice()),
        (0, 17, SLOTS[1], 0x300000, b"ota_1"),
        (1, 0, META, SECTOR * 2, b"otadata"),
    ];
    for (entry, (kind, subtype, offset, size, label)) in
        table[96..192].chunks_exact(32).zip(partitions)
    {
        let mut expected = [0; 32];
        expected[..4].copy_from_slice(&[0xaa, 0x50, kind, subtype]);
        expected[4..8].copy_from_slice(&offset.to_le_bytes());
        expected[8..12].copy_from_slice(&size.to_le_bytes());
        expected[12..12 + label.len()].copy_from_slice(label);
        if entry != expected {
            return false;
        }
    }
    let mut standard = [0; 224];
    standard[..96].copy_from_slice(&table[..96]);
    standard[96..].copy_from_slice(&table[192..320]);
    crate::history::allocated(&standard)
}

// esp_rom_crc32_le(UINT32_MAX, &seq, 4). Only the sequence is covered.
fn checksum(seq: u32) -> u32 {
    let mut crc = seq;
    for _ in 0..32 {
        crc = (crc >> 1) ^ if crc & 1 == 1 { 0xedb88320 } else { 0 };
    }
    !crc
}

pub fn confirmable(records: &[[u8; 32]; 2], mapped_page: u32) -> Option<usize> {
    let index = SLOTS.iter().position(|base| base >> 16 == mapped_page)?;
    let mut seq = [0; 2];
    for (i, row) in records.iter().enumerate() {
        if i != index && row == &[0xff; 32] {
            continue;
        }
        seq[i] = u32::from_le_bytes(row[..4].try_into().ok()?);
        let expected_state = if i == index { 1u32 } else { 2 }; // pending, valid
        if seq[i] == 0
            || seq[i] == u32::MAX
            || (seq[i] - 1) % 2 != i as u32
            || row[4..24] != [0xff; 20]
            || row[24..28] != expected_state.to_le_bytes()
            || row[28..] != checksum(seq[i]).to_le_bytes()
        {
            return None;
        }
    }
    (seq[index] == seq[1 - index] + 1).then_some(index)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn record(seq: u32, state: u8) -> [u8; 32] {
        let mut r = [255; 32];
        r[..4].copy_from_slice(&seq.to_le_bytes());
        r[24..28].copy_from_slice(&[state, 0, 0, 0]);
        r[28..].copy_from_slice(&checksum(seq).to_le_bytes());
        r
    }
    #[test]
    fn only_confirm_the_running_pending_image() {
        assert_eq!(checksum(1), 0x4743989a);
        let blank = [255; 32];
        assert_eq!(confirmable(&[record(1, 1), blank], 0x31), Some(0));
        assert_eq!(confirmable(&[record(1, 2), record(2, 1)], 0x61), Some(1));
        assert_eq!(confirmable(&[record(3, 1), record(2, 2)], 0x31), Some(0));
        for page in [1, 0x61, 0x4031] {
            assert_eq!(confirmable(&[record(1, 1), blank], page), None);
        }
        for state in [0, 2, 3, 4, 255] {
            assert_eq!(confirmable(&[record(1, state), blank], 0x31), None);
        }
        let mut damaged = record(1, 1);
        damaged[30] ^= 1;
        assert_eq!(confirmable(&[damaged, blank], 0x31), None);
        assert_eq!(confirmable(&[record(1, 1), record(2, 2)], 0x31), None);
    }
}
