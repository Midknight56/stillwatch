#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
cd "$(dirname "$0")/../.."
source ~/qnx800/qnxsdp-env.sh >/dev/null
set -u

machine=${SW_T9_MACHINE:-stillwatch-g21}
mode=${1:-both}
receipt_dir=${SW_T9_RECEIPTS:-}
count=100
max_machines=${QVM_MAX:-11}
[[ "$max_machines" =~ ^[1-9][0-9]*$ ]] || exit 2
if ((max_machines > 11)); then max_machines=11; fi
case "$mode" in
    both) settings=(low release) ;;
    low|release) settings=("$mode") ;;
    *) exit 2 ;;
esac
[[ "$machine" =~ ^stillwatch-g2[1-4]$ ]] || exit 2
exec 8>/tmp/stillwatch-t9.lock
flock 8

work=$(mktemp -d)
owned=0
cleanup() {
    local result=$? machines
    if ((owned)); then
        tools/qvm down "$machine" >/dev/null || result=1
    fi
    machines=$(tools/qvm list) || result=1
    if ((owned)) && awk -v machine="$machine" '$1 == machine && $2 == "active" {found=1} END {exit !found}' <<<"$machines"; then
        echo 'FAIL T9 test machine is still active'
        result=1
    fi
    printf 'T9 end: %s active test machines\n' "$(active_count <<<"$machines")"
    rm -r -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
active_count() { awk '$2 == "active" {n++} END {print n+0}'; }

make "TARGET=$work" "$work/sw-guard" "$work/sw-notify" >/dev/null
qcc -Vgcc_ntox86_64 -std=c11 -Wall -Wextra -Werror -D_QNX_SOURCE -Isrc/common \
    tests/target/t9-priority-load.c -o "$work/load"

while true; do
    machines=$(tools/qvm list)
    start=$(active_count <<<"$machines")
    if ((start > 10)); then
        echo 'Waiting for a T9 test machine slot'
        sleep 15
        continue
    fi
    printf 'T9 start: %s active test machines\n' "$start"
    owned=1
    if boot=$(QVM_MAX="$max_machines" tools/qvm up "$machine" --cpus 2 --mem 2G 2>&1); then break; fi
    if [[ "$boot" == *'limit reached:'* ]]; then
        owned=0
        sleep 15
        continue
    fi
    if [[ "$boot" == *'already up'* ]]; then owned=0; fi
    printf 'FAIL T9 could not start the test machine. %s\n' "$boot" >&2
    exit 1
done

tools/qvm ssh "$machine" 'umask 077 && mkdir /tmp/t9'
tools/qvm put "$machine" "$work"/{sw-guard,sw-notify,load} src/common/sw_msgs.py \
    src/vision/sw-vision.py tests/target/t9-priority-guest.py /tmp/t9/
for setting in "${settings[@]}"; do
    status=0
    QVM_TIMEOUT=1200 tools/qvm sudo "$machine" "set -eu
        cd /tmp/t9
        chmod 700 sw-guard sw-notify load
        mkdir $setting
        cd $setting
        ln -s ../sw-guard ../sw-notify ../load .
        PYTHONPATH=/tmp/t9 ./load run 0 10 python3 -Bu ../t9-priority-guest.py $setting $count" 2>&1 |
        awk -v receipt="$work/$setting.csv" '
            /^T9 record / {print substr($0, 11) >receipt; fflush(receipt); next}
            {print; fflush()}
        ' || status=$?
    if [[ -n "$receipt_dir" && -s "$work/$setting.csv" ]]; then
        cp -- "$work/$setting.csv" "$receipt_dir/$setting.csv"
    fi
    if ((status)); then
        printf 'FAIL T9 %s recorder exited %s\n' "$setting" "$status" >&2
        exit "$status"
    fi
done
python3 -B tests/target/t9-priority-receipt.py "$mode" "$count" "$work"
