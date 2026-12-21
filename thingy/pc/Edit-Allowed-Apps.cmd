@echo off
if not exist "%LOCALAPPDATA%\ThingyCompanion\apps.json" (
  call "%~dp0Start-Thingy.cmd"
  exit /b
)
start "" notepad.exe "%LOCALAPPDATA%\ThingyCompanion\apps.json"
