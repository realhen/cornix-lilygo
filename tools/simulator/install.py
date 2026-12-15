"""Install only the pinned emulator executable and co-simulation Python modules into a lab."""

import argparse
import hashlib
import io
import platform
import subprocess
import tarfile
from pathlib import Path

REV = "6279ab4acf75f5c0d7d557f7c2d88b40c4a9b283"
TOOLS_HASH = "6ba669f559b88496a29bb2291ee31548b788dfbd1d93dc0ed5f8e122d80c220f"
BINARIES = {
    ("Darwin", "arm64"): (
        "aarch64-apple-darwin",
        "92be71a6952934ce0c44dd96754fe94b30156b3e7212edd185ad48de076f3336",
    ),
    ("Linux", "x86_64"): (
        "x86_64-unknown-linux-gnu",
        "6913e0dca08023ed0e298499a05ef05518feecfca8c6812ca93ebd9fe5adb9c9",
    ),
    ("Linux", "aarch64"): (
        "aarch64-unknown-linux-gnu",
        "db3547cd824963a517a372cd646b63e4182110102934b5a02072af57de9cf48f",
    ),
}


def archive(url, digest, cached):
    data = (
        cached.read_bytes()
        if cached
        else subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "180", url])
    )
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {url}")
    return tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")


def install(lab, binary, tools):
    if not (lab / "receiver.elf").is_file():
        raise ValueError("Run build.py first")
    triple, digest = BINARIES[(platform.system(), platform.machine())]
    name = f"esp-emu-1.5.0-{triple}"
    with archive(
        f"https://github.com/espressif/esp-emulator/releases/download/v1.5.0/{name}.tar.gz",
        digest,
        binary,
    ) as tf:
        target = lab / "emu/esp-emu"
        target.parent.mkdir()
        target.write_bytes(tf.extractfile(name + "/esp-emu").read())
        target.chmod(0o700)
    with archive(
        f"https://codeload.github.com/espressif/esp-emulator/tar.gz/{REV}", TOOLS_HASH, tools
    ) as tf:
        prefix = f"esp-emulator-{REV}/tools/"
        for entry in tf:
            path = entry.name.removeprefix(prefix)
            if (
                entry.name.startswith(prefix)
                and entry.isfile()
                and (
                    path == "cosim-tcp.py" or path.startswith("cosim_tcp/") and path.endswith(".py")
                )
            ):
                tf.extract(entry, lab / "upstream", filter="data")
        (lab / "upstream" / ("esp-emulator-" + REV) / "tools").rename(lab / "upstream/tools")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("lab", type=Path)
    cli.add_argument("--binary", type=Path, help="cached emulator tarball")
    cli.add_argument("--tools", type=Path, help="cached source tarball")
    args = cli.parse_args()
    install(args.lab, args.binary, args.tools)
