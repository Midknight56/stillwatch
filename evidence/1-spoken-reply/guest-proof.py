# Copyright 2026 Adrian Ferguson
# SPDX-License-Identifier: Apache-2.0
"""Check ten recorded replies against the guard and their saved answer wait."""

from contextlib import ExitStack
import os
from pathlib import Path
import sys
import time

from fixture import report
from guest import launch, now_ms, phase, spoken_reply, state, wait_for
import sw_msgs as wire


def run():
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
        launch(cleanup, "web", sys.executable, "-Bu", "sw-web.py")
        wait_for(Path("begin-proof").exists, "The setup save was not confirmed", 45)
        launch(cleanup, "guard", "./sw-local", str(Path("sw-guard").resolve()))
        phase(wire.UNCERTAIN)
        launch(cleanup, "voice", sys.executable, "-Bu", "sw-voice", "--speech", "files",
               "--player", str(Path("player.sh").resolve()))
        for run in range(1, 11):
            pose("STANDING")
            phase(wire.NORMAL)
            pose(fall=1)
            opened, incident, deadline, _ = phase(wire.CHECKING)
            assert incident == run, (run, incident)
            assert deadline - opened == 10_000, f"Expected a 10000 ms answer wait, got {deadline - opened} ms"
            print(f"CHECK {run}: stamp {opened}, deadline {deadline}, wait {deadline - opened} ms")
            time.sleep(0.75)
            rename_to_close = spoken_reply(incident, deadline, pose)
            closed, live_id, _, status = state()
            margin = deadline - closed
            assert live_id == 0 and status == wire.NORMAL
            assert 0 <= rename_to_close < 10_000 and margin > 0, (run, rename_to_close, margin)
            # The guard accepts FINE and publishes the close with the same time value.
            print(f"RESULT {run}: rename to FINE {rename_to_close} ms, "
                  f"rename to close {rename_to_close} ms, deadline margin {margin} ms")
            time.sleep(0.85)
        print("PASS 10 matching FINE replies closed before the saved answer deadline.")


if __name__ == "__main__":
    run()
