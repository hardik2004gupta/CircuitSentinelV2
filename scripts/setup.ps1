$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host ""
Write-Host "  Circuit Sentinal V2  —  One-Time Setup" -ForegroundColor Cyan
Write-Host ""

# ---- Python check -------------------------------------------------------
try {
    $pyver = & python --version 2>&1
    Write-Host "Python: $pyver" -ForegroundColor Green
} catch {
    Write-Host "ERROR: Python not found. Install Python 3.10+ and add it to PATH." -ForegroundColor Red
    pause; exit 1
}

# ---- Node.js check ------------------------------------------------------
try {
    $nodever = & node --version 2>&1
    Write-Host "Node.js: $nodever" -ForegroundColor Green
} catch {
    Write-Host "ERROR: Node.js not found. Install Node.js LTS from https://nodejs.org" -ForegroundColor Red
    pause; exit 1
}

# ---- Virtual environment ------------------------------------------------
$venv = Join-Path $Root ".venv"
if (-not (Test-Path $venv)) {
    Write-Host "Creating Python virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
    Write-Host "Virtual environment created." -ForegroundColor Green
} else {
    Write-Host "Virtual environment already exists." -ForegroundColor Green
}

# ---- Python dependencies ------------------------------------------------
Write-Host "Installing Python dependencies..." -ForegroundColor Cyan
& "$venv\Scripts\pip.exe" install -r requirements.txt --quiet
Write-Host "Python dependencies installed." -ForegroundColor Green

# ---- Storage directories ------------------------------------------------
$storage = Join-Path $Root "storage"
$evidence = Join-Path $storage "evidence"
if (-not (Test-Path $storage)) { New-Item -ItemType Directory -Path $storage | Out-Null }
if (-not (Test-Path $evidence)) { New-Item -ItemType Directory -Path $evidence | Out-Null }
Write-Host "Storage directories: $storage" -ForegroundColor Green

# ---- .env file ----------------------------------------------------------
$env_file = Join-Path $Root ".env"
$env_example = Join-Path $Root ".env.example"
if (-not (Test-Path $env_file)) {
    if (Test-Path $env_example) {
        Copy-Item $env_example $env_file
        Write-Host ".env created from .env.example (edit to change settings)." -ForegroundColor Green
    }
} else {
    Write-Host ".env already exists (not overwritten)." -ForegroundColor Gray
}

# ---- Model artifacts ----------------------------------------------------
$model_pt = Join-Path $Root "models\best.pt"
$model_ov = Join-Path $Root "models\best_openvino_model"
if (-not (Test-Path $model_pt)) {
    Write-Host "WARNING: models\best.pt not found." -ForegroundColor Yellow
    Write-Host "         Copy the PCB-trained YOLOv8n checkpoint to models\best.pt" -ForegroundColor Yellow
} else {
    Write-Host "Model checkpoint: models\best.pt found." -ForegroundColor Green
}
if (-not (Test-Path $model_ov)) {
    Write-Host "OpenVINO export not found. Run the following to export:" -ForegroundColor Yellow
    Write-Host '  $env:PYTHONPATH = $PWD' -ForegroundColor Gray
    Write-Host "  .\.venv\Scripts\python.exe scripts\export_model.py --pt models\best.pt --input-size 416" -ForegroundColor Gray
} else {
    Write-Host "OpenVINO export: models\best_openvino_model\ found." -ForegroundColor Green
}

# ---- Frontend install ---------------------------------------------------
$webdir = Join-Path $Root "web"
$lockfile = Join-Path $webdir "package-lock.json"
$nodemod = Join-Path $webdir "node_modules"
if (-not (Test-Path $nodemod)) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Set-Location $webdir
    if (Test-Path $lockfile) {
        npm ci --silent
    } else {
        npm install --silent
    }
    Set-Location $Root
    Write-Host "Frontend dependencies installed." -ForegroundColor Green
} else {
    Write-Host "Frontend node_modules already installed." -ForegroundColor Green
}

# ---- Frontend build -----------------------------------------------------
$dist = Join-Path $webdir "dist\index.html"
if (-not (Test-Path $dist)) {
    Write-Host "Building production frontend..." -ForegroundColor Cyan
    Set-Location $webdir
    npm run build
    Set-Location $Root
    Write-Host "Frontend built successfully." -ForegroundColor Green
} else {
    Write-Host "Production frontend already built." -ForegroundColor Green
}

# ---- Summary ------------------------------------------------------------
Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "Run START.bat to launch Circuit Sentinal V2." -ForegroundColor Cyan
Write-Host ""
pause
