#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if ! command -v uv >/dev/null 2>&1; then
    echo "pid_tune nécessite uv. Voir $root/README.md" >&2
    exit 127
fi

if (( $# == 0 )); then
    set -- --gui
fi

if [[ $1 == --gui ]]; then
    shift
    exec uv run --locked --extra desktop --project "$root" -- pid-tune-gui "$@"
fi

# Garder le répertoire appelant pour les chemins des vols et du cache.
exec uv run --locked --project "$root" -- pid-tune "$@"
