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
labels=clips
mode=
case "${1:-}" in
    '') ;;
    --tune)
        labels=clips/tune
        videos=${SW_TUNE_VIDEOS:-clips/out/tune}
        mode=--tune
        ;;
    *) echo 'Usage: t3-vision.sh [--tune]'; exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
remote=/tmp/t3-vision
attempted=0
diag=${SW_TUNE_DIAG:-0}
[[ "$diag" == 0 || "$diag" == 1 ]] || exit 2
scratch=$(mktemp -d)
cleanup() {
    if [[ $attempted == 1 ]]; then qvm down "$guest"; fi
    rm -f -- "$scratch/replay"
    rmdir -- "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
qcc -Vgcc_ntox86_64 -Wall -Wextra -Werror -Iinclude "$tests/replay.c" -o "$scratch/replay"
attempted=1
until result=$(qvm up "$guest" --cpus 4 --mem 4G 2>&1); do
    if [[ "$result" != *"limit reached:"*"machines are up"* ]]; then
        printf '%s\n' "$result" >&2
        exit 1
    fi
    sleep 60
done
qvm sudo "$guest" apk add --quiet python3-mediapipe-cpu
qvm ssh "$guest" mkdir -p "$remote"
qvm put "$guest" "$scratch/replay" src/common/sw_msgs.py src/vision/*.py "$tests"/*.py \
    "$tests/room.json" "$labels/index.json" "$labels"/*.labels.json "$videos"/*.avi \
    "$references/day.jpg" "$references/evening.jpg" "$remote"
QVM_TIMEOUT=900 qvm sudo "$guest" "cd $remote && SW_TUNE_DIAG=$diag python3 -Bu t3_guest.py $mode"
