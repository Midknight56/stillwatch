# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
import base64
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import sw_msgs as wire

# A 16 by 16 test picture standing in for the one vision writes.
TEST_PICTURE = base64.b64decode("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAQABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwCjRRRWRyH/2Q==")


def start(command, name):
    with open(f"{name}.out", "ab") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=log, start_new_session=True)
    Path(f"{name}.pid").write_text(str(process.pid))
    return process


def start_web():
    if Path("sw-web.py").exists():
        start([sys.executable, "-B", "sw-web.py", "--picture", "camera.jpg"], "web")


def device(path, mode, payload):
    fd = wire.open_device(path, mode)
    try:
        if mode == os.O_RDONLY:
            return os.read(fd, payload)
        assert os.write(fd, payload) == len(payload)
    finally:
        os.close(fd)


def now():
    return time.monotonic_ns() // 1_000_000


def send_report(seq, posture, fall):
    missing = wire.MISSING_POINT
    points = [missing] * (2 * wire.POINT_COUNT)
    for index, pair in {0: (440, 160), 11: (360, 320), 12: (520, 330),
                        23: (390, 640), 24: (510, 650)}.items():
        points[index * 2:index * 2 + 2] = pair
    report = wire.REPORT_RECORD.pack(
        wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, seq, now(),
        posture, fall, wire.CUP, 95, *points
    )
    device(wire.DEVICE, os.O_WRONLY, report)


def snapshot():
    state = wire.STATE_RECORD.unpack(device(wire.DEVICE, os.O_RDONLY, wire.STATE_RECORD.size))
    alert = wire.ALERT_RECORD.unpack(device(wire.ALERT_DEVICE, os.O_RDONLY, wire.ALERT_RECORD.size))
    return {"incident": str(state[5]), "state": state[7], "level": alert[-1]}


def send_help():
    answer = wire.ANSWER_RECORD.pack(wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION,
                                     1, now(), int(snapshot()["incident"]), wire.HELP)
    device(wire.DEVICE, os.O_WRONLY, answer)


action = sys.argv[1]
if action == "start":
    Path("room.json").write_text(json.dumps({"background": "private-reference.png", "zones": {},
                                            "camera_pitch_degrees": 19.9}))
    Path("private-reference.png").write_bytes(b"private test bytes")
    Path("guard.log").write_text("state 812 ALERT_FAMILY\nstate 812 ALERT_CONTACT\nstate 0 UNKNOWN\n")
    guard = start(["./sw-local", str(Path("sw-guard").resolve())], "guard")
    for attempt in range(100):
        if Path(wire.DEVICE).exists() and Path(wire.ALERT_DEVICE).exists():
            break
        assert guard.poll() is None
        time.sleep(0.05)
    else:
        raise AssertionError("Stillwatch guard devices did not open")
    send_report(77, wire.STANDING, 0)
    start_web()
elif action == "restart":
    os.kill(int(Path("web.pid").read_text()), signal.SIGTERM)
    # Wait until the old process has dropped its listeners.
    for attempt in range(100):
        try:
            os.kill(int(Path("web.pid").read_text()), 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("Stillwatch web service did not exit")
    start_web()
elif action == "stand":
    Path("camera.jpg.part").write_bytes(TEST_PICTURE)
    os.replace("camera.jpg.part", "camera.jpg")
    send_report(78, wire.STANDING, 0)
elif action == "sit":
    send_report(79, wire.SITTING, 0)
elif action == "fall":
    send_report(80, wire.LYING, 1)
elif action == "help":
    send_help()
elif action == "state":
    print(json.dumps(snapshot()))
elif action == "room":
    print(Path("room.json").read_text())
else:
    raise ValueError(action)
