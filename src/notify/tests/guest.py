# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import os
from pathlib import Path
import subprocess
from time import monotonic, monotonic_ns, sleep
from urllib.request import ProxyHandler, build_opener

from sw_msgs import (
    ALERT, ALERT_DEVICE, ALERT_RECORD, ANSWER, ANSWER_RECORD, CHECKING, CONTACT,
    DEVICE, FAMILY, HELP, LYING, MISSING_POINT, NO_ALERT, NO_OBJECT, REPORT,
    REPORT_RECORD, STANDING, STATE, STATE_RECORD, VERSION, open_device,
)

CONTACTS = Path("/etc/stillwatch/contacts.conf")


def wait_for(get_value, seconds, message):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        value = get_value()
        if value:
            return value
        sleep(0.1)
    raise SystemExit(message)


def report(fd, seq, posture, fall):
    record = REPORT_RECORD.pack(
        REPORT_RECORD.size, REPORT, VERSION, seq, monotonic_ns() // 1_000_000,
        posture, fall, NO_OBJECT, 100, *[MISSING_POINT] * 66,
    )
    if os.write(fd, record) != len(record):
        raise SystemExit("FAIL short report write")


def read_record(path, schema, kind):
    with os.fdopen(open_device(path, os.O_RDONLY), "rb", buffering=0) as device:
        raw = device.read(schema.size)
    record = schema.unpack(raw)
    if record[:3] != (schema.size, kind, VERSION):
        raise SystemExit("FAIL unexpected device record")
    return record


def alert(level, incident):
    return read_record(ALERT_DEVICE, ALERT_RECORD, ALERT)[5:] == (incident, level)


def fall(seq):
    with os.fdopen(open_device(DEVICE, os.O_WRONLY), "wb", buffering=0) as control:
        report(control.fileno(), seq, STANDING, 0)
        report(control.fileno(), seq + 1, LYING, 1)
        state = read_record(DEVICE, STATE_RECORD, STATE)
        incident = state[5]
        if not incident or state[7] != CHECKING:
            raise SystemExit("FAIL fall did not open an incident")
        help_reply = ANSWER_RECORD.pack(
            ANSWER_RECORD.size, ANSWER, VERSION, seq, monotonic_ns() // 1_000_000,
            incident, HELP,
        )
        if control.write(help_reply) != len(help_reply):
            raise SystemExit("FAIL short help reply write")
    wait_for(lambda: alert(FAMILY, incident), 5, "FAIL no family record")
    return incident


def stop(process):
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=5)


def check_logger(incident):
    expected = f"alert {incident} FAMILY"
    path = Path("notify.log")
    with subprocess.Popen(["./sw-notify", "--log"]) as logger:
        try:
            wait_for(path.is_file, 3, "FAIL T0 logger did not open its log")
            wait_for(lambda: expected in path.read_text(), 3, "FAIL T0 logger missed the alert")
            sleep(0.3)
        finally:
            stop(logger)
    if path.read_text().splitlines() != [expected]:
        raise SystemExit("FAIL T0 logger duplicated the alert")
    print("PASS selectable T0 logger wrote one family record")


def main():
    config = dict(line.split("=", 1) for line in CONTACTS.read_text().splitlines())
    with build_opener(ProxyHandler({})).open(config["RELAY_URL"] + "/v1/config", timeout=5) as relay:
        if relay.status != 200:
            raise SystemExit("FAIL guest cannot reach the local relay")
    print("PASS guest reached the local relay", flush=True)
    with subprocess.Popen(["./sw-guard"]) as guard:
        try:
            wait_for(lambda: os.path.exists(ALERT_DEVICE), 10, "FAIL alert device unavailable")
            incident = fall(1)
            check_logger(incident)
            with subprocess.Popen(["./sw-notify"]) as notify:
                try:
                    if notify.poll() is not None:
                        raise SystemExit("FAIL notifier exited")
                    print("PASS guest published a family alert record", flush=True)
                    Path("guest-ready").touch()
                    def closed():
                        if Path("check-done").exists():
                            raise SystemExit("FAIL first incident still open")
                        return alert(NO_ALERT, 0) and read_record(DEVICE, STATE_RECORD, STATE)[5] == 0
                    wait_for(closed, 30, "FAIL phone acknowledgement did not clear the open incident")
                    print("PASS notifier reply cleared the open guard incident")
                    next_incident = fall(3)
                    if next_incident == incident:
                        raise SystemExit("FAIL guard reused the incident")
                    wait_for(lambda: alert(CONTACT, next_incident), 75, "FAIL no contact alert record")
                    print("PASS unanswered family alert reached the contact level")
                    wait_for(lambda: Path("check-done").exists(), 20, "FAIL host did not finish email check")
                finally:
                    stop(notify)
        finally:
            stop(guard)


if __name__ == "__main__":
    main()
