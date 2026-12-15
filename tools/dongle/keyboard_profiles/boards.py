"""Only the nice!nano v2 Pro Micro wiring listed in SOURCES.md is supported."""
from dataclasses import dataclass

# Connector position to nRF52840 port/pin. D0 and D1 are different signals.
PINS = dict(zip([0,1,2,3,4,5,6,7,8,9,10,14,15,16,18,19,20,21],
                "P0_08 P0_06 P0_17 P0_20 P0_22 P0_24 P1_00 P0_11 P1_04 P1_06 P0_09 P1_11 P1_13 P0_10 P1_15 P0_02 P0_29 P0_31".split()))

@dataclass(frozen=True)
class Shield:
    label: str
    rows: tuple
    cols: tuple
    thumbs: tuple
    inner: tuple = ()
    encoders: tuple = ()
    trim: int = 0
    right: tuple = ()
    row2col: bool = False
    outer_key: bool = False
    middle_key: bool = False

CORNE = (21,20,19,18,15,14)
SIX = (19,18,15,14,16,10)
FIVE = (5,6,7,8,9)
BOARDS = {
    "corne": Shield("CORNE", (4,5,6,7), CORNE, (3,4,5)),
    "corne-5": Shield("CORNE 5", (4,5,6,7), CORNE, (3,4,5), trim=1),
    "lily58": Shield("LILY58", FIVE, SIX, (1,2,3,4), ((4,5),), ((21,20),)),
    "sofle": Shield("SOFLE", FIVE, SIX, (0,1,2,3,4), ((4,5),), ((21,20),(20,21))),
    "iris": Shield("IRIS", (6,7,8,0,4), SIX, (3,4,5), ((4,2),)),
    "kyria": Shield("KYRIA", (8,7,6,4), CORNE+(16,10), (3,4,5,6,7), ((2,6),(2,7)), ((9,5),(5,9))),
    "aurora-corne": Shield("A CORNE", (6,7,8,9), (16,10,14,15,18,19), (3,4,5),
                           encoders=((4,5),(19,18)), right=((15,14,16,10),(9,8,7,6,5,4))),
    "aurora-lily58": Shield("A LILY58", (21,19,6,7,8), (9,18,15,14,16,10), (2,3,4,5),
                            ((4,1),), ((5,4),(18,19)), right=((21,4,14,16,10),(9,8,7,6,5,15)),row2col=True),
    "jorne": Shield("JORNE", (4,5,6,7), CORNE, (3,4,5), outer_key=True),
    "helix": Shield("HELIX", (4,5,6,7,8), CORNE+(16,), tuple(range(7)), ((3,6),)),
    "lotus58": Shield("LOTUS58", (4,5,6,7,8), (15,16,14,10,18,19), (1,2,3,4),
                      ((4,5),), ((21,20),(20,21)), middle_key=True),
    "sweep": Shield("SWEEP", (), (7,18,19,20,21,15,14,16,10,1,2,3,4,5,6,8,9), (3,4)),
}

def builtin(name):
    board = BOARDS[name]
    pins = [PINS[p] for p in board.cols]
    count = len(board.rows) or 4
    width = len(board.cols) if board.rows else 5
    sides = []
    for side in range(2):
        if board.rows:
            matrix = dict(row_pins=[PINS[p] for p in board.rows],
                          col_pins=pins if not side else pins[::-1])
            if side and board.right:
                r,c=board.right
                matrix=dict(row_pins=[PINS[p] for p in r], col_pins=[PINS[p] for p in c])
            if board.row2col:
                matrix['row2col']=True
        else:
            direct = [pins[i:i+5] for i in (0,5,10)] + [['_']*3+pins[-2:]]
            matrix = dict(matrix_type='direct_pin', direct_pin_low_active=True,
                          direct_pins=[row[::-1] if side else row for row in direct])
        half = dict(rows=count, cols=width, row_offset=side*count, col_offset=0,
                    matrix=matrix, battery=dict(battery_adc_pin='vddh'))
        if side < len(board.encoders):
            a,b = board.encoders[side]
            enc = dict(pin_a=PINS[a],pin_b=PINS[b],internal_pullup=True,phase="resolution",resolution=4)
            half['input_device'] = {'encoder':[enc]}
        sides.append(half)

    # Left from outside to inside. The right scan pins are already reversed.
    mapping, keys = [], []
    def add(left, actions):
        right = [(r+count,width-1-c) for r,c in reversed(left)]
        assert len(actions.split()) == 2*len(left)
        mapping.append(left+right)
        keys.append(actions)
    if count==5:
        add([(0,i) for i in range(6)], "Escape Kc1 Kc2 Kc3 Kc4 Kc5 Kc6 Kc7 Kc8 Kc9 Kc0 Backspace")
    alpha = [
        "Tab Q W E R T Y U I O P Backspace",
        "LCtrl A S D F G H J K L Semicolon Enter",
        "LShift Z X C V B N M Comma Dot Slash RShift",
    ]
    for idx,letters in enumerate(alpha):
        left = [(idx+count-4,c) for c in range(board.trim,min(6,width))]
        actions = letters.split()
        if len(left)==5:
            actions = actions[1:-1]
        if idx==0 and board.outer_key:
            left.insert(0,(3,0))
            actions=['Escape',*actions,'Delete']
        if idx==1 and board.middle_key:
            left.append((4,0))
            actions[6:6]=['AudioMute','Delete']
        if idx==2 and board.inner:
            left.extend(board.inner)
            middle = ['AudioMute','LAlt','RAlt','Delete'] if len(board.inner)==2 else ['Escape','Delete']
            actions[6:6] = middle
        add(left,' '.join(actions))
    thumbs = {7:"LCtrl LGui LAlt Left Right MO(1) Space Enter MO(1) Up Down RAlt RGui RCtrl",
              2:"LShift LT(1,Space) Backspace Enter",
              3:"LShift MO(1) Space Enter Backspace LGui",
              4:"LGui LAlt MO(1) Space Enter MO(1) Backspace RAlt",
              5:"LCtrl LGui LAlt MO(1) Space Enter MO(1) Backspace RAlt RCtrl"}
    add([(count-1,c) for c in board.thumbs], thumbs[len(board.thumbs)])
    nav = dict(zip("Q W E R T Y U I O P".split(),"Kc1 Kc2 Kc3 Kc4 Kc5 Kc6 Kc7 Kc8 Kc9 Kc0".split()))
    nav.update(A='LCtrl',S='LAlt',D='LGui',F='Tab',G='Escape',H='Left',J='Down',K='Up',L='Right',
               Z='Minus',X='Equal',C='Backslash',V='Quote',B='Semicolon',N='Home',M='End')
    layers = [keys, [' '.join(nav.get(k,'_') for k in line.split()) for line in keys]]
    return board.label,sides,mapping,layers
