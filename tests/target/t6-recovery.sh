#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
source ~/qnx800/qnxsdp-env.sh >/dev/null
set -u

machine=${SW_TEST_MACHINE:-sw-t6}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
work=$(mktemp -d /tmp/stillwatch-t6.XXXXXXXX)
started=0
server=
relay=
cleanup() {
    local status=$?
    if [[ -n "$server" ]]; then
        kill "$server" 2>/dev/null || :
        wait "$server" 2>/dev/null || :
    fi
    if [[ -n "$relay" ]]; then
        kill "$relay" 2>/dev/null || :
        wait "$relay" 2>/dev/null || :
    fi
    if ((started)); then
        "$root/tools/qvm" down "$machine" >/dev/null || status=1
        if systemctl is-active --quiet "qvm-$machine"; then
            echo 'FAIL T6 test machine is still active'
            status=1
        else
            echo 'PASS T6 test machine is down'
        fi
    fi
    rm -r -- "$work"
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
exec 9>"/tmp/stillwatch-t6-$machine.lock"
flock -n 9
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'FAIL T6 requires a fresh test machine'
    exit 1
fi

build=$work/build/qnx-x86_64
make "TARGET=$build" qnx >/dev/null
files=("$build"/sw-{camera,guard,notify,local} src/common/sw_msgs.py src/vision/*.py
       src/voice/sw-voice launcher/{release.conf,start.sh} tests/target/t6-{privacy,site,matrix}.py
       tests/target/t6-install.sh src/voice/audio/*.wav)
if [[ -n ${SW_T6_WEB_REF:-} ]]; then
    git.exe archive "$SW_T6_WEB_REF" src/web | tar -x -C "$work"
    cp "$work/src/web/sw-web.py" "$build/sw-web"
    files+=("$work/src/web/"*.{py,html,js,css})
fi
if [[ -f build/qnx-x86_64/sw-web && ! -f "$build/sw-web" ]]; then
    cp build/qnx-x86_64/sw-web "$build/sw-web"
    files+=(src/web/*.py src/web/*.html src/web/*.js src/web/*.css)
fi
if [[ -f "$build/sw-web" ]]; then files+=("$build/sw-web"); fi

python3 -B - "$work" <<'PY'
from pathlib import Path
import sys
from PIL import Image

work = Path(sys.argv[1])
Image.new("RGB", (160, 120)).save(work / "t6-room.jpg")
(work / "room-local.json").write_text(
    '{"background":"/tmp/stillwatch/t6-room.jpg","zones":{}}\n', encoding="ascii")
PY
files+=("$work/t6-room.jpg" "$work/room-local.json")

python3 -B scripts/fake-camera.py --synthetic --size 160x120 \
    --bind 127.0.0.1 --port 0 >"$work/camera.log" 2>&1 &
server=$!
python3 -B tests/target/t6-relay.py >"$work/relay.log" 2>&1 &
relay=$!
for ((attempt=0; attempt<100; ++attempt)); do
    if grep -q '^port=' "$work/camera.log" && grep -q '^port=' "$work/relay.log"; then break; fi
    kill -0 "$server" "$relay"
    sleep 0.1
done
port=$(sed -n 's/^port=\([0-9]*\)$/\1/p' "$work/camera.log")
relay_port=$(sed -n 's/^port=\([0-9]*\)$/\1/p' "$work/relay.log")
[[ "$port" =~ ^[0-9]+$ && "$relay_port" =~ ^[0-9]+$ ]]

mode=${SW_T6_MODE:-stock}
case "$mode" in stock|typed) ;; *) exit 2 ;; esac
trials=${SW_T6_TRIALS:-100}
[[ "$trials" =~ ^[0-9]{1,3}$ ]] && ((trials <= 100)) || exit 2
pose=${SW_T6_POSE:-live}
case "$pose" in
    live) ;;
    fixture) echo 'T6 using a pose fixture inside the vision frame reader' ;;
    *) exit 2 ;;
esac
while true; do
    started=1
    if boot=$("$root/tools/qvm" up "$machine" --mem 2G --cpus 2 2>&1); then break; fi
    if [[ "$boot" == *'limit reached:'* ]]; then
        started=0
        echo 'Waiting for a T6 test machine slot'
        sleep 60
        continue
    fi
    if [[ "$boot" == *'already up'* ]]; then started=0; fi
    echo 'FAIL T6 could not start its disposable machine' >&2
    exit 1
done
guest_root() {
    if [[ -n ${SW_T6_IMAGE_KEY:-} ]]; then
        ssh -n -i "$SW_T6_IMAGE_KEY" -o BatchMode=yes -o StrictHostKeyChecking=no \
            -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p "$ssh_port" root@127.0.0.1 "$@"
    else
        "$root/tools/qvm" sudo "$machine" "$@"
    fi
}
ssh_port=$("$root/tools/qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\).*/\1/p')
"$root/tools/qvm" ssh "$machine" 'umask 077 && mkdir /tmp/t6'
"$root/tools/qvm" put "$machine" "${files[@]}" /tmp/t6/
guest_root "sh /tmp/t6/t6-install.sh $mode $port $relay_port $pose"
if ! guest_root 'cd /tmp/stillwatch && python3 -Bu t6-privacy.py' ||
   ! QVM_TIMEOUT=1200 guest_root "cd /tmp/stillwatch && python3 -Bu t6-matrix.py $relay_port $trials"; then
    guest_root 'head -35 /tmp/t6-monitor.log; if waitfor /dev/slm-stillwatch 5; then slmctl -n /dev/slm-stillwatch "active -v"; fi' >&2 || :
    # Keep the guest's own view of the failure: system log lines of the parts and the load at that moment.
    printf 'Active test machines at failure: %s\n' "$("$root/tools/qvm" list 2>/dev/null | grep -c ' active')" >&2
    guest_root 'tail -40 /tmp/t6-monitor.log; slog2info 2>/dev/null | grep -i -E "vision|guard|camera|frame" | tail -60; pidin -f an 2>/dev/null | grep -E "python3|sw-" | head -20' >&2 || :
    exit 1
fi
