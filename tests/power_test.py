"""Check the same two 13-byte rows used by the browser and the receiver."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from check_power import describe_power


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.data = bytearray(b'\x02\xf0CNP1' +
            struct.pack('<HHBBBHBBH', 4110, 4090, 90, 3, 4, 1, 27, 8, 9) +
            struct.pack('<HHBBBHBBH', 0, 0, 255, 0, 255, 0, 0, 0, 0))

    def test_ready_and_offline(self):
        left, right = describe_power(self.data)
        for item in ('4110 mV raw', '4090 mV filtered', 'USB present',
                     'charge pin active', 'to sleep pending', '0x08'):
            self.assertIn(item, left)
        self.assertIn('no power data', right)
        self.data[12] = 95
        self.assertNotIn('4110', describe_power(self.data)[0])

    def test_reject_invalid_values(self):
        for index, bad in ((5, 0), (7, 80), (10, 110), (11, 4), (15, 6), (23, 99)):
            broken = self.data.copy()
            broken[index] = bad
            with self.assertRaises(ValueError):
                describe_power(broken)
