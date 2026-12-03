# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
"""Read actual guard alerts while the release runs on a rendered camera feed."""
import csv
import os
from pathlib import Path
import subprocess
import sys
import time

import sw_msgs as sw
from t8_receipt import ANSWER_MS, FIELDS, MAX_ATTEMPTS, MAX_VISION_GAP_MS, PER_GUEST, under_load


READY_LIMIT_MS = 60_000
# Worst measured marker time: 657 ms with 8 active test machines (evidence/vision-timing.md).
# A gate run with 12 active went past the old 1,000 ms. About four times the worst.
MARKER_LIMIT_MS = 3_000
MARKER_MS = []


def now_ms():
    return time.monotonic_ns() // 1_000_000


def snapshot(fd, record, kind):
    values = record.unpack(os.read(fd, record.size))
    if values[:3] != (record.size, kind, sw.VERSION):
        raise ValueError("unexpected guard record")
    return values


def state(fd):
    return snapshot(fd, sw.STATE_RECORD, sw.STATE)


def send(fd, record):
    if os.write(fd, record) != len(record):
        raise OSError("short guard write")


def wait_for(read, predicate, limit_ms, description):
    while now_ms() <= limit_ms:
        value = read()
        if predicate(value):
            return value
        time.sleep(0.01)
    raise ValueError(f"missing {description}")


def standing(observation):
    report = sw.REPORT_RECORD.unpack(observation[8])
    return (observation[7] == sw.NORMAL and report[5] == sw.STANDING and
            0 <= now_ms() - report[4] <= MAX_VISION_GAP_MS)


def release_parts():
    monitor = Path("/dev/slm-stillwatch")
    if not monitor.exists():
        return set()
    active = subprocess.check_output(["slmctl", "-n", str(monitor), "active -v"], text=True, timeout=5)
    return {parts[0] for parts in map(str.split, active.splitlines())
            if parts and parts[-1].isdigit()}


def start_fall(fd):
    # Wait for a fresh start between falls. The measured answer window stays fixed.
    wait_for(lambda: state(fd), standing, now_ms() + READY_LIMIT_MS, "live standing report")
    stamp = now_ms()
    request = Path("fall-request")
    request.touch(exist_ok=False)
    checking = wait_for(lambda: state(fd), lambda value: value[7] == sw.CHECKING,
                        stamp + READY_LIMIT_MS, "fall check")
    wait_for(lambda: not request.exists(), bool, stamp + MARKER_LIMIT_MS, "accepted fall request")
    MARKER_MS.append(now_ms() - stamp)
    report = sw.REPORT_RECORD.unpack(checking[8])
    if not stamp + ANSWER_MS <= checking[6] <= checking[4] + ANSWER_MS:
        raise ValueError("the marked report did not arm the five second answer window")
    if report[6] and checking[6] - checking[4] != ANSWER_MS:
        raise ValueError("the fall check published the wrong answer window")
    return checking


def measure(control, alerts, incident):
    checking = start_fall(control)
    current, deadline = checking[5:7]
    if current != incident:
        raise ValueError(f"expected incident {incident}, saw {current}")

    # Only read during the countdown. Live reports and the guard clock keep running.
    time.sleep(max(0, (deadline - now_ms() - 10) / 1000))
    alert = wait_for(lambda: snapshot(alerts, sw.ALERT_RECORD, sw.ALERT),
                     lambda a: a[5:] == (incident, sw.FAMILY), deadline + 15000,
                     f"family alert for incident {incident}")
    family = state(control)
    if family[5] != incident or family[7] != sw.ALERT_FAMILY:
        raise ValueError(f"family state disagrees with the alert for incident {incident}")
    pose = sw.REPORT_RECORD.unpack(family[8])
    first_pose = sw.REPORT_RECORD.unpack(checking[8])
    # Vision can skip frames under load. The camera sequence still counts the captures.
    captures = (pose[3] - first_pose[3]) & 0xffffffff
    # Each accepted vision report increments this count. The family alert adds one.
    reports = ((family[3] - checking[3]) & 0xffffffff) - 1
    gap = family[4] - pose[4]
    answer = sw.ANSWER_RECORD.pack(sw.ANSWER_RECORD.size, sw.ANSWER, sw.VERSION, incident,
                                   now_ms(), incident, sw.ACK)
    send(control, answer)
    if state(control)[5] != 0:
        raise ValueError(f"acknowledgement did not clear incident {incident}")
    return ANSWER_MS, alert[4] - deadline, captures, reports, gap


def main():
    guest = int(sys.argv[2])
    expected = {"sw-camera", "sw-vision", "sw-guard", "sw-notify", "sw-voice", "sw-web"}
    wait_for(release_parts, expected.issubset, now_ms() + 15_000, "six active release parts")
    control = sw.open_device(sw.DEVICE, os.O_RDWR)
    alerts = sw.open_device(sw.ALERT_DEVICE, os.O_RDONLY)
    try:
        wait_for(lambda: state(control), standing, now_ms() + 60_000, "release vision output")
        print(f"PASS T8 guest {guest} runs all six parts. Rendered feed at 640 by 480 "
              "and 15 frames per second.", flush=True)
        print("T8 record " + ",".join(FIELDS), flush=True)
        with Path(sys.argv[1]).open("x", newline="", encoding="ascii") as receipt:
            writer = csv.writer(receipt, lineterminator="\n")
            writer.writerow(FIELDS)
            loaded = 0
            for incident in range(1, MAX_ATTEMPTS + 1):
                window = measure(control, alerts, incident)
                trial = (guest - 1) * MAX_ATTEMPTS + incident
                row = trial, guest, incident, *window
                writer.writerow(row)
                receipt.flush()
                print("T8 record " + ",".join(map(str, row)), flush=True)
                if under_load(*window[2:]):
                    loaded += 1
                    if loaded == 1 or loaded % 50 == 0:
                        print(f"T8 guest {guest} recorded {loaded} of {PER_GUEST} falls under vision load",
                              flush=True)
                if loaded == PER_GUEST:
                    break
            else:
                raise ValueError(f"guest {guest} recorded only {loaded} of {PER_GUEST} falls under vision load")
    finally:
        if MARKER_MS:
            times = sorted(MARKER_MS)
            p99 = times[min(len(times) - 1, (len(times) * 99 + 99) // 100 - 1)]
            print(f"T8 guest {guest} marker taken in ms over {len(times)} falls: median "
                  f"{times[len(times) // 2]}, 99th percentile {p99}, highest {times[-1]}", flush=True)
        os.close(alerts)
        os.close(control)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(f"FAIL T8 {error}")
