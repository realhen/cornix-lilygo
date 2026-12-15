//! A split keyboard has one persistent identity. Bit zero distinguishes its halves.
pub type Peer = [u8; 6];

pub fn pair(mut addr: Peer) -> Option<[Peer; 2]> {
    addr[0] &= !1;
    if addr[5] & 0xc0 != 0xc0
        || addr == [0, 0, 0, 0, 0, 192]
        || addr == [254, 255, 255, 255, 255, 255]
    {
        return None;
    }
    let mut right = addr;
    right[0] |= 1;
    Some([addr, right])
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Binding {
    Empty,
    Saved(Peer),
}

impl Binding {
    // A missing record means first boot. A stored Empty never auto-enrolls on reboot.
    pub fn encode(self) -> [u8; 16] {
        let mut out = [0; 16];
        out[..3].copy_from_slice(b"KB2");
        if let Self::Saved(left) = self {
            out[3] = 1;
            out[4..10].copy_from_slice(&left);
        }
        for i in 0..6 {
            out[i + 10] = !out[i + 4];
        }
        out
    }

    pub fn decode(raw: &[u8]) -> Result<Self, ()> {
        let data: &[u8; 16] = raw.try_into().map_err(|_| ())?;
        let left: Peer = data[4..10].try_into().map_err(|_| ())?;
        let result = match data[3] {
            0 => Self::Empty,
            1 if pair(left).is_some_and(|p| p[0] == left) => Self::Saved(left),
            _ => return Err(()),
        };
        if result.encode() == *data {
            Ok(result)
        } else {
            Err(())
        }
    }

    pub fn accepts(self, peer: Peer, open: bool, excluded: Option<Peer>) -> bool {
        let Some([left, _]) = pair(peer) else {
            return false;
        };
        match self {
            Self::Saved(saved) => saved == left,
            Self::Empty => open && excluded != Some(left),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const A: Peer = [20, 2, 3, 4, 5, 200];
    const B: Peer = [40, 2, 3, 4, 5, 200];

    #[test]
    fn remembered_even_without_connections() {
        for current in [A, B] {
            let saved = Binding::decode(&Binding::Saved(current).encode()).unwrap();
            for side in pair(current).unwrap() {
                assert!(saved.accepts(side, false, None));
            }
            for side in pair(if current == A { B } else { A }).unwrap() {
                assert!(!saved.accepts(side, false, None));
                assert!(!saved.accepts(side, true, None));
            }
        }
    }

    #[test]
    fn reset_blocks_old_halves_and_timeout_closes_enrollment() {
        let empty = Binding::decode(&Binding::Empty.encode()).unwrap();
        for side in pair(A).unwrap() {
            assert!(!empty.accepts(side, true, Some(A)));
            assert!(empty.accepts(side, true, None));
        }
        for side in pair(B).unwrap() {
            assert!(empty.accepts(side, true, Some(A)));
            assert!(!empty.accepts(side, false, None));
        }
    }

    #[test]
    fn corrupt_receipts_and_invalid_addresses_fail_closed() {
        for binding in [Binding::Empty, Binding::Saved(A)] {
            for i in 0..16 {
                let mut raw = binding.encode();
                raw[i] ^= 1;
                assert!(Binding::decode(&raw).is_err());
            }
        }
        assert!(Binding::decode(&[]).is_err());
        assert!(pair([0; 6]).is_none());
        assert!(pair([255; 6]).is_none());
        assert!(Binding::decode(&Binding::Saved(pair(A).unwrap()[1]).encode()).is_err());
    }
}
