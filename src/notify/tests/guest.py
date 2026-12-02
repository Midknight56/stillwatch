# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import os
from pathlib import Path
import subprocess
from time import monotonic, monotonic_ns, sleep
from urllib.request import ProxyHandler, build_opener

from sw_msgs import (
    ALERT, ALERT_DEVICE, ALERT_RECORD, DEVICE, FAMILY, LYING, MISSING_POINT,
    NO_OBJECT, REPORT, REPORT_RECORD, STANDING, VERSION,
)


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


def family(fd):
    size, kind, version, _, _, incident, level = ALERT_RECORD.unpack(
        os.read(fd, ALERT_RECORD.size)
    )
    if (size, kind, version) != (ALERT_RECORD.size, ALERT, VERSION):
        raise SystemExit("FAIL unexpected alert record")
    return incident if level == FAMILY else 0


def main():
    env = os.environ.copy()
    credentials = Path(".dev.vars")
    env.update(line.split("=", 1) for line in credentials.read_text().splitlines())
    credentials.unlink()
    with build_opener(ProxyHandler({})).open(env["SW_RELAY_URL"] + "/v1/config", timeout=5) as relay:
        if relay.status != 200:
            raise SystemExit("FAIL guest cannot reach the local relay")
    print("PASS guest reached the local relay", flush=True)
    with subprocess.Popen(["./sw-guard"]) as guard:
        try:
            wait_for(lambda: os.path.exists(ALERT_DEVICE), 10, "FAIL alert device unavailable")
            with subprocess.Popen(["./sw-notify", "--relay"], env=env) as notify:
                try:
                    with open(DEVICE, "wb", buffering=0) as control:
                        report(control.fileno(), 1, STANDING, 0)
                        report(control.fileno(), 2, LYING, 1)
                    with open(ALERT_DEVICE, "rb", buffering=0) as alerts:
                        wait_for(lambda: family(alerts.fileno()), 30, "FAIL no family record")
                    if notify.poll() is not None:
                        raise SystemExit("FAIL notifier exited")
                    print("PASS guest published a family alert record", flush=True)
                    Path("guest-ready").touch()
                    wait_for(lambda: Path("check-done").exists(), 25, "FAIL host did not finish phone check")
                finally:
                    if notify.poll() is None:
                        notify.terminate()
        finally:
            if guard.poll() is None:
                guard.terminate()


if __name__ == "__main__":
    main()
