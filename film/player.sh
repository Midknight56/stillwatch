#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu
touch question-started
exec aplay "$@"
