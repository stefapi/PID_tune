"""Build a self-contained executable on the target operating system."""

import os
import sys
from pathlib import Path

from PyInstaller.__main__ import run

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parents[1])
    icon = Path("src/pid_tune/desktop/pidtune.ico").resolve()
    run(
        [
            "--noconfirm",
            "--clean",
            "--windowed",
            "--onefile",
            "--noupx",
            "--add-data",
            f"{icon}:pid_tune/desktop",
            *(["--icon", str(icon)] if sys.platform == "win32" else []),
            "--name",
            "PIDTune",
            "--paths",
            "src",
            "--distpath",
            os.environ.get("PIDTUNE_DIST_DIR", "dist"),
            "--specpath",
            f"build/{sys.platform}",
            "--workpath",
            f"build/{sys.platform}",
            "--exclude-module",
            "tkinter",
            "--exclude-module",
            "PySide6.QtWebEngineCore",
            "scripts/desktop_entry.py",
        ]
    )
