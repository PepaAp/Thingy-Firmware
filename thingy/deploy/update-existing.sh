#!/usr/bin/env bash
# Install this source/assets update without deleting build caches or preferences.
set -euo pipefail
if [[ $# != 1 ]]; then echo "Usage: $0 /path/to/existing/thingy" >&2; exit 2; fi
source_dir="$(cd "$(dirname "$0")/.." && pwd -P)"
dest="$(cd "$1" && pwd -P)"
if [[ "$source_dir" == "$dest" || ! -f "$dest/src/main.rs" || ! -f "$dest/Cargo.toml" ]] ||
   ! grep -Eq '^name[[:space:]]*=[[:space:]]*"thingy"' "$dest/Cargo.toml"; then
    echo "Expected a different, existing Thingy project directory." >&2; exit 2
fi
dirs=(src assets tools deploy previews pc)
files=(Cargo.toml README.md .gitignore)
for name in "${dirs[@]}" "${files[@]}"; do
    [[ -e "$source_dir/$name" ]] || { echo "Missing update component: $name" >&2; exit 1; }
done
mkdir -p "$dest/.thingy-backups"
backup="$(mktemp -d "$dest/.thingy-backups/pre-v0.11.0.XXXXXXXX")"
for name in "${dirs[@]}" "${files[@]}"; do
    if [[ -e "$dest/$name" ]]; then cp -a "$dest/$name" "$backup/"; fi
done
if [[ -f "$dest/Cargo.lock" ]]; then cp -a "$dest/Cargo.lock" "$backup/"; fi
if [[ -f "$dest/target/release/thingy" ]]; then cp -a "$dest/target/release/thingy" "$backup/thingy-release"; fi
echo "Backed up old project to: $backup"
for name in "${dirs[@]}"; do
    mkdir -p "$dest/$name"
    cp -a "$source_dir/$name/." "$dest/$name/"
done
for name in "${files[@]}"; do cp -a "$source_dir/$name" "$dest/$name"; done
echo "Thingy 0.11.0 update copied. Build cache, benchmark data and user configuration were preserved."
echo "Next: cd \"$dest\" && cargo test --features gpio -j 1 && cargo build --release --features gpio -j 1"
