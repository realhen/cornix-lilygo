"""Apply the single-keyboard extension to an isolated copy of the reviewed main revision."""
from pathlib import Path
import subprocess
from generate import generate, replace, require
from positions import virtual, physical, translate
from models import patch_receiver

HERE=Path(__file__).parent
ROOT_TAG=b'RMK-USB-RX-V002!'

def splice(path, first, after, code):
    text=path.read_text()
    require(text.count(first)==1,'Source mismatch at '+first)
    start=text.index(first)
    end=text.index(after,start+len(first))
    path.write_text(text[:start]+code+text[end:])

def storage_mapping(cornix):
    # Old Cornix cells keep their original on-flash coordinates. New cells
    # use rows beyond the legacy matrix, safely ignored by a legacy reader.
    cells=translate(physical('cornix',cornix))
    mapping=[]
    for side,half in enumerate(cells):
        for r,row in enumerate(half):
            for c,index in enumerate(row):
                if index!=255:
                    mapping.append((r+side*4,c,index//9+side*5,index%9))
    require(len(mapping)==50 and len(set(v[2:] for v in mapping))==50,'Cornix storage map')
    return '''
const LEGACY_CELLS: [(u8,u8,u8,u8);50] = '''+str(mapping)+''';
pub(crate) fn stored(row:u8,col:u8) -> (u8,u8) {
    LEGACY_CELLS.iter().find(|v| (v.2,v.3)==(row,col))
        .map(|v|(v.0,v.1)).unwrap_or((row|128,col))
}
pub(crate) fn logical(row:u8,col:u8) -> Option<(u8,u8)> {
    if row>=128 {
        let coords = (row & 127,col);
        return (coords.0<10 && col<9 && stored(coords.0,col)==(row,col)).then_some(coords);
    }
    LEGACY_CELLS.iter().find(|v| (v.0,v.1)==(row,col)).map(|v|(v.2,v.3))
}
'''

def adapt_matrix_test(tree):
    # Keep cancellation, invalid-side and per-position release checks on the expanded grid.
    path=tree/'tests/usb_writer/held_test.rs'
    text=path.read_text()
    for before,after in [('Key::key(4, 2,','Key::key(5, 2,'), ('Key::key(7, 6,','Key::key(9, 8,'),
                         ('Key::key(7, 7,','Key::key(9, 9,'),('row in 0..4','row in 0..5'),
                         ('col in 0..7','col in 0..9'),('side as u8 * 4','side as u8 * 5'),
                         ('presses.len(), 56','presses.len(), 90')]:
        require(before in text, 'Unknown held-key harness')
        text=text.replace(before,after)
    path.write_text(text)

def receiver(tree, source):
    adapt_matrix_test(tree)
    # This generator uses the older split stack. Its parallel timing test
    # predates the standard Cornix receiver's serialized sleep changes.
    test = 'tests/sleep_wake/simulation.rs'
    snapshot = '7b052699aa327381708cb366877dc49eab934c7f'
    (tree/test).write_bytes(subprocess.check_output(
        ['git', '-C', str(source), 'show', f'{snapshot}:{test}']))
    mapping=storage_mapping((tree/'firmware/peripherals/keyboard.toml').read_text())
    meta=generate(tree,virtual(),native_storage=True)
    meta['unlock']=[[1,1],[1,2]]
    replace(tree/'firmware/receiver/keyboard.toml','unlock_keys = [[0, 0], [0, 1]]','unlock_keys = [[1, 1], [1, 2]]')
    core=tree/'src/lib.rs'
    replace(core,'if now_ms.saturating_sub(start) >= 3000','if now_ms.saturating_sub(start) >= 5000')
    replace(core,'    pub fn pairing_prompt(','''    pub fn remaining(&self, now: u64) -> u8 {
        let elapsed = now.saturating_sub(self.down_at_ms.unwrap_or(now));
        5u64.saturating_sub(elapsed / 1000) as u8
    }

    pub fn pairing_prompt(''')
    core.write_text(core.read_text().replace('10299','12299').replace('10300','12300').replace('19300','21300'))
    screen=tree/'firmware/receiver/src/screen.rs'
    replace(screen,'rmk::cornix_commissioning::open()', 'rmk::split::ble::central::forget_keyboard()')
    replace(screen,'lines[3] = *b"HOLD TO PAIR             ";','''lines[3] = *b"CLEAR PAIRING IN 5S      ";
            lines[3][17] = b'0' + self.pair_button.remaining(Instant::now().as_millis());''')
    replace(screen,'        let timer = Countdown::for_footer(', """        if self.status.pairing_seconds == 0
            && !self.pair_button.pairing_prompt(Instant::now().as_millis())
            && status::ENROLLED.load(core::sync::atomic::Ordering::Relaxed) == 0
        {
            lines[3] = *b"HOLD 5S TO PAIR          ";
        }
        let timer = Countdown::for_footer(""")
    rmk=tree/'.upstream/rmk/rmk/src'
    schema=rmk/'storage/schema.rs'
    schema.write_text(schema.read_text()+mapping)
    replace(schema,'} => (StorageKey::Keymap { layer, row, col }, StorageValue::KeyAction(action)),',
            '''} => {
                let (row,col) = stored(row,col);
                (StorageKey::Keymap { layer, row, col }, StorageValue::KeyAction(action))
            },''')
    replace(rmk/'keymap/storage.rs','let row = row as usize;',
            '''let Some((row,col)) = crate::storage::schema::logical(row,col) else { return };
                let row = row as usize;''')
    ble=rmk/'split/ble'
    (ble/'selection.rs').write_text((HERE/'selection.rs').read_text())
    module=ble/'mod.rs'
    module.write_text(module.read_text()+'\n#[cfg(feature = "split_usb_receiver")]\nmod selection;\n')
    sec=ble/'security.rs'
    splice(sec,'static RECEIVER_SLOTS:', '#[cfg(not(feature = "split_usb_receiver"))]',
           'static ROOT_SLOT: Slot = Slot { marker: *b"'+ROOT_TAG.decode()+'", record: [0;36] };\n\n')
    splice(sec,'#[cfg(feature = "split_usb_receiver")]\npub(super) fn install_receiver','pub(super) fn install_half','')
    sec.write_text(sec.read_text().split('// Keep versioned, independent')[0]+(HERE/'keys.rs.in').read_text())
    central=ble/'central.rs'
    splice(central,'    use crate::cornix_commissioning::{HALVES, close, seconds_left};','async fn wait_until_wakeup',
           (HERE/'dispatcher.rs.in').read_text()+'\n')
    splice(central,'                    bench::change(id, |link| link.enter(Stage::Securing));',
           '                    bench::change(id, |link| link.enter(Stage::Discovery));','')
    replace(central,'match select(manager, setup_limit).await {','match select(manager, select(setup_limit,STOP[id].wait())).await {')
    replace(central,'Either::Second(()) => (Ok(()), 4),','Either::Second(_) => (Ok(()), 4),')
    patch_receiver(tree,rmk,screen)
    # Restrict scan notifications to this receiver's hint. Only encrypted proof authorizes input.
    replace(central,'            PERIPHERAL_FOUND.signal((id, addr));',
            '''            if id != super::security::advert_id(id & 1) { continue; }
            PERIPHERAL_FOUND.signal((id, addr));''')
    lib=tree/'firmware/receiver/vendor/trouble/host/src/lib.rs'
    manager=lib.with_name('connection_manager.rs')
    guard='    pub(crate) fn is_connected(&self, index: u8) -> bool {'
    replace(manager,guard,"""    pub(crate) fn all_disconnected(&self) -> bool {
        self.connections.borrow().iter().all(|c| c.state == ConnectionState::Disconnected)
    }

"""+guard)
    tests=tree/'reference/cornix_transport.rs'
    tests.write_text(tests.read_text().rstrip().removesuffix('}')+(HERE/'pair_test.rs.in').read_text()+'}\n')
    marker='    /// Add bond information for a peer device.'
    replace(lib,marker,(HERE/'stack.rs.in').read_text()+'\n'+marker)
    # Existing, locked transitive dependencies, no new packages or RMK feature flags.
    replace(rmk.parent/'Cargo.toml','[dependencies]\n',
            '[dependencies]\nhmac = {version="0.13", default-features=false}\nsha2 = {version="0.11", default-features=false}\n')
    lock=tree/'firmware/receiver/Cargo.lock'
    key='name = "rmk"\nversion = "0.9.0"\ndependencies = [\n'
    replace(lock,key,key+' "hmac",\n "sha2",\n')
    return meta
