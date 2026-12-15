"""Apply a version-checked receiver patch to a fresh, privately staged RMK tree."""
from pathlib import Path
from generate import generate, replace, require
from positions import virtual

TAGS = [f'RMK-USB-{i:02}-V001!'.encode() for i in range(6)]
assert all(len(tag)==16 for tag in TAGS)

def splice(path, first, after, code):
    text=path.read_text()
    require(text.count(first)==1,'Source mismatch at '+first)
    start=text.index(first)
    end=text.index(after,start+len(first))
    path.write_text(text[:start]+code+text[end:])

def receiver(tree, peers):
    require(len(peers)==6 and len(set(peers))==6,'Expected three pairs')
    meta=generate(tree,virtual())
    board=tree/'firmware/receiver/keyboard.toml'
    replace(board,'num_ble_profiles = 3','num_ble_profiles = 6')
    # Keep the established USB identity for the dashboard. No open-pairing prompt.
    meta['unlock']=[[1,1],[1,2]]
    screen=tree/'firmware/receiver/src/screen.rs'
    splice(screen,'        if self.pair_button.observe(', '        self.refresh().await;', '')
    splice(screen,'        if self.status.pairing_seconds == 0 && self.pair_button.holding()', '        if self.previous.', '')
    for piece in ('PairButton, ', 'use embassy_time::Instant;\n', '    pair_button: PairButton,\n',
                  '            pair_button: PairButton::default(),\n'):
        replace(screen,piece,'')
    replace(screen,'let mut lines = self.status.render_session(', 'let lines = self.status.render_session(')
    replace(board,'unlock_keys = [[0, 0], [0, 1]]','unlock_keys = [[1, 1], [1, 2]]')
    rmk=tree/'.upstream/rmk/rmk/src'
    ble=rmk/'split/ble'
    (ble/'selection.rs').write_text(Path(__file__).with_name('selection.rs').read_text())
    module=ble/'mod.rs'
    module.write_text(module.read_text()+'\n#[cfg(feature = "split_usb_receiver")]\nmod selection;\n')
    sec=ble/'security.rs'
    entries=''.join('    Slot { marker: *b"'+t.decode()+'", record: [0; 36] },\n' for t in TAGS)
    splice(sec,'static RECEIVER_SLOTS:', '#[cfg(not(feature = "split_usb_receiver"))]',
           'static RECEIVER_SLOTS: [Slot; 6] = [\n'+entries+'];\n\npub(super) const PEERS: [[u8;6];6] = '
           +str([list(a) for a in peers])+';\n\n')
    splice(sec,'    let (Some(left), Some(right))', 'pub(super) fn install_half', '''    if !stack.with_bond_information(|b| b.is_empty()) { return 0; }
    for (i, slot) in RECEIVER_SLOTS.iter().enumerate() {
        let Some(record) = slot.read(i%2) else { return 0 };
        for j in 0..i {
            let Some(prev) = RECEIVER_SLOTS[j].read(j%2) else { return 0 };
            if prev.key == record.key || prev.epoch == record.epoch || PEERS[i] == PEERS[j] { return 0; }
        }
        if stack.add_bond_information(bond(PEERS[i], record.key)).is_err() { return 0; }
    }
    stack.lock_provisioned_bonds();
    if stack.with_bond_information(|b| b.len() == PEERS.len()) { 3 } else { 0 }
}

''')
    # The owner already consented offline. The radio can never provision a bond.
    splice(sec,'// Keep versioned, independent','    // request_security()', '''#[cfg(feature = "split_usb_receiver")]
pub(super) async fn secure_central<C: Controller, P: PacketPool>(
    stack: &Stack<'_, C, P>, id: usize, conn: &Connection<'_, P>,
) -> Result<(), u8> {
    use bt_hci::cmd::le::LeEnableEncryption;
    let peer = conn.peer_address();
    let index = PEERS.iter().position(|a| Address::random(*a)==peer).ok_or(1u8)?;
    if index%2 != id || conn.peer_identity()!=peer.into() || !conn.is_bonded_peer() {
        return Err(1);
    }
    let record = RECEIVER_SLOTS[index].read(id).ok_or(1u8)?;
''')
    splice(sec,'    if !already_enrolled {','    if authorized(conn) { Ok(()) }','')
    central=ble/'central.rs'
    replace(central,'    use crate::cornix_commissioning::{HALVES, close, seconds_left};\n    let mut linked = [false; 2];',
            '''    use super::security::PEERS;
    let mut selection = super::selection::Selection::default();''')
    splice(central,'    for id in 0..2 {\n        if super::security::enrolled','        if targets.is_empty()', '''    loop {
        while let Ok(id) = ended.try_receive() {
            selection.release(id);
            bench::ENROLLED.fetch_and(!(1 << id), BENCH_ORDER);
        }
        // No open pairing window. Two addresses per scan keep the controller
        // filter size identical to that of the original two-half receiver.
        crate::cornix_commissioning::close();
        let slot = selection.scan();
        let pair = &PEERS[2*slot..2*slot+2];
        let targets: heapless::Vec<Address, 2> = pair.iter().enumerate()
            .filter(|(id, _)| selection.available(*id) && bench::available(*id))
            .map(|(_, addr)| Address::random(*addr)).collect();
''')
    replace(central,'let Some(id) = HALVES','let Some(id) = pair')
    splice(central,'                if linked[id] || !bench::available(id) ||','                    conn.disconnect();',
           '                if !bench::available(id) || !selection.claim(slot, id) {\n')
    replace(central,'                linked[id] = true;\n','')
    replace(central,'                    let enrolled = bench::ENROLLED.load(BENCH_ORDER) & (1 << id) != 0;\n','')
    replace(central,'secure_central(stack, id, &conn, enrolled)','secure_central(stack, id, &conn)')
    replace(central,'// Use a short attempt so the button can unlock a missing side even\n        // when the other enrolled side is powered off.',
            '// Rotate to the next private pair after an unsuccessful scan.')
    return meta

