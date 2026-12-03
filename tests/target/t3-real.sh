#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
export PYTHONPATH="$root/src/common:$root/src/vision"
exec "${SW_T3_REAL_PYTHON:-python3}" -Bu "$root/src/vision/tests/t3_real.py" "$@"
