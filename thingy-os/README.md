# Thingy OS 0.1.0-alpha — hardware bring-up

Experimental Buildroot-based ARM64 SD image for **Raspberry Pi Zero 2 W** and
the MPI4305 HDMI/USB touchscreen (observed USB controller 0484:5750).
Uses the existing Thingy Rust firmware v0.11.0, not a rewritten UI.
The existing Raspberry Pi OS installation and installer remain unchanged.

**Status:** source and image-building workflow, not a hardware-verified image.
Do not overwrite your working SD. Use a second 32 GB card for all tests.
The first build needs an x86-64 Linux host with internet access and enough
disk space. CI may take tens of minutes or longer, and may initially need
configuration fixes. No boot time or frame rate is promised until measured.

## Selected product configuration

| Feature | Target design | Alpha status |
|---|---|---|
| First boot | On-display language, Wi-Fi, timezone, pairing | Not implemented; boots dashboard directly |
| Updates | Automatic download, manually confirm install | Not implemented; CI builds downloadable test images |
| System | Read-only system, separate persistent data | Configured in image recipe |
| SSH | Off by default, Settings toggle, temporary authenticated access | No SSH server or toggle in alpha |
| Factory reset | Confirm in Settings, erase only Thingy data | Not implemented |
| SD | 32 GB, safe capacity management | Early layout ~2.1 GiB, remaining space not used yet |

## Boot and runtime design

Boot firmware → Linux ARM64 → BusyBox init → /data, udev → Rust dashboard
(SDL2 KMSDRM, Mesa VC4/OpenGL ES). NetworkManager starts independently of the
dashboard; no wait-online. USB stays host-mode for the touch controller.
The existing Python Spotify/editor helpers and Windows companion are packaged
with the application. The editor uses the existing PIN authentication.
GPIO support is compiled but not activated until you actually wire an encoder.

The test MBR layout is FAT boot (96 MiB), read-only ext4 system (1 GiB),
writable ext4 data (1 GiB). No script resizes, formats or repartitions the
physical card during boot, and the remaining space is intentionally unused.
The production design should reserve a second system slot for signed A/B
updates with rollback, and resize the data area safely on first boot.

The system uses temporary RAM-backed /run, /tmp and /var. Settings and uploads
are in /data/thingy/.config/thingy; NM profiles and host identity are in
/data/system. The dashboard runs under a dedicated locked application UID,
not as root. There is no console login or SSH server in this image. If
persistent storage does not mount, startup refuses to pretend that data is
saved. Diagnostics are at /data/thingy/boot-profile.log, with runtime logs
under /run/thingy-app. A test build does not provide production recovery yet.

## Build using GitHub Actions (recommended)

Push this source to `rust-version-progress`. The **Thingy OS (experimental)**
workflow will run on changes to the OS recipe. Alternatively, if the workflow
is available on the repository's default branch, use Actions → Run workflow
and select the feature branch.

Wait for the green build and download the artifact named
`Thingy-OS-v0.1.0-alpha`. It includes an `.img.xz`, SHA256SUMS, build
configuration and build metadata. If red, download the build log and report
the error. An artifact is not a signed production update.

## Build locally (Ubuntu/WSL2)

Use a Linux-native filesystem, not the Windows-mounted /mnt/c drive. Install
rustup from the official Rust installer, then:

    sudo apt update
    sudo apt install -y build-essential bc cpio file git rsync unzip wget python3 libncurses-dev libssl-dev bison flex patch xz-utils
    THINGY_JOBS=4 ./thingy-os/build.sh

The script pins Buildroot 2025.02.21, vendors Cargo dependencies using the
firmware lockfile, cross-compiles with Buildroot's target toolchain and
validates the image partition table before compression. Host Rust defaults
to stable and the build records its exact version; set THINGY_RUST_TOOLCHAIN
for a fixed toolchain. Buildroot work files remain in .work; the compressed
image is in dist. To test Kconfig without building:
`THINGY_OS_CONFIG_ONLY=1 ./thingy-os/build.sh`.

## Test on spare card

1. Keep the known-good Raspberry Pi OS SD safely aside.
2. Extract/download the artifact, verify SHA256SUMS, decompress the .img.xz
   if your flasher does not support it, and select the image in Raspberry Pi
   Imager (Use custom). Double-check the target card: writing deletes its
   previous contents. Do not apply Raspberry Pi OS personalization options.
3. Insert the spare card, connect HDMI and USB touch exactly as before, switch on.
4. Record cold boot from power applied until the first usable dashboard.
5. Check every screen and tap/swipe, sleep/wake, then reboot and confirm settings
   persist. Do not expect the first-boot wizard yet. Report a photo/video if the
   dashboard remains blank.

### Optional Wi-Fi engineering fallback

Only for WPA2-Personal networks during alpha testing. On the PC run
`python dev-wifi.py` from the thingy-os directory (or `py dev-wifi.py` on
Windows); it asks for SSID and hidden password. Copy the produced
thingy-dev.nmconnection to the FAT boot volume of the spare card.
At boot the OS imports it into /data/system once. After success, remove the
original file from the FAT card using your PC. The derived PSK is equivalent
to your Wi-Fi password: never upload it, share it, or add it to Git.
The production path is the touch setup wizard. Time sync and Spotify require
working internet. Do not reuse your private Spotify keys or PC pairing tokens
in any distributed image; each device gets its own setup.

### Optional Wi-Fi diagnostics (test image only)

If the Device screen shows Wi-Fi unavailable, create an empty file named
`thingy-wifi-diagnostics.enable` on the FAT boot volume alongside
`thingy-dev.nmconnection`. Boot the image and wait at least 120 seconds (early and late snapshots).
Shut down, return the card to the PC, and open `thingy-wifi-report.txt`.
The report contains fixed status flags and numeric NetworkManager state and
reason codes, never a network name, password, IP address, MAC address, keyfile
contents, or raw logs. Review the report before sharing. Remove the marker
when finished; no FAT write is attempted by diagnostics without it. This
feature is experimental, does not repair Wi-Fi, and does not change the
read-only system partition or enable SSH. If reflashing this image, remember
that the writable data partition and settings will be erased as well.

### Raspberry Pi Wi-Fi driver compatibility

The Zero 2 W boot command line applies the same Broadcom compatibility
options shipped by Raspberry Pi OS: `brcmfmac.roamoff=1` and
`brcmfmac.feature_disable=0x282000`. In our pinned kernel, the latter
mask disables firmware supplicant, firmware SAE and OBSS capabilities;
WPA2 authentication is still handled in userspace by wpa_supplicant.
This addresses a candidate driver/firmware authentication problem; it
must be verified on hardware. Older test images can receive these two
options by appending them to the single existing line in their FAT
boot partition's `cmdline.txt`, without a new build or reflash.

## Next milestones

- Hardware-verify KMS, direct touch events, Wi-Fi, boot timing and data writes.
- On-device first-run wizard: EN/CZ/NL, time zone, Wi-Fi scan and password,
  optional PC and Spotify pairing. Validate privileged actions via a small,
  narrowly scoped local service (no privileged browser shell).
- Settings: SSH toggle with unique credentials/key authentication and timeout;
  factory reset with explicit confirmation and a safe data-only reset.
- Signed update manifests, verified A/B system image, inactive-slot install,
  boot health check/rollback, versioned data migrations and safe expansion.
- Branded boot splash and measurements of RAM, responsiveness and boot time.
- Production sharing only after recovery, licensing and secrets handling review.
