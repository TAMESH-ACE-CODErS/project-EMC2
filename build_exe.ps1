<#
.SYNOPSIS
    Optional lightweight PyInstaller launcher build for EMC2.
.NOTES
    Models, FFmpeg and node_modules are NOT bundled — they are bootstrapped on first run.
    Static FFmpeg builds are GPLv3; check licensing before redistributing a bundled exe.
#>
param([switch]$Clean)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { throw 'Run start_emc2.ps1 first to create .venv.' }
& $Py -m pip install --disable-pip-version-check pyinstaller
if ($Clean) { Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue }
& $Py -m PyInstaller --onedir --name emc2-launcher --noconfirm `
    --add-data "presets;presets" --add-data "frontend\dist;frontend\dist" `
    --hidden-import uvicorn.logging --hidden-import uvicorn.loops.auto `
    --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.lifespan.on `
    backend\main.py
Write-Host "[EMC2] Built dist\emc2-launcher\emc2-launcher.exe" -ForegroundColor 'DarkYellow'
