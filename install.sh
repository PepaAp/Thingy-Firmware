#!/usr/bin/env bash
# Fresh Raspberry Pi OS Lite installation. No existing project is overwritten.
set -Eeuo pipefail
src="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
dest="$HOME/thingy"
marker="$dest/.thingy-install-state"
version=0.11.0
die() { printf 'Thingy installer: %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'HELP'
Usage: bash install.sh [--check | --resume]
  Installs Thingy 0.11.0 into ~/thingy on Raspberry Pi OS Lite 64-bit.
  Run as the normal Pi user, NOT sudo. The installer asks for sudo locally.
  --check  Validate the package and show prerequisites; no system changes.
  --resume Continue a previously interrupted installer-owned installation.
  After the dashboard and touch are verified, run:
      bash ~/thingy/deploy/finish-setup.sh
  To also enable the custom boot splash:
      bash ~/thingy/deploy/finish-setup.sh --splash
HELP
}
mode="${1:-install}"
[[ $# -le 1 ]] || { usage >&2; exit 2; }
case "$mode" in
    --help|-h) usage; exit 0 ;;
    install|--resume|--check) ;;
    *) usage >&2; exit 2 ;;
esac
for f in Cargo.toml Cargo.lock src/main.rs assets/runtime/dashboard.png assets/runtime/focus_154x154.png tools/config_server.py tools/spotify_api.py pc/Thingy-Windows-Companion.zip deploy/Thingy-Autostart.sh deploy/finish-setup.sh deploy/boot-splash/install.sh; do
    [[ -s "$src/thingy/$f" ]] || die "Missing package file: thingy/$f"
done
if [[ "$mode" == --check ]]; then
    printf 'Package v%s: required files present.\n' "$version"
    printf 'Architecture: %s\n' "$(uname -m)"
    printf 'Destination: %s\n' "$dest"
    printf 'Disk space:\n'; df -h "$HOME"
    printf 'Memory and swap:\n'; free -h
    printf 'This check made no changes.\n'
    exit 0
fi
[[ "$EUID" -ne 0 ]] || die "Run as your normal Pi user, not root."
[[ "$(uname -m)" == aarch64 ]] || die "Use Raspberry Pi OS Lite (64-bit)."
[[ -r /proc/device-tree/model ]] && grep -aq 'Raspberry Pi' /proc/device-tree/model || die "A Raspberry Pi is required."
[[ -d /run/systemd/system ]] || die "A running systemd system is required."
if systemctl is-active --quiet display-manager.service; then
    die "A desktop environment is active. Use Raspberry Pi OS Lite."
fi
if [[ "$mode" == --resume ]]; then
    [[ -d "$dest" && ! -L "$dest" && -f "$marker" && ! -L "$marker" && "$(cat "$marker")" == "$version" ]] ||
        die "No interrupted installation of this version found in $dest."
else
    [[ ! -e "$dest" && ! -L "$dest" ]] || die "$dest already exists. Use --resume only for an interrupted installation; for an existing Thingy use its normal updater."
    fragment="$(systemctl show -p FragmentPath --value thingy.service 2>/dev/null || true)"
    [[ -z "$fragment" && ! -e /etc/systemd/system/thingy.service ]] || die "An existing Thingy service was found. Use the updater instead."
fi
# Check space before downloading the compiler/dependencies and building.
available="$(df -Pk "$HOME" | awk 'END {print $4}')"
(( available >= 2097152 )) || die "At least 2 GiB free disk space is recommended; free up space first."
printf 'Installing system dependencies (your Wi-Fi and SSH configuration are not changed).\n'
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
    ca-certificates curl build-essential pkg-config libsdl2-dev libsdl2-image-dev \
    python3 python3-pil unzip kbd libdrm2
# The normal user must have input and graphics device access. Do not silently
# grant elevated device permissions. Explicitly identify the required groups.
missing=()
groups_now=" $(id -nG) "
for g in video render input; do
    if getent group "$g" >/dev/null && [[ "$groups_now" != *" $g "* ]]; then missing+=("$g"); fi
done
if (( ${#missing[@]} )); then
    printf 'Required device groups missing: %s\n' "${missing[*]}" >&2
    printf 'To grant GPU/touch access, run:\n  sudo usermod -aG %s %s\n' "$(IFS=,; echo "${missing[*]}")" "$(id -un)" >&2
    printf 'Log out and reconnect through SSH, then rerun the same installer command.\n' >&2
    exit 1
fi
export PATH="$HOME/.cargo/bin:$PATH"
if ! command -v rustup >/dev/null; then
    printf 'Installing Rust stable (minimal profile) for the current user.\n'
    rust_installer="$(mktemp)"
    trap 'rm -f -- "$rust_installer"' EXIT
    curl --proto '=https' --tlsv1.2 -fsSL https://sh.rustup.rs -o "$rust_installer"
    sh "$rust_installer" -y --profile minimal --default-toolchain stable --no-modify-path
    rm -f -- "$rust_installer"
    trap - EXIT
else
    # Keep any other Rust toolchains and existing default settings untouched.
    rustup toolchain install stable --profile minimal
fi
if [[ "$mode" != --resume ]]; then
    mkdir -- "$dest"
    printf '%s\n' "$version" > "$marker"
    cp -a -- "$src/thingy/." "$dest/"
else
    # If the copy was interrupted, fill only missing files; don't overwrite edits.
    cp -an -- "$src/thingy/." "$dest/"
fi
cd "$dest"
printf 'Building Thingy. The first compilation can take a while on a Pi Zero 2 W.\n'
cargo +stable build --release --locked --features gpio -j 1
# Preserve the tested runtime setup, including GPIO disabled until wired.
chmod +x deploy/run-pi.sh deploy/update-existing.sh tools/benchmark.sh tools/idle-benchmark.sh tools/startup-benchmark.sh
if ! systemctl is-active --quiet thingy.service; then
    bash deploy/Thingy-Autostart.sh "$dest"
    sudo systemctl start thingy.service
fi
sleep 3
if ! systemctl is-active --quiet thingy.service; then
    sudo journalctl -u thingy.service -b -n 40 --no-pager || true
    die "Service did not stay running. The source is in $dest; fix the error and rerun with --resume."
fi
rm -f -- "$marker"
printf '\nThingy is running. Please check the dashboard and tap Clock, then Back.\n'
printf 'Only after the screen and touch work, enable autostart:\n'
printf '  bash ~/thingy/deploy/finish-setup.sh --splash\n'
printf 'Omit --splash to retain the default boot screen. No reboot was performed.\n'
printf 'For logs: sudo journalctl -u thingy.service -b -n 50 --no-pager\n'
