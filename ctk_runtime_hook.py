import sys
import os

"""Runtime hook for PyInstaller --onefile + CustomTkinter compatibility.

Runs BEFORE main.py when launched from the frozen exe.
Fixes the working directory so CustomTkinter can find its .json/.otf data files,
and sets Playwright browser path to a user-writable location.
"""

if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
    # --onefile mode: all bundled data lives in the temp extraction dir.
    # Switch cwd so customtkinter's theme/font loaders find their files.
    os.chdir(sys._MEIPASS)

    # Playwright browsers: install to ~/.jobtracker/browsers/ so they persist
    # across exe runs and aren't lost when the temp dir is cleaned up.
    _browser_dir = os.path.join(os.path.expanduser("~"), ".jobtracker", "browsers")
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", _browser_dir)
