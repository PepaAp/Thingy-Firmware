@echo off
setlocal
cd /d "%~dp0"
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" set "CSC=%SystemRoot%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo .NET Framework compiler not found.
  pause
  exit /b 1
)
"%CSC%" /nologo /target:exe /reference:System.dll /reference:System.Core.dll /out:Thingy-Steam-Test.exe SteamLibrary.cs SteamLibrary.Tests.cs
if errorlevel 1 (
  pause
  exit /b 1
)
Thingy-Steam-Test.exe
set "RESULT=%errorlevel%"
del Thingy-Steam-Test.exe
pause
exit /b %RESULT%
