#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
machine=${1:?usage: scripts/deploy.sh MACHINE [ROOM_FILE]}
[[ $# -le 2 && "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
room=${2:-${SW_ROOM_FILE:-room-local.json}}
if [[ $# == 2 || -n ${SW_ROOM_FILE:-} ]]; then
    test -f "$room" || { echo 'FAIL private room file is missing' >&2; exit 1; }
fi
work=$(mktemp -d)
stage=
cleanup() {
    local result=$?
    if [[ -n "$stage" ]]; then
        "$root/tools/qvm" ssh "$machine" "rm -r $stage" || result=1
    fi
    rm -r -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

files=(build/qnx-x86_64/sw-{camera,guard,notify,local,web}
       launcher/{parts.conf,release.conf,start.sh} src/common/sw_msgs.py src/vision/*.py
       src/voice/sw-voice src/voice/audio/{,recorded-}question[1-4].wav
       src/web/*.{py,html,js,css} tests/target/t0-{reports.csv,guest.sh})
if [[ -f "$room" ]]; then
    python3 -B - "$room" "$work" <<'PY'
import json
from pathlib import Path
import shutil
import sys

room, work = map(Path, sys.argv[1:])
setup = json.loads(room.read_text(encoding="utf-8"))
shutil.copyfile(room.parent / setup["background"], work / "room-reference")
setup["background"] = "/tmp/stillwatch/room-reference"
(work / "room-local.json").write_text(json.dumps(setup) + "\n", encoding="utf-8")
PY
    files+=("$work/room-local.json" "$work/room-reference")
fi

# Stage as the transfer user, then install into a fresh private directory.
remote=$("$root/tools/qvm" ssh "$machine" mktemp -d /tmp/sw-deploy.XXXXXXXX)
[[ "$remote" =~ ^/tmp/sw-deploy\.[a-zA-Z0-9]+$ ]] || exit 1
stage=$remote
"$root/tools/qvm" put "$machine" "${files[@]}" "$stage/"
"$root/tools/qvm" sudo "$machine" "set -eu
    umask 077
    mkdir /tmp/stillwatch
    trap \"rm -r /tmp/stillwatch\" EXIT
    cd /tmp/stillwatch
    cp $stage/* .
    chmod 755 sw-camera sw-guard sw-notify sw-local sw-web sw-voice start.sh
    chmod 644 sw_msgs.py web_*.py *.html *.js *.css
    mkdir -m 755 audio
    mv question[1-4].wav recorded-question[1-4].wav audio/
    chmod 644 audio/*.wav
    if test -f room-local.json; then chmod 600 room-local.json room-reference; fi
    trap - EXIT"
if [[ -f "$room" ]]; then
    echo 'Installed six parts and the private room file'
else
    echo 'Installed six parts and the T0 fixture. Live launch needs a private room file.'
fi
