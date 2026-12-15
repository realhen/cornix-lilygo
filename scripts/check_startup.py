"""Verify ESP32-S3 image integrity and the Xtensa reset path before bench use."""
import argparse
import hashlib
from functools import reduce
from operator import xor
from pathlib import Path
import re
import struct
import subprocess


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def image(data, app):
    require(data[:1] == b'\xe9' and data[12:14] == b'\x09\0', 'expected ESP32-S3')
    require(data[2:4] == b'\x02\x4f' and data[23] == 1, 'expected DIO 80 MHz 16 MiB with digest')
    if app:
        require(data[32:36] == b'\x32\x54\xcd\xab', 'missing application descriptor')
    entry = struct.unpack_from('<I', data, 4)[0]
    pos, checksum, code = 24, 0xef, None
    for _ in range(data[1]):
        addr, size = struct.unpack_from('<II', data, pos)
        pos += 8
        require(size % 4 == 0 and pos + size <= len(data), 'bad segment length')
        if 0x3c000000 <= addr < 0x3e000000 or 0x42000000 <= addr < 0x44000000:
            require((addr - pos) % 65536 == 0, 'bad MMU alignment')
        if 0x40370000 <= addr <= entry < addr + size <= 0x403e0000:
            code = data[pos + entry - addr:pos + size]
        checksum = reduce(xor, data[pos:pos+size], checksum)
        pos += size
    end = (pos + 16) & ~15
    require(code and data[end-1] == checksum, 'invalid IRAM entry or checksum')
    require(hashlib.sha256(data[:end]).digest() == data[end:end+32], 'bad image SHA256')
    require(all(b == 255 for b in data[end+32:]), 'unexpected trailing image data')
    return entry, code


def reset(elf, app=None):
    dump = subprocess.check_output(['xtensa-esp-elf-objdump', '-d', '--disassemble=Reset', elf], text=True)
    lines = re.findall(r'^([0-9a-f]+):\s+([0-9a-f]+)\s+(.+)$', dump, re.M)
    require(lines and '<Reset>:' in dump, 'missing Reset')
    start = int(lines[0][0], 16)
    raw = bytearray()
    for index, (addr, word, op) in enumerate(lines):
        require(int(addr, 16) == start + len(raw), 'gap in Reset')
        raw.extend(bytes.fromhex(word)[::-1])
        if '<sym_main>' in op:
            break
    else:
        raise ValueError('Reset does not reach sym_main')
    tail = [re.sub(r'\s+', ' ', op) for _, _, op in lines[index-3:index+2]]
    expected = ['wsr.vecbase a2', '<sym__post_init>', 'callx4 a2', '<sym_main>', 'callx4 a2']
    require(all(key in op for key, op in zip(expected, tail[-5:], strict=True)), 'missing post-init/main calls')
    raw.extend(bytes.fromhex(lines[index+1][1])[::-1])
    if app:
        entry, code = image(app, True)
        require(app[176:208] == hashlib.sha256(elf.read_bytes()).digest(), 'ELF digest mismatch')
        require(entry == start and code.startswith(raw), 'image does not contain this ELF Reset')
    print(f'{elf.name}: Reset {start:#x} -> VECBASE -> __post_init -> main')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    parser.add_argument('--merged', type=Path)
    args = parser.parse_args()
    blob = args.merged.read_bytes() if args.merged else None
    if blob is not None:
        image(blob[:0x8000], False)
        table = blob[0x8000:0x9000]
        for i in range(0, len(table), 32):
            if table[i:i+2] == b'\xeb\xeb':
                require(table[i+16:i+32] == hashlib.md5(table[:i]).digest(), 'table MD5')
                break
        else:
            raise ValueError('no table checksum at 0x8000')
        parts = [struct.unpack_from('<HBBII', table, n) for n in range(0, i, 32)]
        require(any(p[:4] == (0x50aa, 0, 0, 0x10000) and len(blob)-0x10000 <= p[4]
                    for p in parts), 'factory app bounds')
    reset(args.elf, blob[0x10000:] if blob is not None else None)
