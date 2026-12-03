# ═══════════════════════════════════════════════════════════════
# start_aiservice.ps1 - Forward Fact AI Service Launcher
# ═══════════════════════════════════════════════════════════════
#
# Launches the FastAPI AI service from a local (non-OneDrive) working
# directory to avoid the Windows/OneDrive WinError 389 DLL loading bug
# that blocks torch's asmjit.dll when the process CWD is on OneDrive.
#
# Usage (from forward-fact\ai-service):
#   .\start_aiservice.ps1
#
# Optional environment overrides:
#   $env:PORT = "8001"           # default 8000
#   $env:RELOAD = "true"         # default false (dev reload)
# ═══════════════════════════════════════════════════════════════

$ErrorActionPreference = "Stop"

# ── Resolve paths ────────────────────────────────────────────────
$aiServiceDir   = $PSScriptRoot
$projectRoot    = Split-Path $aiServiceDir -Parent
$envFile        = Join-Path $projectRoot ".env"
$venvPython     = Join-Path $projectRoot "data-pipeline\venv\Scripts\python.exe"
$venvUvicorn    = Join-Path $projectRoot "data-pipeline\venv\Scripts\uvicorn.exe"

# ── Verify venv exists ───────────────────────────────────────────
if (-not (Test-Path $venvPython)) {
    Write-Error "venv not found at $venvPython`nRun:  cd data-pipeline ; python -m venv venv ; venv\Scripts\pip install -r requirements.txt"
}

# ── Load .env into current session ──────────────────────────────
if (Test-Path $envFile) {
    Write-Host "Loading $envFile ..." -ForegroundColor Cyan
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*([^#][^=]+)=(.*)$') {
            $key = $Matches[1].Trim()
            $val = $Matches[2].Trim()
            [System.Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

# ── Override AI_SERVICE_URL for local dev ───────────────────────
if (-not $env:AI_SERVICE_URL -or $env:AI_SERVICE_URL -eq "http://ai-service:8000") {
    $env:AI_SERVICE_URL = "http://localhost:8000"
}

# ── Use a LOCAL temp working directory to avoid OneDrive DLL block ──
# WinError 389 ("cloud operation unsuccessful") occurs when torch's native
# DLLs (asmjit.dll, etc.) are loaded from a process whose CWD is under
# OneDrive. Changing CWD to a local path before import resolves this.
$localWorkDir = "$env:LOCALAPPDATA\forward-fact-aiservice"
if (-not (Test-Path $localWorkDir)) {
    New-Item -ItemType Directory -Path $localWorkDir | Out-Null
}

$port   = if ($env:PORT)   { $env:PORT }   else { "8000" }
$reload = if ($env:RELOAD -eq "true") { "--reload" } else { "" }

Write-Host ""
Write-Host "════════════════════════════════════════════════════" -ForegroundColor Blue
Write-Host " Forward Fact - AI Service" -ForegroundColor Blue
Write-Host "════════════════════════════════════════════════════" -ForegroundColor Blue
Write-Host " Source dir  : $aiServiceDir" -ForegroundColor Gray
Write-Host " Working dir : $localWorkDir  (local - avoids OneDrive DLL bug)" -ForegroundColor Gray
Write-Host " Python      : $venvPython" -ForegroundColor Gray
Write-Host " Port        : $port" -ForegroundColor Gray
Write-Host " MongoDB URI : $($env:MONGODB_URI.Substring(0, [Math]::Min(45, $env:MONGODB_URI.Length)))..." -ForegroundColor Gray
Write-Host " Gemini key  : $($env:GEMINI_API_KEY.Substring(0, [Math]::Min(10, $env:GEMINI_API_KEY.Length)))..." -ForegroundColor Gray
Write-Host "════════════════════════════════════════════════════" -ForegroundColor Blue
Write-Host ""

# ── Launch uvicorn ───────────────────────────────────────────────
# Set PYTHONPATH so imports from ai-service/ work correctly
$env:PYTHONPATH = $aiServiceDir

# Change to the local working directory before starting uvicorn
Push-Location $localWorkDir
try {
    if (Test-Path $venvUvicorn) {
        & $venvUvicorn "main:app" --host "0.0.0.0" --port $port --app-dir $aiServiceDir $reload
    } else {
        & $venvPython -m uvicorn "main:app" --host "0.0.0.0" --port $port --app-dir $aiServiceDir $reload
    }
} finally {
    Pop-Location
}
