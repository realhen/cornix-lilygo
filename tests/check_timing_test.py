"""Synthetic timing replies, no device access."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_timing import both_active, decode_timing, describe

active = struct.pack("<3H6B", 6, 30, 600, 1, 1, 2, 2, 0, 0)
idle = struct.pack("<3H6B", 16, 200, 1500, 1, 1, 1, 1, 0, 0)
header = b"\x02\xf0CNT1\x00\x03"


class TimingCheck(unittest.TestCase):
    def test_confirmed_on_both(self):
        state = decode_timing(header + active * 2)
        self.assertTrue(both_active(state))
        self.assertEqual("\n".join(describe(state)).count("interval 7.5 ms"), 2)

    def test_fixed_profile(self):
        from check_links import both_idle
        fixed = struct.pack("<3H6B", 6, 99, 600, 1, 0, 0, 0, 0, 0)
        sleep = header[:-2] + b"\x01\x03"
        self.assertTrue(both_idle(decode_timing(sleep + fixed * 2)))
        self.assertTrue(both_active(decode_timing(header + fixed * 2)))
        self.assertFalse(both_active(decode_timing(sleep + fixed * 2)))
        self.assertFalse(both_idle(decode_timing(header + fixed * 2)))
        self.assertFalse(both_active(decode_timing(header + fixed + active)))
        self.assertFalse(both_idle(decode_timing(sleep + idle + fixed)))

    def test_no_false_pass(self):
        for frame in (header + active + idle, header + idle + active,
                      header[:-1] + b"\x01" + active * 2, header[:-2] + b"\x01\x03" + active * 2,
                      header + active + active[:6] + b"\x02" + active[7:],
                      header + active + bytes(12)):
            self.assertFalse(both_active(decode_timing(frame)))

    def test_old_or_invalid(self):
        for frame in (header + active, header.replace(b"CNT1", b"CNX1") + active * 2,
                      header + active + active[:6] + b"\x05" + active[7:]):
            with self.assertRaises(ValueError):
                decode_timing(frame)


if __name__ == "__main__":
    unittest.main()
