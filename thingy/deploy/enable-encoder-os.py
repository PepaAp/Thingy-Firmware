#!/usr/bin/env python3
"""One-time, physical-access Thingy OS GPIO permission migration.

Run on the PC with Thingy's boot partition mounted. No network, credentials,
or partition changes. Backup and restore the original boot command line.
"""
import argparse
import os
from pathlib import Path
import re
import sys
import tempfile

BACKUP = "thingy-encoder-cmdline.backup"
SCRIPT = "thingy-encoder-once.sh"
REPORT = "thingy-encoder-result.txt"
RULE = '''# Only the locked Thingy appliance account may access its GPIO interfaces.
KERNEL=="gpiomem", GROUP="thingy", MODE="0660"
SUBSYSTEM=="gpio", KERNEL=="gpiochip[0-9]*", GROUP="thingy", MODE="0660"
'''
# The kernel passes the quoted argument to the initial shell. Always hand
# control to the real init; the migration itself is on the physical FAT card.
BOOTSTRAP = (
    "mount -t proc proc /proc; "
    "if mount -t tmpfs -o mode=0755 tmpfs /run; then "
    "mkdir -p /run/thingy-encoder; "
    "if mount -t vfat -o rw,nosuid,nodev,noexec /dev/mmcblk0p1 /run/thingy-encoder; then "
    "/bin/sh /run/thingy-encoder/" + SCRIPT + " /run/thingy-encoder; "
    "umount /run/thingy-encoder; fi; umount /run; fi; "
    "umount /proc; exec /sbin/init"
)
# Restore normal boot first; report every failure on FAT. Only the known
# GPIO udev drop-in is installed. No broad permission or authentication changes.
MIGRATION = r'''#!/bin/sh
set -eu
boot=$1
report="$boot/thingy-encoder-result.txt"
printf '%s\n' 'Thingy GPIO permission migration' > "$report"
log() { printf '%s\n' "$*" >> "$report"; }
fail() { log "FAILED: $*"; exit 1; }
[ -f "$boot/thingy-encoder-cmdline.backup" ] || fail 'Original cmdline backup missing.'
cp "$boot/thingy-encoder-cmdline.backup" "$boot/cmdline.txt.restore" || fail 'Could not copy original cmdline.'
mv -f "$boot/cmdline.txt.restore" "$boot/cmdline.txt" || fail 'Could not restore original cmdline.'
sync
log 'Original boot command line restored.'
grep -Eq '^(/dev/root|/dev/mmcblk0p2) / ext4 ' /proc/mounts || fail 'Not the expected system partition.'
[ -x /usr/libexec/thingy-launch ] && [ -f /etc/udev/rules.d/99-thingy.rules ] || fail 'Not a supported Thingy OS installation.'
grep -q '^thingy:[^:]*:1000:1000:' /etc/passwd || fail 'Expected locked Thingy account not found.'
grep -q '^thingy:[^:]*:1000:' /etc/group || fail 'Expected Thingy GPIO group not found.'
dest=/etc/udev/rules.d/99-thingy-encoder.rules
tmp="$dest.tmp"
if ! mount -o remount,rw /; then fail 'Could not remount system for the one-time rule.'; fi
cleanup() {
    rm -f "$tmp" || true
    sync
    if ! mount -o remount,ro /; then
        log 'WARNING: system could not be remounted read-only; reboot after normal startup.'
    fi
}
trap cleanup EXIT
cat > "$tmp" <<'RULES'
''' + RULE + r'''RULES
chmod 0644 "$tmp"
chown root:root "$tmp"
mv -f "$tmp" "$dest"
sync
log 'Installed GPIO-only permissions for the Thingy account.'
trap - EXIT
if ! mount -o remount,ro /; then fail 'Rule installed, but system could not be remounted read-only. Reboot.'; fi
log 'SUCCESS: normal boot will continue. GPIO rules apply automatically.'
rm -f "$boot/thingy-encoder-once.sh"
sync
'''

def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular file: {path.name}")
    return path

def atomic(path, content):
    if path.is_symlink():
        raise ValueError(f"Refusing symlink: {path.name}")
    fd, name = tempfile.mkstemp(prefix=".thingy-encoder-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def validate(boot):
    if not boot.is_dir():
        raise ValueError("Select the mounted SD card boot partition.")
    config = regular(boot / "config.txt").read_text(encoding="ascii")
    regular(boot / "Image")
    cmdline = regular(boot / "cmdline.txt").read_bytes()
    line = cmdline.decode("ascii").strip()
    if "\n" in line or "\r" in line or not re.search(r"(?m)^kernel=Image\s*$", config):
        raise ValueError("This does not look like the Thingy OS boot partition.")
    args = line.split()
    if "root=/dev/mmcblk0p2" not in args or "rootfstype=ext4" not in args:
        raise ValueError("Expected the Thingy OS three-partition layout.")
    if "--" in args or any(arg.startswith(("init=", "rdinit=")) for arg in args):
        raise ValueError("An existing temporary init override is present; restore normal boot first.")
    return cmdline, line

def prepare(boot):
    cmdline, line = validate(boot)
    new = (line + ' init=/bin/sh -- -c "' + BOOTSTRAP + '"\n').encode("ascii")
    if len(new) > 1023:
        raise ValueError("Boot command line would be too long.")
    backup = boot / BACKUP
    if backup.exists():
        if regular(backup).read_bytes() != cmdline:
            raise ValueError("Existing backup differs; inspect it before proceeding.")
    else:
        with backup.open("xb") as file:
            file.write(cmdline)
            file.flush()
            os.fsync(file.fileno())
    atomic(boot / SCRIPT, MIGRATION.encode("ascii"))
    atomic(boot / REPORT, b"Prepared; waiting for Thingy to boot.\n")
    # Change cmdline only after the recovery backup and payload exist.
    atomic(boot / "cmdline.txt", new)

def restore(boot):
    backup = regular(boot / BACKUP).read_bytes()
    if b"root=/dev/mmcblk0p2" not in backup or b"init=" in backup:
        raise ValueError("The backup does not look like the original boot command line.")
    current = regular(boot / "cmdline.txt").read_bytes()
    if current != backup and (b"init=/bin/sh -- -c" not in current or SCRIPT.encode() not in current):
        raise ValueError("Current cmdline is not this helper's temporary override.")
    atomic(boot / "cmdline.txt", backup)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", nargs="?", help="Mounted Thingy OS boot drive or directory")
    parser.add_argument("--restore", action="store_true", help="Restore the original boot command line only")
    args = parser.parse_args()
    try:
        value = args.boot or input("Thingy SD boot drive (e.g. E:): ").strip().strip('"')
        if not value:
            raise ValueError("No drive provided.")
        if os.name == "nt" and re.fullmatch(r"[A-Za-z]:", value):
            value += "\\"
        boot = Path(value).resolve()
        print("Boot partition:", boot)
        if args.restore:
            if input("Type RESTORE to restore normal boot: ").strip() != "RESTORE":
                print("Cancelled."); return 0
            restore(boot)
            print("Original boot command line restored. Safely eject the card.")
            return 0
        validate(boot)
        if input("Type ENABLE to prepare GPIO permissions: ").strip() != "ENABLE":
            print("Cancelled."); return 0
        prepare(boot)
        print("Ready. Safely eject, insert the card into Thingy, and power it on.")
        print("The original cmdline will be restored before the rule is installed.")
        print(f"Result: {REPORT}; recovery backup: {BACKUP}.")
        return 0
    except (OSError, ValueError, UnicodeError) as error:
        print("Stopped:", error, file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
