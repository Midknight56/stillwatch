#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
export PYTHONPATH="${SW_T3_VISION_FIRST:+$SW_T3_VISION_FIRST:}$root/src/common:$root/src/vision:$root/src/vision/tests"
exec "${SW_T3_REAL_PYTHON:-python3}" -Bu "$root/src/vision/tests/t3_stock.py" "$@"
