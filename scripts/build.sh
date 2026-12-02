#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
cd "$(dirname "$0")/.."
[ -n "${QNX_TARGET:-}" ] || { echo "run: source ~/qnx800/qnxsdp-env.sh"; exit 1; }
exec make all
