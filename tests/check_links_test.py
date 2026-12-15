"""Synthetic CNB1 snapshots. Never opens the keyboard."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_links import both_idle, both_secure, decode_links, describe_links


class LinkCheck(unittest.TestCase):
    row = struct.pack("<BBII", 5, 0, 23, 101)
    frame = b"\x02\xf0CNB1" + bytes([3,3,3,3,8,9]) + row * 2

    def test_active(self):
        snap = decode_links(self.frame)
        self.assertTrue(both_secure(snap))
        self.assertIn("101 ms ago", " ".join(describe_links(snap)))

    def test_downgrade_and_ambiguous_status(self):
        for off, value in [(5,50),(6,1),(7,2),(8,1),(9,0),(12,4),(13,8),(22,6)]:
            data = bytearray(self.frame)
            data[off] = value
            with self.assertRaises(ValueError):
                decode_links(bytes(data))
        with self.assertRaises(ValueError):
            decode_links(self.frame[:-1])

    def test_subscription_only_and_sibling(self):
        right = struct.pack("<BBII", 4, 5, 0, 0xffffffff)
        frame = self.frame[:9] + bytes([1]) + self.frame[10:22] + right
        snap = decode_links(frame)
        self.assertFalse(both_secure(snap))
        self.assertIn("never", " ".join(describe_links(snap)))

    def test_idle_confirmation_requires_two_observations(self):
        ok = (16,200,1500,1)
        self.assertTrue(both_idle((1,3,[ok,ok])))
        for s in [(1,1,[ok,ok]), (0,3,[ok,ok]), (1,3,[ok, (16,200,1500,2)]),
                  (1,3,[(6,30,600,1),ok]), (1,3,[ok,(160,20,1500,1)])]:
            self.assertFalse(both_idle(s))


if __name__ == "__main__":
    unittest.main()
