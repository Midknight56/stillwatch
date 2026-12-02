#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/../.."
test -n "${QNX_TARGET:-}" || { echo 'Source the kit environment first'; exit 2; }

guest=${SW_TEST_MACHINE:-l2-sol-d-1}
[[ "$guest" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
exec 9>"/tmp/stillwatch-t3-$guest.lock"
flock -n 9 || { echo 'T3 guest is in use'; exit 2; }
if systemctl is-active --quiet "qvm-$guest"; then
    echo 'T3 needs a fresh guest'; exit 2
fi

tests=src/vision/tests
videos=${SW_T3_VIDEOS:-$(realpath ../../stillwatch)/clips/out}
references=${SW_T3_REFERENCES:-/tmp/l2-sol-d-c5b/empty}
remote=/tmp/t3-vision
scratch=$(mktemp -d)
attempted=0
diag=${SW_T3_DIAG:-0}
[[ "$diag" == 0 || "$diag" == 1 ]] || exit 2
cleanup() {
    if [[ $attempted == 1 ]]; then qvm down "$guest"; fi
    rm -f -- "$scratch/replay"
    rmdir -- "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror -Iinclude "$tests/replay.c" -o "$scratch/replay"
attempted=1
qvm up "$guest" --cpus 4 --mem 4G > /dev/null
qvm sudo "$guest" apk add --quiet python3-mediapipe-cpu
qvm ssh "$guest" mkdir -p "$remote"
qvm put "$guest" "$scratch/replay" src/common/sw_msgs.py src/vision/*.py "$tests"/*.py \
    "$tests/room.json" clips/index.json clips/*.labels.json "$videos"/*.avi \
    "$references/day.jpg" "$references/evening.jpg" "$remote"
QVM_TIMEOUT=300 qvm sudo "$guest" "cd $remote && SW_T3_DIAG=$diag python3 -Bu t3_guest.py"
