#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/.."
machine=${1:?usage: scripts/deploy.sh MACHINE}
# Stage as the transfer user, then install into a fresh private directory.
stage=$(qvm ssh "$machine" mktemp -d /tmp/sw-deploy.XXXXXXXX)
[[ "$stage" =~ ^/tmp/sw-deploy\.[a-zA-Z0-9]+$ ]] || exit 1
files=(build/qnx-x86_64/sw-{camera,guard,notify,local} src/common/sw_msgs.py
       src/vision/sw-vision.py launcher/parts.conf tests/target/t0-reports.csv tests/target/t0-guest.sh)
qvm put "$machine" "${files[@]}" "$stage/"
qvm sudo "$machine" "umask 077 && mkdir /tmp/stillwatch && cp $stage/* /tmp/stillwatch/ && chmod 700 /tmp/stillwatch/sw-camera /tmp/stillwatch/sw-guard /tmp/stillwatch/sw-notify /tmp/stillwatch/sw-local"
qvm ssh "$machine" "rm -f $stage/* && rmdir $stage"
echo 'Installed four parts and the T0 fixture'
