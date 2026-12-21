#!/usr/bin/env bash
# Run only after testing the display manually. No automatic reboot.
set -Eeuo pipefail
dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
[[ "$EUID" != 0 ]] || { echo "Run without sudo."; exit 1; }
[[ $# -le 1 ]] || exit 2
case "${1:-}" in
    "") splash=0 ;;
    --splash) splash=1 ;;
    *) echo "Usage: bash finish-setup.sh [--splash]"; exit 2 ;;
esac
systemctl is-active --quiet thingy.service || { echo "Start Thingy and test touch before enabling autostart."; exit 1; }
sudo systemctl enable thingy.service
if (( splash )); then
    if sudo test -e /var/lib/thingy-bootsplash; then
        echo "A splash backup already exists. Not reinstalling or changing it."
        echo "Check sudo journalctl -u thingy-splash-handoff.service -b before rebooting."
    else
        # The native splash package is OS-specific. Leave autostart working
        # even if this optional installation cannot be completed.
        sudo apt-get install -y rpi-splash-screen-support plymouth plymouth-themes
        sudo bash "$dir/boot-splash/install.sh"
    fi
fi
printf '\nAutostart enabled. Reboot when ready: sudo reboot\n'
printf 'Disable: sudo systemctl disable --now thingy.service\n'
printf 'Restore boot artwork: sudo bash ~/thingy/deploy/boot-splash/restore.sh (then reboot).\n'
