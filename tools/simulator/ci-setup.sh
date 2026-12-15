#!/usr/bin/env bash
# Run only on a disposable x86_64 Ubuntu GitHub Actions runner.
set -euo pipefail
: "${RUNNER_TEMP:?Expected a GitHub Actions runner}"
: "${GITHUB_PATH:?Expected a GitHub Actions runner}"
sudo apt-get update
sudo apt-get install -y --no-install-recommends gcc-arm-none-eabi libnewlib-arm-none-eabi libclang-dev libudev-dev
rustup toolchain install nightly-2026-12-12 --profile minimal --target thumbv7em-none-eabihf
python3 -m pip install -r tools/simulator/requirements.txt platformio 'esptool>=5,<6'
cd "$RUNNER_TEMP"
mkdir esp-tools
cd esp-tools
curl -fsSL --retry 3 -o espup https://github.com/esp-rs/espup/releases/download/v0.19.0/espup-x86_64-unknown-linux-gnu
curl -fsSL --retry 3 -o espflash.zip https://github.com/esp-rs/espflash/releases/download/v4.7.0/espflash-x86_64-unknown-linux-gnu.zip
sha256sum -c <<'HASHES'
f31411c64dffff4da0f0e23c432b9a5fda48942ff8695b8b21009ceb7007bcc0  espup
8ab3bafeb212ccb1d7a9c422936b9bc86f8b00fe2731053ed8ab875c8d2f0c4d  espflash.zip
HASHES
unzip -j espflash.zip
chmod +x espup espflash
echo "$PWD" >> "$GITHUB_PATH"
./espup install --targets esp32s3 --toolchain-version 1.100.0.0 --export-file "$RUNNER_TEMP/esp-env.sh"
