#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd -- "$here/../../.." && pwd)
blender=${STILLWATCH_BLENDER:-/mnt/c/Program Files/Blender Foundation/Blender 5.2/blender.exe}
assets=/mnt/d/Projects/qnx-entries/stillwatch/sim/assets
output=$1
shift
mkdir -p "$output"
if [[ ! -x "$blender" ]]; then
    printf 'Blender executable not found: %s\n' "$blender" >&2
    exit 1
fi
if [[ ! -f "$assets/base.obj" ]]; then
    printf 'Existing simulation assets not found: %s\n' "$assets" >&2
    exit 1
fi
if [[ " $* " != *' --empty '* ]]; then
    (cd "$assets" && tr -d '\r' < "$root/sim/system-files.sha256" | sha256sum --check --quiet)
fi
export PYTHONDONTWRITEBYTECODE=1
exec "$blender" -b -t 4 --factory-startup --python-exit-code 1 \
    --python "$(wslpath -m "$here/render.py")" -- \
    --output "$(wslpath -m "$output")" --assets "$(wslpath -m "$assets")" "$@"
