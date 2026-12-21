Thingy Windows Companion 0.11.0
===============================

Windows 10/11, signed-in desktop session. No administrator or PowerShell.
1. Exit the old companion (right-click its tray icon > Exit, or Ctrl+C in
   the old PowerShell window).
2. Extract all files into a permanent folder, e.g. Documents\ThingyCompanion.
3. Double-click Start-Thingy.cmd. The first run builds Thingy-Companion-v0.11.0.exe
   locally using the Windows .NET Framework 4.x C# compiler, included on
   typical Windows 10/11 installations. No execution-policy changes.
   If a compile error occurs, keep the command window and report the error.
4. Existing pairing and apps are read from %LOCALAPPDATA%\ThingyCompanion.
   If needed, generate a token in Thingy's browser editor and enter the
   address and token, then click Connect / update pairing.
5. The window shows approved applications. Add app opens the PC file chooser;
   Remove selected revokes an approval. Reload list reads manual JSON edits.
   Blank, null, singleton and array allowlists are accepted. Invalid JSON
   is not overwritten; fix it or restore apps.json.bak, then reload.
6. In the browser's Console Deck editor select Open Windows app and Browse PC.
   Choose an existing .exe on the PC. Its name and opaque ID are sent to
   the editor; paths and file content stay local. Save the deck.
7. Closing the window hides it in the tray. Double-click the tray icon to
   reopen or right-click Exit to stop. If desired, tick Start with Windows.
   Keep the extracted folder in place so the startup entry remains valid.

Macros execute sequentially, with bounded waits. Hotkeys act on the foreground
app and cannot control elevated/locked Windows windows. Use trusted LAN only.
The executable is locally compiled; it is not Authenticode signed.
No new inbound Windows port or elevation is required.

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
