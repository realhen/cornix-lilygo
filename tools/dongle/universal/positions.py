"""Physical switches become positions in one shared Vial matrix before BLE serialization."""
from pathlib import Path
import re
import tomllib
from boards import BOARDS, PINS, builtin
from generate import check, require, replace

LEFT = [
    'Escape Kc1 Kc2 Kc3 Kc4 Kc5 Escape No No',
    'Tab Q W E R T AudioMute No No',
    'LCtrl A S D F G CapsLock No No',
    'LShift Z X C V B LAlt Left Right',
    'LCtrl LGui LAlt MO(1) MO(3) Space LShift LT(1,Space) No',
]
RIGHT = [
    'Kc6 Kc7 Kc8 Kc9 Kc0 Backspace Delete RGui RCtrl',
    'Y U I O P Backspace Delete LGui No',
    'H J K L Semicolon Enter Backslash MouseBtn3 No',
    'N M Comma Dot Slash RShift RAlt Up Down',
    'Space MO(4) MO(2) Left Right MO(1) Enter Backspace RAlt',
]
ROWS, COLS = 5, 9

def virtual():
    pins = list(PINS.values())
    sides = []
    for i in range(2):
        enc = dict(pin_a=pins[14],pin_b=pins[15],phase='resolution',resolution=4,internal_pullup=True)
        # RMK needs shape metadata for the remote matrices. The S3 never scans these pins.
        sides.append(dict(rows=ROWS,cols=COLS,row_offset=i*ROWS,col_offset=0,
                     battery=dict(battery_adc_pin='vddh'),input_device=dict(encoder=[enc]),
                     matrix=dict(row_pins=pins[:ROWS],col_pins=pins[ROWS:14])))
    mapping = [[(i*ROWS+r,c) for i in range(2) for c in range(COLS)] for r in range(ROWS)]
    base = [a+' '+b for a,b in zip(LEFT,RIGHT)]
    nav = dict(zip('Q W E R T Y U I O P'.split(),'Kc1 Kc2 Kc3 Kc4 Kc5 Kc6 Kc7 Kc8 Kc9 Kc0'.split()))
    nav.update(A='LCtrl',S='LAlt',D='LGui',F='Tab',G='Escape',H='Left',J='Down',K='Up',L='Right',
               Z='Minus',X='Equal',C='Backslash',V='Quote',B='Semicolon',N='Home',M='End')
    fn = dict(zip('Q W E R T Y U I O P A S'.split(),[f'F{i}' for i in range(1,13)]))
    media = dict(Y='AudioMute',U='AudioVolDown',I='AudioVolUp',J='Home',K='PageDown',L='PageUp',P='End')
    symbols = dict(Q='Minus',W='Equal',E='Backslash',R='Quote',T='Semicolon',Y='Left',U='Down',I='Up',O='Right')
    layers = [base]+[[' '.join(layer.get(k,'_') for k in line.split()) for line in base]
                     for layer in (nav,fn,media,symbols)]
    return 'RMK USB',sides,mapping,layers

def physical(model, cornix):
    if model != 'cornix':
        desc = builtin(model)
        check(desc)
        return desc
    k = tomllib.loads(cornix)
    mapping = [[(int(a),int(b)) for a,b in re.findall(r'\((\d+),(\d+)\)',line)]
               for line in k['layout']['map'].strip().splitlines()]
    return 'CORNIX LP',k['split']['peripheral'],mapping,[k['keymap']['layer'][0]['keys'].strip().splitlines()]

def translate(desc):
    _,sides,layout,layers = desc
    result = []
    for side,part in enumerate(sides):
        available = ' '.join((LEFT,RIGHT)[side]).split()
        table = [[255]*part['cols'] for _ in range(part['rows'])]
        for row,actions in zip(layout,layers[0],strict=True):
            for (r,c),key in zip(row,actions.split(),strict=True):
                r -= part['row_offset']
                c -= part['col_offset']
                if 0 <= r < part['rows'] and 0 <= c < part['cols']:
                    require(table[r][c]==255 and key!='No' and key in available,'Unmapped or duplicate physical switch '+key)
                    # Preserve the same Vial position for e.g. the Q-row Backspace
                    # even if a keyboard has no number row or no outer columns.
                    words = actions.split()
                    logical = next((i for i,anchor in enumerate(('Kc1','Q','A','Z')) if anchor in words),4)
                    candidates = [i for i,action in enumerate(available) if action==key]
                    index = min(candidates,key=lambda i: abs(i//COLS-logical))
                    table[r][c] = index
                    available[index] = None
        require(all(available[i] is None for i in ([10,11] if not side else [9,10])),
                'Missing common Q/W or Y/U positions')
        result.append(table)
    require(sum(x!=255 for half in result for row in half for x in row)==sum(map(len,layout)), 'Lost switch')
    return result

def patch_sender(rmk, tables):
    path = rmk/'split/peripheral.rs'
    replace(path,'pub(crate) async fn run(&mut self) {','pub(crate) async fn run(&mut self, side: usize) {')
    replace(path,'peripheral.run().await;', 'peripheral.run(0).await;')
    ble = rmk/'split/ble/peripheral.rs'
    require(ble.read_text().count('peripheral.run()')==2,'BLE source drift')
    ble.write_text(ble.read_text().replace('peripheral.run()', 'peripheral.run(id)'))
    marker = 'self.split_driver.write(&e).await.ok();'
    replace(path,marker,'''let e = match e {
                        SplitMessage::Key(key) => {
                            use crate::event::KeyboardEventSource;
                            match key.source {
                                KeyboardEventSource::Key(p) => {
                                    let Some((row,col)) = universal_position(side, p.row, p.col) else { continue };
                                    SplitMessage::Key(KeyboardEvent::key(row, col, key.pressed))
                                }
                                _ => SplitMessage::Key(key),
                            }
                        }
                        other => other,
                    };
                    '''+marker)
    path.write_text(path.read_text()+rust_map(tables))

def rust_map(tables):
    return f"""
fn universal_position(side: usize, row: u8, col: u8) -> Option<(u8,u8)> {{
    let table: &[[u8; {len(tables[0][0])}]] = match side {{
        0 => &{tables[0]},
        1 => &{tables[1]},
        _ => return None,
    }};
    let i = *table.get(row as usize)?.get(col as usize)?;
    (i < {ROWS*COLS}).then_some((i / {COLS}, i % {COLS}))
}}
"""
