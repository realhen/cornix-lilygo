"""Package a Cornix app into UF2; validate bounds and round-trip the result."""
import argparse
from pathlib import Path
import struct

START = 0x1000
STORAGE = 0x90000
SIZE = 256

def pack(data):
    if not data:
        raise ValueError("empty firmware")
    n = (len(data) + SIZE - 1) // SIZE
    if START + n * SIZE > STORAGE:
        raise ValueError("application exceeds flash range")
    sp, reset = struct.unpack_from("<II", data)
    if not 0x20000000 < sp <= 0x20040000 or not (START <= (reset & ~1) < START + len(data) and reset & 1):
        raise ValueError(f"invalid vector table: stack {sp:#x}, reset {reset:#x}")
    return b"".join(
        struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, START + i * SIZE, SIZE, i, n, 0xADA52840)
        + data[i*SIZE:(i+1)*SIZE].ljust(SIZE, b"\xff")
        + bytes(508-32-SIZE) + struct.pack("<I", 0x0AB16F30)
        for i in range(n)
    )

if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("binary", type=Path)
    args.add_argument("uf2", type=Path)
    options = args.parse_args()
    orig = options.binary.read_bytes()
    uf2 = pack(orig)
    n = len(uf2)//512
    chunks = [uf2[i*512:(i+1)*512] for i in range(n)]
    for i, chunk in enumerate(chunks):
        assert struct.unpack_from("<8I", chunk) == (0x0A324655, 0x9E5D5157, 0x2000, START + i*SIZE, SIZE, i, n, 0xADA52840)
        assert struct.unpack_from("<I", chunk, 508)[0] == 0x0AB16F30
    assert b"".join(c[32:32+SIZE] for c in chunks) == orig.ljust(n*SIZE, b"\xff")
    options.uf2.write_bytes(uf2)
    print(f"{options.uf2}: {n} blocks, {START:#x}–{START+n*SIZE:#x} (exclusive)")
