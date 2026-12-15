#!/usr/bin/env python3
"""Run vendored Trouble unit tests and Cornix fake-controller checks offline.

The isolated copy drops serial integration-test dependencies and test logging
unused by the simulated controller. Production sources and manifests stay intact.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RX = ROOT / "firmware/receiver"


def main():
    with tempfile.TemporaryDirectory(prefix="cornix-host-test-") as tmp:
        root = Path(tmp) / "trouble"
        shutil.copytree(RX / "vendor/trouble", root, ignore=shutil.ignore_patterns("target"))
        host = root / "host"
        manifest = host / "Cargo.toml"
        omit = ("embedded-io-adapters", "bt-hci-serial", "tokio-serial", "env_logger")
        text = "\n".join(line for line in manifest.read_text().splitlines() if not line.startswith(omit))
        deps = ("embassy-futures ", "embassy-sync ", "embassy-time ", "embassy-time-driver ",
                "embassy-time-queue-utils ", "embassy-executor-timer-queue ")
        patches = [line for line in (RX / "Cargo.toml").read_text().splitlines()
                   if line.startswith(deps) and "git =" in line]
        manifest.write_text(text + "\n[patch.crates-io]\n" + "\n".join(patches) + "\n")
        shutil.copy2(RX / "Cargo.lock", host / "Cargo.lock")
        for filename in ("gatt.rs", "attribute_server.rs"):
            path = host / "src" / filename
            path.write_text(path.read_text().replace("let _ = env_logger::try_init();", ""))
        with (host / "src/host.rs").open("a") as f:
            f.write("\n" + (ROOT / "reference/cornix_transport.rs").read_text())
        subprocess.run(["cargo", "+nightly-2026-12-12", "test", "--lib", "--features",
                        "central,peripheral,security,gatt,scan,default-packet-pool"], cwd=host, check=True)


if __name__ == "__main__":
    main()
