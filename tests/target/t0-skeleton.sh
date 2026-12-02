#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/../.."
machine=${SW_TEST_MACHINE:-helper-lane2-1}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
# Serialize this test name. Leave a machine started by another run alone.
exec 9>"/tmp/stillwatch-t0-${machine}.lock"
flock -n 9 || { echo 'T0 machine is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo "T0 needs a fresh machine: $machine is already active"; exit 1
fi
trap 'qvm down "$machine"' EXIT
trap 'exit 130' INT TERM
if ! qvm up "$machine" --cpus 2 --mem 2G > /dev/null; then exit 1; fi
scripts/deploy.sh "$machine"
QVM_TIMEOUT=85 qvm sudo "$machine" sh /tmp/stillwatch/t0-guest.sh
