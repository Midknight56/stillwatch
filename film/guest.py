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
import shutil
import signal
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

import sw_msgs as wire
from web_setup import store_setup


EMAIL = "sam@home.local"
ANSWER_WAIT = 7
MONITOR = "/dev/slm-stillwatch-film"
REPAIR_LINE = "slm: Component 'sw-guard': repair restart"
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


def launch_monitor(cleanup):
    directory = Path.cwd()
    config = directory / "film-guard.xml"
    config.write_text(f"""<SLM:system>
    <SLM:component name="sw-guard">
        <SLM:command>{directory}/sw-local</SLM:command>
        <SLM:args>{directory}/sw-guard</SLM:args>
        <SLM:cd>{directory}</SLM:cd>
        <SLM:priority>18r</SLM:priority>
        <SLM:repair>restart</SLM:repair>
        <SLM:waitfor wait="pathname" polltime="50:15000">/dev/stillwatch</SLM:waitfor>
    </SLM:component>
    <SLM:component name="sw-notify">
        <SLM:command>{directory}/sw-notify</SLM:command>
        <SLM:args>--log</SLM:args>
        <SLM:cd>{directory}</SLM:cd>
        <SLM:depend state="session">sw-guard</SLM:depend>
        <SLM:repair>restart</SLM:repair>
    </SLM:component>
    <SLM:component name="sw-delivery">
        <SLM:command>{directory}/sw-notify</SLM:command>
        <SLM:args>--relay</SLM:args>
        <SLM:cd>{directory}</SLM:cd>
        <SLM:depend state="session">sw-guard</SLM:depend>
        <SLM:repair>restart</SLM:repair>
    </SLM:component>
    <SLM:module name="film">
        <SLM:member>sw-guard</SLM:member>
        <SLM:member>sw-notify</SLM:member>
        <SLM:member>sw-delivery</SLM:member>
    </SLM:module>
</SLM:system>
""")
    launch(cleanup, "monitor", "slm", "-n", MONITOR, "-VVVVV", "-s", "film", "-x", "film", str(config))
    wait_for(Path(MONITOR).exists, "The launch monitor did not open")


def monitored_guard():
    listing = subprocess.check_output(["slmctl", "-n", MONITOR, "active -v"], text=True, timeout=1)
    for row in listing.splitlines():
        fields = row.split()
        if fields[:1] == ["sw-guard"] and fields[-3:-1] == ["ACTIVE", "INITIALIZED"]:
            return int(fields[-1])
    return None


def recover_guard(original):
    _, incident, deadline, _ = original
    old = wait_for(monitored_guard, "The launch monitor did not list the guard", 1)
    # The snapshot time moves with each accepted report; the incident, deadline and state must not.
    require(state()[1:] == original[1:], "The guard kill requires an open check")
    os.kill(old, signal.SIGKILL)
    print(f"Guard killed with SIGKILL: PID {old}")

    def replacement():
        pid = monitored_guard()
        return pid if pid != old else None

    new = wait_for(replacement, "No replacement guard appeared before the answer deadline",
                   max(0, (deadline - now_ms()) / 1000))
    mark(REPAIR_LINE, "monitor.out")
    print(f"Launch monitor restarted guard: PID {new}")
    require(state()[1:] == original[1:], "The guard journal did not restore the open check and deadline")
    print(f"Guard reloaded journal: incident {incident}")
    countdown(incident, deadline)


def camera(cleanup, script="film-reports.csv"):
    camera_process = launch(cleanup, "camera", "./sw-camera")
    # The spoken scene sends its own frames; the other scenes keep reporting after a fall.
    after_fall = [] if script != "film-reports.csv" else ["film-filler.csv"]
    vision = launch(cleanup, "vision", "./sw-local", sys.executable, "-Bu",
                    "fixture.py", script, *after_fall)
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
    require(deadline - stamp == ANSWER_WAIT * 1000, "The saved answer wait was not applied")
    mark(f"state {incident} CHECKING")
    return incident, deadline


def spoken_script():
    script = Path("spoken-reports.csv")
    header, standing, fall_report, *_ = Path("film-reports.csv").read_text().splitlines()
    # Lying reports that vision gave on the frames after the fall, in order.
    filler_header, *filler = Path("film-filler.csv").read_text().splitlines()
    require(filler_header == header and len(filler) >= 30, "The lying reports after the fall are missing")
    script.write_text("\n".join([header, standing, fall_report] + filler[:30]) + "\n")
    return str(script)


def spoken_reply(incident, deadline, refresh):
    folder = Path("voice-replies")
    folder.mkdir(mode=0o700, exist_ok=True)
    staged = folder / "incoming.wav"
    shutil.copyfile("spoken-reply.wav", staged)
    require(state()[1:] == (incident, deadline, wire.CHECKING), "The recorded reply needs an open check")
    placed = now_ms()
    staged.replace(folder / f"{incident}.wav")
    print(f"Recorded reply placed: incident {incident}")

    next_pose = placed + 500
    while now_ms() < deadline:
        stamp, live_id, _, status = state()
        if live_id == 0 and status == wire.NORMAL:
            mark(f"Answer FINE: incident {incident}")
            mark("state 0 NORMAL")
            print(f"Guard closed incident {incident}")
            return stamp - placed
        require(live_id == incident and status == wire.CHECKING, "The recorded reply did not close its check")
        if now_ms() >= next_pose:
            refresh()
            next_pose = now_ms() + 500
        time.sleep(0.025)
    raise ValueError("The recorded reply did not fit the answer wait")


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
        "waits": {"pose": 90, "answer": ANSWER_WAIT, "family": 7},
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
    spoken = Path("spoken-reply.wav").is_file()
    print("Starting Stillwatch")
    with ExitStack() as cleanup:
        port = setup(cleanup)
        launch_monitor(cleanup)
        uncertain = phase(wire.UNCERTAIN)
        require(uncertain[1] == 0, "The demo needs a fresh Stillwatch home")
        camera_process, vision = camera(cleanup)
        launch(cleanup, "voice", sys.executable, "-Bu", "sw-voice", "--speech", "files",
               "--player", str(Path("player.sh").resolve()))

        until(start, 2)
        frame()
        phase(wire.NORMAL)
        mark("report 1 STANDING")
        until(start, 5)
        frame()
        stamp, first, deadline, _ = phase(wire.CHECKING, limit=1.5)
        original = (stamp, first, deadline, wire.CHECKING)
        wait = (deadline - stamp) // 1000
        require(deadline - stamp == ANSWER_WAIT * 1000, "The saved answer wait was not applied")
        mark("report 2 LYING")
        mark(f"state {first} CHECKING")
        wait_for(Path("question-started").is_file, "The voice player did not start", 1.5)
        print("Question playback started")
        countdown(first, deadline)
        for second in (6, 7, 8, 9):
            until(start, second)
            countdown(first, deadline)
        until(start, 10.2)
        require(vision.poll() is None, "Vision exited before the recovery scene")
        vision.kill()
        vision.wait(timeout=2)
        print("Vision process exited")
        recover_guard(original)
        stamp, _, _, _ = phase(wire.ALERT_FAMILY, first)
        require(0 <= stamp - deadline <= 100, "Stillwatch missed its answer deadline")
        mark(f"state {first} ALERT_FAMILY")
        print(f"Answer deadline met: saved wait {wait} s")
        mark(f"alert {first} FAMILY", "notify.log")
        wait_for(lambda: alert_receipt(port, first), "The local family alert receipt did not arrive")
        print(f"Local family alert receipt: incident {first}")

        until(start, 14)
        acknowledge(first)
        close(camera_process)
        camera_process, vision = camera(cleanup, spoken_script() if spoken else "film-reports.csv")
        until(start, 18)
        frame()
        phase(wire.NORMAL)
        until(start, 19)
        second, deadline = fall()
        if spoken:
            until(start, 19.75)
            spoken_reply(second, deadline, frame)
            while time.monotonic() < start + 32:
                frame()
                time.sleep(0.5)
            close(camera_process)
            close(vision)
            camera(cleanup)
        else:
            wait_for(lambda: state()[1] == 0, "The family page did not close the check", 4.8)
            print(f"Guard closed incident {second}")

        until(start, 33)
        frame()
        phase(wire.NORMAL)
        until(start, 34)
        third, _ = fall()
        phase(wire.ALERT_FAMILY, third, limit=ANSWER_WAIT + 1)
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
