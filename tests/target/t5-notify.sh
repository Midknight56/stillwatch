#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

machine=${SW_TEST_MACHINE:-sw-t5}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
exec 9>"/tmp/stillwatch-t5-stillwatch-g5.lock"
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
smtp_pid=
remote_pid=
cleanup() {
    local result=$?
    if (( guest_owned )); then
        "$root/tools/qvm" down "$machine" >/dev/null || result=1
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
    for pid in "$bridge_pid" "$smtp_pid" "$remote_pid"; do
        [[ -z "$pid" ]] || { kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; }
    done
    rm -f -- "$work"/{.dev.vars,Makefile,bridge-port,gateway-port,guest-ready,guard.c,smtp-port,smtp.jsonl,stop,sw-notify,sw-guard}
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
python3 -B "$suite/smtp.py" "$work" &
smtp_pid=$!
for ((i=0; i<10; i++)); do
    [[ -s "$work/bridge-port" && -s "$work/smtp-port" ]] && break
    sleep 1
done
bridge_port=$(cat "$work/bridge-port")
smtp_port=$(cat "$work/smtp-port")
[[ "$bridge_port" =~ ^[0-9]+$ && "$smtp_port" =~ ^[0-9]+$ ]]
curl --noproxy '*' --fail --silent --show-error --max-time 3 \
    "http://127.0.0.1:$bridge_port/v1/config" >/dev/null
{
    printf 'RELAY_URL=http://10.0.2.2:%s\n' "$bridge_port"
    printf 'CONTACT_EMAIL=contact@example.com\n'
    printf 'SMTP_URL=smtp://10.0.2.2:%s\n' "$smtp_port"
} >>"$work/.dev.vars"

build=(make)
# Use a lead revision for shared files while this piece is on its own branch.
if [[ -n ${SW_T5_BASE_REF:-} ]]; then
    git.exe show "$SW_T5_BASE_REF:Makefile" >"$work/Makefile"
    build+=(-f "$work/Makefile")
fi
"${build[@]}" "TARGET=$work" "$work/sw-notify" >/dev/null
if [[ -n ${SW_T5_BASE_REF:-} ]]; then
    git.exe show "$SW_T5_BASE_REF:src/guard/qnx/guard.c" >"$work/guard.c"
    qcc -Vgcc_ntox86_64 -Iinclude -Isrc/common -Isrc/guard/core \
        -std=c11 -Wall -Wextra -Werror -D_QNX_SOURCE \
        "$work/guard.c" src/guard/core/states.c -o "$work/sw-guard"
else
    "${build[@]}" "TARGET=$work" "$work/sw-guard" >/dev/null
fi
while true; do
    guest_owned=1
    if result=$("$root/tools/qvm" up "$machine" --cpus 2 --mem 2G 2>&1); then
        break
    fi
    if [[ "$result" == *'limit reached:'* ]]; then
        guest_owned=0
        echo 'T5 is waiting for a test machine slot'
        sleep 60
        continue
    fi
    if [[ "$result" == *'is already up'* ]]; then guest_owned=0; fi
    echo "T5 could not start its test machine: $result" >&2
    exit 1
done

"$root/tools/qvm" ssh "$machine" 'umask 077 && mkdir sw-t5'
"$root/tools/qvm" put "$machine" "$work/sw-notify" "$work/sw-guard" "$work/.dev.vars" \
    "$suite/guest.py" src/common/sw_msgs.py sw-t5/
QVM_TIMEOUT=155 "$root/tools/qvm" sudo "$machine" 'cd sw-t5 && chmod 700 sw-notify sw-guard &&
    umask 077 && mkdir -p /etc/stillwatch &&
    mv .dev.vars /etc/stillwatch/contacts.conf &&
    chmod 600 /etc/stillwatch/contacts.conf &&
    python3 -u -B guest.py' &
remote_pid=$!
for ((i=0; i<40; i++)); do
    if "$root/tools/qvm" ssh "$machine" 'test -f sw-t5/guest-ready'; then break; fi
    kill -0 "$remote_pid" 2>/dev/null || { wait "$remote_pid"; exit 1; }
    sleep 1
done
"$root/tools/qvm" ssh "$machine" 'test -f sw-t5/guest-ready'
touch "$work/guest-ready"
phone_result=0
wait "$relay_pid" || phone_result=$?
relay_pid=
"$root/tools/qvm" ssh "$machine" 'touch sw-t5/check-done'
wait "$remote_pid"
remote_pid=
exit "$phone_result"
