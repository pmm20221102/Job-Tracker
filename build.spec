# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for JobTracker - 求职追踪桌面应用

Build mode: --onefile --windowed
CustomTkinter compatibility: handled via ctk_runtime_hook.py

Usage:
    pyinstaller build.spec

To set an app icon, place an .ico file in the project root and uncomment
the icon= line in the EXE section below.
"""

import sys
import os

block_cipher = None

# ---------------------------------------------------------------------------
# Build-time helpers
# ---------------------------------------------------------------------------

# Locate customtkinter data (themes, fonts) at build time.
# This MUST run inside the conda env that has customtkinter installed.
import customtkinter
_ctk_dir = os.path.dirname(customtkinter.__file__)

# ---------------------------------------------------------------------------
# Data files to bundle
# ---------------------------------------------------------------------------
datas = [
    # CustomTkinter themes (.json) and fonts (.otf)
    (_ctk_dir, "customtkinter"),
    # data/ is created at runtime by database.py under ~/job-tracker/data/
    # No need to bundle the SQLite database.
]

# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
# Modules imported at runtime inside functions or needed by CTk/Playwright
# but not visible to PyInstaller's static analysis.
hiddenimports = [
    # CustomTkinter runtime dependencies
    "darkdetect",
    "pkg_resources",
    "distutils",
    # Project modules (explicit to avoid auto-detect misses)
    "models",
    "database",
    "scraper",
    "ui.app",
    "ui.sidebar",
    "ui.job_list",
    "ui.job_form",
    "ui.cover_letter",
    "ui.job_description",
    # Playwright's own PyInstaller hook bundles its driver.
    "playwright.sync_api",
    # sqlite3 is stdlib but sometimes missed
    "sqlite3",
]

# ---------------------------------------------------------------------------
# Exclusions — reduce bundled size
# ---------------------------------------------------------------------------
excludes = [
    # Heavy scientific / ML libs that are never used
    "numpy", "pandas", "scipy", "matplotlib",
    "torch", "tensorflow", "keras",
    # Image processing not used directly (Pillow is required by CTkMessagebox,
    # so PIL/pillow must NOT be excluded here).
    "cv2", "opencv",
    # Dev / interactive tools
    "IPython", "ipykernel", "jupyter", "notebook", "nbconvert",
    "pytest", "unittest", "doctest",
    # Other large unused packages
    "setuptools", "pip", "wheel",
    "lxml", "bs4",  # if not used by scraper
    "docutils", "markupsafe", "jinja2",
]

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
a = Analysis(
    ["main.py"],
    pathex=[os.path.abspath(".")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["ctk_runtime_hook.py"],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# ---------------------------------------------------------------------------
# Windows version info (shown in exe Properties -> Details)
# ---------------------------------------------------------------------------
version_info = None
# To enable, create a version_info dict and pass it to EXE():
#
# version_info = {
#     "CompanyName": "JobTracker",
#     "FileDescription": "JobTracker - 求职追踪桌面应用",
#     "FileVersion": "1.0.0",
#     "InternalName": "JobTracker",
#     "OriginalFilename": "JobTracker.exe",
#     "ProductName": "JobTracker",
#     "ProductVersion": "1.0.0",
# }

# ---------------------------------------------------------------------------
# EXE — single-file mode (--onefile)
# ---------------------------------------------------------------------------
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="JobTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,              # compress with UPX if available (optional)
    upx_exclude=[],
    runtime_tmpdir=None,   # let OS pick temp extraction dir
    console=False,         # --windowed: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon="app.ico",      # Uncomment and provide .ico to set app icon
)

# ---------------------------------------------------------------------------
# Notes:
#
# 1. CustomTkinter --onefile:
#    CTk's theme/font loaders rely on relative paths. The runtime hook
#    (ctk_runtime_hook.py) does os.chdir(sys._MEIPASS) to fix this.
#    If themes still don't load, switch to --onedir mode (more reliable).
#
# 2. Browser applications:
#    LinkedIn uses a separate ego lite installation. Other job boards use
#    Playwright's local Chromium, installed with python -m playwright install chromium.
#
# 3. Database:
#    SQLite database lives at ~/job-tracker/data/jobtracker.db
#    Created at runtime by database.py — no bundling needed.
#
# 4. Icon:
#    Place a 256x256 .ico file as app.ico in the project root,
#    then uncomment the icon= line above.
# ---------------------------------------------------------------------------
