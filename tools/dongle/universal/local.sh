#!/bin/bash
# Mac convenience wrapper. This invokes a local build only. USB is never opened.
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
source_tree="${RMK_DONGLE_SOURCE:-$dir/../../../work/cornix-lilygo}"
tools="${CORNIX_BUILD_TOOLS:-$HOME/Documents/Cornix LilyGO S3/native-receiver/.tooling}"
if [[ -f "$tools/export.sh" && -x "$tools/espflash" ]]; then
    source "$tools/export.sh"
    export ESP_TOOLCHAIN="${ESP_TOOLCHAIN:-cornix-esp}"
    export ESPFLASH="${ESPFLASH:-$tools/espflash}"
    export PATH="$tools/arm-gnu/bin:$PATH"
fi
extra=()
if [[ -f "$tools/../.upstream/rmk.tar.gz" ]]; then
    extra+=(--archive "$tools/../.upstream/rmk.tar.gz")
fi
exec python3 -B "$dir/dongle.py" --source "$source_tree" ${extra[@]+"${extra[@]}"} "$@"
