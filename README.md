# Thingy — fresh installation (v0.11.0)

Native Rust + SDL2 firmware UI for Raspberry Pi Zero 2 W and MPI4305 800×480
HDMI/USB touchscreen, plus a Windows 10/11 companion for Console Deck.

This package is intended for a **new owner / fresh Pi**, not an upgrade of a
running device. The existing per-version updater is in `thingy/deploy/`.

## 1. Prepare the Raspberry Pi

- Use Raspberry Pi Imager to install Raspberry Pi OS Lite (64-bit) on a
  microSD card (16 GB or larger recommended).
- Set your own username, password, hostname (e.g. `thingy-friend`), Wi-Fi
  country and network, and enable SSH using the Imager customization options.
- Connect the MPI4305 using HDMI for video and the Pi's USB data port for touch.
  Use a suitable 5 V power supply on PWR IN. The touchscreen occupies the
  Pi Zero 2 W's single USB data port; do not enable USB Ethernet gadget mode.
- Boot, connect over SSH/Termius, and transfer this ZIP to your home directory.
  The Pi needs internet to install system packages and build Rust dependencies.
  The first build is slower than subsequent updates; keep the Pi connected to
  power and leave the installer running. A separate tmux session is useful if
  the SSH connection is unreliable (`sudo apt install tmux`, then `tmux new -s setup`).

## 2. Install

### Directly from GitHub (recommended)

On the Pi, as your normal user (not root):

```bash
sudo apt update
sudo apt install -y git
git clone --branch rust-version-progress --single-branch https://github.com/PepaAp/Thingy-Firmware.git ~/thingy-installer
cd ~/thingy-installer
bash install.sh
```

### From a downloaded ZIP

You can also use GitHub's **Code → Download ZIP** on the
`rust-version-progress` branch, or a fresh-install release archive. Transfer
and extract it on the Pi, then run `bash install.sh` inside the extracted
directory (the one containing `install.sh`). For the named release archive:

```bash
sudo apt update
sudo apt install -y unzip
unzip ~/Thingy-Installer-v0.11.0.zip -d ~
cd ~/Thingy-Installer-v0.11.0
bash install.sh
```

The installer installs Linux dependencies, downloads the minimal stable Rust
toolchain if necessary, copies a clean source project into `~/thingy`, and
builds the release with one Cargo job. It installs and starts a systemd service
using the Pi's KMSDRM/OpenGL ES renderer. It will **not overwrite an existing
project** or alter Wi-Fi, SSH, firmware, or system login configuration.

If it reports missing input/video/render groups, use the displayed command
to grant the normal user touchscreen and GPU access, reconnect over SSH,
and rerun. If copying/building is interrupted after the project is created:

```bash
bash ~/Thingy-Installer-v0.11.0/install.sh --resume
```

If the compiler is killed for low memory, check `free -h` and `swapon --show`.
The installer uses one compile job and does not change swap configuration.

## 3. Confirm the screen works; enable autostart and optional splash

Verify the dashboard appears and touch opens Clock or Settings. Then run:

```bash
bash ~/thingy/deploy/finish-setup.sh --splash
sudo reboot
```

Leave off `--splash` if you want to keep the default boot screen. The optional
custom boot screen uses the original Thingy Figma artwork and changing loading
messages. The native splash package must be available for your Raspberry Pi OS
release. If splash setup fails, autostart remains enabled; do not reboot until
the reported rollback succeeds.

## 4. Set up your own apps

**Browser editor:** on Thingy, open Settings → App Settings → Browser setup.
Visit the IP address and port displayed by the Pi (port 8080) in your PC
browser and enter the six-digit PIN. From the editor configure Console Deck,
Clock, Picture Frame, Weather and Spotify. The Pi and PC must share a trusted local
network. Do not expose port 8080 to the public internet.

**Windows Companion:** download it from the editor, extract the ZIP into a
permanent folder, and open `Thingy-Companion.exe`. Source-only downloads use
`Start-Thingy.cmd` to build it locally. Existing pairing and approved apps are
preserved. For a new connection generate a setup code in Studio, copy it,
and select **Paste setup code** in the companion. It supports approved
applications, Steam games, shortcuts, websites and macros. Start with a
simple app-launch button.

**Spotify (optional):** open Thingy Studio → Spotify. Use your own eligible
Spotify Premium account and developer app. Register the exact redirect URI
`http://127.0.0.1:8765/callback` in the Spotify developer dashboard. Paste the
Client ID into Studio, prepare sign-in, and approve access on Spotify. Copy the
whole callback address from your browser (even if localhost cannot be reached)
and paste it into Studio to finish. Test the connection and start playback
on a Spotify device. No SSH or client secret is needed.

**Rotary encoder (Thingy OS 0.11.9+):** connect the encoder A to BCM 17
(physical 11), B to BCM 27 (physical 13), push switch to BCM 22 (physical 15),
and both common contacts to ground (physical 14 or 9). Do not connect a voltage
supply: the internal pull-ups are enabled. Turn to navigate, press to select,
hold to go back. The touchscreen works independently.

Early Thingy OS images need a one-time GPIO permission migration. After
installing 0.11.9 through the on-device updater, power off, put the SD card into
your computer, and run `python thingy/deploy/enable-encoder-os.py E:\` (replace
`E:\` with the actual boot-partition path). Confirm the migration, safely eject
the SD card, and boot normally. The helper backs up and restores the original
boot command line, installs a device-specific udev rule for the existing
locked Thingy account, and leaves settings and signed update trust unchanged.
The migration report is `thingy-encoder-result.txt` on the boot partition.
If boot does not resume, restore `thingy-encoder-cmdline.backup` as `cmdline.txt`
on the computer. Do not format the card.

Legacy Raspberry Pi OS installations remain opt-in (launch with `--gpio`).

## Troubleshooting

```bash
sudo systemctl status thingy --no-pager
sudo journalctl -u thingy -b -n 60 --no-pager
sudo systemctl restart thingy
```

Manual rendering test (stop the service first):
```bash
sudo systemctl stop thingy
cd ~/thingy
./deploy/run-pi.sh --continuous
```

If HDMI is black, first check power/HDMI and KMS device availability. The
800×480 output must be supported by your display/EDID. Do not reconfigure
USB gadget mode because this may break touch. For sleep, physical backlight
power-off depends on the panel's HDMI behavior.

Rollback:
```bash
sudo systemctl disable --now thingy
sudo chvt 1
# If the custom splash was installed:
sudo bash ~/thingy/deploy/boot-splash/restore.sh
sudo reboot
```

More detailed features, benchmarks and diagnostics are in `thingy/README.md`.

## What's private?

This package contains clean source and design assets only. It intentionally
does NOT export the original device's `~/.config/thingy`, Spotify credentials,
browser PINs, companion pairing tokens, Windows app allowlist, Wi-Fi settings,
or SSH keys. Configure accounts and pairing separately on every installation.
Never commit these personal files to GitHub. See `GITHUB.md` for sharing and
maintaining the distribution.

## License

The repository's MIT license covers the Thingy software. Third-party
fonts, trademarks, and service artwork retain their respective licenses
and rights; the included Poppins font has its own OFL notices.

## Experimental Thingy OS

The normal Raspberry Pi OS installation above remains supported. An experimental
Buildroot-based SD image for the Zero 2 W is being developed in
[thingy-os/](thingy-os/README.md). Use a separate card for hardware validation.
