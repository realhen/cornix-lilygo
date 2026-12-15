"""Exercise the pinned bootloader against private copies of the lab flash."""
import struct
import subprocess
import zlib
from pathlib import Path

META = 0x910000


def entry(seq, state):
    crc = zlib.crc32(struct.pack("<I", seq), 0xffffffff)
    return struct.pack("<I20sII", seq, b"\xff" * 20, state, crc)


def prepare(target, fallback=False):
    image = bytearray(Path("receiver.bin").read_bytes())
    if image[0x806c:0x8072] != b"ota_0\0":
        raise ValueError("Use the browser build for trial boots")
    image[0x310000:0x610000] = image[0x10000:0x310000]
    image[META:META + 32] = entry(1, 0)
    if fallback:
        # Leave a valid first slot and a second slot reset during its trial.
        # Disable the simulated factory image to prove OTA0 is the fallback.
        image[0x10000] = 0
        image[META:META + 32] = entry(1, 2)
        image[META + 4096:META + 4128] = entry(2, 1)
    target.write_bytes(image)


def confirmed(target, fallback=False, update=False):
    image = target.read_bytes()
    if image[META:META + 32] != entry(1, 2):
        raise RuntimeError(f"Expected VALID after USB enumeration, got {image[META+24]}")
    if update and image[META + 4096:META + 4128] != entry(2, 2):
        raise RuntimeError("Quick update did not boot and confirm the second slot")
    if fallback and image[META + 4096:META + 4128] != entry(2, 4):
        raise RuntimeError("Failed second trial was not aborted")
    (target.parent / "confirmed").touch()


def interrupted(target):
    """Reset before USB is configured, first from factory, then with a valid OTA fallback."""
    for seq in (1, 2):
        prepare(target)
        image = bytearray(target.read_bytes())
        if seq == 2:
            image[META:META + 32] = entry(1, 2)
            image[META + 4096:META + 4128] = entry(2, 0)
            image[0x610000:META] = image[0x310000:0x610000]
            target.write_bytes(image)
        at = META + (seq - 1) * 4096
        for expected in (1, 4):
            subprocess.run(["emu/esp-emu", "--chip", "esp32s3", "--firmware", target,
                            "--save-state", "--timeout", "4s"],
                           timeout=45, check=True)
            flash = target.read_bytes()
            if flash[at:at + 32] != entry(seq, expected):
                raise RuntimeError(f"Unexpected boot state {flash[at + 24]}, expected {expected}")
            if flash[:at] != image[:at] or flash[at + 4096:META + 8192] != image[at + 4096:META + 8192]:
                raise RuntimeError("Bootloader modified the fallback")
        print(f"PASS trial {seq} pending, then aborted with fallback preserved")


if __name__ == "__main__":
    import sys
    import os
    import tempfile

    os.chdir(sys.argv[1])
    with tempfile.TemporaryDirectory() as folder:
        interrupted(Path(folder) / "interrupted.bin")
