#!/bin/sh
set -eu

cd /tmp/e1c6
rm -f heartbeat.log
slm -n /dev/slm-e1c6 -R 60/min -s e1c6probe /tmp/e1c6/slm.xml \
    </dev/null >monitor.log 2>&1 &
monitor=$!
trap 'slmctl -n /dev/slm-e1c6 "stop e1c6probe" >/dev/null 2>&1 || :
      kill "$monitor" 2>/dev/null || :' EXIT

if ! python3 -u check.py; then
    cat monitor.log
    exit 1
fi
