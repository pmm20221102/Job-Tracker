param([switch]$dev)
$ErrorActionPreference = "Stop"

Write-Host "[1/5] Checking Python..." -ForegroundColor Cyan
$ver = python --version 2>&1
if ($ver -notmatch "Python 3\.([0-9]+)" -or [int]$Matches[1] -lt 11) {
    Write-Host "Need Python 3.11+" -ForegroundColor Red
    exit 1
}
Write-Host "[OK] $ver" -ForegroundColor Green

Write-Host "[2/5] Creating venv..." -ForegroundColor Cyan
if (-not (Test-Path venv)) { python -m venv venv }
. .\venv\Scripts\Activate.ps1
Write-Host "[OK] venv activated" -ForegroundColor Green

Write-Host "[3/5] Upgrading pip..." -ForegroundColor Cyan
python -m pip install --upgrade pip -q
Write-Host "[OK] Done" -ForegroundColor Green

Write-Host "[4/5] Installing dependencies..." -ForegroundColor Cyan
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "[OK] Done" -ForegroundColor Green

Write-Host "[5/5] Installing Chromium for external job boards..." -ForegroundColor Cyan
python -m playwright install chromium
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "[OK] Done" -ForegroundColor Green

Write-Host ""
Write-Host "Install complete! Run: python main.py" -ForegroundColor Green
Write-Host 'For LinkedIn, open ego lite and create a browser profile named JobTracker.'
