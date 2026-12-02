#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/../.."

machine=${SW_TEST_MACHINE:-l2-sol-e-1}
[[ "$machine" =~ ^l2-sol-e-[0-9]+$ ]] || exit 2
exec 9>"/tmp/stillwatch-t5-${machine}.lock"
flock -n 9 || { echo 'T5 machine is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'T5 needs a fresh test machine'
    exit 1
fi

source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
suite=$PWD/src/notify/tests
stage=$suite/out
mkdir -p "$stage"
work=$(mktemp -d "$stage/run.XXXXXXXX")
guest_owned=0
relay_pid=
bridge_pid=
cleanup() {
    local result=$?
    if (( guest_owned )); then
        qvm down "$machine"
        if systemctl is-active --quiet "qvm-$machine"; then
            echo 'FAIL T5 test machine is still active' >&2
            result=1
        else
            echo 'PASS T5 test machine is down'
        fi
    fi
    if [[ -n "$relay_pid" ]]; then
        touch "$work/stop"
        wait "$relay_pid" || :
    fi
    if [[ -n "$bridge_pid" ]]; then
        kill "$bridge_pid" 2>/dev/null || :
        wait "$bridge_pid" 2>/dev/null || :
    fi
    rm -f -- "$work"/{.dev.vars,bridge-port,gateway-port,guest-ready,stop,sw-notify,sw-guard}
    rmdir -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Stage the local relay under the test directory so its generated files stay there.
git.exe archive HEAD relay | tar -x -C "$stage"
cp "$suite/relay.mjs" "$stage/relay/worker/test/t5.mjs"
# Run the Windows package manager from the staged relay directory.
(
    cd "$stage/relay/worker"
    if [[ ! -f node_modules/wrangler/bin/wrangler.js ]]; then
        cmd.exe /d /c npm ci --no-audit --no-fund
    fi
)
(
    cd "$stage/relay/worker"
    node.exe test/t5.mjs "$(wslpath -w "$work")"
) &
relay_pid=$!
for ((i=0; i<90; i++)); do
    [[ -s "$work/gateway-port" ]] && break
    kill -0 "$relay_pid" 2>/dev/null || { wait "$relay_pid"; exit 1; }
    sleep 1
done
gateway_port=$(cat "$work/gateway-port")
[[ "$gateway_port" =~ ^[0-9]+$ ]]
python3 -B "$suite/bridge.py" "$gateway_port" "$work/bridge-port" &
bridge_pid=$!
for ((i=0; i<10; i++)); do
    [[ -s "$work/bridge-port" ]] && break
    sleep 1
done
bridge_port=$(cat "$work/bridge-port")
[[ "$bridge_port" =~ ^[0-9]+$ ]]
curl --noproxy '*' --fail --silent --show-error --max-time 3 \
    "http://127.0.0.1:$bridge_port/v1/config" >/dev/null
printf 'SW_RELAY_URL=http://10.0.2.2:%s\n' "$bridge_port" >>"$work/.dev.vars"

make "TARGET=$work" "$work/sw-notify" "$work/sw-guard" >/dev/null
while true; do
    guest_owned=1
    if result=$(qvm up "$machine" --cpus 2 --mem 2G 2>&1); then
        break
    fi
    if [[ "$result" == *'limit reached:'* ]]; then
        guest_owned=0
        echo 'T5 is waiting for a test machine slot'
        sleep 60
        continue
    fi
    if [[ "$result" == *'is already up'* ]]; then guest_owned=0; fi
    echo 'T5 could not start its test machine' >&2
    exit 1
done

qvm ssh "$machine" 'umask 077 && mkdir sw-t5'
qvm put "$machine" "$work/sw-notify" "$work/sw-guard" "$work/.dev.vars" \
    "$suite/guest.py" src/common/sw_msgs.py sw-t5/
qvm sudo "$machine" 'cd sw-t5 && chmod 700 sw-notify sw-guard && python3 -B guest.py' &
guest_check=$!
for ((i=0; i<40; i++)); do
    if qvm ssh "$machine" 'test -f sw-t5/guest-ready'; then break; fi
    kill -0 "$guest_check" 2>/dev/null || { wait "$guest_check"; exit 1; }
    sleep 1
done
qvm ssh "$machine" 'test -f sw-t5/guest-ready'
touch "$work/guest-ready"
phone_result=0
wait "$relay_pid" || phone_result=$?
relay_pid=
qvm ssh "$machine" 'touch sw-t5/check-done'
wait "$guest_check"
exit "$phone_result"
