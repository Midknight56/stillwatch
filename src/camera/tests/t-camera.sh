#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
qvm_tool=${QVM_TOOL:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)/tools/qvm}
cd "$(dirname "$0")/../../.."
source ~/qnx800/qnxsdp-env.sh >/dev/null

machine=stillwatch-g5-1
remote=/tmp/stillwatch
work=$(mktemp -d)
server=
guest_started=0
stop_server() {
    if [[ -n $server ]]; then
        kill "$server" 2>/dev/null || :
        wait "$server" 2>/dev/null || :
        server=
    fi
}
cleanup() {
    stop_server
    rm -r -- "$work"
    if ((guest_started)); then
        "$qvm_tool" down "$machine"
        if systemctl is-active --quiet "qvm-$machine"; then
            echo "FAIL guest cleanup"
            exit 1
        fi
        echo "Guest state after cleanup: inactive"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM
exec 9>"/tmp/stillwatch-camera-$machine.lock"
flock -n 9
if systemctl is-active --quiet "qvm-$machine"; then
    echo "FAIL test needs a fresh guest"
    exit 1
fi
if [[ -n $(ss -H -ltn 'sport = :8081') ]]; then
    echo "FAIL camera test needs port 8081"
    exit 1
fi

build=(-Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -D_QNX_SOURCE -Iinclude -Isrc/common)
qcc "${build[@]}" src/camera/camera.c -lsocket -o "$work/sw-camera"
qcc "${build[@]}" src/camera/tests/probe.c -o "$work/check-camera"
guest_started=1
"$qvm_tool" up "$machine" --cpus 2 --mem 2G >/dev/null
"$qvm_tool" ssh "$machine" "umask 077 && mkdir $remote"
"$qvm_tool" put "$machine" "$work/sw-camera" "$work/check-camera" "$remote/"

start_server() {
    python3 -B "$@" >"$work/server.log" 2>&1 &
    server=$!
    for ((i = 0; i < 100; ++i)); do
        if grep -qx 'port=8081' "$work/server.log" &&
            curl -fsS --max-time 1 http://127.0.0.1:8081/health >/dev/null 2>&1; then
            return
        fi
        if ! kill -0 "$server" 2>/dev/null; then
            break
        fi
        sleep 0.1
    done
    cat "$work/server.log"
    echo "FAIL host camera did not start"
    exit 1
}

probe() {
    QVM_TIMEOUT=85 "$qvm_tool" ssh "$machine" "$remote/check-camera $*"
}

start_server scripts/fake-camera.py --synthetic --fps 15 --port 8081
"$qvm_tool" ssh "$machine" "cd $remote || exit; ./sw-camera http://10.0.2.2:8081/stream.mjpg </dev/null >/dev/null 2>camera.log & echo \$! >camera.pid"
probe clip
probe pressure
stop_server
baseline=$(probe quiet)
echo "PASS disconnected stream left the last slot untouched"
start_server src/camera/tests/camera-faults.py
probe bounds "$baseline"
stop_server
start_server scripts/fake-camera.py --synthetic --fps 15 --port 8081
probe recovered "$baseline"

"$qvm_tool" ssh "$machine" "cd $remote || exit; kill \$(cat camera.pid) && rm frame-ready || exit; ./sw-camera --scripted </dev/null >/dev/null 2>script.log &"
QVM_TIMEOUT=10 "$qvm_tool" ssh "$machine" "cd $remote && ./check-camera scripted"
