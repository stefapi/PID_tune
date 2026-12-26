@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul || (
    echo Installer uv avant la compilation. Voir README.md.
    exit /b 1
)
uv run --locked --extra desktop --group bundle python scripts/build_desktop.py
if errorlevel 1 exit /b 1
uv run --locked --extra desktop --group bundle python scripts/check_desktop.py
if errorlevel 1 exit /b 1
echo Executable disponible dans dist\PIDTune.exe
