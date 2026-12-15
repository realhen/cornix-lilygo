// The dispatcher owns this state. Only a session's final cleanup releases its side.
// Claiming a side reserves a radio slot, never permission to deliver events.
#[derive(Default)]
pub(crate) struct Selection {
    active: Option<usize>,
    next: usize,
    busy: [bool; 2],
}

impl Selection {
    pub(crate) fn scan(&mut self) -> usize {
        if let Some(slot) = self.active { return slot; }
        let slot = self.next;
        self.next = (slot + 1) % 3;
        slot
    }

    pub(crate) fn available(&self, side: usize) -> bool {
        self.busy.get(side) == Some(&false)
    }

    pub(crate) fn claim(&mut self, slot: usize, side: usize) -> bool {
        if slot >= 3 || !self.available(side) || self.active.is_some_and(|other| other != slot) {
            return false;
        }
        self.active = Some(slot);
        self.busy[side] = true;
        true
    }

    pub(crate) fn release(&mut self, side: usize) {
        if let Some(busy) = self.busy.get_mut(side) { *busy = false; }
        if !self.busy.contains(&true) { self.active = None; }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn independent_halves_and_no_mixing() {
        for slot in 0..3 {
            for first in 0..2 {
                let mut s = Selection::default();
                assert!(s.claim(slot, first));
                assert!(!s.claim(slot, first));
                assert_eq!(s.scan(), slot);
                assert!(!s.claim((slot+1)%3, 1-first));
                assert!(s.claim(slot, 1-first));
                s.release(first);
                assert_eq!(s.scan(), slot);
                assert!(s.claim(slot, first));
                s.release(1-first);
                s.release(first);
                assert!(s.claim((slot+1)%3, 1-first));
            }
        }
    }

    #[test]
    fn failed_or_disconnected_session_releases_its_slot() {
        let mut s = Selection::default();
        assert!(!s.claim(3, 0));
        assert!(!s.claim(0, 2));
        for i in 0..12 {
            assert_eq!(s.scan(), i%3);
            assert!(s.claim(i%3, 1));
            s.release(1);
        }
    }
}
