#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
: "${QNX_TARGET:?Source the QNX kit before running T7}"
machine=${SW_TEST_MACHINE:-sw-t7}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
browser=${SW_TEST_CHROME:-$HOME/.cache/qnx-browser/chrome-headless-shell-linux64/chrome-headless-shell}
runner=${SW_TEST_PYTHON:-python3}
[[ -x "$browser" ]] || { echo 'Set SW_TEST_CHROME to a headless Chromium executable'; exit 2; }
"$runner" -c 'import playwright.sync_api' || { echo 'Set SW_TEST_PYTHON to Python with Playwright'; exit 2; }

exec 8>"/tmp/stillwatch-t7-${machine}.lock"
flock -n 8 || { echo 'T7 machine name is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'T7 needs a fresh test machine'
    exit 1
fi
work=$(mktemp -d /tmp/stillwatch-t7.XXXXXXXX)
started=0
tunnel=
stop_tunnel() {
    if [[ -n "$tunnel" ]]; then
        kill "$tunnel" 2>/dev/null || :
        wait "$tunnel" 2>/dev/null || :
        tunnel=
    fi
}
cleanup() {
    stop_tunnel
    if (( started )); then "$root/tools/qvm" down "$machine" >/dev/null; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
make -s TARGET="$work" "$work/sw-guard" "$work/sw-local"
ssh-keygen -q -t ed25519 -N '' -f "$work/t7_key"

while :; do
    started=1
    if boot=$("$root/tools/qvm" up "$machine" 2>&1); then break; fi
    case "$boot" in
        *'limit reached:'*|*'the Windows PC has only '*)
            started=0
            echo 'Waiting for a free test machine slot'
            sleep 60
            ;;
        *) echo 'Could not start the T7 test machine'; exit 1 ;;
    esac
done
exec 9>/tmp/qnx-browser.lock
flock 9
while :; do
    free_kb=$(powershell.exe -NoProfile -NonInteractive -Command '(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory' | tr -d '\r')
    [[ "$free_kb" =~ ^[0-9]+$ ]] || { echo 'Could not read free Windows memory'; exit 1; }
    if (( free_kb >= 8 * 1024 * 1024 )) && ! pgrep -f '[c]hrome-headless-shell' >/dev/null; then break; fi
    echo 'Waiting for 8 GB of free Windows memory and a free browser slot'
    sleep 60
done

ssh_port=$("$root/tools/qvm" info "$machine" | sed -n 's/^ssh_port=\([0-9]*\) .*$/\1/p')
# Use an authenticated tunnel to the guest's loopback listeners.
mapfile -t ports < <(python3 - <<'PY'
import socket
with socket.socket() as a, socket.socket() as b:
    for listener in (a, b):
        listener.bind(("127.0.0.1", 0))
        print(listener.getsockname()[1])
PY
)
family_port=${ports[0]}
setup_port=${ports[1]}
"$root/tools/qvm" ssh "$machine" 'mkdir -m 700 sw-t7 && mkdir -p .ssh'
"$root/tools/qvm" put "$machine" "$work/t7_key.pub" sw-t7/
"$root/tools/qvm" ssh "$machine" 'umask 077 && cat sw-t7/t7_key.pub >> .ssh/authorized_keys && rm sw-t7/t7_key.pub'
ssh -nNT -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ExitOnForwardFailure=yes \
    -i "$work/t7_key" -p "$ssh_port" \
    -L "127.0.0.1:$family_port:127.0.0.1:8080" \
    -L "127.0.0.1:$setup_port:127.0.0.1:8081" qnxuser@127.0.0.1 &
tunnel=$!

shopt -s nullglob
web_files=(src/web/*.py src/web/*.html src/web/*.css src/web/*.js)
"$root/tools/qvm" put "$machine" "$work/sw-guard" "$work/sw-local" src/common/sw_msgs.py \
    src/web/tests/t7_guest.py "${web_files[@]}" sw-t7/
"$root/tools/qvm" sudo "$machine" "umask 077 && mkdir /tmp/stillwatch && cp sw-t7/* /tmp/stillwatch/ &&
    cd /tmp/stillwatch && python3 -B t7_guest.py start"
# Wait for the SSH socket without making an HTTP request before the browser.
for attempt in {1..30}; do
    kill -0 "$tunnel"
    if ss -lnt "sport = :$family_port" | grep -q "127.0.0.1:$family_port"; then break; fi
    sleep 0.1
done
free_kb=$(powershell.exe -NoProfile -NonInteractive -Command '(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory' | tr -d '\r')
[[ "$free_kb" =~ ^[0-9]+$ ]] && (( free_kb >= 8 * 1024 * 1024 )) ||
    { echo 'T7 needs 8 GB of free Windows memory to open the browser'; exit 1; }
if ! "$runner" -B src/web/tests/t7_browser.py "$machine" "$browser" "$family_port" "$setup_port"; then
    "$root/tools/qvm" sudo "$machine" 'cd /tmp/stillwatch && if test -f web.out; then cat web.out; fi' >&2
    exit 1
fi
stop_tunnel
"$root/tools/qvm" down "$machine" >/dev/null
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'T7 test machine is still active' >&2
    exit 1
fi
started=0
echo 'PASS test machine is down'
