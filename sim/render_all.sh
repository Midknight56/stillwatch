#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
blender=${STILLWATCH_BLENDER:-/mnt/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}
if [[ ! -x "$blender" ]]; then
    printf 'Blender 5.2 executable not found at %s\n' "$blender" >&2
    exit 1
fi
sim/fetch_assets.sh
# A Windows style path works for clones on a Windows drive and inside the WSL file system.
script=$(wslpath -w "$PWD/sim/render.py")
exec "$blender" -b -t 4 --factory-startup --python-exit-code 1 --python "$script" -- "$@"
