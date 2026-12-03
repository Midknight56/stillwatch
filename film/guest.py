# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Run three live checks in one disposable home."""

from contextlib import ExitStack
from email.parser import Parser
import errno
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

import sw_msgs as wire
from web_setup import store_setup


EMAIL = "sam@home.local"
LOCAL_HTTP = build_opener(ProxyHandler({}))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def wait_for(read, message, limit=4):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        try:
            value = read()
        except FileNotFoundError:
            value = None
        if value:
            return value
        time.sleep(0.025)
    raise ValueError(message)


def until(start, second):
    time.sleep(max(0, start + second - time.monotonic()))


def now_ms():
    return time.monotonic_ns() // 1_000_000


def state():
    fd = wire.open_device(wire.DEVICE, os.O_RDONLY, timeout=0.1)
    try:
        return wire.STATE_RECORD.unpack(os.read(fd, wire.STATE_RECORD.size))[4:8]
    finally:
        os.close(fd)


def phase(expected, incident=None, limit=4):
    def snapshot():
        stamp, live_id, deadline, current = state()
        if current == expected and (incident is None or live_id == incident):
            return stamp, live_id, deadline, current
        return None

    try:
        return wait_for(snapshot, "The expected Stillwatch state did not arrive", limit)
    except ValueError:
        # Name the state the guard holds, so a failed take says why.
        stamp, live_id, deadline, current = state()
        raise ValueError(f"The expected Stillwatch state did not arrive: wanted {expected}, "
                         f"incident {incident}; guard has state {current}, incident {live_id}") from None


def mark(line, path="guard.log"):
    wait_for(lambda: line in Path(path).read_text().splitlines(), "Missing Stillwatch log line")
    print(line)


def close(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def launch(cleanup, name, *command):
    with open(name + ".out", "wb") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    cleanup.callback(close, process)
    return process


def camera(cleanup):
    camera_process = launch(cleanup, "camera", "./sw-camera")
    vision = launch(cleanup, "vision", "./sw-local", sys.executable, "-Bu",
                    "fixture.py", "film-reports.csv")
    return camera_process, vision


def frame():
    def trigger():
        try:
            fd = os.open("trigger", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENXIO):
                return None
            raise
        try:
            return os.write(fd, b"frame\n") == 6
        finally:
            os.close(fd)

    wait_for(trigger, "The camera did not take the frame")


def fall():
    frame()
    stamp, incident, deadline, _ = phase(wire.CHECKING, limit=1.5)
    require(deadline - stamp == 5000, "The five second answer wait was not applied")
    mark(f"state {incident} CHECKING")
    return incident, deadline


def countdown(incident, deadline):
    require(state()[1:] == (incident, deadline, wire.CHECKING), "The answer countdown changed")
    left = math.ceil((deadline - now_ms()) / 1000)
    require(left > 0, "The answer countdown has ended")
    print(f"Answer countdown: {left} s")


def relay_port():
    for line in Path("relay.out").read_text().splitlines():
        if line.startswith("port="):
            return int(line[5:])
    return None


def alert_receipt(port, incident):
    try:
        with LOCAL_HTTP.open(f"http://127.0.0.1:{port}/t6/alerts", timeout=0.5) as response:
            return json.load(response) == {f"sw-{incident}-1": 1}
    except OSError:
        return None


def acknowledge(incident):
    record = wire.ANSWER_RECORD.pack(wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION,
                                     1, now_ms(), incident, wire.ACK)
    fd = wire.open_device(wire.DEVICE, os.O_WRONLY)
    try:
        require(os.write(fd, record) == len(record), "The local acknowledgement was short")
    finally:
        os.close(fd)
    wait_for(lambda: state()[1] == 0, "The local acknowledgement did not close the alert")
    print(f"Local alert acknowledged: incident {incident}")


def inbox(incident):
    rows = Path("smtp.jsonl").read_text().splitlines(keepends=True)
    if not rows or not rows[-1].endswith("\n"):
        return None
    require(len(rows) == 1, "Expected one email in the inbox")
    saved = json.loads(rows[0])
    message = Parser().parsestr(saved["body"])
    require(saved["recipients"] == [f"<{EMAIL}>"] and message["To"] == EMAIL
            and message["Message-ID"] == f"<sw-{incident}-2.t6@example.com>"
            and message["Subject"] == "Stillwatch alert", "The inbox did not match the chosen contact and incident")
    return message


def setup(cleanup):
    store_setup(Path("room.json"), {
        "zones": {"BED": [[[0.14, 0.26], [0.44, 0.26], [0.44, 0.56], [0.14, 0.56]]]},
        "contacts": {"family": "Alex", "emergency": "Sam", "email": EMAIL},
        "quiet_hours": {"start": "22:00", "end": "07:00"},
        "waits": {"pose": 90, "answer": 5, "family": 7},
    })
    launch(cleanup, "relay", sys.executable, "-Bu", "t6-relay.py")
    launch(cleanup, "smtp", sys.executable, "-Bu", "smtp.py", ".")
    port = wait_for(relay_port, "The local alert inbox did not open")
    mail_port = wait_for(lambda: Path("smtp-port").read_text(), "The local mail inbox did not open")
    config = Path("/etc/stillwatch/contacts.conf")
    config.parent.mkdir(exist_ok=True)
    with config.open("x") as contacts:
        contacts.write(f"RELAY_URL=http://127.0.0.1:{port}\nHOME_ID=t6\n"
                       "HOME_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA\n"
                       f"SMTP_URL=smtp://127.0.0.1:{mail_port}\n")
    return port


def run():
    start = time.monotonic()
    print("Starting Stillwatch")
    with ExitStack() as cleanup:
        port = setup(cleanup)
        launch(cleanup, "guard", "./sw-local", str(Path("sw-guard").resolve()))
        uncertain = phase(wire.UNCERTAIN)
        require(uncertain[1] == 0, "The demo needs a fresh Stillwatch home")
        camera_process, vision = camera(cleanup)
        launch(cleanup, "notify", "./sw-notify", "--log")
        launch(cleanup, "delivery", "./sw-notify", "--relay")
        launch(cleanup, "voice", sys.executable, "-Bu", "sw-voice", "--speech", "files",
               "--player", str(Path("player.sh").resolve()))

        until(start, 2)
        frame()
        phase(wire.NORMAL)
        mark("report 1 STANDING")
        until(start, 3.2)
        frame()
        stamp, first, deadline, _ = phase(wire.CHECKING, limit=1.5)
        require(deadline - stamp == 5000, "The five second answer wait was not applied")
        mark("report 2 LYING")
        mark(f"state {first} CHECKING")
        wait_for(Path("question-started").is_file, "The voice player did not start", 1.5)
        print("Question playback started")
        countdown(first, deadline)
        for second in (4.3, 5.3, 6.3):
            until(start, second)
            countdown(first, deadline)
        until(start, 7.3)
        require(vision.poll() is None, "Vision exited before the recovery scene")
        vision.kill()
        vision.wait(timeout=2)
        print("Vision process exited")
        countdown(first, deadline)
        stamp, _, _, _ = phase(wire.ALERT_FAMILY, first)
        require(0 <= stamp - deadline <= 100, "Stillwatch missed its answer deadline")
        mark(f"state {first} ALERT_FAMILY")
        print("Answer deadline met")
        mark(f"alert {first} FAMILY", "notify.log")
        wait_for(lambda: alert_receipt(port, first), "The local family alert receipt did not arrive")
        print(f"Local family alert receipt: incident {first}")

        until(start, 14)
        acknowledge(first)
        close(camera_process)
        camera(cleanup)
        until(start, 18)
        frame()
        phase(wire.NORMAL)
        until(start, 19)
        second, _ = fall()
        wait_for(lambda: state()[1] == 0, "The family page did not close the check", 4.8)
        print(f"Guard closed incident {second}")

        until(start, 33)
        frame()
        phase(wire.NORMAL)
        until(start, 34)
        third, _ = fall()
        phase(wire.ALERT_FAMILY, third, limit=6)
        mark(f"state {third} ALERT_FAMILY")
        phase(wire.ALERT_CONTACT, third, limit=8)
        mark(f"state {third} ALERT_CONTACT")
        message = wait_for(lambda: inbox(third), "The chosen contact email did not arrive")
        print(f"Local inbox: incident {third}")
        print(f"To: {message['To']}")
        print(f"Subject: {message['Subject']}")
        # One sentence per line keeps the body inside the 70 column terminal.
        for sentence in message.get_payload().strip().split(". "):
            print(sentence if sentence.endswith(".") else sentence + ".")
        until(start, 56)


def interrupted(signum, frame):
    raise SystemExit(1)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    try:
        run()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
