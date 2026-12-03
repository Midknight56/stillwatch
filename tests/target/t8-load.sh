#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
source ~/qnx800/qnxsdp-env.sh >/dev/null
set -u

work=$(mktemp -d)
workers=()
cleanup() {
    local result=$?
    for worker in "${workers[@]}"; do kill "$worker" 2>/dev/null || :; done
    for worker in "${workers[@]}"; do wait "$worker" || :; done
    rm -r -- "$work"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
receipt=$work/t8.csv
machine=${SW_TEST_MACHINE:-stillwatch-g5-1}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,28}$ ]] || exit 2
active_guests() { "$root/tools/qvm" list | awk '$2 == "active" {n++} END {print n+0}'; }
start=$(active_guests)
printf 'T8 start: %s active test machines\n' "$start"
python3 -B tests/target/t8-receipt.py --limits "$start"
PYTHONPATH=src/common python3 -B tests/target/t8-hook-test.py
python3 -B tests/target/t8-receipt-test.py

# Four fresh guests keep the shipped five second wait for every incident.
scripts/build.sh >/dev/null
for shard in 1 2 3 4; do
    SW_TEST_MACHINE="$machine-$shard" bash tests/target/t8-run.sh "$work/$shard.csv" "$shard" &
    workers[$!]=$!
done
result=0
for worker in "${workers[@]}"; do
    wait "$worker" || result=1
    unset 'workers[worker]'
done
end=$(active_guests)
printf 'T8 end: %s active test machines\n' "$end"
for shard in 1 2 3 4; do
    [[ -r "$work/$shard.csv" ]] || continue
    if [[ ! -f "$receipt" ]]; then head -1 "$work/$shard.csv" >"$receipt"; fi
    tail -n +2 "$work/$shard.csv" >>"$receipt"
done

if [[ -n ${SW_T8_RECEIPT:-} && -f "$receipt" ]]; then
    cp -- "$receipt" "$SW_T8_RECEIPT"
fi
python3 -B tests/target/t8-receipt.py "$receipt" "$start" "$end" || result=1
exit "$result"
