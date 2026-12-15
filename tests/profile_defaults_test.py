"""Check physical coverage and portable key behavior in the prepared browser edition."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from board_defaults import layers, via
import profiles


@unittest.skipUnless((ROOT/'.upstream/defaults.json').exists(), 'prepare_browser.py required')
class ProfileDefaults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = json.loads((ROOT/'.upstream/defaults.json').read_text())
        cls.catalog = json.loads((ROOT/'.upstream/catalog.json').read_text())

    def test_all_switches_and_knobs_in_vial(self):
        original = (ROOT/'.upstream/profile-original/keyboard.toml').read_text()
        for item in self.catalog:
            with self.subTest(board=item['name']):
                definition, codes = self.bundle[str(item['id'])]
                self.assertEqual(definition['name'], item['label'])
                keys = [k for row in definition['layouts']['keymap'] for k in row if isinstance(k,str)]
                switches = [s for s in keys if '\n' not in s]
                self.assertEqual(len(switches), item['keys'])
                self.assertEqual(len(set(keys)), len(keys))
                board = profiles.physical(item['name'], original)
                positions = {f'{side*5+v//9},{v%9}' for side,table in enumerate(profiles.translate(board))
                             for row in table for v in row if v<45}
                self.assertEqual(positions,set(switches))
                knobs = sum(len(part.get('input_device',{}).get('encoder',[])) for part in board[1])
                self.assertEqual(len(keys)-len(switches), knobs*2)
                self.assertEqual(len(codes), 940 if item['id']!=1 else 0)

    def test_every_populated_layer_is_reachable(self):
        for item in self.catalog:
            if item['id']==1:
                continue
            with self.subTest(board=item['name']):
                definition, codes = self.bundle[str(item['id'])]
                physical = {9*int(k[0])+int(k[2]) for row in definition['layouts']['keymap']
                            for k in row if isinstance(k,str) and '\n' not in k}
                # Independently walk the actual VIA actions, including layer taps.
                pending, seen, taps = {0}, set(), set()
                while pending:
                    level = pending.pop()
                    seen.add(level)
                    for pos in physical:
                        code = codes[level*90+pos]
                        if 0x5220 <= code < 0x5240:
                            pending.add(code-0x5220)
                        elif 0x4000 <= code < 0x5000:
                            pending.add((code>>8)&15)
                        if not 0x5000 <= code:
                            taps.add(code & 255)
                    pending -= seen
                populated = {layer for layer in range(10)
                             if any(codes[90*layer+i]>1 for i in physical)}
                self.assertEqual(seen,populated)
                # Letters, digits, Enter through backslash, punctuation and F1-F12.
                required = set(range(4,50)) | set(range(51,57)) | set(range(58,70))
                self.assertFalse(required-taps, f'Unreachable HID usages {required-taps}')
                self.assertEqual([codes[k] for k in (10,11)], [20,26])  # Q + W

    def test_shield_examples(self):
        self.assertEqual(layers('lily58')[0][-1], 'LALT LGUI MO:1 SPACE RET MO:2 BSPC RGUI'.split())
        self.assertEqual(layers('lily58')[0][3][6:8], ['LBKT','RBKT'])
        self.assertEqual(layers('corne')[2][1][8:10], ['LBKT','RBKT'])
        self.assertEqual(layers('sweep')[0][1][0], 'LSHFT:A')
        self.assertEqual(via('LSHFT:A'),0x2204)
        self.assertEqual(via('2:TAB'),0x422b)
        self.assertEqual(via('EXCL'),0x021e)
        self.assertEqual(self.bundle['5'][1][900:904],[169,170,75,78])
        self.assertEqual(self.bundle['12'][1][904:908],[170,169,171,172])
