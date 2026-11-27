$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# ---- Prerequisites check -----------------------------------------------
$python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Host "ERROR: Virtual environment not found at .venv\" -ForegroundColor Red
    Write-Host "Run SETUP.bat first to install dependencies." -ForegroundColor Yellow
    pause; exit 1
}

$model = Join-Path $Root "models\best_openvino_model"
if (-not (Test-Path $model)) {
    Write-Host "ERROR: OpenVINO model not found at models\best_openvino_model\" -ForegroundColor Red
    Write-Host "Ensure models\best.pt and its OpenVINO export exist." -ForegroundColor Yellow
    pause; exit 1
}

$dist = Join-Path $Root "web\dist\index.html"
if (-not (Test-Path $dist)) {
    Write-Host "INFO: Production frontend not built. Building now..." -ForegroundColor Cyan
    Set-Location (Join-Path $Root "web")
    npm run build
    if ($LASTEXITCODE -ne 0) {
        Write-Host "ERROR: Frontend build failed." -ForegroundColor Red
        pause; exit 1
    }
    Set-Location $Root
}

# ---- Port check --------------------------------------------------------
$port = 8000
$existing = $null
try {
    $existing = (Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/v1/health" -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop).StatusCode
} catch {}

if ($existing -eq 200) {
    Write-Host "INFO: Circuit Sentinal V2 is already running on port $port." -ForegroundColor Green
    Write-Host "Opening browser..." -ForegroundColor Cyan
    Start-Process "http://127.0.0.1:$port/"
    exit 0
}

# Check if another process owns the port
$portInUse = $false
try {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) { $portInUse = $true }
} catch {}

if ($portInUse) {
    Write-Host "ERROR: Port $port is in use by another process." -ForegroundColor Red
    Write-Host "Close that application and try again, or change APP_PORT in .env." -ForegroundColor Yellow
    pause; exit 1
}

# ---- Start backend ------------------------------------------------------
Write-Host ""
Write-Host "  Circuit Sentinal V2  —  Starting..." -ForegroundColor Cyan
Write-Host ""

$env:PYTHONPATH = $Root
$uvicorn = Join-Path $Root ".venv\Scripts\uvicorn.exe"

$proc = Start-Process -FilePath $uvicorn `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "$port", "--workers", "1", "--log-level", "info" `
    -NoNewWindow -PassThru

# ---- Wait for readiness -------------------------------------------------
$ready = $false
$timeout = 30
$elapsed = 0
Write-Host "Waiting for server on http://127.0.0.1:$port/ ..." -ForegroundColor Gray
while (-not $ready -and $elapsed -lt $timeout) {
    Start-Sleep -Seconds 1
    $elapsed++
    try {
        $r = Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/v1/health" -TimeoutSec 2 -UseBasicParsing -ErrorAction Stop
        if ($r.StatusCode -eq 200) { $ready = $true }
    } catch {}
}

if (-not $ready) {
    Write-Host "ERROR: Server did not become ready within $timeout seconds." -ForegroundColor Red
    $proc | Stop-Process -Force -ErrorAction SilentlyContinue
    pause; exit 1
}

Write-Host ""
Write-Host "  Ready at http://127.0.0.1:$port/" -ForegroundColor Green
Write-Host "  Swagger docs: http://127.0.0.1:$port/docs" -ForegroundColor Gray
Write-Host ""
Start-Process "http://127.0.0.1:$port/"

Write-Host "Press Ctrl+C in this window to stop the server." -ForegroundColor Gray
$proc.WaitForExit()
