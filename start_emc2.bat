@echo off
setlocal EnableExtensions
title EMC2 - Erster Mond Clipping Console
cd /d "%~dp0"

echo [EMC2] Checking Python 3.11+ ...
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3.11 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
    if %ERRORLEVEL% EQU 0 goto :pyok
    py -3 -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
    if %ERRORLEVEL% EQU 0 goto :pyok
)
python -c "import sys; assert sys.version_info >= (3,11)" >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo [EMC2] ERROR: Python 3.11+ required. Install from https://www.python.org/downloads/
    pause
    exit /b 1
)
:pyok
echo [EMC2] Python 3.11+ found.

if not exist ".venv\Scripts\python.exe" (
    echo [EMC2] Creating virtual environment ...
    py -3.11 -m venv .venv >nul 2>nul
    if not exist ".venv\Scripts\python.exe" python -m venv .venv
)
call ".venv\Scripts\activate.bat"

echo [EMC2] Verifying FFmpeg ...
where ffmpeg >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    if not exist "tools\ffmpeg" (
        echo [EMC2] FFmpeg not on PATH; PowerShell launcher will bootstrap it.
    )
)

echo [EMC2] Launching EMC2 ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_emc2.ps1" %*
if %ERRORLEVEL% NEQ 0 (
    echo [EMC2] Launcher exited with code %ERRORLEVEL%
    pause
)
endlocal
