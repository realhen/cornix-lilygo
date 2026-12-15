"""Prepare the pinned RMK tree and generate a different static BLE address set per owner."""
import argparse
import hashlib
from pathlib import Path
import secrets
import subprocess
import tarfile
import tempfile
from personalize_cornix import private_path, private_write

ROOT = Path(__file__).resolve().parents[1]
REV = "163ac6546601b50881d53d4320c748f5edee3eb0"
SHA256 = "25c29cad1b85d7cac59d2cc233946985e6961d789f3fe0484ff5bfe91ab4d338"
CACHE = ROOT / ".upstream"
TARGET = CACHE / "rmk"
BOARD = ROOT / "firmware/receiver/keyboard.toml"


def prepare(folder, archive):
    if TARGET.exists() or BOARD.exists():
        raise SystemExit("Already prepared. Use a fresh checkout for another set or to refresh RMK.")
    CACHE.mkdir(exist_ok=True)
    if not archive:
        archive = CACHE / "rmk.tar.gz"
        if not archive.exists():
            subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(archive),
                            f"https://codeload.github.com/rmk-rs/rmk/legacy.tar.gz/{REV}"], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Unexpected RMK archive. Check the pinned revision and download.")
    folder = private_path(folder, create=not folder.exists())
    identity = folder / "addresses.private"
    if not identity.exists():
        if (folder / "bonds").exists():
            raise SystemExit("Restore addresses.private from the backup of this set.")
        private_write(identity, b"".join(secrets.token_bytes(5)+bytes([secrets.randbelow(64)|192]) for _ in range(3)))
    raw = identity.read_bytes()
    addresses = [raw[i:i+6] for i in (0,6,12)]
    if len(raw)!=18 or len(set(addresses))!=3 or any(not (0xc00000000000 < int.from_bytes(a,"little") < 0xffffffffffff) for a in addresses):
        raise SystemExit("Invalid address file")
    def configure(text):
        for name, addr in zip(("RECEIVER", "LEFT", "RIGHT"), addresses):
            text = text.replace("@"+name+"@", "["+", ".join(f"0x{x:02x}" for x in addr)+"]")
        return text

    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        with tarfile.open(archive) as tf:
            tf.extractall(tmp, filter="data")
        tree, = Path(tmp).iterdir()
        for patch in sorted((ROOT/"reference").glob("rmk-*.patch")):
            subprocess.run(["patch","-p1","-f","-s"],cwd=tree,input=patch.read_bytes(),check=True)
        (tree/"rmk/src/cornix_display.rs").write_bytes((ROOT/"reference/receiver_display.rs").read_bytes())
        src = tree/"rmk/src/cornix_commissioning.rs"
        src.write_text(configure(src.read_text()))
        BOARD.write_text(configure(BOARD.with_suffix(".toml.in").read_text()))
        tree.rename(TARGET)
    print("Patched RMK and configured three BLE addresses. Retain the external address file for upgrades.")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--set", type=Path, required=True, help="Absolute private directory outside any Git checkout")
    args.add_argument("--archive",type=Path,help="Optional local copy of the pinned RMK tarball")
    ns = args.parse_args()
    prepare(ns.set,ns.archive)
