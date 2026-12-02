#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eo pipefail
cd "$(dirname "$0")/../.."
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
machine=${SW_TEST_MACHINE:-l2-sol-e-1}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,28}$ ]] || exit 2

# Four fresh guests keep the shipped five second wait for every incident.
scripts/build.sh >/dev/null
for shard in 1 2 3 4; do
    SW_TEST_MACHINE="$machine-$shard" bash tests/target/t8-run.sh "$work/$shard.csv" "$shard" &
    workers[$!]=$!
done
for worker in "${workers[@]}"; do
    wait "$worker"
    unset 'workers[worker]'
done
head -1 "$work/1.csv" >"$receipt"
for shard in 1 2 3 4; do tail -n +2 "$work/$shard.csv" >>"$receipt"; done

python3 -B tests/target/t8-receipt.py "$receipt"
if [[ -n ${SW_T8_RECEIPT:-} ]]; then
    cp -- "$receipt" "$SW_T8_RECEIPT"
fi
