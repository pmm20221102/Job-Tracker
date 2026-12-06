<#
.SYNOPSIS
    JobTracker PyInstaller 打包脚本 (Windows / PowerShell)

.DESCRIPTION
    激活 conda 环境，安装 PyInstaller（如未安装），运行打包，输出结果。

.EXAMPLE
    .\build.ps1
#>

$ErrorActionPreference = "Stop"

$EnvName = "job-tracker"
$ScriptDir = $PSScriptRoot

function Write-Info  { param([string]$msg) Write-Host "[信息] $msg" -ForegroundColor Cyan }
function Write-Ok    { param([string]$msg) Write-Host "[完成] $msg" -ForegroundColor Green }
function Write-Err   { param([string]$msg) Write-Host "[错误] $msg" -ForegroundColor Red }
function Write-Warn  { param([string]$msg) Write-Host "[警告] $msg" -ForegroundColor Yellow }

# ---- 1. Check conda ----
Write-Info "检查 conda 是否可用..."
try {
    $condaVer = & conda --version 2>&1
    Write-Ok "conda: $condaVer"
} catch {
    Write-Err "未找到 conda。请先安装 Anaconda 或 Miniconda。"
    Write-Host "  https://docs.conda.io/en/latest/miniconda.html"
    exit 1
}

# ---- 2. Activate conda env ----
Write-Info "激活 conda 环境: $EnvName ..."
try {
    # conda activate in PowerShell requires conda init; use conda run as fallback
    & conda activate $EnvName 2>$null
} catch {
    Write-Warn "conda activate 失败，尝试 conda run ..."
}

# Verify we're in the right env
$pythonVer = & python --version 2>&1
if ($pythonVer -notmatch "Python 3\.1[23]") {
    Write-Warn "当前 Python: $pythonVer (期望 3.12/3.13)"
    Write-Warn "请确保 conda 环境 '$EnvName' 已激活。"
}

# ---- 3. Install pyinstaller if missing ----
Write-Info "检查 PyInstaller..."
try {
    $pyiVer = & pyinstaller --version 2>&1
    Write-Ok "PyInstaller: $pyiVer"
} catch {
    Write-Info "PyInstaller 未安装，正在安装..."
    & pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        Write-Err "PyInstaller 安装失败。"
        exit 1
    }
    Write-Ok "PyInstaller 安装完成。"
}

# ---- 4. Verify build.spec exists ----
$specPath = Join-Path $ScriptDir "build.spec"
if (-not (Test-Path $specPath)) {
    Write-Err "找不到 build.spec: $specPath"
    exit 1
}

# ---- 5. Run PyInstaller ----
Write-Info "开始打包..."
Write-Host ""

& pyinstaller --noconfirm --clean $specPath

if ($LASTEXITCODE -ne 0) {
    Write-Err "PyInstaller 打包失败。请检查上方错误信息。"
    exit 1
}

Write-Host ""
Write-Ok "打包成功！"

# ---- 6. Show output ----
$exePath = Join-Path $ScriptDir "dist\JobTracker.exe"
if (Test-Path $exePath) {
    $size = (Get-Item $exePath).Length
    $sizeMB = [math]::Round($size / 1MB, 1)
    Write-Host ""
    Write-Host "  输出文件: $exePath"
    Write-Host "  文件大小: $sizeMB MB"
    Write-Host ""

    # Open dist folder
    $open = Read-Host "是否打开输出目录？(y/N)"
    if ($open -eq "y" -or $open -eq "Y") {
        explorer.exe (Split-Path $exePath)
    }
} else {
    Write-Warn "未找到输出文件: $exePath"
    Write-Warn "请检查 build 目录: $(Join-Path $ScriptDir 'dist')"
}
