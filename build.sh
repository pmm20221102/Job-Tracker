#!/usr/bin/env bash
#
# JobTracker PyInstaller 打包脚本 (Linux / WSL)
#
# Usage:
#   chmod +x build.sh
#   ./build.sh
#

set -euo pipefail

ENV_NAME="job-tracker"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

info()  { echo -e "\033[0;36m[信息]\033[0m $*"; }
ok()    { echo -e "\033[0;32m[完成]\033[0m $*"; }
warn()  { echo -e "\033[0;33m[警告]\033[0m $*"; }
err()   { echo -e "\033[0;31m[错误]\033[0m $*" >&2; }

# ---- 1. Check conda ----
info "检查 conda..."
if ! command -v conda &>/dev/null; then
    err "未找到 conda。请先安装 Miniconda。"
    exit 1
fi
ok "conda: $(conda --version)"

# ---- 2. Activate conda env ----
info "激活 conda 环境: $ENV_NAME ..."
eval "$(conda shell.bash hook 2>/dev/null)"
conda activate "$ENV_NAME"

pythonVer=$(python --version 2>&1)
info "Python: $pythonVer"

# ---- 3. Install pyinstaller if missing ----
info "检查 PyInstaller..."
if ! command -v pyinstaller &>/dev/null; then
    info "PyInstaller 未安装，正在安装..."
    pip install pyinstaller
    ok "PyInstaller 安装完成。"
else
    ok "PyInstaller: $(pyinstaller --version)"
fi

# ---- 4. Verify build.spec ----
specPath="$SCRIPT_DIR/build.spec"
if [[ ! -f "$specPath" ]]; then
    err "找不到 build.spec: $specPath"
    exit 1
fi

# ---- 5. Run PyInstaller ----
info "开始打包..."
echo ""
pyinstaller --noconfirm --clean "$specPath"

echo ""
ok "打包成功！"

# ---- 6. Show output ----
exePath="$SCRIPT_DIR/dist/JobTracker"
if [[ -f "$exePath" ]]; then
    size=$(stat -c%s "$exePath" 2>/dev/null || stat -f%z "$exePath")
    sizeMB=$(echo "scale=1; $size / 1048576" | bc)
    echo ""
    echo "  输出文件: $exePath"
    echo "  文件大小: ${sizeMB} MB"
    echo ""
else
    warn "未找到输出文件: $exePath"
    warn "请检查 dist/ 目录"
fi
