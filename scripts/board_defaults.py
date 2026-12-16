"""Compile the portable part of each shield's defaults into VIA keycodes."""
import json
import lzma
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]/'tools/dongle/keyboard_profiles/defaults'
CODES = {'.': 1, '_': 0, 'CAPS_WORD': 0x7c73, 'C_MUTE': 168, 'C_VOL_UP': 169,
         'C_VOL_DN': 170, 'C_NEXT': 171, 'C_PREV': 172, 'C_PP': 174,
         'LANG1': 144, 'LANG2': 145, 'K_APP': 101, 'K_CMENU': 101,
         'K_UNDO': 122, 'K_CUT': 123, 'K_COPY': 124, 'K_PASTE': 125}
for first, names in [
    (4, list('ABCDEFGHIJKLMNOPQRSTUVWXYZ')),
    (30, ['N'+s for s in '1234567890']),
    (40, 'RET ESC BSPC TAB SPACE MINUS EQUAL LBKT RBKT BSLH NONUS SEMI SQT GRAVE COMMA DOT FSLH CAPS'.split()),
    (58, ['F'+str(i) for i in range(1,13)]),
    (70, 'PSCRN SLCK PAUSE_BREAK INS HOME PG_UP DEL END PG_DN RIGHT LEFT DOWN UP KP_NUM KP_SLASH KP_MULTIPLY KP_MINUS KP_PLUS KP_ENTER KP_N1 KP_N2 KP_N3 KP_N4 KP_N5 KP_N6 KP_N7 KP_N8 KP_N9 KP_N0 KP_DOT'.split()),
    (224, 'LCTRL LSHFT LALT LGUI RCTRL RSHFT RALT RGUI'.split()),
]:
    CODES.update({name:first+i for i,name in enumerate(names)})
for name,key in zip('EXCL AT HASH DLLR PRCNT CARET AMPS STAR LPAR RPAR UNDER PLUS LBRC RBRC PIPE COLON TILDE'.split(),
                    'N1 N2 N3 N4 N5 N6 N7 N8 N9 N0 MINUS EQUAL LBKT RBKT BSLH SEMI GRAVE'.split(),strict=True):
    CODES[name] = 0x200 | CODES[key]
for alias, key in dict(ENTER='RET',DOLLAR='DLLR',ASTRK='STAR',CLCK='CAPS',LWIN='LGUI',
                       RWIN='RGUI',PERIOD='DOT',SLASH='FSLH').items():
    CODES[alias] = CODES[key]


def via(token):
    if ':' not in token:
        return CODES[token]
    hold, tap = token.split(':')
    if hold == 'MO':
        return 0x5220 + int(tap)
    assert CODES[tap] < 256, token
    if hold.isdigit():
        return 0x4000 | int(hold)<<8 | CODES[tap]
    mod = CODES[hold] - 224
    assert 0 <= mod < 8
    return 0x2000 | ((mod//4 * 16 + (1 << (mod%4))) << 8) | CODES[tap]


def layers(name):
    base = name.removeprefix('aurora-')
    source = 'corne' if name == 'corne-5' else base
    text = (DATA/(source+'.txt')).read_text().strip()
    maps = [[row.split() for row in block.splitlines()] for block in text.split('\n\n')]
    if name == 'corne-5':
        for layer in maps:
            layer[:-1] = [r[1:-1] for r in layer[:-1]]
        maps[0][-1] = 'LGUI MO:1 SPACE RET MO:2 BSPC'.split()
        maps[0][1][0] = 'LSHFT:A'
        maps[0][1][1] = 'LCTRL:S'
        maps[0][1][2] = 'LALT:D'
        maps[2][1][1] = 'SQT'  # The sixth column normally carries Quote.
    if name == 'iris':
        maps[0][-1][-1] = 'RALT:BSPC'
    if name == 'kyria':
        # The stock function layer contains only Bluetooth host controls.
        maps[1][0] = 'ESC N1 N2 N3 N4 N5 N6 N7 N8 N9 N0 GRAVE'.split()
        maps[1][1] = 'LCTRL MINUS EQUAL LBKT RBKT BSLH LEFT DOWN UP RIGHT SEMI SQT'.split()
    # A second hold on an unused thumb binding adds the missing common keys.
    # Avoid hiding the layer key or making the function row depend on itself.
    thumb = next(i for i,k in enumerate(maps[0][-1]) if k in ('SPACE','LSHFT:SPACE','ENTER','RET')
                 and maps[1][-1][i] in ('.','SPACE','RET'))
    maps[1][-1][thumb] = 'MO:4'
    utility = dict(zip('Q W E R T Y U I O P A S D F G H J K L SEMI Z X C V B N M COMMA DOT FSLH'.split(),
                       'F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 TAB ESC GRAVE LEFT DOWN UP RIGHT BSPC MINUS EQUAL LBKT RBKT BSLH DEL HOME END PG_UP PG_DN'.split(),strict=True))
    utility['SQT'] = 'BSPC'
    extra = [[utility.get(k.split(':')[-1],'.') for k in row] for row in maps[0]]
    while len(maps)<4:
        maps.append([['.']*len(row) for row in maps[0]])
    return maps+[extra]


def positions(board, tables):
    _, parts, layout, _ = board
    def logical(r,c):
        for side, part in enumerate(parts):
            y,x = r-part['row_offset'], c-part['col_offset']
            if 0<=y<part['rows'] and 0<=x<part['cols']:
                p = tables[side][y][x]
                assert p < 45
                return p+side*45
        raise ValueError('Unknown switch')
    return [[logical(*key) for key in row] for row in layout]


def keycodes(name, coords, knobs):
    codes = []
    for layer, rows in enumerate(layers(name)):
        keys = [int(layer!=0)]*90
        for cells, bindings in zip(coords,rows,strict=True):
            for pos, token in zip(cells, bindings,strict=True):
                keys[pos] = via(token)
        codes.extend(keys)
    codes += [1]*(900-len(codes))
    for layer in range(10):
        for idx in range(2):
            pair = ['C_VOL_UP','C_VOL_DN'] if idx==0 else ['PG_UP','PG_DN']
            if name=='lotus58':
                if idx==0:
                    pair.reverse()
                elif layer==1:
                    pair = ['C_NEXT','C_PREV']
            codes.extend([via(k) for k in pair] if idx<knobs else [0,0])
    return codes


def legend(pos):
    return f'{pos//9},{pos%9}'


def geometry(name, coords, knobs):
    path = DATA/(name.removeprefix('aurora-')+'.geometry')
    rows = []
    if path.exists():
        # ZMK units are hundredths of a key or a degree. Each KLE row starts
        # a new rotation group, so offsets are relative to that group's origin.
        lines = path.read_text().splitlines()
        for pos,line in zip((p for row in coords for p in row), lines, strict=True):
            w,h,x,y,r,rx,ry = [int(s)/100 for s in line.split()]
            rows.append([dict(w=w,h=h,r=r,rx=rx,ry=ry,x=round(x-rx,2),y=round(y-ry,2)),legend(pos)])
    else:
        # Shield supplies switch order but no KLE coordinates.
        width = max(map(len,coords))//2
        for row in coords:
            keys = list(map(legend,row))
            half = len(row)//2
            rows.append([{'x':width-half}]+keys[:half]+[{'x':1}]+keys[half:])
    if knobs:
        rows.append([dict(r=0,rx=0,ry=0,y=len(coords)+1)]+
                    [f'{i},{d}'+'\n'*9+'e' for i in range(knobs) for d in (0,1)])
    return rows


def definition(name, board, tables, original):
    label, sides, _, _ = board
    coords = positions(board,tables)
    knobs = sum(bool(s.get('input_device',{}).get('encoder')) for s in sides)
    if name == 'cornix':
        rows = json.loads(original.read_text())['layouts']['keymap']
        for row in rows:
            for i,k in enumerate(row):
                if isinstance(k,str) and '\n' not in k:
                    r,c = map(int,k.split(','))
                    row[i] = legend(45*(r//4)+tables[r//4][r%4][c])
        codes = []
    else:
        rows = geometry(name,coords,knobs)
        codes = keycodes(name,coords,knobs)
    vial = dict(name=label,productId='0x4643',vendorId='0x4C4B',lighting='none',
                matrix=dict(rows=10,cols=9),layouts=dict(keymap=rows))
    return vial,codes


def compile_profiles(profiles, out):
    # XZ uses the same format as the single-definition RMK build script.
    data = []
    for model,(vial,codes) in profiles.items():
        encoded = json.dumps(vial,separators=(',',':')).encode()
        compressed = lzma.compress(encoded,preset=6)
        assert len(compressed) < 16384
        data.append(f'    {model} => (&{list(compressed)}, &{codes}),')
    (out/'profile_data.rs').write_text('''fn data(id:u8) -> (&'static [u8], &'static [u16]) {
    match id {
'''+'\n'.join(data)+'''
        _ => (&[], &[]),
    }
}
''')
