#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
source ~/qnx800/qnxsdp-env.sh >/dev/null
set -u

receipt=${1:?receipt path required}
shard=${2:?guest number required}
machine=${SW_TEST_MACHINE:-stillwatch-g5-1}
videos=${SW_T3_VIDEOS:-$PWD/clips/out}
references=${SW_T3_REFERENCES:-$PWD/clips/out/empty}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
exec 9>"/tmp/stillwatch-t8-$machine.lock"
flock -n 9 || { echo 'FAIL T8 guest name is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'FAIL T8 requires a fresh guest'
    exit 1
fi

work=$(mktemp -d)
server=
remote_pid=
started=0
cleanup() {
    local result=$?
    if (( started )); then
        "$root/tools/qvm" down "$machine" >/dev/null || result=1
        if systemctl is-active --quiet "qvm-$machine"; then result=1; fi
    fi
    if [[ -n "$remote_pid" ]]; then wait "$remote_pid" || :; fi
    if [[ -n "$server" ]]; then
        kill "$server" 2>/dev/null || :
        wait "$server" 2>/dev/null || :
    fi
    rm -r -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

PYTHONPATH=src/common:src/vision/tests python3 -B - "$work" "$videos" "$references" <<'PY'
import json
from pathlib import Path
import sys

from t3_guest import frames

work, videos, references = map(Path, sys.argv[1:])
for index, jpeg in enumerate(frames(videos / "stand_day.avi")):
    (work / f"{index}.jpg").write_bytes(jpeg)
room = json.loads(Path("src/vision/tests/room.json").read_text())
room["background"] = str((references / "day.jpg").resolve(strict=True))
room["stillwatch_web"] = {"waits": {"pose": 600, "answer": 5, "family": 60}}
(work / "room.json").write_text(json.dumps(room))
PY
python3 -B scripts/fake-camera.py --frames "$work" --fps 15 \
    --bind 127.0.0.1 --port 0 >"$work/camera.log" 2>&1 &
server=$!
for ((attempt=0; attempt<100; ++attempt)); do
    if grep -q '^port=' "$work/camera.log"; then break; fi
    kill -0 "$server"
    sleep 0.1
done
port=$(sed -n 's/^port=\([0-9]*\)$/\1/p' "$work/camera.log")
[[ "$port" =~ ^[0-9]+$ ]]

while true; do
    started=1
    if boot=$("$root/tools/qvm" up "$machine" --cpus 4 --mem 4G 2>&1); then break; fi
    if [[ "$boot" == *'limit reached:'* ]]; then
        started=0
        echo 'Waiting for a T8 test machine slot'
        sleep 60
        continue
    fi
    if [[ "$boot" == *'already up'* ]]; then started=0; fi
    echo 'FAIL T8 could not start its disposable guest'
    exit 1
done
"$root/tools/qvm" sudo "$machine" apk add --quiet python3-mediapipe-cpu
if ! QVM_TIMEOUT=8 "$root/tools/qvm" sudo "$machine" "curl -fsS --max-time 5 http://10.0.2.2:$port/health" >/dev/null; then
    echo 'FAIL T8 cannot reach its local rendered feed'
    exit 1
fi
scripts/deploy.sh "$machine" "$work/room.json"

cp tests/target/t8-receipt.py "$work/t8_receipt.py"
cp tests/target/t8-site.py "$work/sitecustomize.py"
"$root/tools/qvm" ssh "$machine" 'umask 077 && mkdir /tmp/t8'
"$root/tools/qvm" put "$machine" tests/target/t8-record.py tests/target/t8-player.sh \
    "$work/t8_receipt.py" "$work/sitecustomize.py" src/common/sw_msgs.py /tmp/t8/
"$root/tools/qvm" sudo "$machine" 'set -eu
    umask 077
    cd /tmp/stillwatch
    cp /tmp/t8/t8-player.sh .
    chmod 755 t8-player.sh
    mkdir -m 755 t8-hooks
    cp /tmp/t8/sitecustomize.py t8-hooks/
    chmod 644 t8-hooks/sitecustomize.py'
"$root/tools/qvm" sudo "$machine" "PYTHONPATH=/tmp/stillwatch/t8-hooks SW_VOICE_PLAYER=/tmp/stillwatch/t8-player.sh \
    sh /tmp/stillwatch/start.sh stock \
    http://10.0.2.2:$port/stream.mjpg </dev/null >/tmp/t8-monitor.log 2>&1 &"
"$root/tools/qvm" sudo "$machine" 'waitfor /dev/slm-stillwatch 15 && waitfor /dev/stillwatch 15'

QVM_TIMEOUT=3000 "$root/tools/qvm" sudo "$machine" "cd /tmp/t8 && python3 -Bu t8-record.py t8.csv $shard" 2>&1 |
    awk -v receipt="$receipt" -v shard="$shard" '
        /^T8 record / {print substr($0, 11) >receipt; fflush(receipt); next}
        /^FAIL T8 / {printf "T8 guest %s recorder failed. %s\n", shard, substr($0, 9); fflush(); next}
        {print; fflush()}
    ' &
remote_pid=$!
result=0
wait "$remote_pid" || result=$?
remote_pid=
if (( result )); then
    printf 'T8 guest %s recorder exited %s\n' "$shard" "$result" >&2
    QVM_TIMEOUT=8 "$root/tools/qvm" sudo "$machine" 'tail -20 /tmp/t8-monitor.log' >&2 || :
    QVM_TIMEOUT=8 "$root/tools/qvm" sudo "$machine" 'tail -10 /tmp/stillwatch/run/guard/guard.log' >&2 || :
    exit "$result"
fi
test -s "$receipt"
