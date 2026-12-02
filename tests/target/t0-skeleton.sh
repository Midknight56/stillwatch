#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
machine=${SW_TEST_MACHINE:-sw-t0}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
# Serialize this test name. Leave a machine started by another run alone.
exec 9>"/tmp/stillwatch-t0-${machine}.lock"
flock -n 9 || { echo 'T0 machine is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo "T0 needs a fresh machine: $machine is already active"; exit 1
fi
trap '"$root/tools/qvm" down "$machine"' EXIT
trap 'exit 130' INT TERM
if ! "$root/tools/qvm" up "$machine" --cpus 2 --mem 2G > /dev/null; then exit 1; fi
scripts/deploy.sh "$machine"
QVM_TIMEOUT=85 "$root/tools/qvm" sudo "$machine" sh /tmp/stillwatch/t0-guest.sh
