#!/bin/sh
set -eu

probe=$1
if [ "${2:-}" = typed ]; then
    set -- -T network_control
else
    set --
fi
if ! on "$@" -u qnxuser "$probe"; then
    echo 'FAIL: the control could not connect'
    exit 1
fi

status=0
on -T vision -u qnxuser "$probe" || status=$?
if [ "$status" -ne 10 ]; then
    printf 'FAIL: expected a typed probe with permission denied, got exit %s\n' "$status"
    exit 1
fi
echo 'PASS: vision received permission denied'
