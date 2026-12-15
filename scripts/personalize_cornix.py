#!/usr/bin/env python3
"""Personalize Cornix templates offline. All personalized images are secrets.

First set: --create --private-dir /absolute/new/private/path
Rebuild:   --private-dir /absolute/existing/private/path
Replace one bond: --create --private-dir /absolute/new/private/path
                  --from-private-dir /absolute/existing/private/path --rotate-side left
A rotation preserves the other side. Retain a secure backup of the previous set.
No command reads a USB device, signs firmware, flashes, or uploads anything.
"""
import argparse
import functools
import hashlib
import json
import operator
import os
from pathlib import Path
import secrets
import stat
import struct
import tempfile

from package_uf2 import pack

ROOT = Path(__file__).resolve().parents[1]
RX = "esp32-rmk-dongle.app.bin"
SIDES = ("left", "right")
RX_TAGS = (b"CNX-LTK-RX0-V01!", b"CNX-LTK-RX1-V01!")
HALF_TAG = b"CNX-LTK-NRF-V01!"
KEY_HEADER = b"CORNIX-BONDS-V1\0"
KEY_FILE = "cornix-bonds-v1.private"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).digest()


def esp_layout(data, verify=True):
    """Only accept unsigned, SHA-256-appended ESP32-S3 application images."""
    require(24 <= len(data) <= 0x300000 and data[0] == 0xE9 and 1 <= data[1] <= 16
            and data[12:14] == b"\x09\x00" and data[23] == 1, "unexpected ESP image header")
    offset, checksum, ranges = 24, 0xEF, []
    for _ in range(data[1]):
        require(offset + 8 <= len(data), "truncated ESP segment")
        _, size = struct.unpack_from("<II", data, offset)
        offset += 8
        end = offset + size
        require(end <= len(data), "truncated ESP data")
        ranges.append((offset, end))
        checksum = functools.reduce(operator.xor, data[offset:end], checksum)
        offset = end
    pos = offset | 15
    require(pos + 33 == len(data), "unexpected ESP trailer")
    if verify:
        require(data[pos] == checksum and data[-32:] == digest(data[:-32]), "ESP integrity check failed")
    return ranges, pos, checksum


def slot(data, tag, ranges):
    require(data.count(tag) == 1, "missing or duplicate Cornix template slot")
    offset = data.index(tag) + len(tag)
    require(any(lo <= offset - len(tag) and offset + 36 <= hi for lo, hi in ranges)
            and data[offset:offset+36] == bytes(36), "invalid or personalized slot")
    return offset


def check_hash(path, image):
    # Bind the role to the *named* hash from the build, even if someone swaps
    # both .bin and .uf2 files. These local digests do not sign the templates.
    lines = (path.parent / "SHA256SUMS").read_text().splitlines()
    entries = [row.split() for row in lines if row.split() and row.split()[-1] == path.name]
    require(entries == [[digest(image).hex(), path.name]], "missing or mismatched named template SHA-256")


def templates(folder):
    receiver = folder / "receiver" / RX
    app = receiver.read_bytes()
    check_hash(receiver, app)
    segments, _, _ = esp_layout(app)
    for tag in RX_TAGS:
        slot(app, tag, segments)
    halves = []
    for side in SIDES:
        prefix = folder / "halves" / ("cornix-" + side)
        image = prefix.with_suffix(".bin").read_bytes()
        uf2 = prefix.with_suffix(".uf2")
        payload = uf2.read_bytes()
        check_hash(uf2, payload)
        require(pack(image) == payload, "UF2 round trip failed")
        slot(image, HALF_TAG, [(0, len(image))])
        halves.append(image)
    require(halves[0] != halves[1], "identical half templates")
    return app, halves


def records(material):
    require(len(material) == 64, "invalid provisioned bond data")
    parts = [material[i:i+16] for i in range(0, 64, 16)]
    require(len(set(parts)) == 4 and bytes(16) not in parts and b"\xff"*16 not in parts,
            "invalid or repeated provisioning field")
    return [b"C3X" + bytes([i]) + material[i*32:i*32+32] for i in range(2)]


def personalize(inputs, material):
    app, halves = inputs
    ranges, _, _ = esp_layout(app)
    receiver = bytearray(app)
    results = {}
    for i, record in enumerate(records(material)):
        pos = slot(app, RX_TAGS[i], ranges)
        receiver[pos:pos+36] = record
        half = bytearray(halves[i])
        j = slot(half, HALF_TAG, [(0, len(half))])
        half[j:j+36] = record
        require(half[j:j+36] == receiver[pos:pos+36]
                and material[(1-i)*32+16:(2-i)*32] not in half, "half key isolation failed")
        uf2 = pack(bytes(half))
        restored = b"".join(uf2[k+32:k+288] for k in range(0, len(uf2), 512))
        require(restored == bytes(half).ljust(len(restored), b"\xff"), "personalized UF2 verification failed")
        results[SIDES[i]] = ("cornix-" + SIDES[i] + ".uf2", uf2)
    _, pos, checksum = esp_layout(receiver, verify=False)
    receiver[pos] = checksum
    receiver[-32:] = digest(receiver[:-32])
    esp_layout(receiver)
    return {"receiver": (RX, bytes(receiver)), **results}


def private_write(path, data):
    # O_EXCL also refuses a symlink. Never replace an existing release or key.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def private_path(path, create=False):
    require(path.is_absolute() and not path.is_symlink(), "use an absolute, non-symlink private directory")
    path = path.resolve()
    require(path != ROOT and ROOT not in path.parents, "private material must stay outside the project")
    require(not any(p in {".git", "outputs"} for p in path.parts), "refusing a repository or outputs directory")
    require(not any((p / ".git").exists() for p in (path, *path.parents)), "refusing a Git checkout")
    if create:
        path.mkdir(mode=0o700)
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            "private directory must be owned by this account with mode 0700")
    return path


def load_material(folder):
    with os.fdopen(os.open(private_path(folder) / KEY_FILE, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
                and info.st_nlink == 1, "invalid private file permissions or type")
        blob = f.read(128)
    require(len(blob) == len(KEY_HEADER) + 96 and blob.startswith(KEY_HEADER)
            and digest(blob[:-32]) == blob[-32:], "private bond file integrity check failed")
    material = blob[len(KEY_HEADER):-32]
    records(material)
    return material


def release(inputs, folder, create=False, previous=None, rotate=None):
    require((previous is None and rotate is None)
            or (create and previous is not None and rotate in SIDES), "rotation requires a new directory and old set")
    if previous is not None:
        old = load_material(previous)
        start = SIDES.index(rotate)*32
        material = old[:start] + secrets.token_bytes(32) + old[start+32:]
    elif create:
        material = secrets.token_bytes(64)
    else:
        material = load_material(folder)
    images = personalize(inputs, material)
    folder = private_path(folder, create)
    if create:
        payload = KEY_HEADER + material
        private_write(folder / KEY_FILE, payload + digest(payload))
        require(load_material(folder) == material, "private set verification failed")
    destination = folder / ("release-" + secrets.token_hex(6))
    destination.mkdir(mode=0o700)
    manifest = {"format": "esp32-rmk-dongle-release-v1", "images": []}
    for role, (name, data) in images.items():
        private_write(destination / name, data)
        require((destination / name).read_bytes() == data, "release readback failed")
        manifest["images"].append({"role": role, "file": name, "size": len(data), "sha256": digest(data).hex()})
    private_write(destination / "release.json", (json.dumps(manifest, indent=2) + "\n").encode())
    return destination


def self_test(inputs):
    def rejected(fn):
        try:
            fn()
        except (OSError, ValueError):
            return
        raise ValueError("negative self-test failed")
    with tempfile.TemporaryDirectory(prefix="cornix-ephemeral-") as tmp:
        folder = Path(tmp).resolve() / "test-set"
        first = release(inputs, folder, True)
        repeat = release(inputs, folder)
        require((first / "release.json").read_bytes() == (repeat / "release.json").read_bytes(),
                "rebuilding changed release identity")
        new = folder.parent / "replacement"
        changed = release(inputs, new, True, folder, "left")
        for name in [RX, "cornix-left.uf2", "cornix-right.uf2"]:
            same = (first / name).read_bytes() == (changed / name).read_bytes()
            require(same == (name == "cornix-right.uf2"), "rotation affected wrong side")
        for item in first.iterdir():
            require(item.stat().st_mode & 0o077 == 0, "release file permissions")
        (folder / "SHA256SUMS").write_text(digest(pack(inputs[1][0])).hex() + "  cornix-left.uf2\n")
        rejected(lambda: check_hash(folder / "cornix-left.uf2", pack(inputs[1][1])))
        rejected(lambda: release(inputs, folder, True))
        rejected(lambda: records(bytes(64)))
        rejected(lambda: records(bytes(range(32))*2))
        rejected(lambda: esp_layout(inputs[0][:-1]))
        rejected(lambda: esp_layout(inputs[0][:-1] + bytes([inputs[0][-1] ^ 1])))
        rejected(lambda: personalize(((first / RX).read_bytes(), inputs[1]), load_material(folder)))
        keyfile = folder / KEY_FILE
        keyfile.chmod(0o644)
        rejected(lambda: load_material(folder))
        keyfile.chmod(0o600)
        keyfile.write_bytes(b"corrupt")
        rejected(lambda: load_material(folder))
    print("PASS: named template hashes, ESP integrity, UF2 round trips, isolated bonds, deterministic rebuild, one-side rotation,"
          " file permissions, invalid data rejection. Temporary set removed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--templates", type=Path, default=ROOT / "dist/secure-templates")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-test", action="store_true")
    mode.add_argument("--private-dir", type=Path)
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--from-private-dir", type=Path)
    parser.add_argument("--rotate-side", choices=SIDES)
    args = parser.parse_args()
    os.umask(0o077)
    inputs = templates(args.templates)
    if args.self_test:
        require(not (args.create or args.from_private_dir or args.rotate_side), "incompatible self-test options")
        self_test(inputs)
    else:
        dest = release(inputs, args.private_dir, args.create, args.from_private_dir, args.rotate_side)
        print("Private personalized release and release.json verified in", dest)
        print("Keep this entire directory private. Firmware images contain the BLE keys.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error) as error:
        raise SystemExit(f"Personalization stopped: {error}") from None
