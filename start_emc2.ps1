<#
.SYNOPSIS
    EMC2 (Erster Mond Clipping Console) one-click Windows launcher.
.DESCRIPTION
    Verifies Python 3.11+, bootstraps .venv, FFmpeg static build and npm deps,
    starts FastAPI (127.0.0.1:8000) + Vite (127.0.0.1:5173) and opens the browser.
#>
param([switch]$NoBrowser, [switch]$BuildFrontend)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$Venpy = Join-Path $Root '.venv\Scripts\python.exe'
$LogDir = Join-Path $Root 'tmp_work\logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

function Write-Step($msg) { Write-Host "[EMC2] $msg" -ForegroundColor 'DarkYellow' }
function Write-Err($msg)  { Write-Host "[EMC2] $msg" -ForegroundColor 'Red' }

# Restore the host console (leave ANSI/mouse capture mode) when the launcher exits.
function Reset-Emulation {
    try {
        [Console]::Write("`e[?1000l`e[?1002l`e[?1003l`e[?1006l`e[0m")
    } catch { }
}

# 1. Python 3.11+ (prefer the project .venv)
$PyCmd = $null
if (Test-Path $Venpy) {
    Write-Step 'Using venv Python: .\.venv\Scripts\python.exe'
    $verOut = & $Venpy -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
    if ($LASTEXITCODE -ne 0 -or $verOut -notmatch '^(\d+)\.(\d+)$' -or ([int]$Matches[1] -lt 3 -or ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -lt 11))) {
        Write-Err '.venv python is missing or not Python 3.11+.'
        Read-Host 'Press Enter to exit'
        exit 1
    }
} else {
    foreach ($candidate in @('py -3.11', 'py -3', 'python')) {
        $parts = $candidate.Split(' ')
        $exe = $parts[0]
        $args = if ($parts.Length -gt 1) { @($parts[1], '-c', 'import sys; print(sys.version_info[:2])') } else { @('-c', 'import sys; print(sys.version_info[:2])') }
        try {
            $out = & $exe @args 2>$null
            if ($LASTEXITCODE -eq 0 -and $out -match '\((\d+),\s*(\d+)\)') {
                if ([int]$Matches[1] -ge 3 -and [int]$Matches[2] -ge 11) {
                    $PyCmd = $candidate
                    break
                }
            }
        } catch {}
    }
    if (-not $PyCmd) {
        Write-Err 'Python 3.11+ is required (yt-dlp 2026.12 needs it). Install from https://www.python.org/downloads/ and re-run.'
        Read-Host 'Press Enter to exit'
        exit 1
    }
    Write-Step "Using Python via: $PyCmd"
}

if (-not (Test-Path $Venpy)) {
    Write-Step 'Creating .venv ...'
    $parts = $PyCmd.Split(' ')
    if ($parts.Length -gt 1) { & $parts[0] $parts[1] -m venv .venv } else { & $parts[0] -m venv .venv }
}
if (-not (Test-Path $Venpy)) {
    Write-Err '.venv could not be created. Auto-setup with: py -3.11 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt'
    exit 1
}

$reqHashFile = Join-Path $Root '.venv\requirements.sha256'
$currentHash = (Get-FileHash (Join-Path $Root 'requirements.txt') -Algorithm SHA256).Hash
if (-not (Test-Path $reqHashFile) -or (Get-Content $reqHashFile -Raw).Trim() -ne $currentHash) {
    Write-Step 'Installing Python dependencies ...'
    & $Venpy -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Err 'pip install failed'; exit 1 }
    $currentHash | Set-Content $reqHashFile
}
# Verify key Python deps inside the .venv process.
Write-Step 'Verifying Python dependencies in .venv ...'
& $Venpy -c "import yt_dlp; print('yt-dlp ' + yt_dlp.version.__version__)"
if ($LASTEXITCODE -ne 0) { Write-Err 'yt-dlp is not importable in .venv'; exit 1 }

# 2. FFmpeg / ffprobe (static full build with libass, loudnorm, silencedetect)
$ffmpegExe = $null
$ffmpegLocal = Get-ChildItem (Join-Path $Root 'tools\ffmpeg') -Recurse -Filter 'ffmpeg.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($ffmpegLocal) { $ffmpegExe = $ffmpegLocal.FullName }
elseif (Get-Command ffmpeg -ErrorAction SilentlyContinue) { $ffmpegExe = (Get-Command ffmpeg).Source }
if (-not $ffmpegExe) {
    Write-Step 'Bootstrapping FFmpeg static build (first run only, ~208 MB) ...'
    $zip = Join-Path $env:TEMP 'emc2_ffmpeg.zip'
    Invoke-WebRequest -Uri 'https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' -OutFile $zip -UseBasicParsing
    Expand-Archive -Path $zip -DestinationPath (Join-Path $Root 'tools\ffmpeg') -Force
    Remove-Item $zip -Force
    $ffmpegLocal = Get-ChildItem (Join-Path $Root 'tools\ffmpeg') -Recurse -Filter 'ffmpeg.exe' | Select-Object -First 1
    if ($ffmpegLocal) { $ffmpegExe = $ffmpegLocal.FullName }
}
if (-not $ffmpegExe) {
    Write-Err 'FFmpeg could not be bootstrapped. Add ffmpeg.exe to PATH or download yt-dlp/FFmpeg-Builds.'
    exit 1
}
$ffmpegDir = Split-Path $ffmpegExe -Parent
$ffprobeExe = $null
$ffprobeLocal = Get-ChildItem $ffmpegDir -Filter 'ffprobe.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($ffprobeLocal) { $ffprobeExe = $ffprobeLocal.FullName }
elseif (Get-Command ffprobe -ErrorAction SilentlyContinue) { $ffprobeExe = (Get-Command ffprobe).Source }
if (-not $ffprobeExe) {
    Write-Err "ffprobe not found next to $ffmpegExe."
    exit 1
}
Write-Step "FFmpeg: $ffmpegExe"
Write-Step "ffprobe: $ffprobeExe"
# Propagate the resolved binaries to child processes (uvicorn, yt-dlp).
$env:PATH = "$ffmpegDir;$env:PATH"
$env:EMC2_FFMPEG = $ffmpegExe
$env:EMC2_FFPROBE = $ffprobeExe

# 3. .env + kill switch
$EnvFile = Join-Path $Root '.env'
if (Test-Path $EnvFile) {
    foreach ($line in Get-Content $EnvFile) {
        if ($line -match '^\s*([\w_]+)=(.*)$' -and -not [Environment]::GetEnvironmentVariable($Matches[1])) {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim('"'))
        }
    }
}
if ([Environment]::GetEnvironmentVariable('EMC2_KILL_SWITCH') -eq '1') {
    Write-Err 'EMC2_KILL_SWITCH=1 — automation and publishing are disabled. Set it to 0 to resume.'
}

# 4. Frontend dependencies
$Frontend = Join-Path $Root 'frontend'
if (Test-Path (Join-Path $Frontend 'package.json')) {
    if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) {
        Write-Step 'Installing frontend dependencies (npm) ...'
        Push-Location $Frontend
        npm install --no-audit --no-fund
        Pop-Location
    }
    if ($BuildFrontend -or -not (Test-Path (Join-Path $Frontend 'dist\index.html'))) {
        Write-Step 'Building static frontend ...'
        Push-Location $Frontend
        npm run build
        Pop-Location
    }
}

# 5. Launch FastAPI + Vite
$HostAddr = if ([Environment]::GetEnvironmentVariable('EMC2_HOST')) { [Environment]::GetEnvironmentVariable('EMC2_HOST') } else { '127.0.0.1' }
$Port = if ([Environment]::GetEnvironmentVariable('EMC2_PORT')) { [Environment]::GetEnvironmentVariable('EMC2_PORT') } else { '8000' }
$ApiUrl = "http://$HostAddr`:$Port"
$UiUrl = 'http://localhost:5173'

$api = $null
$vite = $null
try {
    Write-Step "Starting FastAPI on $ApiUrl ..."
    $api = Start-Process -FilePath $Venpy -ArgumentList @('-m', 'uvicorn', 'backend.main:app', '--host', $HostAddr, '--port', $Port) `
        -WorkingDirectory $Root -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir 'api.log') -RedirectStandardError (Join-Path $LogDir 'api.err.log')

    if (Test-Path (Join-Path $Frontend 'node_modules')) {
        Write-Step "Starting Vite on $UiUrl ..."
        $vite = Start-Process -FilePath 'cmd.exe' -ArgumentList @('/c', 'npm run dev -- --host 127.0.0.1 --port 5173') `
            -WorkingDirectory $Frontend -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $LogDir 'vite.log') -RedirectStandardError (Join-Path $LogDir 'vite.err.log')
    } else {
        $UiUrl = $ApiUrl
    }

    # Wait for backend health (real endpoint: /api/health). API logs are redirected to files.
    Write-Step "API logs: $LogDir\api.log (stdout/access) | $LogDir\api.err.log (errors)"
    $healthOk = $false
    $lastHealthError = $null
    for ($i = 0; $i -lt 30; $i++) {
        try {
            $health = Invoke-RestMethod -Uri "$ApiUrl/api/health" -TimeoutSec 2
            if ($health.status -eq 'ok') { $healthOk = $true; break }
            $lastHealthError = "unexpected health payload"
        } catch {
            $lastHealthError = $_.Exception.Message
        }
        if ($api.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }

    if ($healthOk) {
        Write-Host "[EMC2] Backend OK (HTTP 200) — FastAPI ready on $ApiUrl" -ForegroundColor Green
        Write-Step "Ready! Opening $UiUrl"
        if (-not $NoBrowser) { Start-Process $UiUrl }
        while (-not $api.HasExited -or ($vite -and -not $vite.HasExited)) { Start-Sleep -Seconds 1 }
    } else {
        Write-Host "[EMC2] Backend ERROR — did not respond on :$Port" -ForegroundColor Red
        if ($lastHealthError) { Write-Host "[EMC2] Last health check error: $lastHealthError" -ForegroundColor Red }
        $errLog = Join-Path $LogDir 'api.err.log'
        $outLog = Join-Path $LogDir 'api.log'
        if (Test-Path $errLog) {
            Write-Host "[EMC2] Last backend error log lines ($errLog):" -ForegroundColor DarkYellow
            Get-Content $errLog -Tail 20 | ForEach-Object { Write-Host "  $_" }
        }
        if (Test-Path $outLog) {
            Write-Host "[EMC2] Last backend output lines ($outLog):" -ForegroundColor DarkYellow
            Get-Content $outLog -Tail 20 | ForEach-Object { Write-Host "  $_" }
        }
        if ($api -and $api.HasExited) {
            Write-Host "[EMC2] Backend process exited early (exit code: $($api.ExitCode))." -ForegroundColor Red
        }
        Write-Host "[EMC2] Fix the error above, then rerun .\start_emc2.ps1" -ForegroundColor Red
        Write-Host "[EMC2] Press Enter to stop launched processes and exit." -ForegroundColor DarkYellow
        Read-Host | Out-Null
    }
} finally {
    foreach ($p in @($vite, $api)) {
        if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
    }
    Write-Step 'EMC2 stopped.'
    Reset-Emulation
}
