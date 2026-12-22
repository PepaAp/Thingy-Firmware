#!/bin/bash
set -euo pipefail
shopt -s nullglob
root_tmp=$(mktemp -d)
trap 'rm -rf "$root_tmp"' EXIT
rm -f "$BINARIES_DIR/data.ext4" "$BINARIES_DIR/thingy-os.img"
truncate -s 1024M "$BINARIES_DIR/data.ext4"
"$HOST_DIR/sbin/mkfs.ext4" -F -L thingy-data -m 0 "$BINARIES_DIR/data.ext4"
# Copy the full upstream Pi boot firmware and overlays, including bootcode.bin.
files=("$BINARIES_DIR"/*.dtb "$BINARIES_DIR"/rpi-firmware/* "$BINARIES_DIR/Image")
for f in "${files[@]}"; do test -e "$f"; done
{
  cat <<'CFG'
image boot.vfat {
  vfat {
    files = {
CFG
  for f in "${files[@]}"; do printf '      "%s",\n' "${f#"$BINARIES_DIR"/}"; done
  cat <<'CFG'
    }
  }
  size = 96M
}
image thingy-os.img {
  hdimage { partition-table-type = "mbr" }
  partition boot {
    partition-type = 0x0C
    bootable = "true"
    image = "boot.vfat"
    offset = 1M
  }
  partition system {
    partition-type = 0x83
    image = "rootfs.ext4"
  }
  partition data {
    partition-type = 0x83
    image = "data.ext4"
  }
}
CFG
} > "$BINARIES_DIR/thingy-genimage.cfg"
rm -rf "$BUILD_DIR/thingy-genimage.tmp"
"$HOST_DIR/bin/genimage" --rootpath "$root_tmp" \
  --tmppath "$BUILD_DIR/thingy-genimage.tmp" --inputpath "$BINARIES_DIR" \
  --outputpath "$BINARIES_DIR" --config "$BINARIES_DIR/thingy-genimage.cfg"
