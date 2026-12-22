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

The full **Thingy OS (experimental)** workflow runs on changes to the OS
build recipe, or manually. App-only releases can use the exported SDK;
setup-only iterations can use the quick image workflow.

The **Thingy OS (quick first-boot setup)** workflow is retained for manual
engineering tests of the older pinned base, not for new app/update builds. It verifies the pinned
previously tested image and patches the setup, recovery and launcher scripts and
the confirmed Broadcom boot parameters. No Rust or Buildroot compilation is
needed. Download the `Thingy-OS-setup-test` artifact. The pinned base artifact
must still be retained on GitHub (otherwise a new full baseline is required).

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
4. First boot opens the touchscreen wizard: choose English, Czech or Dutch;
   scan for Wi-Fi, select a WPA2-Personal network and type its password (or
   expressly choose an open network, or continue offline); select a time zone;
   then open the dashboard. PC/Spotify pairing remains in the existing UI.
5. Reboot and confirm the dashboard starts directly, settings persist and Wi-Fi
   reconnects. Record subsequent cold boot time, not the interactive setup time.
   Report a photo/video if the dashboard remains blank.

The wizard runs unprivileged using the existing SDL2/Pillow runtime. A root
Unix-socket broker accepts only bounded setup requests from the device app UID.
The WPA key is derived locally and stored in a root-only NetworkManager profile;
passwords are not supplied as command-line arguments or recorded in logs. The
setup marker is stored in `/data/thingy/.config/thingy/setup.done` only after
preferences are saved. Existing reset-settings UI is not a full factory reset;
re-running setup after completion requires a fresh image for this alpha.
WPA3-only, enterprise and hidden networks are not supported in this wizard.
A successful connection means NetworkManager activated the Wi-Fi connection;
it does not prove that the internet or a captive portal is available.

The setup renderer follows the dashboard's KMSDRM/VSync startup burst and
5 FPS idle presentation. If the welcome screen receives no valid interaction
within 60 seconds, or native setup rendering stalls for 20 seconds, the
launcher recovers to the dashboard without marking setup completed. If setup
remains unusable on the quick image, append `thingy.skip_setup=1` to the same
line of `cmdline.txt` on the FAT boot volume and reboot. Remove the flag to
retry setup. This does not reset preferences or remove saved Wi-Fi profiles.

The quick test image opts into a fixed-status engineering report via
`thingy.setup_report=1`. After around 75 seconds, it writes
`thingy-setup-report.txt` on the FAT boot volume, containing only setup stages,
exit status and whether the dashboard presented a frame. It includes no
network identifiers, passwords, or raw logs. Remove the flag to disable it.


### Optional Wi-Fi engineering fallback

Only for WPA2-Personal networks during alpha testing. On the PC run
`python dev-wifi.py` from the thingy-os directory (or `py dev-wifi.py` on
Windows); it asks for SSID and hidden password. Copy the produced
thingy-dev.nmconnection to the FAT boot volume of the spare card.
At boot the OS imports it into /data/system once. After success, remove the
original file from the FAT card using your PC. The derived PSK is equivalent
to your Wi-Fi password: never upload it, share it, or add it to Git.
The touch setup wizard is now the primary alpha path. Time sync and Spotify require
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

## Signed application updates (alpha)

This milestone updates the Thingy Rust dashboard, UI assets, browser editor,
Spotify helper and PC companion download. The Linux kernel, OS libraries,
root filesystem, boot files and updater itself remain immutable. Full OS
updates require a separate A/B boot/recovery implementation and are not enabled.

One new full baseline image is needed to install the updater and the updated
Rust UI. On the first test image, the updater automatically verifies and
stages a local, CI-generated signed demo bundle (identical app payload). Open
Settings → Device Information → Updates, wait for **Update downloaded**, tap
Install update, and explicitly confirm Install and restart. The device starts
the candidate from the root-owned data partition and confirms it only after
30 seconds of a running dashboard. If it never confirms, the 90-second
watchdog returns to the previous confirmed release. A power cut during an
unconfirmed trial also causes rollback on the next boot. Update status is
stored separately from preferences, Wi-Fi profiles and Spotify credentials.
The demo key is generated during the full image build and destroyed after
signing; it cannot authorize network updates.

For real network releases, run `python thingy-os/sign-update.py` on the
owner's PC. Option 1 creates an encrypted Ed25519 signing key outside the repo
and exports the public key. Back up the private key and remember its
passphrase. Never commit it, put it in a release/build artifact, copy it
to the SD card, or send it in chat.

Option 2 prepares physical trust enrollment without reflashing: shut down
Thingy, insert the SD card, and point the tool at the existing FAT boot drive.
It saves a backup of cmdline.txt, copies only the public key, and appends
`thingy.enroll_update_key=1` to the existing single line. Eject safely and boot
Thingy. Once enrollment is confirmed, the public-key file and enrollment flag
can be removed from the boot drive. The trusted key persists in the root-owned
data partition and cannot be changed through the dashboard or network.

### Automatic GitHub updates

With GitHub CLI installed and authenticated as a repository administrator,
use signing-tool **option 5** once. It creates or verifies a restricted Actions
environment named `thingy-production`, allowing deployments only from
`rust-version-progress`, and sets its signing secret and public-key
fingerprint. The tool decrypts the local key in memory and sends it directly
through GitHub CLI; no private key is printed or placed in a repository or
artifact. This explicitly delegates signing to the trusted repository's
workflow. Only trusted maintainers should have write/admin access. Keep the
encrypted local backup. Remove the environment secret to disable publishing.

After that, a push changing the application on `rust-version-progress` runs
the checks, builds the full application package, signs it in a separate
restricted job, and publishes it to the public `thingy-app-updates` release.
No manual artifact download or signing is needed. The publishing job checks
release sequencing so a slow older build cannot replace a newer release.
Each release contains the whole application layer: devices can skip missed
versions and install the latest compatible release directly, with no chain of
incremental patches. The updater continues to verify signatures and SHA-256,
and the existing boot confirmation and rollback remain active.

The **Thingy OS (app update package)** workflow reuses the known-good baseline
binary if only runtime assets/helpers change; otherwise it compiles Rust
using the matching SDK. The baseline run defaults to 51128983529 and can be
changed using the repository variable `THINGY_SDK_RUN_ID`. After a successful
automatic release the existing public baseline and SDK are retained in a
separate developer-only prerelease so subsequent builds do not depend on
temporary Actions artifact retention. Test tags of the
form `thingy-app-test-<SDK-run-ID>-<version>` remain unsigned and do not publish.
Manual signing (options 3 and 4) remains available as a fallback.

Thingy checks the public HTTPS feed every six hours, or immediately from
**Settings → Device Information → Updates → Check for updates**. Downloading
is automatic, installing still requires a tap and confirmation. If an older
package is already staged, the current updater may require installing it
before checking again. No GitHub credential is stored on the device. Only
the latest manifest is selected, and skipped changes are already included.
The full OS/root filesystem remains immutable.

If a confirmed application version remains unusable, append
`thingy.skip_updates=1` to cmdline.txt to select the immutable factory
dashboard for that boot. Remove it to resume the selected release.

### Personal repository setup (PepaAp)

Clone the complete migration bundle into a **new folder**. Then run
`py thingy-os/initialize-repository.py` from that checkout with Git for Windows
and GitHub CLI signed in as PepaAp. The helper creates the public repository,
pushes the complete branch history without force, imports the verified public
image and SDK from the existing upstream build (approximately 400 MB download
and upload), authorizes signing with the existing encrypted key, and starts the
first app release. The upstream repository is not modified. The first push
does not generate a redundant full image. If an import is interrupted, rerun
the helper from the same clean checkout. Old quick Wi-Fi/setup diagnostic
workflows refer to old upstream build artifacts and are historical only.

Current devices have the Rivzer feed hardcoded in the immutable root. After
the first new release is published, run `switch-update-feed.sh` as root on an
existing Thingy OS device (via a local root console or already configured SSH),
confirm MIGRATE, and reboot. It preserves the same enrolled public key, app
state, settings, and rollback protection and remounts root read-only. Devices
flashed from the new full OS already use the new feed. No signing-key rotation
or SD reflash is required if root access is available. The personal feed uses
sequence 1000000 + workflow run number to avoid going backward from the
original feed.
