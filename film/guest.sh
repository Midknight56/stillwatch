#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -eu

if [ "$(id -u)" != 0 ]; then
    # This is the disposable stock image account used by the repo machine tool.
    printf '%s\n' qnxuser | sudo -S -p '' sh "$0"
    exit $?
fi
cd /tmp/stillwatch-film
umask 077
children=
vision=
cleanup() {
    if [ -n "$vision" ]; then kill -CONT "$vision" 2>/dev/null || :; fi
    for child in $children; do kill "$child" 2>/dev/null || :; done
    for child in $children; do wait "$child" 2>/dev/null || :; done
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

match_line() {
    for attempt in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
        if awk -v pattern="$1" '$0 ~ pattern {print; hit=1; exit} END {if (!hit) exit 1}' "$2" 2>/dev/null; then
            return
        fi
        sleep 1
    done
    return 1
}

# The guest owns every state change. Use the usual scripted pose reader.
printf '%s\n' '{"stillwatch_web":{"waits":{"pose":10,"answer":5,"family":60}}}' >room.json
printf '%s\n' 'Starting Stillwatch'
./sw-local "$PWD/sw-guard" >guard.out 2>&1 &
children="$children $!"
./sw-camera >camera.out 2>&1 &
children="$children $!"
./sw-local /usr/bin/python3 -Bu sw-vision.py t0-reports.csv >vision.out 2>&1 &
vision=$!
children="$children $vision"
waitfor /dev/stillwatch 5
waitfor /dev/stillwatch-alert 5
waitfor "$PWD/trigger" 5
./sw-notify --log >notify.out 2>&1 &
children="$children $!"
/usr/bin/python3 -Bu t6-relay.py >relay.out 2>&1 &
children="$children $!"
port=$(match_line '^port=[0-9]+$' relay.out)
port=${port#port=}
mkdir -p /etc/stillwatch
(
    # Refuse to replace an existing contact setup.
    set -C
    cat >/etc/stillwatch/contacts.conf <<CONTACTS
RELAY_URL=http://127.0.0.1:$port
HOME_ID=t6
HOME_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
SMTP_URL=smtp://127.0.0.1:$port
CONTACTS
)
./sw-notify --relay >delivery.out 2>&1 &
children="$children $!"

printf '%s\n' 'Scripted pose input'
printf '%s\n' frame >trigger
match_line '^report 1 STANDING$' guard.log
printf '%s\n' frame >trigger
match_line '^report 2 LYING$' guard.log
checking=$(match_line '^state [1-9][0-9]* CHECKING$' guard.log)
printf '%s\n' "$checking"
incident=${checking#state }
incident=${incident% CHECKING}
kill -STOP "$vision"
printf '%s\n' 'Vision paused'
match_line "^state $incident ALERT_FAMILY$" guard.log
match_line "^alert $incident FAMILY$" notify.log
sleep 5
printf '%s\n' 'Local family alert receipt'
/usr/bin/python3 -B - "$port" "$incident" <<'PY'
import json
import sys
from urllib.request import ProxyHandler, build_opener

port, incident = sys.argv[1:]
url = f"http://127.0.0.1:{port}/t6/alerts"
with build_opener(ProxyHandler({})).open(url, timeout=3) as response:
    body = response.read()
if json.loads(body) != {f"sw-{incident}-1": 1}:
    raise SystemExit("A single family alert receipt was expected")
print(body.decode("ascii"))
PY
