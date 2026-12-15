"""Check merged ESP32-S3 image bounds and partition table."""
from pathlib import Path
import hashlib
import struct
import sys

p = Path(sys.argv[1])
b = p.read_bytes()
assert b[0] == 0xe9 and b[0x10000] == 0xe9
assert (b[3] >> 4) == 4, "not 16 MiB"
assert struct.unpack_from("<H", b, 12)[0] == 9, "not ESP32-S3"
table = b[0x8000:0x9000]
parts = {}
for i in range(0, len(table), 32):
    row = table[i:i+32]
    if row[:2] == b"\xeb\xeb":
        assert row[16:] == hashlib.md5(table[:i]).digest()
        break
    magic, ty, sub, start, size, name, flags = struct.unpack("<HBBII16sI", row)
    assert magic == 0x50aa
    parts[name.rstrip(b"\x00").decode()] = (ty, sub, start, size)
else:
    raise ValueError("no partition-table checksum")
assert parts["factory"] == (0, 0, 0x10000, 0x300000)
assert parts["battery"] == (1, 6, 0xe80000, 0x80000)
assert parts["rmk_store"][2:] == (0xf00000, 0x10000)
if "identity" in parts:
    assert parts["identity"] == (1, 6, 0xe7f000, 0x1000)
    assert parts["ota_0"] == (0, 16, 0x310000, 0x300000)
    assert parts["ota_1"] == (0, 17, 0x610000, 0x300000)
    assert parts["otadata"] == (1, 0, 0x910000, 0x2000)
    # trial::confirmable uses the S3 DROM mapping of the first app page.
    assert struct.unpack_from("<I", b, 0x10018)[0] == 0x3c000020
ends = sorted((p[2], p[2]+p[3]) for p in parts.values())
assert all(x[1] <= y[0] for x, y in zip(ends, ends[1:]))
assert len(b) <= 0x310000 < 0xf00000
print(f"{p}: {len(b)} bytes; 16 MiB ESP32-S3; app and RMK data do not overlap")
print(parts)
