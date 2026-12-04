#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

machine=${SW_TEST_MACHINE:-sw-settings}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'Test needs its own stopped machine'
    exit 1
fi

source "$HOME/qnx800/qnxsdp-env.sh" >/dev/null
mkdir -p build
work=$(mktemp -d build/t-settings.XXXXXXXX)
owned=0
cleanup() {
    local result=$?
    if (( owned )); then
        "$root/tools/qvm" down "$machine" >/dev/null || result=1
        if systemctl is-active --quiet "qvm-$machine"; then
            result=1
        else
            echo 'PASS test machine is down'
        fi
    fi
    rm -f -- "$work/sw-guard" "$work/sw-notify"
    rmdir -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

make "TARGET=$work" "$work/sw-guard" "$work/sw-notify" >/dev/null
while true; do
    owned=1
    if boot=$("$root/tools/qvm" up "$machine" --cpus 2 --mem 2G 2>&1); then break; fi
    if [[ "$boot" == *'limit reached:'* ]]; then
        owned=0
        echo 'Waiting for a test machine slot'
        sleep 60
        continue
    fi
    if [[ "$boot" == *'is already up'* ]]; then owned=0; fi
    printf '%s\n' "$boot" >&2
    exit 1
done

"$root/tools/qvm" ssh "$machine" 'umask 077 && mkdir sw-settings && mkdir sw-settings/audio'
"$root/tools/qvm" put "$machine" "$work/sw-guard" "$work/sw-notify" src/common/sw_msgs.py \
    src/web/web_setup.py src/voice/sw-voice src/notify/tests/smtp.py \
    tests/target/t-settings-guest.py tests/target/t-settings-player.sh sw-settings/
"$root/tools/qvm" put "$machine" src/voice/audio/{,recorded-}question[1-4].wav sw-settings/audio/
QVM_TIMEOUT=175 "$root/tools/qvm" sudo "$machine" 'umask 077 && cd sw-settings &&
    chmod 700 sw-guard sw-notify t-settings-player.sh &&
    python3 -Bu t-settings-guest.py'
