#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu

if [ "$(id -u)" != 0 ]; then
    printf '%s\n' qnxuser | sudo -S -p '' sh "$0"
    exit $?
fi
cd /tmp/stillwatch-film
umask 077
if [ "${1:-}" = web ]; then
    /usr/bin/python3 -Bu sw-web.py </dev/null >web.out 2>&1 &
    exit
fi
exec /usr/bin/python3 -Bu guest.py
