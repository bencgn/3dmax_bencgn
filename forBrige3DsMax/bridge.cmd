@echo off
setlocal DisableDelayedExpansion
rem Discover only; execute the requested client command exactly once below.
set "_BENCGN_PYTHON="
rem Use UTF-8 only during path discovery, then restore the caller's code page.
for /f "tokens=2 delims=:" %%C in ('chcp') do set "_BENCGN_CODEPAGE=%%C"
chcp 65001 >nul
for /f "delims=" %%P in ('powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0bridge_launcher.ps1"') do set "_BENCGN_PYTHON=%%P"
if defined _BENCGN_CODEPAGE chcp %_BENCGN_CODEPAGE% >nul
if not defined _BENCGN_PYTHON exit /b 1
if "%~1"=="" (
    "%_BENCGN_PYTHON%" "%~dp0max_bridge_client.py" status
) else (
    "%_BENCGN_PYTHON%" "%~dp0max_bridge_client.py" %*
)
exit /b %errorlevel%
