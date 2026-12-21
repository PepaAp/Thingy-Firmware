#!/usr/bin/env bash
# Restore the files saved by install.sh, leaving Thingy and SSH untouched.
set -euo pipefail
backup=/var/lib/thingy-bootsplash
[[ $EUID -eq 0 ]] || { echo "Run using sudo."; exit 1; }
[[ -f $backup/ready && -f $backup/mode && -f $backup/paths ]] ||
    { echo "Complete Thingy splash backup not found."; exit 1; }
mode="$(cat "$backup/mode")"
if [[ $mode != early ]]; then
    previous="$(cat "$backup/previous-theme")"
    if [[ -n $previous && $previous != thingy ]]; then
        plymouth-set-default-theme "$previous" || plymouth-set-default-theme --reset
    else
        plymouth-set-default-theme --reset
    fi
    rm -f /etc/systemd/system/thingy.service.d/10-bootsplash.conf
    rm -f /etc/systemd/system/thingy-splash-handoff.service
    rm -rf /usr/share/plymouth/themes/thingy
fi
while IFS= read -r path; do
    [[ -n $path ]] || continue
    if [[ -e $backup/files$path || -L $backup/files$path ]]; then
        mkdir -p "$(dirname "$path")"
        if [[ $path == /boot/firmware/cmdline.txt ]]; then
            tmp="$(mktemp "$(dirname "$path")/.thingy-cmdline.XXXXXX")"
            cp -- "$backup/files$path" "$tmp"
            sync "$tmp"
            mv -f -- "$tmp" "$path"
        else
            rm -f -- "$path"
            cp -a -- "$backup/files$path" "$path"
        fi
    else
        rm -f -- "$path"
    fi
done < "$backup/paths"
systemctl daemon-reload
update-initramfs -u -k all
saved="$backup.restored-$(date +%Y%m%d-%H%M%S)"
mv -- "$backup" "$saved"
echo "Original boot settings restored. Backup retained at $saved."
echo "Reboot when ready: sudo reboot"
