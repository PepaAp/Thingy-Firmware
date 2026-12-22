#!/usr/bin/env bash
# Build a test SD image on Linux x86_64. Never writes to a physical disk.
set -euo pipefail
os=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$os/.." && pwd)
work="$os/.work"
br="$work/buildroot"
out="$work/output"
stage="$work/firmware"
br_tag=2025.02.21
br_commit=6b6878cd7492cbe4aa0850b649a07599569022c0
export THINGY_RUST_TOOLCHAIN="${THINGY_RUST_TOOLCHAIN:-stable}"
mkdir -p "$work" "$out" "$os/dist"
if [ ! -d "$br/.git" ]; then
    git clone --depth 1 --branch "$br_tag" https://github.com/buildroot/buildroot.git "$br"
fi
test "$(git -C "$br" rev-parse HEAD)" = "$br_commit" || { echo "Unexpected Buildroot revision" >&2; exit 1; }
python3 "$os/merge-config.py" "$br/configs/raspberrypizero2w_64_defconfig" "$os/board/zero2w/thingy.fragment" "$work/combined.defconfig"
if [ -n "${THINGY_JOBS:-}" ]; then
    [[ "$THINGY_JOBS" =~ ^[1-9][0-9]*$ ]] || exit 2
    printf 'BR2_JLEVEL=%s\n' "$THINGY_JOBS" >> "$work/combined.defconfig"
fi
export THINGY_FIRMWARE_SRC="$stage"
export THINGY_RUSTUP="$(command -v rustup || true)"
make -C "$br" O="$out" BR2_EXTERNAL="$os" BR2_DEFCONFIG="$work/combined.defconfig" defconfig
python3 "$os/verify-config.py" "$out/.config"
if [ "${THINGY_OS_CONFIG_ONLY:-0}" = 1 ]; then exit 0; fi
test -n "$THINGY_RUSTUP" || { echo "Please install rustup on the Linux build host." >&2; exit 1; }
"$THINGY_RUSTUP" toolchain install "$THINGY_RUST_TOOLCHAIN" --profile minimal --target aarch64-unknown-linux-gnu
rm -rf "$stage"
mkdir -p "$stage/.cargo"
cp -a "$repo/thingy"/{Cargo.toml,Cargo.lock,src,assets,tools,pc} "$stage/"
cp "$repo/LICENSE" "$stage/LICENSE"
# Vendor exact locked Rust crates so the Buildroot phase builds offline.
(cd "$stage" && "$THINGY_RUSTUP" run "$THINGY_RUST_TOOLCHAIN" cargo vendor --locked vendor > .cargo/config.toml)
# Rebuild the app when developing without recompiling the entire OS.
if compgen -G "$out/build/thingy-*" > /dev/null; then
    make -C "$br" O="$out" thingy-dirclean
fi
make -C "$br" O="$out"
python3 "$os/verify-image.py" "$out/images/thingy-os.img"
dest="$os/dist/Thingy-OS-v0.1.0-alpha.img.xz"
xz -T1 -3 -c "$out/images/thingy-os.img" > "$dest.tmp"
mv "$dest.tmp" "$dest"
(
 cd "$os/dist"
 sha256sum "$(basename "$dest")" > SHA256SUMS
 cp "$out/.config" buildroot.config
 {
   printf 'buildroot=%s\n' "$br_commit"
   printf 'firmware=%s\n' "$(git -C "$repo" rev-parse HEAD)"
   "$THINGY_RUSTUP" run "$THINGY_RUST_TOOLCHAIN" rustc --version
 } > build-info.txt
)
printf 'Image: %s\n' "$dest"
