# Thingy boot splash

Custom boot screen based on the 800×480 **Loading app** frame of your Thingy Figma file (38:70).
It uses the original background, typefaces, blue title and bar geometry. The early kernel splash
has an empty bar; the Plymouth stage advances the bar using Plymouth's own estimated boot progress
and changes the message every 5 seconds. There is no artificial loading time.

## Install

On your Raspberry Pi OS with your existing `thingy.service`:
```sh
sudo apt update
sudo apt install rpi-splash-screen-support plymouth plymouth-themes unzip
# Once the ZIP is on the Pi:
unzip Thingy-Boot-Splash.zip
cd thingy-boot-splash
sudo bash install.sh
sudo reboot
```

The installer creates a separate systemd handoff so Plymouth can release DRM before Thingy's
existing tty7 switch. It does not change your Thingy binary, Spotify configuration, network, SSH,
or the original Thingy service. Initial boot graphics before display initialization cannot be customized
with this package. The kernel splash is static, and the screen may briefly blank during the VT/KMS
handoff on your actual display. Plymouth's progress is an estimate, not a measured percentage of all work.

## Optional

- If the early image is upside down, use `sudo configure-splash splash-flipped.tga --no-cmdline`
  then reboot. This changes only the early graphic.
- For a static-only splash (no Plymouth, no dynamic messages), restore first, then use
  `sudo bash install.sh --early-only`. You still need rpi-splash-screen-support.
- For a Plymouth-only splash, restore first, then use `sudo bash install.sh --plymouth-only`.

## Undo

From the extracted directory:
```sh
sudo bash restore.sh
sudo reboot
```
The installer saves the original boot command line, Plymouth theme settings, and early splash files under
`/var/lib/thingy-bootsplash`. Restore removes only the added Thingy splash theme and service drop-in,
restores those backed-up files, and rebuilds the initramfs. Packages remain installed. If you have edited
the backed-up boot settings separately since installation, restore will return them to the saved versions.

## Test

After reboot, check the panel and SSH connection, then run:
```sh
sudo journalctl -u thingy -b -o short-monotonic --no-pager | grep "First frame"
sudo journalctl -u thingy-splash-handoff.service -b --no-pager
systemd-analyze critical-chain thingy.service
```
To see boot messages rather than the Plymouth artwork, press Esc on an attached keyboard.
The theme was visually verified at 800×480; the installer and asset format were checked locally,
but a reboot and Plymouth/SDL display handoff have not been tested on the physical Pi.

## Source

`design/bake.py` generates the images on a computer with Pillow installed. Neither Python nor any font
is required by the theme during boot. The Poppins font files are licensed under the SIL OFL in
`design/OFL.txt`. The two included previews are generated, not screenshots of a running Pi.
