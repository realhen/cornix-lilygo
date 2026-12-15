"""Prepare a fresh simulation outside the repository without accessing hardware."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DRIVERS = {"esp-radio": "radio", "embassy-usb-synopsys-otg": "otg"}


def snapshot(dest):
    # Include working edits to tracked files, never generated identities or ignored binaries.
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    for name in filter(None, paths):
        source = ROOT / name
        if source.is_symlink():
            raise ValueError(f"Unexpected symlink {name}")
        if source.is_file():
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def adapters(work, receiver):
    cargo = ["cargo", "+" + os.getenv("ESP_TOOLCHAIN", "esp")]
    metadata = subprocess.check_output(
        [
            *cargo,
            "metadata",
            "--locked",
            "--format-version",
            "1",
            "--filter-platform",
            "xtensa-esp32s3-none-elf",
        ],
        cwd=receiver,
    )
    paths = []
    for name, folder in DRIVERS.items():
        (pkg,) = [p for p in json.loads(metadata)["packages"] if p["name"] == name]
        destination = work / folder
        shutil.copytree(Path(pkg["manifest_path"]).parent, destination)
        subprocess.run(
            ["patch", "-p1", "-F0", "-f", "-i", HERE / (folder + ".patch")],
            cwd=destination,
            check=True,
        )
        paths.append(f'{name} = {{ path = "../../../{folder}" }}')
    manifest = receiver / "Cargo.toml"
    text = manifest.read_text()
    marker = "[patch.crates-io]"
    if text.count(marker) != 1:
        raise ValueError("Receiver manifest is missing the crates.io patch table")
    manifest.write_text(text.replace(marker, "\n".join([marker, *paths])))
    # Only the disposable copy's lockfile changes from registry to path sources.
    subprocess.run([*cargo, "tree", "--offline", "--depth", "0"], cwd=receiver, check=True)


def build(work, archive, boot, browser=False):
    os.umask(0o077)
    work = work.resolve()
    if ROOT in work.parents or any((p / ".git").exists() for p in work.parents):
        raise ValueError("Choose a new lab directory outside Git")
    work.mkdir(mode=0o700)
    source = work / "standard"
    private = work / "synthetic"
    snapshot(source)
    os.environ.pop("CARGO_TARGET_DIR", None)
    os.environ.setdefault("CARGO_NET_OFFLINE", "false")
    subprocess.run(
        [
            sys.executable,
            *(["scripts/prepare_browser.py"] if browser else ["scripts/prepare.py", "--set", private]),
            *(["--archive", archive.resolve()] if archive else []),
        ],
        cwd=source,
        check=True,
    )
    if boot:
        output = source / "bootloader/.pio/build/T-Dongle-S3/bootloader.bin"
        output.parent.mkdir(parents=True)
        shutil.copyfile(boot, output)  # scripts/build_lilygo.sh checks the digest.
    else:
        subprocess.run(["pio", "run", "-d", "bootloader"], cwd=source, check=True)
    receiver = source / "firmware/receiver"
    adapters(work, receiver)
    for script in ["build_lilygo.sh", "build_halves.sh"]:
        subprocess.run(["bash", "scripts/" + script], cwd=source, check=True)
    if browser:
        subprocess.run(["node", "installer/simulate.mjs", work], cwd=source, check=True)
        return
    subprocess.run(
        [
            sys.executable,
            "scripts/personalize_cornix.py",
            "--create",
            "--private-dir",
            private / "bonds",
        ],
        cwd=source,
        check=True,
    )
    (release,) = (private / "bonds").glob("release-*")
    app = (release / "esp32-rmk-dongle.app.bin").read_bytes()
    image = (source / "dist/secure-templates/receiver/esp32-rmk-dongle.inspect.bin").read_bytes()
    if len(image) != 65536 + len(app):
        raise ValueError("Wrong ESP32-S3 image size")
    (work / "receiver.bin").write_bytes((image[:65536] + app).ljust(16 * 1024**2, b"\xff"))
    shutil.copyfile(
        receiver / "target/xtensa-esp32s3-none-elf/release/esp32-rmk-dongle", work / "receiver.elf"
    )
    print("Simulation build ready. Never flash or distribute these files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path, help="new directory outside any checkout")
    parser.add_argument("--archive", type=Path, help="cached pinned RMK tarball")
    parser.add_argument("--boot", type=Path, help="cached, checksum-verified bootloader")
    parser.add_argument("--browser", action="store_true", help="Simulate the browser edition and UF2 packager")
    args = parser.parse_args()
    build(args.lab, args.archive, args.boot, args.browser)
