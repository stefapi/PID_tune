"""Build a self-contained executable on the target operating system."""

import hashlib
import json
import os
import sys
from pathlib import Path


def fingerprint(root: Path) -> str:
    """Bind the smoke test to this source tree, including the decoder and UI."""
    files = [
        root / "uv.lock",
        root / "pyproject.toml",
        root / "scripts/desktop_entry.py",
        *sorted((root / "src/pid_tune").rglob("*.py")),
        *sorted((root / "src/pid_tune/locales").glob("*.json")),
        root / "src/pid_tune/desktop/pidtune.ico",
        *sorted((root / "src/pid_tune/desktop").glob("*.svg")),
    ]
    digest = hashlib.sha256()
    for path in files:
        data = path.read_bytes()
        if path.suffix != ".ico":
            data = data.replace(b"\r\n", b"\n")
        digest.update(
            path.relative_to(root).as_posix().encode()
            + b"\0"
            + hashlib.sha256(data).digest()
        )
    return digest.hexdigest()


if __name__ == "__main__":
    from PyInstaller.__main__ import run

    os.chdir(Path(__file__).resolve().parents[1])
    source = fingerprint(Path.cwd())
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
            "--add-data",
            f"{icon.parent.parent / 'locales'}:pid_tune/locales",
            "--add-data",
            f"{icon.with_name('drone.svg')}:pid_tune/desktop",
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
    binary = Path(os.environ.get("PIDTUNE_DIST_DIR", "dist")) / (
        "PIDTune.exe" if sys.platform == "win32" else "PIDTune"
    )
    with binary.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    binary.with_name(binary.name + ".build.json").write_text(
        json.dumps(
            {
                "source": source,
                "sha256": sha,
                "platform": sys.platform,
                "python": sys.version.split()[0],
            }
        ),
        encoding="utf-8",
    )
