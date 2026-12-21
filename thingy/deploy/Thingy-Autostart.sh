#!/usr/bin/env bash
# Install a systemd unit for the existing Thingy project on Raspberry Pi OS Lite.
# Run as the normal user (admin), NOT as root. Installs only; does not start,
# enable, reboot, change login settings, alter groups, or change firmware.
set -euo pipefail

usage() {
    cat <<'HELP'
Usage: bash Thingy-Autostart.sh [--print] [project-directory]
Default project: ~/thingy
--print: show the generated unit, without modifying the system.

After successful installation (from a working SSH session):
  sudo systemctl start thingy.service
  sudo journalctl -u thingy.service -b -n 40 --no-pager
Confirm the dashboard and touch work. Only then enable at boot:
  sudo systemctl enable thingy.service
  sudo reboot

Recovery / maintenance:
  sudo systemctl stop thingy.service
  sudo systemctl disable --now thingy.service   # also prevents future boot start
  sudo systemctl restart thingy.service        # after rebuilding Thingy
  sudo journalctl -u thingy.service -b -o short-monotonic --no-pager
If the local console is not visible after stopping:
  sudo chvt 1

The service uses a dedicated virtual console (tty7), and switches back to
tty1 on stop. It runs Thingy as the invoking non-root user, does not mask or
disable any getty or SSH service, uses staged assets and adaptive rendering
by default, and leaves GPIO disabled until it is connected.
HELP
}
die(){ printf 'Thingy setup: %s\n' "$*" >&2; exit 1; }

print_only=0
if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then usage; exit 0; fi
if [[ "${1:-}" == --print ]]; then print_only=1; shift; fi
[[ $# -le 1 ]] || { usage >&2; exit 2; }
[[ "$(id -u)" != 0 ]] || die 'Run this script as your normal Pi user, without sudo in front of bash.'

user="$(id -un)"
project="$(cd "${1:-$HOME/thingy}" && pwd -P)" || die 'Project directory not found'
# Reject systemd specifiers, shell metacharacters, whitespace and unusual
# usernames instead of trying to escape arbitrary paths in a privileged unit.
[[ "$user" =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]] || die 'Unsupported username.'
[[ "$project" =~ ^/[A-Za-z0-9._/-]+$ ]] || die 'Project path must contain only letters, numbers, slashes, dots, underscores or hyphens.'
[[ -x "$project/target/release/thingy" ]] || die "Release executable not found: $project/target/release/thingy"
[[ -r "$project/assets/runtime/dashboard.png" && -r "$project/assets/runtime/focus_154x154.png" ]] || die 'Runtime dashboard assets missing.'

# Use ONLY a fixed, system-managed executable for privileged VT switching;
# never resolve a privileged ExecStartPre through the invoking user's PATH.
chvt_bin=/usr/bin/chvt
if [[ ! -x "$chvt_bin" && -x /bin/chvt ]]; then chvt_bin=/bin/chvt; fi

unit_body(){
    cat <<UNIT
# Installed by Thingy-Autostart.sh; edit via systemctl edit if needed.
[Unit]
Description=Thingy touchscreen dashboard
After=local-fs.target systemd-udev-trigger.service getty@tty7.service autovt@tty7.service
Conflicts=getty@tty7.service autovt@tty7.service
StartLimitIntervalSec=60s
StartLimitBurst=8

[Service]
Type=exec
User=$user
WorkingDirectory=$project
Environment=SDL_VIDEODRIVER=kmsdrm
Environment=SDL_RENDER_DRIVER=opengles2
Environment=THINGY_ASSETS=$project/assets/runtime
# Only the fixed VT-switch commands need elevated privileges.
ExecStartPre=+$chvt_bin 7
ExecStart=$project/target/release/thingy --fullscreen
ExecStopPost=-+$chvt_bin 1
StandardInput=tty
TTYPath=/dev/tty7
TTYReset=yes
StandardOutput=journal
StandardError=journal
NoNewPrivileges=yes
Restart=on-failure
RestartSec=2s
TimeoutStartSec=25s
TimeoutStopSec=15s

[Install]
WantedBy=multi-user.target
UNIT
}

if (( print_only )); then unit_body; exit 0; fi
[[ -d /run/systemd/system ]] || die 'This installer requires a running systemd system.'
for cmd in sudo systemctl systemd-analyze pgrep install cmp; do
    command -v "$cmd" >/dev/null || die "Required command not found: $cmd"
done
[[ -x "$chvt_bin" ]] || die 'chvt missing. Install Debian kbd with sudo apt install kbd, then rerun.'
[[ -c /dev/tty7 && -c /dev/tty1 ]] || die 'The required Linux virtual console devices are unavailable.'

# A manual run has already established the correct GPU/input permissions;
# check at least one DRM card is still accessible, but do not alter groups.
drm_ok=0
for card in /dev/dri/card*; do
    if [[ -c "$card" && -r "$card" && -w "$card" ]]; then drm_ok=1; break; fi
done
(( drm_ok )) || die 'No accessible DRM card. Check video/render permissions before installing.'

if systemctl is-active --quiet display-manager.service; then
    die 'A desktop display manager is active. This setup targets Raspberry Pi OS Lite; it will not stop the desktop.'
fi
for name in getty@tty7.service autovt@tty7.service; do
    if systemctl is-active --quiet "$name"; then
        die "tty7 already has an active login ($name). No login settings were changed."
    fi
    # Ignore the ordinary autovt->getty template alias and static/indirect
    # units; only reject actual configured activation of this instance.
    enabled="$(systemctl is-enabled "$name" 2>/dev/null || true)"
    case "$enabled" in
        enabled|enabled-runtime|linked|linked-runtime)
            die "tty7 already has a configured login ($name). No login settings were changed."
            ;;
    esac
done
if systemctl is-active --quiet "thingy@$user.service" || systemctl is-enabled --quiet "thingy@$user.service"; then
    die "Older thingy@$user.service is active or enabled. Disable that instance before installing."
fi
if pgrep -x thingy >/dev/null; then
    die 'Thingy is already running. Stop your manually launched instance with Ctrl+C (or stop its service) first.'
fi

unit=/etc/systemd/system/thingy.service
fragment="$(systemctl show --property=FragmentPath --value thingy.service 2>/dev/null || true)"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
unit_body > "$tmp/thingy.service"
if [[ -e "$unit" || -L "$unit" || -n "$fragment" ]]; then
    if [[ -f "$unit" && ! -L "$unit" ]] && cmp -s "$tmp/thingy.service" "$unit"; then
        printf 'The identical unit is already installed. No changes made.\n'
        usage
        exit 0
    fi
    die 'A different thingy.service already exists. Refusing to overwrite it; inspect it with systemctl cat thingy.service.'
fi

# Check service syntax before any privileged installation.
systemd-analyze verify "$tmp/thingy.service"
sudo install -o root -g root -m 0644 "$tmp/thingy.service" "$unit"
sudo systemctl daemon-reload
printf '\nInstalled %s for %s. Not started or enabled yet.\n\n' "$unit" "$user"
usage
