#!/usr/bin/env bash
# Build the Windows x64 desktop application on Linux with a private Wine prefix.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd -- "$root"

if [[ $(uname -sm) != "Linux x86_64" ]]; then
    echo "Ce script nécessite Linux x86-64." >&2
    exit 1
fi

wine_bin=wine64
if ! command -v wine64 >/dev/null 2>&1; then
    wine_bin=wine
fi
for tool in uv "$wine_bin" wineserver Xvfb xvfb-run xauth flock; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Commande manquante : $tool. Voir README.md pour les prérequis." >&2
        exit 1
    fi
done

work="$root/build/wine"
mkdir -p "$work" dist
exec 9>"$work/build.lock"
flock -n 9 || { echo "Une compilation Windows est déjà en cours." >&2; exit 1; }

# Keep this runtime separate from uv's normal Python installations and .venv.
version=3.14.8
runtime="cpython-$version-windows-x86_64-none"
python="$work/python/$runtime/python.exe"
site="$work/python/$runtime/Lib/site-packages"
echo "[1/4] Préparation de CPython $version pour Windows x64"
uv python install --no-bin --install-dir "$work/python" "$runtime"
if [[ ! -f $python ]]; then
    echo "Interpréteur Windows introuvable dans $work/python." >&2
    exit 1
fi

echo "[2/4] Synchronisation des dépendances Windows depuis uv.lock"
uv export --locked --extra desktop --group bundle --no-dev --no-emit-project \
    --format requirements-txt --output-file "$work/requirements.txt" >/dev/null
# Keep pip outside the sync target. PyInstaller needs Qt in site-packages.
if [[ -d "$site/pip" && ! -e "$site.original" ]]; then
    mv -- "$site" "$site.original"
fi
uv pip sync --target "$site" \
    --python-platform x86_64-pc-windows-msvc --python-version "$version" \
    --only-binary :all: --require-hashes --link-mode copy "$work/requirements.txt"

export WINEPREFIX="$work/prefix"
export WINEDLLOVERRIDES='mscoree,mshtml='
export WINEDEBUG="${WINEDEBUG:--all}"
export LIBGL_ALWAYS_SOFTWARE=1
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV QT_PLUGIN_PATH QT_QPA_PLATFORM
# Both Windows scripts resolve this path relative to the project root.
export PIDTUNE_DIST_DIR=build/wine/candidate
# Keep the same display for Wine's background processes until they shut down.
xvfb-run -a bash -seu -- "$wine_bin" "$python" 9>&- <<'BUILD'
echo "[3/4] Compilation avec PyInstaller sous Wine"
"$1" "$2" -I scripts/build_desktop.py
echo "[4/4] Vérification de l’exécutable sur un extrait Blackbox"
"$1" "$2" -I scripts/check_desktop.py
wineserver -w
BUILD

mv -f -- "$PIDTUNE_DIST_DIR/PIDTune.exe" dist/PIDTune.exe
mv -f -- "$PIDTUNE_DIST_DIR/PIDTune.exe.build.json" dist/PIDTune.exe.build.json
echo "Exécutable vérifié dans $root/dist/PIDTune.exe"
