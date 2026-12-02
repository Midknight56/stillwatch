#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu
cd /tmp/stillwatch
./sw-local /usr/bin/python3 -c 'import errno, socket
try:
    sock = socket.socket()
except OSError as error:
    if error.errno not in (errno.EACCES, errno.EPERM):
        raise
    print("PASS stock launcher denies a network socket")
else:
    sock.close()
    raise SystemExit("FAIL stock launcher allowed a network socket")'
slm -n /dev/slm-stillwatch -s skeleton parts.conf >monitor.log 2>&1 </dev/null &
monitor=$!
trap 'kill "$monitor" 2>/dev/null || :' EXIT
for path in /dev/stillwatch /dev/stillwatch-alert /tmp/stillwatch/trigger; do
    waitfor "$path" 15 || { cat monitor.log; exit 1; }
done
# The guard must reject a short record. A malformed write cannot start an alert.
python3 -c 'import os
fd = os.open("/dev/stillwatch", os.O_WRONLY)
try:
    os.write(fd, b"bad")
except OSError:
    pass
else:
    raise SystemExit("FAIL guard accepted a short record")
finally:
    os.close(fd)'
echo frame >trigger
i=0
while ! grep -q '^report 1 STANDING$' guard.log 2>/dev/null; do
    i=$((i+1)); [ "$i" -lt 10 ] || { cat monitor.log; exit 1; }; sleep 1
done
[ ! -s notify.log ]
echo frame >trigger
i=0
while ! grep -Eq '^alert [1-9][0-9]* FAMILY$' notify.log 2>/dev/null; do
    i=$((i+1)); [ "$i" -lt 40 ] || { cat monitor.log guard.log; exit 1; }; sleep 1
done
grep -x 'report 2 LYING' guard.log
# The guard numbers incidents itself; the same number must run from the question to the alert.
incident=$(sed -n 's/^state \([1-9][0-9]*\) CHECKING$/\1/p' guard.log | head -n 1)
[ -n "$incident" ] || { echo 'FAIL no CHECKING incident'; cat guard.log; exit 1; }
grep -x "state $incident CHECKING" guard.log
grep -x "state $incident ALERT_FAMILY" guard.log
grep -x "alert $incident FAMILY" notify.log >/dev/null
[ "$(wc -l <notify.log)" -eq 1 ]
cat notify.log
echo 'PASS two frames, one fall, one family alert'
