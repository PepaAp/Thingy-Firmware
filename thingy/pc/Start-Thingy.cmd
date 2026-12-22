@echo off
cd /d "%~dp0"
if not exist "Thingy-Companion.exe" (
  call Build-Thingy.cmd
  if errorlevel 1 (
    echo Could not build Thingy Companion. See the error above.
    pause
    exit /b 1
  )
)
start "" "%~dp0Thingy-Companion.exe"
