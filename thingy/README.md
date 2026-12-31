# Thingy 0.11.9 — Rotary encoder support

Thingy is a Rust + SDL2 native dashboard for Raspberry Pi Zero 2 W and an
800x480 HDMI touchscreen. Version 0.11.0 keeps the staged GPU texture loading,
adaptive 5 FPS idle refresh, 60 Hz interaction and touch navigation that
were verified on v0.4. No audio is played on the Pi: Spotify continues
playing on the user's existing Spotify Connect device (phone/PC/speaker).

## Fresh install

Use the distribution's top-level README.md and install.sh for a new Pi.
The deploy directory also includes the autostart and optional boot splash helpers.

## Update the running installation

Copy the v0.11.0 ZIP to the Pi home directory. Stop the autostart service before
updating. It remains enabled at boot; the existing service and boot settings
are not modified.

```bash
sudo apt install python3-pil
sudo systemctl stop thingy.service
unzip ~/Thingy-Rust-v0.11.0.zip -d ~/thingy-v0110-update
bash ~/thingy-v0110-update/thingy/deploy/update-existing.sh ~/thingy
cd ~/thingy
python3 tools/test_spotify_api.py
cargo test --features gpio -j 1 && cargo build --release --features gpio -j 1 && sudo systemctl start thingy.service
```

The updater backs up the old source/assets and release binary in
`~/thingy/.thingy-backups/pre-v0.11.0.*`; it leaves Cargo's cache, benchmarks,
systemd unit and personal configuration intact. Keep your prior RUSTFLAGS
for cache reuse. No new Rust dependencies are added from v0.7.0; python3-pil supports browser image uploads. The existing Spotify authorization is preserved,
and no new permissions are required when upgrading from v0.6. Only older
versions without library scopes need to reauthorize (see below). The
`reauthorize` command reuses the saved Client ID. The Python helper
uses only the standard library and JPEG/PNG art uses existing SDL2_image.

## Configure Thingy from your PC

On Thingy open **Settings → App Settings → Console Deck** (also Picture Frame
or Weather; Clock has a Browser setup row). Open the address shown on Thingy,
for example `http://192.168.0.42:8080`, in your PC's browser on the same
trusted local network. Enter the six-digit PIN shown on the display. The PIN
changes whenever the editor restarts. Save changes to apply them; the native
app reads the new settings within about one second.

- **Console Deck**: 1–8 named pages with 12 customizable buttons each. Set label,
  color, icon, link to another page, website URL, approved Windows application,
  keyboard shortcut, Steam game or macro. Unconfigured buttons do nothing except show a notice.
  Page links work without a PC connection.
- **Clock**: large clock, photo-backed center clock, compact clock, and split
  photo/clock layout based on the Figma designs. Choose background, text color,
  date, format and optional weather. The clock uses Thingy's selected timezone.
- **Picture Frame**: upload photos, reorder them, and choose cover/contain and
  an interval (5–300 seconds). A single photo remains on screen.
- **Weather**: select a city, units, background and text color. Open-Meteo's
  noncommercial weather and geocoding APIs require internet access; current
  conditions are refreshed approximately every ten minutes. Cached results
  are labeled when stale. No weather location is selected automatically.

### New in 0.11.0

- Select **Launch Steam game** in the Console Deck editor (or a macro step).
  The updated Windows companion detects installed Steam titles automatically
  from Steam's registry entries and library manifests, including extra drives.
  It refreshes approximately every 30 seconds; names and numeric AppIDs only
  are shared with the Pi. No Steam account sign-in or API key is needed.
  Currently installed titles are supported, not uninstalled or non-Steam
  shortcuts. Some installed Steam applications/tools may also be listed.
- Choose a game using the search field. Its name fills a blank title and
  the editor tries to fetch artwork from Steam's CDN/store metadata when
  the tile has no manual image. **Use Steam artwork** retries or replaces
  the image; uploaded or pasted custom artwork also works. Artwork is cached
  locally on Thingy, so launch does not depend on image downloads. The Pi
  needs internet access to obtain artwork; unavailable artwork does not
  prevent launching the game.
- Touch a configured tile to launch through the local Steam client. Only
  detected installed AppIDs are accepted, with no arbitrary launch arguments.
  Steam steps can be combined with app, website, shortcut and wait steps.
- Drag a tile onto another position to swap **all** of their settings, including
  macros, images, titles, and page links. Dropping onto another page tab moves
  it into that page's first unused slot; a full page is not overwritten.
  **Reset color** restores only the default #424242 background. Save to apply
  these edits to Thingy.
- Update both Pi and Windows companion. Exit the old companion using its tray
  menu **Exit**, download the new ZIP from the browser, and run Start-Thingy.cmd.
  A versioned executable builds once even if the previous EXE is in the same
  folder. Existing connection and approved apps are reused.

Tests: `python3 tools/test_config_api.py`, `python3 tools/test_steam_art.py`,
`node tools/test_editor_macro.js`; optional `node tools/test_browser_steam.js`
requires Playwright and a working Chromium. On Windows, `Test-Steam.cmd`
runs synthetic Steam library fixtures. Real game launching and actual Steam
art availability require a Windows/Pi test.

### New in 0.10.0

- **Settings → Sleep** blanks the screen, stops rendering and background UI
  polling, and attempts HDMI DPMS off using SDL's existing DRM master.
  Touch the screen to wake (the first tap is consumed). A key or encoder
  movement can wake it too. Windows companion, editor and OS remain available.
  HDMI panel power behavior depends on the display controller. If DPMS is
  unavailable, Thingy falls back to one black frame and pauses rendering.
  A black frame does not guarantee the physical backlight is off.
  Set `THINGY_SLEEP_DPMS=0` for blank-only operation if HDMI wake is unreliable.
  This is display-only sleep, not system suspend.
- All Settings family back buttons are at the top right, across EN/CZ/NL
  and both themes.
- A compiled Windows Forms companion replaces PowerShell. Extract into a
  permanent folder, exit the old companion, and run `Start-Thingy.cmd`.
  It uses the Windows .NET Framework compiler to build once locally; subsequent
  starts open the EXE. No PowerShell or execution-policy change is needed.
  Windows compiler availability and physical Pi sleep/wake require validation
  on the actual devices.
- A system tray menu, optional start with Windows, automatic reconnect,
  native approved-app manager and browser-triggered file chooser. The
  old encrypted pairing and allowlist under LocalAppData are reused.
  Empty app lists work; malformed JSON is not overwritten. New app
  approvals are sent automatically. The chooser request is delivered again
  if its response was lost, without opening duplicate dialogs.

### New in 0.9.0

- The Console Deck title is optional. Leave the title empty or uncheck
  **Show title on tile**; the image stays visible without a label or overlay.
  Existing named buttons continue displaying titles unless you disable them.
- Choose **Macro (multiple actions)** as a button action. Add up to 12
  steps, reorder them with the arrows and choose an approved Windows app,
  HTTP(S) website, recorded keyboard shortcut, or wait (0.1–10 seconds per
  wait, up to 30 seconds total). Save, then touch the button to execute.
  Example: open Chrome, open Discord, wait 2 seconds, send a keyboard shortcut.
- The companion runs macros sequentially on Windows and keeps its heartbeat
  connected during waits. Other PC actions are suppressed until the macro
  finishes, preventing shortcuts from interfering. A failed action or lost
  connection stops the remaining steps. Keyboard shortcuts act on the
  foreground app, and app launch is asynchronous; use a wait where needed.
- The companion retains the multiple-app allowlist support. Close any old companion, download the new one in the editor, extract and run it. Pairing and approved apps are retained.
  Both the Pi update and Windows companion 0.9.0 or later are required for macros.
  Older companions still support ordinary actions.

### New in 0.8.1

- Select a Keyboard shortcut action, click **Record shortcut**, and press
  the keys together; the editor saves the combination. Some Windows/browser
  reserved shortcuts do not reach browser pages and can still be entered manually.
- Copy an image or take a screenshot, then press Ctrl+V in Console Deck,
  Clock, Picture Frame, or Weather. A Paste image button explains where to
  paste. Only clipboard image files are uploaded; text and URLs are not.
- Select an Open Windows app action and click **Browse PC…**. The updated
  companion opens a native Windows .exe chooser, and registers the selected
  program locally. Names and opaque IDs are published to the editor; paths
  and executable bytes stay on the PC. The chosen app is assigned to the
  original button, even if you navigate to another page while the picker is open.
- Browser setup shows an active wired IPv4 address (usb*/eth*/enx*) alongside
  Wi-Fi when available. The editor and companion already work over ordinary
  IP networking. No USB gadget configuration, network change or reboot is
  performed by the update.

**Important for Pi Zero 2 W:** the Pi has one OTG data port, and its power-only
port cannot carry data. If its USB touchscreen is connected as a HID device
to the OTG data port, USB Ethernet gadget mode would disable USB host mode
and lose touch. Do not enable gadget mode with this wiring. Use Wi-Fi, or
an OTG hub plus a USB Ethernet adapter for an additional wired connection.
For a compatible future wiring, consult Raspberry Pi's official USB gadget
instructions: https://www.raspberrypi.com/news/usb-gadget-mode-in-raspberry-pi-os-ssh-over-usb/
Keep Wi-Fi as a fallback. Use the wired editor address on Thingy to pair the
PC over that network; the app never automatically sends tokens to guessed addresses.

### Pair Windows 10 or 11

1. In the editor, choose **Windows companion**.
2. Download and extract the ZIP on the PC into a permanent folder. Exit any
   older companion and open `Thingy-Companion.exe`. The source-only version
   uses `Start-Thingy.cmd` to compile the same executable.
3. Existing pairing is retained. For new pairing select **Generate setup
   code**, then **Copy setup code**. Click **Paste setup code** in the companion
   and confirm the local device address. Manual entry remains available.
4. Keep the companion running in your signed-in Windows session. Add approved
   apps in its searchable list, or select **Browse PC…** in the deck editor.
   Configure a deck button and test it on Thingy.

The PC initiates its authenticated connection to the Pi. There is no inbound
Windows listener or admin requirement. Shortcuts target the foreground app.
The Windows companion saves the token encrypted for your Windows user.
To revoke it, generate a new token. The editor uses plain LAN HTTP: **do not
port-forward port 8080, expose it to the internet, or use an untrusted Wi-Fi
network**. The editor is English; native menus retain EN/CZ/NL. Custom settings
and uploaded images are stored separately from existing settings and Spotify,
in `~/.config/thingy` (or the configured XDG directory). Images are resized
and re-encoded by the server, not processed during every native frame.

The Python editor launches after the Rust app presents its first frame, and
the browser is not embedded on the Pi. Set `THINGY_NO_EDITOR=1` to disable it.
For local verification: `node tools/test_editor_input.js`, `node tools/test_editor_macro.js`, `python3 tools/test_config_api.py`, `python3 tools/test_steam_art.py`,
`python3 tools/test_spotify_api.py`, `python3 tools/verify_assets.py`, and
`SDL_VIDEODRIVER=dummy cargo test --features gpio -j 1`.

## Settings

- **Dark Mode** instantly changes the Thingy dashboard, clock, settings, app settings,
  and other non-Spotify screens. Spotify deliberately retains its dark player appearance.
- **Language**: English, Czech (Čeština), Dutch (Nederlands). Thingy’s visible menus,
  settings and common playback messages are localized. Song/playlist titles and
  arbitrary service-provided errors are not translated.
- **TimeZone**: System (default), Prague, Brussels, Amsterdam, London, New York,
  Tokyo. Thingy uses the selected IANA timezone including daylight-saving rules for
  its clock and Spotify header. Linux's own timezone is not changed.
- **Device Information** and **WiFi information** show the currently active WLAN
  SSID and IPv4 address, when available. They query NetworkManager off the UI thread;
  the app never changes or rescans the network. A missing value shows Not available.
- **App Settings → Clock**: 12/24-hour formatting is applied to the clock and Spotify
  header by default. Choose Browser setup for per-app appearance options.
- **Reset** asks for confirmation before restoring Thingy preferences to defaults.
  It never resets Linux, removes authorization, changes Wi-Fi, or alters the boot splash.

Preferences are saved atomically to `~/.config/thingy/preferences.json` (or
`$XDG_CONFIG_HOME/thingy/preferences.json`). The earlier `clock24` preference is
migrated on load. Defaults: dark, English, system timezone, 24-hour time.
The six appearance sets are pre-baked at 800×480; only the chosen set is loaded
into the renderer, leaving existing staged loading and adaptive refresh in place.
To regenerate offline assets, run `python3 tools/bake_assets.py`; that also invokes
`tools/bake_preferences.py`.

See the verification commands below. Preview screenshots use example information; actual KMSDRM/HDMI and Windows action execution need a test on the devices.

## Spotify account setup (one time)

This is a personal, non-commercial Spotify Web API integration. Premium is
required for the app owner and playback control. Register/create your app at
https://developer.spotify.com/dashboard (choose Web API / Personal). Add the
exact redirect URI:

```text
http://127.0.0.1:8765/callback
```

Use the Client ID locally. **Do not copy the Client Secret or your Spotify
password into Thingy, chat, source code, environment files, or the service.**
The PKCE flow deliberately doesn't need a secret. If one was shared, rotate
it in the developer dashboard. If authorizing a different account from the
app owner, ensure it is authorized in User Management.

### Browser setup (recommended)

Open the browser setup screen on Thingy, visit its local address in your
browser, and enter the screen's PIN. Choose **Spotify**. Add the exact redirect
URI above to your Spotify developer app and paste its Client ID into Studio.
Select **Prepare Spotify sign-in**, then **Open Spotify sign-in** and approve
access on Spotify's own website. Your browser may show that the localhost
callback cannot be reached; copy the full URL from its address bar into
Studio's callback field and select **Finish connection**. The five-minute
PKCE attempt is bound to the authenticated browser session. Use **Test
connection** to check authorization, or **Disconnect** to remove local tokens.
Reconnecting retains the old authorization until the new one succeeds.

### Headless login via SSH tunnel (optional legacy method)

On your desktop/laptop, open a fresh terminal. Replace the hostname with
the Pi's actual IP if mDNS does not work:

```bash
ssh -L 8765:127.0.0.1:8765 admin@Thingy.local
```

In that SSH session, run:

```bash
cd ~/thingy
python3 tools/spotify_api.py login YOUR_CLIENT_ID
```

For an existing login, use `python3 tools/spotify_api.py reauthorize` instead.
It retrieves the saved Client ID and replaces the token only after successful
authorization. Grant library-read, private-playlist-read and collaborative-playlist-read.
In Termius create a local port forward from port 8765 on your computer to
127.0.0.1:8765 on the Pi, and keep it open while authorizing.

Open the printed authorization URL in the computer's web browser, not on
the Pi. Sign in with Spotify there and approve the requested permissions.
The browser goes back to its own 127.0.0.1:8765; the SSH tunnel forwards that
connection to the Pi's private listener. The helper validates the random
OAuth state, exchanges the PKCE code, and stores the token locally. The
listener is bound only to localhost and closes when login completes or times
out after five minutes. Do not share the authorization URL or callback.

The token file lives in `~/.config/thingy/spotify.json` (or under
`$XDG_CONFIG_HOME`) with file mode 0600. It is not part of this package or
updater backups. It contains credentials; keep it private. Tokens refresh
automatically, and commands never put the token in command-line arguments.

Start a track on your phone/PC and check the API:

```bash
python3 tools/spotify_api.py check
sudo systemctl start thingy.service
```

Tap Spotify on the touchscreen.

## Implemented live functionality

- Active Spotify Connect device name, current track/artist, progress, duration,
  playback state, original aspect-ratio album art. On Home, the album cover
  fills a rounded square card beneath a neutral gray scrim. No QR code,
  visible track link or card instruction.
- Play/pause, previous/next on Home and Song, tap or drag to seek on Home and Song, and change volume in Song. Round slider
  handles preview locally
  and send one command on release. No mute button. Device support and Spotify
  restrictions determine which commands are accepted.
- Recently played: up to 12 items; select a track to play on the active device.
- Liked Songs: scroll 20 saved tracks per API page; Prev/Next access additional
  pages. Selecting a song queues that song and following available tracks on
  the current loaded page (not the entire saved collection).
- Playlists: browse lists of 20 playlists and open any accessible playlist.
  Play all starts the playlist context. Selecting a track starts at its
  original absolute position in the playlist, retaining the playlist context.
  Unavailable/local songs are skipped in the rows; Spotify can restrict contents.
- Touch does not draw focus outlines; keyboard/encoder navigation retains focus.
- Liked Songs, Playlists, playlist tracks and Recently Played include cover
  thumbnails before their titles. Only visible rows are requested, with a
  generic placeholder for unavailable covers. Album/playlist artwork keeps
  its original aspect ratio.
- Routine "Connected", "Sending command" and update labels are removed.
  Actual user-actionable errors and empty/list-loading states remain.
- Touch and GPIO selection use the same commands; encoder is available automatically on Thingy OS 0.11.9+, with GPIO access; legacy installs remain opt-in.
- Missing credentials, no device, offline API and request limits have visible
  status feedback rather than fabricated playing data.

Search, device selection/transfer,
and local audio playback are deferred. The old sample screens remain
only in the unattended navigation benchmark, which makes no Spotify API
requests. The existing GPU design is retained; the live cards replace
baked demo text/controls. Dynamic
Latin/Czech metadata glyphs are supported; unsupported scripts fall back to
question marks. Long text is clipped with an ellipsis.

## Performance and privacy

Rust still owns navigation, input and rendering. A lazy Rust worker starts
a short-lived Python HTTPS helper for each Spotify request; no additional
Python process runs when the Spotify screens are closed. All credentials,
HTTP, token refresh, response parsing and downloads stay off the UI thread;
only small state updates and one-time GPU image upload run there.

The player polls roughly every 5 seconds when playing, 10 seconds when
paused, with a short follow-up refresh after commands. The progress bar and
elapsed time advance locally between snapshots. Play/pause and slider changes
preview immediately, then reconcile with Spotify. Commands are serialized and
explicitly target the current device ID when supplied. Cover downloads run on
a separate worker and never block the command queue. A third serial worker
downloads visible library thumbnails, decodes and scales them to 56x56 RGBA
on the CPU off the UI thread, and uploads only the tiny pixel buffer.
The bounded 24-texture cache holds about 294 KiB of pixel payload. There
are no extra Web API calls for thumbnails; their URLs come from list metadata.
Requests stop
when navigating out of Spotify. Recent history and library pages load on request. Only one 20-item page per
  library view is held, and stale playlist replies are ignored.
HTTP 429 backoff honors Retry-After (or a conservative one-hour fallback).
No automatic retry of playback mutations on a network timeout. Metadata
and artwork are kept only in the running process, not a persistent media
cache. The screen does not show content links; the already-existing optional
SSH helper `python3 tools/spotify_api.py link` can retrieve a current Spotify URL.

## Troubleshooting

- Nothing playing: open Spotify on a Premium device and start a track.
- Authorization denied: verify the Personal app tier, Premium, user access and
  the exact loopback redirect; repeat login if needed.
- If the laptop browser cannot reach the callback, use the SSH `-L` command
  above and leave the SSH session open until login completes.
- `Spotify request limit; waiting`: allow the API backoff to expire. Personal
  quota limits are not published; changing apps to evade quotas is not valid.
- Library access: if you see "Sign in again for library access", stop Thingy
  and run `python3 tools/spotify_api.py reauthorize` with the original SSH port
  forward. Start the service again after successful login.
- Volume N/A: the active Spotify device does not advertise remote volume support.
- Restricted actions: Spotify may prohibit remote seeking/skipping or volume on
  some playback contexts or devices. Try a regular track on your PC.
- If controls fail, note the visible status; use the service log below.
- Logout: `python3 tools/spotify_api.py logout` (removes the local token).
  Then restart Thingy. Revoke Spotify app access in account settings to
  invalidate authorization server-side.
- App service: `sudo journalctl -u thingy -b -n 50 --no-pager`
- For a normal manual run: stop the service, then `./deploy/run-pi.sh`.
  `--continuous` returns the original full-rate presentation policy;
  `--eager-assets` loads all static assets before first frame.
- Benchmark after the live UI test: stop service then
  `SDL_VIDEODRIVER=kmsdrm SDL_RENDER_DRIVER=opengles2 ./tools/benchmark.sh 30 --fullscreen --nav-benchmark`.
  This intentionally runs only an offline deterministic workload.

## Validation

- `cargo test --features gpio -j 1` — 52 Rust tests passed locally.
  With `SDL_VIDEODRIVER=dummy` the renderer test actually composes all screens
  in each language/theme. The normal executable also passed its software
  startup check, with two textures loaded at startup.
- `python3 tools/test_spotify_api.py` — 20 Python tests passed.
- `python3 tools/verify_assets.py` and `python3 tools/sdl_smoke.py` verify
  the graphic files and SDL software composition.
- Active appearance plus shared static texture payload: about 31.32 MiB,
  not measured Pi process RSS. Other language/theme sets stay on disk.

Real KMSDRM/HDMI timing and NetworkManager queries remain to be verified on
the actual Pi. Live Spotify authorization and existing playback behavior
are preserved by the updater.

Official API references:
- https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers
- https://developer.spotify.com/personal/documentation/web-api/concepts/authorization-code-pkce-flow
- https://developer.spotify.com/personal/documentation/web-api/reference/get-information-about-the-users-current-playback
- https://developer.spotify.com/personal/documentation/web-api/concepts/rate-limits-personal

### Console Deck app shortcuts and PC audio (0.11.3)
- Choose **Open Thingy app → Spotify** (also Clock, Weather or Picture Frame) to open the on-device app. Back returns to the same deck page.
- Use **Icon size** to center images at 25–100% of the tile; existing images retain their original size.
- Choose **PC audio control** to toggle the default Windows speakers or microphone mute or adjust their respective levels in 5% increments.
- Mute tiles use the live Windows endpoint state, including changes made outside Thingy. Customize the muted background, optionally upload a separate muted image, and preview either state in the editor. An unavailable endpoint is shown as unknown, not as unmuted.
- Download and restart Windows Companion 0.11.3 from Thingy Studio for the new audio protocol. Existing pairing and deck configuration are retained. The controls affect the Windows default audio endpoints, not individual app-specific mute buttons.

### 0.11.4 maintenance
- Preserve the Raspberry Pi OS Lite installer, existing-install updater, boot splash and source-only Windows companion ZIP. These still support legacy non-Thingy-OS devices.
- Fix audio status badges to use the existing 17px font atlas; exercise actual SDL rendering with unavailable, unmuted and muted endpoints.
- Remove unused textures and generated previews (keep the smoke-test reference); retired OS-only diagnostic patch workflows remain accessible in Git history.
- Signed Thingy OS updates include the Windows download ZIP, not the Windows development/test sources. The separate legacy source installation still contains those files.

### 0.11.9
- Thingy OS automatically initializes the existing rotary encoder (BCM A=17, B=27, push=22). Turn to navigate, short press to select, hold for back. GPIO initialization errors are nonfatal; the touchscreen remains enabled.
- Early Thingy OS images lack GPIO device access for the locked application user. Use the one-time physical SD-card helper in `thingy/deploy/enable-encoder-os.py` (see the root README), then reboot. No reflash or update-key change is needed.
- Raspberry Pi OS legacy installs still opt in using `--gpio`. Use `--no-gpio` or `THINGY_DISABLE_GPIO=1` to disable automatic initialization.

### 0.11.8
- Tap the Figma-derived heart beneath the connected Spotify device on either player screen. An outline is not saved; a filled green heart is in Liked Songs. The state follows the current Spotify track and updates after Spotify confirms a change.
- Reconnect Spotify once in Thingy Studio to grant permission to add and remove saved songs. Existing playback and legacy installation support remain unchanged.

### 0.11.7
- In Studio, select a dashboard tile and choose its app or widget from one dropdown. Drag tiles to swap positions, drag onto another page tab to move into an empty slot, or use Swap selected tile on touch screens.
- Add up to eight dashboard pages, with six slots per page and a shared background. On Thingy, swipe left or right or tap the arrows to switch pages. Returning from an app keeps the current dashboard page.
- Existing one-page layouts and the default dashboard are preserved; at least one Settings tile must remain accessible.

### 0.11.6
- The Windows companion checks the official GitHub feed on launch and every six hours; install the latest version directly in the app.
- Update downloads verify GitHub's SHA-256 digest and executable version. The app closes, replaces the executable, then restarts, retaining local pairing, approvals and a previous executable backup.
- No Pi update is needed for subsequent Windows companion updates. The first 0.11.6 companion installation is still manual.

### 0.11.5
- **Application volume:** choose an active playback session on the default Windows output device. Mute or raise/lower by 5%; grouped sessions of the same process name are controlled together.
- **Automatic profiles:** assign an approved foreground app to a deck page. The first matching page is selected when the active app changes; a manual selection stays until the next foreground change.
- **Dynamic buttons:** approved app tiles can use different icons and colors when their process is running. The companion reports approved app IDs (not executable paths).
- **Power controls:** lock, sleep, shut down or restart Windows after a separate confirmation on Thingy. These actions cannot run as macro steps.
- **Dashboard:** keep the original layout or customize six app/widget slots, background color/photo, clock/date, weather and PC connection/volume widgets. Settings always remains available.
- **Studio:** local icon library, title size/position, icon position, rounded/square/circle tiles and an enlarged unsaved preview.
- **Companion updates:** version warning on the device and in Studio; exit the old tray app and install the new download. Existing pairing and configuration are preserved.
- **Loading screen:** display the existing branded artwork when SDL starts, until the first usable dashboard frame. This app-only update does not modify the kernel boot splash or immutable OS.
