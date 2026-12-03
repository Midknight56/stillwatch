#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
: "${QNX_TARGET:?Source the QNX kit before running T2}"
machine=${SW_TEST_MACHINE:-sw-t2}
[[ "$machine" =~ ^[a-z0-9][a-z0-9-]{0,30}$ ]] || exit 2
exec 9>"/tmp/stillwatch-t2-${machine}.lock"
flock -n 9 || { echo 'T2 machine name is in use'; exit 1; }
if systemctl is-active --quiet "qvm-$machine"; then
    echo "T2 needs a fresh test machine: $machine is already active"
    exit 1
fi

work=$(mktemp -d /tmp/stillwatch-t2.XXXXXXXX)
started=0
cleanup() {
    if (( started )); then "$root/tools/qvm" down "$machine"; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

make -s TARGET="$work" "$work/sw-guard" "$work/sw-local"
cat >"$work/t2.py" <<'PY'
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import errno
import os
from pathlib import Path
import stat
import subprocess
import time

import sw_msgs as wire

FRESH = 2000
QUIET = 10000
ANSWER = 15000
FAMILY_WAIT = 60000
SLACK = 2000
NAMES = ("NORMAL", "UNKNOWN", "CHECKING", "ALERT FAMILY", "ALERT CONTACT")
POINTS = (125, 375, 1000, 0) + (wire.MISSING_POINT,) * 62


def now():
    return time.monotonic_ns() // 1_000_000


def read(path, record, kind):
    fd = wire.open_device(path, os.O_RDONLY)
    try:
        raw = os.read(fd, record.size)
    finally:
        os.close(fd)
    values = record.unpack(raw)
    assert values[:3] == (record.size, kind, wire.VERSION), values[:3]
    reserved = 33 if kind == wire.STATE else 25
    assert raw[reserved:reserved + 7] == bytes(7)
    return values


def state():
    return read(wire.DEVICE, wire.STATE_RECORD, wire.STATE)


def alert():
    return read(wire.ALERT_DEVICE, wire.ALERT_RECORD, wire.ALERT)


def send(payload, expected=None):
    fd = wire.open_device(wire.DEVICE, os.O_WRONLY)
    try:
        try:
            count = os.write(fd, payload)
        except OSError as error:
            assert error.errno == expected, (error.errno, expected, payload[:3])
        else:
            assert expected is None and count == len(payload), (count, expected, payload[:3])
    finally:
        os.close(fd)


def report(seq, capture=None, posture=wire.STANDING, fall=0, confidence=90, points=POINTS):
    return wire.REPORT_RECORD.pack(
        wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, seq,
        now() if capture is None else capture, posture, fall, wire.NO_OBJECT, confidence, *points
    )


def answer(incident, reply):
    return wire.ANSWER_RECORD.pack(
        wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION, 1, now(), incident, reply
    )


def wait_for(phase, due):
    while True:
        current = state()
        if current[7] == phase:
            assert due <= current[4] <= due + SLACK, (NAMES[phase], current[4] - due)
            return current
        if now() > due + SLACK:
            raise AssertionError(f"expected {NAMES[phase]}, got {NAMES[current[7]]}")
        time.sleep(0.025)


def check_alert(phase, level):
    current = alert()
    assert current[4:] == (phase[4], phase[5], level), current
    assert alert() == current
    return current


def start(log):
    guard = str(Path("sw-guard").resolve())
    process = subprocess.Popen(["./sw-local", guard], stdout=log, stderr=log,
                               stdin=subprocess.DEVNULL)
    until = now() + 5000
    while now() < until and process.poll() is None:
        if all(Path(path).exists() for path in (wire.DEVICE, wire.ALERT_DEVICE)):
            return process
        time.sleep(0.025)
    if process.poll() is None:
        process.kill()
    process.wait(timeout=5)
    raise AssertionError("guard did not open both devices")


def stop(process):
    if process.poll() is None:
        process.kill()
    process.wait(timeout=5)
    assert not any(Path(path).exists() for path in (wire.DEVICE, wire.ALERT_DEVICE))


with open("t2-guard.log", "ab") as log:
    process = start(log)
    try:
        # Vision sends one report. The guard must make progress on timer pulses alone.
        seen = report(77)
        capture = wire.HEADER.unpack_from(seen)[4]
        send(seen)
        assert state()[7:] == (wire.NORMAL, seen)
        family = wait_for(wire.ALERT_FAMILY, capture + FRESH + QUIET + ANSWER)
        family_alert = check_alert(family, wire.FAMILY)
        assert family[5] > 0 and family[6] == family[4] + FAMILY_WAIT and family[8] == seen
        print("PASS stale vision and silence send one family alert")

        assert stat.S_IMODE(os.stat("guard.state").st_mode) == 0o600
        stop(process)
        process = start(log)
        assert state() == family and alert() == family_alert
        send(answer(family[5] + 1, wire.ACK))
        assert state() == family and alert() == family_alert
        contact = wait_for(wire.ALERT_CONTACT, family[6])
        assert contact[5:7] == (family[5], 0)
        contact_alert = check_alert(contact, wire.CONTACT)
        assert contact_alert[3] == family_alert[3] + 1
        send(answer(contact[5], wire.ACK))
        cleared = state()
        assert cleared[5:8] == (0, cleared[4] + QUIET, wire.UNCERTAIN)
        check_alert(cleared, wire.NO_ALERT)
        print("PASS pending family alert survives restart, times out and accepts matching ACK")

        seen = report(78)
        capture = wire.HEADER.unpack_from(seen)[4]
        send(seen)
        normal = state()
        assert normal[6:] == (capture + FRESH, wire.NORMAL, seen)
        uncertain = wait_for(wire.UNCERTAIN, normal[6])
        assert uncertain[6] == normal[6] + QUIET
        checking = wait_for(wire.CHECKING, uncertain[6])
        assert checking[6] == checking[4] + ANSWER
        assert checking[5] > contact[5]
        assert alert()[6] == wire.NO_ALERT
        print("PASS freshness and quiet deadlines start the answer window")

        before_alert = alert()
        stop(process)
        process = start(log)
        assert state() == checking and alert() == before_alert
        send(answer(checking[5], wire.NONE))
        send(answer(checking[5] + 1, wire.FINE))
        assert state() == checking
        fresh = report(79)
        send(fresh)
        assert state()[5:] == (*checking[5:8], fresh)
        send(answer(checking[5], wire.FINE))
        assert state()[5:] == (0, wire.HEADER.unpack_from(fresh)[4] + FRESH, wire.NORMAL, fresh)
        assert alert() == before_alert
        fine_line = f"Answer FINE: incident {checking[5]}"
        assert fine_line in Path("guard.log").read_text().splitlines(), f"Missing {fine_line}"
        print("PASS checking survives restart and matching FINE clears it")

        fall = report(80, posture=wire.LYING, fall=1)
        before = now()
        send(fall)
        fallen = state()
        assert before <= fallen[4] <= now()
        assert fallen[5:] == (checking[5] + 1, fallen[4] + ANSWER, wire.CHECKING, fall)
        send(answer(checking[5], wire.HELP))
        assert state() == fallen
        before = now()
        send(answer(fallen[5], wire.HELP))
        helped = state()
        assert before <= helped[4] <= now() and helped[4] < fallen[6]
        assert helped[5:8] == (fallen[5], helped[4] + FAMILY_WAIT, wire.ALERT_FAMILY)
        check_alert(helped, wire.FAMILY)
        answers = [line for line in Path("guard.log").read_text().splitlines()
                   if line.startswith("Answer ")]
        assert answers == [fine_line, f"Answer HELP: incident {fallen[5]}"], answers
        send(answer(fallen[5], wire.ACK))
        assert state()[5] == 0
        check_alert(state(), wire.NO_ALERT)
        print("PASS fall opens a new incident and matching HELP sends a family alert")

        before_state, before_alert = state(), alert()
        valid_report = report(81)
        valid_answer = answer(fallen[5], wire.ACK)
        send(b"bad", errno.EMSGSIZE)
        send(valid_report + b"\0", errno.EMSGSIZE)
        send(valid_answer[:-1], errno.EMSGSIZE)
        for payload, offset, value in (
            (valid_report, 0, 0), (valid_report, 2, wire.FRAME),
            (valid_report, 3, wire.VERSION + 1), (valid_report, 16, 4),
            (valid_report, 17, 2), (valid_report, 18, 4), (valid_report, 19, 101),
            (valid_answer, 0, 0), (valid_answer, 2, wire.REPORT),
            (valid_answer, 3, wire.VERSION + 1), (valid_answer, 24, 4),
            (valid_answer, 31, 1),
        ):
            invalid = bytearray(payload)
            invalid[offset] = value
            send(invalid, errno.EINVAL)
        send(report(81, points=(wire.MISSING_POINT, 0) + POINTS[2:]), errno.EINVAL)
        send(report(81, capture=now() - FRESH - 1), errno.EINVAL)
        send(report(81, capture=now() + FRESH), errno.EINVAL)
        send(fall, errno.EINVAL)
        assert state() == before_state and alert() == before_alert
        print("PASS malformed, late, future and replayed records leave snapshots intact")
    finally:
        if process.poll() is None:
            stop(process)
PY

started=1
while ! boot=$("$root/tools/qvm" up "$machine" --cpus 2 --mem 2G 2>&1); do
    if [[ "$boot" == *"already up"* ]]; then started=0; fi
    if [[ "$boot" != *"limit reached"* && "$boot" != *" free in WSL "* &&
          "$boot" != *"the Windows PC has only "* ]]; then
        printf '%s\n' "$boot" >&2
        exit 1
    fi
    echo 'Waiting for a free test machine slot'
    sleep 60
done
"$root/tools/qvm" ssh "$machine" 'mkdir -m 700 sw-t2'
"$root/tools/qvm" put "$machine" "$work/sw-guard" "$work/sw-local" "$work/t2.py" src/common/sw_msgs.py sw-t2/
"$root/tools/qvm" sudo "$machine" 'umask 077 && mkdir /tmp/stillwatch && cp sw-t2/* /tmp/stillwatch/ &&
    chmod 700 /tmp/stillwatch/sw-guard /tmp/stillwatch/sw-local'
if ! QVM_TIMEOUT=150 "$root/tools/qvm" sudo "$machine" 'cd /tmp/stillwatch && python3 -u -B t2.py'; then
    "$root/tools/qvm" sudo "$machine" 'cat /tmp/stillwatch/t2-guard.log' >&2
    exit 1
fi
"$root/tools/qvm" down "$machine" >/dev/null
if systemctl is-active --quiet "qvm-$machine"; then
    echo 'T2 test machine is still active' >&2
    exit 1
fi
started=0
echo 'PASS test machine is down'
