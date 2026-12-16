"""Build the current browser receiver once, and a checked pin map per nRF pair."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools/dongle'
sys.path[:0] = [str(TOOLS/'universal'), str(TOOLS/'keyboard_profiles')]
from generate import make_layout, replace, require
from models import MODEL_IDS, title_source
from positions import physical, translate, virtual
from board_defaults import compile_profiles, definition, legend, positions
from receiver import adapt_matrix_test, storage_mapping

RMK = ROOT/'.upstream/rmk/rmk/src'
HALF = ROOT/'firmware/peripherals'
RX = ROOT/'firmware/receiver'
ORIGINAL = ROOT/'.upstream/profile-original'


def receiver():
    # Save only the source inputs needed to build several pairs in one checkout.
    ORIGINAL.mkdir()
    for name in ['keyboard.toml', 'vial.json', 'src/left.rs', 'src/right.rs', 'src/wake.rs']:
        (ORIGINAL/Path(name).name).write_bytes((HALF/name).read_bytes())
    cornix = (ORIGINAL/'keyboard.toml').read_text()
    desc = virtual()
    # Retain every legacy binding and use spare symbol-layer positions.
    symbols = desc[3][4]
    cells = symbols[2].split()
    for index, action in [(1,'LeftBracket'),(2,'RightBracket'),(3,'Grave')]:
        require(cells[index]=='_', 'Reserved symbol position changed')
        cells[index] = action
    symbols[2] = ' '.join(cells)
    layout, vial, halves = make_layout(desc)
    head = (RX/'keyboard.toml').read_text().split('[[split.peripheral]]')[0]
    head = head.replace('name = "Cornix LP"', 'name = "RMK USB"').replace('channel_size = 64', 'channel_size = 128')
    head = head.replace('unlock_keys = [[1, 3], [1, 4]]', 'unlock_keys = [[1, 1], [1, 2]]')
    (RX/'keyboard.toml').write_text(head + layout)
    (RX/'vial.json').write_text(json.dumps(vial, indent=2)+'\n')
    # Distinct Vial UID for the shared logical grid. Keep legacy storage coordinates.
    replace(RX/'build.rs', '0xB9, 0xBC, 0x09, 0xB2, 0x9D, 0x37, 0x4C, 0xEA',
            '0x45, 0x53, 0x50, 0x33, 0x32, 0x52, 0x4D, 0x01')
    checker = ROOT/'scripts/check_lilygo_vial.py'
    replace(checker, "reply[4:12] == bytes.fromhex('b9bc09b29d374cea')",
            "reply[4:11] == bytes.fromhex('4553503332524d') and reply[11] <= "+str(max(MODEL_IDS.values())))
    replace(checker, "definition == json.loads(Path('firmware/receiver/vial.json').read_text())",
            "definition == (json.loads(Path('.upstream/defaults.json').read_text())[str(reply[11])][0] if reply[11] else json.loads(Path('firmware/receiver/vial.json').read_text()))")
    replace(ROOT/'tests/vial_entry_test.py', 'b9bc09b29d374cea','4553503332524d00')
    adapt_matrix_test(ROOT)
    held = (TOOLS/'keyboard_profiles/held.rs.in').read_text().replace('@HALVES@',str(halves))
    (RMK/'cornix_held.rs').write_text(held + """
pub(crate) fn any_down() -> bool {
    DOWN.iter().flatten().any(|bits| bits.load(Relaxed) != 0)
}
""")
    schema = RMK/'storage/schema.rs'
    schema.write_text(schema.read_text()+storage_mapping(cornix))
    replace(schema, '} => (StorageKey::Keymap { layer, row, col }, StorageValue::KeyAction(action)),',
            '''} => {
                let (row,col) = stored(row,col);
                (StorageKey::Keymap { layer, row, col }, StorageValue::KeyAction(action))
            },''')
    replace(RMK/'keymap/storage.rs','let row = row as usize;',
            '''let Some((row,col)) = crate::storage::schema::logical(row,col) else { return };
                let row = row as usize;''')
    subprocess.run(['patch','-p1','-f','-F0','-s'], cwd=RMK.parent.parent, check=True,
                   input=(ROOT/'reference/profile-release.patch').read_bytes())
    subprocess.run(['patch','-p1','-f','-F0','-s'], cwd=RMK.parent.parent, check=True,
                   input=(ROOT/'reference/profile-actions.patch').read_bytes())
    replace(RMK.parent.parent/'rmk-config/src/resolved/hardware.rs',
            'BatteryConfig::resolve(self.resolve_battery_config(Some(id))?, &chip)',
            'BatteryConfig::resolve(self.resolve_battery_config(Some(id))?, &ChipModel { '
            'series: ChipSeries::Nrf52, chip: "nrf52840".into(), board: None })')
    defaults = {}
    maps = []
    catalog = []
    for name, code in MODEL_IDS.items():
        board = physical(name, cornix)
        catalog.append(dict(name=name, id=code, label=board[0], keys=sum(map(len,board[2]))))
        tables = translate(board)
        if name == 'cornix':
            order = [legend(cell) for row in positions(board,tables) for cell in row]
            (ROOT/'.upstream/cornix_order.json').write_text(json.dumps(order))
        defaults[code] = definition(name,board,tables,ORIGINAL/'vial.json')
        for side, table in enumerate(tables):
            maps.append(f'        ({code},{side}) => {table}.get(row as usize)?.get(col as usize).copied()?,')
    (ROOT/'.upstream/catalog.json').write_text(json.dumps(catalog))
    (ROOT/'.upstream/defaults.json').write_text(json.dumps(defaults))
    compile_profiles(defaults, RMK/'split')
    actions = (ROOT/'reference/profile_actions.rs.in').read_text()
    (RMK/'split/defaults.rs').write_text(actions.replace('@MAX_ID@', str(max(defaults))))
    model = title_source() + (ROOT/'reference/profile_map.rs.in').read_text().replace('@MAPS@', '\n'.join(maps))
    (RMK/'split/model.rs').write_text(model)
    replace(ROOT/'src/lib.rs','b"CORNIX LP"', 'b"RMK USB"')
    replace(RX/'src/screen.rs', '        let timer = Countdown::for_footer(',
            '        rmk::split::model::MODELS.render(&mut lines[0], ready);\n        rmk::split::model::footer(&mut lines[3]);\n        let timer = Countdown::for_footer(')
    checks = (ROOT/'reference/profile_test.rs.in').read_text()
    counts = ', '.join(f"({item['id']}, {item['keys']})" for item in catalog)
    (ROOT/'tests/profile_runtime.rs').write_text(
        checks.replace('@COUNTS@', counts).replace('@STORAGE@', storage_mapping(cornix)))


def half(name):
    require(name in MODEL_IDS, 'Unsupported keyboard profile')
    for src in ORIGINAL.iterdir():
        (HALF/('src' if src.suffix=='.rs' else '')/src.name).write_bytes(src.read_bytes())
    (RMK/'profile_id.rs').write_text(f'pub const MODEL_ID: u8 = {MODEL_IDS[name]};\n')
    if name == 'cornix':
        return
    board = physical(name, '')
    layout, vial, _ = make_layout(board)
    require('P0_13' not in layout, 'nice!nano external supply conflicts with scan pins')
    head = (HALF/'keyboard.toml').read_text().split('[[split.peripheral]]')[0]
    head = head.replace('"Cornix LP"', json.dumps(board[0])).replace('"Jezail Funder"', '"RMK"')
    (HALF/'keyboard.toml').write_text(head+layout)
    (HALF/'vial.json').write_text(json.dumps(vial,indent=2)+'\n')
    for side in ['left','right']:
        path = HALF/f'src/{side}.rs'
        before = next(l.strip() for l in path.read_text().splitlines() if 'Wake::init(' in l)
        replace(path,before,'crate::wake::Wake::init(p.P0_13, OFFSET_MV)')
    # nice!nano has no common charger-status or LED supply pin. These may be matrix pins.
    wake = HALF/'src/wake.rs'
    code = wake.read_text()
    code = code[:code.index('use embassy_nrf::{\n')] + """use embassy_nrf::{Peri, gpio::{Level, Output, OutputDrive, Pin}, pac::POWER};
use rmk::cornix_commissioning::{power::USB, sensor};

// The nice!nano v2 external supply is active high. No OLED or RGB
// driver is running. Keep it off without claiming a charge-status pin.
pub struct Wake { _external: Output<'static> }
impl Wake {
    fn flags(&self) -> u8 {
        if POWER.usbregstatus().read().vbusdetect() { USB } else { 0 }
    }
    pub fn init(external: Peri<'static, impl Pin>, offset_mv: i16) -> Self {
""" + code[code.index('        // Embassy uses'):code.index('        let board = Self')] + """
        let board = Self { _external: Output::new(external, Level::Low, OutputDrive::Standard) };
""" + code[code.index('        sensor::init'):]
    wake.write_text(code)


if __name__ == '__main__':
    half(sys.argv[1])
