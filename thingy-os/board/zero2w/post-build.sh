#!/bin/sh
set -eu
target=$1
mkdir -p "$target"/data "$target"/run "$target"/tmp "$target"/var "$target"/dev/pts "$target"/dev/shm "$target"/etc/NetworkManager
cat > "$target/etc/fstab" <<'FSTAB'
# Thingy OS: system is immutable; only p3 is persistent and writable.
/dev/mmcblk0p2 / ext4 ro,noauto 0 0
/dev/mmcblk0p3 /data ext4 rw,noatime,nosuid,nodev 0 0
proc /proc proc defaults 0 0
sysfs /sys sysfs defaults 0 0
devpts /dev/pts devpts defaults,gid=5,mode=620,ptmxmode=0666 0 0
tmpfs /dev/shm tmpfs mode=1777,nosuid,nodev 0 0
tmpfs /run tmpfs mode=0755,nosuid,nodev,size=32M 0 0
tmpfs /tmp tmpfs mode=1777,nosuid,nodev,size=32M 0 0
tmpfs /var tmpfs mode=0755,nosuid,nodev,size=32M 0 0
FSTAB
# Never let init remount the system read-write.
sed -i '/mount -o remount,rw \/$/d' "$target/etc/inittab"
rm -f "$target/etc/machine-id" "$target/etc/resolv.conf"
ln -s /data/system/machine-id "$target/etc/machine-id"
ln -s /run/NetworkManager/resolv.conf "$target/etc/resolv.conf"
rm -rf "$target/etc/NetworkManager/system-connections"
ln -s /data/system/connections "$target/etc/NetworkManager/system-connections"
chmod 0755 "$target/etc/init.d/S10thingy-data" "$target/etc/init.d/S40thingy" "$target/usr/libexec/thingy-launch" "$target/usr/libexec/thingy-supervisor"

demo="$target/opt/thingy/update-demo"
rm -rf "$demo"
mkdir -p "$demo"
keydir=$(mktemp -d)
trap 'rm -rf "$keydir"' EXIT
openssl genpkey -algorithm ED25519 -out "$keydir/private.pem"
openssl pkey -in "$keydir/private.pem" -pubout -out "$demo/public.pem"
python3 "$(dirname "$0")/../../package-update.py" --target "$target" --output "$demo" \
    --sequence 1 --version '0.11.0 update test' --key "$keydir/private.pem"
rm -rf "$keydir"
trap - EXIT
