# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check recorded replies on the guest without recording a film."""

from contextlib import ExitStack
import os
from pathlib import Path
from statistics import median
import sys
import time

from fixture import report
from guest import close, launch, now_ms, phase, spoken_reply, wait_for
import sw_msgs as wire
from web_setup import store_setup


def run():
    # Allow all replies to be timed even when the film's shorter wait does not fit.
    store_setup(Path("room.json"), {
        "zones": {},
        "contacts": {"family": "Alex", "emergency": "Sam", "email": "sam@home.local"},
        "quiet_hours": {"start": "22:00", "end": "07:00"},
        "waits": {"pose": 90, "answer": 15, "family": 7},
    })
    sequence = 0

    def pose(posture="LYING", fall=0):
        nonlocal sequence
        sequence += 1
        data = report({"posture": posture, "fall": fall, "confidence": 95}, sequence, now_ms())
        fd = wire.open_device(wire.DEVICE, os.O_WRONLY)
        try:
            assert os.write(fd, data) == len(data)
        finally:
            os.close(fd)

    with ExitStack() as cleanup:
        launch(cleanup, "guard", "./sw-local", str(Path("sw-guard").resolve()))
        phase(wire.UNCERTAIN)
        launch(cleanup, "web", sys.executable, "-Bu", "sw-web.py")
        wait_for(Path("begin-proof").exists, "The family page did not connect", 30)
        launch(cleanup, "voice", sys.executable, "-Bu", "sw-voice", "--speech", "files",
               "--player", str(Path("player.sh").resolve()))
        costs = []
        for run in range(1, 11):
            pose("STANDING")
            phase(wire.NORMAL)
            pose(fall=1)
            opened, incident, deadline, _ = phase(wire.CHECKING)
            assert incident == run and deadline - opened == 15000
            time.sleep(0.75)
            elapsed = spoken_reply(incident, deadline, pose)
            costs.append(elapsed)
            print(f"Run {run}: {elapsed} ms from rename to close. {now_ms() - opened} ms since check opened.")
            # Leave the live page enough time to observe the return to Normal.
            time.sleep(0.85)
        print(f"PASS 10 linked replies. Median {median(costs):g} ms. Highest {max(costs)} ms.")


if __name__ == "__main__":
    run()
