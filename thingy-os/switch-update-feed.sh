#!/bin/sh
# One-time migration of an existing device. Run locally as root.
# Keep the existing key, app state, user data and rollback protection intact.
set -eu
[ "$(id -u)" = 0 ] || { echo "Run from a root shell."; exit 1; }
path=/usr/libexec/thingy-updater
[ -f "$path" ] && [ -d /data/app-updates ] || { echo "Expected existing Thingy OS updater."; exit 1; }
if grep -Fq 'https://github.com/PepaAp/Thingy-Firmware/releases/download/thingy-app-updates/' "$path"; then
    echo "Already using your repository."
    exit 0
fi
grep -Fq 'https://github.com/Rivzer/Thingy-Firmware/releases/download/thingy-app-updates/' "$path" || { echo "Unexpected existing feed; no changes made."; exit 1; }
grep -qs ' /data ext4 rw[, ]' /proc/mounts || { echo "Data partition is not writable."; exit 1; }
printf '%s\n' "Switch the signed update feed to PepaAp/Thingy-Firmware? Enter MIGRATE:"
read -r answer
[ "$answer" = MIGRATE ] || exit 0
mount -o remount,rw /
trap 'mount -o remount,ro / || echo "WARNING: restore root filesystem read-only before rebooting."' EXIT
trap 'exit 1' HUP INT TERM
python3 - <<'PY'
from pathlib import Path
import tempfile, os
path = Path("/usr/libexec/thingy-updater")
old = b"https://github.com/Rivzer/Thingy-Firmware/releases/download/thingy-app-updates/"
new = b"https://github.com/PepaAp/Thingy-Firmware/releases/download/thingy-app-updates/"
source = path.read_bytes()
if source.count(old) != 1:
    raise SystemExit("Unexpected updater source; no changes made.")
result = source.replace(old,new)
compile(result,str(path),"exec")
backup = Path("/data/app-updates/updater-before-personal-repo.py")
if not backup.exists():
    with backup.open("xb") as f:
        os.chmod(backup,0o600)
        f.write(source)
        f.flush()
        os.fsync(f.fileno())
fd,tmp = tempfile.mkstemp(prefix=".updater-",dir=path.parent)
try:
    with os.fdopen(fd,"wb") as f:
        os.fchmod(f.fileno(),path.stat().st_mode & 0o777)
        f.write(result)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,path)
    dfd=os.open(path.parent,os.O_DIRECTORY)
    try: os.fsync(dfd)
    finally: os.close(dfd)
finally:
    Path(tmp).unlink(missing_ok=True)
PY
sync
mount -o remount,ro /
trap - EXIT
echo "Feed switched. Reboot Thingy normally. Your existing settings and signing key are unchanged."
