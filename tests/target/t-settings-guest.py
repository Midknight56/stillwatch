# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Adrian Ferguson
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import struct
import subprocess
import sys
import time
import wave

import sw_msgs as wire
from web_setup import store_setup


@contextmanager
def run(*command):
    with subprocess.Popen(command, stdin=subprocess.DEVNULL) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=5)


def wait_for(read, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = read()
        if value:
            return value
        time.sleep(0.05)
    return None


def state():
    try:
        with os.fdopen(wire.open_device(wire.DEVICE, os.O_RDONLY), "rb", buffering=0) as device:
            return wire.STATE_RECORD.unpack(device.read(wire.STATE_RECORD.size))
    except FileNotFoundError:
        return None


def fall(seq):
    stamp = time.monotonic_ns() // 1_000_000
    record = wire.REPORT_RECORD.pack(
        wire.REPORT_RECORD.size, wire.REPORT, wire.VERSION, seq, stamp, wire.LYING,
        1, wire.NO_OBJECT, 100, *[wire.MISSING_POINT] * (2 * wire.POINT_COUNT),
    )
    with os.fdopen(wire.open_device(wire.DEVICE, os.O_WRONLY), "wb", buffering=0) as device:
        assert device.write(record) == len(record)
    return state()


def setup(email="saved@example.com", pose=8, answer=5):
    now = time.localtime()
    minute = now.tm_hour * 60 + now.tm_min

    def clock(offset):
        hour, minute_of_hour = divmod((minute + offset) % 1440, 60)
        return f"{hour:02d}:{minute_of_hour:02d}"

    store_setup(Path("room.json"), {
        "zones": {}, "contacts": {"family": "", "emergency": "", "email": email},
        "quiet_hours": {"start": clock(-10), "end": clock(10)},
        "waits": {"pose": pose, "answer": answer, "family": 5},
    })


def peak(path):
    with wave.open(str(path), "rb") as source:
        return max(abs(value) for (value,) in struct.iter_unpack(
            "<h", source.readframes(source.getnframes())))


def recipient(message):
    path = Path("smtp.jsonl")
    if path.is_file():
        lines = path.read_text().splitlines(keepends=True)
        if len(lines) > message and lines[message].endswith("\n"):
            return json.loads(lines[message])["recipients"]
    return None


def phase(expected):
    snapshot = state()
    return snapshot if snapshot[7] == expected else None


def check(ok, message):
    print(("PASS " if ok else "FAIL ") + message)
    return bool(ok)


def reply(incident, value):
    stamp = time.monotonic_ns() // 1_000_000
    record = wire.ANSWER_RECORD.pack(wire.ANSWER_RECORD.size, wire.ANSWER, wire.VERSION,
                                     1, stamp, incident, value)
    with os.fdopen(wire.open_device(wire.DEVICE, os.O_WRONLY), "wb", buffering=0) as device:
        assert device.write(record) == len(record)


def check_defaults():
    log = Path("guard.log")
    offset = len(log.read_text())
    setup(email="", pose=4, answer=601)
    with run("./sw-guard"):
        assert wait_for(state, 8), "Stillwatch guard did not restart for defaults"
        lines = log.read_text()[offset:].splitlines()
        logged = check(lines.count("settings: using default pose wait") == 1 and
                       lines.count("settings: using default answer wait") == 1,
                       "out of range waits log one default each")
        with run("./sw-notify"):
            asked = fall(2)
            assert asked[7] == wire.CHECKING
            deadline = check(asked[6] - asked[4] == 15000, "out of range answer uses default")
            reply(asked[5], wire.HELP)
            mail = check(wait_for(lambda: recipient(1), 65) == ["<fallback@example.com>"],
                         "blank saved email uses the local fallback")
    return logged and deadline and mail


def main():
    with run("./sw-guard"):
        assert wait_for(state, 8), "Stillwatch guard did not start"
        setup()
    python = sys.executable
    with run(python, "-B", "smtp.py", "."):
        assert wait_for(Path("smtp-port").is_file, 5), "Mail sink did not start"
        config = Path("/etc/stillwatch/contacts.conf")
        config.parent.mkdir(exist_ok=True)
        config.write_text(
            f"RELAY_URL=http://127.0.0.1:1\nHOME_ID=settings-test\n"
            f"HOME_KEY={secrets.token_urlsafe(32)}\nCONTACT_EMAIL=fallback@example.com\n"
            f"SMTP_URL=smtp://127.0.0.1:{Path('smtp-port').read_text()}\n"
        )
        with run("./sw-guard"):
            assert wait_for(state, 8), "Stillwatch guard did not restart"
            with run("./sw-notify"), run(python, "-B", "sw-voice", "--speech", "files",
                                         "--player", "./t-settings-player.sh"):
                asked = fall(1)
                assert asked[7] == wire.CHECKING and asked[5], "Fall question did not open"
                answer = check(asked[6] - asked[4] == 5000, "saved five second answer deadline")
                heard = Path("heard.wav")
                assert wait_for(heard.is_file, 4), "Quiet hours question did not play"
                original = Path("audio") / f"question{(asked[5] - 1) % 4 + 1}.wav"
                quiet = check(0 < peak(heard) < peak(original), "quiet hours question plays at lower volume")
                family = wait_for(lambda: phase(wire.ALERT_FAMILY), 18)
                assert family, "Quiet hours family alert did not open"
                family_wait = check(family[6] - family[4] == 5000, "saved five second family deadline")
                first = wait_for(lambda: recipient(0), 65)
                mail = check(first == ["<saved@example.com>"], "local sink received the saved email")
                if first:
                    # Wait until delivery is recorded before ending the incident.
                    assert wait_for(Path("notify.contact").is_file, 5)
                    reply(asked[5], wire.ACK)
                    assert state()[5] == 0, "Contact incident did not close"
        defaults = check_defaults() if first else False
    return 0 if all((answer, quiet, family_wait, mail, defaults)) else 1


if __name__ == "__main__":
    sys.exit(main())
