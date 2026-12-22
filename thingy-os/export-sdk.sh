#!/usr/bin/env bash
# Export the SDK from an already built baseline, even in a fresh CI shell.
set -euo pipefail
os=$(cd "$(dirname "$0")" && pwd)
work="$os/.work"
br="$work/buildroot"
out="$work/output"

# The Thingy Buildroot package uses these variables at makefile parse time.
# build.sh exports them only for its own process tree, not later CI steps.
export THINGY_FIRMWARE_SRC="$work/firmware"
export THINGY_RUSTUP="$(command -v rustup)"
export THINGY_RUST_TOOLCHAIN="${THINGY_RUST_TOOLCHAIN:-stable}"

test -f "$THINGY_FIRMWARE_SRC/Cargo.toml" || {
    echo "Missing staged firmware; run thingy-os/build.sh first." >&2
    exit 1
}
test -f "$out/.config" || {
    echo "Missing configured Buildroot output; run thingy-os/build.sh first." >&2
    exit 1
}

make -C "$br" O="$out" BR2_EXTERNAL="$os" sdk

# Check the actual SDK artifact rather than marking export successful when
# make produced no uploadable archive.
shopt -s nullglob
archives=("$out"/images/*_sdk-buildroot.tar.gz)
if (( ${#archives[@]} != 1 )); then
    echo "Expected exactly one Buildroot SDK archive." >&2
    exit 1
fi
printf 'SDK: %s\n' "${archives[0]}"
