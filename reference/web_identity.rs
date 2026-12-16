//! Receiver identity lives outside the replaceable application. No USB key export command.
#[cfg(feature = "split_usb_receiver")]
mod receiver {
    use core::cell::Cell;
    use embassy_sync::blocking_mutex::Mutex;

    // Magic, three little-endian addresses, two side-tagged records, CRC32.
    static DATA: Mutex<crate::RawMutex, Cell<[u8; 98]>> = Mutex::new(Cell::new([0; 98]));
    static VERSIONS: Mutex<crate::RawMutex, Cell<[[u8; 3]; 2]>> =
        Mutex::new(Cell::new([[0; 3]; 2]));

    pub fn install(bytes: &[u8; 102]) {
        let mut crc = !0u32;
        for byte in &bytes[..98] {
            crc ^= *byte as u32;
            for _ in 0..8 {
                crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1));
            }
        }
        assert!(&bytes[..8] == b"CNX-ID01" && bytes[98..] == (!crc).to_le_bytes());
        for i in [8, 14, 20] {
            let addr = &bytes[i..i + 6];
            assert!(addr[5] & 0xc0 == 0xc0 && !addr.iter().all(|v| *v == 255));
            assert!(!bytes[8..i].chunks_exact(6).any(|other| other == addr));
        }
        assert!(&bytes[26..30] == b"C3X\0" && &bytes[62..66] == b"C3X\x01");
        DATA.lock(|cell| cell.set(bytes[..98].try_into().unwrap()));
    }

    pub fn address() -> [u8; 6] {
        DATA.lock(|cell| cell.get()[8..14].try_into().unwrap())
    }

    pub fn own(id: usize) -> [u8; 6] {
        halves()[id]
    }

    pub fn halves() -> [[u8; 6]; 2] {
        DATA.lock(|cell| {
            let b = cell.get();
            [b[14..20].try_into().unwrap(), b[20..26].try_into().unwrap()]
        })
    }

    pub(crate) fn record(id: usize) -> [u8; 36] {
        let start = 26 + 36 * id;
        DATA.lock(|cell| cell.get()[start..start + 36].try_into().unwrap())
    }

    pub(crate) fn set_version(id: usize, v: [u8; 3]) {
        VERSIONS.lock(|cell| {
            let mut sides = cell.get();
            sides[id] = v;
            cell.set(sides);
        });
    }

    pub(crate) fn report(data: &mut [u8]) {
        data.fill(0);
        data[..6].copy_from_slice(b"\x02\xf0CNV1");
        data[6..9].copy_from_slice(&super::VERSION);
        let mut header = [b' '; 25];
        crate::split::model::MODELS.render(&mut header, super::super::status::input_ready());
        data[15..24].copy_from_slice(&header[..9]);
        VERSIONS.lock(|cell| {
            for (id, v) in cell.get().iter().enumerate() {
                if super::super::status::input_ready() & (1 << id) != 0 {
                    data[9 + 3 * id..12 + 3 * id].copy_from_slice(v);
                }
            }
        });
    }
}

#[cfg(feature = "split_usb_receiver")]
pub use receiver::*;

#[cfg(not(feature = "split_usb_receiver"))]
mod peripheral {
    // Locally personalize just this half's address and its central's address.
    static PAIR: [u8; 28] = *b"CNX-ADDRESS-V01!\0\0\0\0\0\0\0\0\0\0\0\0";

    fn pair() -> [u8; 28] {
        // SAFETY: immutable flash bytes are patched before installation.
        unsafe { core::ptr::read_volatile(core::ptr::addr_of!(PAIR)) }
    }

    pub fn address() -> [u8; 6] {
        pair()[16..22].try_into().unwrap()
    }

    pub fn own(_id: usize) -> [u8; 6] {
        pair()[22..28].try_into().unwrap()
    }
}

#[cfg(not(feature = "split_usb_receiver"))]
pub use peripheral::*;

include!("profile_id.rs");
