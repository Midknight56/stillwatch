#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
machine=$1
take=$2
qvm=$root/tools/qvm

source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
set -u
mkdir -p -- "$(dirname -- "$take")"
mkdir -- "$take"
work=$(mktemp -d)
owned=0
cleanup() {
    local result=$?
    if (( owned )); then
        "$qvm" down "$machine" >"$take/down.log" 2>&1 || result=1
        if "$qvm" list | awk -v name="$machine" '$1 == name && $2 == "active" {active=1} END {exit !active}'; then
            printf '%s\n' 'The recording machine is still active.' >&2
            result=1
        fi
    fi
    rm -rf -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

exec 8>"${TMPDIR:-/tmp}/stillwatch-film-$machine.lock"
flock -n 8 || { echo 'A recording already owns this machine name.' >&2; exit 1; }
if "$qvm" list | awk -v name="$machine" '$1 == name && $2 == "active" {active=1} END {exit !active}'; then
    echo 'Choose a machine name that is free.' >&2
    exit 1
fi
if ! make TARGET="$work/parts" qnx >"$take/build.log" 2>&1; then
    echo 'See build.log in the take folder.' >&2
    exit 1
fi
owned=1
if ! "$qvm" up "$machine" >"$take/boot.log" 2>&1; then
    if grep -q 'is already up' "$take/boot.log"; then owned=0; fi
    echo 'See boot.log in the take folder.' >&2
    exit 1
fi

cp film/guest.sh "$work/demo.sh"
"$qvm" ssh "$machine" 'umask 077 && mkdir /tmp/stillwatch-film'
"$qvm" put "$machine" "$work"/parts/sw-{camera,guard,local,notify} "$work/demo.sh" \
    src/common/sw_msgs.py src/vision/sw-vision.py tests/target/{t0-reports.csv,t6-relay.py} /tmp/stillwatch-film/
"$qvm" ssh "$machine" 'chmod 700 /tmp/stillwatch-film/sw-camera /tmp/stillwatch-film/sw-guard /tmp/stillwatch-film/sw-local /tmp/stillwatch-film/sw-notify'
port=$("$qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\).*/\1/p')
[[ "$port" =~ ^[0-9]+$ ]]
cp evidence/film/captions.srt "$take/captions.srt"
python3 -B film/session.py "$port" "$take"
python3 -B - "$take" <<'PY'
from pathlib import Path
import sys

sys.path.insert(0, str(Path("film").resolve()))
from timeline import load

take = Path(sys.argv[1])
load(take / "terminal.json", take / "captions.srt")
PY
printf 'Saved the live take to %s\n' "$take"
