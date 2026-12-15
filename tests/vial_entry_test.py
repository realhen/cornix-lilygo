"""Run the real Mac Vial CLI with a synthetic HID device, never a USB connection."""
import contextlib
import io
import lzma
from pathlib import Path
import runpy
import struct
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


class Receiver:
    def __init__(self, idle=False, broken=False, fixed=False, fault=None, balanced=False,mode=None):
        self.mode=mode
        self.fixed, self.fault, self.balanced = fixed, fault, balanced
        self.idle, self.broken, self.time = idle, broken, 0
        self.definition = lzma.compress((ROOT / "firmware/receiver/vial.json").read_bytes(), preset=3)
        self.closed = False
        self.seen = set()

    def open_path(self, path):
        assert path == b"receiver"

    def write(self, report):
        assert len(report) == 33 and report[0] == 0 and report[9:] == bytes(24)
        self.request = report[1:]
        return len(report)

    def read(self, size, timeout):
        data = self.request
        cmd = data[:2]
        self.seen.add(data[:6] if cmd == b"\x02\xf0" else cmd)
        if cmd == b"\xfe\x00":
            result = struct.pack("<I", 6) + bytes.fromhex("b9bc09b29d374cea")
        elif cmd == b"\xfe\x01":
            result = struct.pack("<I", len(self.definition))
        elif cmd == b"\xfe\x02":
            offset = int.from_bytes(data[2:4], "little") * 32
            result = self.definition[offset:offset+32]
        elif cmd == b"\x02\x01":
            self.time += 2000
            result = cmd + self.time.to_bytes(4, "big")
        elif data[:6] == b"\x02\xf0CNX?":
            result = cmd + b"CNX1" + struct.pack("<II7BI", 100, 2, 0, 0, 3, 3, 3,
                                                  self.idle, 3 if self.idle and self.mode!=0 and not self.fixed and self.fault != "mask" else 0, self.time)
        elif data[:6] == b"\x02\xf0CNP?":
            result = cmd + b"CNP1" + struct.pack("<HHBBBHBBH",4110,4100,92,3,6,1,27,8,4)*2
        elif data[:6] == b"\x02\xf0CNB?":
            result = cmd + b"CNB1" + bytes([3,3,3,3,0,0]) + struct.pack("<BBII",5,0,10,100)*2
        elif data[:6] == b"\x02\xf0CNT?":
            profile = (16,200,1500) if self.idle else (6,30,600)
            if self.fixed and self.fault != "legacy":
                profile = (6,99,600)
            if self.balanced and self.fault != "legacy":
                profile = (16,259,1100) if self.idle else (12,30,600)
                if self.fault == "truncated":
                    profile = (16,3,1100)
            if self.mode is not None and self.fault!="legacy":
                profile=([(12,49,300)]*2,[(12,30,1000),(160,25,1100)],[(16,50,400),(16,259,1100)])[self.mode][self.idle]
            row = struct.pack("<3H6B", *profile,1,1,1,1,0,0)
            result = cmd + b"CNT1" + bytes([self.idle,3]) + row + (bytes(12) if self.broken else row)
        elif data[:6] == b"\x02\xf0CNS?" and (self.fixed or self.balanced):
            result = bytearray(cmd + b"CNS1" + struct.pack("<BBHBBBB",5,0,0 if self.idle else 280,self.idle,90,80,2 if self.balanced else 1))
            if self.mode is not None:
                import binascii
                result[13]=3
                result[6]=[5,30,9][self.mode]
                record=bytes([83,2,self.mode,5,30,9,20,50,0,4,20,3,1,11])
                result.extend(record+binascii.crc_hqx(record,65535).to_bytes(2,"little"))
            if isinstance(self.fault,tuple):
                off,value=self.fault
                result[off]=value
            result=bytes(result)
        else:
            if data[:6] == b"\x02\xf0CNS?":
                return data
            raise AssertionError("Unexpected HID request")
        return result.ljust(32, b"\0")

    def close(self):
        self.closed = True


class VialEntryTest(unittest.TestCase):
    def run_entry(self, fake, explicit=True):
        interface = dict(product_string="ESP32 RMK Dongle", usage_page=0xff60, usage=0x61, path=b"receiver")
        hid = types.SimpleNamespace(enumerate=lambda *args: [interface], device=lambda: fake)
        mode = "--require-idle" if fake.idle else "--require-active"
        script = str(ROOT / "scripts/check_lilygo_vial.py")
        with patch.dict(sys.modules, {"hid": hid}), \
             patch("subprocess.check_output",return_value="ESP32 RMK Dongle@00123400 "), \
             patch("time.sleep"), patch.object(sys, "argv",[script,"--split","--power","--require-secure",mode]+(["--settings"] if explicit and (fake.fixed or fake.balanced) else [])), \
             contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(script, run_name="__main__")

    def test_live_entry_point_with_simulated_replies(self):
        for idle in (True, False):
            fake = Receiver(idle)
            self.run_entry(fake)
            self.assertTrue(fake.closed)
            for ext in (b"CNX?", b"CNT?", b"CNB?", b"CNP?"):
                self.assertIn(b"\x02\xf0"+ext,fake.seen)

    def test_balanced_profiles_through_entry_point(self):
        for idle in (True,False):
            self.run_entry(Receiver(idle=idle,balanced=True))
        for idle,fault in [(True,"legacy"),(False,"legacy"),(True,"truncated"),(True,"mask"),
                           (True,(13,1)),(False,(13,3))]:
            with self.subTest(idle=idle,fault=fault), self.assertRaises(SystemExit):
                self.run_entry(Receiver(idle=idle,balanced=True,fault=fault))

    def test_detect_profile_before_asserting_timing(self):
        for idle in (False, True):
            for mode in range(3):
                self.run_entry(Receiver(idle=idle,balanced=True,mode=mode),explicit=False)

    def test_receiver_profiles(self):
        for mode in range(3):
            for idle in (True,False):
                self.run_entry(Receiver(idle=idle,balanced=True,mode=mode))
                for fault in ("legacy",(28,0),(6,1)):
                    with self.subTest(mode=mode,idle=idle,fault=fault), self.assertRaises(SystemExit):
                        self.run_entry(Receiver(idle=idle,balanced=True,mode=mode,fault=fault))

    def test_fixed_settings_through_entry_point(self):
        for asleep in (True,False):
            fake=Receiver(idle=asleep,fixed=True)
            self.run_entry(fake)
            self.assertIn(b"\x02\xf0CNS?",fake.seen)
            self.assertTrue(fake.closed)

    def test_reject_incoherent_or_malformed_settings(self):
        for idle,fault in [(True,"legacy"),(False,"legacy"),(False,(10,1)),(True,(8,1)),
                           (False,(9,9)),(False,(11,101)),(False,(12,240)),(True,(10,2))]:
            fake=Receiver(idle=idle,fixed=True,fault=fault)
            with self.subTest(idle=idle,fault=fault),self.assertRaises(SystemExit):
                self.run_entry(fake)
            self.assertTrue(fake.closed)

    def test_right_pending_cannot_pass(self):
        fake = Receiver(broken=True)
        with self.assertRaisesRegex(SystemExit,"active profiles"):
            self.run_entry(fake)
        self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
