Thingy Windows Companion 0.11.5
===============================

Windows 10/11, signed-in desktop session. No administrator or PowerShell.

1. Exit the old companion using its tray icon > Exit.
2. Extract into a permanent folder, e.g. Documents\ThingyCompanion.
3. Double-click Thingy-Companion.exe. If this is a source-only ZIP without
   the executable, double-click Start-Thingy.cmd to build it locally.
4. Existing pairing and approved apps are reused automatically from
   %LOCALAPPDATA%\ThingyCompanion. For a new connection open Thingy Studio
   > Windows companion > Generate setup code > Copy setup code. In the
   Windows app click Paste setup code and confirm the local device address.
   The companion also supports manual address/token entry.
5. The connection status shows whether Thingy is online. Open Thingy Studio
   opens the saved device in your browser. The searchable application list
   lets you add and remove approvals. Only approved apps can be launched.
6. In the Console Deck editor select Open Windows app and Browse PC to
   approve an existing executable. Only the name and opaque ID are shared.
7. Closing the window hides it in the tray. Double-click its icon to reopen
   or right-click Exit to stop. Enable Start with Windows if desired.
   Keep the extracted folder in place so the startup entry remains valid.

Macros execute sequentially, with bounded waits. Hotkeys act on the foreground
app and cannot control elevated/locked Windows windows. Use trusted LAN only.
The executable is not Authenticode signed. Download it from your trusted Thingy.
No inbound Windows port or elevation is required.

Steam games
-----------
The companion scans Steam libraries (including other drives) for installed
titles every 30 seconds. Only names and numeric AppIDs are published to Thingy.
In the editor choose Launch Steam game, search, and select an installed game.
The editor tries to retrieve artwork from Steam over the Pi's internet connection.
If unavailable you can still launch the game, and upload your own image.
Steam titles are also supported in macros. No Steam API key is required.
Test-Steam.cmd optionally runs synthetic local library discovery tests; it does
not start a game or modify your real Steam libraries.

PC audio (0.11.5)
-----------------
Console Deck can toggle the mute of the default Windows playback or recording
device, and adjust each device's level in 5% increments. The companion reports
the actual mute/volume state, including changes made in Windows itself.
These are system endpoint controls, not per-app mute controls.
To update, quit the running companion, replace it with the new executable,
and start it again. Existing pairing and selected apps are preserved.

Smart deck (0.11.5)
-------------------
Foreground profiles and running-state icons use only approved app IDs.
Application volume controls use currently available sessions on the default
Windows output device; process names, not executable paths, are shared.
Lock/sleep/shutdown/restart are fixed actions confirmed on Thingy; they cannot
run in macros. Save your work before confirming shutdown or restart.
