#!/usr/bin/env bash
# Install only boot assets and the display handoff. No application rebuild.
set -Eeuo pipefail
src="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
backup=/var/lib/thingy-bootsplash
cmdline=/boot/firmware/cmdline.txt
mode=both
if [[ $# -gt 1 ]]; then echo "Usage: sudo bash install.sh [--plymouth-only|--early-only]"; exit 2; fi
case "${1:-}" in
  "") ;;
  --plymouth-only) mode=plymouth ;;
  --early-only) mode=early ;;
  *) echo "Usage: sudo bash install.sh [--plymouth-only|--early-only]"; exit 2 ;;
esac
[[ $EUID -eq 0 ]] || { echo "Run using sudo."; exit 1; }
[[ -f $cmdline && -f /boot/firmware/config.txt ]] || { echo "Expected Raspberry Pi OS boot files not found."; exit 1; }
[[ ! -e $backup ]] || { echo "A Thingy splash backup already exists. Run sudo bash restore.sh before reinstalling."; exit 1; }
command -v update-initramfs >/dev/null
command -v python3 >/dev/null
if [[ $mode != plymouth ]]; then
    command -v configure-splash >/dev/null || { echo "Install rpi-splash-screen-support first."; exit 1; }
fi
if [[ $mode != early ]]; then
    command -v plymouth-set-default-theme >/dev/null || { echo "Install plymouth first."; exit 1; }
    [[ -x /usr/bin/plymouth ]] || { echo "Plymouth client missing."; exit 1; }
    systemctl cat thingy.service >/dev/null || { echo "Existing thingy.service not found."; exit 1; }
    [[ ! -e /usr/share/plymouth/themes/thingy &&
       ! -e /etc/systemd/system/thingy-splash-handoff.service &&
       ! -e /etc/systemd/system/thingy.service.d/10-bootsplash.conf ]] ||
       { echo "Existing splash files found; refusing to overwrite them."; exit 1; }
fi
python3 - "$cmdline" <<'PY'
import sys
from pathlib import Path
lines = Path(sys.argv[1]).read_text().splitlines()
assert len(lines) == 1 and any(x.startswith("root=") for x in lines[0].split()), "Unexpected cmdline format. No changes made."
PY
install -d -m 0700 "$backup"
printf '%s\n' "$mode" > "$backup/mode"
# Store exact prior state, including absence. Installation never overwrites this backup.
paths=("$cmdline")
if [[ $mode != plymouth ]]; then
    paths+=(/lib/firmware/logo.tga /etc/initramfs-tools/hooks/splash-screen-hook.sh "$cmdline.bak")
fi
if [[ $mode != early ]]; then
    paths+=(/etc/plymouth/plymouthd.conf)
    plymouth-set-default-theme > "$backup/previous-theme" || true
fi
printf '%s\n' "${paths[@]}" > "$backup/paths"
for path in "${paths[@]}"; do
    if [[ -e $path || -L $path ]]; then
        mkdir -p "$backup/files$(dirname "$path")"
        cp -a -- "$path" "$backup/files$path"
    fi
done
# Only start rolling back once the backup is complete.
touch "$backup/ready"
trap 'rc=$?; trap - ERR; echo "Install failed; attempting to undo the changes." >&2; bash "$src/restore.sh" || echo "Rollback incomplete. Do not reboot until restore.sh succeeds." >&2; exit "$rc"' ERR

if [[ $mode != early ]]; then
    install -d /usr/share/plymouth/themes/thingy
    install -m 0644 "$src"/theme/* /usr/share/plymouth/themes/thingy/
    plymouth-set-default-theme thingy
    install -d /etc/systemd/system/thingy.service.d
    cat > /etc/systemd/system/thingy-splash-handoff.service <<'UNIT'
[Unit]
Description=Release Plymouth display for Thingy
After=plymouth-start.service
Before=thingy.service

[Service]
Type=oneshot
ExecStart=-/usr/bin/timeout 5s /usr/bin/plymouth quit --retain-splash
RemainAfterExit=yes
TimeoutStartSec=7s
UNIT
    cat > /etc/systemd/system/thingy.service.d/10-bootsplash.conf <<'UNIT'
[Unit]
Wants=thingy-splash-handoff.service
After=thingy-splash-handoff.service
UNIT
fi
if [[ $mode != plymouth ]]; then
    # Official Pi OS tool installs the kernel image and rebuilds initramfs.
    # We compose the command line ourselves from the backup to preserve root,
    # serial console, HDMI, network and all unrelated values.
    if configure-splash --help 2>&1 | grep -q -- '--no-cmdline'; then
        configure-splash "$src/splash.tga" --no-cmdline
    else
        configure-splash "$src/splash.tga"
    fi
fi
python3 - "$backup/files$cmdline" "$cmdline" "$mode" <<'PY'
import os, sys, tempfile
from pathlib import Path
source, dest, mode = sys.argv[1:]
args = Path(source).read_text().split()
if mode != "plymouth":
    # Follow the official early splash settings, retaining serial console.
    remove_keys = {"fullscreen_logo", "fullscreen_logo_name", "vt.global_cursor_default"}
    args = [a for a in args if a not in ("console=tty1", "quiet", "splash", "plymouth.ignore-serial-consoles")
            and a.split("=", 1)[0] not in remove_keys]
    args.extend(("fullscreen_logo=1", "fullscreen_logo_name=logo.tga", "vt.global_cursor_default=0"))
if mode != "early":
    # Plymouth must render graphically even when the serial console is enabled.
    for a in ("splash", "plymouth.ignore-serial-consoles"):
        if a not in args:
            args.append(a)
    if mode == "plymouth" and "quiet" not in args:
        args.append("quiet")
with tempfile.NamedTemporaryFile(mode="w", dir=Path(dest).parent, delete=False) as f:
    f.write(" ".join(args) + "\n")
    f.flush()
    os.fsync(f.fileno())
    temp = f.name
os.chmod(temp, os.stat(dest).st_mode & 0o777)
os.replace(temp, dest)
PY
if [[ $mode == plymouth ]]; then
    update-initramfs -u -k all
fi
# Reload definitions only; never interrupt the running application or SSH.
systemctl daemon-reload
trap - ERR
echo "Thingy boot splash installed ($mode). Backup: $backup"
echo "Reboot when ready: sudo reboot"
echo "Undo: sudo bash '$src/restore.sh'"
