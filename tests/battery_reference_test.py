import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from battery_reference import compare, report


class BatteryReferenceTest(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(sequence=i, left_usb="0", left_charging="0", left_raw_mv=4100-i,
                          right_usb="0", right_charging="0", right_raw_mv=4010-i) for i in range(3)]
        self.refs = [dict(sequence=i, side=side, meter_mv=4080-i if side=="left" else 4025-i)
                     for side in ("left","right") for i in range(3)]

    def test_offsets_are_per_board_and_signed(self):
        result = compare(self.rows, self.refs)
        self.assertEqual(result, {"left": [-20]*3, "right": [15]*3})
        self.assertIn("OFFSET_MV = -20", report("left", result["left"]))

    def test_withhold_unreliable_corrections(self):
        for differences in ([], [1, 2], [-10, 5, 20], [110, 110, 110]):
            self.assertNotIn("OFFSET_MV", report("left", differences))
        for bad in (self.refs*2, [dict(sequence=4, side="left", meter_mv=4000)]):
            with self.assertRaises(ValueError):
                compare(self.rows, bad)
        for state in ("1", ""):
            self.rows[0]["left_usb"] = state
            with self.assertRaises(ValueError):
                compare(self.rows, self.refs)
